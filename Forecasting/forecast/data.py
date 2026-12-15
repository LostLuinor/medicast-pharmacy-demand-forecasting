"""Load the processed tables into a dense store x drug x day panel.

Each series (one store + one drug) is a row; each day is a column.
  y        units sold (NaN where the series has no row: not stocked yet, or in the future)
  open_    store open that day
  cens     stock-out day: store open, but it started the day with zero stock (so sales were forced to 0)
  demand   y on days that show real demand (not a stock-out); NaN otherwise. Features use this.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import config as C


@dataclass
class Panel:
    series: pd.DataFrame          # store_id, drug_id + store / drug attributes, one row per series
    days: pd.DatetimeIndex
    y: np.ndarray                 # (S, T) float32
    exists: np.ndarray            # (S, T) bool: a row exists (history or test input)
    open_: np.ndarray             # (S, T) bool
    cens: np.ndarray              # (S, T) bool
    demand: np.ndarray            # (S, T) float32
    price: np.ndarray             # (S, T) float32
    promo: np.ndarray             # (S, T) bool
    holiday: np.ndarray           # (S, T+1) bool: regional holiday (one extra day for "holiday tomorrow")
    illness: np.ndarray           # (S, n_weeks) float32: mean severity of the drug's diseases in the store's region
    illness_weeks: pd.DatetimeIndex
    stores: pd.DataFrame
    drugs: pd.DataFrame
    close: np.ndarray | None = None       # (S, T) closing stock
    soldout: np.ndarray | None = None     # (S, T) sold out during the day: demand was at least y (right-censored)
    ill_cube: np.ndarray | None = None    # (regions, diseases, weeks) raw severity
    resp: np.ndarray | None = None        # (S, diseases) 1 where the series' drug responds to the disease
    r_idx: np.ndarray | None = None       # (S,) region index of each series into ill_cube
    origin: int | None = None             # set by as_of(): the last day whose outcomes are visible

    def day(self, ts) -> int:
        return int(self.days.get_loc(pd.Timestamp(ts)))

    def as_of(self, o: int) -> "Panel":
        """A copy that only shows what was known at the end of day o.

        Outcomes after o (sales, stock, stock-outs, open/closed) are blanked. Illness weeks that were not yet
        published (see illness.known_week) are blanked. Planned inputs stay: which series are stocked,
        price, promo flag and holidays. Models receive this copy, so they cannot see the future.
        """
        from .illness import known_week
        T = len(self.days)
        fut = np.arange(T) > o
        q = copy.copy(self)
        q.y = np.where(fut, np.nan, self.y).astype(np.float32)
        q.demand = np.where(fut, np.nan, self.demand).astype(np.float32)
        q.close = np.where(fut, np.nan, self.close).astype(np.float32)
        q.cens = self.cens & ~fut
        q.soldout = self.soldout & ~fut
        q.open_ = self.open_ | fut                        # closures after o are unknown
        wk = known_week(self, o)
        q.illness = self.illness.copy()
        q.illness[:, wk + 1:] = np.nan
        q.ill_cube = self.ill_cube.copy()
        q.ill_cube[:, :, wk + 1:] = np.nan
        q.origin = o
        return q


def load_splits() -> dict:
    return json.loads(C.SPLITS.read_text())


def load_panel(include_test_inputs: bool = True, source: str = "files") -> Panel:
    """source="files" reads sales_history.parquet; source="db" reads the sales from PostgreSQL."""
    P = C.PROCESSED
    if source == "db":
        from .db import load_sales
        hist = load_sales()
    else:
        hist = pd.read_parquet(P / "sales_history.parquet")
    stores = pd.read_parquet(P / "stores.parquet")
    drugs = pd.read_parquet(P / "drugs.parquet")
    frames = [hist]
    if include_test_inputs:
        frames.append(pd.read_parquet(P / "test_inputs.parquet"))
    rows = pd.concat(frames, ignore_index=True)

    series = (rows[["store_id", "drug_id"]].drop_duplicates()
              .sort_values(["store_id", "drug_id"]).reset_index(drop=True))
    series = series.merge(stores, on="store_id", how="left").merge(
        drugs.rename(columns={"source": "drug_source"}), on="drug_id", how="left")
    days = pd.date_range(rows.sale_date.min(), rows.sale_date.max(), freq="D")
    S, T = len(series), len(days)

    key = pd.MultiIndex.from_frame(series[["store_id", "drug_id"]])
    s_idx = key.get_indexer(pd.MultiIndex.from_frame(rows[["store_id", "drug_id"]]))
    t_idx = (rows.sale_date - days[0]).dt.days.to_numpy()

    def grid(col, fill, dtype):
        a = np.full((S, T), fill, dtype=dtype)
        if col in rows:
            v = rows[col].to_numpy()
            ok = ~pd.isna(v)
            a[s_idx[ok], t_idx[ok]] = v[ok].astype(dtype)
        return a

    exists = np.zeros((S, T), bool)
    exists[s_idx, t_idx] = True
    y = grid("units_sold", np.nan, np.float32)
    close = grid("closing_stock", np.nan, np.float32)
    open_ = grid("is_open", True, bool)
    price = grid("unit_price", np.nan, np.float32)
    promo = grid("promo_flag", False, bool)

    prev_close = np.full((S, T), np.nan, np.float32)
    prev_close[:, 1:] = close[:, :-1]
    has_y = ~np.isnan(y)
    cens = has_y & open_ & (prev_close == 0) & (y == 0)
    demand = np.where(has_y & ~cens, y, np.nan).astype(np.float32)

    # regional holidays
    hol = pd.read_parquet(P / "holidays.parquet")
    hdays = pd.date_range(days[0], days[-1] + pd.Timedelta(days=1), freq="D")
    holiday = np.zeros((S, T + 1), bool)
    for region, g in hol.groupby("region"):
        cols = hdays.get_indexer(g.holiday_date)
        cols = cols[cols >= 0]
        holiday[np.ix_(np.flatnonzero(series.region == region), cols)] = True

    # illness: mean severity over the diseases each drug responds to, in the store's region
    ill = pd.read_parquet(P / "illness.parquet")
    weeks = pd.DatetimeIndex(sorted(ill.week_start.unique()))
    regions = sorted(ill.region.unique())
    diseases = sorted(ill.disease.unique())
    cube = (ill.set_index(["region", "disease", "week_start"]).severity
            .reindex(pd.MultiIndex.from_product([regions, diseases, weeks])).to_numpy()
            .reshape(len(regions), len(diseases), len(weeks)).astype(np.float32))
    resp = np.zeros((S, len(diseases)), np.float32)
    for i, r in enumerate(series.responds_to.fillna("none")):
        for d in r.split(";"):
            if d in diseases:
                resp[i, diseases.index(d)] = 1
    r_idx = np.array([regions.index(r) for r in series.region])
    n_resp = resp.sum(1, keepdims=True)
    illness = np.where(n_resp > 0, np.einsum("sd,sdw->sw", resp, cube[r_idx]) / np.maximum(n_resp, 1), np.nan)

    soldout = has_y & open_ & (close == 0) & (y > 0)
    return Panel(series, days, y, exists, open_, cens, demand, price, promo, holiday,
                 illness.astype(np.float32), weeks, stores, drugs,
                 close=close, soldout=soldout, ill_cube=cube, resp=resp, r_idx=r_idx)


def series_regime(p: Panel, o: int) -> np.ndarray:
    """'launch', 'intermittent' or 'regular' per series, from what is known at day o.

    launch: the drug launched on or after 2024-06-01 (the launch date is a published attribute).
    intermittent: more than 30% zero-demand days in the last 182 days, or under 1 unit a day.
    """
    launch = (p.series.launch_date >= "2024-06-01").to_numpy()
    w = p.demand[:, max(o - 181, 0):o + 1]
    with np.errstate(all="ignore"):
        n = (~np.isnan(w)).sum(1)
        zero = np.where(n > 0, np.nansum(w == 0, 1) / np.maximum(n, 1), np.nan)
        mean = np.where(n > 0, np.nansum(w, 1) / np.maximum(n, 1), np.nan)
    inter = (zero > 0.3) | (mean < 1)
    return np.where(launch, "launch", np.where(inter, "intermittent", "regular"))
