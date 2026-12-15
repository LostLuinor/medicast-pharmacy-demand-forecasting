"""Store directory and per-store detail, limited to the stores the user may see."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app import queries as q
from app.deps import Dates, Db, Scope, User, check_store
from app.permissions import CUSTOMERS_READ, STAFF_READ

router = APIRouter(prefix="/stores", tags=["stores"])


@router.get("")
def list_stores(db: Db, stores: Scope, period: Dates):
    previous = period.previous
    items = q.rows(
        db,
        f"""WITH {q.STOCK_CTE},
        stock AS (
            SELECT store_id, count(*) AS items, count(*) FILTER (WHERE status <> 'ok') AS low
            FROM inv GROUP BY store_id
        ),
        sold AS (
            SELECT store_id,
                   sum(units) FILTER (WHERE sale_date BETWEEN :start AND :end)::bigint AS units,
                   sum(value) FILTER (WHERE sale_date BETWEEN :start AND :end) AS value,
                   sum(units) FILTER (WHERE sale_date BETWEEN :prev_start AND :prev_end)::bigint AS prev_units
            FROM store_day_sales
            WHERE store_id = ANY(CAST(:stores AS smallint[]))
              AND sale_date BETWEEN coalesce(CAST(:prev_start AS date), CAST(:start AS date)) AND :end
            GROUP BY store_id
        ),
        staff AS (
            SELECT store_id, count(*) AS n FROM employee WHERE is_active AND store_id IS NOT NULL GROUP BY store_id
        )
        SELECT s.id, s.code, s.name, s.city, s.state, s.region, s.store_type,
               coalesce(sold.units, 0) AS units, coalesce(sold.value, 0) AS value, sold.prev_units,
               coalesce(stock.items, 0) AS items, coalesce(stock.low, 0) AS low_items,
               coalesce(staff.n, 0) AS staff
        FROM store s
        LEFT JOIN sold ON sold.store_id = s.id
        LEFT JOIN stock ON stock.store_id = s.id
        LEFT JOIN staff ON staff.store_id = s.id
        WHERE s.id = ANY(CAST(:stores AS smallint[]))
        ORDER BY s.region, s.name""",
        prev_start=previous.start if previous else None,
        prev_end=previous.end if previous else None,
        **q.inventory_params(stores, period),
    )
    return {"items": items}


@router.get("/{code}")
def store_detail(
    code: str,
    user: User,
    db: Db,
    period: Dates,
    category: Annotated[list[str] | None, Query()] = None,
    granularity: q.Granularity = "auto",
):
    store = q.one(
        db,
        "SELECT id, code, name, store_type, region, address_line, city, state, pincode, "
        "latitude, longitude, phone, catchment_population, lead_time_days FROM store WHERE code = :c",
        c=code,
    )
    if store is None:
        raise HTTPException(404, f"Store {code} not found.")
    check_store(user, store["id"])
    ids = [store["id"]]
    drugs = q.drug_ids_for(db, category)
    step = q.pick_granularity(period, granularity)

    stock = q.one(
        db,
        f"""WITH {q.STOCK_CTE}
        SELECT count(*) AS items, count(*) FILTER (WHERE status <> 'ok') AS low_items,
               coalesce(sum(stockout_days), 0) AS stockout_days
        FROM inv WHERE CAST(:categories AS text[]) IS NULL OR category = ANY(CAST(:categories AS text[]))""",
        categories=category, **q.inventory_params(ids, period),
    )
    monthly = q.rows(
        db,
        f"""WITH {q.sales_cte(drugs)}
        SELECT date_trunc('month', x.sale_date::timestamp)::date AS month, sum(x.units)::bigint AS units,
               sum(x.value) AS value, count(*) FILTER (WHERE NOT d.is_open) AS closed_days
        FROM sales x JOIN store_day_sales d ON d.store_id = x.store_id AND d.sale_date = x.sale_date
        GROUP BY 1 ORDER BY 1 DESC""",
        stores=ids, start=period.start, end=period.end, drugs=drugs,
    )
    staff = None
    if user.can(STAFF_READ):
        staff = q.rows(
            db,
            """SELECT id, employee_code AS code, full_name, role, phone, email, hired_on
               FROM employee WHERE store_id = :s AND is_active
               ORDER BY array_position(ARRAY['store_manager','pharmacist','assistant'], role::text), full_name""",
            s=store["id"],
        )
    customers = None
    if user.can(CUSTOMERS_READ):
        customers = q.one(db, "SELECT count(*) AS n FROM customer WHERE home_store_id = :s", s=store["id"])["n"]

    return {
        "store": store,
        "period": {"from": period.start, "to": period.end, "granularity": step},
        "totals": q.totals(db, ids, period, drugs),
        "previous": q.totals(db, ids, period.previous, drugs),
        "stock": stock,
        "customers": customers,
        "trend": q.trend(db, ids, period, drugs, step),
        "monthly": monthly,
        "best_sellers": q.drug_totals(db, ids, period, drugs)[:8],
        "staff": staff,
    }
