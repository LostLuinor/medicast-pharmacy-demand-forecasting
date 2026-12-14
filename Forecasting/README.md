# Forecasting

This folder guesses how many units of each medicine each store will sell over the next 28 days.

## How to run it

First, install what it needs (one time):

```powershell
pip install -r requirements.txt
```

Then run any of these:

| Command | What it does |
|---|---|
| `python -m forecast baseline` | Scores the simple guess (see below) |
| `python -m forecast baseline --source db` | Same, but reads the sales from our database. Open Docker Desktop first. |
| `python -m forecast features` | Builds the clues the model will learn from |
| `python -m forecast leakcheck` | Checks that no clue peeks into the future |

## The simple guess (our baseline)

The rule: **"This Monday will sell what last Monday sold."**

Every model we build has to beat this.

### How we score it

We use **WAPE**: how far off we were, as a share of what was actually sold.

> Example: a store sold **10** units and we guessed **12**. We were off by **2**.
> Add this up for every store, medicine and day, then divide by the total sold.

Lower is better. 0 would mean perfect.

### How we tested it

We pretended it was 6 different dates in the past (June to November 2025). Each time, we hid
everything after that date, made a guess for the next 28 days, and checked it against what really happened.

### Result

| Guess | WAPE |
|---|---|
| Same day last week (**our baseline**) | **0.70**, about 70% off |
| Average of the last 4 same weekdays | 0.57 |

We got the same numbers whether the sales came from the files or from the database.

Details:
- `outputs/baseline_backtest.csv`: score for each of the 6 test dates
- `outputs/baseline_wape_by_forecast_day.csv`: score for day 1, day 2, … day 28 ahead
