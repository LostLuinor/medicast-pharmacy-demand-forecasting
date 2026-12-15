"""Stock on hand: list, filters, CSV export, stock counts and their history."""

import csv
import io
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import queries as q
from app.deps import Dates, Db, Principal, Scope, User, check_store, require
from app.permissions import STOCK_WRITE

router = APIRouter(prefix="/inventory", tags=["inventory"])
log = logging.getLogger("medicast")

SORTS = {
    "status": "CASE status WHEN 'out' THEN 0 WHEN 'low' THEN 1 ELSE 2 END",
    "drug": "drug_name",
    "store": "store_name",
    "stock": "current_stock",
    "reorder": "reorder_level",
    "sold": "units_period",
    "cover": "days_of_cover",
    "stockouts": "stockout_days",
}
Sort = Literal["status", "drug", "store", "stock", "reorder", "sold", "cover", "stockouts"]

FILTERS = """
    (CAST(:categories AS text[]) IS NULL OR category = ANY(CAST(:categories AS text[])))
    AND (CAST(:q AS text) IS NULL OR drug_name ILIKE CAST(:q AS text) OR drug_code ILIKE CAST(:q AS text))
"""


def _order(sort: str, order: str) -> str:
    direction = "DESC" if order == "desc" else "ASC"
    return f"{SORTS[sort]} {direction} NULLS LAST, days_of_cover ASC NULLS LAST, drug_name, store_name"


@router.get("")
def list_inventory(
    db: Db,
    stores: Scope,
    period: Dates,
    category: Annotated[list[str] | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=80)] = None,
    status: Literal["out", "low", "ok"] | None = None,
    sort: Sort = "status",
    order: Literal["asc", "desc"] = "asc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
):
    params = {
        **q.inventory_params(stores, period),
        "categories": category,
        "q": q.like(search) if search and search.strip() else None,
    }
    counts = {"out": 0, "low": 0, "ok": 0}
    for r in q.rows(
        db,
        f"WITH {q.INVENTORY_CTE} SELECT status, count(*) AS n FROM inv WHERE {FILTERS} GROUP BY status",
        **params,
    ):
        counts[r["status"]] = r["n"]
    total = counts[status] if status else sum(counts.values())
    items = q.rows(
        db,
        f"""WITH {q.INVENTORY_CTE}
        SELECT * FROM inv
        WHERE {FILTERS} AND (CAST(:status AS text) IS NULL OR status = CAST(:status AS text))
        ORDER BY {_order(sort, order)}
        LIMIT :limit OFFSET :offset""",
        status=status, limit=page_size, offset=(page - 1) * page_size, **params,
    )
    return {"total": total, "counts": counts, "items": items}


def _safe_cell(value):
    """Stop spreadsheet programs running a cell that starts like a formula."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


@router.get("/export.csv")
def export_inventory(
    user: User,
    db: Db,
    stores: Scope,
    period: Dates,
    category: Annotated[list[str] | None, Query()] = None,
    search: Annotated[str | None, Query(max_length=80)] = None,
    status: Literal["out", "low", "ok"] | None = None,
):
    found = q.rows(
        db,
        f"""WITH {q.INVENTORY_CTE}
        SELECT store_code, store_name, drug_code, drug_name, category, current_stock, reorder_level,
               units_period, stockout_days, days_of_cover, status
        FROM inv
        WHERE {FILTERS} AND (CAST(:status AS text) IS NULL OR status = CAST(:status AS text))
        ORDER BY {_order("status", "asc")}""",
        status=status,
        categories=category,
        q=q.like(search) if search and search.strip() else None,
        **q.inventory_params(stores, period),
    )
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["Store code", "Store", "Drug code", "Drug", "Category", "In stock", "Reorder level",
         f"Sold {period.start} to {period.end}", "Stock-out days", "Days of cover", "Status"]
    )
    writer.writerows([_safe_cell(v) for v in r.values()] for r in found)
    log.info("inventory export: user=%s rows=%d", user.user_id, len(found))
    return StreamingResponse(
        iter([out.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="inventory-{period.data_to}.csv"'},
    )


class StockCount(BaseModel):
    count: int = Field(ge=0, le=1_000_000)
    note: str | None = Field(default=None, max_length=200)


@router.patch("/{inventory_id}")
def record_count(
    inventory_id: int,
    body: StockCount,
    db: Db,
    user: Annotated[Principal, Depends(require(STOCK_WRITE))],
):
    row = db.execute(
        text("SELECT store_id, current_stock FROM inventory WHERE id = :i FOR UPDATE"), {"i": inventory_id}
    ).first()
    if row is None:
        raise HTTPException(404, "Stock item not found.")
    check_store(user, row.store_id)
    db.execute(
        text("UPDATE inventory SET current_stock = :n, last_updated_at = now() WHERE id = :i"),
        {"n": body.count, "i": inventory_id},
    )
    db.execute(
        text(
            "INSERT INTO stock_adjustment (inventory_id, user_id, old_count, new_count, note) "
            "VALUES (:i, :u, :o, :n, :note)"
        ),
        {"i": inventory_id, "u": user.user_id, "o": row.current_stock, "n": body.count,
         "note": (body.note or "").strip() or None},
    )
    db.commit()
    log.info("stock count: user=%s item=%s %s -> %s", user.user_id, inventory_id, row.current_stock, body.count)
    return {"id": inventory_id, "current_stock": body.count}


@router.get("/adjustments")
def adjustments(
    db: Db,
    stores: Scope,
    inventory_id: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    base = """
        FROM stock_adjustment a
        JOIN inventory i ON i.id = a.inventory_id
        JOIN store s ON s.id = i.store_id
        JOIN drug d ON d.id = i.drug_id
        LEFT JOIN app_user u ON u.id = a.user_id
        LEFT JOIN employee e ON e.id = u.employee_id
        WHERE i.store_id = ANY(CAST(:stores AS smallint[]))
          AND (CAST(:item AS int) IS NULL OR i.id = CAST(:item AS int))
    """
    total = q.one(db, f"SELECT count(*) AS n {base}", stores=stores, item=inventory_id)["n"]
    items = q.rows(
        db,
        f"""SELECT a.id, a.old_count, a.new_count, a.note, a.created_at, s.name AS store_name,
                   d.code AS drug_code, d.name AS drug_name, coalesce(e.full_name, u.email) AS counted_by
        {base} ORDER BY a.created_at DESC, a.id DESC LIMIT :limit OFFSET :offset""",
        stores=stores, item=inventory_id, limit=page_size, offset=(page - 1) * page_size,
    )
    return {"total": total, "items": items}
