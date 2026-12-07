import numpy as np
import pandas as pd


def mae(y, yhat):
    return float(np.mean(np.abs(np.asarray(y) - np.asarray(yhat))))


def rmse(y, yhat):
    return float(np.sqrt(np.mean((np.asarray(y) - np.asarray(yhat)) ** 2)))


def skill(model_mae, baseline_mae):
    """1 - MAE_model / MAE_baseline. Above 0 = better than the baseline."""
    if baseline_mae == 0:
        return float("nan")
    return 1 - model_mae / baseline_mae


def summarize(y, preds, reference="persistence"):
    rows = []
    ref_mae = mae(y, preds[reference])
    for name, yhat in preds.items():
        m = mae(y, yhat)
        rows.append(
            {
                "model": name,
                "mae": m,
                "rmse": rmse(y, yhat),
                f"skill_vs_{reference}": skill(m, ref_mae),
            }
        )
    return pd.DataFrame(rows)


def breakdown(df, preds, by):
    """MAE per group (street or hour) for every baseline."""
    out = {}
    for name, yhat in preds.items():
        err = (df["y"] - pd.Series(yhat, index=df.index)).abs()
        out[name] = err.groupby(by).mean()
    return pd.DataFrame(out).round(4)
