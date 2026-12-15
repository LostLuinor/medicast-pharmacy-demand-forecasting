"""SQL shared by several endpoints. All values are bound parameters."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.deps import Period

Granularity = Literal["auto", "day", "week", "month"]


def rows(db: Session, sql: str, **params: Any) -> list[dict]:
    """Run a query and return plain dicts (Decimals become floats)."""
    return [
        {k: float(v) if isinstance(v, Decimal) else v for k, v in r._mapping.items()}
        for r in db.execute(text(sql), params)
    ]


def one(db: Session, sql: str, **params: Any) -> dict | None:
    found = rows(db, sql, **params)
    return found[0] if found else None


def like(term: str) -> str:
    """A 'contains' pattern for ILIKE with the wildcards in the user's text escaped."""
    escaped = term.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def drug_ids_for(db: Session, categories: list[str] | None) -> list[int] | None:
    """Drug ids in the chosen categories; None means no category filter."""
    if not categories:
        return None
    return list(
        db.execute(
            text("SELECT id FROM drug WHERE category = ANY(CAST(:c AS text[]))"), {"c": categories}
        ).scalars()
    )


def sales_cte(drug_ids: list[int] | None) -> str:
    """`sales(store_id, sale_date, units, value)` for :stores between :start and :end.

    Uses the store/day rollup unless specific drugs were asked for.
    """
    where = "store_id = ANY(CAST(:stores AS smallint[])) AND sale_date BETWEEN :start AND :end"
    if drug_ids is None:
        return f"sales AS (SELECT store_id, sale_date, units, value FROM store_day_sales WHERE {where})"
    return f"""sales AS (
        SELECT store_id, sale_date, sum(units_sold) AS units, sum(units_sold * unit_price) AS value
        FROM daily_sales
        WHERE drug_id = ANY(CAST(:drugs AS smallint[])) AND {where}
        GROUP BY store_id, sale_date
    )"""


def totals(db: Session, stores: list[int], period: Period | None, drugs: list[int] | None) -> dict:
    if period is None:
        return {"units": None, "value": None}
    return one(
        db,
        f"WITH {sales_cte(drugs)} SELECT coalesce(sum(units), 0)::bigint AS units, "
        "coalesce(sum(value), 0) AS value FROM sales",
        stores=stores, start=period.start, end=period.end, drugs=drugs,
    )


def pick_granularity(period: Period, wanted: Granularity) -> str:
    if wanted != "auto":
        return wanted
    return "day" if period.days <= 62 else "week" if period.days <= 400 else "month"


def _bucket_start(d: date, granularity: str) -> date:
    if granularity == "week":
        return d - timedelta(days=d.weekday())
    if granularity == "month":
        return d.replace(day=1)
    return d


def _bucket_end(start: date, granularity: str) -> date:
    if granularity == "week":
        return start + timedelta(days=6)
    if granularity == "month":
        return (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return start


def trend(
    db: Session,
    stores: list[int],
    period: Period,
    drugs: list[int] | None,
    granularity: str,
) -> list[dict]:
    """One row per day/week/month. When the previous period exists, each row also carries the
    units and value from the same position in that previous period (shifted by the period length)."""

    def grouped(p: Period, offset: int) -> dict[date, dict]:
        found = rows(
            db,
            f"""WITH {sales_cte(drugs)}
            SELECT date_trunc(:g, (sale_date + CAST(:shift AS int))::timestamp)::date AS bucket,
                   sum(units)::bigint AS units, sum(value) AS value
            FROM sales GROUP BY 1""",
            stores=stores, start=p.start, end=p.end, drugs=drugs, g=granularity, shift=offset,
        )
        return {r["bucket"]: r for r in found}

    current = grouped(period, 0)
    prev = period.previous
    before = grouped(prev, period.days) if prev else None
    out = []
    bucket = _bucket_start(period.start, granularity)
    while bucket <= period.end:
        end = _bucket_end(bucket, granularity)
        row = current.get(bucket, {})
        item = {
            "date": bucket,
            "units": row.get("units", 0),
            "value": row.get("value", 0),
            "partial": bucket < period.start or end > period.end,
            "prev_units": None,
            "prev_value": None,
        }
        if before is not None:
            item["prev_units"] = before.get(bucket, {}).get("units", 0)
            item["prev_value"] = before.get(bucket, {}).get("value", 0)
        out.append(item)
        bucket = end + timedelta(days=1)
    return out


def drug_totals(
    db: Session, stores: list[int], period: Period, drugs: list[int] | None
) -> list[dict]:
    """Units and value per drug, best sellers first."""
    return rows(
        db,
        """
        SELECT d.id, d.code, d.name, d.category, t.units, t.value
        FROM (
            SELECT drug_id, sum(units_sold)::bigint AS units, sum(units_sold * unit_price) AS value
            FROM daily_sales
            WHERE store_id = ANY(CAST(:stores AS smallint[])) AND sale_date BETWEEN :start AND :end
              AND (CAST(:drugs AS smallint[]) IS NULL OR drug_id = ANY(CAST(:drugs AS smallint[])))
            GROUP BY drug_id
        ) t
        JOIN drug d ON d.id = t.drug_id
        ORDER BY t.units DESC, d.name
        """,
        stores=stores, start=period.start, end=period.end, drugs=drugs,
    )


_PERIOD_SALES = """
    SELECT store_id, drug_id, sum(units_sold)::bigint AS units, sum(units_sold * unit_price) AS value
    FROM daily_sales
    WHERE store_id = ANY(CAST(:stores AS smallint[])) AND sale_date BETWEEN :start AND :end
    GROUP BY store_id, drug_id
"""
_NO_PERIOD_SALES = """
    SELECT CAST(NULL AS smallint) AS store_id, CAST(NULL AS smallint) AS drug_id,
           CAST(0 AS bigint) AS units, CAST(0 AS numeric) AS value
    WHERE false
"""

# One row per stocked store-drug pair in :stores, with sales for the chosen period and stock status.
# Days of cover and status describe today's stock, so they use the last 28 days of data.
_INVENTORY = """
recent AS (
    SELECT store_id, drug_id, sum(units_sold)::int AS units_28d
    FROM daily_sales
    WHERE store_id = ANY(CAST(:stores AS smallint[])) AND sale_date > CAST(:data_to AS date) - 28
    GROUP BY store_id, drug_id
),
period_sales AS ({period_sales}),
outs AS (
    SELECT store_id, drug_id, count(*)::int AS days
    FROM stockout_day
    WHERE store_id = ANY(CAST(:stores AS smallint[])) AND sale_date BETWEEN :start AND :end
    GROUP BY store_id, drug_id
),
inv AS (
    SELECT i.id, i.store_id, i.drug_id, s.code AS store_code, s.name AS store_name,
           d.code AS drug_code, d.name AS drug_name, d.category,
           i.current_stock, i.reorder_level, i.last_updated_at,
           coalesce(r.units_28d, 0) AS units_28d,
           coalesce(p.units, 0) AS units_period,
           coalesce(p.value, 0) AS value_period,
           coalesce(o.days, 0) AS stockout_days,
           CASE WHEN r.units_28d > 0 THEN round(i.current_stock * 28.0 / r.units_28d, 1) END AS days_of_cover,
           CASE WHEN i.current_stock <= 0 THEN 'out'
                WHEN i.current_stock <= i.reorder_level THEN 'low' ELSE 'ok' END AS status
    FROM inventory i
    JOIN store s ON s.id = i.store_id
    JOIN drug d ON d.id = i.drug_id
    LEFT JOIN recent r ON r.store_id = i.store_id AND r.drug_id = i.drug_id
    LEFT JOIN period_sales p ON p.store_id = i.store_id AND p.drug_id = i.drug_id
    LEFT JOIN outs o ON o.store_id = i.store_id AND o.drug_id = i.drug_id
    WHERE i.store_id = ANY(CAST(:stores AS smallint[])) AND i.first_stocked_on <= :data_to
)
"""


INVENTORY_CTE = _INVENTORY.format(period_sales=_PERIOD_SALES)
# Stock position only (units_period and value_period are 0): much cheaper over long date ranges.
STOCK_CTE = _INVENTORY.format(period_sales=_NO_PERIOD_SALES)


def inventory_params(stores: list[int], period: Period) -> dict:
    return {"stores": stores, "start": period.start, "end": period.end, "data_to": period.data_to}
