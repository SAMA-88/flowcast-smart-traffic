"""Tests for scripts/probe_segments.py (no real TomTom calls)."""

import probe_segments as p
import pytest

SEG = {"id": "S01", "name": "Test St", "lat": 30.0605, "lon": 31.3372}


def flow(frc="FRC2", cur=30, free=50, coords=((30.0605, 31.3372), (30.0615, 31.3382)), **extra):
    return {"frc": frc, "currentSpeed": cur, "freeFlowSpeed": free, "confidence": 1.0,
            "coordinates": {"coordinate": [{"latitude": a, "longitude": b} for a, b in coords]},
            **extra}


def test_distance_m_is_about_111_km_per_degree_of_latitude():
    assert p.distance_m(30, 31, 31, 31) == pytest.approx(111_195, rel=0.001)


def test_main_road_close_to_the_point_is_ok():
    r = p.summarize(SEG, flow())
    assert r["verdict"] == "ok"
    assert r["ratio"] == 0.6
    assert r["snap_m"] == 0
    assert r["length_m"] > 100


def test_side_road_is_flagged():
    assert "FRC4" in p.summarize(SEG, flow(frc="FRC4"))["verdict"]


def test_far_snap_is_flagged():
    r = p.summarize(SEG, flow(coords=((30.0650, 31.3372),)))   # ~500 m north
    assert r["verdict"].startswith("CHECK")
    assert "m from the point" in r["verdict"]


def test_closed_road_is_flagged_and_missing_speeds_give_no_ratio():
    r = p.summarize(SEG, flow(cur=None, roadClosure=True))
    assert r["ratio"] is None
    assert "road closed" in r["verdict"]


def test_select_only_and_point():
    segs = [SEG, {**SEG, "id": "S02"}]
    assert [s["id"] for s in p.select(segs, "s02", None)] == ["S02"]
    moved = p.select(segs, "S01", "30.1,31.2")
    assert (moved[0]["lat"], moved[0]["lon"]) == (30.1, 31.2)


def test_select_rejects_bad_input():
    with pytest.raises(ValueError):
        p.select([SEG], "S99", None)
    with pytest.raises(ValueError):
        p.select([SEG, {**SEG, "id": "S02"}], None, "30.1,31.2")   # --point needs one segment


def test_geojson_has_point_and_snapped_road():
    gj = p.to_geojson([p.summarize(SEG, flow())])
    kinds = [f["properties"]["kind"] for f in gj["features"]]
    assert kinds == ["point", "road"]
    assert gj["features"][0]["geometry"]["coordinates"] == [31.3372, 30.0605]   # lon, lat
