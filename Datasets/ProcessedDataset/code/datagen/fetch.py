"""Download the Kaggle source dataset into data/raw.

Needs Kaggle API credentials from the environment (KAGGLE_USERNAME / KAGGLE_KEY) or
~/.kaggle. Skips the download if the four CSVs are already present.
"""
from __future__ import annotations

import hashlib
import logging

from . import config as C

log = logging.getLogger(__name__)


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(force: bool = False) -> None:
    C.RAW.mkdir(parents=True, exist_ok=True)
    missing = [f for f in C.KAGGLE_FILES if not (C.RAW / f).exists()]
    if missing or force:
        try:
            from kaggle.api.kaggle_api_extended import KaggleApi
        except ImportError as e:  # pragma: no cover
            raise SystemExit("kaggle package not installed: pip install -r requirements.txt") from e
        api = KaggleApi()
        try:
            api.authenticate()
        except Exception as e:  # pragma: no cover
            raise SystemExit(
                "Kaggle credentials not found. Set KAGGLE_USERNAME and KAGGLE_KEY "
                "(see .env.example) or place kaggle.json in ~/.kaggle."
            ) from e
        log.info("downloading %s", C.KAGGLE_DATASET)
        api.dataset_download_files(C.KAGGLE_DATASET, path=str(C.RAW), unzip=True, quiet=True)
    for f in C.KAGGLE_FILES:
        p = C.RAW / f
        if not p.exists():
            raise SystemExit(f"expected {p} after download")
        log.info("raw %-16s sha256=%s", f, sha256(p)[:16])
