# MediCast database design (PostgreSQL 16)

Created by the Alembic migrations in `app/backend/alembic/versions/` (`0001` core tables, `0002` access and
application tables) and filled by `scripts/seed.py`. All people data is synthetic.

## Diagram

```mermaid
erDiagram
  ORGANISATION ||--o{ STORE : owns
  ORGANISATION ||--o{ EMPLOYEE : employs
  STORE ||--o{ EMPLOYEE : "is base of"
  EMPLOYEE |o--o| APP_USER : "logs in as"
  APP_USER ||--o{ USER_STORE_ACCESS : "may see"
  STORE ||--o{ USER_STORE_ACCESS : "visible to"
  APP_USER ||--o{ AUTH_SESSION : "signed in as"
  STORE ||--o{ CUSTOMER : "home store"
  STORE ||--o{ INVENTORY : stocks
  DRUG ||--o{ INVENTORY : ""
  INVENTORY ||--o{ DAILY_SALES : "daily history"
  INVENTORY ||--o{ STOCK_ADJUSTMENT : "counted in"
```

## Tables

| Table | Key columns | Rows / source |
|---|---|---|
| `organisation` | **id**, name, HQ details | 1 |
| `store` | **id**, code UQ, name, store_type, region, city, lead_time_days | 40 from the dataset |
| `drug` | **id**, code UQ, name UQ, category, list_price_inr, shelf_life_weeks | 150 from the dataset |
| `inventory` | **id**, UQ(store_id, drug_id), current_stock, reorder_level, first_stocked_on | 5,696 |
| `daily_sales` | **store_id, drug_id, sale_date**, units_sold, closing_stock, unit_price, promo_flag, is_open | 3,896,143, load-only |
| `employee` | **id**, store_id (base store, NULL = not tied to one), employee_code UQ, role, email UQ | synthetic |
| `app_user` | **id**, employee_id UQ, email UQ, password_hash, role, **all_stores**, is_active | synthetic |
| `user_store_access` | **user_id, store_id** | the stores a login may see when `all_stores` is false |
| `auth_session` | **token_hash**, user_id, expires_at | one per signed-in browser |
| `stock_adjustment` | **id**, inventory_id, user_id, old_count, new_count, note, created_at | audit trail of stock counts |
| `customer` | **id**, customer_code UQ, full_name, phone, home_store_id, **registered_on** | synthetic |

## Store access

`employee.store_id` says where a person works. It does **not** grant access. A login sees every store when
`app_user.all_stores` is true, and otherwise exactly the rows in `user_store_access`. This lets an area manager
cover several stores, or a pharmacist cover a second one, without changing where they are based.
Roles (`admin`, `area_manager`, `store_manager`, `pharmacist`, `viewer`) decide which actions are allowed.

## Rollups (materialized views)

| View | Contents | Why |
|---|---|---|
| `store_day_sales` | units, value, open flag per store per day (29,120 rows) | dashboard totals and trends without scanning 3.9M rows |
| `stockout_day` | store, drug, date where an open store had nothing to sell (128,899 rows) | needs a window over the whole history, about 2 s to compute |

Sales history is load-only, so they are refreshed by `scripts/seed.py`. Refresh them after any other load into
`daily_sales`.

## Indexes on the large table

`daily_sales`: primary key `(store_id, drug_id, sale_date)`, a BRIN index on `sale_date` (the table is stored in
date order, migration 0004) and `(drug_id, sale_date)`. Plans before and after: [query-plans.md](query-plans.md).
Arbitrary date ranges are aggregated from this table directly; the API raises `work_mem` to 32 MB for it.

## Not modelled yet

Illness and holiday data, purchase orders and payments. Forecasts are stored in `forecast_run` and `demand_forecast` (migration 0003). The forecasting code reads the
parquet files or `daily_sales` directly.
