# How much to reorder: a one-page guide for store and operations teams

Every week each store places one order per medicine. This page explains the number our system suggests,
and when to check it before ordering.

## What you get for every store and medicine
For each of the next 28 days:
- **forecast**: our best guess of units sold that day (the most likely amount)
- **expected**: the average we expect to sell that day. It is a little higher than the forecast, because busy
  days pull the average up. **Orders and chain totals use this number.**
- **low / high**: the range we expect sales to fall in. On past data, actual sales landed inside this range
  about **8 days out of 10**.
- **don't trust** + **reason**: a warning when we know the guess is shaky (see below)

## The suggested order
Your order has to last until the **next** order arrives: the delivery time for your store plus 7 days
until the next weekly order.

> **order = expected sales over that period + safety stock − stock on the shelf now**

- **Expected sales**: the daily **expected** numbers added up over (delivery days + 7).
- **Safety stock**: a buffer for a busier-than-usual week, worked out from the "high" numbers. Not every
  day will be a high day, so the buffer is smaller than adding up all the highs.
- If you already have enough on the shelf, the suggestion is **0**.

**Example.** Paracetamol at a store with a 6-day delivery time, expected 10 a day (high 14 a day), 40 on
the shelf: cover 13 days → expected 130 → safety about 15 → order 130 + 15 − 40 = **105**.

Ask the system: `GET /reorder?store_id=S01&drug_id=D001` (see `Forecasting/README.md`).

## When to check before ordering
If **check_before_ordering** is true, at least one day in the period carries a warning:

| Reason | What it means | What to do |
|---|---|---|
| new | Under 8 weeks of sales history at this store | Compare with similar stores; order a little and re-check next week |
| stock-outs | It ran out often in the last 4 weeks, so we never saw the real demand | Real demand is probably **higher** than past sales; lean towards the high number |
| erratic | Sales swing a lot from day to day | Keep extra buffer, or use the high number |
| wide range | The low-high range is very wide compared to the forecast | Treat the forecast as rough |

## What the forecast knows and does not know
- **It knows:** weekday patterns, holidays, planned promotions and prices, recent illness activity in your
  region (flu, dengue and others), how the medicine sells at other stores, and stock-outs (a day with no stock
  is not counted as "nobody wanted it").
- **It does not know:** sudden events after the forecast was made. A flu outbreak that starts this week,
  a store closure for repairs, or a supplier problem will make it wrong. If you know about one, adjust by hand
  and tell the operations team.

## How good is it?
On six past months, the forecast was about **31% more accurate** than the old rule "order what sold last week".
Full numbers: `docs/evaluation.md`.
