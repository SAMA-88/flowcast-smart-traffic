"""Nightly backup of the derived data (silver, gold, ref) with pg_dump.

Raw is NOT backed up: TomTom terms allow raw speeds for 24 h only, and silver/gold hold
everything we need (derived values). If the Azure subscription is disabled, restore the latest
file into a new database with scripts/restore_db.py.

Connection comes from the same environment variables as dbt: PG_HOST, PG_USER, PG_PASSWORD,
PG_DATABASE (default flowcast). Needs pg_dump on PATH (PostgreSQL client 16+).

Usage:
    python scripts/backup_db.py --out "C:/Users/<me>/OneDrive/flowcast-backups"
    python scripts/backup_db.py            # default: scripts/out/backups (ignored by git)

Schedule it nightly (e.g. 03:00, after the 02:00 ML job) with Windows Task Scheduler or cron.
Keep --out in a synced folder (OneDrive / Google Drive), not only on the same machine.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

SCHEMAS = ("silver", "gold", "ref")
PREFIX = "flowcast_"
DEFAULT_OUT = Path(__file__).resolve().parent / "out" / "backups"


def pg_env() -> dict[str, str]:
    """Map our PG_* variables to the libpq names pg_dump / pg_restore read."""
    missing = [v for v in ("PG_HOST", "PG_USER", "PG_PASSWORD") if not os.environ.get(v)]
    if missing:
        sys.exit(f"missing environment variables: {', '.join(missing)} (see .env)")
    env = dict(os.environ)
    env.update(
        PGHOST=os.environ["PG_HOST"],
        PGUSER=os.environ["PG_USER"],
        PGPASSWORD=os.environ["PG_PASSWORD"],
        PGDATABASE=os.environ.get("PG_DATABASE", "flowcast"),
        PGSSLMODE=os.environ.get("PG_SSLMODE", "prefer"),
    )
    return env


def prune(out: Path, keep_days: int, now: datetime) -> list[Path]:
    """Delete backups older than keep_days, judged by the date in the file name."""
    removed = []
    cutoff = now - timedelta(days=keep_days)
    for f in out.glob(f"{PREFIX}*.dump"):
        try:
            stamp = datetime.strptime(f.stem.removeprefix(PREFIX), "%Y%m%dT%H%MZ")
        except ValueError:
            continue  # not ours, leave it
        if stamp.replace(tzinfo=UTC) < cutoff:
            f.unlink()
            removed.append(f)
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="backup folder")
    parser.add_argument("--keep-days", type=int, default=14, help="delete older backups")
    args = parser.parse_args()

    if not shutil.which("pg_dump"):
        sys.exit("pg_dump not found on PATH: install the PostgreSQL client tools")

    now = datetime.now(UTC)
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / f"{PREFIX}{now:%Y%m%dT%H%MZ}.dump"
    partial = target.with_suffix(".dump.partial")

    cmd = ["pg_dump", "--format=custom", "--no-owner", "--no-privileges", f"--file={partial}"]
    cmd += [f"--schema={s}" for s in SCHEMAS]
    result = subprocess.run(cmd, env=pg_env(), capture_output=True, text=True)
    if result.returncode != 0:
        partial.unlink(missing_ok=True)
        print(result.stderr.strip(), file=sys.stderr)
        return result.returncode

    partial.replace(target)  # only complete dumps get the .dump name
    size_mb = target.stat().st_size / 1_000_000
    print(f"backup ok: {target} ({size_mb:.1f} MB)")
    for f in prune(args.out, args.keep_days, now):
        print(f"deleted old backup: {f.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
