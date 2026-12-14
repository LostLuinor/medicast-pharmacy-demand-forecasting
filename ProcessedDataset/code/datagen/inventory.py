"""Daily inventory simulation, vectorised across all store x drug series.

Policy: periodic review (once a week, on a store-specific weekday), order-up-to level

    target = est * (L + 7) + z * sigma_cover

with sigma_cover covering both daily noise and persistent week-level shocks

where `est` is the store's own demand estimate from *observed sales* (a 28/91-day blend,
floored at half its planning estimate). Because sales are censored by stock-outs, the store
under-estimates demand during surges, which is what produces realistic stock-out runs.

Each day: receive arrivals in the morning; if the store is open, sell min(demand, on_hand).
A day that starts with zero stock sells zero -> "zero sales on a zero-stock day".
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class InventoryInputs:
    demand: np.ndarray        # (N, T) int, latent demand (0 where inactive)
    is_open: np.ndarray       # (N, T) bool
    active: np.ndarray        # (N, T) bool, series exists (stocked, launched)
    start: np.ndarray         # (N,) int, first active day index (T if never)
    lead: np.ndarray          # (N,) int, nominal lead time in days
    review_dow: np.ndarray    # (N,) int 0..6
    dow: np.ndarray           # (T,) int 0..6
    z: np.ndarray             # (N,) float safety factor
    plan_mean: np.ndarray     # (N,) float planning estimate of daily demand
    pack: np.ndarray          # (N,) int order multiple
    min_stock: np.ndarray     # (N,) int minimum order-up-to level
    fill: np.ndarray          # (N, T) float in [0,1], share of an order placed that day that is delivered
    delay: np.ndarray         # (N, T) int, extra delivery delay for an order placed that day
    init_cover: np.ndarray    # (N,) float, initial stock in days of planning demand


def simulate(inp: InventoryInputs) -> tuple[np.ndarray, np.ndarray]:
    """Return (units_sold, closing_stock), both (N, T) int32."""
    N, T = inp.demand.shape
    horizon = T + int(inp.lead.max()) + int(inp.delay.max()) + 2
    arrivals = np.zeros((N, horizon), dtype=np.int64)
    on_hand = np.zeros(N, dtype=np.int64)
    on_order = np.zeros(N, dtype=np.int64)
    sold = np.zeros((N, T), dtype=np.int32)
    closing = np.zeros((N, T), dtype=np.int32)
    cum_sold = np.zeros(N, dtype=np.float64)
    hist = np.zeros((N, T), dtype=np.float64)       # cumulative sales for window means
    cum_open = np.zeros(N, dtype=np.float64)
    hist_open = np.zeros((N, T), dtype=np.float64)
    rows = np.arange(N)
    sigma_r = 3.0   # daily dispersion the store assumes when sizing safety stock
    cv_week = 0.30  # relative week-to-week demand uncertainty the store plans for

    for t in range(T):
        starting = inp.start == t
        if starting.any():
            on_hand[starting] = np.ceil(inp.plan_mean[starting] * inp.init_cover[starting]).astype(np.int64)
        act = inp.active[:, t]

        got = arrivals[:, t]
        on_hand += got
        on_order -= got

        # review & order
        review = act & (inp.review_dow == inp.dow[t])
        if review.any():
            def window_mean(days):
                lo = max(t - days, 0)
                s = cum_sold - (hist[:, lo - 1] if lo > 0 else 0)
                n = cum_open - (hist_open[:, lo - 1] if lo > 0 else 0)
                return np.where(n >= 7, s / np.maximum(n, 1), np.nan)
            m28, m91 = window_mean(28), window_mean(91)
            blend = np.where(np.isnan(m28), inp.plan_mean,
                             0.6 * m28 + 0.4 * np.where(np.isnan(m91), m28, m91))
            est = np.maximum(blend, 0.5 * inp.plan_mean)
            cover = inp.lead + 7
            # daily noise plus week-level shocks that persist across the cover period
            sigma_cover = np.sqrt(cover * (est + est ** 2 / sigma_r) + (cv_week * est * cover) ** 2)
            target = est * cover + inp.z * sigma_cover
            target = np.maximum(target, inp.min_stock)
            need = target - on_hand - on_order
            qty = np.where(review & (need > 0), np.ceil(need / inp.pack) * inp.pack, 0).astype(np.int64)
            delivered = np.floor(qty * inp.fill[:, t]).astype(np.int64)
            idx = rows[qty > 0]
            if idx.size:
                eta = t + inp.lead[idx] + inp.delay[idx, t]
                np.add.at(arrivals, (idx, eta), delivered[idx])
                on_order[idx] += delivered[idx]

        # sell
        open_now = act & inp.is_open[:, t]
        s = np.where(open_now, np.minimum(inp.demand[:, t], on_hand), 0)
        on_hand -= s
        sold[:, t] = s
        closing[:, t] = np.where(act, on_hand, 0)
        cum_sold += s
        cum_open += open_now
        hist[:, t] = cum_sold
        hist_open[:, t] = cum_open

    return sold, closing
