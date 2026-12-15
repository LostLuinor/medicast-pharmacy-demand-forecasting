"""Drug catalogue and one drug's sales and stock across the stores the user may see."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query

from app import queries as q
from app.deps import Dates, Db, Scope

router = APIRouter(prefix="/drugs", tags=["drugs"])

SORTS = {
    "sold": "units_period DESC, d.name",
    "value": "value_period DESC, d.name",
    "name": "d.name",
    "price": "d.list_price_inr DESC, d.name",
    "low": "low_stores DESC, units_period DESC, d.name",
}


@router.get("")
def list_drugs(
    db: Db,
    stores: Scope,
    period: Dates,
    category: Annotated[list[str] | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=80)] = None,
    sort: Literal["sold", "value", "name", "price", "low"] = "sold",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
):
    where = """
        (CAST(:categories AS text[]) IS NULL OR d.category = ANY(CAST(:categories AS text[])))
        AND (CAST(:q AS text) IS NULL OR d.name ILIKE CAST(:q AS text) OR d.code ILIKE CAST(:q AS text))
    """
    filters = {"categories": category, "q": q.like(search) if search and search.strip() else None}
    total = q.one(db, f"SELECT count(*) AS n FROM drug d WHERE {where}", **filters)["n"]
    items = q.rows(
        db,
        f"""WITH {q.INVENTORY_CTE},
        agg AS (
            SELECT drug_id, count(*) AS stores_stocking, sum(current_stock)::bigint AS total_stock,
                   sum(units_period)::bigint AS units_period, sum(value_period) AS value_period,
                   count(*) FILTER (WHERE status <> 'ok') AS low_stores,
                   min(status) AS only_status  -- meaningful when one store is selected
            FROM inv GROUP BY drug_id
        )
        SELECT d.id, d.code, d.name, d.category, d.list_price_inr AS list_price, d.shelf_life_weeks,
               d.launch_date, coalesce(a.stores_stocking, 0) AS stores_stocking,
               coalesce(a.total_stock, 0) AS total_stock, coalesce(a.units_period, 0) AS units_period,
               coalesce(a.value_period, 0) AS value_period, coalesce(a.low_stores, 0) AS low_stores,
               a.only_status
        FROM drug d LEFT JOIN agg a ON a.drug_id = d.id
        WHERE {where}
        ORDER BY {SORTS[sort]}
        LIMIT :limit OFFSET :offset""",
        limit=page_size, offset=(page - 1) * page_size, **filters, **q.inventory_params(stores, period),
    )
    if len(stores) != 1:
        for item in items:
            item["only_status"] = None
    return {"total": total, "items": items}


@router.get("/{code}")
def drug_detail(
    code: str,
    db: Db,
    stores: Scope,
    period: Dates,
    granularity: q.Granularity = "auto",
):
    drug = q.one(
        db,
        "SELECT id, code, name, category, launch_date, shelf_life_weeks, list_price_inr AS list_price "
        "FROM drug WHERE code = :c",
        c=code,
    )
    if drug is None:
        raise HTTPException(404, f"Drug {code} not found.")
    ids = [drug["id"]]
    step = q.pick_granularity(period, granularity)
    by_store = q.rows(
        db,
        f"WITH {q.INVENTORY_CTE} SELECT * FROM inv WHERE drug_id = :drug ORDER BY units_period DESC, store_name",
        drug=drug["id"], **q.inventory_params(stores, period),
    )
    return {
        "drug": drug,
        "period": {"from": period.start, "to": period.end, "granularity": step},
        "totals": q.totals(db, stores, period, ids),
        "previous": q.totals(db, stores, period.previous, ids),
        "trend": q.trend(db, stores, period, ids, step),
        "stores": by_store,
    }
