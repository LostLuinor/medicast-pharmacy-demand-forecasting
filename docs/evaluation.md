# Evaluation and error analysis

All numbers come from the files in `Forecasting/outputs/level2/`, produced by `python -m forecast level2`,
`python -m forecast compare` (every model, `level2_all_models.csv`) and `python -m forecast ablation`.

## How we test
- **6 past test months**, one after another: forecast dates 2025-06-15, 07-13, 08-10, 09-07, 10-05 and 11-02,
  each followed by 28 days to forecast. That's 921,985 store × medicine × day forecasts in total.
- For each test month, models are trained **only on data up to its forecast date**. Never random splits.
- Score: **WAPE** = total amount we were off ÷ total actually sold. Lower is better.
- Range check: the share of actual days that fall inside our low–high range (we aim for 80%).
- Actual sales include stock-out days (0 sold) and closed days, exactly as the sealed month will be scored.

## Model comparison (Level 2)

Six models, one of each kind, picked to be as different from each other as possible, plus the baseline and the
mix of the best three. All are scored on the same 6 windows and the same 921,985 rows
(`level2_all_models.csv`, per window in `level2_all_models_by_window.csv`). The range column is blank for models
run on the scored window only (no validation month to fit a range on).

| Model | Kind | WAPE | Better than baseline | Bias | Chain-day WAPE | Inside the 80% range |
|---|---|---|---|---|---|---|
| **Mix of the 3 below (equal weights)** | mix | **0.485** | **31.2%** | −13.1% | 0.131 | 80.4% |
| Neural net v2: clues + raw last 56 days, 5 seeds | neural net | 0.486 | 30.9% | −13.7% | 0.137 | 80.2% |
| GRU over the last 112 days | sequence model | 0.488 | 30.7% | −12.6% | 0.126 | 80.4% |
| LightGBM over ~50 clues, median | boosted trees | 0.490 | 30.4% | −13.1% | 0.131 | 80.1% |
| N-HiTS | deep time-series model | 0.524 | 25.5% | −13.1% | 0.150 | – |
| Chronos-Bolt base, used as is (no training on our data) | pre-trained foundation model | 0.524 | 25.5% | −10.9% | 0.140 | – |
| Croston SBA | classic, for items that often sell 0 | 0.568 | 19.3% | −1.9% | 0.126 | – |
| Same day last week (**baseline**) | rule | 0.704 | – | −1.7% | 0.088 | 79.7% |

The mix is the best model in **all 6 windows** (0.465–0.498; baseline 0.681–0.743).

**What this shows**
- **Aim at the median.** WAPE is lowest when the forecast is the middle value, not the average. Switching the
  same LightGBM from average to median took it from 0.508 to 0.490: the biggest single gain.
- **More complex models help a little.** The neural net and the GRU reach 0.486–0.488. Mixing three different
  kinds gives 0.485. We also tried XGBoost, CatBoost, a Transformer, TiDE, TFT, ETS, Theta, ARIMA and more
  LightGBM settings: none beat these, and adding them to the mix stayed at 0.4845–0.485, so we kept six.
- **Clues beat history-only models.** N-HiTS, Chronos and Croston only see each series' own sales. They do not know the store, the medicine's behaviour elsewhere, or stock-outs, and land at 0.52–0.57.
- **The best possible score is about 0.42.** The data generator kept the true expected demand; forecasting it
  exactly still scores 0.422 because daily sales are partly luck. The best mix closes 78% of the gap between
  the baseline (0.704) and that floor.
- **Median forecasts run low in total (bias about −13%)**, so their chain totals are poor (0.13). For chain totals
  and reorder quantities an average forecast is better (LightGBM aimed at the average: 0.036–0.040). Level 3 uses both.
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

## The final model (Level 3)
The best of Level 2: the equal mix of the neural net, the GRU and LightGBM (WAPE 0.485, 80.4% of actuals inside
the range). Each forecast row also carries `expected`, the average demand from LightGBM, for totals and orders.
Numbers below are on the same 6 windows (`python -m forecast level3`).

**Chain totals** (`level3_chain_totals.csv`, WAPE of the totals):

| Totals built from | Chain × day | Medicine × chain × day |
|---|---|---|
| Sum of the stores' **expected** demand (**used**) | **0.040** | **0.110** |
| Sum of the stores' mix forecasts | 0.131 | 0.147 |
| Baseline | 0.088 | 0.185 |

Medians add up to too little, so chain totals use `expected`. Because the chain total *is* the sum of the stores,
store and chain numbers always match.

**"Don't trust" flags** (`level3_flags.csv`):

| Group | Share of forecasts | WAPE |
|---|---|---|
| Not flagged | 86.2% | 0.476 |
| Flagged, any reason | 13.8% | 0.553 |
| new (under 8 weeks of history) | 1.1% | 0.673 |
| stock-outs (ran out on 15%+ of days) | 8.4% | 0.542 |
| erratic (big day-to-day swings) | 1.8% | 0.935 |
| wide range | 3.8% | 0.857 |

The flags pick out forecasts that really are worse.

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
`Forecasting/predictions/test_predictions.csv`: the final mix trained on all history up to 2025-11-30, for
2025-12-01 to 2025-12-28. The model was picked on the 6 backtest windows, never on the sealed month.
It is scored once, at the end: `python -m forecast score`.
