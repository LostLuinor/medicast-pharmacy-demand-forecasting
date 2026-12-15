"""Level 3 checks for the final model (the mix in forecast/predict.py), on the same 6 backtest windows.

Uses the backtest forecasts that already exist, so nothing is retrained:
  outputs/backtest/<model>.parquet           the three mixed models (test and validation months)
  outputs/level2/level2_predictions.parquet  the average-demand LightGBM ("expected") and the baseline
Writes
  outputs/level3/level3_chain_totals.csv  how well store numbers add up to chain totals (chain-day and drug x day)
  outputs/level3/level3_flags.csv         how much worse the "don't trust" forecasts are
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C
from . import models as M
from .data import load_panel
from .features import origin_features
from .flags import RULES, add_flags
from .predict import MIX

KEYS = ["store_id", "drug_id", "origin", "sale_date"]


def _norm(d: pd.DataFrame) -> pd.DataFrame:
    for c in ("store_id", "drug_id"):
        d[c] = d[c].astype(str)
    d["origin"] = pd.to_datetime(d["origin"].astype(str).str[:10])
    d["sale_date"] = pd.to_datetime(d["sale_date"])
    return d


def _mix(part: str) -> pd.DataFrame:
    out = None
    for name in MIX:
        d = _norm(pd.read_parquet(C.OUT / "backtest" / f"{name}.parquet"))
        d = d[d.part == part][KEYS + ["y", "forecast"]].rename(columns={"forecast": name})
        out = d if out is None else out.merge(d.drop(columns="y"), on=KEYS)
    out["mix"] = out[list(MIX)].mean(1)
    return out[KEYS + ["y", "mix"]]


def _wape(y, f) -> float:
    return float(np.abs(f - y).sum() / y.sum())


def run() -> tuple[pd.DataFrame, pd.DataFrame]:
    p = load_panel()
    base = _norm(pd.read_parquet(C.OUT_LEVEL2 / "level2_predictions.parquet",
                                 columns=KEYS + ["y", "lgbm", "seasonal_naive"]))
    base = base[base.y.notna()].rename(columns={"lgbm": "expected"})
    df = base.merge(_mix("test").drop(columns="y"), on=KEYS)
    val = _mix("val")

    key = pd.MultiIndex.from_frame(p.series[["store_id", "drug_id"]].astype(str))
    parts = []
    for o, g in df.groupby("origin"):
        g = g.copy()
        lo, hi = M.apply_bounds(g.mix.to_numpy(), M.fit_bounds(val[val.origin == o].dropna(subset=["y"]), "mix"))
        g["mix_low"], g["mix_high"] = lo, hi
        f = origin_features(p, p.day(o))
        si = key.get_indexer(pd.MultiIndex.from_frame(g[["store_id", "drug_id"]]))
        for c in ("history_days", "stockout_share_28", "std_28", "mean_28"):
            g[c] = f[c][si]
        parts.append(add_flags(g, "mix"))
    df = pd.concat(parts, ignore_index=True)

    # chain totals: the store numbers that add up are the expected (average) demand
    rows = []
    for level, by in (("chain x day", ["origin", "sale_date"]), ("drug x chain x day", ["origin", "drug_id", "sale_date"])):
        a = df.groupby(by)[["y", "expected", "mix", "seasonal_naive"]].sum()
        rows.append({"level": level,
                     "sum of store expected demand (used)": _wape(a.y, a.expected),
                     "sum of store mix forecasts": _wape(a.y, a.mix),
                     "baseline": _wape(a.y, a.seasonal_naive)})
    chain = pd.DataFrame(rows).round(4)

    # flags: share of forecasts and their WAPE, per reason
    fl = [{"group": "not flagged", "share_of_rows": float((~df.dont_trust).mean()),
           "WAPE": _wape(df.y[~df.dont_trust], df.mix[~df.dont_trust])},
          {"group": "flagged (any reason)", "share_of_rows": float(df.dont_trust.mean()),
           "WAPE": _wape(df.y[df.dont_trust], df.mix[df.dont_trust])}]
    for name in RULES:
        m = df.reason.str.contains(name, regex=False)
        fl.append({"group": name, "share_of_rows": float(m.mean()), "WAPE": _wape(df.y[m], df.mix[m])})
    flags = pd.DataFrame(fl).round(4)

    C.OUT_LEVEL3.mkdir(parents=True, exist_ok=True)
    chain.to_csv(C.OUT_LEVEL3 / "level3_chain_totals.csv", index=False)
    flags.to_csv(C.OUT_LEVEL3 / "level3_flags.csv", index=False)
    cover = float(((df.y >= df.mix_low) & (df.y <= df.mix_high)).mean())
    print(f"mix WAPE {_wape(df.y, df.mix):.4f}, inside the 80% range {cover:.1%}")
    print(chain.to_string(index=False))
    print(flags.to_string(index=False))
    return chain, flags
