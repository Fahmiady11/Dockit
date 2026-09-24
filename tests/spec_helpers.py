"""Shared helpers for the `--target spec` tests: run dicts shaped like
`ops.run_ops` output, and the SIAKAD CLIs (skipped when absent)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from dockit.codegen.spec import units

PDFSPEC_ROOT = Path(os.environ.get("PDFSPEC_ROOT", "/var/www/siakadv1-product"))
HARNESS = PDFSPEC_ROOT / "devtools" / "rep-harness"


def run(x, y, text, *, w=None, h=10.0, size=9.0, style="", family="helvetica",
        color="#000000", baseline=None):
    """One run op in points, page-top origin."""
    return {"op": "run", "x": x, "y": y, "w": w if w is not None else 5.0 * len(text),
            "h": h, "text": text, "family": family, "style": style, "size": size,
            "color": color, "baseline": baseline if baseline is not None else y + 0.8 * h}


def run_on(x_mm, cell_top_mm, text, *, h_mm, size=10.0, style="", color="#000000"):
    """A run whose FPDF Cell(h_mm) would start at `cell_top_mm` -- the
    inverse of `units.cell_top`, for building layouts on engine offsets."""
    baseline_mm = cell_top_mm + 0.5 * h_mm + 0.3 * size / units.PT_PER_MM
    baseline = baseline_mm * units.PT_PER_MM
    return run(x_mm * units.PT_PER_MM, baseline - 0.75 * size, text, size=size,
               style=style, color=color, baseline=baseline, h=size)


def record(x0, top, x1, bottom, *parts, baseline=None):
    """A bbox-sidecar line record; `parts` are (text, bold, italic[, size])."""
    runs = []
    for part in parts:
        text, bold, italic = part[:3]
        size = part[3] if len(part) > 3 else 9.0
        runs.append({"text": text, "words": [[x0, x1]],
                     "font": {"name": "ArialMT", "family": "Arial", "size": size,
                              "bold": bold, "italic": italic,
                              "color": "#0066ff" if italic else "#000000"}})
    return {"bbox": [x0, top, x1, bottom], "runs": runs,
            "baseline": baseline if baseline is not None else bottom - 2.0}


def cell(x0, top, x1, bottom, *records):
    return {"bbox": [x0, top, x1, bottom], "line_records": list(records)}


def php_or_skip():
    if shutil.which("php") is None or not (HARNESS / "spec-validate.php").is_file():
        pytest.skip(f"php or {HARNESS} not available (set PDFSPEC_ROOT)")


def validate(recipe_path) -> subprocess.CompletedProcess:
    php_or_skip()
    return subprocess.run(["php", str(HARNESS / "spec-validate.php"), str(recipe_path)],
                          capture_output=True, text=True)


def render(recipe_path, data_path, out_pdf) -> int:
    php_or_skip()
    if not (HARNESS / "build" / "includes" / "fpdf2").is_dir():
        pytest.skip(f"run {HARNESS}/setup.sh once to build the PHP-8 fpdf2 copy")
    with open(out_pdf, "wb") as handle:
        result = subprocess.run(["php", str(HARNESS / "spec-render.php"),
                                 str(recipe_path), str(data_path)],
                                stdout=handle, stderr=subprocess.PIPE)
    return result.returncode
