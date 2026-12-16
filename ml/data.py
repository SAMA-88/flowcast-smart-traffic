"""Clean traffic rows, build the full slot calendar, attach the target, split by time."""

import numpy as np
import pandas as pd

from . import config as C

REQUIRED = ["slot_ts", "segment_id", "ratio_congestion"]
FREQ = f"{C.SLOT_MIN}min"


def clean(df):
    """Return (clean_df, info). Bad-quality readings become missing, not deleted,
    so they count as gaps for lags and labels alike."""
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"data is missing columns: {missing}")
    df = df.copy()
    for col in ("ratio_congestion", "confidence", "lag_minutes"):
        if col in df:  # Postgres numeric arrives as Decimal
            df[col] = pd.to_numeric(df[col], errors="coerce")
    ts = pd.to_datetime(df["slot_ts"], utc=True)
    df["slot_ts"] = ts.dt.floor(FREQ)
    info = {"off_grid": int((ts != df["slot_ts"]).sum())}

    # Gold keeps empty calendar rows up to "now". If the collector stops (TomTom out of
    # credits), that is a long empty tail which would swallow the test window.
    seen = df.loc[df["ratio_congestion"].notna(), "slot_ts"]
    if seen.empty:
        raise ValueError("no readings in the data (every ratio_congestion is empty)")
    in_span = (df["slot_ts"] >= seen.min()) & (df["slot_ts"] <= seen.max())
    info["outside_data_span"] = int((~in_span).sum())
    df = df[in_span]

    before = len(df)
    df = df.sort_values(["segment_id", "slot_ts"]).drop_duplicates(
        ["segment_id", "slot_ts"], keep="last"
    )
    info["duplicates"] = before - len(df)

    bad = pd.Series(False, index=df.index)
    if C.MIN_CONFIDENCE is not None and "confidence" in df:
        bad |= df["confidence"] < C.MIN_CONFIDENCE
    if C.MAX_LAG_MINUTES is not None and "lag_minutes" in df:
        bad |= df["lag_minutes"] > C.MAX_LAG_MINUTES
    if C.DROP_ROAD_CLOSURE and "road_closure" in df:
        bad |= df["road_closure"].fillna(False).astype(bool)
    df.loc[bad, "ratio_congestion"] = np.nan
    info["filtered"] = int(bad.sum())
    return df, info


def build_frame(df, horizon_min=C.HORIZON_MIN):
    """One row per street per slot over the whole time range (missing slots are
    NaN rows). The target is the ratio `horizon_min` later, found by time, so a
    gap can never pair a row with a reading from the wrong moment."""
    steps = horizon_min // C.SLOT_MIN
    idx = pd.date_range(df["slot_ts"].min(), df["slot_ts"].max(), freq=FREQ)
    streets = sorted(df["segment_id"].unique())
    calendar = pd.MultiIndex.from_product([streets, idx], names=["segment_id", "slot_ts"])
    ratio = df.set_index(["segment_id", "slot_ts"])["ratio_congestion"].reindex(calendar)
    frame = ratio.rename("ratio_t").reset_index()
    frame["y"] = frame.groupby("segment_id")["ratio_t"].shift(-steps)
    frame["target_ts"] = frame["slot_ts"] + pd.Timedelta(minutes=horizon_min)
    return frame


def gap_report(frame):
    """Missing slots per street (open point 2 in the design doc)."""
    g = frame.groupby("segment_id")["ratio_t"].agg(
        expected="size", present=lambda s: int(s.notna().sum())
    )
    g["missing"] = g["expected"] - g["present"]
    g["missing_pct"] = (100 * g["missing"] / g["expected"]).round(1)
    return g


def time_split(frame, test_days=C.TEST_DAYS, test_frac=C.TEST_FRAC):
    """Test = the last stretch of time. Train keeps only rows whose label lands
    before the test starts, so the horizon acts as the gap at the boundary."""
    start, end = frame["slot_ts"].min(), frame["slot_ts"].max()
    test_span = min(pd.Timedelta(days=test_days), (end - start) * test_frac)
    test_start = (end - test_span).ceil(FREQ)
    train = frame[frame["target_ts"] < test_start]
    test = frame[frame["slot_ts"] >= test_start]
    return train, test, test_start
