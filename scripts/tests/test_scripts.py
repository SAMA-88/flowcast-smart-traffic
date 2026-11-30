"""Tests for scripts/load_reference.py and scripts/backfill_events.py (no database, no Azure)."""

import json

import backfill_events as bf
import load_reference as lr
import pytest

TRAFFIC = {
    "event_id": "S06_2026-11-30T10:15:00Z",
    "segment_id": "S06",
    "slot_ts": "2026-11-30T10:15:00Z",
    "source": "tomtom",
    "schema_version": 1,
    "collected_at": "2026-11-30T10:15:07Z",
}


# ---------- load_reference ----------

def test_repo_config_files_are_valid():
    assert len(lr.load_config("segments.yml", "segments", r"S\d{2}")) == 15
    assert len(lr.load_config("zones.yml", "zones", r"Z\d+")) == 5


def test_validate_catches_common_mistakes():
    items = [
        {"id": "S01", "name": "A", "city": "Cairo", "lat": 30.0, "lon": 31.3},
        {"id": "S01", "name": "B", "city": "Cairo", "lat": 30.0, "lon": 31.3},   # duplicate
        {"id": "S3", "name": "C", "city": "Cairo", "lat": 30.0, "lon": 31.3},    # bad id
        {"id": "S04", "name": "D", "city": "Cairo", "lat": 31.3, "lon": 30.0 - 10},  # lon off
        {"id": "S05", "city": "Cairo", "lat": 30.0, "lon": 31.3},                # no name
    ]
    problems = "\n".join(lr.validate(items, r"S\d{2}"))
    assert "S01: duplicate id" in problems
    assert "S3: id must match" in problems
    assert "S04: lon" in problems
    assert "S05: missing name" in problems


def test_validate_accepts_good_items():
    items = [{"id": "Z1", "name": "Nasr City", "city": "Cairo", "lat": 30.06, "lon": 31.34}]
    assert lr.validate(items, r"Z\d+") == []


# ---------- backfill_events ----------

@pytest.fixture
def schema():
    return json.loads((bf.SCHEMA_DIR / "traffic_event.schema.json").read_text(encoding="utf-8"))


def test_read_events_skips_bad_lines_and_duplicates(tmp_path, schema):
    path = tmp_path / "traffic-events.jsonl"
    lines = [
        json.dumps(TRAFFIC),
        "not json",
        json.dumps({**TRAFFIC, "confidence": 5}),       # breaks the schema
        "",
        json.dumps(TRAFFIC),                            # same event again
        json.dumps({**TRAFFIC, "event_id": "S07_2026-11-30T10:15:00Z", "segment_id": "S07"}),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    events, problems = bf.read_events(path, schema)

    assert [e["event_id"] for e in events] == [TRAFFIC["event_id"], "S07_2026-11-30T10:15:00Z"]
    assert len(problems) == 2
    assert "traffic-events.jsonl:2: not valid JSON" in problems[0]
    assert "confidence" in problems[1]


def test_dry_run_sends_nothing_and_keeps_the_file(tmp_path, monkeypatch, schema):
    (tmp_path / "traffic-events.jsonl").write_text(json.dumps(TRAFFIC) + "\n", encoding="utf-8")
    monkeypatch.setattr(bf, "send", lambda *a: pytest.fail("dry run must not send"))
    monkeypatch.setattr("sys.argv", ["backfill_events.py", "--dir", str(tmp_path), "--dry-run"])

    assert bf.main() == 0
    assert (tmp_path / "traffic-events.jsonl").exists()


def test_sent_file_is_renamed(tmp_path, monkeypatch):
    (tmp_path / "traffic-events.jsonl").write_text(json.dumps(TRAFFIC) + "\n", encoding="utf-8")
    sent = []
    monkeypatch.setenv("SERVICEBUS_NAMESPACE", "sb-test")
    monkeypatch.setattr(bf, "send", lambda queue, events: sent.append((queue, len(events))))
    monkeypatch.setattr("sys.argv", ["backfill_events.py", "--dir", str(tmp_path)])

    assert bf.main() == 0
    assert sent == [("traffic-events", 1)]
    assert not (tmp_path / "traffic-events.jsonl").exists()
    assert len(list(tmp_path.glob("traffic-events.sent-*.jsonl"))) == 1


def test_no_files_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.argv", ["backfill_events.py", "--dir", str(tmp_path), "--dry-run"])
    assert bf.main() == 1
