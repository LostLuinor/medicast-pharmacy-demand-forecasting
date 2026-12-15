"""Export a read-only snapshot of the database as JSON mock data for the frontend.

The frontend is not connected to the API yet; it reads these files from app/frontend/static/mock/.
Run from app/backend/:  python -m scripts.export_mock
"""

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text

from app.config import BACKEND_DIR
from app.db import engine

OUT = (BACKEND_DIR / ".." / "frontend" / "static" / "mock").resolve()

QUERIES = {
    "meta": """
        SELECT o.name AS organisation, o.hq_city, o.email, o.website,
               (SELECT max(sale_date) FROM daily_sales) AS data_as_of,
               (SELECT min(sale_date) FROM daily_sales) AS data_from
        FROM organisation o LIMIT 1
    """,
    "stores": """
        SELECT id, code, name, store_type, region, address_line, city, state, pincode,
               latitude::float AS latitude, longitude::float AS longitude, phone,
               catchment_population, lead_time_days, is_active
        FROM store ORDER BY id
    """,
    "drugs": """
        SELECT id, code, name, category, launch_date, shelf_life_weeks,
               list_price_inr::float AS list_price_inr, is_active
        FROM drug ORDER BY id
    """,
    "employees": """
        SELECT e.id, e.employee_code AS code, e.full_name, e.role, e.store_id, e.email, e.phone,
               e.hired_on, e.is_active, (u.id IS NOT NULL) AS has_login
        FROM employee e LEFT JOIN app_user u ON u.employee_id = e.id ORDER BY e.id
    """,
    "customers": """
        SELECT id, customer_code AS code, full_name, phone, email, gender, birth_year, city,
               home_store_id AS store_id, created_at::date AS created_on
        FROM customer ORDER BY id
    """,
    # Current stock plus last-28-day activity per store-drug pair.
    "inventory": """
        WITH last AS (SELECT max(sale_date) AS d FROM daily_sales),
        recent AS (
            SELECT s.store_id, s.drug_id, s.units_sold, s.is_open,
                   lag(s.closing_stock) OVER (PARTITION BY s.store_id, s.drug_id ORDER BY s.sale_date) AS prev_stock,
                   s.sale_date
            FROM daily_sales s, last
            WHERE s.sale_date > last.d - 29
        ),
        agg AS (
            SELECT store_id, drug_id,
                   sum(units_sold) FILTER (WHERE sale_date > (SELECT d FROM last) - 28) AS units_28d,
                   count(*) FILTER (WHERE sale_date > (SELECT d FROM last) - 28
                                     AND is_open AND units_sold = 0 AND prev_stock = 0) AS stockout_days_28d
            FROM recent GROUP BY store_id, drug_id
        )
        SELECT i.id, i.store_id, i.drug_id, i.current_stock, i.reorder_level, i.first_stocked_on,
               coalesce(a.units_28d, 0)::int AS units_28d, coalesce(a.stockout_days_28d, 0)::int AS stockout_days_28d
        FROM inventory i LEFT JOIN agg a USING (store_id, drug_id)
        ORDER BY i.store_id, i.drug_id
    """,
    "sales_store_week": """
        SELECT store_id, date_trunc('week', sale_date)::date AS week,
               sum(units_sold)::int AS units,
               round(sum(units_sold * unit_price))::bigint AS value,
               count(DISTINCT sale_date) FILTER (WHERE NOT is_open)::int AS closed_days
        FROM daily_sales GROUP BY 1, 2 ORDER BY 1, 2
    """,
    "sales_drug_week": """
        SELECT drug_id, date_trunc('week', sale_date)::date AS week, sum(units_sold)::int AS units
        FROM daily_sales GROUP BY 1, 2 ORDER BY 1, 2
    """,
}


def default(o):
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    if isinstance(o, Decimal):
        return float(o)
    raise TypeError(type(o))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with engine.connect() as conn:
        for name, sql in QUERIES.items():
            rows = [dict(r._mapping) for r in conn.execute(text(sql))]
            payload = rows[0] if name == "meta" else rows
            path = OUT / f"{name}.json"
            path.write_text(json.dumps(payload, default=default, separators=(",", ":")))
            print(f"{name:18s} {len(rows):>6} rows  {path.stat().st_size / 1024:7.0f} KB")


if __name__ == "__main__":
    main()
