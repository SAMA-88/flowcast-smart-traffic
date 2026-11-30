"""Load config/segments.yml and config/zones.yml into ref.dim_segment and ref.dim_zone.

Run it after infra/sql/001_raw_tables.sql, and again after any change to the config files.
Existing ids are updated (name, area, location); ids are never deleted, because raw and silver
rows point to them. An id that is in the database but no longer in the config is reported.

Runs as the admin (the other roles can only read ref). Connection: PG_HOST, PG_USER,
PG_PASSWORD, PG_DATABASE (default flowcast), PG_SSLMODE (default require; disable for local Docker).

Usage:
    python scripts/load_reference.py            # load
    python scripts/load_reference.py --check    # validate the config files only, no database
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"

SEGMENT_SQL = """
INSERT INTO ref.dim_segment (segment_id, name, city, area, geog)
VALUES (%(id)s, %(name)s, %(city)s, %(area)s,
        ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326)::geography)
ON CONFLICT (segment_id) DO UPDATE
SET name = EXCLUDED.name, city = EXCLUDED.city, area = EXCLUDED.area, geog = EXCLUDED.geog
"""

ZONE_SQL = """
INSERT INTO ref.dim_zone (zone_id, name, city, geog)
VALUES (%(id)s, %(name)s, %(city)s,
        ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326)::geography)
ON CONFLICT (zone_id) DO UPDATE
SET name = EXCLUDED.name, city = EXCLUDED.city, geog = EXCLUDED.geog
"""

# Rough box around Egypt: catches swapped lat/lon and typos.
LAT_RANGE = (22.0, 32.0)
LON_RANGE = (25.0, 35.0)


def load_config(filename: str, key: str, id_pattern: str) -> list[dict]:
    """Read one config file and check it. Raises ValueError with every problem found."""
    items = yaml.safe_load((CONFIG_DIR / filename).read_text(encoding="utf-8"))[key]
    problems = validate(items, id_pattern)
    if problems:
        raise ValueError(f"{filename}:\n  " + "\n  ".join(problems))
    return items


def validate(items: list[dict], id_pattern: str) -> list[str]:
    problems, seen = [], set()
    for i, item in enumerate(items):
        where = item.get("id", f"item {i + 1}")
        for field in ("id", "name", "city", "lat", "lon"):
            if item.get(field) in (None, ""):
                problems.append(f"{where}: missing {field}")
        if "id" in item:
            if not re.fullmatch(id_pattern, str(item["id"])):
                problems.append(f"{where}: id must match {id_pattern}")
            if item["id"] in seen:
                problems.append(f"{where}: duplicate id")
            seen.add(item["id"])
        lat, lon = item.get("lat"), item.get("lon")
        if isinstance(lat, int | float) and not LAT_RANGE[0] <= lat <= LAT_RANGE[1]:
            problems.append(f"{where}: lat {lat} is outside Egypt (lat/lon swapped?)")
        if isinstance(lon, int | float) and not LON_RANGE[0] <= lon <= LON_RANGE[1]:
            problems.append(f"{where}: lon {lon} is outside Egypt (lat/lon swapped?)")
    return problems


def connect():
    import psycopg

    missing = [v for v in ("PG_HOST", "PG_USER", "PG_PASSWORD") if not os.environ.get(v)]
    if missing:
        sys.exit(f"missing environment variables: {', '.join(missing)} (see .env.example)")
    return psycopg.connect(
        host=os.environ["PG_HOST"],
        port=int(os.environ.get("PG_PORT", "5432")),
        user=os.environ["PG_USER"],
        password=os.environ["PG_PASSWORD"],
        dbname=os.environ.get("PG_DATABASE", "flowcast"),
        sslmode=os.environ.get("PG_SSLMODE", "require"),
        connect_timeout=10,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="validate the config only")
    args = parser.parse_args()

    try:
        segments = load_config("segments.yml", "segments", r"S\d{2}")
        zones = load_config("zones.yml", "zones", r"Z\d+")
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"config ok: {len(segments)} segments, {len(zones)} zones")
    if args.check:
        return 0

    segment_rows = [{"area": None, **s} for s in segments]
    with connect() as conn, conn.transaction(), conn.cursor() as cur:
        cur.executemany(SEGMENT_SQL, segment_rows)
        cur.executemany(ZONE_SQL, zones)
        for table, col, ids in (("ref.dim_segment", "segment_id", [s["id"] for s in segments]),
                                ("ref.dim_zone", "zone_id", [z["id"] for z in zones])):
            cur.execute(f"SELECT {col} FROM {table} WHERE NOT ({col} = ANY(%s))", (ids,))
            for (old,) in cur.fetchall():
                print(f"warning: {old} is in {table} but not in the config (kept)")
    print(f"loaded {len(segments)} segments and {len(zones)} zones into ref")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
