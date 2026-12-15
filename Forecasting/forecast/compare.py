"""Level 2 comparison of every model, on the same 6 backtest windows.

Reads
  outputs/level2_predictions.parquet   the in-house models from `python -m forecast level2`
  outputs/backtest/<model>.parquet     any other model: store_id, drug_id, origin, sale_date, forecast,
                                       and optionally part ("test" / "val") and y. Rows with part="val" (the 28 days
                                       before each window) are used to fit that model's 80% range.
Writes
  outputs/level2_all_models.csv            one row per model: WAPE, gain over the baseline, bias, chain-day WAPE,
                                           share of actuals inside the 80% range
  outputs/level2_all_models_by_window.csv  WAPE per model and window

To add a model, drop its file in outputs/backtest/ and run `python -m forecast compare`.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C
from . import models as M

KEYS = ["store_id", "drug_id", "origin", "sale_date"]
IN_HOUSE = ["seasonal_naive", "same_weekday_mean4", "smoothing", "lgbm", "blend", "lgbm_reconciled"]
# models averaged with equal weights (no weights tuned on the backtest windows)
MIXES = {"mix_nn2_gru_lgb": ["nn2_raw56_ens", "seq_gru", "lgb_l1_sales"]}

ABOUT = {
    "seasonal_naive": "baseline: same weekday last week",
    "same_weekday_mean4": "mean of the last 4 same weekdays",
    "smoothing": "exponential smoothing per series",
    "lgbm": "LightGBM, mean demand (tweedie)",
    "blend": "LightGBM + smoothing",
    "lgbm_reconciled": "LightGBM scaled to chain totals",
    "lgb_tweedie_sales": "LightGBM, mean sales",
    "lgb_l1_demand": "LightGBM, median demand",
    "lgb_l1_sales": "LightGBM, median sales",
    "lgb_l1_sales_small": "LightGBM, median sales, smaller trees",
    "lgb_l1_sales_dense": "LightGBM, median sales, weekly training origins",
    "xgb_median_sales": "XGBoost, median sales",
    "cat_median_sales": "CatBoost, median sales",
    "nn_median_sales": "neural net (MLP + embeddings), median sales",
    "nn_median_sales_s2": "same neural net, another seed",
    "nn2_raw_ens": "neural net v2: + raw last 28 days, 5 seeds",
    "nn2_raw56_ens": "neural net v2: + raw last 56 days, 5 seeds",
    "seq_gru": "GRU sequence model over the last 112 days",
    "seq_transformer": "Transformer sequence model over the last 112 days",
    "autoets": "ETS (statsforecast)", "autotheta": "Theta", "crostonsba": "Croston SBA (intermittent)",
    "tsb": "TSB (intermittent)", "adida": "ADIDA (intermittent)", "imapa": "IMAPA (intermittent)",
    "autoarima": "ARIMA",
    "nhits": "N-HiTS (neuralforecast)", "tide": "TiDE", "tft": "Temporal Fusion Transformer",
    "chronos_bolt_base": "Chronos-Bolt base, pre-trained, zero-shot",
    "chronos_bolt_small": "Chronos-Bolt small, pre-trained, zero-shot",
    "mix_nn2_gru_lgb": "equal mix: neural net v2 (56 d) + GRU + LightGBM median",
}


def _norm(d: pd.DataFrame) -> pd.DataFrame:
    for c in ("store_id", "drug_id"):
        d[c] = d[c].astype(str)
    d["origin"] = pd.to_datetime(d["origin"].astype(str).str[:10])
    d["sale_date"] = pd.to_datetime(d["sale_date"])
    return d


def _load():
    base = _norm(pd.read_parquet(C.OUT / "level2_predictions.parquet",
                                 columns=KEYS + ["y"] + IN_HOUSE + [f"{m}_{s}" for m in IN_HOUSE for s in ("low", "high")]))
    base = base[base.y.notna()].reset_index(drop=True)
    test, val = {}, {}
    for f in sorted((C.OUT / "backtest").glob("*.parquet")):
        d = _norm(pd.read_parquet(f))
        part = d["part"] if "part" in d else pd.Series("test", index=d.index)
        test[f.stem] = d[part == "test"]
        if (part == "val").any():
            val[f.stem] = d[part == "val"]
    for name, parts in MIXES.items():
        if all(p in test for p in parts):
            test[name] = _mix([test[p] for p in parts])
            if all(p in val for p in parts):
                val[name] = _mix([val[p] for p in parts])
    return base, test, val


def _mix(frames):
    out = frames[0][KEYS + ["y"]].copy() if "y" in frames[0] else frames[0][KEYS].copy()
    out = out.merge(frames[0][KEYS + ["forecast"]].rename(columns={"forecast": "f0"}), on=KEYS)
    for i, f in enumerate(frames[1:], 1):
        out = out.merge(f[KEYS + ["forecast"]].rename(columns={"forecast": f"f{i}"}), on=KEYS)
    out["forecast"] = out[[f"f{i}" for i in range(len(frames))]].mean(1)
    return out.drop(columns=[f"f{i}" for i in range(len(frames))])


def _scores(df: pd.DataFrame, col: str, low=None, high=None) -> dict:
    y, f = df.y.to_numpy(), df[col].to_numpy()
    chain = df.groupby(["origin", "sale_date"])[["y", col]].sum()
    out = {"WAPE": np.abs(f - y).sum() / y.sum(), "bias": f.sum() / y.sum() - 1,
           "chain_day_WAPE": np.abs(chain[col] - chain.y).sum() / chain.y.sum()}
    if low is not None:
        out["inside_80pct_range"] = ((y >= low) & (y <= high)).mean()
    return out


def run() -> pd.DataFrame:
    base, test, val = _load()
    rows, by_window = [], []
    frames = {m: base.assign(forecast=base[m]) for m in IN_HOUSE}
    for name, d in test.items():
        frames[name] = base[KEYS + ["y"]].merge(d[KEYS + ["forecast"]], on=KEYS, how="inner")
    for name, d in frames.items():
        if len(d) < 0.99 * len(base):
            print(f"skipping {name}: covers {len(d)} of {len(base)} rows")
            continue
        low = high = None
        if name in IN_HOUSE:
            low, high = d[f"{name}_low"].to_numpy(), d[f"{name}_high"].to_numpy()
        elif name in val:
            v = val[name]
            parts = []
            for o, g in d.groupby("origin"):
                vb = v[v.origin == o].dropna(subset=["y"]).rename(columns={"forecast": "f"})
                lo, hi = M.apply_bounds(g.forecast.to_numpy(), M.fit_bounds(vb, "f"))
                parts.append(pd.DataFrame({"i": g.index, "lo": lo, "hi": hi}))
            b = pd.concat(parts).set_index("i").loc[d.index]
            low, high = b.lo.to_numpy(), b.hi.to_numpy()
        rows.append({"model": name, "about": ABOUT.get(name, ""), **_scores(d, "forecast", low, high)})
        for o, g in d.groupby("origin"):
            by_window.append({"model": name, "origin": o.date(),
                              "WAPE": np.abs(g.forecast - g.y).sum() / g.y.sum()})
    t = pd.DataFrame(rows)
    base_wape = t.loc[t.model == "seasonal_naive", "WAPE"].iloc[0]
    t.insert(3, "better_than_baseline", 1 - t.WAPE / base_wape)
    t = t.sort_values("WAPE").round(4)
    t.to_csv(C.OUT / "level2_all_models.csv", index=False)
    w = pd.DataFrame(by_window).pivot(index="model", columns="origin", values="WAPE").round(4)
    w.loc[t.model].to_csv(C.OUT / "level2_all_models_by_window.csv")
    print(t.to_string(index=False))
    return t
