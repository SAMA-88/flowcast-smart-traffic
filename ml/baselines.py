"""Baseline 1: persistence. Baseline 2: historical average."""

import pandas as pd

from . import config as C


def persistence(df):
    """Next value = last value: the ratio in an hour equals the ratio now."""
    return df["ratio_t"].to_numpy()


class HistoricalAverage:
    """Mean ratio of the street at the same local hour as the *target* time.
    Uses (street, weekday, hour) once the training data spans enough days."""

    def __init__(self, tz=C.TZ, min_days_for_dow=C.MIN_DAYS_FOR_DOW, use_dow=None):
        self.tz, self.min_days, self.use_dow = tz, min_days_for_dow, use_dow
        self.fallbacks = 0

    def _keys(self, df):
        local = df["target_ts"].dt.tz_convert(self.tz)
        keys = pd.DataFrame(
            {"segment_id": df["segment_id"].to_numpy(), "hour": local.dt.hour.to_numpy()},
            index=df.index,
        )
        if self.use_dow:
            keys["dow"] = local.dt.day_of_week.to_numpy()
        return keys

    def fit(self, train):
        train = train.dropna(subset=["y"])
        if train.empty:
            raise ValueError("No training rows with a label; need more data.")
        days = (train["target_ts"].max() - train["target_ts"].min()) / pd.Timedelta(days=1)
        if self.use_dow is None:
            self.use_dow = days >= self.min_days
        keys = self._keys(train)
        self.cols = list(keys.columns)
        data = keys.assign(y=train["y"].to_numpy())
        self.by_key = data.groupby(self.cols)["y"].mean()
        self.by_street = data.groupby("segment_id")["y"].mean()
        self.overall = float(data["y"].mean())
        return self

    def predict(self, df):
        keys = self._keys(df)
        idx = pd.MultiIndex.from_frame(keys[self.cols])
        pred = pd.Series(self.by_key.reindex(idx).to_numpy(), index=df.index)
        miss = pred.isna()
        self.fallbacks = int(miss.sum())
        if miss.any():  # unseen (street, hour): use the street mean
            pred[miss] = df.loc[miss, "segment_id"].map(self.by_street)
            pred = pred.fillna(self.overall)  # unseen street: overall mean
        return pred.to_numpy()
