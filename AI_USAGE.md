# AI usage

## Tools

- **Claude Code** (Anthropic, Claude Opus), in the desktop app: planning, writing and reviewing code, running
  tests, Kaggle runs, SQL and query plans, and the docs. Every change was run and checked (tests, `EXPLAIN ANALYZE`,
  the app in a browser) before it was committed.
- *Team: add any other assistants you used (Copilot, ChatGPT, Gemini, ...).*

How we worked with it: we split the work into small steps, asked for evidence instead of claims (test output, query
plans, numbers checked against a second source), and read the diffs before committing.

## Where the agent was wrong, and how we caught it

1. **Empty warnings were stored as the text "nan".** The agent's forecast loader turned empty `reason` cells into
   the string `"nan"`, so 134,335 of the 158,464 forecast rows looked like they carried a warning called "nan".
   *Caught* by calling every forecast endpoint on the real data and reading the output (`reason: 'nan'`).
   *Fixed* by storing NULL, with a test that a day without a warning returns `null`.
2. **The Prediction page assumed JSON keeps key order.** It showed the "first" score in the model card. PostgreSQL
   JSONB does not keep key order, and the first key it returned was a score the served model doesn't have
   (`null`), so the page crashed with a 500. *Caught* by opening the page in a browser before committing.
   *Fixed* by picking the backtest WAPE by name and skipping missing scores.
3. **"Who built what" listed one teammate twice.** The agent read the git authors "Dewang" and "devvv27" as two
   people and split the work between them. *Caught* by checking the commit emails: both are the same GitHub
   account. *Fixed* in the README.
4. **A BRIN index that would have done nothing.** The brief asks for a BRIN index on date, but the table was loaded
   in store, drug, date order, so every block held every date. Adding the index as asked would have looked done
   and been useless. *Caught* with `pg_stats` (correlation −0.01) and `EXPLAIN ANALYZE`: 70 ms with BRIN, 70 ms
   without. *Fixed* by storing the table in date order (seed + migration 0004): BRIN then matches a 26 MB B-tree at
   24 kB. Evidence in [docs/query-plans.md](docs/query-plans.md).
5. **Kaggle job names were guessed.** The agent referred to the Kaggle kernels by names it made up; Kaggle had
   built the names from the titles, so the follow-up job could not find them. *Caught* from the Kaggle error.
   *Fixed* by using the real names in `Forecasting/kaggle/build.py`.
