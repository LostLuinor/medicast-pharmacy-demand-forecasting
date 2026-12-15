"""Demand forecasts from the forecasting model, for the stores the user may see.

The forecasts are made offline by the forecasting code (Forecasting/, `python -m forecast release`) and loaded with
`scripts/load_forecast.py`; the API serves the active run. Per store, drug and day there is:
  forecast   the point forecast (what the model is scored on: WAPE)
  low, high  its 80% range: about 8 days in 10, actual sales fall inside
  expected   expected units (a mean forecast): the right number to add up for totals and orders
  dont_trust + reason   the model's own warning (new item, frequent stock-outs, erratic sales, very wide range)
"""

import csv
import io
import logging
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import text

from app import queries as q
from app.deps import Db, Principal, Scope, User, check_store, require
from app.forecast_release import ReleaseError, activate_run
from app.permissions import FORECAST_MANAGE

router = APIRouter(prefix="/forecasts", tags=["forecasts"])
log = logging.getLogger("medicast")
REVIEW_DAYS = 7          # stores order once a week: an order must last until the next one arrives

Days = Annotated[int, Query(ge=1, le=28, description="days from the start of the forecast window")]


def active_run(db: Db) -> dict:
    run = q.one(db, """SELECT id, model, about, window_start, window_end, trained_through, rows, loaded_at,
                              activated_at, model_card FROM forecast_run WHERE is_active""")
    if run is None:
        raise HTTPException(404, "No forecast has been loaded yet. Run scripts/load_forecast.py.")
    return run


Run = Annotated[dict, Depends(active_run)]

FILTERS = """
    (CAST(:categories AS text[]) IS NULL OR d.category = ANY(CAST(:categories AS text[])))
    AND (CAST(:q AS text) IS NULL OR d.name ILIKE CAST(:q AS text) OR d.code ILIKE CAST(:q AS text))
"""


def _filters(category, search) -> dict:
    return {"categories": category, "q": q.like(search) if search and search.strip() else None}


@router.get("/model")
def model(user: User, run: Run):
    """Which model is serving, what it covers and how it scored on past windows (never on the forecast window)."""
    card = run.pop("model_card")
    return {**run, "chosen_by": card.get("chosen_by"), "scores": card.get("scores"),
            "candidates": card.get("candidates"), "flagged_share": card.get("flagged_share"),
            "code_commit": card.get("code_commit")}


SORTS = {
    "expected": "expected", "forecast": "forecast_units", "cover": "days_of_cover", "drug": "drug_name",
    "store": "store_name", "flagged": "dont_trust::int",
}


@router.get("")
def list_forecasts(
    db: Db,
    stores: Scope,
    run: Run,
    days: Days = 28,
    category: Annotated[list[str] | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=80)] = None,
    flagged: bool | None = None,
    runs_out: bool | None = Query(None, description="only items whose stock will not last the period"),
    sort: Literal["expected", "forecast", "cover", "drug", "store", "flagged"] = "expected",
    order: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
):
    """One row per store and drug: units forecast over the next `days` days, stock on hand and how long it lasts."""
    sql = f"""
        WITH f AS (
            SELECT store_id, drug_id, sum(forecast) AS forecast_units, sum(expected) AS expected,
                   bool_or(dont_trust) AS dont_trust,
                   string_agg(DISTINCT reason, ', ') FILTER (WHERE reason IS NOT NULL) AS reason
            FROM demand_forecast
            WHERE run_id = :run AND forecast_date < CAST(:start AS date) + :days
              AND store_id = ANY(CAST(:stores AS smallint[]))
            GROUP BY store_id, drug_id
        ), t AS (
            SELECT f.store_id, s.code AS store_code, s.name AS store_name, f.drug_id, d.code AS drug_code,
                   d.name AS drug_name, d.category, round(f.forecast_units, 1) AS forecast_units,
                   round(f.expected, 1) AS expected, coalesce(i.current_stock, 0) AS current_stock,
                   CASE WHEN f.expected > 0 THEN round(coalesce(i.current_stock, 0) / (f.expected / :days), 1) END
                       AS days_of_cover,
                   coalesce(i.current_stock, 0) < f.expected AS runs_out, f.dont_trust, f.reason
            FROM f JOIN store s ON s.id = f.store_id JOIN drug d ON d.id = f.drug_id
            LEFT JOIN inventory i ON i.store_id = f.store_id AND i.drug_id = f.drug_id
            WHERE {FILTERS}
        )"""
    where = """(CAST(:flagged AS boolean) IS NULL OR dont_trust = CAST(:flagged AS boolean))
               AND (CAST(:runs_out AS boolean) IS NULL OR runs_out = CAST(:runs_out AS boolean))"""
    params = {"run": run["id"], "start": run["window_start"], "days": days, "stores": stores,
              "flagged": flagged, "runs_out": runs_out, **_filters(category, search)}
    totals = q.one(db, f"""{sql} SELECT count(*) AS n, coalesce(sum(expected), 0) AS expected,
                                      coalesce(sum(forecast_units), 0) AS forecast_units,
                                      count(*) FILTER (WHERE dont_trust) AS flagged,
                                      count(*) FILTER (WHERE runs_out) AS runs_out
                               FROM t WHERE {where}""", **params)
    direction = "DESC" if order == "desc" else "ASC"
    items = q.rows(db, f"""{sql} SELECT * FROM t WHERE {where}
                          ORDER BY {SORTS[sort]} {direction} NULLS LAST, drug_name, store_name
                          LIMIT :limit OFFSET :offset""",
                   limit=page_size, offset=(page - 1) * page_size, **params)
    period = {"start": run["window_start"], "end": run["window_start"] + timedelta(days=days - 1), "days": days}
    return {"model": run["model"], "period": period, "total": totals.pop("n"), "totals": totals, "items": items}


@router.get("/daily")
def daily(
    user: User,
    db: Db,
    run: Run,
    store_id: int,
    drug_id: int,
    history_days: Annotated[int, Query(ge=0, le=365)] = 56,
):
    """One store and drug, day by day: the recent sales history and the forecast with its range."""
    check_store(user, store_id)
    head = q.one(db, """SELECT s.code AS store_code, s.name AS store_name, d.code AS drug_code, d.name AS drug_name,
                               d.category, coalesce(i.current_stock, 0) AS current_stock
                        FROM store s CROSS JOIN drug d
                        LEFT JOIN inventory i ON i.store_id = s.id AND i.drug_id = d.id
                        WHERE s.id = :s AND d.id = :d""", s=store_id, d=drug_id)
    if head is None:
        raise HTTPException(404, "Store or drug not found.")
    forecast = q.rows(db, """SELECT forecast_date AS date, forecast, low, high, expected, dont_trust, reason
                             FROM demand_forecast WHERE run_id = :run AND store_id = :s AND drug_id = :d
                             ORDER BY forecast_date""", run=run["id"], s=store_id, d=drug_id)
    if not forecast:
        raise HTTPException(404, "There is no forecast for this drug at this store (it is not stocked there).")
    history = q.rows(db, """SELECT sale_date AS date, units_sold, closing_stock, is_open, promo_flag
                            FROM daily_sales WHERE store_id = :s AND drug_id = :d
                              AND sale_date >= CAST(:start AS date) - :n AND sale_date < :start
                            ORDER BY sale_date""", s=store_id, d=drug_id, start=run["window_start"], n=history_days)
    return {**head, "store_id": store_id, "drug_id": drug_id, "model": run["model"], "history": history,
            "forecast": forecast}


@router.get("/chain")
def chain(
    db: Db,
    stores: Scope,
    run: Run,
    drug_id: Annotated[list[int] | None, Query()] = None,
    category: Annotated[list[str] | None, Query()] = None,
    history_days: Annotated[int, Query(ge=0, le=365)] = 56,
):
    """Daily totals over the user's stores (optionally some drugs or categories): history and forecast.
    Totals add up `expected` units; the point forecasts are summed too, for reference."""
    drugs = drug_id or q.drug_ids_for(db, category)
    params = {"run": run["id"], "stores": stores, "drugs": drugs, "start": run["window_start"], "n": history_days}
    drug_filter = "(CAST(:drugs AS smallint[]) IS NULL OR drug_id = ANY(CAST(:drugs AS smallint[])))"
    forecast = q.rows(db, f"""SELECT forecast_date AS date, round(sum(expected), 1) AS expected,
                                     round(sum(forecast), 1) AS forecast,
                                     count(*) FILTER (WHERE dont_trust) AS flagged_items
                              FROM demand_forecast
                              WHERE run_id = :run AND store_id = ANY(CAST(:stores AS smallint[])) AND {drug_filter}
                              GROUP BY forecast_date ORDER BY forecast_date""", **params)
    history = q.rows(db, f"""SELECT sale_date AS date, sum(units_sold)::bigint AS units_sold FROM daily_sales
                             WHERE store_id = ANY(CAST(:stores AS smallint[])) AND {drug_filter}
                               AND sale_date >= CAST(:start AS date) - :n AND sale_date < :start
                             GROUP BY sale_date ORDER BY sale_date""", **params)
    return {"model": run["model"], "stores": len(stores), "history": history, "forecast": forecast,
            "total_expected": round(sum(r["expected"] for r in forecast), 1)}


REORDER_SQL = f"""
    WITH f AS (
        SELECT df.store_id, df.drug_id, count(*) AS cover_days, sum(df.expected) AS need,
               sqrt(sum(power(greatest(df.high - df.forecast, 0), 2))) AS safety, bool_or(df.dont_trust) AS check_first,
               string_agg(DISTINCT df.reason, ', ') FILTER (WHERE df.reason IS NOT NULL) AS reason
        FROM demand_forecast df JOIN store s ON s.id = df.store_id
        WHERE df.run_id = :run AND df.store_id = ANY(CAST(:stores AS smallint[]))
          AND df.forecast_date < CAST(:start AS date) + coalesce(s.lead_time_days, 0) + {REVIEW_DAYS}
        GROUP BY df.store_id, df.drug_id
    ), t AS (
        SELECT f.store_id, s.code AS store_code, s.name AS store_name, f.drug_id, d.code AS drug_code,
               d.name AS drug_name, d.category, coalesce(s.lead_time_days, 0) AS lead_time_days, f.cover_days,
               round(f.need, 1) AS expected_need, round(f.safety, 1) AS safety_stock,
               coalesce(i.current_stock, 0) AS stock_on_hand,
               greatest(0, ceil(f.need + f.safety - coalesce(i.current_stock, 0)))::int AS order_quantity,
               f.check_first AS check_before_ordering, f.reason
        FROM f JOIN store s ON s.id = f.store_id JOIN drug d ON d.id = f.drug_id
        LEFT JOIN inventory i ON i.store_id = f.store_id AND i.drug_id = f.drug_id
        WHERE {FILTERS}
    )"""
REORDER_WHERE = "(NOT CAST(:needed_only AS boolean) OR order_quantity > 0)"


def _reorder_params(run, stores, category, search, needed_only) -> dict:
    return {"run": run["id"], "start": run["window_start"], "stores": stores, "needed_only": needed_only,
            **_filters(category, search)}


@router.get("/reorder")
def reorder(
    db: Db,
    stores: Scope,
    run: Run,
    category: Annotated[list[str] | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=80)] = None,
    needed_only: bool = True,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
):
    """Suggested order per store and drug. An order placed today must last until the next weekly order arrives:
    lead time + 7 days. order = expected units over those days + safety stock - stock on hand (never below 0).
    Safety stock = sqrt(sum over days of (high - forecast)^2), so a bad-but-plausible week is covered."""
    params = _reorder_params(run, stores, category, search, needed_only)
    totals = q.one(db, f"""{REORDER_SQL} SELECT count(*) AS n, coalesce(sum(order_quantity), 0) AS units_to_order,
                                              count(*) FILTER (WHERE check_before_ordering) AS check_first
                                       FROM t WHERE {REORDER_WHERE}""", **params)
    items = q.rows(db, f"""{REORDER_SQL} SELECT * FROM t WHERE {REORDER_WHERE}
                          ORDER BY order_quantity DESC, drug_name, store_name LIMIT :limit OFFSET :offset""",
                   limit=page_size, offset=(page - 1) * page_size, **params)
    return {"model": run["model"], "as_of": run["trained_through"], "total": totals.pop("n"), "totals": totals,
            "items": items}


@router.get("/reorder/export.csv")
def reorder_export(
    user: User,
    db: Db,
    stores: Scope,
    run: Run,
    category: Annotated[list[str] | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=80)] = None,
    needed_only: bool = True,
):
    found = q.rows(db, f"""{REORDER_SQL}
        SELECT store_code, store_name, drug_code, drug_name, category, lead_time_days, cover_days, expected_need,
               safety_stock, stock_on_hand, order_quantity, check_before_ordering, reason
        FROM t WHERE {REORDER_WHERE} ORDER BY store_code, drug_code""",
                   **_reorder_params(run, stores, category, search, needed_only))
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Store code", "Store", "Drug code", "Drug", "Category", "Lead time (days)", "Days covered",
                "Expected need", "Safety stock", "Stock on hand", "Order quantity", "Check before ordering", "Why"])
    w.writerows(list(r.values()) for r in found)
    log.info("reorder export: user=%s rows=%d model=%s", user.user_id, len(found), run["model"])
    return StreamingResponse(iter([out.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="reorder-{run["trained_through"]}.csv"'})


@router.get("/runs")
def runs(db: Db, user: Annotated[Principal, Depends(require(FORECAST_MANAGE))]):
    """Every loaded forecast run (admins)."""
    return q.rows(db, """SELECT id, model, about, window_start, window_end, trained_through, rows, is_active,
                                loaded_at, activated_at, model_card -> 'scores' AS scores
                         FROM forecast_run ORDER BY loaded_at DESC""")


@router.post("/runs/{run_id}/activate")
def activate(run_id: int, db: Db, user: Annotated[Principal, Depends(require(FORECAST_MANAGE))]):
    """Serve a different loaded run, e.g. to switch to a better model or roll back."""
    try:
        activate_run(db.connection(), run_id)
    except ReleaseError as e:
        raise HTTPException(404, str(e))
    db.commit()
    log.info("forecast run %s activated by user=%s", run_id, user.user_id)
    return {"active_run": run_id}
