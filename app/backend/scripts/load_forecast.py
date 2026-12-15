"""Load the forecasting team's release into the database and make it the forecast the app serves.

Run from app/backend/, after `python -m forecast release` in Forecasting/:
    .\\.venv\\Scripts\\python -m scripts.load_forecast                      # FORECAST_RELEASE_DIR (default ../../Forecasting/outputs/release)
    .\\.venv\\Scripts\\python -m scripts.load_forecast --dir <folder> --no-activate
"""

import argparse
import logging

from app.config import settings
from app.db import engine
from app.forecast_release import ReleaseError, load_release


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    ap = argparse.ArgumentParser(prog="python -m scripts.load_forecast")
    ap.add_argument("--dir", default=None, help="release folder (forecast.csv + model_card.json)")
    ap.add_argument("--no-activate", action="store_true", help="load it but keep serving the current forecast")
    a = ap.parse_args()
    folder = a.dir or settings.forecast_release_path
    try:
        with engine.begin() as conn:
            r = load_release(conn, folder, activate=not a.no_activate)
    except ReleaseError as e:
        raise SystemExit(f"not loaded: {e}")
    print(f"run {r['run_id']}: {r['model']}, {r['rows']:,} rows" + (" (now active)" if r["activated"] else ""))


if __name__ == "__main__":
    main()
