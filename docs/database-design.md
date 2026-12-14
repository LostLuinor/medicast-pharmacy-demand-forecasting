# MediCast database design (PostgreSQL 16) — simple version

Status: **draft for review**. Nothing has been created yet.

Scope: a working web app over the processed dataset. Out of scope for now: illness/disease and holiday tables,
transactions/payments, purchase orders, and ML/prediction tables. These can be added later as new migrations
without changing the tables below. The ML training code can still read the parquet files directly.

## Approach
- PostgreSQL 16 in Docker, one database `medicast`, default `public` schema.
- Tables defined as SQLAlchemy 2.0 models, created through Alembic migrations.
- Integer identity primary keys; the dataset codes (`S01`, `D001`) are kept as unique `code` columns.
- `created_at` / `updated_at` (timestamptz) on every table except `daily_sales`.
- One re-runnable seed script loads the parquet files (bulk `COPY`) and generates synthetic people.

## Diagram

```mermaid
erDiagram
  ORGANISATION ||--o{ STORE : owns
  ORGANISATION ||--o{ EMPLOYEE : employs
  STORE ||--o{ EMPLOYEE : "works at"
  EMPLOYEE |o--o| APP_USER : "logs in as"
  STORE ||--o{ CUSTOMER : "home store"
  STORE ||--o{ INVENTORY : stocks
  DRUG ||--o{ INVENTORY : ""
  INVENTORY ||--o{ DAILY_SALES : "daily history"
```

## Tables (8)

| Table | Columns | Rows / source |
|---|---|---|
| `organisation` | **id**, name (`MediCast`), hq_address, hq_city, hq_state, phone, email, website | 1 |
| `store` | **id**, organisation_id → organisation, code UQ (`S01`), name (`MediCast Pune`), store_type (`chain`, `independent`, `govt_generic`, `hospital`), region, address_line, city, state, pincode, latitude, longitude, phone, catchment_population, lead_time_days, is_active | 40 from `stores.parquet`; address, pincode, phone generated; lat/long = approx. city centre |
| `drug` | **id**, code UQ (`D001`), name, category, launch_date, shelf_life_weeks, list_price_inr, is_active | 150 from `drugs.parquet` |
| `inventory` | **id**, store_id → store, drug_id → drug, UQ(store_id, drug_id), current_stock, reorder_level, first_stocked_on, last_updated_at | 5,696 store-drug pairs. `current_stock` = the last `closing_stock` in the history. Also acts as "which store stocks which drug" |
| `daily_sales` | **store_id**, **drug_id**, **sale_date** (PK), units_sold, closing_stock, unit_price, promo_flag, is_open; FK (store_id, drug_id) → inventory | 3,896,143 from `sales_history.parquet`. Read-only training data |
| `employee` (workers) | **id**, organisation_id → organisation, store_id → store (NULL = head office), employee_code UQ, full_name, role (`store_manager`, `pharmacist`, `assistant`, `admin`), email UQ, phone, hired_on, is_active | Synthetic: about 3–4 per store + a few head-office staff |
| `app_user` | **id**, employee_id → employee UQ NULL, email UQ, password_hash, role (`admin`, `store_manager`, `pharmacist`, `viewer`), is_active, last_login_at | Synthetic, one per employee who needs a login |
| `customer` | **id**, organisation_id → organisation, customer_code UQ, full_name, phone, email, gender, birth_year, city, home_store_id → store | Synthetic |

Indexes: `daily_sales` PK (store_id, drug_id, sale_date) + index on `sale_date`; FK columns indexed.
