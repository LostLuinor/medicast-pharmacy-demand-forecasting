# MediCast frontend

SvelteKit 3 + Svelte 5 + TypeScript, built as a single-page app (`adapter-static`). Charts use Chart.js.
**Not connected to the backend yet:** it reads a JSON snapshot of the database from `static/mock/`.

## Run (from `app/frontend/`)

```powershell
npm install
npm run dev
```

Open http://localhost:5173 and sign in with any staff member's full name and the password `demo`
(the login page lists one admin, one store manager and one pharmacist). Admins can switch between stores
from the top bar; everyone else sees their own store.

- `npm run check`: type-check
- `npm run build`: production build into `build/`

## Screens

| Route | Screen |
|---|---|
| `/login` | Sign in |
| `/` | Dashboard: KPIs, weekly sales, top drugs and categories, items needing attention |
| `/prediction` | Placeholder, to be designed last |
| `/inventory` | Stock vs reorder level, status filters, "Update count" |
| `/drugs`, `/drugs/[code]` | Catalogue and per-drug sales history + stock by store |
| `/customers` | Customer stats, list and "Add customer" |
| `/stores`, `/stores/[code]` | Store directory and per-store details + sales history |

## How data flows

All screens get data only through `src/lib/api.ts`. Today it fetches `static/mock/*.json` and keeps writes
(new customers, stock counts) in the browser's localStorage. To connect FastAPI later, change only `api.ts`.

Refresh the snapshot after reseeding the database (from `app/backend/`):

```powershell
.\.venv\Scripts\python -m scripts.export_mock
```

To reset the demo writes, clear the `medicast.mock.*` keys in the browser's localStorage.

## Layout

| Path | What |
|---|---|
| `src/lib/api.ts` | Data access (mock now, API later) |
| `src/lib/types.ts` | Types mirroring the database tables |
| `src/lib/session.svelte.ts` | Signed-in worker and selected store |
| `src/lib/format.ts`, `scope.ts`, `charts.ts` | Formatting, store filtering, chart configs |
| `src/lib/components/` | Chart, StatCard, StatusBadge, Modal, Pagination, SearchInput, Icon |
| `src/routes/(app)/` | Signed-in screens (shared sidebar and top bar) |
