"""Tests for the loader: parsing, dead-letter vs abandon, and the SQL it builds.

No Service Bus or PostgreSQL needed: both are replaced by small fakes.
"""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from loader import main as m

SQL_FILE = Path(__file__).resolve().parents[2] / "infra" / "sql" / "001_raw_tables.sql"
ENQUEUED = datetime(2026, 11, 30, 10, 15, 9, tzinfo=UTC)

TRAFFIC = {
    "event_id": "S06_2026-11-30T10:15:00Z",
    "segment_id": "S06",
    "slot_ts": "2026-11-30T10:15:00Z",
    "current_speed": 14,
    "free_flow_speed": 37,
    "source": "tomtom",
    "schema_version": 1,
    "collected_at": "2026-11-30T10:15:07Z",
}


class FakeMessage:
    def __init__(self, body, message_id="m1"):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.body = iter([raw[:5], raw[5:]])  # Service Bus gives chunks
        self.message_id = message_id
        self.enqueued_time_utc = ENQUEUED


class FakeReceiver:
    def __init__(self, batches=()):
        self.batches = list(batches)
        self.completed, self.abandoned, self.dead = [], [], []

    def receive_messages(self, max_message_count, max_wait_time):
        return self.batches.pop(0) if self.batches else []

    def complete_message(self, msg):
        self.completed.append(msg.message_id)

    def abandon_message(self, msg):
        self.abandoned.append(msg.message_id)

    def dead_letter_message(self, msg, reason, error_description):
        self.dead.append((msg.message_id, reason, error_description))


@pytest.fixture
def traffic():
    return m.targets()[0]


def insert_ok(store):
    def insert_rows(target, rows):
        store.extend(rows)
    return insert_rows


def insert_fails(target, rows):
    raise RuntimeError("db down")


# ---------- parsing ----------

def test_parse_valid_event(traffic):
    assert m.parse_event(json.dumps(TRAFFIC).encode(), traffic.schema) == TRAFFIC


@pytest.mark.parametrize("body", [b"not json", b"\xff\xfe", b"[]"])
def test_parse_rejects_garbage(traffic, body):
    with pytest.raises(m.InvalidMessage):
        m.parse_event(body, traffic.schema)


def test_parse_rejects_schema_break_and_names_the_field(traffic):
    bad = {**TRAFFIC, "confidence": 3}  # must be 0..1
    with pytest.raises(m.InvalidMessage, match="confidence"):
        m.parse_event(json.dumps(bad).encode(), traffic.schema)


# ---------- rows and SQL ----------

def test_row_follows_column_order_and_fills_missing_with_null(traffic):
    row = m.to_row(TRAFFIC, traffic, "m1", ENQUEUED)
    by_col = dict(zip(traffic.columns, row, strict=True))
    assert by_col["event_id"] == TRAFFIC["event_id"]
    assert by_col["frc"] is None  # optional, not sent
    assert by_col["message_id"] == "m1"
    assert by_col["enqueued_time"] == ENQUEUED


def test_insert_sql_is_idempotent(traffic):
    sql = traffic.insert_sql
    assert sql.startswith("INSERT INTO raw.traffic_events (")
    assert sql.endswith("ON CONFLICT (event_id) DO NOTHING")
    assert sql.count("%s") == len(traffic.columns)


def table_columns(table: str) -> set[str]:
    """Column names of one CREATE TABLE in infra/sql/001_raw_tables.sql."""
    sql = SQL_FILE.read_text(encoding="utf-8")
    body = re.search(rf"CREATE TABLE IF NOT EXISTS {re.escape(table)} \((.*?)\n\);", sql, re.S)
    lines = [ln.split("--")[0].strip() for ln in body.group(1).splitlines()]
    return {ln.split()[0] for ln in lines if ln}


@pytest.mark.parametrize("index", [0, 1])
def test_loader_columns_exist_in_the_raw_table(index):
    target = m.targets()[index]
    # loaded_at is filled by the database (DEFAULT now())
    assert set(target.columns) == table_columns(target.table) - {"loaded_at"}


# ---------- batches ----------

def test_valid_batch_is_inserted_then_completed(traffic):
    store = []
    msgs = [FakeMessage(TRAFFIC, "a"),
            FakeMessage({**TRAFFIC, "event_id": "S07_2026-11-30T10:15:00Z"}, "b")]
    rx = FakeReceiver()
    assert m.process_batch(msgs, rx, traffic, insert_ok(store)) == (2, 0, True)
    assert len(store) == 2
    assert rx.completed == ["a", "b"] and rx.abandoned == [] and rx.dead == []


def test_invalid_message_is_dead_lettered_and_the_rest_loads(traffic):
    store = []
    msgs = [FakeMessage(b"oops", "bad"), FakeMessage(TRAFFIC, "good")]
    rx = FakeReceiver()
    assert m.process_batch(msgs, rx, traffic, insert_ok(store)) == (1, 1, True)
    assert rx.completed == ["good"]
    assert rx.dead[0][:2] == ("bad", "invalid-event")


def test_db_error_abandons_and_completes_nothing(traffic):
    msgs = [FakeMessage(TRAFFIC, "a"), FakeMessage(b"oops", "bad")]
    rx = FakeReceiver()
    assert m.process_batch(msgs, rx, traffic, insert_fails) == (0, 1, False)
    assert rx.abandoned == ["a"]
    assert rx.completed == []
    assert [d[0] for d in rx.dead] == ["bad"]  # a broken body is dead-lettered either way


def test_drain_reads_until_empty(traffic):
    store = []
    rx = FakeReceiver([[FakeMessage(TRAFFIC, "a")], [FakeMessage(TRAFFIC, "b")]])
    assert m.drain(rx, traffic, insert_ok(store)) == (2, 0, True)
    assert rx.completed == ["a", "b"]


def test_drain_stops_on_db_error(traffic):
    rx = FakeReceiver([[FakeMessage(TRAFFIC, "a")], [FakeMessage(TRAFFIC, "b")]])
    assert m.drain(rx, traffic, insert_fails) == (0, 0, False)
    assert rx.abandoned == ["a"]
    assert len(rx.batches) == 1  # second batch left in the queue


def test_main_needs_its_environment(monkeypatch):
    for var in ("SERVICEBUS_NAMESPACE", "PG_HOST", "PG_USER", "PG_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    assert m.main() == 1


def test_full_namespace():
    assert m.full_namespace("sb-flowcast") == "sb-flowcast.servicebus.windows.net"
    assert m.full_namespace(" sb-flowcast.servicebus.windows.net ") == (
        "sb-flowcast.servicebus.windows.net"
    )
