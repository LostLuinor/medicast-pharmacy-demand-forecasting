# MediCast frontend

SvelteKit 3 + Svelte 5 + TypeScript, built as a single-page app. Charts use Chart.js. All data comes from the
[FastAPI backend](../backend/); setup is in the [root README](../../README.md).

```powershell
npm run dev      # http://localhost:5173, proxies /api to the backend on port 8000
npm run check    # type-check
npm run build    # production build into build/, which the backend serves
```

## Screens

| Route | Screen | Filters |
|---|---|---|
| `/` | Dashboard | stores, dates, categories |
| `/inventory` | Stock, stock counts and history, CSV export | stores, dates, categories, status, search |
| `/drugs`, `/drugs/[code]` | Catalogue, per-drug trend and stock by store | stores, dates, categories, search |
| `/stores`, `/stores/[code]` | Directory and per-store detail | stores, dates, region, type, categories |
| `/customers` | Customer list, charts, add customer | stores, gender, age, joined date, search |
| `/team` | Staff and store access (admins edit, managers view) | stores, role, login, search |
| `/prediction` | Placeholder | |

Store, date and category filters carry across screens and are remembered per user.

## Layout

| Path | What |
|---|---|
| `src/lib/api.ts`, `query.svelte.ts` | API client; refetch when filters change |
| `src/lib/session.svelte.ts`, `filters.svelte.ts` | Signed-in user; shared filters |
| `src/lib/charts.ts`, `format.ts`, `types.ts` | Chart configs, formatting, API shapes |
| `src/lib/components/` | Filters, charts, table and dialog parts |
| `src/routes/(app)/` | Signed-in screens |
