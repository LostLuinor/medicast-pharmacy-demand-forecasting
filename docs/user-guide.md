# Using the MediCast web app

For store staff and the operations team. Setup is in the [root README](../README.md); once the app is running,
open http://localhost:5173 (development) or http://localhost:8000 (built app).

## Signing in

Sign in with your work email and password. In the local demo every seeded login shares the password in
`SEED_USER_PASSWORD` in `app/backend/.env`. With `SHOW_DEMO_ACCOUNTS=true` the sign-in page lists one account per
role: click one to fill in the email.

What you can see depends on two things, set per login under **Team & access**:

| Role | Can |
|---|---|
| Admin | everything: all pages, logins and store access, and which forecast run is served |
| Area manager, Store manager | dashboards, stock counts, customers, view staff |
| Pharmacist | dashboards, stock counts, customers |
| Viewer | read-only sales, stock and forecasts |

**Stores:** you only ever see the stores your login has access to. The API checks this on every request.

## Filters

The bar above each page applies to everything below it:

- **Stores:** one, several or all of your stores.
- **Categories:** drug categories.
- **Dates:** the sales period (where the page shows past sales).
- **Search:** a drug name or code.

The data runs to 30 Nov 2025 (shown at the bottom left).

## Pages

| Page | What it is for |
|---|---|
| **Dashboard** | Sales, units and trend against the previous period; stock health; the items that need attention (out of stock first, then best sellers running low); top drugs and store comparison |
| **Inventory** | Stock against reorder levels, days of cover and stock-out days per item. **Count** records a stock count (with a note); the clock icon shows past counts. **Export CSV** downloads the list |
| **Drugs** | The catalogue with sales and stock; open a drug for its stock in each store |
| **Stores** | Each store's details, monthly summary and staff |
| **Customers** | Registered customers of your stores; add a customer |
| **Team & access** | Staff and logins. Admins create logins, set the role and choose each login's stores |
| **Prediction** | The demand forecast for the next 28 days (below) |

## Prediction: the forecast and what to order

The badge at the top shows which model is being served and its backtest score (WAPE: the share of units the
forecast was off by; lower is better).

**The four numbers**

| Card | Meaning |
|---|---|
| Expected units | Units you should expect to sell over the chosen days. These add up across stores and the chain |
| Will run out | Items whose current stock won't cover the expected units |
| Don't trust | Items flagged for a check by hand: new drugs, frequent stock-outs, or a wide range |
| Units to order now | The total of the suggested orders |

**The chart** shows the last 8 weeks of sales (blue), then the forecast (orange, solid) and the expected units
(orange, dashed). **Table** shows the same numbers as a table.

**Forecast by item**
- Choose the next 7, 14 or 28 days, and filter to **Will run out** or **Don't trust**.
- Click a column heading to sort.
- Click an item to open it day by day. The shaded band is the 80% range: on about 8 days in 10, sales should land
  inside it. Any warning for the item is shown above the chart.

**Suggested orders**
- For each item: expected units until the delivery after this one arrives (lead time + 7 days), plus safety stock,
  minus stock on hand. The [reorder guide](reorder_guide.md) explains it.
- Items marked **Check first** are flagged: look at them before ordering.
- **Export CSV** downloads the orders for your filters.

**Forecast vs expected units:** the forecast is the most likely day (the middle value, which WAPE rewards).
Expected units is the average, which is what you add up for totals and orders. Expected is a little higher because
some days sell far more than usual.

## When something goes wrong

| You see | Do |
|---|---|
| "Please sign in." | Your session ended (after the set hours, or a sign-out elsewhere): sign in again |
| A red bar with **Try again** | The server could not be reached or refused the request; click Try again. If a store vanished, your access was changed |
| "No forecast loaded yet" on Prediction | An admin needs to load one: see the [runbook](runbook.md) |
