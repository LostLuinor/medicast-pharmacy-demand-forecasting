# MediCast backend

FastAPI + PostgreSQL 16. Setup and run commands are in the [root README](../../README.md); table design is in
[database-design.md](../../docs/database-design.md). Interactive API docs: `/api/docs`.

## Layout

| Path | What |
|---|---|
| `app/main.py` | App, error handling, serves the built frontend |
| `app/deps.py` | Sign-in check, **store access**, date period (every data endpoint uses these) |
| `app/permissions.py` | What each role may do |
| `app/queries.py` | Shared SQL |
| `app/routers/` | One module per area |
| `alembic/versions/` | Migrations |
| `scripts/seed.py`, `scripts/seed_access.py` | Data loader; store access and area managers |
| `app/forecast_release.py`, `scripts/load_forecast.py` | Loads a forecast release (`Forecasting/outputs/release`) into `forecast_run` / `demand_forecast` |
| `tests/` | API tests against a throwaway database |

## Endpoints (under `/api`)

| Endpoint | What |
|---|---|
| `POST auth/login`, `auth/logout`, `auth/password`, `GET auth/me` | Sessions |
| `GET dashboard` | KPIs, trend with previous period, categories, top drugs, store comparison, alerts |
| `GET inventory`, `inventory/export.csv`, `inventory/adjustments`, `PATCH inventory/{id}` | Stock and stock counts |
| `GET drugs`, `drugs/{code}`, `stores`, `stores/{code}` | Catalogue and stores |
| `GET`, `POST customers` | Customers |
| `GET team`, `POST team/logins`, `PUT team/logins/{id}`, `PUT team/employees/{id}/home-store` | Staff and access |
| `GET forecasts/model` | Which forecasting model is serving, its backtest scores, and the other candidates |
| `GET forecasts` | Per store and drug: units forecast over the next `days` (1–28), stock on hand, days of cover, "don't trust" flag |
| `GET forecasts/daily?store_id=&drug_id=` | One item day by day: recent sales and the forecast with its 80% range |
| `GET forecasts/chain` | Daily totals over your stores (filter by `drug_id` or `category`): history and forecast |
| `GET forecasts/reorder`, `forecasts/reorder/export.csv` | Suggested orders: expected units until the next order arrives + safety stock − stock on hand |
| `GET forecasts/runs`, `POST forecasts/runs/{id}/activate` | Loaded forecast runs; switch which one is served (admins) |
| `GET health`, `version` | Operations |

Filters are query parameters: `store_id`, `region`, `store_type`, `category` (all repeatable), `from`, `to`.
Asking for a store you cannot access returns `403`. Writes need the header `X-Requested-With: medicast`.

**Forecasts** are made offline by the forecasting code and loaded as a *run*; the API serves the active run, so a
request never waits for a model. Each day has `forecast` (the point forecast, scored by WAPE), `low`/`high` (80% range),
`expected` (mean units: what totals and orders add up) and `dont_trust` + `reason`. Store access applies as everywhere.

## Other commands (from `app/backend/`)

- Reload all data from scratch: `python -m scripts.seed --reset`
- Schema change: edit `app/models.py`, then `alembic revision --autogenerate -m "..."` and `alembic upgrade head`
- psql shell: `docker exec -it medicast-db psql -U medicast -d medicast`
- Stop the database: `docker compose down` (data stays in the `medicast_pgdata` volume)
