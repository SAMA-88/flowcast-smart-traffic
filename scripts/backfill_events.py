"""Send events collected locally with SINK=file to the Service Bus queues, once.

The collector in SINK=file mode appends one JSON event per line to
scripts/out/events/traffic-events.jsonl and weather-events.jsonl. This script sends every line
to the queue of the same name (message_id = event_id), then renames the file to
<queue>.sent-<UTC time>.jsonl so it is not sent twice by accident.

Sending twice is still safe: the loader inserts with ON CONFLICT (event_id) DO NOTHING.
A line that is not valid JSON or breaks the schema is skipped and reported, never sent.

Auth: DefaultAzureCredential (`az login` locally) with the Azure Service Bus Data Sender role.
Namespace from SERVICEBUS_NAMESPACE.

Usage:
    python scripts/backfill_events.py --dry-run     # count and validate, send nothing
    python scripts/backfill_events.py
    python scripts/backfill_events.py --dir "D:/laptop-backup/events"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / "scripts" / "out" / "events"
SCHEMA_DIR = ROOT / "infra" / "schemas"
QUEUES = {
    "traffic-events": "traffic_event.schema.json",
    "weather-events": "weather_event.schema.json",
}
SERVICEBUS_SUFFIX = ".servicebus.windows.net"


def full_namespace(name: str) -> str:
    name = name.strip()
    return name if "." in name else name + SERVICEBUS_SUFFIX


def read_events(path: Path, schema: dict) -> tuple[list[dict], list[str]]:
    """Return (valid events, problems). Duplicate event_ids in the file are sent once."""
    events, problems, seen = [], [], set()
    with path.open(encoding="utf-8") as f:
        for n, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
                jsonschema.validate(event, schema)
            except json.JSONDecodeError:
                problems.append(f"{path.name}:{n}: not valid JSON")
                continue
            except jsonschema.ValidationError as exc:
                field = "/".join(str(p) for p in exc.absolute_path) or "<root>"
                problems.append(f"{path.name}:{n}: schema: {field}: {exc.validator}")
                continue
            if event["event_id"] in seen:
                continue
            seen.add(event["event_id"])
            events.append(event)
    return events, problems


def send(queue: str, events: list[dict]) -> None:
    """Send in size-limited batches. Raises on the first failure."""
    from azure.identity import DefaultAzureCredential
    from azure.servicebus import ServiceBusClient, ServiceBusMessage

    namespace = full_namespace(os.environ["SERVICEBUS_NAMESPACE"])
    with (
        ServiceBusClient(namespace, DefaultAzureCredential()) as client,
        client.get_queue_sender(queue) as sender,
    ):
        batch = sender.create_message_batch()
        for event in events:
            msg = ServiceBusMessage(
                json.dumps(event), message_id=event["event_id"], content_type="application/json"
            )
            try:
                batch.add_message(msg)
            except ValueError:  # batch is full: send it and start a new one
                sender.send_messages(batch)
                batch = sender.create_message_batch()
                batch.add_message(msg)
        if len(batch):
            sender.send_messages(batch)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="folder with <queue>.jsonl")
    parser.add_argument("--dry-run", action="store_true", help="validate and count only")
    args = parser.parse_args()

    if not args.dry_run and not os.environ.get("SERVICEBUS_NAMESPACE"):
        print("SERVICEBUS_NAMESPACE is not set", file=sys.stderr)
        return 1

    found = False
    for queue, schema_file in QUEUES.items():
        path = args.dir / f"{queue}.jsonl"
        if not path.exists():
            print(f"{queue}: no file {path}")
            continue
        found = True
        schema = json.loads((SCHEMA_DIR / schema_file).read_text(encoding="utf-8"))
        events, problems = read_events(path, schema)
        for p in problems:
            print(f"skipped {p}", file=sys.stderr)
        print(f"{queue}: {len(events)} events to send, {len(problems)} skipped")
        if args.dry_run or not events:
            continue
        send(queue, events)
        sent = path.with_name(f"{queue}.sent-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.jsonl")
        path.rename(sent)
        print(f"{queue}: sent {len(events)}, file renamed to {sent.name}")
    return 0 if found else 1


if __name__ == "__main__":
    raise SystemExit(main())
