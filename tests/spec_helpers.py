"""Shared helpers for the `--target spec` tests: run dicts shaped like
`ops.run_ops` output, and the SIAKAD CLIs (skipped when absent)."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from dockit.codegen.spec import units

PDFSPEC_ROOT = Path(os.environ.get("PDFSPEC_ROOT", "/var/www/siakadv1-ai"))
HARNESS = PDFSPEC_ROOT / "devtools" / "rep-harness"
# F5d: SIAKAD's production PHP (glibc 2.31, locale C) runs in this container, with the
# SIAKAD checkout mounted at PRODUCTION_ROOT. iconv //TRANSLIT differs between glibc
# versions, so a test about what the validator makes of a non-ASCII literal asks it there.
PRODUCTION_CONTAINER = os.environ.get("DOCKIT_SIAKAD_CONTAINER", "siakadv1-ai")
PRODUCTION_ROOT = os.environ.get("DOCKIT_SIAKAD_CONTAINER_ROOT", "/var/www/siakad-v1")
_VALIDATE_PHP = (
    "require $argv[1] . '/includes/customreport/pdfspec/PdfSpecFormat.php';"
    "require $argv[1] . '/includes/customreport/pdfspec/PdfSpecValidator.php';"
    "$g = PdfSpecValidator::validate(json_decode(stream_get_contents(STDIN), true));"
    "echo $g ? implode(\"\\n\", $g) . \"\\n\" : \"VALID\\n\"; exit($g ? 1 : 0);")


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


def validate_production(recipe_path) -> subprocess.CompletedProcess:
    """`spec-validate.php`'s verdict (stdout `VALID` or one error per line, exit 0/1)
    under PRODUCTION glibc: PdfSpecValidator in the `siakadv1-ai` container, the
    recipe on stdin. Skipped when docker or that container is not available --
    the host's glibc is not production's (F5d: 2.43 turns U+3008 into '<', 2.31
    into '?'), so the host is never asked instead."""
    if shutil.which("docker") is None:
        pytest.skip("docker not available (validate_production needs the siakadv1-ai container)")
    probe = subprocess.run(["docker", "exec", PRODUCTION_CONTAINER, "php", "-r", "echo 1;"],
                           capture_output=True, text=True)
    if probe.returncode != 0 or probe.stdout != "1":
        pytest.skip(f"container {PRODUCTION_CONTAINER} not running (production glibc)")
    return subprocess.run(["docker", "exec", "-i", PRODUCTION_CONTAINER, "php", "-r", _VALIDATE_PHP,
                           "--", PRODUCTION_ROOT],
                          input=Path(recipe_path).read_text(encoding="utf-8"),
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
