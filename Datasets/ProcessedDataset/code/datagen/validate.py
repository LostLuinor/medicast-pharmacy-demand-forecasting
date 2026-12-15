"""Sanity report on the generated history. Never reads the sealed test window."""
from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd

from . import config as C

log = logging.getLogger(__name__)


def seasonal_naive_wape(hist: pd.DataFrame, origin: pd.Timestamp, start: pd.Timestamp, end: pd.Timestamp) -> float:
    """Forecast each day with the same weekday of the last full week before the origin."""
    last_week = hist[(hist.sale_date > origin - pd.Timedelta(days=7)) & (hist.sale_date <= origin)]
    last_week = last_week.assign(dow=last_week.sale_date.dt.dayofweek)[["store_id", "drug_id", "dow", "units_sold"]]
    win = hist[(hist.sale_date >= start) & (hist.sale_date <= end)]
    win = win.assign(dow=win.sale_date.dt.dayofweek).merge(
        last_week.rename(columns={"units_sold": "fc"}), on=["store_id", "drug_id", "dow"], how="left")
    win["fc"] = win["fc"].fillna(0)
    return float(np.abs(win.units_sold - win.fc).sum() / win.units_sold.sum())


def validate() -> dict:
    hist = pd.read_parquet(C.PROCESSED / "sales_history.parquet")
    truth = pd.read_parquet(C.TRUTH / "latent_demand.parquet")
    truth = truth[truth.sale_date < C.TEST_START]
    drugs = pd.read_parquet(C.PROCESSED / "drugs.parquet")
    params = {p["drug_id"]: p for p in json.loads((C.TRUTH / "drug_params.json").read_text())}
    splits = json.loads(C.SPLITS.read_text())

    h = hist.sort_values(["store_id", "drug_id", "sale_date"]).reset_index(drop=True)
    prev_close = h.groupby(["store_id", "drug_id"]).closing_stock.shift(1)
    zero_stock_day = h.is_open & (prev_close == 0)
    t = truth.set_index(["store_id", "drug_id", "sale_date"]).loc[
        pd.MultiIndex.from_frame(h[["store_id", "drug_id", "sale_date"]])]
    latent = t.latent_demand.to_numpy()
    lost = np.where(h.is_open, latent - h.units_sold.to_numpy(), 0)
    regime = h.drug_id.map(lambda d: params[d]["regime"])

    rep = {
        "rows_total_incl_sealed": int(len(hist) + len(pd.read_parquet(C.PROCESSED / "test_inputs.parquet"))),
        "rows_history": int(len(hist)),
        "stores": int(hist.store_id.nunique()), "drugs": int(hist.drug_id.nunique()),
        "series": int(hist.groupby(["store_id", "drug_id"]).ngroups),
        "date_range": [str(hist.sale_date.min().date()), str(hist.sale_date.max().date())],
        "share_zero_sales": round(float((hist.units_sold == 0).mean()), 4),
        "share_closed_days": round(float((~hist.is_open).mean()), 4),
        "share_promo_days": round(float(hist.promo_flag.mean()), 4),
        "share_zero_stock_open_days": round(float(zero_stock_day.mean()), 4),
        "share_days_with_lost_sales": round(float((lost > 0).mean()), 4),
        "lost_sales_share_of_demand": round(float(lost.sum() / latent[h.is_open.to_numpy()].sum()), 4),
        "zero_sales_share_by_regime": {r: round(float((h.units_sold[regime == r] == 0).mean()), 3)
                                       for r in sorted(regime.unique())},
        "mean_daily_units_by_regime": {r: round(float(h.units_sold[regime == r].mean()), 2)
                                       for r in sorted(regime.unique())},
        "series_with_<90d_history": int((h.groupby(["store_id", "drug_id"]).size() < 90).sum()),
        "seasonal_naive_wape_by_backtest_window": {
            w["start"]: round(seasonal_naive_wape(hist, pd.Timestamp(w["origin"]), pd.Timestamp(w["start"]),
                                                  pd.Timestamp(w["end"])), 4) for w in splits["backtest"]},
    }
    # illness alignment: weekly Paracetamol 500mg sales vs dengue+flu severity, per region
    ill = pd.read_parquet(C.PROCESSED / "illness.parquet")
    stores = pd.read_parquet(C.PROCESSED / "stores.parquet")
    p = hist[hist.drug_id == "D008"].merge(stores[["store_id", "region"]], on="store_id")
    p["week_start"] = p.sale_date - pd.to_timedelta(p.sale_date.dt.dayofweek, unit="D")
    wk = p.groupby(["region", "week_start"]).units_sold.sum().reset_index()
    sev = ill[ill.disease.isin(["dengue", "flu"])].groupby(["region", "week_start"]).severity.sum().reset_index()
    m = wk.merge(sev, on=["region", "week_start"])
    rep["corr_paracetamol_vs_dengue_flu"] = round(float(m.groupby("region").apply(
        lambda g: g.units_sold.corr(g.severity), include_groups=False).mean()), 3)
    (C.PROCESSED / "validation.json").write_text(json.dumps(rep, indent=2))
    for k, v in rep.items():
        log.info("%s: %s", k, v)
    return rep
