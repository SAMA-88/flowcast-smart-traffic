"""Run both baselines on the latest data. Safe to re-run every day.

python -m ml.run_baselines              # reads gold.fact_traffic_15m with your own user
python -m ml.run_baselines --csv x.csv  # offline, same columns as the query in db.py
"""

import argparse

import pandas as pd

from . import config as C
from .baselines import HistoricalAverage, persistence
from .data import build_frame, clean, gap_report, time_split
from .metrics import breakdown, summarize


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", help="read this file instead of the database")
    ap.add_argument("--since", help="only slots from this timestamp on")
    args = ap.parse_args()

    if args.csv:
        raw = pd.read_csv(args.csv)
    else:
        from .db import connect, load_traffic

        with connect() as conn:
            raw = load_traffic(conn, since=args.since)
    if raw.empty:
        raise SystemExit("the traffic table returned no rows.")

    df, info = clean(raw)
    frame = build_frame(df)
    start, end = frame["slot_ts"].min(), frame["slot_ts"].max()
    span_days = (end - start) / pd.Timedelta(days=1)
    print(
        f"Data: {start} -> {end} ({span_days:.1f} days), "
        f"{frame['segment_id'].nunique()} streets, horizon {C.HORIZON_MIN} min"
    )
    print(f"Cleaning: {info}")
    print("\nMissing slots per street:")
    print(gap_report(frame).to_string())

    train, test, test_start = time_split(frame)
    test = test.dropna(subset=["ratio_t", "y"])
    if test.empty:
        raise SystemExit("No usable test rows yet; need more data.")
    hist = HistoricalAverage().fit(train)
    preds = {"persistence": persistence(test), "historical_avg": hist.predict(test)}

    table = summarize(test["y"], preds)
    print(
        f"\nTest from {test_start}: {len(test)} rows "
        f"(train labels: {int(train['y'].notna().sum())}, "
        f"hist. key: {'street+weekday+hour' if hist.use_dow else 'street+hour'}, "
        f"fallbacks: {hist.fallbacks})"
    )
    print(table.round(4).to_string(index=False))

    by_street = breakdown(test, preds, test["segment_id"])
    local_hour = test["target_ts"].dt.tz_convert(C.TZ).dt.hour.rename("target_hour")
    by_hour = breakdown(test, preds, local_hour)
    print("\nMAE per street:\n" + by_street.to_string())
    print("\nMAE per target hour (Cairo):\n" + by_hour.to_string())

    if span_days < 7:
        print("\nNote: under a week of data, so these numbers are only a smoke test.")

    C.OUT_DIR.mkdir(exist_ok=True)
    by_street.to_csv(C.OUT_DIR / "baseline_by_street.csv")
    by_hour.to_csv(C.OUT_DIR / "baseline_by_hour.csv")
    log = table.set_index("model").stack().rename("value").reset_index()
    log["metric"] = log["model"] + "_" + log["level_1"]
    row = {
        "run_at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
        "data_start": start,
        "data_end": end,
        "span_days": round(span_days, 2),
        "horizon_min": C.HORIZON_MIN,
        "n_test": len(test),
        **dict(zip(log["metric"], log["value"].round(5), strict=True)),
    }
    path = C.OUT_DIR / "baseline_log.csv"
    pd.DataFrame([row]).to_csv(path, mode="a", header=not path.exists(), index=False)
    print(f"\nSaved results and one log row to {C.OUT_DIR}/")


if __name__ == "__main__":
    main()
