"""Loader entry point (Azure Container Apps Job, event trigger). Run: python -m loader.main

Owner: DE1 + DE2 · Due: D1

What one run does:
  1. For each queue (traffic-events, weather-events): receive up to BATCH_SIZE messages.
  2. Parse and validate each body against infra/schemas/*.schema.json (the data contract).
  3. Insert the valid events into raw.traffic_events / raw.weather_events in ONE transaction:
     INSERT ... ON CONFLICT (event_id) DO NOTHING, with message_id and enqueued_time.
  4. After the commit, complete the messages. Repeat until the queue is empty.

Rules:
  - Invalid body (not JSON, or breaks the schema) = dead-letter it with a reason. Retrying
    would not fix it.
  - Database error = abandon the batch. Service Bus delivers it again and dead-letters it
    after max_delivery_count (10) attempts.
  - Complete only AFTER the commit. If the loader dies in between, the messages come back and
    ON CONFLICT drops the copies: a message can be delivered twice, a row is stored once.
  - Service Bus auth: DefaultAzureCredential (managed identity in Azure, `az login` locally).
    PostgreSQL: PG_HOST, PG_USER, PG_PASSWORD (Key Vault reference in Azure), PG_DATABASE.
  - Never log a message body or the password.
"""

import json
import logging
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import jsonschema

logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(levelname)s %(message)s")
log = logging.getLogger("loader")

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_DIR = Path(os.environ.get("SCHEMA_DIR", REPO_ROOT / "infra" / "schemas"))

SERVICEBUS_SUFFIX = ".servicebus.windows.net"
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "100"))
MAX_WAIT_S = int(os.environ.get("MAX_WAIT_S", "5"))
METADATA_COLUMNS = ("message_id", "enqueued_time")


class InvalidMessage(Exception):
    """The body can never be loaded: dead-letter it."""


@dataclass(frozen=True)
class Target:
    queue: str
    table: str
    schema: dict

    @property
    def columns(self) -> tuple[str, ...]:
        # The schema has additionalProperties: false, so its properties ARE the event columns.
        return tuple(self.schema["properties"]) + METADATA_COLUMNS

    @property
    def insert_sql(self) -> str:
        # Table and column names are constants from our own files, never from a message.
        cols = ", ".join(self.columns)
        params = ", ".join(["%s"] * len(self.columns))
        return (
            f"INSERT INTO {self.table} ({cols}) VALUES ({params}) "
            "ON CONFLICT (event_id) DO NOTHING"
        )


def load_schema(name: str) -> dict:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


def targets() -> list[Target]:
    return [
        Target("traffic-events", "raw.traffic_events", load_schema("traffic_event.schema.json")),
        Target("weather-events", "raw.weather_events", load_schema("weather_event.schema.json")),
    ]


def full_namespace(name: str) -> str:
    """Accept 'sb-flowcast' or 'sb-flowcast.servicebus.windows.net'."""
    name = name.strip()
    return name if "." in name else name + SERVICEBUS_SUFFIX


def message_body(msg) -> bytes:
    """Service Bus returns the body as a generator of byte chunks."""
    body = msg.body
    return body if isinstance(body, bytes) else b"".join(body)


def parse_event(body: bytes, schema: dict) -> dict:
    """Decode and validate one message body. Raises InvalidMessage."""
    try:
        event = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise InvalidMessage("body is not valid JSON") from None
    try:
        jsonschema.validate(event, schema)
    except jsonschema.ValidationError as exc:
        path = "/".join(str(p) for p in exc.absolute_path) or "<root>"
        raise InvalidMessage(f"schema: {path}: {exc.validator}") from None
    return event


def to_row(event: dict, target: Target, message_id: str | None, enqueued: datetime | None):
    """Event dict -> tuple in target.columns order. Missing optional fields become NULL."""
    values = [event.get(col) for col in target.schema["properties"]]
    return tuple(values) + (message_id, enqueued or datetime.now(UTC))


def process_batch(messages, receiver, target: Target, insert_rows) -> tuple[int, int, bool]:
    """Load one batch. Returns (loaded, dead_lettered, ok).

    insert_rows(target, rows) must insert all rows in one transaction and commit,
    or raise (then nothing is stored).
    """
    valid, rows, dead = [], [], 0
    for msg in messages:
        try:
            event = parse_event(message_body(msg), target.schema)
        except InvalidMessage as exc:
            log.warning("%s: dead-letter message %s (%s)", target.queue, msg.message_id, exc)
            receiver.dead_letter_message(msg, reason="invalid-event", error_description=str(exc))
            dead += 1
            continue
        valid.append(msg)
        rows.append(to_row(event, target, msg.message_id, msg.enqueued_time_utc))

    if not rows:
        return 0, dead, True
    try:
        insert_rows(target, rows)
    except Exception as exc:
        log.error("%s: insert failed (%s), abandoning %d messages",
                  target.queue, type(exc).__name__, len(valid))
        for msg in valid:
            receiver.abandon_message(msg)
        return 0, dead, False

    for msg in valid:
        receiver.complete_message(msg)
    return len(rows), dead, True


def drain(receiver, target: Target, insert_rows) -> tuple[int, int, bool]:
    """Receive batches until the queue is empty or the database fails."""
    loaded = dead = 0
    while True:
        messages = receiver.receive_messages(max_message_count=BATCH_SIZE, max_wait_time=MAX_WAIT_S)
        if not messages:
            return loaded, dead, True
        n, d, ok = process_batch(messages, receiver, target, insert_rows)
        loaded, dead = loaded + n, dead + d
        if not ok:
            return loaded, dead, False  # stop: retrying now would hit the same error


def connect_db():
    import psycopg  # imported here so the tests need no database driver

    return psycopg.connect(
        host=os.environ["PG_HOST"],
        user=os.environ["PG_USER"],
        password=os.environ["PG_PASSWORD"],
        dbname=os.environ.get("PG_DATABASE", "flowcast"),
        sslmode=os.environ.get("PG_SSLMODE", "require"),
        connect_timeout=10,
    )


def make_insert_rows(conn):
    def insert_rows(target: Target, rows: list[tuple]) -> None:
        # transaction(): commits when the block ends, rolls back everything if it raises.
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(target.insert_sql, rows)

    return insert_rows


def main() -> int:
    missing = [v for v in ("SERVICEBUS_NAMESPACE", "PG_HOST", "PG_USER", "PG_PASSWORD")
               if not os.environ.get(v)]
    if missing:
        log.error("missing environment variables: %s", ", ".join(missing))
        return 1

    from azure.identity import DefaultAzureCredential
    from azure.servicebus import ServiceBusClient

    namespace = full_namespace(os.environ["SERVICEBUS_NAMESPACE"])
    all_ok = True
    with (
        connect_db() as conn,
        ServiceBusClient(namespace, DefaultAzureCredential()) as client,
    ):
        insert_rows = make_insert_rows(conn)
        for target in targets():
            with client.get_queue_receiver(target.queue) as receiver:
                loaded, dead, ok = drain(receiver, target, insert_rows)
            log.info("%s: loaded %d, dead-lettered %d", target.queue, loaded, dead)
            all_ok = all_ok and ok
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
