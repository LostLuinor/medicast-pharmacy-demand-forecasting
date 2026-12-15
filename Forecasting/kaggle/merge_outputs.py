"""Copy the outputs of a notebook executed on Kaggle into the repo's version of the same notebook.

    python kaggle/merge_outputs.py <executed.ipynb from `kaggle kernels output`> notebooks/<same name>.ipynb

The Kaggle copy has one extra cell (pip install) after the title and a Kaggle-specific setup cell; everything
else is the same code. The repo notebook keeps its own (local) code and gets the Kaggle outputs, plus a note
saying where they were produced.
"""
from __future__ import annotations

import sys

import nbformat


def merge(kaggle_path: str, repo_path: str, note: str = "") -> None:
    kg = nbformat.read(kaggle_path, 4)
    rp = nbformat.read(repo_path, 4)
    kg_cells = [kg.cells[0]] + kg.cells[2:]          # drop the inserted pip-install cell
    if rp.cells[1].cell_type == "markdown" and rp.cells[1].source.startswith("> **Outputs below"):
        del rp.cells[1]                              # an earlier merge note
    assert len(kg_cells) == len(rp.cells), f"{len(kg_cells)} vs {len(rp.cells)} cells"
    for k, r in zip(kg_cells, rp.cells):
        if r.cell_type == "code":
            r.outputs, r.execution_count = k.get("outputs", []), k.get("execution_count")
    gpu = next((o.get("text", "") for c in kg_cells if c.cell_type == "code" for o in c.get("outputs", [])
                if o.get("output_type") == "stream" and "GPU:" in o.get("text", "")), "")
    where = gpu.split("GPU:")[-1].strip().splitlines()[0] if gpu else "Kaggle"
    msg = f"> **Outputs below were produced on Kaggle (GPU: {where})** with `kaggle/build.py`. {note}".strip()
    rp.cells.insert(1, nbformat.v4.new_markdown_cell(msg))
    nbformat.write(rp, repo_path)


if __name__ == "__main__":
    merge(sys.argv[1], sys.argv[2], " ".join(sys.argv[3:]))
    print("merged outputs into", sys.argv[2])
