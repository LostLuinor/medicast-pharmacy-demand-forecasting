# Evaluation and error analysis

All numbers come from the files in `Forecasting/outputs/`, produced by `python -m forecast level2`,
`python -m forecast compare` (every model, `level2_all_models.csv`) and `python -m forecast ablation`.

## How we test
- **6 past test months**, one after another: forecast dates 2025-06-15, 07-13, 08-10, 09-07, 10-05 and 11-02,
  each followed by 28 days to forecast. That's 921,985 store × medicine × day forecasts in total.
- For each test month, models are trained **only on data up to its forecast date**. Never random splits.
- Score: **WAPE** = total amount we were off ÷ total actually sold. Lower is better.
- Range check: the share of actual days that fall inside our low–high range (we aim for 80%).
- Actual sales include stock-out days (0 sold) and closed days, exactly as the sealed month will be scored.

## Model comparison (Level 2)

About 30 models, every one scored on the same 6 windows and the same 921,985 rows
(`level2_all_models.csv`, per window in `level2_all_models_by_window.csv`). The range column is blank for models
that only produced the scored window (no validation month to fit a range on).

| Model | Kind | WAPE | Better than baseline | Bias | Chain-day WAPE | Inside the 80% range |
|---|---|---|---|---|---|---|
| **Mix: neural net v2 + GRU + LightGBM (median)** | equal-weight mix | **0.485** | **31.2%** | −13.1% | 0.131 | 80.4% |
| Neural net v2 (raw last 56 days, 5 seeds) | neural net | 0.486 | 30.9% | −13.7% | 0.137 | 80.2% |
| Neural net v2 (raw last 28 days, 5 seeds) | neural net | 0.487 | 30.8% | −13.9% | 0.139 | 80.1% |
| GRU over the last 112 days | sequence model | 0.488 | 30.7% | −12.6% | 0.126 | 80.4% |
| Transformer over the last 112 days | sequence model | 0.489 | 30.6% | −11.9% | 0.120 | 79.9% |
| LightGBM, median sales | boosted trees | 0.490 | 30.4% | −13.1% | 0.131 | 80.1% |
| Neural net v1 (MLP + embeddings) | neural net | 0.490 | 30.3% | −13.7% | 0.138 | 79.9% |
| XGBoost, median sales | boosted trees | 0.491 | 30.2% | −11.1% | 0.111 | 80.1% |
| LightGBM, median demand | boosted trees | 0.492 | 30.1% | −9.7% | 0.097 | 80.0% |
| LightGBM, mean sales | boosted trees | 0.498 | 29.2% | −1.7% | **0.036** | 79.8% |
| LightGBM, mean demand (first Level 2 model) | boosted trees | 0.508 | 27.9% | +2.9% | 0.040 | 79.9% |
| Blend LightGBM + smoothing | mix | 0.508 | 27.8% | +2.6% | 0.038 | 79.8% |
| N-HiTS | deep time series | 0.524 | 25.5% | −13.1% | 0.150 | – |
| Chronos-Bolt base (pre-trained, no training on our data) | foundation model | 0.524 | 25.5% | −10.9% | 0.140 | – |
| TiDE | deep time series | 0.538 | 23.6% | −11.1% | 0.140 | – |
| Temporal Fusion Transformer | deep time series | 0.541 | 23.2% | −13.9% | 0.187 | – |
| CatBoost, median sales | boosted trees | 0.544 | 22.7% | −29.0% | 0.290 | 79.8% |
| Average of last 4 same weekdays | rule | 0.567 | 19.4% | −2.7% | 0.086 | 80.1% |
| Croston SBA | classic, intermittent | 0.568 | 19.3% | −1.9% | 0.126 | – |
| Theta | classic | 0.577 | 18.0% | +4.3% | 0.067 | – |
| Smoothing (per series) | classic | 0.578 | 17.9% | −2.4% | 0.086 | 80.3% |
| ETS | classic | 0.600 | 14.8% | +10.7% | 0.114 | – |
| Same day last week (**baseline**) | rule | 0.704 | – | −1.7% | 0.088 | 79.7% |

ADIDA, IMAPA and TSB (0.590–0.591) and a smaller LightGBM (0.494) are in the CSV too.

**What this shows**
- **Aim at the median.** WAPE is lowest when the forecast is the middle value, not the average. Switching the
  same LightGBM from average to median took it from 0.508 to 0.490: the biggest single gain.
- **More complex models help a little.** Neural nets and sequence models (GRU, Transformer) reach 0.486–0.489.
  Mixing three different kinds gives 0.485. Beyond that, mixes stay at 0.4845–0.485: we have hit a ceiling.
- **Clues beat history-only models.** N-HiTS, TiDE, TFT, Chronos and the classic models only see each series'
  own sales. They do not know the store, the medicine's behaviour elsewhere, or stock-outs, and land at 0.52–0.60.
- **The best possible score is about 0.42.** The data generator kept the true expected demand; forecasting it
  exactly still scores 0.422 because daily sales are partly luck. The best mix closes 78% of the gap between
  the baseline (0.704) and that floor.
- **Median forecasts run low in total (bias about −13%)**, so their chain totals are poor (0.13). For chain totals
  and reorder quantities an average forecast is better (LightGBM mean sales: 0.036). Level 3 uses both.
- LightGBM beats the baseline in **all 6 months**; error barely grows with distance (0.506 on day 1, 0.495 on day 28).

## Does each idea help?

**Stock-outs as missing demand** (`level2_ablation.csv`, last 2 test months). The data generator keeps the true
demand, including what was lost to empty shelves. It is used **only here**, never for training.

| | Treat stock-outs as missing (ours) | Count stock-outs as zero demand |
|---|---|---|
| WAPE vs actual sales | 0.497 | 0.490 |
| WAPE vs true demand | 0.468 | 0.468 |
| Forecast ÷ true demand, all | 99.4% | 96.4% |
| Forecast ÷ true demand, items that ran out in the last 4 weeks | **97.1%** | **91.8%** |

Counting stock-outs as zero makes the model believe demand is lower than it is: it under-forecasts recently
stocked-out items by 8%. Orders based on that are too small, and the shelf runs empty again. Our version
is within 3%. It scores slightly worse against *sales*, because it does not predict the next stock-out,
but ordering should follow demand, not past shortages.

**Holidays, promotions, illness** (`level2_slices.csv`, LightGBM mean demand):

| Rows | Baseline | LightGBM |
|---|---|---|
| Holidays | 2.06 | **0.66** |
| Promotion days | 0.66 | 0.53 |
| Medicines that respond to illness | 0.70 | 0.51 |
| Right after a stock-out | 0.86 | 0.57 |

Holidays gain the most: the baseline copies last week's normal day into a holiday.

## Where it goes wrong
- **Slow sellers** (under 1 unit a day): WAPE about 1.3 for every model. Sales are mostly 0 with an occasional 1
  or 2, and no model can tell which day. They are 22% of rows but only 0.3% of units.
- **New series** (under 90 days of history): LightGBM 0.74, which is *slightly worse* than the 4-week
  average (0.72). There are few launches to learn from (14 medicines). It uses how the medicine sells at other
  stores, but launch ramps vary a lot.
- **Promotion days** improve less than other days (0.53 vs 0.66): the size of a promotion's boost varies by
  promotion and the model only sees a yes/no flag and the price.
- **Overall, it forecasts 3% above actual sales.** That is on purpose: it forecasts demand, and actual sales
  are lower on stock-out days.
- **Surprises it can't see**: a sudden illness wave or a store closing after the forecast date. The sealed
  month contains both (a flu spike in some regions and 4 temporary store closures). Those errors will show
  up when the sealed month is scored.

## The sealed month
Not forecast with the final model yet: Level 3 picks the final model from this table (and the team's other
models) and then forecasts the sealed month once.
