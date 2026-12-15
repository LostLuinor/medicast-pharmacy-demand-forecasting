"""Core backtest logic: scoring, the baseline, no peeking into the future, bounds, reconciliation, reorders."""
from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from forecast import models as M
from forecast.baseline import seasonal_naive
from forecast.features import TARGET_COLS, build
from forecast.flags import add_flags
from forecast.metrics import coverage, wape
from forecast.reconcile import reconcile
from forecast.reorder import reorder_quantity


def test_wape_example():
    # sold 10, guessed 12 -> off by 2; sold 5, guessed 5 -> off by 0. Total off 2 / total sold 15.
    assert wape([10, 5], [12, 5]) == pytest.approx(2 / 15)


def test_coverage():
    assert coverage([1, 5, 9], [0, 0, 0], [4, 4, 10]) == pytest.approx(2 / 3)


def test_seasonal_naive_uses_same_weekday_before_origin(panel):
    o = 200
    for h in (1, 7, 8, 28):
        fc = seasonal_naive(panel, o, h)
        k = -(-h // 7)
        src = o + h - 7 * k
        assert src <= o                                  # never looks past the origin
        assert (src - (o + h)) % 7 == 0                  # same weekday
        np.testing.assert_array_equal(fc, panel.y[:, src])


def test_features_do_not_see_the_future(panel):
    """Scramble every value after the origin: the features must not change."""
    o = 300
    before = build(panel, o).drop(columns=TARGET_COLS)
    rng = np.random.default_rng(1)
    future = dataclasses.replace(panel, y=panel.y.copy(), demand=panel.demand.copy(), cens=panel.cens.copy())
    future.y[:, o + 1:] = rng.integers(0, 999, future.y[:, o + 1:].shape)
    future.demand[:, o + 1:] = future.y[:, o + 1:]
    future.cens[:, o + 1:] = True
    after = build(future, o).drop(columns=TARGET_COLS)
    pd.testing.assert_frame_equal(before, after)


def test_stockout_days_are_not_demand(panel):
    o = 106                                              # right after the stock-out on days 100-104
    df = build(panel, o)
    row = df[(df.store_id == "S01") & (df.drug_id == "D001")].iloc[0]
    assert row.stockout_share_28 > 0
    assert row.days_since_stockout == 2
    assert row.mean_7 > 5                                # the zeros did not drag the average down


def test_smoothing_forecast_shape_and_level(panel):
    fc = M.smoothing_forecast(panel, 300)
    assert fc.shape == (len(panel.series), 28)
    assert np.all(fc >= 0)
    assert abs(fc[0].mean() - np.nanmean(panel.demand[0, 200:301])) < 3


def test_bounds_hit_target_coverage():
    rng = np.random.default_rng(2)
    pred = rng.uniform(1, 50, 20000)
    y = rng.poisson(pred)
    val = pd.DataFrame({"y": y[:10000], "m": pred[:10000]})
    b = M.fit_bounds(val, "m")
    lo, hi = M.apply_bounds(pred[10000:], b)
    assert np.all(lo <= hi) and np.all(lo >= 0)
    assert coverage(y[10000:], lo, hi) == pytest.approx(0.80, abs=0.03)


def test_reconciled_stores_add_up_to_chain_total():
    df = pd.DataFrame({"drug_id": ["D001"] * 3 + ["D002"] * 3, "sale_date": pd.Timestamp("2025-01-01"),
                       "f": [1.0, 2.0, 3.0, 0.0, 0.0, 0.0]})
    top = pd.DataFrame({"drug_id": ["D001", "D002"], "sale_date": pd.Timestamp("2025-01-01"), "top_down": [12.0, 3.0]})
    r = reconcile(df, "f", top, w=0.5)
    sums = r.groupby(df.drug_id).sum()
    assert sums["D001"] == pytest.approx(0.5 * 6 + 0.5 * 12)
    assert sums["D002"] == pytest.approx(0.5 * 0 + 0.5 * 3)    # all-zero stores: chain total split evenly
    assert r.iloc[2] / r.iloc[0] == pytest.approx(3)            # each store keeps its share


def test_flags_give_reasons():
    df = pd.DataFrame({"history_days": [10, 400, 400], "stockout_share_28": [0, 0.5, 0], "std_28": [1, 1, 1],
                       "mean_28": [5, 5, 5], "m": [5.0, 5.0, 5.0], "m_low": [3, 3, 3], "m_high": [7, 7, 7]})
    add_flags(df, "m")
    assert df.dont_trust.tolist() == [True, True, False]
    assert df.reason.tolist() == ["new", "stock-outs", ""]


def test_reorder_quantity():
    f = pd.DataFrame({"forecast": [10.0] * 28, "high": [13.0] * 28, "dont_trust": [False] * 28})
    out = reorder_quantity(f, stock_on_hand=50, lead_time_days=7)
    assert out["cover_days"] == 14
    assert out["expected_need"] == 140
    assert out["safety_stock"] == pytest.approx(np.sqrt(14 * 9), abs=0.1)
    assert out["order_quantity"] == int(np.ceil(140 + np.sqrt(126) - 50))
    assert reorder_quantity(f, stock_on_hand=10_000, lead_time_days=7)["order_quantity"] == 0
    with pytest.raises(ValueError):
        reorder_quantity(f, stock_on_hand=-1, lead_time_days=7)
