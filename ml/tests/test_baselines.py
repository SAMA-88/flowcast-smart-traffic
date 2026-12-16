import numpy as np
import pandas as pd
import pytest

from ml import config as C
from ml.baselines import HistoricalAverage, persistence
from ml.data import build_frame, clean, time_split
from ml.metrics import mae, skill

START = pd.Timestamp("2026-12-01 00:00", tz="UTC")


def make(streets=("S01",), slots=96 * 3, drop=(), fn=None):
    rows = []
    for s in streets:
        for i in range(slots):
            if (s, i) in drop:
                continue
            ts = START + pd.Timedelta(minutes=15 * i)
            ratio = fn(s, ts) if fn else 0.5 + 0.001 * i
            rows.append({"segment_id": s, "slot_ts": ts, "ratio_congestion": ratio})
    return pd.DataFrame(rows)


def test_label_is_matched_by_time_not_row_position():
    df = make(slots=10, drop={("S01", 3)})  # slot 3 never arrived
    frame = build_frame(df, horizon_min=30).set_index("slot_ts")
    readings = df.set_index("slot_ts")["ratio_congestion"]

    def r(i):
        return readings.loc[START + pd.Timedelta(minutes=15 * i)]

    assert frame.loc[START, "y"] == pytest.approx(r(2))
    assert np.isnan(frame.loc[START + pd.Timedelta(minutes=15), "y"])  # target slot 3 missing
    assert np.isnan(frame.loc[START + pd.Timedelta(minutes=45), "ratio_t"])  # the gap itself


def test_split_has_no_overlap_between_train_labels_and_test():
    frame = build_frame(make(streets=("S01", "S02")))
    train, test, test_start = time_split(frame)
    assert train["target_ts"].max() < test_start
    assert test["slot_ts"].min() >= test_start
    assert len(train) > 0 and len(test) > 0


def test_persistence_is_perfect_on_constant_series():
    frame = build_frame(make(fn=lambda s, ts: 0.7)).dropna(subset=["ratio_t", "y"])
    assert mae(frame["y"], persistence(frame)) == pytest.approx(0)


def test_historical_average_uses_target_hour_in_cairo_time():
    # ratio depends on the Cairo hour of the slot
    def fn(street, ts):
        return 0.2 + 0.02 * ts.tz_convert(C.TZ).hour

    frame = build_frame(make(slots=96 * 4, fn=fn))
    train, test, _ = time_split(frame)
    test = test.dropna(subset=["ratio_t", "y"])
    hist = HistoricalAverage().fit(train)
    assert hist.use_dow is False  # under 14 days
    assert mae(test["y"], hist.predict(test)) == pytest.approx(0, abs=1e-9)


def test_historical_average_falls_back_for_unseen_street():
    frame = build_frame(make(streets=("S01", "S02")))
    train, test, _ = time_split(frame)
    hist = HistoricalAverage().fit(train[train["segment_id"] == "S01"])
    pred = hist.predict(test.dropna(subset=["y"]))
    assert not np.isnan(pred).any()
    assert hist.fallbacks > 0


def test_switches_to_weekday_key_with_enough_days():
    frame = build_frame(make(slots=96 * 20))
    train, _, _ = time_split(frame)
    assert HistoricalAverage().fit(train).use_dow is True


def test_filters_turn_bad_readings_into_gaps(monkeypatch):
    df = make(slots=8)
    df["confidence"] = 0.9
    df.loc[2, "confidence"] = 0.3
    monkeypatch.setattr(C, "MIN_CONFIDENCE", 0.7)
    cleaned, info = clean(df)
    assert info["filtered"] == 1 and cleaned["ratio_congestion"].isna().sum() == 1


def test_skill_score():
    assert skill(0.07, 0.10) == pytest.approx(0.30)
    assert skill(0.04, 0.038) < 0


def test_empty_tail_rows_do_not_swallow_the_test_window():
    # gold-style data: the collector stopped, but the calendar keeps going as empty rows
    df = make(slots=96 * 3)
    tail = make(slots=96 * 2).assign(
        slot_ts=lambda d: d["slot_ts"] + pd.Timedelta(days=3), ratio_congestion=np.nan
    )
    cleaned, info = clean(pd.concat([df, tail], ignore_index=True))
    assert info["outside_data_span"] == len(tail)
    assert cleaned["slot_ts"].max() == df["slot_ts"].max()
    frame = build_frame(cleaned)
    _, test, _ = time_split(frame)
    assert test.dropna(subset=["ratio_t", "y"]).shape[0] > 0


def test_all_empty_data_is_an_error():
    df = make(slots=8).assign(ratio_congestion=np.nan)
    with pytest.raises(ValueError, match="no readings"):
        clean(df)
