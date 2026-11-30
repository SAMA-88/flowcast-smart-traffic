"""Loader against a real PostgreSQL (the local Docker one). Service Bus is still faked.

Skipped unless PG_TEST_HOST is set, so CI and laptops without Docker are not affected:
    docker compose up -d
    docker compose exec -T db psql -U flowcast -d flowcast < infra/sql/001_raw_tables.sql
    $env:PG_TEST_HOST = "localhost"; pytest loader/tests/test_loader_db.py
"""

import os

import pytest

from loader import main as m

psycopg = pytest.importorskip("psycopg")
pytestmark = pytest.mark.skipif(not os.environ.get("PG_TEST_HOST"), reason="PG_TEST_HOST not set")

from test_loader import TRAFFIC, FakeMessage, FakeReceiver  # noqa: E402

WEATHER = {
    "event_id": "Z2_2026-11-30T10:15:00Z",
    "zone_id": "Z2",
    "slot_ts": "2026-11-30T10:15:00Z",
    "temp_c": 21.5,
    "humidity": 40,
    "rain_1h_mm": 0,
    "source": "openweather",
    "schema_version": 1,
    "collected_at": "2026-11-30T10:15:08Z",
}


def connect(**kwargs):
    return psycopg.connect(
        host=os.environ["PG_TEST_HOST"],
        port=int(os.environ.get("PG_TEST_PORT", "5433")),
        user=os.environ.get("PG_TEST_USER", "flowcast"),
        password=os.environ.get("PG_TEST_PASSWORD", "flowcast"),
        dbname=os.environ.get("PG_TEST_DATABASE", "flowcast"),
        sslmode="disable",
        **kwargs,
    )


@pytest.fixture
def checker():
    """A second connection to set up and read back: it only sees COMMITTED rows."""
    with connect(autocommit=True) as c:
        c.execute("TRUNCATE raw.traffic_events, raw.weather_events")
        yield c
        c.execute("TRUNCATE raw.traffic_events, raw.weather_events")


@pytest.fixture
def conn(checker):
    """Opened like connect_db() in the loader (autocommit off)."""
    with connect() as c:
        yield c


def count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_batch_lands_in_the_raw_table(conn, checker):
    traffic = m.targets()[0]
    rx = FakeReceiver()
    s07 = {**TRAFFIC, "event_id": "S07_2026-11-30T10:15:00Z", "segment_id": "S07"}
    msgs = [FakeMessage(TRAFFIC, "a"), FakeMessage(s07, "b")]

    assert m.process_batch(msgs, rx, traffic, m.make_insert_rows(conn)) == (2, 0, True)

    row = checker.execute(
        "SELECT segment_id, slot_ts, current_speed, frc, message_id, enqueued_time, loaded_at "
        "FROM raw.traffic_events WHERE event_id = %s", (TRAFFIC["event_id"],)
    ).fetchone()
    segment_id, slot_ts, speed, frc, message_id, enqueued, loaded_at = row
    assert (segment_id, speed, frc, message_id) == ("S06", 14, None, "a")
    assert slot_ts.isoformat() == "2026-11-30T10:15:00+00:00"  # text -> timestamptz
    assert enqueued is not None and loaded_at is not None
    assert rx.completed == ["a", "b"]


def test_same_event_twice_is_stored_once(conn, checker):
    traffic = m.targets()[0]
    insert = m.make_insert_rows(conn)
    m.process_batch([FakeMessage(TRAFFIC, "first")], FakeReceiver(), traffic, insert)
    rx = FakeReceiver()
    # Redelivery, or the collector re-ran the same slot
    assert m.process_batch([FakeMessage(TRAFFIC, "again")], rx, traffic, insert) == (1, 0, True)

    assert count(checker, "raw.traffic_events") == 1
    assert rx.completed == ["again"]  # duplicate is still removed from the queue


def test_weather_lands_in_its_table(conn, checker):
    weather = m.targets()[1]
    m.process_batch([FakeMessage(WEATHER, "w")], FakeReceiver(), weather, m.make_insert_rows(conn))
    assert count(checker, "raw.weather_events") == 1


def test_db_error_rolls_back_the_whole_batch(conn):
    traffic = m.targets()[0]
    broken = m.Target(traffic.queue, "raw.no_such_table", traffic.schema)
    rx = FakeReceiver()
    msgs = [FakeMessage(TRAFFIC, "a")]

    assert m.process_batch(msgs, rx, broken, m.make_insert_rows(conn)) == (0, 0, False)
    assert rx.abandoned == ["a"] and rx.completed == []
    # Connection is still usable for the next batch
    assert m.process_batch(msgs, FakeReceiver(), traffic, m.make_insert_rows(conn))[2] is True
