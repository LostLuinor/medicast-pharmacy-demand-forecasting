# DATA.md: Track D pharmacy sales data

Dataset folder: `indian-pharmacy-demand-and-stockout-forecasting/`, named after the Kaggle source dataset it is built from.
In the repo it sits at `Datasets/ProcessedDataset/dataset/`, next to the generator in `Datasets/ProcessedDataset/code/`.
Run every command from the `Datasets/ProcessedDataset/code/` folder; it finds `../dataset/` on its own (or set `DATAGEN_DATA_DIR`).
Paths below written `data/indian-pharmacy-demand-and-stockout-forecasting/...` mean that dataset folder.

Install with `pip install -r requirements.txt`.

**One command:** `python -m datagen all` (about 1 minute). It downloads the source, fits the generator, generates
both scenarios, seals the test window and writes a validation report.

## Source and licence

- **Source:** Kaggle, *Indian Pharmacy Demand & Stockout Forecasting* (`algozenith/indian-pharmacy-demand-and-stockout-forecasting`),
  by Archisman Chakraborty, licensed **CC BY 4.0**. That dataset is **itself synthetic**: 47,424 weekly rows,
  16 stores × 19 drugs × 156 weeks (Jan 2023 – Dec 2025), plus weekly regional disease severity indices.
- **What we changed (CC BY attribution):** we disaggregated weekly to daily, added 24 stores and 131 drugs,
  re-simulated inventory daily, and added promotions, holidays, launches and kickoff events. We dropped the source
  store names because they reference real pharmacy chains, and only a generic store type is kept. No real patient,
  customer or company data is used.
- **Download:** `python -m datagen fetch` uses the Kaggle API (`KAGGLE_USERNAME`/`KAGGLE_KEY`, see `.env.example`).
  Raw files go to `data/indian-pharmacy-demand-and-stockout-forecasting/raw/` and are not committed.
- **Committed data:** the generated tables in `data/indian-pharmacy-demand-and-stockout-forecasting/processed/` (about 11 MB of parquet) are in git, so the
  dataset is usable without Kaggle credentials. `data/indian-pharmacy-demand-and-stockout-forecasting/sealed/` (test answers) and `data/indian-pharmacy-demand-and-stockout-forecasting/truth/`
  (uncensored demand) are **never** committed. `python -m datagen all` rebuilds everything, byte-identical
  (checked against `SEALED_SHA256.txt`).

## How it was generated (`datagen/`)

| Step | Module | What it does |
|---|---|---|
| fetch | `fetch.py` | Downloads the 4 source CSVs and logs their SHA-256 |
| calibrate | `calibrate.py` | Fits one OLS per Kaggle drug on log weekly demand per 50k people: trend, annual sin/cos, lagged (0–2 wk) disease severities from `responds_to`, festival intensity, rainfall. Also store residual effects and NB dispersion. **Only weeks before the sealed window are used.** Output: `data/indian-pharmacy-demand-and-stockout-forecasting/calibration.json` (committed) |
| generate | `generate.py`, `inventory.py`, `catalog.py` | Builds the dimensions, weekly expected demand, daily demand, then a daily inventory simulation that produces observed sales |
| split | `split.py` | Seals the last 28 days, writes the backtest windows and hash, and deletes the full table |
| validate | `validate.py` | Sanity report on history only → `data/indian-pharmacy-demand-and-stockout-forecasting/processed/validation.json` |

### Assumed relationships (the generator's "world")
- **Stores (40):** the 16 Kaggle stores (2 per region × 8 regions) plus 3 new stores per region. New stores take
  catchment population from the lognormal fitted to Kaggle (22k–85k), a store effect from the fitted spread, and a
  lead time by type (chain 4–7 d, independent 6–10, govt generic 10–16, hospital 14–21). Kaggle stores use their
  lead weeks × 7 (minus 0–2 d). Types: 13 chain, 13 independent, 9 govt generic, 5 hospital.
- **Drugs (150):** the 19 Kaggle drugs plus 131 generic molecules (`catalog.py`). Each new drug inherits a Kaggle
  "template" drug's seasonality (amplitude ×lognormal(0, 0.3), phase ±2 weeks) and illness response
  (β ×lognormal(0, 0.25)). Some molecules override the template's diseases (for example antifungals: none).
  Three regimes:
  - *regular* (72): level = template level × exp(N(−0.4, 0.7))
  - *intermittent* (45): about 0.08–1.2 units/day per 50k people with very lumpy daily noise (NB r = 0.8). Stocked
    at 75–100% of stores depending on type.
  - *launch* (14): launch dates from 2024-06-10 to **2025-12-15**, staggered roll-out (chains 0–7 days after
    launch, others 7–42 days), demand ramp 1−exp(−age/τ) with τ ~ U(14, 60) days. The store's launch planning
    estimate is off by ×U(0.4, 1.6). Two drugs launch **inside the sealed window** and have no history at all.
- **Weekly expected demand** (new series):
  `exp(intercept + trend·t + seasonality + Σβ·severity[region, week−lag] + festival + rainfall) × pop/50k × store effect × store-drug affinity (lognormal σ 0.3) × AR(1) weekly shock (ρ 0.6, σ 0.1) × Gamma week shock (r = 1.5 × fitted)`
- **Kaggle anchor series (16 stores × 19 drugs):** each week's demand **is the Kaggle weekly demand**, split over
  days with a multinomial on the day weights. Weekly totals match the source exactly in 99.95% of weeks without
  promotions. Promotion lift and kickoff effects are added on top.
- **Day weights:** day-of-week profile by store type (govt-generic stores shut on Sundays; hospitals busy on
  weekdays). Holidays (`catalog.HOLIDAYS`, national plus regional) scale demand ×0.6, and the day before ×1.15.
  Govt stores close on holidays and independents close with p = 0.2–0.6. Demand on closed days moves to the other
  days of the week.
- **Daily demand:** negative binomial via gamma–Poisson (r about 5 for regular drugs, 3 for launches, 0.8 for
  intermittent drugs).
- **Promotions:** chain stores share a chain-wide calendar per drug, and independents run their own (about 5 events
  per series over 2 years, 7–14 days each). None for govt or hospital stores or intermittent drugs. Uplift is
  lognormal around ×1.4, the price cut 10–25%, and there is a ×0.9 dip for 7 days afterwards. Promotions are
  planned, so `promo_flag` is published for the test window too.
- **Inventory** (`inventory.py`): weekly review on a store-specific weekday with an order-up-to level
  `est·(L+7) + z·σ_cover`. Here `est` is the store's own 28/91-day mean of **observed sales**, so it is censored by
  stock-outs and lags surges. z by type: chain 2.05, independent 1.4, hospital 1.2, govt 0.8. Orders come in pack
  sizes of 1/5/10, 6% of orders arrive 3–10 days late, and 14 drug × region supply shortages (14–35 days) fill only
  0–30% of orders. A day that opens with zero stock sells zero.
- **Price:** the Kaggle list price (new drugs: template price × lognormal(0, 0.5)) × store type (govt generic 0.45,
  hospital 0.92) × store jitter. There is a 0–4% price revision on 2025-04-01 and the discount on promo days.

### Kickoff requirement (sealed window only)
`--scenario kickoff` (the main dataset) differs from `--scenario normal` **only inside 2025-12-01 … 2025-12-28**.
The history is byte-identical across the two, which the pipeline checks.
- **Illness spike:** a flu wave in North, North-West and East (weekly profile 0.35/0.75/1.0/0.85 × +0.6 sev_flu).
  **Analgesic/Antipyretic** demand rises up to ×2.2 there, and other flu-responsive drugs follow their fitted β.
  The published illness table includes the bump.
- **Temporary closures:** 4 stores closed for 3–10 consecutive days (stores and dates are in
  `data/indian-pharmacy-demand-and-stockout-forecasting/sealed/generation_meta.json`). Sales are 0 and `is_open=false`, demand is lost, and chronic drugs see a
  ×1.3 rebound for 2 days after reopening.
- Effect on actual units sold in the window: +2.8% chain-wide, but up to ×1.8 for analgesics in the spike regions (capped by stock-outs).

## Size and fields

**4,054,607 rows** in total: 3,896,143 history plus 158,464 sealed. 40 stores × 150 drugs (5,696 stocked series),
2023-12-04 → 2025-12-28 (108 weeks).

| Table (`data/indian-pharmacy-demand-and-stockout-forecasting/processed/`) | Rows | Columns |
|---|---|---|
| `sales_history.parquet` | 3,896,143 | `store_id, drug_id, sale_date, units_sold, closing_stock, unit_price, promo_flag, is_open` |
| `test_inputs.parquet` | 158,464 | `store_id, drug_id, sale_date, unit_price, promo_flag` (inputs known in advance only) |
| `stores.parquet` | 40 | `store_id, city, state, region, store_type, catchment_population, lead_time_days, source` |
| `drugs.parquet` | 150 | `drug_id, name, category, launch_date, shelf_life_weeks, unit_price_inr, responds_to, source`. `launch_date` is filled for every drug: the 14 launches have their real launch in the data window; the other 136 have the date they were first listed in the chain's catalogue (seeded, 2015-01-01 … 2023-06-30, before the data starts) |
| `illness.parquet` | 7,680 | `region, week_start, disease, severity`: the weekly illness-activity index (8 diseases × 8 regions, weekly from 2023-09-11 so lags are available on day one) |
| `holidays.parquet` | 132 | `holiday_date, region, name, is_national`: the local holiday flag comes from joining on store region and date |

A row exists for every stocked store × drug from its first stocked day. `units_sold = 0` with the previous day's
`closing_stock = 0` is a **stock-out (censored) day, not zero demand**. `is_open = false` means the store was shut.

### Validation (history only, `data/indian-pharmacy-demand-and-stockout-forecasting/processed/validation.json`)
| Check | Value |
|---|---|
| zero-sales rows | 25.0% (regular 7.5%, intermittent 64.7%, launch 12.9%) |
| open days starting with zero stock | 4.4% |
| demand lost to stock-outs | 5.6% |
| closed store-days | 3.7% |
| promo rows | 2.9% |
| series with < 90 days of history | 145 |
| seasonal-naive (same weekday last week) WAPE, 6 backtest windows | 0.68 – 0.74 |
| Paracetamol 500mg weekly sales vs dengue+flu severity (mean corr over regions) | 0.78 |

## Split (sealed before any modelling)

- **Sealed test:** 2025-12-01 … 2025-12-28. `split.py` writes the actuals only to `data/indian-pharmacy-demand-and-stockout-forecasting/sealed/` (gitignored),
  deletes the full generated table, and commits `data/indian-pharmacy-demand-and-stockout-forecasting/SEALED_SHA256.txt`, a SHA-256 of the canonical CSV of the
  sealed actuals. Seed 42 regenerates exactly the same hash.
- **Backtest:** 6 rolling 28-day windows from 2025-06-16 to 2025-11-30 (`data/indian-pharmacy-demand-and-stockout-forecasting/splits.json`). Each window may only
  use rows with `sale_date <= origin`.
- **Ground truth for analysis only:** `data/indian-pharmacy-demand-and-stockout-forecasting/truth/latent_demand.parquet` (history) and
  `data/indian-pharmacy-demand-and-stockout-forecasting/sealed/latent_demand_test*.parquet` hold the uncensored demand. They are **never** used as features or
  training targets, and exist only to show how well stock-out handling recovers true demand.

## Known gaps and biases

- **About 93% of the series are generated** from parameters fitted on a dataset that is itself synthetic. Treat
  the relationships as plausible, not as measured. Some fitted links are weak (Kaggle's Paracetamol–flu link is
  near zero, and chronic drugs have R² ≈ 0.02, so they are mostly trend plus noise).
- The day-of-week and holiday shapes are our assumptions. Kaggle is weekly only.
- Illness severity is published for the week it describes. At a forecast origin the future weeks' values are **not
  known**, so use them only with a lag of at least 1 week (or forecast them). Using the test window's illness
  values is leakage.
- Kickoff closures are not in `test_inputs`, by design: they are a surprise. Store-wide zero days should show up in
  error analysis, not be "predicted".
- Festival intensity and rainfall drive the generator but are not published. They are unobserved drivers.
- No expiry or write-off, returns, inter-store transfers or substitution between molecules is simulated.
- The 16 Kaggle stores and 19 Kaggle drugs share Kaggle's NB noise structure, and generated series have their own.
  A model could in principle tell them apart (the `source` column also says which is which).
