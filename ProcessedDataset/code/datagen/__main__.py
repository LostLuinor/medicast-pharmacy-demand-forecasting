"""python -m datagen [all|fetch|calibrate|generate|split|validate]"""
from __future__ import annotations

import argparse
import logging
import time


def main() -> None:
    ap = argparse.ArgumentParser(prog="datagen", description="Track D data pipeline")
    ap.add_argument("step", nargs="?", default="all",
                    choices=["all", "fetch", "calibrate", "generate", "split", "validate"])
    ap.add_argument("--scenario", default="both", choices=["both", "kickoff", "normal"])
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    from . import calibrate, fetch, generate, split, validate

    t0 = time.time()
    steps = ["fetch", "calibrate", "generate", "split", "validate"] if args.step == "all" else [args.step]
    for step in steps:
        if step == "fetch":
            fetch.fetch()
        elif step == "calibrate":
            calibrate.calibrate()
        elif step == "generate":
            scen = ["normal", "kickoff"] if args.scenario == "both" else [args.scenario]
            for s in scen:
                generate.write(generate.generate(s))
        elif step == "split":
            split.split()
        elif step == "validate":
            validate.validate()
    logging.getLogger("datagen").info("done in %.0fs", time.time() - t0)


if __name__ == "__main__":
    main()
