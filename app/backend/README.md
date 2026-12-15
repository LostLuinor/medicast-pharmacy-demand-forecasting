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
| `GET health`, `version` | Operations |

Filters are query parameters: `store_id`, `region`, `store_type`, `category` (all repeatable), `from`, `to`.
Asking for a store you cannot access returns `403`. Writes need the header `X-Requested-With: medicast`.

## Other commands (from `app/backend/`)

- Reload all data from scratch: `python -m scripts.seed --reset`
- Schema change: edit `app/models.py`, then `alembic revision --autogenerate -m "..."` and `alembic upgrade head`
- psql shell: `docker exec -it medicast-db psql -U medicast -d medicast`
- Stop the database: `docker compose down` (data stays in the `medicast_pgdata` volume)
