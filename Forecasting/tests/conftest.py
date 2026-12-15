"""A tiny made-up panel (3 stores x 2 drugs x 400 days) so tests run in seconds without the real data."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from forecast.data import Panel


@pytest.fixture
def panel() -> Panel:
    rng = np.random.default_rng(0)
    stores = ["S01", "S02", "S03"]
    drugs = ["D001", "D002"]
    series = pd.DataFrame([(s, d) for s in stores for d in drugs], columns=["store_id", "drug_id"])
    series["store_type"] = ["chain", "chain", "independent", "independent", "hospital", "hospital"]
    series["region"] = ["West", "West", "East", "East", "East", "East"]
    series["category"] = ["Analgesic", "Antidiabetic"] * 3
    series["catchment_population"] = 50000
    series["lead_time_days"] = 6
    series["shelf_life_weeks"] = 52
    series["unit_price_inr"] = 100.0
    series["launch_date"] = pd.Timestamp("2020-01-01")
    series["responds_to"] = ["flu", "none"] * 3
    days = pd.date_range("2024-01-01", periods=400, freq="D")
    S, T = len(series), len(days)
    weekday = 1 + 0.3 * (days.dayofweek.to_numpy() >= 5)
    y = rng.poisson(10 * weekday[None, :] * np.linspace(1, 2, S)[:, None]).astype(np.float32)
    cens = np.zeros((S, T), bool)
    cens[0, 100:105] = True                       # a stock-out
    y[cens] = 0
    demand = np.where(cens, np.nan, y).astype(np.float32)
    weeks = pd.date_range("2023-12-25", periods=60, freq="7D")
    return Panel(series=series, days=days, y=y, exists=np.ones((S, T), bool), open_=np.ones((S, T), bool),
                 cens=cens, demand=demand, price=np.full((S, T), 100, np.float32), promo=np.zeros((S, T), bool),
                 holiday=np.zeros((S, T + 1), bool),
                 illness=np.where(series.responds_to.to_numpy()[:, None] == "flu", rng.random((S, 60)), np.nan).astype(np.float32),
                 illness_weeks=weeks, stores=pd.DataFrame(), drugs=pd.DataFrame())
