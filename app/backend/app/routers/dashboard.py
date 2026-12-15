"""The dashboard: sales, stock health and breakdowns for the chosen stores, dates and categories."""

from typing import Annotated

from fastapi import APIRouter, Query

from app import queries as q
from app.deps import Dates, Db, Scope, User
from app.permissions import CUSTOMERS_READ

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def dashboard(
    user: User,
    db: Db,
    stores: Scope,
    period: Dates,
    category: Annotated[list[str] | None, Query()] = None,
    granularity: q.Granularity = "auto",
):
    drugs = q.drug_ids_for(db, category)
    previous = period.previous
    step = q.pick_granularity(period, granularity)
    current_totals = q.totals(db, stores, period, drugs)
    previous_totals = q.totals(db, stores, previous, drugs)

    params = q.inventory_params(stores, period)
    where = "(CAST(:categories AS text[]) IS NULL OR category = ANY(CAST(:categories AS text[])))"
    items = q.rows(db, f"WITH {q.STOCK_CTE} SELECT * FROM inv WHERE {where}", categories=category, **params)
    stock = {
        "stocked": len(items),
        "low_stock": sum(i["status"] == "low" for i in items),
        "out_of_stock": sum(i["status"] == "out" for i in items),
        "stockout_days": sum(i["stockout_days"] for i in items),
    }
    # Out of stock first, then the items that sell the most.
    alerts = sorted(
        (i for i in items if i["status"] != "ok"),
        key=lambda i: (i["status"] != "out", -i["units_28d"]),
    )[:8]

    by_drug = q.drug_totals(db, stores, period, drugs)
    by_category: dict[str, dict] = {}
    for d in by_drug:
        c = by_category.setdefault(d["category"], {"category": d["category"], "units": 0, "value": 0})
        c["units"] += d["units"]
        c["value"] += d["value"]

    by_store = q.rows(
        db,
        f"""WITH {q.sales_cte(drugs)}
        SELECT s.id, s.code, s.name, coalesce(sum(x.units), 0)::bigint AS units,
               coalesce(sum(x.value), 0) AS value
        FROM store s LEFT JOIN sales x ON x.store_id = s.id
        WHERE s.id = ANY(CAST(:stores AS smallint[]))
        GROUP BY s.id ORDER BY units DESC, s.name""",
        stores=stores, start=period.start, end=period.end, drugs=drugs,
    )
    if previous:
        before = {
            r["store_id"]: r["units"]
            for r in q.rows(
                db,
                f"WITH {q.sales_cte(drugs)} SELECT store_id, sum(units)::bigint AS units FROM sales GROUP BY 1",
                stores=stores, start=previous.start, end=previous.end, drugs=drugs,
            )
        }
    for s in by_store:
        s["prev_units"] = before.get(s["id"], 0) if previous else None

    customers = None
    if user.can(CUSTOMERS_READ):
        customers = q.one(
            db,
            """SELECT count(*) AS total,
                      count(*) FILTER (WHERE registered_on BETWEEN :start AND :end) AS new
               FROM customer WHERE home_store_id = ANY(CAST(:stores AS smallint[]))""",
            stores=stores, start=period.start, end=period.end,
        )

    return {
        "period": {
            "from": period.start,
            "to": period.end,
            "days": period.days,
            "previous": {"from": previous.start, "to": previous.end} if previous else None,
            "granularity": step,
        },
        "store_count": len(stores),
        "kpis": {
            "units": current_totals["units"],
            "value": current_totals["value"],
            "prev_units": previous_totals["units"],
            "prev_value": previous_totals["value"],
            **stock,
            "customers": customers["total"] if customers else None,
            "new_customers": customers["new"] if customers else None,
        },
        "trend": q.trend(db, stores, period, drugs, step),
        "categories": sorted(by_category.values(), key=lambda c: -c["units"]),
        "top_drugs": by_drug[:10],
        "stores": by_store,
        "alerts": alerts,
    }
