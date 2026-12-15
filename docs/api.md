# API reference

FastAPI, under `/api`. The full, always-current reference (OpenAPI) is served by the app at
**http://localhost:8000/api/docs**; the JSON schema is at `/api/openapi.json`.

- **Sign-in:** a session cookie (HttpOnly) from `POST /api/auth/login`. Every endpoint except `health`, `version`
  and `auth/demo-accounts` needs it, and returns `401` without it.
- **Writes** need the header `X-Requested-With: medicast`.
- **Store access:** filters are query parameters (`store_id`, `region`, `store_type`, `category`, all repeatable,
  and `from`, `to`). Asking for a store you cannot access returns `403`.
- **Errors** are JSON `{"detail": "..."}` with a plain message: `400`/`422` bad input, `404` not found, `409` a
  change that conflicts with existing data.

## System

| Endpoint | Returns |
|---|---|
| `GET /api/health` | `{"status": "ok"}` once the database answers |
| `GET /api/version` | `version`, `commit` (git SHA), and `model`: the forecast being served (`name`, `run_id`, `release_file`, `trained_through`, `window`, `activated_at`) |

## Forecasts

| Endpoint | Returns |
|---|---|
| `GET /api/forecasts/model` | The served model, its backtest scores and the other candidates |
| `GET /api/forecasts?days=1..28` | Per store and drug: forecast and expected units over the next `days`, stock, days of cover, `dont_trust` + reason. Filters: `flagged`, `runs_out`, `category`, `search`; `sort`, `order`, `page`, `page_size`; plus `totals` |
| `GET /api/forecasts/daily?store_id=&drug_id=` | One item day by day: recent sales, then `forecast`, `low`, `high` (80% range), `expected`, `dont_trust`, `reason` |
| `GET /api/forecasts/chain` | Daily totals over your stores (optionally `drug_id`, `category`): sales history and forecast |
| `GET /api/forecasts/reorder` | Suggested orders: expected need until the next delivery + safety stock − stock on hand |
| `GET /api/forecasts/reorder/export.csv` | The same as CSV |
| `GET /api/forecasts/runs`, `POST /api/forecasts/runs/{id}/activate` | Loaded runs; switch the served run (admins only) |

## Operations data

| Endpoint | What |
|---|---|
| `POST auth/login`, `auth/logout`, `auth/password`, `GET auth/me` | Sessions |
| `GET dashboard` | KPIs, trend with previous period, categories, top drugs, store comparison, alerts |
| `GET inventory`, `inventory/export.csv`, `inventory/adjustments`, `PATCH inventory/{id}` | Stock and stock counts |
| `GET drugs`, `drugs/{code}`, `stores`, `stores/{code}` | Catalogue and stores |
| `GET`, `POST customers` | Customers |
| `GET team`, `POST team/logins`, `PUT team/logins/{id}`, `PUT team/employees/{id}/home-store` | Staff and access |

The forecasting package also has its own small API (`Forecasting/forecast/api.py`); see the
[Forecasting README](../Forecasting/README.md#api).
