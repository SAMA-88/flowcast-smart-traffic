"""Read gold.fact_traffic_15m with your own Postgres user (never the admin).

Uses the same PG_* variables as scripts/load_reference.py (see .env.example).
Load them first:  set -a; source .env; set +a
"""

import os
import sys

import pandas as pd

from . import config as C

ADMIN_USERS = {"flowcastadmin"}  # team rule: everyone connects with their own user
# gold name AS the name used in ml/
COLUMNS = """slot_ts, segment_id,
    congestion_ratio AS ratio_congestion,
    confidence,
    is_road_closed AS road_closure,
    lag_minutes"""


def connect():
    missing = [v for v in ("PG_HOST", "PG_USER", "PG_PASSWORD") if not os.environ.get(v)]
    if missing:
        sys.exit(f"missing environment variables: {', '.join(missing)} (see .env.example)")
    if os.environ["PG_USER"].lower() in ADMIN_USERS:
        if os.environ.get("ML_ALLOW_ADMIN") != "1":
            sys.exit(
                "PG_USER is the admin user. Use your own personal user (see .env.example), "
                "or set ML_ALLOW_ADMIN=1 to knowingly use it for read-only work."
            )
        print("warning: connected as the admin user (read-only queries only)", file=sys.stderr)
    import psycopg

    return psycopg.connect(
        host=os.environ["PG_HOST"],
        port=int(os.environ.get("PG_PORT", "5432")),
        user=os.environ["PG_USER"],
        password=os.environ["PG_PASSWORD"],
        dbname=os.environ.get("PG_DATABASE", "flowcast"),
        sslmode=os.environ.get("PG_SSLMODE", "require"),
        connect_timeout=10,
    )


def load_traffic(conn, since=None):
    sql = f"SELECT {COLUMNS} FROM {C.TRAFFIC_TABLE}"
    params = ()
    if since:
        sql += " WHERE slot_ts >= %s"
        params = (since,)
    sql += " ORDER BY segment_id, slot_ts"
    with conn.cursor() as cur:
        cur.execute(sql, params)
        columns = [d.name for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=columns)
