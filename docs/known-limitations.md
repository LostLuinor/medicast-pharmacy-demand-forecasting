# Known limitations

## Data
- **Synthetic data.** The generator decides how promotions, holidays and illness waves move demand, and the models
  learn those same rules. Real data will score worse, and effects the generator leaves out are not modelled.
- Stock on hand in the app is the snapshot from the last day of data (30 Nov 2025), not live stock.

## Forecasts
- **Daily sales are partly luck.** Even the generator's true expected demand scores WAPE 0.42, so about 0.42 is the
  floor; the served model is at 0.485 on the backtest.
- **Weakest groups** (from [evaluation](evaluation.md)): new drugs with under 8 weeks of history (WAPE 0.67), items
  that ran out on 15%+ of days (0.54), and promotion days. These are flagged "don't trust".
- **Bias:** the served mix forecasts the median day, about 13% below average demand. That is right for WAPE but low
  for ordering, so totals and orders use the expected (mean) units instead.
- Bounds hold about 80% of actuals on the backtest; they are not tuned per store, so some stores are over- or
  under-covered.
- The ensemble of all models (`Forecasting/forecast/ensemble.py`, `notebooks/04_ensemble.ipynb`) is not finished.

## App and operations
- Forecasts are made offline; the app does not retrain. A new forecast needs `forecast release` and `load_forecast`.
- Reorders assume one order a week per item and the store's fixed lead time; minimum order sizes, pack sizes and
  expiry are not modelled.
- The sign-in rate limit is in memory, so it is per server process. Before deploying: HTTPS with
  `COOKIE_SECURE=true`, `SHOW_DEMO_ACCOUNTS=false`, and a password per user.
- No deployed URL, Dockerfile for the app or CI workflow.
