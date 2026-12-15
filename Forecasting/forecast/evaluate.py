"""Level 2 backtest: every model on the same 6 rolling windows, scored the same way.

For each window the models are trained only on data up to its forecast date (origin).
Output: outputs/level2/level2_comparison.csv (the model comparison table, with bound coverage)
        outputs/level2/level2_by_window.csv, outputs/level2/level2_slices.csv
"""
from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd

from . import config as C
from . import models as M
from .baseline import same_weekday_mean4, seasonal_naive
from .data import Panel, load_panel, load_splits
from .features import build
from .flags import add_flags
from .reconcile import chain_forecast, chain_panel, pick_weight, reconcile

log = logging.getLogger(__name__)
MODELS = ["seasonal_naive", "same_weekday_mean4", "smoothing", "lgbm", "blend", "lgbm_reconciled"]
CHOSEN = "lgbm_reconciled"   # used for flags; confirmed on the backtest table


def _attach_rule(p: Panel, o: int, df: pd.DataFrame, name: str, fn) -> None:
    key = pd.MultiIndex.from_frame(p.series[["store_id", "drug_id"]])
    s = key.get_indexer(pd.MultiIndex.from_frame(df[["store_id", "drug_id"]].astype(str)))
    fc = np.stack([fn(p, o, h) for h in range(1, C.HORIZON + 1)], 1)
    df[name] = fc[s, df.h.to_numpy() - 1]


def forecast_window(p: Panel, o: int, drop_features: tuple[str, ...] = ()) -> tuple[pd.DataFrame, dict]:
    """Train everything on data up to day o and forecast o+1..o+28, with bounds."""
    model, feats, val = M.train_lgbm(p, o, drop_features)
    M.attach_smoothing(p, o - C.HORIZON, val)
    w = M.pick_blend_weight(val)
    val["blend"] = w * val.lgbm + (1 - w) * val.smoothing
    for n in ("seasonal_naive", "same_weekday_mean4"):
        _attach_rule(p, o - C.HORIZON, val, n, seasonal_naive if n == "seasonal_naive" else same_weekday_mean4)

    df = build(p, o)
    df["lgbm"] = M.predict_lgbm(model, feats, df)
    M.attach_smoothing(p, o, df)
    df["blend"] = w * df.lgbm + (1 - w) * df.smoothing
    _attach_rule(p, o, df, "seasonal_naive", seasonal_naive)
    _attach_rule(p, o, df, "same_weekday_mean4", same_weekday_mean4)

    # chain-level reconciliation: store forecasts scaled to add up to the chosen chain total
    cp = chain_panel(p)
    top_val = chain_forecast(p, cp, o - C.HORIZON)
    w_rec = pick_weight(val, "lgbm", top_val)
    val["lgbm_reconciled"] = reconcile(val, "lgbm", top_val, w_rec)
    top = chain_forecast(p, cp, o)
    df["lgbm_reconciled"] = reconcile(df, "lgbm", top, w_rec)
    df = df.merge(top.rename(columns={"top_down": "chain_top_down"}), on=["drug_id", "sale_date"], how="left")

    for n in MODELS:
        b = M.fit_bounds(val, n)
        df[f"{n}_low"], df[f"{n}_high"] = M.apply_bounds(df[n].to_numpy(), b)
    add_flags(df, CHOSEN)
    info = {"origin": str(p.days[o].date()), "blend_weight_lgbm": w, "reconcile_weight_bottom_up": w_rec,
            "best_iteration": model.best_iteration, "features": feats}
    imp = pd.Series(model.feature_importance("gain"), index=feats).sort_values(ascending=False)
    info["top_features"] = (imp / imp.sum()).round(4).head(15).to_dict()
    return df, info


def score(df: pd.DataFrame, models: list[str] = MODELS) -> dict:
    d = df[df.y.notna()]
    out = {}
    for n in models:
        out[f"{n}_wape"] = M.wape(d.y, d[n])
        if f"{n}_low" in d:
            out[f"{n}_coverage"] = float(((d.y >= d[f"{n}_low"]) & (d.y <= d[f"{n}_high"])).mean())
    return out


SLICES = {
    "all rows": lambda d: np.ones(len(d), bool),
    "promo days": lambda d: d.promo.to_numpy(),
    "holidays": lambda d: d.is_holiday.to_numpy(),
    "drugs that respond to illness": lambda d: d.illness_now.notna().to_numpy(),
    "short history (<90 days)": lambda d: (d.history_days < 90).to_numpy(),
    "after a recent stock-out": lambda d: (d.days_since_stockout <= 7).to_numpy(),
    "slow sellers (<1 unit/day)": lambda d: (d.mean_91 < 1).to_numpy(),
}


def slice_table(all_df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for name, f in SLICES.items():
        m = f(all_df)
        d = all_df[m & all_df.y.notna().to_numpy()]
        if len(d) == 0:
            continue
        rows.append({"slice": name, "rows": len(d), "units": int(d.y.sum()),
                     **{n: round(M.wape(d.y, d[n]), 3) for n in MODELS}})
    return pd.DataFrame(rows)


def run(windows: list[dict] | None = None) -> pd.DataFrame:
    p = load_panel()
    windows = windows or load_splits()["backtest"]
    C.OUT_LEVEL2.mkdir(parents=True, exist_ok=True)
    C.OUT_LEVEL3.mkdir(parents=True, exist_ok=True)
    frames, per_window, infos = [], [], []
    for w in windows:
        o = p.day(w["origin"])
        df, info = forecast_window(p, o)
        frames.append(df)
        infos.append(info)
        per_window.append({"origin": w["origin"], **{k: round(v, 4) for k, v in score(df).items()}})
        log.info("window %s: %s", w["origin"], per_window[-1])
    all_df = pd.concat(frames, ignore_index=True)
    all_df.drop(columns=[c for c in all_df.columns if c not in
                         ["store_id", "drug_id", "origin", "sale_date", "h", "y", "target_censored",
                          "target_open", "promo", "is_holiday", "history_days", "mean_91",
                          "days_since_stockout", "illness_now", "chain_top_down", "dont_trust", "reason"] + MODELS
                         + [f"{n}_{s}" for n in MODELS for s in ("low", "high")]]
                ).to_parquet(C.OUT_LEVEL2 / "level2_predictions.parquet", index=False)

    tot = score(all_df)
    table = pd.DataFrame([{"model": n, "WAPE": round(tot[f"{n}_wape"], 3),
                           "vs baseline": f"{(1 - tot[f'{n}_wape'] / tot['seasonal_naive_wape']) * 100:+.1f}%"
                           .replace("+-", "-"),
                           "inside 80% bounds": f"{tot[f'{n}_coverage'] * 100:.1f}%"} for n in MODELS])
    table.to_csv(C.OUT_LEVEL2 / "level2_comparison.csv", index=False)
    pd.DataFrame(per_window).to_csv(C.OUT_LEVEL2 / "level2_by_window.csv", index=False)
    slice_table(all_df).to_csv(C.OUT_LEVEL2 / "level2_slices.csv", index=False)
    by_h = pd.DataFrame({n: all_df[all_df.y.notna()].groupby("h").apply(
        lambda d, n=n: M.wape(d.y, d[n]), include_groups=False) for n in MODELS}).round(4)
    by_h.to_csv(C.OUT_LEVEL2 / "level2_wape_by_forecast_day.csv")
    (C.OUT_LEVEL2 / "level2_model_info.json").write_text(json.dumps(infos, indent=2))
    chain_table(all_df).to_csv(C.OUT_LEVEL3 / "level3_chain_totals.csv", index=False)
    flag_table(all_df).to_csv(C.OUT_LEVEL3 / "level3_flags.csv", index=False)
    log.info("model comparison (6 backtest windows):\n%s", table.to_string(index=False))
    return table


def chain_table(all_df: pd.DataFrame) -> pd.DataFrame:
    """Accuracy of the chain-wide total per drug and day: bottom-up sum vs direct chain forecast vs reconciled."""
    d = all_df[all_df.y.notna()]
    g = d.groupby(["origin", "drug_id", "sale_date"], observed=True).agg(
        actual=("y", "sum"), bottom_up=("lgbm", "sum"), reconciled=("lgbm_reconciled", "sum"),
        top_down=("chain_top_down", "first")).reset_index()
    return pd.DataFrame([{"chain total from": k, "WAPE (drug x day, whole chain)": round(M.wape(g.actual, g[c]), 4)}
                         for k, c in (("sum of store forecasts (bottom-up)", "bottom_up"),
                                      ("direct chain forecast (top-down)", "top_down"),
                                      ("reconciled (what we use)", "reconciled"))])


def flag_table(all_df: pd.DataFrame) -> pd.DataFrame:
    """Are flagged forecasts really worse? WAPE of flagged vs unflagged rows, and per reason."""
    d = all_df[all_df.y.notna()]
    rows = [{"group": "not flagged", "share of rows": (~d.dont_trust).mean(), "WAPE": M.wape(d.y[~d.dont_trust], d[CHOSEN][~d.dont_trust])},
            {"group": "flagged (any reason)", "share of rows": d.dont_trust.mean(), "WAPE": M.wape(d.y[d.dont_trust], d[CHOSEN][d.dont_trust])}]
    for r in ("new", "stock-outs", "erratic", "wide range"):
        m = d.reason.str.contains(r, regex=False)
        if m.any():
            rows.append({"group": f"flagged: {r}", "share of rows": m.mean(), "WAPE": M.wape(d.y[m], d[CHOSEN][m])})
    out = pd.DataFrame(rows)
    out["share of rows"] = (out["share of rows"] * 100).round(1).astype(str) + "%"
    out["WAPE"] = out["WAPE"].round(3)
    return out
