"""Restore a backup made by scripts/backup_db.py into a PostgreSQL database.

Use it for plan B (subscription disabled: restore into the backup subscription) or to give a
teammate real data on their local Docker Postgres.

The target database must already have the extensions and the raw/ref DDL:
    psql -f infra/sql/001_raw_tables.sql      (then run this script)

Connection: PG_HOST, PG_USER, PG_PASSWORD, PG_DATABASE of the TARGET database.

Usage:
    python scripts/restore_db.py --from "C:/Users/<me>/OneDrive/flowcast-backups"   # latest file
    python scripts/restore_db.py --file path/to/flowcast_20261126T0300Z.dump
    python scripts/restore_db.py --from <folder> --yes                              # no prompt
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from backup_db import DEFAULT_OUT, PREFIX, SCHEMAS, pg_env


def latest(folder: Path) -> Path:
    # File names are flowcast_<UTC timestamp>.dump, so name order = time order.
    dumps = sorted(folder.glob(f"{PREFIX}*.dump"))
    if not dumps:
        sys.exit(f"no {PREFIX}*.dump files in {folder}")
    return dumps[-1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--file", type=Path, help="one backup file")
    src.add_argument("--from", dest="folder", type=Path, default=DEFAULT_OUT,
                     help="folder: restore its latest backup")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args()

    if not shutil.which("pg_restore"):
        sys.exit("pg_restore not found on PATH: install the PostgreSQL client tools")

    dump = args.file or latest(args.folder)
    env = pg_env()
    where = f"{env['PGUSER']}@{env['PGHOST']}/{env['PGDATABASE']}"
    print(f"restore {dump.name} -> {where}")
    print(f"this REPLACES the tables in schemas: {', '.join(SCHEMAS)}")
    if not args.yes and input("type 'restore' to continue: ").strip() != "restore":
        print("cancelled")
        return 1

    cmd = ["pg_restore", "--clean", "--if-exists", "--no-owner", "--no-privileges",
           "--exit-on-error", f"--dbname={env['PGDATABASE']}", str(dump)]
    result = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stderr.strip(), file=sys.stderr)
        return result.returncode
    print("restore ok. Next: dbt build --target prod, then check gold row counts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
