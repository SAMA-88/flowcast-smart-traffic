"""Check that each probe point in config/segments.yml lands on the intended road.

TomTom snaps every point to the nearest road segment. On big Cairo streets that is often the
service lane or a side street, which reads as free flow all day. For every segment this prints
the road class TomTom picked (FRC0 motorway ... FRC6 local road), the current/free-flow ratio,
and how far the snapped road is from the point, and flags the suspicious ones.

Costs one TomTom call per segment (the collector makes 1,440 a day). Reads TOMTOM_API_KEY.

Usage:
    python scripts/probe_segments.py                          # all segments
    python scripts/probe_segments.py --only S01,S08           # some segments
    python scripts/probe_segments.py --only S01 --point 30.0612,31.3365   # try a new point
    python scripts/probe_segments.py --geojson scripts/out/probe.geojson  # see the roads on a map
Then put the good lat/lon in config/segments.yml and run scripts/load_reference.py.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

import requests
import yaml

CONFIG = Path(__file__).resolve().parents[1] / "config" / "segments.yml"
TOMTOM_URL = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"
MAX_FRC = 3          # FRC4 and above = side or local road: probably not the corridor we want
MAX_SNAP_M = 150     # the snapped road should pass close to the point


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def summarize(segment: dict, flow: dict) -> dict:
    """Turn a flowSegmentData answer into one result row with a verdict."""
    coords = [(c["latitude"], c["longitude"])
              for c in flow.get("coordinates", {}).get("coordinate", [])]
    snap = min((distance_m(segment["lat"], segment["lon"], la, lo) for la, lo in coords),
               default=None)
    length = sum(distance_m(*a, *b) for a, b in zip(coords, coords[1:], strict=False))
    cur, free = flow.get("currentSpeed"), flow.get("freeFlowSpeed")
    ratio = round(cur / free, 2) if cur is not None and free else None
    frc = flow.get("frc")

    problems = []
    if frc and frc[-1].isdigit() and int(frc[-1]) > MAX_FRC:
        problems.append(f"{frc} = side/local road")
    if snap is not None and snap > MAX_SNAP_M:
        problems.append(f"road is {snap:.0f} m from the point")
    if flow.get("roadClosure"):
        problems.append("road closed")
    return {
        "id": segment["id"], "name": segment["name"], "lat": segment["lat"], "lon": segment["lon"],
        "frc": frc, "ratio": ratio, "confidence": flow.get("confidence"),
        "snap_m": None if snap is None else round(snap), "length_m": round(length),
        "verdict": "CHECK: " + "; ".join(problems) if problems else "ok",
        "coords": coords,
    }


def to_geojson(results: list[dict]) -> dict:
    """Each probe point and the road TomTom snapped it to, for geojson.io."""
    features = []
    for r in results:
        props = {k: r.get(k) for k in ("id", "name", "frc", "ratio", "snap_m", "verdict")}
        features.append({"type": "Feature", "properties": {**props, "kind": "point"},
                         "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}})
        if r.get("coords"):
            features.append({"type": "Feature", "properties": {**props, "kind": "road"},
                             "geometry": {"type": "LineString",
                                          "coordinates": [[lo, la] for la, lo in r["coords"]]}})
    return {"type": "FeatureCollection", "features": features}


def probe(segment: dict, api_key: str) -> dict:
    resp = requests.get(
        TOMTOM_URL,
        params={"point": f"{segment['lat']},{segment['lon']}", "unit": "KMPH", "key": api_key},
        timeout=15,
    )
    if resp.status_code != 200:
        # never print the URL: it contains the key
        detail = resp.text[:120].replace("\n", " ")
        return {"id": segment["id"], "name": segment["name"],
                "lat": segment["lat"], "lon": segment["lon"],
                "verdict": f"ERROR {resp.status_code}: {detail}"}
    return summarize(segment, resp.json()["flowSegmentData"])


def select(segments: list[dict], only: str | None, point: str | None) -> list[dict]:
    """Pick the segments to probe; --point replaces the location of a single segment."""
    if only:
        wanted = {s.strip().upper() for s in only.split(",") if s.strip()}
        unknown = wanted - {s["id"] for s in segments}
        if unknown:
            raise ValueError(f"unknown segment id(s): {', '.join(sorted(unknown))}")
        segments = [s for s in segments if s["id"] in wanted]
    if point:
        if len(segments) != 1:
            raise ValueError("--point needs exactly one segment in --only")
        lat, lon = (float(x) for x in point.split(","))
        segments = [{**segments[0], "lat": lat, "lon": lon}]
    return segments


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", help="comma-separated segment ids, e.g. S01,S08")
    ap.add_argument("--point", help="try another lat,lon for the single segment in --only")
    ap.add_argument("--geojson", type=Path, help="also write points + snapped roads to this file")
    args = ap.parse_args(argv)

    api_key = os.environ.get("TOMTOM_API_KEY")
    if not api_key:
        print("TOMTOM_API_KEY is not set", file=sys.stderr)
        return 1
    segments = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["segments"]
    try:
        segments = select(segments, args.only, args.point)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1

    flagged, results = 0, []
    print(f"{'id':4} {'frc':5} {'ratio':>5} {'conf':>5} {'snap_m':>6} {'len_m':>6}"
          "  verdict  (name, point)")
    for seg in segments:
        r = probe(seg, api_key)
        results.append(r)
        flagged += r["verdict"] != "ok"
        cols = [str(r.get(k)) for k in ("frc", "ratio", "confidence", "snap_m", "length_m")]
        print(f"{r['id']:4} {cols[0]:5} {cols[1]:>5} {cols[2]:>5} {cols[3]:>6} {cols[4]:>6}  "
              f"{r['verdict']}  ({r['name']}, {seg['lat']},{seg['lon']})")
    print(f"\n{flagged} of {len(segments)} segment(s) need a look.")
    if args.geojson:
        args.geojson.write_text(json.dumps(to_geojson(results), indent=1), encoding="utf-8")
        print(f"Map: open {args.geojson} on https://geojson.io")
    return 1 if flagged else 0


if __name__ == "__main__":
    raise SystemExit(main())
