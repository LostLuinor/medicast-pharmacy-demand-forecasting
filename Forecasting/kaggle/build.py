"""Stage the forecasting code + data and the model notebooks for Kaggle (GPU runs).

    python kaggle/build.py                      # writes kaggle/_build/
    kaggle datasets create -p kaggle/_build/dataset --dir-mode zip     # first time
    kaggle datasets version -p kaggle/_build/dataset --dir-mode zip -m "update"   # later
    kaggle kernels push -p kaggle/_build/deepar          # or chronos2, base-lgb-l1-sales / base-nn2-raw56-ens / base-seq-gru, then ensemble
    kaggle kernels logs -f <user>/medicast-deepar         # live progress
    kaggle kernels output <user>/medicast-deepar -p <folder>   # executed notebook + outputs/

Needs KAGGLE_USERNAME (and KAGGLE_API_TOKEN for the kaggle CLI) in the environment. Everything is private.
On Kaggle the notebook finds the code and data under /kaggle/input and writes to /kaggle/working/outputs.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import nbformat

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                       # Forecasting/
BUILD = HERE / "_build"
USER = os.environ["KAGGLE_USERNAME"]
DATASET = f"{USER}/medicast-forecast-code-data"
DATA = ROOT.parent / "Datasets" / "ProcessedDataset" / "dataset" / "indian-pharmacy-demand-and-stockout-forecasting"

NOTEBOOKS = {          # kernel slug -> (notebook, title, pip packages)
    "deepar": ("02_deepar.ipynb", "MediCast DeepAR", "neuralforecast==3.4.1"),
    "chronos2": ("03_chronos2.ipynb", "MediCast Chronos 2", "chronos-forecasting==3.0.0"),
    "ensemble": ("04_ensemble.ipynb", "MediCast Ensemble", ""),
}
# base-model forecasts for the ensemble (scripts/base_forecasts.py): kernel slug -> (model, needs a GPU)
BASE_KERNELS = {"base-lgb-l1-sales": ("lgb_l1_sales", False), "base-nn2-raw56-ens": ("nn2_raw56_ens", True),
                "base-seq-gru": ("seq_gru", True)}   # slug = the title Kaggle slugifies ("MediCast base lgb_l1_sales")
SAVED = ("nb_glm", "deepar", "chronos2")       # saved models + their backtests, shipped for the ensemble

KAGGLE_SETUP = '''import os, sys, glob
from pathlib import Path
# On Kaggle: code and data come from the attached dataset, outputs go to /kaggle/working
CODE = Path(glob.glob("/kaggle/input/**/forecast/__init__.py", recursive=True)[0]).parent.parent
os.environ["FORECAST_DATA_DIR"] = str(next(Path("/kaggle/input").rglob("splits.json")).parent)
os.environ["FORECAST_OUT_DIR"] = "/kaggle/working/outputs"
sys.path.insert(0, str(CODE))
print("code:", CODE, "| data:", os.environ["FORECAST_DATA_DIR"])
import torch; print("GPU:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "none")
'''


RUNNER = '''"""Runs {nb} from the attached dataset and keeps the executed notebook (with outputs) in /kaggle/working."""
import glob, shutil, subprocess, sys
import nbformat
src = glob.glob("/kaggle/input/**/notebooks/{nb}", recursive=True)[0]
dst = "/kaggle/working/{nb}"
shutil.copy(src, dst)
subprocess.run(["jupyter", "nbconvert", "--to", "notebook", "--execute", "--inplace", "--allow-errors",
                "--ExecutePreprocessor.timeout=-1", dst], check=True)
errors = [o for c in nbformat.read(dst, 4).cells if c.cell_type == "code"
          for o in c.get("outputs", []) if o.output_type == "error"]
for e in errors:
    print("ERROR:", e.ename, e.evalue, file=sys.stderr)
sys.exit(1 if errors else 0)
'''


def kaggle_notebook(slug: str):
    """The repo notebook, adapted for Kaggle: paths from the dataset, pip install, logs to the run log."""
    nb_name, title, pip = NOTEBOOKS[slug]
    nb = nbformat.read(ROOT / "notebooks" / nb_name, 4)
    for c in nb.cells:                       # start from a clean copy, without local outputs
        if c.cell_type == "code":
            c.outputs, c.execution_count = [], None
    setup = next(c for c in nb.cells if c.cell_type == "code" and "ROOT = " in c.source)
    lines = [l for l in setup.source.splitlines() if not l.startswith(("ROOT = ", "sys.path.insert"))]
    # progress lines also go to the process stderr, so `kaggle kernels logs -f` shows them live
    setup.source = (KAGGLE_SETUP + "\n".join(lines) +
                    "\nlogging.getLogger().addHandler(logging.StreamHandler(sys.__stderr__))")
    if pip:
        nb.cells.insert(1, nbformat.v4.new_code_cell(f"!pip install -q {pip}"))
    return nb


def build_dataset() -> Path:
    out = BUILD / "dataset"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "forecast", out / "forecast", ignore=shutil.ignore_patterns("__pycache__"))
    data = out / "data"
    (data / "processed").mkdir(parents=True)
    for f in (DATA / "processed").glob("*.parquet"):
        shutil.copy2(f, data / "processed" / f.name)
    shutil.copy2(DATA / "splits.json", data / "splits.json")
    shutil.copytree(ROOT / "scripts", out / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    for m in SAVED:                          # everything but large weights (Chronos-2 downloads its own)
        shutil.copytree(ROOT / "outputs" / "models" / m, out / "saved" / "models" / m,
                        ignore=shutil.ignore_patterns("weights", "*.pkl", "kaggle_run.log"))
    (out / "saved" / "base").mkdir(parents=True)
    for f in ("nb_glm_test", "deepar_test"):
        shutil.copy2(ROOT / "outputs" / "base" / f"{f}.parquet", out / "saved" / "base" / f"{f}.parquet")
    (out / "notebooks").mkdir()
    for slug, (nb_name, _, _) in NOTEBOOKS.items():
        nbformat.write(kaggle_notebook(slug), out / "notebooks" / nb_name)
    (out / "dataset-metadata.json").write_text(json.dumps({
        "title": "MediCast forecasting code and data", "id": DATASET,
        "licenses": [{"name": "CC-BY-4.0"}]}, indent=2))
    return out


BASE_RUNNER = '''"""Runs scripts/base_forecasts.py {model} from the attached dataset; writes /kaggle/working/outputs/base/."""
import glob, subprocess, sys
script = glob.glob("/kaggle/input/**/scripts/base_forecasts.py", recursive=True)[0]
sys.exit(subprocess.run([sys.executable, script, "{model}"]).returncode)
'''


def _metadata(slug: str, title: str, code: str, gpu: bool, sources: list[str]) -> str:
    return json.dumps({
        "id": f"{USER}/medicast-{slug}", "title": title, "code_file": code, "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": gpu, "enable_internet": True,
        "dataset_sources": [DATASET], "competition_sources": [], "kernel_sources": sources}, indent=2)


def build_base_kernel(slug: str) -> Path:
    model, gpu = BASE_KERNELS[slug]
    out = BUILD / slug
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    (out / "run.py").write_text(BASE_RUNNER.format(model=model))
    (out / "kernel-metadata.json").write_text(_metadata(slug, f"MediCast base {model}", "run.py", gpu, []))
    return out


def build_kernel(slug: str) -> Path:
    """A small script kernel that executes the notebook; the executed notebook is a downloadable output."""
    nb_name, title, _ = NOTEBOOKS[slug]
    out = BUILD / slug
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    (out / "run.py").write_text(RUNNER.format(nb=nb_name))
    sources = [f"{USER}/medicast-{b}" for b in BASE_KERNELS] if slug == "ensemble" else []
    (out / "kernel-metadata.json").write_text(_metadata(slug.replace("chronos2", "chronos-2"), title, "run.py",
                                                        slug != "ensemble", sources))
    return out


if __name__ == "__main__":
    print("dataset ->", build_dataset())
    for s in NOTEBOOKS:
        print("kernel  ->", build_kernel(s))
    for s in BASE_KERNELS:
        print("kernel  ->", build_base_kernel(s))
