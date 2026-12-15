"""Smoke test of the API on a small made-up predictions file."""
from __future__ import annotations

import pandas as pd
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    from forecast import api
    days = pd.date_range("2025-12-01", periods=28).strftime("%Y-%m-%d")
    rows = [{"store_id": s, "drug_id": "D001", "date": d, "forecast": 10.0, "low": 6, "high": 14,
             "baseline": 9.0, "dont_trust": s == "S02", "reason": "new" if s == "S02" else ""}
            for s in ("S01", "S02") for d in days]
    monkeypatch.setattr(api, "predictions", lambda: pd.DataFrame(rows))
    monkeypatch.setattr(api, "stock_on_hand", lambda s, d: (40.0, "test"))
    monkeypatch.setattr(api, "stores", lambda: pd.DataFrame({"lead_time_days": [6, 6]}, index=["S01", "S02"]))
    return TestClient(api.app)


def test_health_and_version(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["forecast_rows"] == 56
    assert "commit_sha" in client.get("/version").json()


def test_forecast(client):
    r = client.get("/forecast", params={"store_id": "S01", "drug_id": "D001"})
    assert r.status_code == 200
    days = r.json()["days"]
    assert len(days) == 28 and days[0]["low"] <= days[0]["forecast"] <= days[0]["high"]


def test_bad_input_gives_clear_errors(client):
    assert client.get("/forecast", params={"store_id": "store1", "drug_id": "D001"}).status_code == 422
    assert client.get("/forecast", params={"store_id": "S99", "drug_id": "D001"}).status_code == 404
    assert client.get("/forecast", params={"store_id": "S01"}).status_code == 422


def test_chain_total_is_sum_of_stores(client):
    r = client.get("/forecast/chain", params={"drug_id": "D001"}).json()
    assert r["days"][0]["forecast"] == 20.0 and r["days"][0]["stores"] == 2


def test_reorder(client):
    r = client.get("/reorder", params={"store_id": "S02", "drug_id": "D001"}).json()
    assert r["cover_days"] == 13 and r["order_quantity"] > 0 and r["check_before_ordering"] is True
