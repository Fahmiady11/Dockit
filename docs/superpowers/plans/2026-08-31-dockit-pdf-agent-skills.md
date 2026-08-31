# dockit — PDF & Scanned Document Agent Skills Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `dockit`, a local Python CLI plus five Agent Skills that let any skills-compatible coding agent extract, convert and manipulate PDFs and scans while reading a fraction of the tokens the raw documents contain.

**Architecture:** One command, `dockit ingest`, turns any PDF or image into a `docpack/` directory — a small deterministic `manifest.json` index over per-page markdown, block JSON, table CSVs and extracted images. Every other capability (field extraction, conversion, PHP codegen) consumes `docpack/` and never touches raw input; PDF operations (split, insert, merge, compare, compress, rasterize) work on PDFs directly. Every command prints a size-capped JSON receipt instead of document text, so the agent reads the manifest and then only the slices it needs.

**Tech Stack:** Python 3.14, `uv`, `pypdf`, `pdfplumber`/`pdfminer.six`, `pikepdf`, `Pillow`, `pytesseract` → tesseract 5.5, `python-docx`, `fpdf2`, `python-dateutil`, `pytest`. Subprocess only: `pdftoppm`, `tesseract`, `php`.

**Spec:** `docs/superpowers/specs/2026-08-31-pdf-document-skills-design.md`

## Global Constraints

- Project root is `/var/www/project-ai`. All paths below are relative to it.
- Python **3.14.4**. Dependencies resolved by **`uv`** into `uv.lock`. There is no `pip3` and no `ensurepip` on this machine — never invoke them.
- **No AGPL in the default install path.** Do not add PyMuPDF/`fitz`. Do not invoke `gs`/Ghostscript, even though it is installed. This is a hard rule; a task that reaches for either is wrong.
- Every CLI command prints exactly **one JSON receipt** on stdout and nothing else. Receipts are capped at **4096 bytes** by default. This includes **argparse-level failures** — an unknown subcommand, a missing required argument, or an invalid `choices` value must emit a `BAD_INPUT` receipt on stdout, never argparse's usage text on stderr alone. `cli.ReceiptArgumentParser` (Task 1) enforces this by overriding `error()`, so every subcommand added in a later task inherits it for free. `--help` is the single exception and keeps its human-readable usage text, because it is documentation rather than a command result.
- Only the four retrieval commands (`outline`, `grep`, `slice`, `table`) may include document text, in a `content` field, bounded by `--max-tokens` (default **1500**). Every other command is text-free.
- Every `SKILL.md`: `name` is lowercase/digits/hyphens, ≤64 chars, no leading, trailing or doubled hyphen, and **matches its directory name**; `description` is 1–1024 chars; body is **under 500 lines**.
- tesseract 5.5.0 has exactly these languages: `eng`, `ind`, `osd`. Default `--lang eng`.
- PHP is 8.5.4 with `gd`, `mbstring`, `zlib`. TCPDF/FPDF libraries are **not** installed; codegen verification is conditional on `--lib-path` and skips with a warning otherwise.
- Page numbers are 1-based and zero-padded to 4 digits in filenames (`pages/0001.md`).
- Token estimates use `ceil(len(text) / 4)` throughout. It is an estimate and is documented as one.
- Git is **local only**. Commit each task on the `dockit-implementation` branch as the task's final step. There is no remote and none may be added: never run `git push`, `git remote add`, or any command that contacts a network. Commit messages are written in normal prose, not caveman.

---

## File Structure

| Path | Responsibility |
| --- | --- |
| `pyproject.toml` | Package metadata, dependency pins, pytest config |
| `setup.sh` | Bootstrap `uv`, create venv, sync deps, run `dockit doctor` |
| `install.sh` | Symlink `skills/*` into agent skill directories |
| `bin/dockit` | Shell shim that execs the venv interpreter |
| `src/dockit/cli.py` | Argument parsing and subcommand dispatch only |
| `src/dockit/receipt.py` | Receipt construction, size capping, stdout emission |
| `src/dockit/errors.py` | `DockitError` and the closed set of error codes |
| `src/dockit/backends.py` | Backend capability detection; powers `doctor` |
| `src/dockit/tokens.py` | Token estimation |
| `src/dockit/docpack.py` | docpack directory read/write and manifest schema |
| `src/dockit/ingest/detect.py` | Per-page digital-vs-scanned classification |
| `src/dockit/ingest/textlayer.py` | pdfplumber words → lines → blocks with roles |
| `src/dockit/ingest/preprocess.py` | Deskew, denoise, contrast on page images |
| `src/dockit/ingest/ocr.py` | tesseract invocation, word confidences |
| `src/dockit/ingest/tables.py` | Table detection, lattice then stream |
| `src/dockit/ingest/images.py` | Embedded image extraction |
| `src/dockit/ingest/raster.py` | `pdftoppm` wrapper, shared with ops |
| `src/dockit/ingest/__init__.py` | Ingest orchestration; writes the docpack |
| `src/dockit/retrieve.py` | `outline`, `grep`, `slice`, `table` |
| `src/dockit/fields/schema.py` | Schema load, validate, scaffold |
| `src/dockit/fields/strategies.py` | The six strategy kinds |
| `src/dockit/fields/coerce.py` | Type coercion: string, money, date, int, table |
| `src/dockit/fields/slices.py` | Minimal excerpts for unresolved fields |
| `src/dockit/fields/learn.py` | `--learn` schema writeback |
| `src/dockit/fields/__init__.py` | Field resolution orchestration |
| `src/dockit/convert/docx.py` | docpack → Word |
| `src/dockit/convert/html.py` | docpack → semantic HTML |
| `src/dockit/convert/json.py` | docpack → canonical document tree |
| `src/dockit/convert/searchable.py` | docpack + source PDF → searchable PDF |
| `src/dockit/codegen/common.py` | Blocks → drawing-operation IR |
| `src/dockit/codegen/fonts.py` | PDF font → TCPDF/FPDF core font mapping |
| `src/dockit/codegen/tcpdf.py` | IR → TCPDF PHP |
| `src/dockit/codegen/fpdf.py` | IR → FPDF PHP |
| `src/dockit/codegen/verify.py` | Execute generated PHP, render, compare |
| `src/dockit/ops/split.py` | Split by ranges, every-N, bookmarks, blank pages |
| `src/dockit/ops/edit.py` | Insert and merge |
| `src/dockit/ops/compare.py` | Text and visual diff, changed pages only |
| `src/dockit/ops/compress.py` | Stream recompression and image downsampling |
| `src/dockit/tools/validate_skills.py` | Frontmatter and body-length validator |
| `skills/<name>/SKILL.md` | Five skills; `references/` holds the detail |
| `tests/fixtures.py` | Deterministic PDF fixture generation via fpdf2 |
| `tests/conftest.py` | pytest fixtures wrapping the generators |

---

## Phase 1 — Foundations (Tasks 1–3)

### Task 1: Project scaffold, receipt contract, and `doctor`

**Files:**
- Create: `pyproject.toml`, `setup.sh`, `bin/dockit`
- Create: `src/dockit/__init__.py`, `src/dockit/__main__.py`, `src/dockit/errors.py`, `src/dockit/receipt.py`, `src/dockit/backends.py`, `src/dockit/tokens.py`, `src/dockit/cli.py`
- Test: `tests/test_receipt.py`, `tests/test_backends.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `receipt.emit(cmd, *, ok=True, out=None, stats=None, warnings=None, next_=None, error=None, hint=None, content=None, max_bytes=4096) -> dict`; `errors.DockitError(code: str, message: str, hint: str | None)`; `errors.CODES: frozenset[str]`; `backends.probe() -> dict[str, dict]`; `tokens.est_tokens(text: str) -> int`; `cli.main(argv: list[str] | None = None) -> int`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_receipt.py
import json
from dockit import receipt
from dockit.errors import DockitError, CODES


def test_success_receipt_shape(capsys):
    receipt.emit("ingest", out=["docpack/"], stats={"pages": 3},
                 next_="read docpack/manifest.json")
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"ok": True, "cmd": "ingest", "out": ["docpack/"],
                       "stats": {"pages": 3},
                       "next": "read docpack/manifest.json"}


def test_failure_receipt_shape(capsys):
    err = DockitError("ENCRYPTED", "PDF is password protected",
                      hint="retry with --password")
    receipt.emit_error("ingest", err)
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error"] == {"code": "ENCRYPTED",
                               "message": "PDF is password protected"}
    assert payload["hint"] == "retry with --password"


def test_receipt_is_capped_and_marks_truncation(capsys):
    receipt.emit("grep", warnings=[f"warning number {i}" for i in range(500)])
    raw = capsys.readouterr().out
    assert len(raw.encode()) <= 4096 + 1
    payload = json.loads(raw)
    assert payload["truncated"] is True
    assert len(payload["warnings"]) < 500


def test_error_codes_are_closed_set():
    with __import__("pytest").raises(ValueError):
        DockitError("MADE_UP_CODE", "nope")
    assert "ENCRYPTED" in CODES


def test_stdout_is_exactly_one_line(capsys):
    receipt.emit("doctor", stats={"a": 1})
    assert capsys.readouterr().out.count("\n") == 1
```

```python
# tests/test_backends.py
from dockit import backends


def test_probe_reports_every_known_backend():
    probed = backends.probe()
    for name in ("pypdf", "pdfplumber", "pikepdf", "PIL", "pytesseract",
                 "docx", "fpdf", "dateutil", "tesseract", "pdftoppm", "php"):
        assert name in probed
        assert set(probed[name]) == {"present", "version", "provides", "install"}
        assert isinstance(probed[name]["present"], bool)


def test_probe_never_reports_agpl_backends():
    probed = backends.probe()
    assert "fitz" not in probed and "pymupdf" not in probed
    assert "gs" not in probed and "ghostscript" not in probed
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_receipt.py tests/test_backends.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit'`

- [ ] **Step 3: Write `pyproject.toml`**

```toml
[project]
name = "dockit"
version = "0.1.0"
description = "Token-efficient PDF and scanned-document toolkit for AI agents"
requires-python = ">=3.14"
dependencies = [
    "pypdf>=6.0",
    "pdfplumber>=0.11",
    "pikepdf>=9.0",
    "Pillow>=11.0",
    "pytesseract>=0.3.13",
    "python-docx>=1.1",
    "fpdf2>=2.8",
    "python-dateutil>=2.9",
]

[project.optional-dependencies]
dev = ["pytest>=8.3"]

[project.scripts]
dockit = "dockit.cli:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/dockit"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]
```

- [ ] **Step 4: Write `src/dockit/errors.py`**

```python
"""The closed set of error codes every command may raise."""

CODES = frozenset({
    "BAD_INPUT",       # caller passed something malformed
    "NOT_FOUND",       # a path does not exist
    "ENCRYPTED",       # PDF needs a password
    "DAMAGED",         # PDF structure is unrecoverable
    "NO_TEXT_LAYER",   # asked for text-layer work on an image-only page
    "MISSING_BACKEND", # a required library or binary is absent
    "UNSUPPORTED",     # a valid request this build cannot serve
    "VERIFY_FAILED",   # generated output did not match the source
})


class DockitError(Exception):
    """An error with a stable machine-readable code and a repair hint."""

    def __init__(self, code: str, message: str, hint: str | None = None):
        if code not in CODES:
            raise ValueError(f"unknown error code: {code}")
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
```

- [ ] **Step 5: Write `src/dockit/receipt.py`**

```python
"""Every command's only stdout output: one capped JSON receipt."""

import json
import sys

MAX_BYTES = 4096


def _encode(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _shrink(payload: dict, max_bytes: int) -> dict:
    """Drop the cheapest fields until the receipt fits.

    Order matters: warnings and content are advisory, stats and error are not.
    """
    payload = dict(payload)
    for key in ("warnings", "content"):
        while key in payload and len(_encode(payload).encode()) > max_bytes:
            payload["truncated"] = True
            value = payload[key]
            if isinstance(value, list) and len(value) > 1:
                payload[key] = value[: len(value) // 2]
            elif isinstance(value, str) and len(value) > 80:
                payload[key] = value[: len(value) // 2]
            else:
                payload.pop(key)
    return payload


def emit(cmd: str, *, ok: bool = True, out=None, stats=None, warnings=None,
         next_=None, error=None, hint=None, content=None,
         max_bytes: int = MAX_BYTES) -> dict:
    payload: dict = {"ok": ok, "cmd": cmd}
    for key, value in (("out", out), ("stats", stats), ("warnings", warnings),
                       ("content", content), ("next", next_),
                       ("error", error), ("hint", hint)):
        if value:
            payload[key] = value
    if len(_encode(payload).encode()) > max_bytes:
        payload = _shrink(payload, max_bytes)
    sys.stdout.write(_encode(payload) + "\n")
    return payload


def emit_error(cmd: str, err, max_bytes: int = MAX_BYTES) -> dict:
    return emit(cmd, ok=False,
                error={"code": err.code, "message": err.message},
                hint=err.hint, max_bytes=max_bytes)
```

- [ ] **Step 6: Write `src/dockit/tokens.py`**

```python
"""Token estimation. Deliberately crude: four characters to a token."""

import math


def est_tokens(text: str) -> int:
    return math.ceil(len(text) / 4)
```

- [ ] **Step 7: Write `src/dockit/backends.py`**

```python
"""Detect which backends are available and what their absence costs."""

import importlib
import shutil
import subprocess

_PY = {
    "pypdf":      ("split, merge, insert, page metadata", "uv sync"),
    "pdfplumber": ("text layer, block layout, tables",     "uv sync"),
    "pikepdf":    ("repair, compression",                  "uv sync"),
    "PIL":        ("image handling, deskew, visual diff",  "uv sync"),
    "pytesseract":("OCR of scanned pages",                 "uv sync"),
    "docx":       ("Word output",                          "uv sync"),
    "fpdf":       ("test fixtures, PDF assembly",          "uv sync"),
    "dateutil":   ("date field coercion",                  "uv sync"),
}

_BIN = {
    "tesseract": ("OCR engine", "sudo apt install tesseract-ocr tesseract-ocr-ind"),
    "pdftoppm":  ("page rasterization", "sudo apt install poppler-utils"),
    "php":       ("verification of generated TCPDF/FPDF code", "sudo apt install php-cli"),
}


def _py_version(module_name: str) -> str | None:
    try:
        module = importlib.import_module(module_name)
    except Exception:
        return None
    return getattr(module, "__version__", "unknown")


def _bin_version(name: str) -> str | None:
    if shutil.which(name) is None:
        return None
    try:
        done = subprocess.run([name, "--version"], capture_output=True,
                              text=True, timeout=10)
    except Exception:
        return "unknown"
    return ((done.stdout or done.stderr).strip().splitlines() or ["unknown"])[0]


def probe() -> dict[str, dict]:
    report: dict[str, dict] = {}
    for name, (provides, install) in _PY.items():
        version = _py_version(name)
        report[name] = {"present": version is not None, "version": version,
                        "provides": provides, "install": install}
    for name, (provides, install) in _BIN.items():
        version = _bin_version(name)
        report[name] = {"present": version is not None, "version": version,
                        "provides": provides, "install": install}
    return report


def require(*names: str) -> None:
    """Raise a MISSING_BACKEND error naming everything absent."""
    from .errors import DockitError

    report = probe()
    missing = [n for n in names if not report.get(n, {}).get("present")]
    if missing:
        installs = sorted({report[n]["install"] for n in missing})
        raise DockitError(
            "MISSING_BACKEND",
            f"missing backend(s): {', '.join(missing)}",
            hint=" ; ".join(installs) + " ; then rerun `dockit doctor`",
        )
```

- [ ] **Step 8: Write `src/dockit/cli.py` with only `doctor` wired up**

```python
"""Argument parsing and dispatch. No business logic lives here."""

import argparse
import sys

from . import backends, receipt
from .errors import DockitError


def _cmd_doctor(args) -> int:
    report = backends.probe()
    missing = sorted(n for n, r in report.items() if not r["present"])
    receipt.emit(
        "doctor",
        stats={"backends": len(report), "present": len(report) - len(missing),
               "missing": missing},
        warnings=[f"{n}: absent, loses [{report[n]['provides']}] — {report[n]['install']}"
                  for n in missing],
        next_="all backends present" if not missing else "run the install hints above",
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dockit")
    parser.add_argument("--max-tokens", type=int, default=1500,
                        help="cap on content returned by retrieval commands")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="report backend availability").set_defaults(
        func=_cmd_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv if argv is not None else sys.argv[1:])
    try:
        return args.func(args)
    except DockitError as err:
        receipt.emit_error(args.cmd, err)
        return 1
```

Also write `src/dockit/__init__.py` (empty) and `src/dockit/__main__.py`:

```python
import sys

from .cli import main

sys.exit(main())
```

- [ ] **Step 9: Write `setup.sh`**

```bash
#!/usr/bin/env bash
# Bootstrap the dockit toolchain. No sudo, no system pip.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

uv sync --extra dev
echo
echo "--- dockit doctor ---"
./bin/dockit doctor
```

And `bin/dockit`:

```bash
#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec "$ROOT/.venv/bin/python" -m dockit "$@"
```

- [ ] **Step 10: Make the scripts executable and install dependencies**

Run: `chmod +x setup.sh bin/dockit && ./setup.sh`
Expected: `uv` present, `.venv/` created, and a `doctor` receipt on stdout. `tesseract`, `pdftoppm` and `php` report `present: true`.

- [ ] **Step 11: Run the tests to verify they pass**

Run: `uv run pytest tests/test_receipt.py tests/test_backends.py -v`
Expected: PASS, 7 tests.

- [ ] **Step 12: Verify the deliverable**

Run: `./bin/dockit doctor | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['ok'], d['stats']['missing'])"`
Expected: `True []`

---

### Task 2: Deterministic PDF fixtures

**Files:**
- Create: `tests/fixtures.py`, `tests/conftest.py`
- Test: `tests/test_fixtures.py`

**Interfaces:**
- Consumes: `fpdf2`, `pdftoppm`, `pypdf`.
- Produces: `fixtures.make_text_pdf(path) -> Path`; `make_twocol_pdf(path) -> Path`; `make_table_pdf(path) -> Path`; `make_image_pdf(path) -> Path`; `make_invoice_pdf(path) -> Path`; `make_scanned(src, dst, dpi=200) -> Path`; `fixtures.GROUND_TRUTH: dict[str, dict]` mapping fixture name to its known text, table rows and field values. pytest fixtures `text_pdf`, `twocol_pdf`, `table_pdf`, `image_pdf`, `invoice_pdf`, `scanned_pdf`, each yielding a `Path` in `tmp_path`.

Fixtures are generated, never committed. Because we author them, every OCR and extraction assertion has exact ground truth.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_fixtures.py
import pdfplumber
from tests import fixtures


def test_text_pdf_has_known_text(text_pdf):
    with pdfplumber.open(text_pdf) as pdf:
        assert len(pdf.pages) == 2
        text = pdf.pages[0].extract_text()
    assert fixtures.GROUND_TRUTH["text"]["heading"] in text


def test_table_pdf_exposes_its_rows(table_pdf):
    with pdfplumber.open(table_pdf) as pdf:
        tables = pdf.pages[0].extract_tables()
    assert tables and tables[0][0] == fixtures.GROUND_TRUTH["table"]["header"]


def test_scanned_pdf_has_no_text_layer(scanned_pdf):
    with pdfplumber.open(scanned_pdf) as pdf:
        assert all(len(page.chars) == 0 for page in pdf.pages)


def test_generation_is_deterministic(tmp_path):
    a = fixtures.make_text_pdf(tmp_path / "a.pdf").read_bytes()
    b = fixtures.make_text_pdf(tmp_path / "b.pdf").read_bytes()
    assert a == b
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_fixtures.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'tests.fixtures'`

- [ ] **Step 3: Write `tests/fixtures.py`**

```python
"""Deterministic PDF fixtures. Authored, so ground truth is exact."""

import subprocess
from pathlib import Path

from fpdf import FPDF
from pypdf import PdfWriter

GROUND_TRUTH = {
    "text": {
        "heading": "Quarterly Operations Review",
        "body_starts": "This document summarises operational",
        "page2_heading": "Appendix A",
    },
    "table": {
        "header": ["Region", "Q1", "Q2", "Q3"],
        "rows": [["North", "120", "134", "151"],
                 ["South", "98", "101", "97"],
                 ["East", "77", "88", "90"]],
    },
    "invoice": {
        "invoice_no": "INV-2026-0412",
        "invoice_date": "2026-04-12",
        "total": "1250.00",
        "vendor": "Sevima Nusantara",
    },
}

_FIXED_DATE = "D:20260101000000Z"


def _new_pdf() -> FPDF:
    pdf = FPDF(orientation="P", unit="pt", format="A4")
    pdf.set_creation_date(None)  # keep bytes reproducible
    pdf.set_auto_page_break(auto=True, margin=40)
    return pdf


def _finish(pdf: FPDF, path: Path) -> Path:
    path = Path(path)
    pdf.output(str(path))
    _strip_variable_metadata(path)
    return path


def _strip_variable_metadata(path: Path) -> None:
    """Pin producer and dates so repeated generation is byte-identical."""
    writer = PdfWriter(clone_from=str(path))
    writer.add_metadata({"/Producer": "dockit-fixtures",
                         "/CreationDate": _FIXED_DATE,
                         "/ModDate": _FIXED_DATE})
    with open(path, "wb") as handle:
        writer.write(handle)


def make_text_pdf(path) -> Path:
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, GROUND_TRUTH["text"]["heading"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, GROUND_TRUTH["text"]["body_starts"]
                   + " performance for the period under review, covering"
                     " throughput, error rates and staffing across all"
                     " regional units.")
    pdf.add_page()
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, GROUND_TRUTH["text"]["page2_heading"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, "Supporting detail and methodology notes.")
    return _finish(pdf, path)


def make_twocol_pdf(path) -> Path:
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 10)
    left = "Left column sentence number {}. "
    right = "Right column sentence number {}. "
    pdf.set_xy(40, 60)
    pdf.multi_cell(230, 13, "".join(left.format(i) for i in range(1, 9)))
    pdf.set_xy(320, 60)
    pdf.multi_cell(230, 13, "".join(right.format(i) for i in range(1, 9)))
    return _finish(pdf, path)


def make_table_pdf(path) -> Path:
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Regional Totals", new_x="LMARGIN", new_y="NEXT")
    widths = [120, 80, 80, 80]
    rows = [GROUND_TRUTH["table"]["header"]] + GROUND_TRUTH["table"]["rows"]
    for index, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 11)
        for width, cell in zip(widths, row):
            pdf.cell(width, 20, cell, border=1)
        pdf.ln(20)
    return _finish(pdf, path)


def make_image_pdf(path) -> Path:
    from PIL import Image

    png = Path(path).with_suffix(".fixture.png")
    Image.new("RGB", (120, 90), (30, 90, 180)).save(png)
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 12)
    pdf.cell(0, 20, "Figure 1", new_x="LMARGIN", new_y="NEXT")
    pdf.image(str(png), x=40, y=90, w=120)
    return _finish(pdf, path)


def make_invoice_pdf(path) -> Path:
    truth = GROUND_TRUTH["invoice"]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 20)
    pdf.cell(0, 28, "INVOICE", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.cell(0, 18, f"Invoice No: {truth['invoice_no']}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 18, f"Date: {truth['invoice_date']}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 18, f"Vendor: {truth['vendor']}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    for width, cell in zip([220, 60, 90], ["Description", "Qty", "Amount"]):
        pdf.cell(width, 20, cell, border=1)
    pdf.ln(20)
    for desc, qty, amount in [("Consulting", "5", "1000.00"),
                              ("Support", "1", "250.00")]:
        for width, cell in zip([220, 60, 90], [desc, qty, amount]):
            pdf.cell(width, 20, cell, border=1)
        pdf.ln(20)
    pdf.ln(6)
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, f"Total: {truth['total']}", new_x="LMARGIN", new_y="NEXT")
    return _finish(pdf, path)


def make_scanned(src, dst, dpi: int = 200) -> Path:
    """Rasterize a PDF so the result carries page images and no text layer."""
    src, dst = Path(src), Path(dst)
    prefix = dst.with_suffix("")
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(src), str(prefix)],
                   check=True, capture_output=True)
    pages = sorted(prefix.parent.glob(f"{prefix.name}-*.png"))
    if not pages:
        raise RuntimeError(f"pdftoppm produced no pages for {src}")
    pdf = FPDF(orientation="P", unit="pt", format="A4")
    pdf.set_creation_date(None)
    for page in pages:
        pdf.add_page()
        pdf.image(str(page), x=0, y=0, w=pdf.w, h=pdf.h)
    pdf.output(str(dst))
    _strip_variable_metadata(dst)
    return dst
```

- [ ] **Step 4: Write `tests/conftest.py`**

```python
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests import fixtures  # noqa: E402


@pytest.fixture
def text_pdf(tmp_path):
    return fixtures.make_text_pdf(tmp_path / "text.pdf")


@pytest.fixture
def twocol_pdf(tmp_path):
    return fixtures.make_twocol_pdf(tmp_path / "twocol.pdf")


@pytest.fixture
def table_pdf(tmp_path):
    return fixtures.make_table_pdf(tmp_path / "table.pdf")


@pytest.fixture
def image_pdf(tmp_path):
    return fixtures.make_image_pdf(tmp_path / "image.pdf")


@pytest.fixture
def invoice_pdf(tmp_path):
    return fixtures.make_invoice_pdf(tmp_path / "invoice.pdf")


@pytest.fixture
def scanned_pdf(tmp_path, text_pdf):
    return fixtures.make_scanned(text_pdf, tmp_path / "scanned.pdf")
```

Also create an empty `tests/__init__.py` so `from tests import fixtures` resolves.

- [ ] **Step 5: Run the test to verify it passes**

Run: `uv run pytest tests/test_fixtures.py -v`
Expected: PASS, 4 tests.

- [ ] **Step 6: Verify determinism explicitly**

Run: `uv run pytest tests/test_fixtures.py::test_generation_is_deterministic -v`
Expected: PASS. If it fails, the cause is unpinned metadata — extend `_strip_variable_metadata`, do not weaken the assertion to a size comparison.

---

### Task 3: The docpack format

**Files:**
- Create: `src/dockit/docpack.py`
- Test: `tests/test_docpack.py`

**Interfaces:**
- Consumes: `tokens.est_tokens`, `errors.DockitError`.
- Produces: `docpack.DOCPACK_VERSION: int`; class `DocPack` with `DocPack.create(root) -> DocPack`, `DocPack.open(root) -> DocPack`, `.root: Path`, `.write_page(n: int, markdown: str, blocks: list[dict]) -> None`, `.write_table(table_id: str, rows: list[list[str]]) -> Path`, `.write_image(name: str, data: bytes) -> Path`, `.write_slice(name: str, markdown: str) -> Path`, `.write_manifest(data: dict) -> Path`, `.manifest() -> dict`, `.page_md(n: int) -> str`, `.page_blocks(n: int) -> list[dict]`, `.table_rows(table_id: str) -> list[list[str]]`, `.page_count() -> int`, `.build_manifest(source, sha256, kind, ocr, toc, pages, tables) -> dict`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_docpack.py
import json

import pytest

from dockit.docpack import DOCPACK_VERSION, DocPack
from dockit.errors import DockitError


def test_create_lays_out_the_directories(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    for sub in ("pages", "tables", "images", "render", "slices"):
        assert (pack.root / sub).is_dir()


def test_page_round_trip(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    blocks = [{"id": "p0001_b01", "page": 1, "bbox": [10, 10, 100, 24],
               "role": "heading", "text": "Title",
               "font": {"name": "helvetica", "size": 18.0}, "order": 0}]
    pack.write_page(1, "# Title\n", blocks)
    assert (pack.root / "pages" / "0001.md").exists()
    assert pack.page_md(1) == "# Title\n"
    assert pack.page_blocks(1) == blocks


def test_table_round_trip_preserves_cells(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    rows = [["Region", "Q1"], ["North", "120"], ["Comma, cell", "1,250"]]
    pack.write_table("p0001_t01", rows)
    assert pack.table_rows("p0001_t01") == rows


def test_manifest_carries_version_and_token_totals(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "x" * 400, [])
    manifest = pack.build_manifest(
        source="a.pdf", sha256="deadbeef", kind="digital",
        ocr=None, toc=[],
        pages=[{"n": 1, "chars": 400, "est_tokens": 100, "tables": 0,
                "images": 0, "heading": None, "ocr_conf": None}],
        tables=[])
    pack.write_manifest(manifest)
    loaded = pack.manifest()
    assert loaded["version"] == DOCPACK_VERSION
    assert loaded["totals"]["est_tokens_full"] == 100
    assert loaded["totals"]["est_tokens_manifest"] > 0
    assert loaded["pages"] == 1


def test_manifest_stays_far_smaller_than_the_document(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pages = []
    for n in range(1, 43):
        pack.write_page(n, "word " * 800, [])
        pages.append({"n": n, "chars": 4000, "est_tokens": 1000, "tables": 0,
                      "images": 0, "heading": f"Section {n}", "ocr_conf": None})
    manifest = pack.build_manifest(source="big.pdf", sha256="x", kind="digital",
                                   ocr=None, toc=[], pages=pages, tables=[])
    pack.write_manifest(manifest)
    size = len(json.dumps(pack.manifest()))
    assert manifest["totals"]["est_tokens_manifest"] < 2000
    assert size < manifest["totals"]["est_tokens_full"]


def test_open_rejects_a_directory_that_is_not_a_docpack(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(DockitError) as caught:
        DocPack.open(tmp_path / "empty")
    assert caught.value.code == "BAD_INPUT"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_docpack.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.docpack'`

- [ ] **Step 3: Write `src/dockit/docpack.py`**

```python
"""The docpack: a small manifest over per-page artifacts on disk.

Every stage after ingest reads a docpack and nothing else. The manifest is
built without any model call and is the only file an agent should open first.
"""

import csv
import io
import json
from pathlib import Path

from .errors import DockitError
from .tokens import est_tokens

DOCPACK_VERSION = 1
_SUBDIRS = ("pages", "tables", "images", "render", "slices")


def page_stem(n: int) -> str:
    return f"{n:04d}"


class DocPack:
    def __init__(self, root):
        self.root = Path(root)

    @classmethod
    def create(cls, root) -> "DocPack":
        pack = cls(root)
        for sub in _SUBDIRS:
            (pack.root / sub).mkdir(parents=True, exist_ok=True)
        return pack

    @classmethod
    def open(cls, root) -> "DocPack":
        pack = cls(root)
        if not (pack.root / "manifest.json").is_file():
            raise DockitError(
                "BAD_INPUT", f"{pack.root} is not a docpack (no manifest.json)",
                hint="run `dockit ingest <file> -o <dir>` first")
        return pack

    # -- writers ---------------------------------------------------------

    def write_page(self, n: int, markdown: str, blocks: list[dict]) -> None:
        stem = page_stem(n)
        (self.root / "pages" / f"{stem}.md").write_text(markdown, encoding="utf-8")
        (self.root / "pages" / f"{stem}.blocks.json").write_text(
            json.dumps(blocks, ensure_ascii=False, indent=1), encoding="utf-8")

    def write_table(self, table_id: str, rows: list[list[str]]) -> Path:
        path = self.root / "tables" / f"{table_id}.csv"
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows(rows)
        path.write_text(buffer.getvalue(), encoding="utf-8")
        return path

    def write_image(self, name: str, data: bytes) -> Path:
        path = self.root / "images" / name
        path.write_bytes(data)
        return path

    def write_slice(self, name: str, markdown: str) -> Path:
        path = self.root / "slices" / f"{name}.md"
        path.write_text(markdown, encoding="utf-8")
        return path

    def write_text(self, text: str) -> Path:
        path = self.root / "text.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def write_manifest(self, data: dict) -> Path:
        path = self.root / "manifest.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        return path

    # -- readers ---------------------------------------------------------

    def manifest(self) -> dict:
        path = self.root / "manifest.json"
        if not path.is_file():
            raise DockitError("BAD_INPUT", f"no manifest in {self.root}",
                              hint="run `dockit ingest` first")
        return json.loads(path.read_text(encoding="utf-8"))

    def page_md(self, n: int) -> str:
        path = self.root / "pages" / f"{page_stem(n)}.md"
        if not path.is_file():
            raise DockitError("NOT_FOUND", f"page {n} is not in this docpack")
        return path.read_text(encoding="utf-8")

    def page_blocks(self, n: int) -> list[dict]:
        path = self.root / "pages" / f"{page_stem(n)}.blocks.json"
        if not path.is_file():
            return []
        return json.loads(path.read_text(encoding="utf-8"))

    def table_rows(self, table_id: str) -> list[list[str]]:
        path = self.root / "tables" / f"{table_id}.csv"
        if not path.is_file():
            raise DockitError("NOT_FOUND", f"no table {table_id} in this docpack")
        with open(path, newline="", encoding="utf-8") as handle:
            return [row for row in csv.reader(handle)]

    def page_count(self) -> int:
        return len(list((self.root / "pages").glob("*.md")))

    # -- manifest assembly ----------------------------------------------

    def build_manifest(self, *, source, sha256, kind, ocr, toc, pages,
                       tables) -> dict:
        manifest = {
            "version": DOCPACK_VERSION,
            "source": str(source),
            "sha256": sha256,
            "pages": len(pages),
            "kind": kind,
            "ocr": ocr,
            "toc": toc,
            "pages_index": pages,
            "tables": tables,
        }
        full = sum(p["est_tokens"] for p in pages)
        manifest["totals"] = {
            "est_tokens_full": full,
            "est_tokens_manifest": est_tokens(json.dumps(manifest)),
        }
        return manifest
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `uv run pytest tests/test_docpack.py -v`
Expected: PASS, 6 tests.

- [ ] **Step 5: Verify the whole suite is still green**

Run: `uv run pytest -q`
Expected: PASS, 17 tests.

---

## Phase 2 — Ingest and retrieval (Tasks 4–8)

### Task 4: Ingest the text layer of digital pages

**Files:**
- Create: `src/dockit/ingest/__init__.py`, `src/dockit/ingest/detect.py`, `src/dockit/ingest/textlayer.py`
- Modify: `src/dockit/cli.py` (register the `ingest` subcommand)
- Test: `tests/test_ingest_digital.py`

**Interfaces:**
- Consumes: `DocPack`, `backends.require`, `errors.DockitError`, `tokens.est_tokens`.
- Produces: `detect.page_kind(page) -> str` returning `"digital"` or `"scanned"`; `detect.MIN_CHARS_DIGITAL: int`; `textlayer.extract_blocks(page, page_no: int) -> list[dict]`; `textlayer.blocks_to_markdown(blocks: list[dict]) -> str`; `ingest.ingest(src: Path, out: Path, *, ocr="auto", lang="eng", pages=None, preprocess=(), render=False, password=None) -> dict` returning the manifest.

A block is `{"id": "p0001_b03", "page": 1, "bbox": [x0, top, x1, bottom], "role": "heading"|"body"|"table"|"figure", "text": str, "font": {"name": str, "size": float}, "order": int}`. `bbox` is in PDF points with `top` measured from the page top, matching pdfplumber's convention. Every later stage depends on this shape.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ingest_digital.py
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def test_digital_pdf_is_classified_and_unpacked(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert manifest["kind"] == "digital"
    assert manifest["pages"] == 2
    assert manifest["ocr"] is None
    pack = DocPack.open(tmp_path / "dp")
    assert fixtures.GROUND_TRUTH["text"]["heading"] in pack.page_md(1)
    assert fixtures.GROUND_TRUTH["text"]["page2_heading"] in pack.page_md(2)


def test_headings_are_detected_by_relative_font_size(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    headings = [b for b in blocks if b["role"] == "heading"]
    assert [b["text"] for b in headings] == [
        fixtures.GROUND_TRUTH["text"]["heading"]]


def test_manifest_index_matches_the_pages(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    index = manifest["pages_index"]
    assert [p["n"] for p in index] == [1, 2]
    assert all(p["chars"] > 0 and p["est_tokens"] > 0 for p in index)
    assert index[0]["heading"] == fixtures.GROUND_TRUTH["text"]["heading"]
    assert manifest["totals"]["est_tokens_manifest"] < manifest["totals"]["est_tokens_full"]


def test_two_column_pages_keep_reading_order(twocol_pdf, tmp_path):
    ingest(twocol_pdf, tmp_path / "dp")
    text = DocPack.open(tmp_path / "dp").page_md(1)
    assert text.index("Left column sentence number 1") < text.index(
        "Right column sentence number 1")
    assert text.index("Left column sentence number 8") < text.index(
        "Right column sentence number 1")


def test_page_range_limits_the_work(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp", pages="1")
    assert manifest["pages"] == 1


def test_toc_is_built_from_headings(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert [entry["text"] for entry in manifest["toc"]] == [
        fixtures.GROUND_TRUTH["text"]["heading"],
        fixtures.GROUND_TRUTH["text"]["page2_heading"]]
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_ingest_digital.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.ingest'`

- [ ] **Step 3: Write `src/dockit/ingest/detect.py`**

```python
"""Decide whether a page carries a usable text layer.

Blanket OCR on a digital document is both slower and less accurate, so this
runs per page and only pages that fail it are sent to tesseract.
"""

MIN_CHARS_DIGITAL = 20
MIN_DENSITY = 0.5  # characters per 10,000 square points


def page_kind(page) -> str:
    chars = page.chars
    if len(chars) < MIN_CHARS_DIGITAL:
        return "scanned"
    area = max(float(page.width) * float(page.height), 1.0)
    density = len(chars) / area * 10_000
    return "digital" if density >= MIN_DENSITY else "scanned"
```

- [ ] **Step 4: Write `src/dockit/ingest/textlayer.py`**

```python
"""pdfplumber words -> lines -> blocks, with column-aware reading order."""

import statistics

LINE_TOLERANCE = 3.0      # points of vertical wobble still counted one line
BLOCK_GAP_FACTOR = 1.6    # a gap this many line-heights apart starts a block
HEADING_SIZE_RATIO = 1.15
GUTTER_MIN_WIDTH = 18.0   # points of empty vertical band that marks a column


def _columns(words, page_width: float) -> list[list[dict]]:
    """Split words into columns when a clear vertical gutter exists."""
    if not words:
        return []
    occupied = [False] * (int(page_width) + 1)
    for word in words:
        for x in range(int(word["x0"]), min(int(word["x1"]) + 1, len(occupied))):
            occupied[x] = True
    gutters, run_start = [], None
    for x, filled in enumerate(occupied):
        if not filled and run_start is None:
            run_start = x
        elif filled and run_start is not None:
            if x - run_start >= GUTTER_MIN_WIDTH:
                gutters.append((run_start, x))
            run_start = None
    inner = [g for g in gutters if g[0] > page_width * 0.2 and g[1] < page_width * 0.8]
    if not inner:
        return [words]
    split_at = max(inner, key=lambda g: g[1] - g[0])[0]
    left = [w for w in words if w["x0"] < split_at]
    right = [w for w in words if w["x0"] >= split_at]
    return [c for c in (left, right) if c]


def _lines(words) -> list[list[dict]]:
    lines, current = [], []
    for word in sorted(words, key=lambda w: (round(w["top"], 1), w["x0"])):
        if current and abs(word["top"] - current[0]["top"]) > LINE_TOLERANCE:
            lines.append(sorted(current, key=lambda w: w["x0"]))
            current = []
        current.append(word)
    if current:
        lines.append(sorted(current, key=lambda w: w["x0"]))
    return lines


def _line_size(line) -> float:
    return statistics.median([float(w.get("size") or 0.0) for w in line] or [0.0])


def extract_blocks(page, page_no: int) -> list[dict]:
    words = page.extract_words(extra_attrs=["fontname", "size"])
    if not words:
        return []
    body_size = statistics.median([float(w.get("size") or 0.0) for w in words]) or 1.0

    blocks, order = [], 0
    for column in _columns(words, float(page.width)):
        lines = _lines(column)
        heights = [ln[0]["bottom"] - ln[0]["top"] for ln in lines] or [12.0]
        gap_limit = statistics.median(heights) * BLOCK_GAP_FACTOR
        group: list[list[dict]] = []
        for line in lines:
            if group and line[0]["top"] - group[-1][0]["bottom"] > gap_limit:
                blocks.append(_make_block(group, page_no, order, body_size))
                order += 1
                group = []
            group.append(line)
        if group:
            blocks.append(_make_block(group, page_no, order, body_size))
            order += 1
    return blocks


def _make_block(group, page_no: int, order: int, body_size: float) -> dict:
    words = [w for line in group for w in line]
    size = _line_size(words)
    name = words[0].get("fontname") or ""
    bold = "bold" in name.lower()
    role = "heading" if (size >= body_size * HEADING_SIZE_RATIO
                         or (bold and size > body_size)) else "body"
    return {
        "id": f"p{page_no:04d}_b{order + 1:02d}",
        "page": page_no,
        "bbox": [round(min(w["x0"] for w in words), 2),
                 round(min(w["top"] for w in words), 2),
                 round(max(w["x1"] for w in words), 2),
                 round(max(w["bottom"] for w in words), 2)],
        "role": role,
        "text": "\n".join(" ".join(w["text"] for w in line) for line in group),
        "font": {"name": name, "size": round(size, 2)},
        "order": order,
    }


def blocks_to_markdown(blocks: list[dict]) -> str:
    parts = []
    for block in blocks:
        if block["role"] == "heading":
            parts.append(f"## {block['text']}")
        elif block["role"] == "figure":
            parts.append(f"![{block['text'] or 'figure'}]({block['id']})")
        else:
            parts.append(block["text"])
    return "\n\n".join(parts) + "\n"
```

- [ ] **Step 5: Write `src/dockit/ingest/__init__.py` (digital path only for now)**

```python
"""Ingest orchestration: raw input in, docpack out. The only stage that
touches original files."""

import hashlib
from pathlib import Path

import pdfplumber

from .. import backends
from ..docpack import DocPack
from ..errors import DockitError
from ..tokens import est_tokens
from . import detect, textlayer


def parse_pages(spec: str | None, total: int) -> list[int]:
    """'1-5,9' -> [1,2,3,4,5,9]. None means every page."""
    if not spec:
        return list(range(1, total + 1))
    wanted: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, _, end = part.partition("-")
            try:
                lo, hi = int(start), int(end)
            except ValueError:
                raise DockitError("BAD_INPUT", f"bad page range: {part!r}",
                                  hint="use forms like 1-5,9")
            wanted.extend(range(lo, hi + 1))
        else:
            try:
                wanted.append(int(part))
            except ValueError:
                raise DockitError("BAD_INPUT", f"bad page number: {part!r}",
                                  hint="use forms like 1-5,9")
    out = sorted({n for n in wanted if 1 <= n <= total})
    if not out:
        raise DockitError("BAD_INPUT", f"page selection {spec!r} matches no page",
                          hint=f"document has {total} pages")
    return out


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ingest(src, out, *, ocr="auto", lang="eng", pages=None, preprocess=(),
           render=False, password=None) -> dict:
    backends.require("pdfplumber")
    src, out = Path(src), Path(out)
    if not src.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {src}")

    pack = DocPack.create(out)
    page_index, toc, kinds, full_text = [], [], [], []

    try:
        pdf = pdfplumber.open(src, password=password or "")
    except Exception as exc:
        if "password" in str(exc).lower():
            raise DockitError("ENCRYPTED", f"{src.name} is password protected",
                              hint="retry with --password <pw>")
        raise DockitError("DAMAGED", f"cannot open {src.name}: {exc}",
                          hint="try `dockit ops repair` or another source file")

    with pdf:
        selected = parse_pages(pages, len(pdf.pages))
        for n in selected:
            page = pdf.pages[n - 1]
            kind = detect.page_kind(page)
            kinds.append(kind)
            if kind == "scanned" and ocr != "never":
                raise DockitError(
                    "UNSUPPORTED",
                    f"page {n} has no text layer and OCR is not wired up yet",
                    hint="this arrives in Task 7")
            blocks = textlayer.extract_blocks(page, n)
            markdown = textlayer.blocks_to_markdown(blocks)
            pack.write_page(n, markdown, blocks)
            full_text.append(markdown)
            heading = next((b["text"] for b in blocks if b["role"] == "heading"),
                           None)
            if heading:
                toc.append({"page": n, "level": 1, "text": heading})
            page_index.append({
                "n": n, "chars": len(markdown), "est_tokens": est_tokens(markdown),
                "tables": 0, "images": 0, "heading": heading, "ocr_conf": None,
            })

    pack.write_text("\n\n".join(full_text))
    unique = set(kinds)
    kind = unique.pop() if len(unique) == 1 else "mixed"
    manifest = pack.build_manifest(source=src.name, sha256=_sha256(src),
                                   kind=kind, ocr=None, toc=toc,
                                   pages=page_index, tables=[])
    pack.write_manifest(manifest)
    return manifest
```

- [ ] **Step 6: Register `ingest` in `src/dockit/cli.py`**

Add this function and wire it into `build_parser` beside `doctor`:

```python
def _cmd_ingest(args) -> int:
    from .ingest import ingest as run_ingest

    manifest = run_ingest(
        args.src, args.out, ocr=args.ocr, lang=args.lang, pages=args.pages,
        preprocess=tuple(args.preprocess.split(",")) if args.preprocess else (),
        render=args.render, password=args.password)
    receipt.emit(
        "ingest", out=[str(args.out)],
        stats={"pages": manifest["pages"], "kind": manifest["kind"],
               "tables": len(manifest["tables"]),
               "est_tokens_full": manifest["totals"]["est_tokens_full"],
               "est_tokens_manifest": manifest["totals"]["est_tokens_manifest"]},
        next_=f"read {args.out}/manifest.json")
    return 0
```

```python
    ingest_parser = sub.add_parser("ingest", help="PDF or image -> docpack")
    ingest_parser.add_argument("src")
    ingest_parser.add_argument("-o", "--out", required=True)
    ingest_parser.add_argument("--ocr", choices=("auto", "force", "never"),
                               default="auto")
    ingest_parser.add_argument("--lang", default="eng")
    ingest_parser.add_argument("--pages", default=None)
    ingest_parser.add_argument("--preprocess", default="")
    ingest_parser.add_argument("--render", action="store_true")
    ingest_parser.add_argument("--password", default=None)
    ingest_parser.set_defaults(func=_cmd_ingest)
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `uv run pytest tests/test_ingest_digital.py -v`
Expected: PASS, 6 tests. If `test_two_column_pages_keep_reading_order` fails, the gutter detection missed — check `GUTTER_MIN_WIDTH` against the 90-point gap the fixture leaves between columns; do not delete the assertion.

- [ ] **Step 8: Verify end to end from the CLI**

Run: `uv run python -c "from tests import fixtures; fixtures.make_text_pdf('/tmp/t.pdf')" && ./bin/dockit ingest /tmp/t.pdf -o /tmp/dp`
Expected: a receipt with `"kind":"digital"`, `"pages":2`, and `est_tokens_manifest` well below `est_tokens_full`.

---

### Task 5: Table detection

**Files:**
- Create: `src/dockit/ingest/tables.py`
- Modify: `src/dockit/ingest/__init__.py` (call table extraction per page)
- Test: `tests/test_ingest_tables.py`

**Interfaces:**
- Consumes: `DocPack.write_table`.
- Produces: `tables.extract_tables(page, page_no: int) -> tuple[list[dict], list[str]]` returning (tables, warnings). Each table entry is `{"id": "p0003_t01", "page": 3, "rows": list[list[str]], "header": list[str], "strategy": "lattice"|"stream", "confidence": float, "bbox": [x0, top, x1, bottom]}`. `rows` always means row DATA; the manifest's `row_count` always means a count.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ingest_tables.py
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def test_bordered_table_is_found_by_lattice(table_pdf, tmp_path):
    manifest = ingest(table_pdf, tmp_path / "dp")
    assert len(manifest["tables"]) == 1
    entry = manifest["tables"][0]
    assert entry["id"] == "p0001_t01"
    assert entry["header"] == fixtures.GROUND_TRUTH["table"]["header"]
    assert entry["row_count"] == 4
    assert entry["cols"] == 4
    assert entry["strategy"] == "lattice"


def test_table_csv_holds_every_cell(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    rows = DocPack.open(tmp_path / "dp").table_rows("p0001_t01")
    assert rows[0] == fixtures.GROUND_TRUTH["table"]["header"]
    assert rows[1:] == fixtures.GROUND_TRUTH["table"]["rows"]


def test_page_index_counts_tables(table_pdf, tmp_path):
    manifest = ingest(table_pdf, tmp_path / "dp")
    assert manifest["pages_index"][0]["tables"] == 1


def test_pages_without_tables_report_none(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert manifest["tables"] == []
    assert all(p["tables"] == 0 for p in manifest["pages_index"])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_ingest_tables.py -v`
Expected: FAIL, `assert 0 == 1` on the table count.

- [ ] **Step 3: Write `src/dockit/ingest/tables.py`**

```python
"""Table detection: ruled tables first, then whitespace-aligned ones.

Which strategy fired is recorded, because stream results are markedly less
trustworthy and the agent needs to know when to go read the page instead.
"""

_LATTICE = {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
_STREAM = {"vertical_strategy": "text", "horizontal_strategy": "text",
           "intersection_tolerance": 5}

MIN_ROWS = 2
MIN_COLS = 2


def _clean(rows) -> list[list[str]]:
    return [[(cell or "").replace("\n", " ").strip() for cell in row]
            for row in rows]


def _usable(rows) -> bool:
    if len(rows) < MIN_ROWS or len(rows[0]) < MIN_COLS:
        return False
    filled = sum(1 for row in rows for cell in row if cell)
    return filled >= len(rows) * len(rows[0]) * 0.5


def extract_tables(page, page_no: int) -> list[dict]:
    found: list[dict] = []
    for strategy, settings, confidence in (("lattice", _LATTICE, 0.9),
                                           ("stream", _STREAM, 0.6)):
        try:
            raw = page.find_tables(table_settings=settings)
        except Exception:
            continue
        candidates = []
        for table in raw:
            rows = _clean(table.extract())
            if _usable(rows):
                candidates.append((table, rows))
        if candidates:
            for index, (table, rows) in enumerate(candidates, start=1):
                found.append({
                    "id": f"p{page_no:04d}_t{index:02d}",
                    "page": page_no,
                    "rows": rows,
                    "header": rows[0],
                    "strategy": strategy,
                    "confidence": confidence,
                    "bbox": [round(v, 2) for v in table.bbox],
                })
            break  # lattice results win outright; never mix strategies
    return found
```

- [ ] **Step 4: Wire tables into `src/dockit/ingest/__init__.py`**

Import `tables` alongside `detect, textlayer`, then inside the per-page loop, after `pack.write_page(...)`:

```python
            page_tables = tables.extract_tables(page, n)
            for entry in page_tables:
                pack.write_table(entry["id"], entry["rows"])
                table_index.append({
                    "id": entry["id"], "page": n, "row_count": len(entry["rows"]),
                    "cols": len(entry["header"]), "header": entry["header"],
                    "strategy": entry["strategy"],
                    "confidence": entry["confidence"],
                })
```

Initialise `table_index: list[dict] = []` beside `page_index`, set `"tables": len(page_tables)` in the page-index entry instead of `0`, and pass `tables=table_index` to `build_manifest`.

- [ ] **Step 5: Run the test to verify it passes**

Run: `uv run pytest tests/test_ingest_tables.py -v`
Expected: PASS, 4 tests.

- [ ] **Step 6: Confirm no regression in the digital-ingest tests**

Run: `uv run pytest tests/test_ingest_digital.py tests/test_ingest_tables.py -q`
Expected: PASS, 10 tests.

---

### Task 6: Rasterization and embedded images

**Files:**
- Create: `src/dockit/ingest/raster.py`, `src/dockit/ingest/images.py`
- Modify: `src/dockit/ingest/__init__.py` (extract images, honour `--render`)
- Test: `tests/test_ingest_images.py`

**Interfaces:**
- Consumes: `pdftoppm`, `pikepdf`, `Pillow`.
- Produces: `raster.render_pages(pdf_path, out_dir, *, dpi=200, pages=None, fmt="png") -> list[Path]` (files named `0001.png`, matching `docpack.page_stem`); `raster.render_page_image(pdf_path, n, dpi=200) -> PIL.Image.Image`; `images.extract_images(pdf_path, page_no) -> list[tuple[str, bytes]]`.

`raster` is shared by ingest, `convert --to pdf-searchable`, `codegen verify`, and `ops compare`. It is the single place `pdftoppm` is invoked.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ingest_images.py
from PIL import Image

from dockit.ingest import ingest, raster


def test_render_pages_writes_padded_filenames(text_pdf, tmp_path):
    out = raster.render_pages(text_pdf, tmp_path / "r", dpi=100)
    assert [p.name for p in out] == ["0001.png", "0002.png"]
    assert Image.open(out[0]).width > 400


def test_render_honours_a_page_selection(text_pdf, tmp_path):
    out = raster.render_pages(text_pdf, tmp_path / "r", dpi=72, pages=[2])
    assert [p.name for p in out] == ["0002.png"]


def test_render_flag_populates_the_docpack(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp", render=True)
    assert sorted(p.name for p in (tmp_path / "dp" / "render").glob("*.png")) == [
        "0001.png", "0002.png"]


def test_render_is_off_by_default(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    assert list((tmp_path / "dp" / "render").glob("*.png")) == []


def test_embedded_images_are_extracted(image_pdf, tmp_path):
    manifest = ingest(image_pdf, tmp_path / "dp")
    files = sorted(p.name for p in (tmp_path / "dp" / "images").glob("*"))
    assert len(files) == 1
    assert files[0].startswith("p0001_i01")
    assert manifest["pages_index"][0]["images"] == 1
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_ingest_images.py -v`
Expected: FAIL, `ImportError: cannot import name 'raster'`

- [ ] **Step 3: Write `src/dockit/ingest/raster.py`**

```python
"""The single place pdftoppm is invoked."""

import subprocess
from pathlib import Path

from .. import backends
from ..docpack import page_stem
from ..errors import DockitError


def render_pages(pdf_path, out_dir, *, dpi: int = 200, pages=None,
                 fmt: str = "png") -> list[Path]:
    backends.require("pdftoppm")
    pdf_path, out_dir = Path(pdf_path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    produced: list[Path] = []
    targets = pages if pages else [None]

    for n in targets:
        prefix = out_dir / ("page" if n is None else page_stem(n))
        cmd = ["pdftoppm", "-r", str(dpi), f"-{fmt}"]
        if n is not None:
            cmd += ["-f", str(n), "-l", str(n)]
        cmd += [str(pdf_path), str(prefix)]
        done = subprocess.run(cmd, capture_output=True, text=True)
        if done.returncode != 0:
            raise DockitError("DAMAGED",
                              f"pdftoppm failed on {pdf_path.name}: {done.stderr.strip()}",
                              hint="check the file opens in a PDF reader")
        for path in sorted(out_dir.glob(f"{prefix.name}-*.{fmt}")):
            index = int(path.stem.rsplit("-", 1)[1])
            final = out_dir / f"{page_stem(n if n is not None else index)}.{fmt}"
            path.replace(final)
            produced.append(final)
    return sorted(set(produced))


def render_page_image(pdf_path, n: int, dpi: int = 200):
    """One page as a PIL image, rendered into a temporary directory."""
    import tempfile

    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        paths = render_pages(pdf_path, tmp, dpi=dpi, pages=[n])
        if not paths:
            raise DockitError("NOT_FOUND", f"page {n} did not render")
        with Image.open(paths[0]) as handle:
            return handle.copy()
```

- [ ] **Step 4: Write `src/dockit/ingest/images.py`**

```python
"""Extract images embedded in a page, in page order."""

from pathlib import Path

from .. import backends


def extract_images(pdf_path, page_no: int) -> list[tuple[str, bytes]]:
    backends.require("pikepdf", "PIL")
    import io

    import pikepdf
    from PIL import Image

    out: list[tuple[str, bytes]] = []
    with pikepdf.open(str(Path(pdf_path))) as pdf:
        page = pdf.pages[page_no - 1]
        for index, (_, raw) in enumerate(page.images.items(), start=1):
            try:
                pil = pikepdf.PdfImage(raw).as_pil_image()
            except Exception:
                continue
            if pil.mode not in ("RGB", "RGBA", "L"):
                pil = pil.convert("RGB")
            buffer = io.BytesIO()
            pil.save(buffer, format="PNG")
            out.append((f"p{page_no:04d}_i{index:02d}.png", buffer.getvalue()))
    return out
```

- [ ] **Step 5: Wire both into `src/dockit/ingest/__init__.py`**

Import `images` and `raster`. Inside the per-page loop, after the table block:

```python
            page_images = images.extract_images(src, n)
            for name, data in page_images:
                pack.write_image(name, data)
```

Set `"images": len(page_images)` in the page-index entry. After the `with pdf:` block:

```python
    if render:
        raster.render_pages(src, pack.root / "render", dpi=200, pages=selected)
```

- [ ] **Step 6: Run the test to verify it passes**

Run: `uv run pytest tests/test_ingest_images.py -v`
Expected: PASS, 5 tests.

- [ ] **Step 7: Verify the suite**

Run: `uv run pytest -q`
Expected: PASS, 32 tests.

---

### Task 7: OCR for scanned pages

**Files:**
- Create: `src/dockit/ingest/preprocess.py`, `src/dockit/ingest/ocr.py`
- Modify: `src/dockit/ingest/__init__.py` (replace the `UNSUPPORTED` stub with the OCR path)
- Test: `tests/test_ingest_ocr.py`

**Interfaces:**
- Consumes: `raster.render_page_image`, `pytesseract`, `Pillow`.
- Produces: `preprocess.apply(image, steps: tuple[str, ...])` returning a PIL image; `preprocess.autodeskew(image) -> tuple[image, float]`; `ocr.ocr_page(image, page_no: int, lang="eng", psm=3) -> tuple[list[dict], float]` returning blocks in the Task 4 shape plus mean confidence in `0.0–1.0`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ingest_ocr.py
import pytest

from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures


def test_scanned_pdf_is_classified_and_ocred(scanned_pdf, tmp_path):
    manifest = ingest(scanned_pdf, tmp_path / "dp", lang="eng")
    assert manifest["kind"] == "scanned"
    assert manifest["ocr"]["engine"] == "tesseract"
    assert manifest["ocr"]["lang"] == "eng"
    assert 0.0 < manifest["ocr"]["mean_conf"] <= 1.0


def test_ocr_recovers_the_known_text(scanned_pdf, tmp_path):
    ingest(scanned_pdf, tmp_path / "dp")
    text = DocPack.open(tmp_path / "dp").page_md(1)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in text


def test_low_confidence_pages_are_named_in_the_manifest(scanned_pdf, tmp_path):
    manifest = ingest(scanned_pdf, tmp_path / "dp")
    assert isinstance(manifest["ocr"]["low_conf_pages"], list)
    assert all(p["ocr_conf"] is not None for p in manifest["pages_index"])


def test_ocr_never_refuses_a_page_that_has_a_text_layer(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert manifest["ocr"] is None  # auto mode did not invoke tesseract


def test_force_ocr_runs_even_on_digital_pages(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp", ocr="force")
    assert manifest["ocr"] is not None


def test_never_ocr_fails_loudly_on_a_scan(scanned_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        ingest(scanned_pdf, tmp_path / "dp", ocr="never")
    assert caught.value.code == "NO_TEXT_LAYER"


def test_unavailable_language_is_reported_clearly(scanned_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        ingest(scanned_pdf, tmp_path / "dp", lang="fra")
    assert caught.value.code == "BAD_INPUT"
    assert "eng" in caught.value.hint
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_ingest_ocr.py -v`
Expected: FAIL, `DockitError: page 1 has no text layer and OCR is not wired up yet`

- [ ] **Step 3: Write `src/dockit/ingest/preprocess.py`**

```python
"""Image cleanup before OCR. Every step is opt-in except deskew."""

from ..errors import DockitError

STEPS = ("deskew", "denoise", "contrast", "grayscale")
DESKEW_MIN_DEGREES = 0.5


def autodeskew(image):
    """Rotate using tesseract's own orientation detection. Returns (image, degrees)."""
    import pytesseract

    try:
        osd = pytesseract.image_to_osd(image, output_type=pytesseract.Output.DICT)
        angle = float(osd.get("rotate", 0) or 0)
    except Exception:
        return image, 0.0
    if abs(angle) < DESKEW_MIN_DEGREES:
        return image, 0.0
    return image.rotate(-angle, expand=True, fillcolor="white"), angle


def apply(image, steps: tuple[str, ...]):
    from PIL import ImageFilter, ImageOps

    unknown = [s for s in steps if s and s not in STEPS]
    if unknown:
        raise DockitError("BAD_INPUT", f"unknown preprocess step(s): {unknown}",
                          hint=f"available: {', '.join(STEPS)}")
    for step in steps:
        if step == "deskew":
            image, _ = autodeskew(image)
        elif step == "denoise":
            image = image.filter(ImageFilter.MedianFilter(size=3))
        elif step == "grayscale":
            image = ImageOps.grayscale(image)
        elif step == "contrast":
            image = ImageOps.autocontrast(ImageOps.grayscale(image))
    return image
```

- [ ] **Step 4: Write `src/dockit/ingest/ocr.py`**

```python
"""tesseract invocation. Produces the same block shape as the text layer,
so every downstream stage is indifferent to how a page was read."""

import subprocess

from .. import backends
from ..errors import DockitError

LOW_CONFIDENCE = 0.80


def available_languages() -> list[str]:
    backends.require("tesseract")
    done = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                          text=True)
    return [line.strip() for line in done.stdout.splitlines()[1:] if line.strip()]


def check_language(lang: str) -> None:
    have = available_languages()
    missing = [part for part in lang.split("+") if part not in have]
    if missing:
        raise DockitError(
            "BAD_INPUT", f"tesseract has no data for: {', '.join(missing)}",
            hint=f"installed languages are {', '.join(have)}; "
                 f"add more with `sudo apt install tesseract-ocr-<lang>`")


def ocr_page(image, page_no: int, lang: str = "eng", psm: int = 3):
    """Return (blocks, mean_confidence). Confidence is 0.0-1.0."""
    backends.require("pytesseract", "tesseract")
    import pytesseract

    data = pytesseract.image_to_data(
        image, lang=lang, config=f"--psm {psm}",
        output_type=pytesseract.Output.DICT)

    scale = 72.0 / (image.info.get("dpi", (200, 200))[0] or 200)
    grouped: dict[tuple, list[dict]] = {}
    confidences: list[float] = []

    for index, text in enumerate(data["text"]):
        text = (text or "").strip()
        conf = float(data["conf"][index])
        if not text or conf < 0:
            continue
        confidences.append(conf / 100.0)
        key = (data["block_num"][index], data["par_num"][index])
        grouped.setdefault(key, []).append({
            "text": text,
            "line": data["line_num"][index],
            "x0": data["left"][index] * scale,
            "top": data["top"][index] * scale,
            "x1": (data["left"][index] + data["width"][index]) * scale,
            "bottom": (data["top"][index] + data["height"][index]) * scale,
            "h": data["height"][index] * scale,
        })

    sizes = [w["h"] for words in grouped.values() for w in words]
    body = sorted(sizes)[len(sizes) // 2] if sizes else 1.0

    blocks = []
    for order, (_, words) in enumerate(sorted(grouped.items())):
        lines: dict[int, list[dict]] = {}
        for word in words:
            lines.setdefault(word["line"], []).append(word)
        text = "\n".join(
            " ".join(w["text"] for w in sorted(group, key=lambda w: w["x0"]))
            for _, group in sorted(lines.items()))
        height = max(w["h"] for w in words)
        blocks.append({
            "id": f"p{page_no:04d}_b{order + 1:02d}",
            "page": page_no,
            "bbox": [round(min(w["x0"] for w in words), 2),
                     round(min(w["top"] for w in words), 2),
                     round(max(w["x1"] for w in words), 2),
                     round(max(w["bottom"] for w in words), 2)],
            "role": "heading" if height >= body * 1.15 else "body",
            "text": text,
            "font": {"name": "ocr", "size": round(height, 2)},
            "order": order,
        })

    mean = sum(confidences) / len(confidences) if confidences else 0.0
    return blocks, mean
```

- [ ] **Step 5: Replace the stub in `src/dockit/ingest/__init__.py`**

Import `ocr`, `preprocess`, `raster`. Before the page loop:

```python
    ocr_used, ocr_confs, low_conf_pages = False, [], []
    if ocr in ("auto", "force"):
        from .ocr import check_language
        check_language(lang)
```

Replace the `UNSUPPORTED` raise with:

```python
            use_ocr = ocr == "force" or (kind == "scanned" and ocr == "auto")
            if kind == "scanned" and ocr == "never":
                raise DockitError(
                    "NO_TEXT_LAYER", f"page {n} has no text layer",
                    hint="drop --ocr never, or pass --ocr force")
            if use_ocr:
                image = raster.render_page_image(src, n, dpi=300)
                image = preprocess.apply(image, preprocess_steps or ("deskew",))
                blocks, conf = ocr.ocr_page(image, n, lang=lang)
                ocr_used = True
                ocr_confs.append(conf)
                if conf < ocr.LOW_CONFIDENCE:
                    low_conf_pages.append(n)
                page_conf = round(conf, 3)
            else:
                blocks = textlayer.extract_blocks(page, n)
                page_conf = None
```

Rename the `preprocess` parameter to `preprocess_steps` in the signature so it does not shadow the module, set `"ocr_conf": page_conf` in the page-index entry, and build the manifest's `ocr` field:

```python
    ocr_meta = None
    if ocr_used:
        ocr_meta = {"engine": "tesseract", "lang": lang,
                    "mean_conf": round(sum(ocr_confs) / len(ocr_confs), 3),
                    "low_conf_pages": low_conf_pages}
```

Pass `ocr=ocr_meta` to `build_manifest`, and add a warning to the receipt when `low_conf_pages` is non-empty. Update `_cmd_ingest` in `cli.py` to pass `preprocess_steps=` instead of `preprocess=`.

- [ ] **Step 6: Run the test to verify it passes**

Run: `uv run pytest tests/test_ingest_ocr.py -v`
Expected: PASS, 7 tests. OCR of the rendered fixture should land above 0.85 mean confidence; if `test_ocr_recovers_the_known_text` fails, raise the render DPI to 400 before touching the assertion.

- [ ] **Step 7: Verify a scan end to end**

Run: `uv run python -c "from tests import fixtures as f; f.make_scanned(f.make_text_pdf('/tmp/t.pdf'), '/tmp/s.pdf')" && ./bin/dockit ingest /tmp/s.pdf -o /tmp/dps --lang eng`
Expected: a receipt with `"kind":"scanned"` and no document text on stdout.

---

### Task 8: Retrieval commands

**Files:**
- Create: `src/dockit/retrieve.py`
- Modify: `src/dockit/cli.py` (register `outline`, `grep`, `slice`, `table`)
- Modify: `docs/superpowers/specs/2026-08-31-pdf-document-skills-design.md` §4.2 (see Step 6)
- Test: `tests/test_retrieve.py`

**Interfaces:**
- Consumes: `DocPack`, `tokens.est_tokens`.
- Produces: `retrieve.outline(pack) -> list[dict]`; `retrieve.grep(pack, pattern, *, context=1, max_tokens=1500, ignore_case=True) -> dict`; `retrieve.slice_pages(pack, pages, *, max_tokens=1500) -> dict`; `retrieve.table(pack, table_id, *, fmt="md") -> str`.

These four commands are the **only** ones permitted to return document text, and always under `--max-tokens`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_retrieve.py
import json
import subprocess
import sys

import pytest

from dockit import retrieve
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures


@pytest.fixture
def pack(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    return DocPack.open(tmp_path / "dp")


def test_outline_returns_headings_only(pack):
    assert [e["text"] for e in retrieve.outline(pack)] == [
        fixtures.GROUND_TRUTH["text"]["heading"],
        fixtures.GROUND_TRUTH["text"]["page2_heading"]]


def test_grep_reports_pages_and_snippets(pack):
    result = retrieve.grep(pack, "Appendix")
    assert [hit["page"] for hit in result["hits"]] == [2]
    assert "Appendix A" in result["hits"][0]["snippet"]


def test_grep_respects_the_token_budget(pack):
    result = retrieve.grep(pack, "e", max_tokens=20)
    assert result["est_tokens"] <= 20
    assert result["truncated"] is True


def test_slice_returns_only_the_requested_pages(pack):
    result = retrieve.slice_pages(pack, [2])
    assert fixtures.GROUND_TRUTH["text"]["page2_heading"] in result["content"]
    assert fixtures.GROUND_TRUTH["text"]["heading"] not in result["content"]


def test_slice_truncates_at_the_budget(pack):
    result = retrieve.slice_pages(pack, [1, 2], max_tokens=10)
    assert result["est_tokens"] <= 10
    assert result["truncated"] is True


def test_table_renders_markdown(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    markdown = retrieve.table(DocPack.open(tmp_path / "dp"), "p0001_t01")
    assert markdown.splitlines()[0].startswith("| Region |")
    assert "| --- |" in markdown.splitlines()[1]


def test_missing_table_raises_not_found(pack):
    with pytest.raises(DockitError) as caught:
        retrieve.table(pack, "p0009_t99")
    assert caught.value.code == "NOT_FOUND"


def test_cli_retrieval_still_emits_one_json_line(pack):
    done = subprocess.run(
        [sys.executable, "-m", "dockit", "--max-tokens", "40",
         "slice", str(pack.root), "--pages", "1"],
        capture_output=True, text=True)
    assert done.returncode == 0
    assert done.stdout.count("\n") == 1
    payload = json.loads(done.stdout)
    assert payload["ok"] is True and "content" in payload
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_retrieve.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.retrieve'`

- [ ] **Step 3: Write `src/dockit/retrieve.py`**

```python
"""The four commands allowed to hand document text back to the agent.

Everything they return is bounded by max_tokens, and every result says
whether it was truncated so the agent knows to narrow its query.
"""

import re

from .errors import DockitError
from .tokens import est_tokens


def _budget(text: str, max_tokens: int) -> tuple[str, bool]:
    if est_tokens(text) <= max_tokens:
        return text, False
    return text[: max_tokens * 4].rstrip() + "\n…[truncated]", True


def outline(pack) -> list[dict]:
    return pack.manifest().get("toc", [])


def grep(pack, pattern: str, *, context: int = 1, max_tokens: int = 1500,
         ignore_case: bool = True) -> dict:
    try:
        regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise DockitError("BAD_INPUT", f"bad pattern {pattern!r}: {exc}",
                          hint="escape regex metacharacters, or quote the string")

    hits, used, truncated = [], 0, False
    for page in pack.manifest()["pages_index"]:
        lines = pack.page_md(page["n"]).splitlines()
        for index, line in enumerate(lines):
            if not regex.search(line):
                continue
            lo, hi = max(0, index - context), min(len(lines), index + context + 1)
            snippet = "\n".join(lines[lo:hi]).strip()
            cost = est_tokens(snippet)
            if used + cost > max_tokens:
                truncated = True
                break
            hits.append({"page": page["n"], "line": index + 1, "snippet": snippet})
            used += cost
        if truncated:
            break
    return {"pattern": pattern, "hits": hits, "est_tokens": used,
            "truncated": truncated}


def slice_pages(pack, pages, *, max_tokens: int = 1500) -> dict:
    parts = []
    for n in pages:
        parts.append(f"<!-- page {n} -->\n{pack.page_md(n)}")
    content, truncated = _budget("\n".join(parts), max_tokens)
    return {"pages": list(pages), "content": content,
            "est_tokens": est_tokens(content), "truncated": truncated}


def table(pack, table_id: str, *, fmt: str = "md") -> str:
    rows = pack.table_rows(table_id)
    if fmt == "csv":
        return "\n".join(",".join(cell for cell in row) for row in rows)
    if fmt != "md":
        raise DockitError("BAD_INPUT", f"unknown table format: {fmt}",
                          hint="use md or csv")
    header, body = rows[0], rows[1:]
    out = ["| " + " | ".join(header) + " |",
           "| " + " | ".join("---" for _ in header) + " |"]
    out += ["| " + " | ".join(row) + " |" for row in body]
    return "\n".join(out)
```

- [ ] **Step 4: Register the four commands in `src/dockit/cli.py`**

```python
def _cmd_outline(args) -> int:
    from . import retrieve
    from .docpack import DocPack

    entries = retrieve.outline(DocPack.open(args.docpack))
    receipt.emit("outline", stats={"entries": len(entries)},
                 content=entries, max_bytes=args.max_tokens * 4 + 512)
    return 0


def _cmd_grep(args) -> int:
    from . import retrieve
    from .docpack import DocPack

    result = retrieve.grep(DocPack.open(args.docpack), args.pattern,
                           context=args.context, max_tokens=args.max_tokens)
    receipt.emit("grep",
                 stats={"hits": len(result["hits"]),
                        "est_tokens": result["est_tokens"],
                        "truncated": result["truncated"]},
                 content=result["hits"],
                 next_="narrow the pattern" if result["truncated"] else None,
                 max_bytes=args.max_tokens * 4 + 512)
    return 0


def _cmd_slice(args) -> int:
    from . import retrieve
    from .docpack import DocPack
    from .ingest import parse_pages

    pack = DocPack.open(args.docpack)
    pages = parse_pages(args.pages, pack.page_count())
    result = retrieve.slice_pages(pack, pages, max_tokens=args.max_tokens)
    receipt.emit("slice",
                 stats={"pages": result["pages"],
                        "est_tokens": result["est_tokens"],
                        "truncated": result["truncated"]},
                 content=result["content"],
                 max_bytes=args.max_tokens * 4 + 512)
    return 0


def _cmd_table(args) -> int:
    from . import retrieve
    from .docpack import DocPack

    rendered = retrieve.table(DocPack.open(args.docpack), args.table_id,
                              fmt=args.format)
    receipt.emit("table", stats={"id": args.table_id},
                 content=rendered, max_bytes=args.max_tokens * 4 + 512)
    return 0
```

```python
    outline_parser = sub.add_parser("outline", help="table of contents only")
    outline_parser.add_argument("docpack")
    outline_parser.set_defaults(func=_cmd_outline)

    grep_parser = sub.add_parser("grep", help="find a pattern, return snippets")
    grep_parser.add_argument("docpack")
    grep_parser.add_argument("pattern")
    grep_parser.add_argument("--context", type=int, default=1)
    grep_parser.set_defaults(func=_cmd_grep)

    slice_parser = sub.add_parser("slice", help="return selected pages")
    slice_parser.add_argument("docpack")
    slice_parser.add_argument("--pages", required=True)
    slice_parser.set_defaults(func=_cmd_slice)

    table_parser = sub.add_parser("table", help="return one table")
    table_parser.add_argument("docpack")
    table_parser.add_argument("table_id")
    table_parser.add_argument("--format", choices=("md", "csv"), default="md")
    table_parser.set_defaults(func=_cmd_table)
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `uv run pytest tests/test_retrieve.py -v`
Expected: PASS, 8 tests.

- [ ] **Step 6: Correct the spec**

The spec's §4.2 opens "No command prints document text to stdout." That is now too absolute. Replace that sentence with:

> No command prints unbounded document text to stdout. The four retrieval
> commands (`outline`, `grep`, `slice`, `table`) return content in a `content`
> field bounded by `--max-tokens`, default 1500; every other command is
> text-free.

- [ ] **Step 7: Verify the suite**

Run: `uv run pytest -q`
Expected: PASS, 47 tests.

---

## Phase 3 — Field extraction (Tasks 9–11)

### Task 9: Schemas, strategies and coercion

**Files:**
- Create: `src/dockit/fields/__init__.py`, `src/dockit/fields/schema.py`, `src/dockit/fields/strategies.py`, `src/dockit/fields/coerce.py`
- Test: `tests/test_fields_strategies.py`

**Interfaces:**
- Consumes: `DocPack`, `errors.DockitError`.
- Produces: `schema.load(path) -> dict`; `schema.validate(data) -> None`; `strategies.Context(pack)` exposing `.blocks: list[dict]`, `.tables: list[dict]`, `.page_text(n) -> str`; `strategies.apply(spec: dict, ctx) -> tuple[str | list, float] | None` returning `(raw_value, confidence)`; `strategies.KINDS: frozenset[str]`; `coerce.to_type(raw, type_name: str) -> object`; `fields.resolve(pack, schema, *, threshold=0.6) -> dict`.

The result shape is `{"resolved": {name: {"value": ..., "confidence": float, "source": {"page": int, "bbox": list, "strategy": str}}}, "unresolved": [name], "slices": {}, "stats": {...}}`. Task 10 fills in `slices`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_fields_strategies.py
import pytest

from dockit import fields
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.fields import coerce, schema, strategies
from dockit.ingest import ingest
from tests import fixtures


@pytest.fixture
def invoice_pack(invoice_pdf, tmp_path):
    ingest(invoice_pdf, tmp_path / "dp")
    return DocPack.open(tmp_path / "dp")


def test_regex_strategy_pulls_the_invoice_number(invoice_pack):
    ctx = strategies.Context(invoice_pack)
    spec = {"regex": r"Invoice No:\s*([A-Z0-9\-]+)"}
    value, confidence = strategies.apply(spec, ctx)
    assert value == fixtures.GROUND_TRUTH["invoice"]["invoice_no"]
    assert confidence > 0.9


def test_anchor_strategy_reads_the_rest_of_its_own_block(invoice_pack):
    ctx = strategies.Context(invoice_pack)
    value, _ = strategies.apply({"anchor": "Vendor", "dir": "right"}, ctx)
    assert value == fixtures.GROUND_TRUTH["invoice"]["vendor"]


def test_table_with_header_returns_every_row(invoice_pack):
    ctx = strategies.Context(invoice_pack)
    value, _ = strategies.apply(
        {"table_with_header": ["Description", "Qty"]}, ctx)
    assert value[0] == ["Description", "Qty", "Amount"]
    assert ["Consulting", "5", "1000.00"] in value


def test_table_cell_finds_a_labelled_row(invoice_pack):
    ctx = strategies.Context(invoice_pack)
    value, _ = strategies.apply(
        {"table_cell": {"row_contains": "Support", "col": -1}}, ctx)
    assert value == "250.00"


def test_unknown_strategy_kind_is_rejected():
    with pytest.raises(DockitError) as caught:
        strategies.apply({"telepathy": "yes"}, None)
    assert caught.value.code == "BAD_INPUT"


def test_money_coercion_handles_both_separator_conventions():
    assert coerce.to_type("1,250.00", "money")["amount"] == 1250.0
    assert coerce.to_type("1.250,00", "money")["amount"] == 1250.0
    assert coerce.to_type("Rp 1.250.000", "money")["amount"] == 1250000.0
    assert coerce.to_type("$99", "money")["currency"] == "$"


def test_date_coercion_normalises_to_iso():
    assert coerce.to_type("2026-04-12", "date") == "2026-04-12"
    assert coerce.to_type("12/04/2026", "date") == "2026-04-12"
    assert coerce.to_type("12 April 2026", "date") == "2026-04-12"


def test_schema_validation_rejects_an_unknown_type(tmp_path):
    bad = {"name": "x", "fields": {"a": {"type": "wizard", "strategies": []}}}
    with pytest.raises(DockitError) as caught:
        schema.validate(bad)
    assert caught.value.code == "BAD_INPUT"


def test_resolve_reports_resolved_and_unresolved(invoice_pack):
    spec = {"name": "t", "fields": {
        "invoice_no": {"type": "string",
                       "strategies": [{"regex": r"Invoice No:\s*([A-Z0-9\-]+)"}]},
        "nonexistent": {"type": "string",
                        "strategies": [{"regex": r"Wombat:\s*(\w+)"}]}}}
    result = fields.resolve(invoice_pack, spec)
    assert result["resolved"]["invoice_no"]["value"] == \
        fixtures.GROUND_TRUTH["invoice"]["invoice_no"]
    assert result["resolved"]["invoice_no"]["source"]["page"] == 1
    assert result["unresolved"] == ["nonexistent"]
    assert result["stats"]["resolved"] == 1
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_fields_strategies.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.fields'`

- [ ] **Step 3: Write `src/dockit/fields/coerce.py`**

```python
"""Turn a matched string into a typed value."""

import re

from ..errors import DockitError

TYPES = ("string", "int", "money", "date", "table")
_CURRENCY = re.compile(r"[^\d.,\-]+")


def _amount(raw: str) -> float:
    cleaned = _CURRENCY.sub("", raw).strip()
    if not cleaned:
        raise DockitError("BAD_INPUT", f"no number in {raw!r}")
    last_dot, last_comma = cleaned.rfind("."), cleaned.rfind(",")
    if last_dot > last_comma:
        cleaned = cleaned.replace(",", "")
    elif last_comma > last_dot:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    else:
        cleaned = cleaned.replace(",", "").replace(".", "")
    return float(cleaned)


def to_type(raw, type_name: str):
    if type_name not in TYPES:
        raise DockitError("BAD_INPUT", f"unknown field type: {type_name}",
                          hint=f"use one of {', '.join(TYPES)}")
    if type_name == "table":
        return raw
    text = raw if isinstance(raw, str) else str(raw)
    if type_name == "string":
        return text.strip()
    if type_name == "int":
        digits = re.sub(r"[^\d\-]", "", text)
        if not digits:
            raise DockitError("BAD_INPUT", f"no integer in {text!r}")
        return int(digits)
    if type_name == "money":
        symbol = _CURRENCY.sub("", "") or None
        match = re.search(r"(Rp|IDR|USD|EUR|GBP|[$€£])", text)
        return {"amount": _amount(text),
                "currency": match.group(1) if match else symbol,
                "raw": text.strip()}
    from dateutil import parser as date_parser

    try:
        parsed = date_parser.parse(text.strip(), dayfirst=True, fuzzy=True)
    except Exception as exc:
        raise DockitError("BAD_INPUT", f"unparseable date {text!r}: {exc}",
                          hint="add a stricter regex to the strategy")
    return parsed.date().isoformat()
```

- [ ] **Step 4: Write `src/dockit/fields/strategies.py`**

```python
"""The six ways a field can be located without a model."""

import re

from ..errors import DockitError

KINDS = frozenset({"regex", "anchor", "table_cell", "table_with_header",
                   "bbox", "page_label"})

CONFIDENCE = {"regex": 0.97, "anchor_same_block": 0.92, "anchor_neighbour": 0.82,
              "table_cell": 0.9, "table_with_header": 0.9, "bbox": 0.75,
              "page_label": 0.7}
_ROW_OVERLAP = 4.0  # points of vertical overlap that count as the same line


class Context:
    """Everything the strategies may look at: blocks and tables, nothing else."""

    def __init__(self, pack):
        self.pack = pack
        manifest = pack.manifest()
        self.blocks = [b for page in manifest["pages_index"]
                       for b in pack.page_blocks(page["n"])]
        self.tables = manifest.get("tables", [])
        self._pages = {p["n"]: None for p in manifest["pages_index"]}

    def page_text(self, n: int) -> str:
        if self._pages.get(n) is None:
            self._pages[n] = self.pack.page_md(n)
        return self._pages[n]

    def all_text(self) -> str:
        return "\n".join(self.page_text(n) for n in sorted(self._pages))

    def block_for_offset(self, needle: str):
        for block in self.blocks:
            if needle in block["text"]:
                return block
        return None


def _pages_in_scope(ctx, page_hint):
    numbers = sorted(ctx._pages)
    if page_hint in (None, "any"):
        return numbers
    if page_hint == "last":
        return numbers[-1:]
    if page_hint == "first":
        return numbers[:1]
    return [int(page_hint)]


def _regex(spec, ctx):
    pattern = re.compile(spec["regex"], re.MULTILINE)
    for n in _pages_in_scope(ctx, spec.get("page")):
        match = pattern.search(ctx.page_text(n))
        if match:
            value = match.group(1) if match.groups() else match.group(0)
            return value.strip(), CONFIDENCE["regex"], n
    return None


def _anchor(spec, ctx):
    label = spec["anchor"]
    direction = spec.get("dir", "right")
    scope = set(_pages_in_scope(ctx, spec.get("page")))
    lowered = label.lower()

    for block in ctx.blocks:
        if block["page"] not in scope or lowered not in block["text"].lower():
            continue
        for line in block["text"].splitlines():
            if lowered not in line.lower():
                continue
            tail = line[line.lower().index(lowered) + len(label):]
            tail = tail.lstrip(" :\t-")
            if tail and direction == "right":
                return tail.strip(), CONFIDENCE["anchor_same_block"], block["page"]
        neighbour = _neighbour(block, direction, ctx)
        if neighbour:
            return (neighbour["text"].strip(),
                    CONFIDENCE["anchor_neighbour"], block["page"])
    return None


def _neighbour(anchor_block, direction, ctx):
    x0, top, x1, bottom = anchor_block["bbox"]
    same_page = [b for b in ctx.blocks
                 if b["page"] == anchor_block["page"] and b is not anchor_block]
    if direction == "right":
        candidates = [b for b in same_page
                      if b["bbox"][0] >= x1 - 1
                      and b["bbox"][1] < bottom - _ROW_OVERLAP
                      and b["bbox"][3] > top + _ROW_OVERLAP]
        return min(candidates, key=lambda b: b["bbox"][0], default=None)
    if direction == "below":
        candidates = [b for b in same_page if b["bbox"][1] >= bottom - 1]
        return min(candidates, key=lambda b: b["bbox"][1], default=None)
    if direction == "left":
        candidates = [b for b in same_page if b["bbox"][2] <= x0 + 1]
        return max(candidates, key=lambda b: b["bbox"][2], default=None)
    candidates = [b for b in same_page if b["bbox"][3] <= top + 1]
    return max(candidates, key=lambda b: b["bbox"][3], default=None)


def _table_with_header(spec, ctx):
    wanted = [h.lower() for h in spec["table_with_header"]]
    for entry in ctx.tables:
        header = [h.lower() for h in entry["header"]]
        if all(w in header for w in wanted):
            rows = ctx.pack.table_rows(entry["id"])
            return rows, CONFIDENCE["table_with_header"], entry["page"]
    return None


def _table_cell(spec, ctx):
    rule = spec["table_cell"]
    needle = rule.get("row_contains", "").lower()
    column = rule.get("col", -1)
    for entry in ctx.tables:
        for row in ctx.pack.table_rows(entry["id"]):
            if any(needle in cell.lower() for cell in row):
                try:
                    return row[column].strip(), CONFIDENCE["table_cell"], entry["page"]
                except IndexError:
                    continue
    return None


def _bbox(spec, ctx):
    x0, top, x1, bottom = spec["bbox"]
    page = int(spec.get("page", 1))
    inside = [b for b in ctx.blocks
              if b["page"] == page
              and b["bbox"][0] >= x0 - 2 and b["bbox"][1] >= top - 2
              and b["bbox"][2] <= x1 + 2 and b["bbox"][3] <= bottom + 2]
    if not inside:
        return None
    text = " ".join(b["text"] for b in sorted(inside, key=lambda b: b["order"]))
    return text.strip(), CONFIDENCE["bbox"], page


def _page_label(spec, ctx):
    label = spec["page_label"].lower()
    for entry in ctx.pack.manifest().get("toc", []):
        if label in entry["text"].lower():
            return entry["text"], CONFIDENCE["page_label"], entry["page"]
    return None


_DISPATCH = {"regex": _regex, "anchor": _anchor, "table_cell": _table_cell,
             "table_with_header": _table_with_header, "bbox": _bbox,
             "page_label": _page_label}


def apply(spec: dict, ctx):
    """Return (value, confidence, page) or None. Raises on an unknown kind."""
    kind = next((k for k in spec if k in KINDS), None)
    if kind is None:
        raise DockitError("BAD_INPUT", f"no known strategy in {sorted(spec)}",
                          hint=f"use one of {', '.join(sorted(KINDS))}")
    return _DISPATCH[kind](spec, ctx)
```

Note the return arity: `apply` returns a 3-tuple `(value, confidence, page)`. The tests unpack two values in the simple cases by writing `value, confidence = strategies.apply(...)[:2]`; adjust the test file's unpacking to slice, since `apply` always returns three elements.

- [ ] **Step 5: Write `src/dockit/fields/schema.py`**

```python
"""Load and validate a field schema."""

import json
from pathlib import Path

from ..errors import DockitError
from .coerce import TYPES
from .strategies import KINDS


def validate(data: dict) -> None:
    if not isinstance(data, dict) or "fields" not in data:
        raise DockitError("BAD_INPUT", "schema must be an object with a 'fields' key",
                          hint="see schemas/generic.json for a template")
    for name, spec in data["fields"].items():
        if spec.get("type") not in TYPES:
            raise DockitError(
                "BAD_INPUT", f"field {name!r} has type {spec.get('type')!r}",
                hint=f"use one of {', '.join(TYPES)}")
        if not spec.get("strategies"):
            raise DockitError("BAD_INPUT", f"field {name!r} has no strategies",
                              hint=f"add at least one of {', '.join(sorted(KINDS))}")
        for strategy in spec["strategies"]:
            if not any(k in strategy for k in KINDS):
                raise DockitError(
                    "BAD_INPUT",
                    f"field {name!r} has a strategy with no known kind: {sorted(strategy)}",
                    hint=f"use one of {', '.join(sorted(KINDS))}")


def load(path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise DockitError("NOT_FOUND", f"no schema at {path}",
                          hint="list bundled schemas with `ls schemas/`")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DockitError("BAD_INPUT", f"{path.name} is not valid JSON: {exc}")
    validate(data)
    return data
```

- [ ] **Step 6: Write `src/dockit/fields/__init__.py`**

```python
"""Resolve a schema against a docpack, deterministically where possible."""

from ..errors import DockitError
from . import coerce, strategies
from .schema import validate

DEFAULT_THRESHOLD = 0.6


def resolve(pack, schema: dict, *, threshold: float = DEFAULT_THRESHOLD) -> dict:
    validate(schema)
    ctx = strategies.Context(pack)
    resolved, unresolved = {}, []

    for name, spec in schema["fields"].items():
        hit = None
        for strategy in spec["strategies"]:
            outcome = strategies.apply(strategy, ctx)
            if outcome is None:
                continue
            raw, confidence, page = outcome
            if confidence < threshold:
                continue
            try:
                value = coerce.to_type(raw, spec["type"])
            except DockitError:
                continue
            kind = next(k for k in strategy if k in strategies.KINDS)
            hit = {"value": value, "confidence": round(confidence, 3),
                   "source": {"page": page, "strategy": kind,
                              "bbox": strategy.get("bbox")}}
            break
        if hit:
            resolved[name] = hit
        else:
            unresolved.append(name)

    return {"resolved": resolved, "unresolved": unresolved, "slices": {},
            "stats": {"resolved": len(resolved), "unresolved": len(unresolved),
                      "est_tokens_to_finish": 0}}
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `uv run pytest tests/test_fields_strategies.py -v`
Expected: PASS, 9 tests.

- [ ] **Step 8: Verify the suite**

Run: `uv run pytest -q`
Expected: PASS, 56 tests.

---

### Task 10: Slices for unresolved fields, and `--learn`

**Files:**
- Create: `src/dockit/fields/slices.py`, `src/dockit/fields/learn.py`
- Modify: `src/dockit/fields/__init__.py` (write slices, cost the remainder)
- Modify: `src/dockit/cli.py` (register `fields`)
- Test: `tests/test_fields_slices.py`

**Interfaces:**
- Consumes: `DocPack.write_slice`, `tokens.est_tokens`.
- Produces: `slices.write_slices(pack, schema, unresolved, ctx, *, max_tokens_each=250) -> dict[str, str]`; `learn.record(schema_path, field: str, strategy: dict, *, sample: str) -> dict`.

This is the escalation path: the model never sees the document, only the slices for fields deterministic rules could not reach.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_fields_slices.py
import json

import pytest

from dockit import fields
from dockit.docpack import DocPack
from dockit.fields import learn
from dockit.ingest import ingest
from dockit.tokens import est_tokens


@pytest.fixture
def invoice_pack(invoice_pdf, tmp_path):
    ingest(invoice_pdf, tmp_path / "dp")
    return DocPack.open(tmp_path / "dp")


SCHEMA = {"name": "t", "fields": {
    "invoice_no": {"type": "string",
                   "strategies": [{"regex": r"Invoice No:\s*([A-Z0-9\-]+)"}]},
    "vendor_tax_id": {"type": "string",
                      "strategies": [{"regex": r"NPWP:\s*([\d.\-]+)"}]}}}


def test_unresolved_fields_get_a_slice_file(invoice_pack):
    result = fields.resolve(invoice_pack, SCHEMA)
    assert result["unresolved"] == ["vendor_tax_id"]
    path = result["slices"]["vendor_tax_id"]
    assert (invoice_pack.root / "slices" / "vendor_tax_id.md").exists()
    assert path.endswith("slices/vendor_tax_id.md")


def test_slices_are_small_enough_to_be_worth_it(invoice_pack):
    result = fields.resolve(invoice_pack, SCHEMA)
    text = (invoice_pack.root / "slices" / "vendor_tax_id.md").read_text()
    assert est_tokens(text) <= 250
    full = invoice_pack.manifest()["totals"]["est_tokens_full"]
    assert result["stats"]["est_tokens_to_finish"] < full


def test_resolved_fields_get_no_slice(invoice_pack):
    result = fields.resolve(invoice_pack, SCHEMA)
    assert "invoice_no" not in result["slices"]


def test_learn_appends_a_strategy_with_provenance(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps(SCHEMA))
    learn.record(path, "vendor_tax_id",
                 {"anchor": "Tax ID", "dir": "right"}, sample="invoice.pdf")
    updated = json.loads(path.read_text())
    strategies = updated["fields"]["vendor_tax_id"]["strategies"]
    assert len(strategies) == 2
    assert strategies[0] == {"regex": r"NPWP:\s*([\d.\-]+)"}   # hand-written wins
    assert strategies[1]["anchor"] == "Tax ID"
    assert strategies[1]["_learned_from"] == "invoice.pdf"


def test_learn_refuses_an_unknown_field(tmp_path):
    from dockit.errors import DockitError

    path = tmp_path / "s.json"
    path.write_text(json.dumps(SCHEMA))
    with pytest.raises(DockitError) as caught:
        learn.record(path, "not_a_field", {"regex": "x"}, sample="a.pdf")
    assert caught.value.code == "BAD_INPUT"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_fields_slices.py -v`
Expected: FAIL, `KeyError: 'vendor_tax_id'` on the empty `slices` map.

- [ ] **Step 3: Write `src/dockit/fields/slices.py`**

```python
"""Minimal excerpts for the fields deterministic rules could not reach.

A slice is the smallest region plausibly containing the field: blocks near
any anchor the strategy mentions, or the highest-signal page otherwise.
"""

import re

from ..tokens import est_tokens

DEFAULT_MAX_TOKENS = 250


def _hints(spec: dict) -> list[str]:
    """Words worth searching for, drawn from the field's own strategies."""
    words: list[str] = []
    for strategy in spec.get("strategies", []):
        if "anchor" in strategy:
            words.append(strategy["anchor"])
        if "regex" in strategy:
            words += re.findall(r"[A-Za-z]{3,}", strategy["regex"])
        if "table_cell" in strategy:
            words.append(strategy["table_cell"].get("row_contains", ""))
    return [w for w in dict.fromkeys(words) if w]


def _score(text: str, hints: list[str], name: str) -> int:
    lowered = text.lower()
    score = sum(3 for hint in hints if hint.lower() in lowered)
    score += sum(1 for part in name.split("_") if part and part in lowered)
    return score


def write_slices(pack, schema: dict, unresolved: list[str], ctx, *,
                 max_tokens_each: int = DEFAULT_MAX_TOKENS) -> dict[str, str]:
    written: dict[str, str] = {}
    for name in unresolved:
        spec = schema["fields"][name]
        hints = _hints(spec)
        ranked = sorted(ctx.blocks,
                        key=lambda b: _score(b["text"], hints, name),
                        reverse=True)
        chosen, used = [], 0
        for block in ranked:
            cost = est_tokens(block["text"])
            if used + cost > max_tokens_each:
                continue
            chosen.append(block)
            used += cost
            if used >= max_tokens_each * 0.8:
                break
        if not chosen and ranked:
            chosen = ranked[:1]
        body = "\n\n".join(
            f"<!-- page {b['page']} block {b['id']} -->\n{b['text']}"
            for b in sorted(chosen, key=lambda b: (b["page"], b["order"])))
        header = (f"# slice for field: {name}\n"
                  f"type: {spec['type']}\n"
                  f"hints tried: {', '.join(hints) or 'none'}\n\n")
        pack.write_slice(name, header + body + "\n")
        written[name] = f"{pack.root}/slices/{name}.md"
    return written
```

- [ ] **Step 4: Write `src/dockit/fields/learn.py`**

```python
"""Write a working strategy back into the schema.

Learned strategies are appended, never inserted ahead of a hand-written one,
and they carry the sample they came from so a bad generalisation is traceable.
"""

import json
from pathlib import Path

from ..errors import DockitError
from .schema import validate
from .strategies import KINDS


def record(schema_path, field: str, strategy: dict, *, sample: str) -> dict:
    path = Path(schema_path)
    if not path.is_file():
        raise DockitError("NOT_FOUND", f"no schema at {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if field not in data.get("fields", {}):
        raise DockitError("BAD_INPUT", f"schema has no field {field!r}",
                          hint=f"fields are: {', '.join(sorted(data.get('fields', {})))}")
    if not any(k in strategy for k in KINDS):
        raise DockitError("BAD_INPUT", f"not a strategy: {sorted(strategy)}",
                          hint=f"use one of {', '.join(sorted(KINDS))}")

    entry = dict(strategy)
    entry["_learned_from"] = sample
    data["fields"][field]["strategies"].append(entry)
    validate(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return data
```

- [ ] **Step 5: Wire slices into `src/dockit/fields/__init__.py`**

Import `slices`, then replace the return statement:

```python
    from ..tokens import est_tokens

    written = slices.write_slices(pack, schema, unresolved, ctx)
    cost = sum(est_tokens((pack.root / "slices" / f"{name}.md").read_text(
        encoding="utf-8")) for name in unresolved)
    return {"resolved": resolved, "unresolved": unresolved, "slices": written,
            "stats": {"resolved": len(resolved), "unresolved": len(unresolved),
                      "est_tokens_to_finish": cost}}
```

- [ ] **Step 6: Register `fields` in `src/dockit/cli.py`**

```python
def _cmd_fields(args) -> int:
    import json as _json

    from . import fields as field_module
    from .docpack import DocPack
    from .fields.schema import load as load_schema

    pack = DocPack.open(args.docpack)
    result = field_module.resolve(pack, load_schema(args.schema),
                                  threshold=args.threshold)
    out = args.out or str(pack.root / "fields.json")
    with open(out, "w", encoding="utf-8") as handle:
        _json.dump(result, handle, ensure_ascii=False, indent=1)
    receipt.emit("fields", out=[out], stats=result["stats"],
                 warnings=[f"unresolved: {name}" for name in result["unresolved"]],
                 next_=("read the slices named in fields.json"
                        if result["unresolved"] else "all fields resolved"))
    return 0
```

```python
    fields_parser = sub.add_parser("fields", help="resolve a schema against a docpack")
    fields_parser.add_argument("docpack")
    fields_parser.add_argument("--schema", required=True)
    fields_parser.add_argument("-o", "--out", default=None)
    fields_parser.add_argument("--threshold", type=float, default=0.6)
    fields_parser.set_defaults(func=_cmd_fields)
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `uv run pytest tests/test_fields_slices.py -v`
Expected: PASS, 5 tests.

- [ ] **Step 8: Verify the token claim holds**

Run: `uv run pytest tests/test_fields_slices.py::test_slices_are_small_enough_to_be_worth_it -v`
Expected: PASS. This test is the design's central claim in executable form — if it fails, lower `DEFAULT_MAX_TOKENS`, do not relax the assertion.

---

### Task 11: Bundled schemas and `schema new`

**Files:**
- Create: `schemas/invoice.json`, `schemas/receipt.json`, `schemas/id-card.json`, `schemas/generic.json`
- Create: `src/dockit/fields/scaffold.py`
- Modify: `src/dockit/cli.py` (register `schema new` and `fields --learn`)
- Test: `tests/test_schemas.py`

**Interfaces:**
- Consumes: `schema.validate`, `strategies.Context`.
- Produces: `scaffold.from_docpack(pack, *, name="draft") -> dict`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_schemas.py
from pathlib import Path

import pytest

from dockit import fields
from dockit.docpack import DocPack
from dockit.fields import scaffold
from dockit.fields.schema import load, validate
from dockit.ingest import ingest
from tests import fixtures

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


@pytest.mark.parametrize("name", ["invoice", "receipt", "id-card", "generic"])
def test_every_bundled_schema_is_valid(name):
    validate(load(SCHEMA_DIR / f"{name}.json"))


def test_invoice_schema_resolves_the_invoice_fixture(invoice_pdf, tmp_path):
    ingest(invoice_pdf, tmp_path / "dp")
    result = fields.resolve(DocPack.open(tmp_path / "dp"),
                            load(SCHEMA_DIR / "invoice.json"))
    truth = fixtures.GROUND_TRUTH["invoice"]
    assert result["resolved"]["invoice_no"]["value"] == truth["invoice_no"]
    assert result["resolved"]["invoice_date"]["value"] == truth["invoice_date"]
    assert result["resolved"]["total"]["value"]["amount"] == 1250.0
    assert result["resolved"]["vendor"]["value"] == truth["vendor"]
    assert ["Consulting", "5", "1000.00"] in result["resolved"]["line_items"]["value"]


def test_invoice_schema_needs_no_model_help(invoice_pdf, tmp_path):
    ingest(invoice_pdf, tmp_path / "dp")
    result = fields.resolve(DocPack.open(tmp_path / "dp"),
                            load(SCHEMA_DIR / "invoice.json"))
    assert result["unresolved"] == []
    assert result["stats"]["est_tokens_to_finish"] == 0


def test_scaffold_proposes_fields_from_a_sample(invoice_pdf, tmp_path):
    ingest(invoice_pdf, tmp_path / "dp")
    draft = scaffold.from_docpack(DocPack.open(tmp_path / "dp"))
    validate(draft)
    assert any("invoice" in name for name in draft["fields"])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_schemas.py -v`
Expected: FAIL, `DockitError: no schema at .../schemas/invoice.json`

- [ ] **Step 3: Write `schemas/invoice.json`**

```json
{
  "name": "invoice",
  "description": "Commercial invoice: number, date, vendor, total, line items.",
  "fields": {
    "invoice_no": {
      "type": "string",
      "strategies": [
        {"regex": "(?:Invoice|Faktur)\\s*(?:No\\.?|Number|#)\\s*[:\\-]?\\s*([A-Z0-9][A-Z0-9\\-/]*)"},
        {"anchor": "Invoice No", "dir": "right"}
      ]
    },
    "invoice_date": {
      "type": "date",
      "strategies": [
        {"regex": "(?:Date|Tanggal)\\s*[:\\-]?\\s*([0-9]{1,4}[-/ ][A-Za-z0-9]{1,9}[-/ ][0-9]{2,4})"},
        {"anchor": "Date", "dir": "right"}
      ]
    },
    "vendor": {
      "type": "string",
      "strategies": [
        {"regex": "(?:Vendor|Supplier|Penjual)\\s*[:\\-]?\\s*(.+)"},
        {"anchor": "Vendor", "dir": "right"}
      ]
    },
    "total": {
      "type": "money",
      "strategies": [
        {"regex": "(?:Total|Jumlah|Grand Total)\\s*[:\\-]?\\s*([A-Z$€£]*\\s*[\\d.,]+)"},
        {"anchor": "Total", "dir": "right", "page": "last"},
        {"table_cell": {"row_contains": "Total", "col": -1}}
      ]
    },
    "line_items": {
      "type": "table",
      "strategies": [
        {"table_with_header": ["Description", "Qty"]},
        {"table_with_header": ["Deskripsi", "Jumlah"]}
      ]
    }
  }
}
```

- [ ] **Step 4: Write the other three schemas**

`schemas/receipt.json`:

```json
{
  "name": "receipt",
  "description": "Retail receipt: merchant, date, total, tax, payment method.",
  "fields": {
    "merchant": {"type": "string", "strategies": [
      {"regex": "^([A-Z][A-Za-z0-9 .,&'\\-]{2,40})$", "page": "first"},
      {"anchor": "Merchant", "dir": "right"}]},
    "purchase_date": {"type": "date", "strategies": [
      {"regex": "(?:Date|Tanggal|Tgl)\\s*[:\\-]?\\s*([0-9]{1,4}[-/ ][A-Za-z0-9]{1,9}[-/ ][0-9]{2,4})"}]},
    "total": {"type": "money", "strategies": [
      {"regex": "(?:TOTAL|Total|Jumlah)\\s*[:\\-]?\\s*([A-Z$€£]*\\s*[\\d.,]+)"},
      {"table_cell": {"row_contains": "Total", "col": -1}}]},
    "tax": {"type": "money", "strategies": [
      {"regex": "(?:Tax|VAT|PPN|PPh)\\s*[:\\-]?\\s*([A-Z$€£]*\\s*[\\d.,]+)"}]},
    "payment_method": {"type": "string", "strategies": [
      {"regex": "(?:Payment|Paid by|Pembayaran)\\s*[:\\-]?\\s*(\\w[\\w ]{0,20})"}]}
  }
}
```

`schemas/id-card.json`:

```json
{
  "name": "id-card",
  "description": "Identity card: id number, full name, date of birth, address, expiry.",
  "fields": {
    "id_number": {"type": "string", "strategies": [
      {"regex": "(?:NIK|ID(?: No)?|Number)\\s*[:\\-]?\\s*([0-9][0-9 \\-]{6,24})"},
      {"anchor": "NIK", "dir": "right"}]},
    "full_name": {"type": "string", "strategies": [
      {"regex": "(?:Name|Nama)\\s*[:\\-]?\\s*([A-Z][A-Za-z .'\\-]{2,60})"},
      {"anchor": "Nama", "dir": "right"}]},
    "date_of_birth": {"type": "date", "strategies": [
      {"regex": "(?:DOB|Date of Birth|Tanggal Lahir|Lahir)\\s*[:\\-]?\\s*([0-9]{1,4}[-/ ][A-Za-z0-9]{1,9}[-/ ][0-9]{2,4})"}]},
    "address": {"type": "string", "strategies": [
      {"anchor": "Alamat", "dir": "right"},
      {"anchor": "Address", "dir": "below"}]},
    "expires": {"type": "date", "strategies": [
      {"regex": "(?:Expiry|Expires|Berlaku Hingga)\\s*[:\\-]?\\s*([0-9]{1,4}[-/ ][A-Za-z0-9]{1,9}[-/ ][0-9]{2,4})"}]}
  }
}
```

`schemas/generic.json`:

```json
{
  "name": "generic",
  "description": "Starting point for a new document type. Copy, rename, and edit.",
  "fields": {
    "title": {"type": "string", "strategies": [
      {"page_label": ""},
      {"regex": "^#+\\s*(.+)$", "page": "first"}]},
    "document_date": {"type": "date", "strategies": [
      {"regex": "(?:Date|Tanggal)\\s*[:\\-]?\\s*([0-9]{1,4}[-/ ][A-Za-z0-9]{1,9}[-/ ][0-9]{2,4})"}]},
    "reference": {"type": "string", "strategies": [
      {"regex": "(?:Ref|Reference|No)\\.?\\s*[:\\-]?\\s*([A-Z0-9][A-Z0-9\\-/]*)"}]}
  }
}
```

- [ ] **Step 5: Write `src/dockit/fields/scaffold.py`**

```python
"""Propose a schema from a sample docpack.

Output is a starting point for a human, not a finished schema: every label
that looks like `Something: value` becomes a candidate field.
"""

import re

from .strategies import Context

_LABEL = re.compile(r"^\s*([A-Za-z][A-Za-z /]{2,30}?)\s*[:\-]\s*(\S.*)$")
_DATEISH = re.compile(r"\d{1,4}[-/ ][A-Za-z0-9]{1,9}[-/ ]\d{2,4}")
_MONEYISH = re.compile(r"[A-Z$€£]{0,3}\s*\d[\d.,]*\d")


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_")


def _guess_type(value: str) -> str:
    if _DATEISH.search(value):
        return "date"
    if _MONEYISH.fullmatch(value.strip()):
        return "money"
    return "string"


def from_docpack(pack, *, name: str = "draft") -> dict:
    ctx = Context(pack)
    fields: dict[str, dict] = {}

    for block in ctx.blocks:
        for line in block["text"].splitlines():
            match = _LABEL.match(line)
            if not match:
                continue
            label, value = match.group(1), match.group(2)
            key = _slug(label)
            if not key or key in fields:
                continue
            fields[key] = {
                "type": _guess_type(value),
                "strategies": [
                    {"regex": rf"{re.escape(label)}\s*[:\-]?\s*(.+)"},
                    {"anchor": label, "dir": "right"},
                ],
            }

    for entry in ctx.tables:
        key = _slug("_".join(entry["header"][:2]) or "table")
        fields.setdefault(key, {
            "type": "table",
            "strategies": [{"table_with_header": entry["header"][:2]}],
        })

    if not fields:
        fields["title"] = {"type": "string",
                           "strategies": [{"regex": r"^#+\s*(.+)$", "page": "first"}]}
    return {"name": name, "description": f"scaffolded from {pack.manifest()['source']}",
            "fields": fields}
```

- [ ] **Step 6: Register `schema new` and `fields --learn` in `src/dockit/cli.py`**

```python
def _cmd_schema_new(args) -> int:
    import json as _json

    from .docpack import DocPack
    from .fields.scaffold import from_docpack

    draft = from_docpack(DocPack.open(args.from_docpack), name=args.name)
    with open(args.out, "w", encoding="utf-8") as handle:
        _json.dump(draft, handle, ensure_ascii=False, indent=2)
    receipt.emit("schema-new", out=[args.out],
                 stats={"fields": len(draft["fields"])},
                 next_="review and tighten the regexes before relying on it")
    return 0


def _cmd_fields_learn(args) -> int:
    import json as _json

    from .fields.learn import record

    record(args.schema, args.field, _json.loads(args.strategy),
           sample=args.sample)
    receipt.emit("fields-learn", out=[args.schema],
                 stats={"field": args.field},
                 next_="rerun `dockit fields` to confirm it resolves")
    return 0
```

```python
    schema_parser = sub.add_parser("schema-new", help="scaffold a schema from a sample")
    schema_parser.add_argument("from_docpack")
    schema_parser.add_argument("-o", "--out", required=True)
    schema_parser.add_argument("--name", default="draft")
    schema_parser.set_defaults(func=_cmd_schema_new)

    learn_parser = sub.add_parser("fields-learn", help="append a working strategy")
    learn_parser.add_argument("--schema", required=True)
    learn_parser.add_argument("--field", required=True)
    learn_parser.add_argument("--strategy", required=True,
                              help='JSON, e.g. \'{"anchor":"Tax ID","dir":"right"}\'')
    learn_parser.add_argument("--sample", required=True)
    learn_parser.set_defaults(func=_cmd_fields_learn)
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `uv run pytest tests/test_schemas.py -v`
Expected: PASS, 7 tests. `test_invoice_schema_needs_no_model_help` is the success criterion "zero model calls after the first document" made executable; if it fails, fix the invoice schema's strategies rather than the test.

- [ ] **Step 8: Verify the suite**

Run: `uv run pytest -q`
Expected: PASS, 68 tests.

---

## Phase 4 — Conversion (Tasks 12–13)

### Task 12: Word and HTML output

**Files:**
- Create: `src/dockit/convert/__init__.py`, `src/dockit/convert/docx.py`, `src/dockit/convert/html.py`
- Modify: `src/dockit/cli.py` (register `convert`)
- Test: `tests/test_convert_docx_html.py`

**Interfaces:**
- Consumes: `DocPack`, `python-docx`.
- Produces: `convert.to_docx(pack, out) -> Path`; `convert.to_html(pack, out, *, embed_images=False) -> Path`; `convert.run(pack, target: str, out, **options) -> Path` dispatching on `target` in `("docx", "html", "json", "pdf-searchable")`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_convert_docx_html.py
import pytest
from docx import Document

from dockit import convert
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures


@pytest.fixture
def table_pack(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    return DocPack.open(tmp_path / "dp")


def test_docx_opens_and_keeps_headings(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    out = convert.to_docx(DocPack.open(tmp_path / "dp"), tmp_path / "o.docx")
    document = Document(str(out))
    headings = [p.text for p in document.paragraphs
                if p.style.name.startswith("Heading")]
    assert fixtures.GROUND_TRUTH["text"]["heading"] in headings


def test_docx_tables_are_real_word_tables(table_pack, tmp_path):
    out = convert.to_docx(table_pack, tmp_path / "o.docx")
    document = Document(str(out))
    assert len(document.tables) == 1
    header = [cell.text for cell in document.tables[0].rows[0].cells]
    assert header == fixtures.GROUND_TRUTH["table"]["header"]


def test_html_is_semantic_and_self_contained(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    out = convert.to_html(DocPack.open(tmp_path / "dp"), tmp_path / "o.html")
    markup = out.read_text(encoding="utf-8")
    assert markup.startswith("<!doctype html>")
    assert f"<h2>{fixtures.GROUND_TRUTH['text']['heading']}</h2>" in markup
    assert "<style>" in markup and 'src="http' not in markup


def test_html_escapes_document_content(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "bbox": [0, 0, 1, 1],
                             "role": "body", "text": "<script>alert(1)</script>",
                             "font": {"name": "x", "size": 10.0}, "order": 0}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None}], tables=[]))
    markup = convert.to_html(pack, tmp_path / "o.html").read_text()
    assert "<script>alert(1)</script>" not in markup
    assert "&lt;script&gt;" in markup


def test_html_embeds_images_as_data_uris(image_pdf, tmp_path):
    ingest(image_pdf, tmp_path / "dp")
    out = convert.to_html(DocPack.open(tmp_path / "dp"), tmp_path / "o.html",
                          embed_images=True)
    assert "data:image/png;base64," in out.read_text(encoding="utf-8")


def test_unknown_target_is_rejected(table_pack, tmp_path):
    with pytest.raises(DockitError) as caught:
        convert.run(table_pack, "papyrus", tmp_path / "o.pap")
    assert caught.value.code == "BAD_INPUT"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_convert_docx_html.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.convert'`

- [ ] **Step 3: Write `src/dockit/convert/docx.py`**

```python
"""docpack -> Word. Tables become Word tables, never tab-aligned text."""

from pathlib import Path

from .. import backends

_LEVEL = {"heading": 2}


def to_docx(pack, out) -> Path:
    backends.require("docx")
    from docx import Document

    document = Document()
    manifest = pack.manifest()
    tables_by_page: dict[int, list[str]] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry["id"])

    for page in manifest["pages_index"]:
        for block in pack.page_blocks(page["n"]):
            if block["role"] == "heading":
                document.add_heading(block["text"], level=_LEVEL["heading"])
            elif block["text"].strip():
                document.add_paragraph(block["text"])
        for table_id in tables_by_page.get(page["n"], []):
            rows = pack.table_rows(table_id)
            if not rows:
                continue
            table = document.add_table(rows=len(rows), cols=len(rows[0]))
            table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    if c < len(table.rows[r].cells):
                        table.rows[r].cells[c].text = cell
        document.add_page_break()

    out = Path(out)
    document.save(str(out))
    return out
```

- [ ] **Step 4: Write `src/dockit/convert/html.py`**

```python
"""docpack -> one semantic, self-contained HTML file."""

import base64
import html
from pathlib import Path

_CSS = """
:root { color-scheme: light dark; }
body { margin: 0 auto; max-width: 46rem; padding: 2rem 1rem;
       font: 16px/1.6 system-ui, sans-serif; }
h1, h2 { line-height: 1.25; }
table { border-collapse: collapse; width: 100%; margin: 1rem 0;
        display: block; overflow-x: auto; }
th, td { border: 1px solid currentColor; padding: .35rem .5rem; text-align: left; }
figure { margin: 1.5rem 0; }
img { max-width: 100%; }
.page { border-top: 1px dashed currentColor; margin-top: 2rem; padding-top: 1rem; }
.page:first-of-type { border-top: 0; }
"""


def _table_html(rows) -> str:
    if not rows:
        return ""
    head = "".join(f"<th>{html.escape(c)}</th>" for c in rows[0])
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in row) + "</tr>"
        for row in rows[1:])
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def to_html(pack, out, *, embed_images: bool = False) -> Path:
    manifest = pack.manifest()
    tables_by_page: dict[int, list[str]] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry["id"])

    parts = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             f"<title>{html.escape(str(manifest['source']))}</title>",
             f"<style>{_CSS}</style></head><body>"]

    for page in manifest["pages_index"]:
        parts.append(f'<section class="page" id="page-{page["n"]}">')
        for block in pack.page_blocks(page["n"]):
            text = html.escape(block["text"])
            if block["role"] == "heading":
                parts.append(f"<h2>{text}</h2>")
            elif block["text"].strip():
                parts.append("<p>" + text.replace("\n", "<br>") + "</p>")
        for table_id in tables_by_page.get(page["n"], []):
            parts.append(_table_html(pack.table_rows(table_id)))
        for image in sorted((pack.root / "images").glob(f"p{page['n']:04d}_*")):
            if embed_images:
                data = base64.b64encode(image.read_bytes()).decode("ascii")
                src = f"data:image/png;base64,{data}"
            else:
                src = f"images/{image.name}"
            parts.append(f'<figure><img src="{src}" alt="{html.escape(image.stem)}"></figure>')
        parts.append("</section>")

    parts.append("</body></html>")
    out = Path(out)
    out.write_text("\n".join(parts), encoding="utf-8")
    return out
```

- [ ] **Step 5: Write `src/dockit/convert/__init__.py`**

```python
"""Dispatch to a conversion target. Each target is one module."""

from ..errors import DockitError
from .docx import to_docx
from .html import to_html

TARGETS = ("docx", "html", "json", "pdf-searchable")


def run(pack, target: str, out, **options):
    if target == "docx":
        return to_docx(pack, out)
    if target == "html":
        return to_html(pack, out, embed_images=options.get("embed_images", False))
    if target == "json":
        from .json import to_json

        return to_json(pack, out, schema=options.get("schema"))
    if target == "pdf-searchable":
        from .searchable import to_searchable_pdf

        return to_searchable_pdf(pack, out, source=options.get("source"),
                                 lang=options.get("lang", "eng"))
    raise DockitError("BAD_INPUT", f"unknown conversion target: {target}",
                      hint=f"use one of {', '.join(TARGETS)}")
```

- [ ] **Step 6: Register `convert` in `src/dockit/cli.py`**

```python
def _cmd_convert(args) -> int:
    from . import convert as convert_module
    from .docpack import DocPack

    pack = DocPack.open(args.docpack)
    out = convert_module.run(pack, args.to, args.out,
                             embed_images=args.embed_images,
                             schema=args.schema, source=args.source,
                             lang=args.lang)
    receipt.emit("convert", out=[str(out)],
                 stats={"target": args.to, "bytes": out.stat().st_size,
                        "pages": pack.manifest()["pages"]})
    return 0
```

```python
    convert_parser = sub.add_parser("convert", help="docpack -> another format")
    convert_parser.add_argument("docpack")
    convert_parser.add_argument("--to", required=True,
                                choices=("docx", "html", "json", "pdf-searchable"))
    convert_parser.add_argument("-o", "--out", required=True)
    convert_parser.add_argument("--embed-images", action="store_true")
    convert_parser.add_argument("--schema", default=None)
    convert_parser.add_argument("--source", default=None,
                                help="original PDF, required for pdf-searchable")
    convert_parser.add_argument("--lang", default="eng")
    convert_parser.set_defaults(func=_cmd_convert)
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `uv run pytest tests/test_convert_docx_html.py -v`
Expected: PASS, 6 tests.

---

### Task 13: JSON and searchable PDF

**Files:**
- Create: `src/dockit/convert/json.py`, `src/dockit/convert/searchable.py`
- Test: `tests/test_convert_json_pdf.py`

**Interfaces:**
- Consumes: `raster.render_pages`, `tesseract`, `pypdf`.
- Produces: `json.to_json(pack, out, *, schema=None) -> Path`; `searchable.to_searchable_pdf(pack, out, *, source, lang="eng") -> Path`.

Searchable PDF is built by handing each scanned page image to tesseract's own PDF writer, which embeds the page image with an invisible text layer beneath it, then merging with `pypdf`. Pages that already have a text layer are copied through untouched, so nothing is re-rendered or degraded.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_convert_json_pdf.py
import json as jsonlib
import subprocess

import pytest

from dockit import convert
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures


def test_json_tree_carries_pages_blocks_and_tables(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    out = convert.run(DocPack.open(tmp_path / "dp"), "json", tmp_path / "o.json")
    tree = jsonlib.loads(out.read_text(encoding="utf-8"))
    assert tree["version"] == 1
    assert len(tree["pages"]) == 1
    assert tree["pages"][0]["tables"][0]["rows"][0] == \
        fixtures.GROUND_TRUTH["table"]["header"]
    assert tree["pages"][0]["blocks"][0]["role"] in ("heading", "body")


def test_json_with_a_schema_emits_the_field_shape(invoice_pdf, tmp_path):
    from pathlib import Path

    ingest(invoice_pdf, tmp_path / "dp")
    schema = Path(__file__).resolve().parent.parent / "schemas" / "invoice.json"
    out = convert.run(DocPack.open(tmp_path / "dp"), "json", tmp_path / "o.json",
                      schema=str(schema))
    payload = jsonlib.loads(out.read_text(encoding="utf-8"))
    assert payload["schema"] == "invoice"
    assert payload["resolved"]["invoice_no"]["value"] == \
        fixtures.GROUND_TRUTH["invoice"]["invoice_no"]
    assert "pages" not in payload  # field shape only, not the whole tree


def test_searchable_pdf_makes_a_scan_selectable(scanned_pdf, tmp_path):
    ingest(scanned_pdf, tmp_path / "dp")
    out = convert.run(DocPack.open(tmp_path / "dp"), "pdf-searchable",
                      tmp_path / "o.pdf", source=str(scanned_pdf))
    done = subprocess.run(["pdftotext", str(out), "-"], capture_output=True,
                          text=True, check=True)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in done.stdout


def test_searchable_pdf_keeps_the_page_count(scanned_pdf, tmp_path):
    from pypdf import PdfReader

    ingest(scanned_pdf, tmp_path / "dp")
    out = convert.run(DocPack.open(tmp_path / "dp"), "pdf-searchable",
                      tmp_path / "o.pdf", source=str(scanned_pdf))
    assert len(PdfReader(str(out)).pages) == 2


def test_searchable_pdf_passes_digital_pages_through(text_pdf, tmp_path):
    from pypdf import PdfReader

    ingest(text_pdf, tmp_path / "dp")
    out = convert.run(DocPack.open(tmp_path / "dp"), "pdf-searchable",
                      tmp_path / "o.pdf", source=str(text_pdf))
    text = "".join(page.extract_text() for page in PdfReader(str(out)).pages)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in text


def test_searchable_pdf_requires_the_source(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    with pytest.raises(DockitError) as caught:
        convert.run(DocPack.open(tmp_path / "dp"), "pdf-searchable",
                    tmp_path / "o.pdf")
    assert caught.value.code == "BAD_INPUT"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_convert_json_pdf.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.convert.json'`

- [ ] **Step 3: Write `src/dockit/convert/json.py`**

```python
"""docpack -> canonical document tree, or -> resolved field shape."""

import json as jsonlib
from pathlib import Path

TREE_VERSION = 1


def to_json(pack, out, *, schema=None) -> Path:
    out = Path(out)
    manifest = pack.manifest()

    if schema:
        from .. import fields as field_module
        from ..fields.schema import load

        loaded = load(schema)
        result = field_module.resolve(pack, loaded)
        payload = {"version": TREE_VERSION, "schema": loaded["name"],
                   "source": manifest["source"], **result}
    else:
        tables_by_page: dict[int, list[str]] = {}
        for entry in manifest.get("tables", []):
            tables_by_page.setdefault(entry["page"], []).append(entry["id"])
        payload = {
            "version": TREE_VERSION,
            "source": manifest["source"],
            "kind": manifest["kind"],
            "toc": manifest.get("toc", []),
            "pages": [{
                "n": page["n"],
                "blocks": pack.page_blocks(page["n"]),
                "tables": [{"id": tid, "rows": pack.table_rows(tid)}
                           for tid in tables_by_page.get(page["n"], [])],
            } for page in manifest["pages_index"]],
        }

    out.write_text(jsonlib.dumps(payload, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    return out
```

- [ ] **Step 4: Write `src/dockit/convert/searchable.py`**

```python
"""Searchable PDF: tesseract writes the invisible text layer, pypdf merges.

Pages that already carry a text layer are copied through byte for byte.
"""

import subprocess
import tempfile
from pathlib import Path

from .. import backends
from ..errors import DockitError
from ..ingest import raster


def to_searchable_pdf(pack, out, *, source=None, lang: str = "eng") -> Path:
    if not source:
        raise DockitError("BAD_INPUT",
                          "pdf-searchable needs the original PDF",
                          hint="pass --source <original.pdf>")
    backends.require("tesseract", "pypdf", "pdftoppm")
    from pypdf import PdfReader, PdfWriter

    source, out = Path(source), Path(out)
    if not source.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {source}")

    manifest = pack.manifest()
    ocr_pages = {p["n"] for p in manifest["pages_index"]
                 if p.get("ocr_conf") is not None}
    reader = PdfReader(str(source))
    writer = PdfWriter()

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for page in manifest["pages_index"]:
            n = page["n"]
            if n not in ocr_pages:
                writer.add_page(reader.pages[n - 1])
                continue
            images = raster.render_pages(source, tmp / f"r{n}", dpi=300, pages=[n])
            base = tmp / f"ocr{n}"
            done = subprocess.run(
                ["tesseract", str(images[0]), str(base), "-l", lang, "pdf"],
                capture_output=True, text=True)
            if done.returncode != 0:
                raise DockitError("UNSUPPORTED",
                                  f"tesseract could not build a PDF for page {n}: "
                                  f"{done.stderr.strip()}",
                                  hint="check `tesseract --list-langs`")
            for produced in PdfReader(str(base.with_suffix(".pdf"))).pages:
                writer.add_page(produced)

        with open(out, "wb") as handle:
            writer.write(handle)
    return out
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `uv run pytest tests/test_convert_json_pdf.py -v`
Expected: PASS, 6 tests.

- [ ] **Step 6: Verify the suite**

Run: `uv run pytest -q`
Expected: PASS, 80 tests.

---

## Phase 5 — PHP code generation (Tasks 14–15)

### Task 14: Drawing IR, font mapping and TCPDF output

**Files:**
- Create: `src/dockit/codegen/__init__.py`, `src/dockit/codegen/common.py`, `src/dockit/codegen/fonts.py`, `src/dockit/codegen/tcpdf.py`
- Modify: `src/dockit/cli.py` (register `codegen`)
- Test: `tests/test_codegen_tcpdf.py`

**Interfaces:**
- Consumes: `DocPack`.
- Produces: `common.build_ir(pack, *, pages=None, mode="flow") -> dict` with shape `{"format": "A4", "unit": "pt", "mode": str, "pages": [{"n": int, "ops": [op]}]}`; ops are `{"op": "text", "x", "y", "w", "h", "text", "family", "style", "size", "role"}`, `{"op": "table", "x", "y", "rows", "widths"}`, `{"op": "image", "x", "y", "w", "h", "src"}`; `fonts.map_font(name: str) -> tuple[str, str]`; `tcpdf.generate(ir, *, lib_path=None, class_name="TCPDF") -> str`.

Both generators emit a document in **points on A4**, matching pdfplumber's coordinate space so block boxes transfer without conversion.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_codegen_tcpdf.py
import subprocess

from dockit.codegen import common, fonts, tcpdf
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def test_font_mapping_covers_the_core_families():
    assert fonts.map_font("ABCDEF+Helvetica-Bold") == ("helvetica", "B")
    assert fonts.map_font("Times-BoldItalic") == ("times", "BI")
    assert fonts.map_font("Courier") == ("courier", "")
    assert fonts.map_font("Wingdings-Nonsense") == ("helvetica", "")


def test_ir_absolute_mode_keeps_block_coordinates(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    ir = common.build_ir(pack, mode="absolute")
    first = ir["pages"][0]["ops"][0]
    block = pack.page_blocks(1)[0]
    assert ir["unit"] == "pt" and ir["format"] == "A4"
    assert first["x"] == block["bbox"][0]
    assert first["y"] == block["bbox"][1]


def test_ir_flow_mode_drops_coordinates(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    assert all(op.get("x") is None for op in ir["pages"][0]["ops"])


def test_generated_tcpdf_is_syntactically_valid_php(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    php = tmp_path / "out.php"
    php.write_text(tcpdf.generate(ir), encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


def test_generated_tcpdf_contains_the_document_text(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    php = tcpdf.generate(ir)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in php
    assert "new TCPDF('P', 'pt', 'A4'" in php
    assert "SetXY(" in php


def test_flow_mode_emits_multicell_not_setxy(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    php = tcpdf.generate(ir)
    assert "MultiCell(" in php and "SetXY(" not in php


def test_php_string_escaping_is_safe(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    nasty = "O'Brien \\ \"quoted\" $var"
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "bbox": [1, 2, 3, 4],
                             "role": "body", "text": nasty,
                             "font": {"name": "helvetica", "size": 10.0},
                             "order": 0}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None}], tables=[]))
    php = tmp_path / "e.php"
    php.write_text(tcpdf.generate(common.build_ir(pack, mode="absolute")),
                   encoding="utf-8")
    assert subprocess.run(["php", "-l", str(php)],
                          capture_output=True).returncode == 0
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_codegen_tcpdf.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.codegen'`

- [ ] **Step 3: Write `src/dockit/codegen/fonts.py`**

```python
"""Map an embedded PDF font name onto a TCPDF/FPDF core font.

This is where these conversions usually break, so unmapped families fall back
to helvetica and the caller is expected to surface a warning.
"""

CORE = {
    "helvetica": ("helvetica", ("helvetica", "arial", "liberationsans", "sans")),
    "times": ("times", ("times", "timesnewroman", "liberationserif", "serif")),
    "courier": ("courier", ("courier", "couriernew", "liberationmono", "mono")),
    "symbol": ("symbol", ("symbol",)),
    "zapfdingbats": ("zapfdingbats", ("zapfdingbats", "dingbats")),
}
FALLBACK = "helvetica"


def map_font(name: str) -> tuple[str, str]:
    """Return (family, style) where style is '', 'B', 'I' or 'BI'."""
    raw = (name or "").split("+")[-1]
    lowered = raw.lower().replace(" ", "").replace("-", "").replace("_", "")

    style = ""
    if "bold" in lowered or lowered.endswith("bd"):
        style += "B"
    if "italic" in lowered or "oblique" in lowered:
        style += "I"

    for family, (canonical, aliases) in CORE.items():
        if any(alias in lowered for alias in aliases):
            return canonical, style
    return FALLBACK, style
```

- [ ] **Step 4: Write `src/dockit/codegen/common.py`**

```python
"""docpack blocks -> a drawing IR both PHP generators consume."""

from ..errors import DockitError
from .fonts import map_font

MODES = ("flow", "absolute")
DEFAULT_SIZE = 11.0


def build_ir(pack, *, pages=None, mode: str = "flow") -> dict:
    if mode not in MODES:
        raise DockitError("BAD_INPUT", f"unknown codegen mode: {mode}",
                          hint=f"use one of {', '.join(MODES)}")
    manifest = pack.manifest()
    wanted = set(pages) if pages else {p["n"] for p in manifest["pages_index"]}
    tables_by_page: dict[int, list[str]] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry["id"])

    out_pages = []
    for page in manifest["pages_index"]:
        if page["n"] not in wanted:
            continue
        ops = []
        for block in pack.page_blocks(page["n"]):
            if not block["text"].strip():
                continue
            family, style = map_font(block["font"]["name"])
            size = block["font"]["size"] or DEFAULT_SIZE
            if block["role"] == "heading" and not style:
                style = "B"
            x0, top, x1, bottom = block["bbox"]
            ops.append({
                "op": "text",
                "x": x0 if mode == "absolute" else None,
                "y": top if mode == "absolute" else None,
                "w": round(x1 - x0, 2) if mode == "absolute" else 0,
                "h": round(min(bottom - top, size * 1.4), 2),
                "text": block["text"],
                "family": family, "style": style, "size": round(size, 2),
                "role": block["role"],
            })
        for table_id in tables_by_page.get(page["n"], []):
            rows = pack.table_rows(table_id)
            if not rows:
                continue
            width = 515.0 / len(rows[0])
            ops.append({"op": "table", "x": 40 if mode == "absolute" else None,
                        "y": None, "rows": rows,
                        "widths": [round(width, 2)] * len(rows[0])})
        out_pages.append({"n": page["n"], "ops": ops})

    return {"format": "A4", "unit": "pt", "mode": mode, "pages": out_pages,
            "source": manifest["source"]}
```

- [ ] **Step 5: Write `src/dockit/codegen/tcpdf.py`**

```python
"""IR -> TCPDF PHP source."""

DEFAULT_REQUIRE = "require_once __DIR__ . '/vendor/autoload.php';"


def php_string(value: str) -> str:
    """Single-quoted PHP literal: only backslash and quote need escaping."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def generate(ir: dict, *, lib_path: str | None = None,
             class_name: str = "TCPDF") -> str:
    require = (f"require_once {php_string(lib_path)};" if lib_path
               else DEFAULT_REQUIRE)
    lines = [
        "<?php",
        f"// Generated by dockit from {ir['source']} (mode: {ir['mode']}).",
        "// Regenerate rather than hand-editing; edits are lost on the next run.",
        require,
        "",
        f"$pdf = new {class_name}('P', 'pt', 'A4', true, 'UTF-8', false);",
        "$pdf->SetPrintHeader(false);",
        "$pdf->SetPrintFooter(false);",
        "$pdf->SetMargins(40, 40, 40);",
        "$pdf->SetAutoPageBreak(true, 40);",
        "",
    ]

    for page in ir["pages"]:
        lines.append("$pdf->AddPage();")
        for op in page["ops"]:
            if op["op"] == "text":
                lines.append(
                    f"$pdf->SetFont({php_string(op['family'])}, "
                    f"{php_string(op['style'])}, {op['size']});")
                if ir["mode"] == "absolute":
                    lines.append(f"$pdf->SetXY({op['x']}, {op['y']});")
                    lines.append(
                        f"$pdf->Cell({op['w']}, {op['h']}, "
                        f"{php_string(op['text'])}, 0, 1, 'L');")
                else:
                    lines.append(
                        f"$pdf->MultiCell(0, {op['h']}, "
                        f"{php_string(op['text'])}, 0, 'L');")
                    if op["role"] == "heading":
                        lines.append("$pdf->Ln(6);")
            elif op["op"] == "table":
                lines.append("$pdf->SetFont('helvetica', '', 10);")
                if ir["mode"] == "absolute" and op.get("x") is not None:
                    lines.append(f"$pdf->SetX({op['x']});")
                for index, row in enumerate(op["rows"]):
                    lines.append(f"$pdf->SetFont('helvetica', "
                                 f"{php_string('B' if index == 0 else '')}, 10);")
                    for width, cell in zip(op["widths"], row):
                        lines.append(
                            f"$pdf->Cell({width}, 18, {php_string(cell)}, 1, 0, 'L');")
                    lines.append("$pdf->Ln(18);")
        lines.append("")

    lines += ["$pdf->Output(__DIR__ . '/output.pdf', 'F');", ""]
    return "\n".join(lines)
```

Also create `src/dockit/codegen/__init__.py` exporting `build_ir`, and register the `codegen` subcommand in `cli.py`:

```python
def _cmd_codegen(args) -> int:
    from pathlib import Path

    from .codegen import common
    from .codegen.fpdf import generate as gen_fpdf
    from .codegen.tcpdf import generate as gen_tcpdf
    from .docpack import DocPack
    from .ingest import parse_pages

    pack = DocPack.open(args.docpack)
    pages = parse_pages(args.pages, pack.page_count()) if args.pages else None
    ir = common.build_ir(pack, pages=pages, mode=args.mode)
    generator = gen_tcpdf if args.target == "tcpdf" else gen_fpdf
    source = generator(ir, lib_path=args.lib_path)
    Path(args.out).write_text(source, encoding="utf-8")

    warnings, verified = [], None
    if args.verify:
        from .codegen.verify import verify_generated

        verified = verify_generated(args.out, pack, args.source, pages=pages)
        warnings = verified.get("warnings", [])
    receipt.emit("codegen", out=[args.out],
                 stats={"target": args.target, "mode": args.mode,
                        "pages": len(ir["pages"]),
                        "verified": verified},
                 warnings=warnings)
    return 0
```

```python
    codegen_parser = sub.add_parser("codegen", help="docpack -> TCPDF/FPDF PHP")
    codegen_parser.add_argument("docpack")
    codegen_parser.add_argument("--target", required=True, choices=("tcpdf", "fpdf"))
    codegen_parser.add_argument("--mode", default="flow", choices=("flow", "absolute"))
    codegen_parser.add_argument("-o", "--out", required=True)
    codegen_parser.add_argument("--pages", default=None)
    codegen_parser.add_argument("--lib-path", default=None)
    codegen_parser.add_argument("--verify", action="store_true")
    codegen_parser.add_argument("--source", default=None)
    codegen_parser.set_defaults(func=_cmd_codegen)
```

- [ ] **Step 6: Run the test to verify it passes**

Run: `uv run pytest tests/test_codegen_tcpdf.py -v`
Expected: PASS, 7 tests. `php -l` must exit 0 on every generated file.

---

### Task 15: FPDF output and render verification

**Files:**
- Create: `src/dockit/codegen/fpdf.py`, `src/dockit/codegen/verify.py`
- Test: `tests/test_codegen_fpdf.py`

**Interfaces:**
- Consumes: `raster.render_page_image`, `php`, `Pillow`.
- Produces: `fpdf.generate(ir, *, lib_path=None, class_name="FPDF") -> str`; `verify.page_similarity(image_a, image_b) -> float` in `0.0–1.0`; `verify.verify_generated(php_path, pack, source_pdf, *, pages=None, lib_path=None) -> dict` returning `{"ran": bool, "similarity": list[float] | None, "warnings": list[str]}`.

Verification is conditional: TCPDF and FPDF are not installed on this machine, so with no `--lib-path` the check reports `ran: false` and a warning rather than failing.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_codegen_fpdf.py
import subprocess

from PIL import Image

from dockit.codegen import common, verify
from dockit.codegen.fpdf import generate
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def test_generated_fpdf_is_valid_php(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    php = tmp_path / "out.php"
    php.write_text(generate(ir), encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


def test_fpdf_uses_its_own_constructor_and_require(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    php = generate(ir, lib_path="/opt/fpdf/fpdf.php")
    assert "new FPDF('P', 'pt', 'A4')" in php
    assert "require_once '/opt/fpdf/fpdf.php';" in php
    assert fixtures.GROUND_TRUTH["text"]["heading"] in php


def test_fpdf_flow_mode_uses_multicell(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    php = generate(ir)
    assert "MultiCell(" in php and "SetXY(" not in php


def test_similarity_is_one_for_identical_images():
    image = Image.new("L", (60, 60), 128)
    assert verify.page_similarity(image, image.copy()) == 1.0


def test_similarity_falls_for_different_images():
    black = Image.new("L", (60, 60), 0)
    white = Image.new("L", (60, 60), 255)
    assert verify.page_similarity(black, white) < 0.05


def test_similarity_tolerates_a_size_mismatch():
    small = Image.new("L", (30, 40), 200)
    large = Image.new("L", (300, 400), 200)
    assert verify.page_similarity(small, large) > 0.95


def test_verify_reports_skipped_when_no_library_is_available(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    ir = common.build_ir(pack, mode="absolute")
    php = tmp_path / "out.php"
    php.write_text(generate(ir), encoding="utf-8")
    result = verify.verify_generated(php, pack, text_pdf)
    assert result["ran"] is False
    assert any("lib-path" in w for w in result["warnings"])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_codegen_fpdf.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.codegen.fpdf'`

- [ ] **Step 3: Write `src/dockit/codegen/fpdf.py`**

```python
"""IR -> FPDF PHP source. FPDF has no writeHTML, so flow mode is MultiCell."""

from .tcpdf import php_string

DEFAULT_REQUIRE = "require_once __DIR__ . '/fpdf/fpdf.php';"


def generate(ir: dict, *, lib_path: str | None = None,
             class_name: str = "FPDF") -> str:
    require = (f"require_once {php_string(lib_path)};" if lib_path
               else DEFAULT_REQUIRE)
    lines = [
        "<?php",
        f"// Generated by dockit from {ir['source']} (mode: {ir['mode']}).",
        "// Regenerate rather than hand-editing; edits are lost on the next run.",
        require,
        "",
        f"$pdf = new {class_name}('P', 'pt', 'A4');",
        "$pdf->SetMargins(40, 40, 40);",
        "$pdf->SetAutoPageBreak(true, 40);",
        "",
    ]

    for page in ir["pages"]:
        lines.append("$pdf->AddPage();")
        for op in page["ops"]:
            if op["op"] == "text":
                lines.append(
                    f"$pdf->SetFont({php_string(op['family'])}, "
                    f"{php_string(op['style'])}, {op['size']});")
                if ir["mode"] == "absolute":
                    lines.append(f"$pdf->SetXY({op['x']}, {op['y']});")
                    lines.append(
                        f"$pdf->Cell({op['w']}, {op['h']}, "
                        f"{php_string(op['text'])}, 0, 1, 'L');")
                else:
                    lines.append(
                        f"$pdf->MultiCell(0, {op['h']}, "
                        f"{php_string(op['text'])}, 0, 'L');")
                    if op["role"] == "heading":
                        lines.append("$pdf->Ln(6);")
            elif op["op"] == "table":
                if ir["mode"] == "absolute" and op.get("x") is not None:
                    lines.append(f"$pdf->SetX({op['x']});")
                for index, row in enumerate(op["rows"]):
                    lines.append(f"$pdf->SetFont('helvetica', "
                                 f"{php_string('B' if index == 0 else '')}, 10);")
                    for width, cell in zip(op["widths"], row):
                        lines.append(
                            f"$pdf->Cell({width}, 18, {php_string(cell)}, 1, 0, 'L');")
                    lines.append("$pdf->Ln(18);")
        lines.append("")

    lines += ["$pdf->Output(__DIR__ . '/output.pdf', 'F');", ""]
    return "\n".join(lines)
```

- [ ] **Step 4: Write `src/dockit/codegen/verify.py`**

```python
"""Execute generated PHP and compare its render against the source page.

This is what separates generated code from working code. It is conditional:
TCPDF and FPDF are not bundled, so without --lib-path it reports and skips.
"""

import subprocess
from pathlib import Path

from .. import backends
from ..ingest import raster

SIMILARITY_THRESHOLD = 0.85


def page_similarity(image_a, image_b) -> float:
    """Mean per-pixel agreement of two grayscale renders, 0.0-1.0."""
    from PIL import ImageChops, ImageOps

    left = ImageOps.grayscale(image_a)
    right = ImageOps.grayscale(image_b)
    if left.size != right.size:
        right = right.resize(left.size)
    diff = ImageChops.difference(left, right)
    histogram = diff.histogram()
    total = sum(histogram)
    if not total:
        return 1.0
    mean = sum(value * count for value, count in enumerate(histogram)) / total
    return round(1.0 - mean / 255.0, 4)


def verify_generated(php_path, pack, source_pdf, *, pages=None,
                     lib_path=None) -> dict:
    php_path = Path(php_path)
    warnings: list[str] = []

    report = backends.probe()
    if not report["php"]["present"]:
        return {"ran": False, "similarity": None,
                "warnings": ["php is not installed; skipped verification"]}

    source = php_path.read_text(encoding="utf-8")
    required = source.split("require_once ", 1)[-1].split(";", 1)[0].strip("' ")
    if lib_path is None and "vendor/autoload.php" in required:
        candidate = php_path.parent / "vendor" / "autoload.php"
        if not candidate.exists():
            return {"ran": False, "similarity": None,
                    "warnings": ["TCPDF/FPDF not found; pass --lib-path "
                                 "<path to the library> to run verification"]}

    done = subprocess.run(["php", str(php_path)], capture_output=True, text=True,
                          cwd=php_path.parent, timeout=120)
    if done.returncode != 0:
        return {"ran": False, "similarity": None,
                "warnings": [f"generated PHP failed: {done.stderr.strip()[:300]}"]}

    produced = php_path.parent / "output.pdf"
    if not produced.is_file():
        return {"ran": False, "similarity": None,
                "warnings": ["generated PHP produced no output.pdf"]}

    scores = []
    for n in (pages or [p["n"] for p in pack.manifest()["pages_index"]]):
        try:
            original = raster.render_page_image(source_pdf, n, dpi=100)
            replica = raster.render_page_image(produced, n, dpi=100)
        except Exception as exc:
            warnings.append(f"page {n}: could not render for comparison ({exc})")
            continue
        score = page_similarity(original, replica)
        scores.append(score)
        if score < SIMILARITY_THRESHOLD:
            warnings.append(f"page {n}: similarity {score} below "
                            f"{SIMILARITY_THRESHOLD}; check fonts and spacing")
    return {"ran": True, "similarity": scores, "warnings": warnings}
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `uv run pytest tests/test_codegen_fpdf.py -v`
Expected: PASS, 7 tests.

- [ ] **Step 6: Verify the suite**

Run: `uv run pytest -q`
Expected: PASS, 94 tests.

---

## Phase 6 — PDF operations (Tasks 16–18)

### Task 16: Split, insert and merge

**Files:**
- Create: `src/dockit/ops/__init__.py`, `src/dockit/ops/split.py`, `src/dockit/ops/edit.py`
- Modify: `src/dockit/cli.py` (register `split`, `insert`, `merge`)
- Test: `tests/test_ops_split_edit.py`

**Interfaces:**
- Consumes: `pypdf`, `ingest.parse_pages`.
- Produces: `split.split(src, out_dir, *, ranges=None, every=None, at_bookmarks=False, at_blank=False) -> list[Path]`; `edit.insert(base, out, *, file, at: int) -> Path`; `edit.merge(sources, out) -> Path`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ops_split_edit.py
import pytest
from pypdf import PdfReader

from dockit.errors import DockitError
from dockit.ops import edit, split


def test_split_by_ranges_writes_one_file_per_range(text_pdf, tmp_path):
    parts = split.split(text_pdf, tmp_path / "parts", ranges="1,2")
    assert [p.name for p in parts] == ["part-001.pdf", "part-002.pdf"]
    assert all(len(PdfReader(str(p)).pages) == 1 for p in parts)


def test_split_every_n_pages(text_pdf, tmp_path):
    parts = split.split(text_pdf, tmp_path / "parts", every=1)
    assert len(parts) == 2


def test_split_range_covering_both_pages_yields_one_file(text_pdf, tmp_path):
    parts = split.split(text_pdf, tmp_path / "parts", ranges="1-2")
    assert len(parts) == 1
    assert len(PdfReader(str(parts[0])).pages) == 2


def test_split_requires_a_mode(text_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        split.split(text_pdf, tmp_path / "parts")
    assert caught.value.code == "BAD_INPUT"


def test_merge_concatenates_in_order(text_pdf, table_pdf, tmp_path):
    out = edit.merge([text_pdf, table_pdf], tmp_path / "m.pdf")
    assert len(PdfReader(str(out)).pages) == 3


def test_insert_places_the_file_at_the_given_position(text_pdf, table_pdf, tmp_path):
    out = edit.insert(text_pdf, tmp_path / "i.pdf", file=table_pdf, at=2)
    reader = PdfReader(str(out))
    assert len(reader.pages) == 3
    assert "Regional Totals" in reader.pages[1].extract_text()


def test_insert_at_one_puts_the_file_first(text_pdf, table_pdf, tmp_path):
    out = edit.insert(text_pdf, tmp_path / "i.pdf", file=table_pdf, at=1)
    assert "Regional Totals" in PdfReader(str(out)).pages[0].extract_text()


def test_insert_beyond_the_end_is_rejected(text_pdf, table_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        edit.insert(text_pdf, tmp_path / "i.pdf", file=table_pdf, at=99)
    assert caught.value.code == "BAD_INPUT"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_ops_split_edit.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.ops'`

- [ ] **Step 3: Write `src/dockit/ops/split.py`**

```python
"""Split a PDF by explicit ranges, fixed size, bookmarks or blank pages."""

from pathlib import Path

from .. import backends
from ..errors import DockitError

BLANK_MAX_CHARS = 8


def _write(reader, indices, out_dir: Path, ordinal: int) -> Path:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for index in indices:
        writer.add_page(reader.pages[index])
    path = out_dir / f"part-{ordinal:03d}.pdf"
    with open(path, "wb") as handle:
        writer.write(handle)
    return path


def _range_groups(spec: str, total: int) -> list[list[int]]:
    from ..ingest import parse_pages

    groups = []
    for part in spec.split(","):
        part = part.strip()
        if part:
            groups.append([n - 1 for n in parse_pages(part, total)])
    return groups


def split(src, out_dir, *, ranges=None, every=None, at_bookmarks=False,
          at_blank=False) -> list[Path]:
    backends.require("pypdf")
    from pypdf import PdfReader

    src, out_dir = Path(src), Path(out_dir)
    if not src.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {src}")
    modes = [bool(ranges), bool(every), at_bookmarks, at_blank]
    if sum(modes) != 1:
        raise DockitError(
            "BAD_INPUT", "choose exactly one split mode",
            hint="pass one of --ranges, --every, --at-bookmarks, --at-blank")

    out_dir.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(str(src))
    total = len(reader.pages)

    if ranges:
        groups = _range_groups(ranges, total)
    elif every:
        groups = [list(range(i, min(i + every, total)))
                  for i in range(0, total, every)]
    elif at_bookmarks:
        starts = sorted({reader.get_destination_page_number(entry)
                         for entry in (reader.outline or [])
                         if not isinstance(entry, list)})
        if not starts:
            raise DockitError("BAD_INPUT", f"{src.name} has no bookmarks",
                              hint="use --ranges or --every instead")
        starts = [s for s in starts if 0 <= s < total]
        if starts[0] != 0:
            starts.insert(0, 0)
        bounds = starts + [total]
        groups = [list(range(bounds[i], bounds[i + 1]))
                  for i in range(len(bounds) - 1)]
    else:
        groups, current = [], []
        for index, page in enumerate(reader.pages):
            if len((page.extract_text() or "").strip()) <= BLANK_MAX_CHARS:
                if current:
                    groups.append(current)
                    current = []
                continue
            current.append(index)
        if current:
            groups.append(current)
        if not groups:
            raise DockitError("BAD_INPUT", f"every page in {src.name} looks blank",
                              hint="use --ranges or --every instead")

    return [_write(reader, group, out_dir, ordinal)
            for ordinal, group in enumerate(groups, start=1) if group]
```

- [ ] **Step 4: Write `src/dockit/ops/edit.py`**

```python
"""Insert one PDF into another, and concatenate several."""

from pathlib import Path

from .. import backends
from ..errors import DockitError


def _reader(path):
    from pypdf import PdfReader

    path = Path(path)
    if not path.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {path}")
    return PdfReader(str(path))


def merge(sources, out) -> Path:
    backends.require("pypdf")
    from pypdf import PdfWriter

    if not sources:
        raise DockitError("BAD_INPUT", "merge needs at least one input")
    writer = PdfWriter()
    for source in sources:
        for page in _reader(source).pages:
            writer.add_page(page)
    out = Path(out)
    with open(out, "wb") as handle:
        writer.write(handle)
    return out


def insert(base, out, *, file, at: int) -> Path:
    """Insert `file` so its first page becomes page `at` (1-based)."""
    backends.require("pypdf")
    from pypdf import PdfWriter

    base_reader, insert_reader = _reader(base), _reader(file)
    total = len(base_reader.pages)
    if not 1 <= at <= total + 1:
        raise DockitError(
            "BAD_INPUT", f"cannot insert at page {at}",
            hint=f"{Path(base).name} has {total} pages; use 1 to {total + 1}")

    writer = PdfWriter()
    for page in base_reader.pages[: at - 1]:
        writer.add_page(page)
    for page in insert_reader.pages:
        writer.add_page(page)
    for page in base_reader.pages[at - 1:]:
        writer.add_page(page)

    out = Path(out)
    with open(out, "wb") as handle:
        writer.write(handle)
    return out
```

- [ ] **Step 5: Register `split`, `insert` and `merge` in `src/dockit/cli.py`**

```python
def _cmd_split(args) -> int:
    from .ops.split import split as run_split

    parts = run_split(args.src, args.out, ranges=args.ranges, every=args.every,
                      at_bookmarks=args.at_bookmarks, at_blank=args.at_blank)
    receipt.emit("split", out=[str(p) for p in parts],
                 stats={"parts": len(parts)})
    return 0


def _cmd_insert(args) -> int:
    from .ops.edit import insert as run_insert

    out = run_insert(args.base, args.out, file=args.file, at=args.at)
    receipt.emit("insert", out=[str(out)], stats={"at": args.at})
    return 0


def _cmd_merge(args) -> int:
    from .ops.edit import merge as run_merge

    out = run_merge(args.sources, args.out)
    receipt.emit("merge", out=[str(out)], stats={"inputs": len(args.sources)})
    return 0
```

```python
    split_parser = sub.add_parser("split", help="split a PDF")
    split_parser.add_argument("src")
    split_parser.add_argument("-o", "--out", required=True)
    split_parser.add_argument("--ranges", default=None)
    split_parser.add_argument("--every", type=int, default=None)
    split_parser.add_argument("--at-bookmarks", action="store_true")
    split_parser.add_argument("--at-blank", action="store_true")
    split_parser.set_defaults(func=_cmd_split)

    insert_parser = sub.add_parser("insert", help="insert a PDF into another")
    insert_parser.add_argument("base")
    insert_parser.add_argument("--file", required=True)
    insert_parser.add_argument("--at", type=int, required=True)
    insert_parser.add_argument("-o", "--out", required=True)
    insert_parser.set_defaults(func=_cmd_insert)

    merge_parser = sub.add_parser("merge", help="concatenate PDFs")
    merge_parser.add_argument("sources", nargs="+")
    merge_parser.add_argument("-o", "--out", required=True)
    merge_parser.set_defaults(func=_cmd_merge)
```

- [ ] **Step 6: Run the test to verify it passes**

Run: `uv run pytest tests/test_ops_split_edit.py -v`
Expected: PASS, 8 tests.

---

### Task 17: Rasterize and compress

**Files:**
- Create: `src/dockit/ops/compress.py`
- Modify: `src/dockit/cli.py` (register `rasterize`, `compress`)
- Test: `tests/test_ops_compress.py`

**Interfaces:**
- Consumes: `pikepdf`, `Pillow`, `pdftotext`, `raster.render_pages`.
- Produces: `compress.compress(src, out, *, target="screen") -> dict` returning `{"before": int, "after": int, "ratio": float, "target": str, "text_selectable": bool, "images_resampled": int}`; `compress.TARGET_DPI: dict[str, int]`.

Compression recompresses object streams with `pikepdf` and downsamples over-resolution images with `Pillow`. Ghostscript is **not** used; it is AGPL.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ops_compress.py
import subprocess

import pytest

from dockit.errors import DockitError
from dockit.ingest import raster
from dockit.ops import compress
from tests import fixtures


def test_rasterize_writes_one_png_per_page(text_pdf, tmp_path):
    out = raster.render_pages(text_pdf, tmp_path / "png", dpi=150)
    assert len(out) == 2 and all(p.suffix == ".png" for p in out)


def test_compress_reports_before_and_after(image_pdf, tmp_path):
    report = compress.compress(image_pdf, tmp_path / "small.pdf", target="screen")
    assert report["before"] > 0 and report["after"] > 0
    assert report["ratio"] == round(report["after"] / report["before"], 4)
    assert (tmp_path / "small.pdf").is_file()


def test_compress_keeps_text_selectable(text_pdf, tmp_path):
    out = tmp_path / "small.pdf"
    report = compress.compress(text_pdf, out, target="ebook")
    assert report["text_selectable"] is True
    done = subprocess.run(["pdftotext", str(out), "-"], capture_output=True,
                          text=True, check=True)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in done.stdout


def test_compress_downsamples_oversized_images(image_pdf, tmp_path):
    high = compress.compress(image_pdf, tmp_path / "a.pdf", target="prepress")
    low = compress.compress(image_pdf, tmp_path / "b.pdf", target="screen")
    assert low["after"] <= high["after"]


def test_unknown_target_is_rejected(text_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        compress.compress(text_pdf, tmp_path / "x.pdf", target="lossless-magic")
    assert caught.value.code == "BAD_INPUT"
    assert "screen" in caught.value.hint


def test_compress_never_invokes_ghostscript(text_pdf, tmp_path, monkeypatch):
    import subprocess as sp

    real_run = sp.run

    def guard(cmd, *args, **kwargs):
        binary = cmd[0] if isinstance(cmd, (list, tuple)) else str(cmd)
        assert "gs" != str(binary).split("/")[-1], "Ghostscript is AGPL; never call it"
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(sp, "run", guard)
    compress.compress(text_pdf, tmp_path / "x.pdf", target="screen")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_ops_compress.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.ops.compress'`

- [ ] **Step 3: Write `src/dockit/ops/compress.py`**

```python
"""Shrink a PDF without Ghostscript.

Two levers: recompress object streams, and downsample images whose effective
resolution exceeds the target. Text is never rasterized, so selectability is
preserved and reported.
"""

import io
import subprocess
from pathlib import Path

from .. import backends
from ..errors import DockitError

TARGET_DPI = {"screen": 72, "ebook": 150, "prepress": 300}


def _text_chars(path: Path) -> int:
    try:
        done = subprocess.run(["pdftotext", str(path), "-"], capture_output=True,
                              text=True, timeout=60)
    except Exception:
        return 0
    return len((done.stdout or "").strip())


def _downsample(pdf, dpi: int) -> int:
    import pikepdf
    from PIL import Image

    resampled = 0
    for page in pdf.pages:
        box = page.mediabox
        width_pt = float(box[2]) - float(box[0]) or 612.0
        for name, raw in list(page.images.items()):
            try:
                pdf_image = pikepdf.PdfImage(raw)
                pil = pdf_image.as_pil_image()
            except Exception:
                continue
            effective = pil.width / (width_pt / 72.0)
            if effective <= dpi * 1.1:
                continue
            scale = dpi / effective
            new_size = (max(1, int(pil.width * scale)),
                        max(1, int(pil.height * scale)))
            pil = pil.convert("RGB").resize(new_size, Image.LANCZOS)
            buffer = io.BytesIO()
            pil.save(buffer, format="JPEG", quality=75, optimize=True)
            page.images[name].write(buffer.getvalue(),
                                    filter=pikepdf.Name("/DCTDecode"))
            resampled += 1
    return resampled


def compress(src, out, *, target: str = "screen") -> dict:
    if target not in TARGET_DPI:
        raise DockitError("BAD_INPUT", f"unknown compression target: {target}",
                          hint=f"use one of {', '.join(TARGET_DPI)}")
    backends.require("pikepdf", "PIL")
    import pikepdf

    src, out = Path(src), Path(out)
    if not src.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {src}")

    before = src.stat().st_size
    text_before = _text_chars(src)

    with pikepdf.open(str(src)) as pdf:
        resampled = _downsample(pdf, TARGET_DPI[target])
        pdf.save(str(out), compress_streams=True, recompress_flate=True,
                 object_stream_mode=pikepdf.ObjectStreamMode.generate,
                 linearize=False)

    after = out.stat().st_size
    text_after = _text_chars(out)
    return {
        "before": before, "after": after,
        "ratio": round(after / before, 4) if before else 1.0,
        "target": target, "images_resampled": resampled,
        "text_selectable": text_after >= text_before * 0.95,
    }
```

- [ ] **Step 4: Register `rasterize` and `compress` in `src/dockit/cli.py`**

```python
def _cmd_rasterize(args) -> int:
    from .ingest import parse_pages, raster
    from pypdf import PdfReader

    total = len(PdfReader(str(args.src)).pages)
    pages = parse_pages(args.pages, total) if args.pages else None
    produced = raster.render_pages(args.src, args.out, dpi=args.dpi, pages=pages,
                                   fmt=args.format)
    receipt.emit("rasterize", out=[str(args.out)],
                 stats={"images": len(produced), "dpi": args.dpi,
                        "format": args.format})
    return 0


def _cmd_compress(args) -> int:
    from .ops.compress import compress as run_compress

    report = run_compress(args.src, args.out, target=args.target)
    receipt.emit("compress", out=[str(args.out)], stats=report,
                 warnings=([] if report["text_selectable"]
                           else ["text is no longer selectable in the output"]))
    return 0
```

```python
    raster_parser = sub.add_parser("rasterize", help="pages -> images")
    raster_parser.add_argument("src")
    raster_parser.add_argument("-o", "--out", required=True)
    raster_parser.add_argument("--dpi", type=int, default=200)
    raster_parser.add_argument("--pages", default=None)
    raster_parser.add_argument("--format", default="png", choices=("png", "jpeg"))
    raster_parser.set_defaults(func=_cmd_rasterize)

    compress_parser = sub.add_parser("compress", help="shrink a PDF")
    compress_parser.add_argument("src")
    compress_parser.add_argument("-o", "--out", required=True)
    compress_parser.add_argument("--target", default="screen",
                                 choices=("screen", "ebook", "prepress"))
    compress_parser.set_defaults(func=_cmd_compress)
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `uv run pytest tests/test_ops_compress.py -v`
Expected: PASS, 6 tests. `test_compress_never_invokes_ghostscript` enforces the licensing constraint in code; never weaken it.

---

### Task 18: Compare two PDFs

**Files:**
- Create: `src/dockit/ops/compare.py`
- Modify: `src/dockit/cli.py` (register `compare`)
- Test: `tests/test_ops_compare.py`

**Interfaces:**
- Consumes: `pypdf`, `Pillow`, `raster.render_page_image`, `verify.page_similarity`.
- Produces: `compare.compare(a, b, out_dir, *, mode="text+visual", threshold=0.995) -> dict` writing `out_dir/report.json` and `out_dir/pNNNN_side.png` for changed pages only, returning `{"pages": int, "changed": [int], "details": [...], "mode": str}`.

The whole point is that a twelve-page comparison with two changes gives the agent two images, not twenty-four.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_ops_compare.py
import json

import pytest

from dockit.errors import DockitError
from dockit.ops import compare
from tests import fixtures


@pytest.fixture
def edited_pdf(tmp_path):
    """Same as the text fixture, but page 2's heading is changed."""
    from fpdf import FPDF

    pdf = FPDF(orientation="P", unit="pt", format="A4")
    pdf.set_creation_date(None)
    truth = fixtures.GROUND_TRUTH["text"]
    for heading, body in ((truth["heading"],
                           truth["body_starts"] + " performance for the period"
                           " under review, covering throughput, error rates and"
                           " staffing across all regional units."),
                          ("Appendix B — Revised",
                           "Supporting detail and methodology notes.")):
        pdf.add_page()
        pdf.set_font("helvetica", "B", 18)
        pdf.cell(0, 24, heading, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 11)
        pdf.multi_cell(0, 14, body)
    out = tmp_path / "edited.pdf"
    pdf.output(str(out))
    return out


def test_identical_documents_report_no_changes(text_pdf, tmp_path):
    result = compare.compare(text_pdf, text_pdf, tmp_path / "diff")
    assert result["changed"] == []
    assert list((tmp_path / "diff").glob("*_side.png")) == []


def test_only_the_changed_page_is_reported(text_pdf, edited_pdf, tmp_path):
    result = compare.compare(text_pdf, edited_pdf, tmp_path / "diff")
    assert result["changed"] == [2]
    assert result["pages"] == 2


def test_only_the_changed_page_gets_an_image(text_pdf, edited_pdf, tmp_path):
    compare.compare(text_pdf, edited_pdf, tmp_path / "diff")
    images = sorted(p.name for p in (tmp_path / "diff").glob("*_side.png"))
    assert images == ["p0002_side.png"]


def test_report_json_names_the_textual_change(text_pdf, edited_pdf, tmp_path):
    compare.compare(text_pdf, edited_pdf, tmp_path / "diff")
    report = json.loads((tmp_path / "diff" / "report.json").read_text())
    detail = next(d for d in report["details"] if d["page"] == 2)
    assert any("Appendix B" in line for line in detail["text_diff"])


def test_text_only_mode_writes_no_images(text_pdf, edited_pdf, tmp_path):
    compare.compare(text_pdf, edited_pdf, tmp_path / "diff", mode="text")
    assert list((tmp_path / "diff").glob("*.png")) == []


def test_differing_page_counts_are_reported_not_crashed(text_pdf, table_pdf, tmp_path):
    result = compare.compare(text_pdf, table_pdf, tmp_path / "diff")
    assert result["pages"] == 2
    assert 2 in result["changed"]
    assert any(d.get("only_in") for d in result["details"])


def test_unknown_mode_is_rejected(text_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        compare.compare(text_pdf, text_pdf, tmp_path / "diff", mode="vibes")
    assert caught.value.code == "BAD_INPUT"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_ops_compare.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.ops.compare'`

- [ ] **Step 3: Write `src/dockit/ops/compare.py`**

```python
"""Compare two PDFs and report only what changed.

Text differences come from difflib on extracted page text; visual differences
come from a per-page render comparison. A side-by-side image is written for a
changed page and for no other, which is what keeps the agent's reading cheap.
"""

import difflib
import json
from pathlib import Path

from .. import backends
from ..docpack import page_stem
from ..errors import DockitError

MODES = ("text", "visual", "text+visual")
DEFAULT_THRESHOLD = 0.995
MAX_DIFF_LINES = 40


def _page_text(reader, index: int) -> str:
    try:
        return (reader.pages[index].extract_text() or "").strip()
    except Exception:
        return ""


def _side_by_side(left, right, out_path: Path) -> None:
    from PIL import Image

    height = max(left.height, right.height)
    canvas = Image.new("RGB", (left.width + right.width + 8, height), "white")
    canvas.paste(left.convert("RGB"), (0, 0))
    canvas.paste(right.convert("RGB"), (left.width + 8, 0))
    canvas.save(out_path)


def compare(a, b, out_dir, *, mode: str = "text+visual",
            threshold: float = DEFAULT_THRESHOLD) -> dict:
    if mode not in MODES:
        raise DockitError("BAD_INPUT", f"unknown compare mode: {mode}",
                          hint=f"use one of {', '.join(MODES)}")
    backends.require("pypdf")
    from pypdf import PdfReader

    a, b, out_dir = Path(a), Path(b), Path(out_dir)
    for path in (a, b):
        if not path.is_file():
            raise DockitError("NOT_FOUND", f"no such file: {path}")
    out_dir.mkdir(parents=True, exist_ok=True)

    left_reader, right_reader = PdfReader(str(a)), PdfReader(str(b))
    left_count, right_count = len(left_reader.pages), len(right_reader.pages)
    total = max(left_count, right_count)

    changed, details = [], []
    for n in range(1, total + 1):
        detail: dict = {"page": n}
        in_left, in_right = n <= left_count, n <= right_count
        if not (in_left and in_right):
            detail["only_in"] = a.name if in_left else b.name
            details.append(detail)
            changed.append(n)
            continue

        left_text = _page_text(left_reader, n - 1)
        right_text = _page_text(right_reader, n - 1)
        page_changed = False

        if mode in ("text", "text+visual") and left_text != right_text:
            diff = list(difflib.unified_diff(
                left_text.splitlines(), right_text.splitlines(),
                fromfile=f"{a.name}:p{n}", tofile=f"{b.name}:p{n}", lineterm=""))
            detail["text_diff"] = diff[:MAX_DIFF_LINES]
            if len(diff) > MAX_DIFF_LINES:
                detail["text_diff_truncated"] = True
            page_changed = True

        if mode in ("visual", "text+visual"):
            from ..codegen.verify import page_similarity
            from ..ingest import raster

            try:
                left_image = raster.render_page_image(a, n, dpi=100)
                right_image = raster.render_page_image(b, n, dpi=100)
            except DockitError:
                left_image = right_image = None
            if left_image is not None:
                similarity = page_similarity(left_image, right_image)
                detail["similarity"] = similarity
                if similarity < threshold:
                    page_changed = True
                if page_changed:
                    image_path = out_dir / f"p{page_stem(n)}_side.png"
                    _side_by_side(left_image, right_image, image_path)
                    detail["image"] = str(image_path)

        if page_changed:
            changed.append(n)
            details.append(detail)

    report = {"a": str(a), "b": str(b), "mode": mode, "pages": total,
              "changed": changed, "details": details}
    (out_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report
```

- [ ] **Step 4: Register `compare` in `src/dockit/cli.py`**

```python
def _cmd_compare(args) -> int:
    from .ops.compare import compare as run_compare

    report = run_compare(args.a, args.b, args.out, mode=args.mode)
    receipt.emit("compare", out=[str(args.out)],
                 stats={"pages": report["pages"],
                        "changed": report["changed"],
                        "unchanged": report["pages"] - len(report["changed"])},
                 next_=(f"read {args.out}/report.json" if report["changed"]
                        else "documents are equivalent"))
    return 0
```

```python
    compare_parser = sub.add_parser("compare", help="diff two PDFs")
    compare_parser.add_argument("a")
    compare_parser.add_argument("b")
    compare_parser.add_argument("-o", "--out", required=True)
    compare_parser.add_argument("--mode", default="text+visual",
                                choices=("text", "visual", "text+visual"))
    compare_parser.set_defaults(func=_cmd_compare)
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `uv run pytest tests/test_ops_compare.py -v`
Expected: PASS, 7 tests.

- [ ] **Step 6: Verify the suite**

Run: `uv run pytest -q`
Expected: PASS, 115 tests.

---

## Phase 7 — Skills and packaging (Tasks 19–20)

### Task 19: The five skills

**Files:**
- Create: `skills/doc-ingest/SKILL.md` and `skills/doc-ingest/references/{ocr-tuning,layout,troubleshooting}.md`
- Create: `skills/doc-extract/SKILL.md` and `skills/doc-extract/references/{schema-authoring,strategies,tables}.md`
- Create: `skills/doc-convert/SKILL.md` and `skills/doc-convert/references/backends.md`
- Create: `skills/pdf-codegen/SKILL.md` and `skills/pdf-codegen/references/{tcpdf,fpdf,fonts,templating}.md`
- Create: `skills/pdf-ops/SKILL.md`
- Create: `src/dockit/tools/validate_skills.py`
- Test: `tests/test_skills.py`

**Interfaces:**
- Consumes: the CLI surface built in Tasks 1–18.
- Produces: `validate_skills.validate_skill(path) -> list[str]` returning problems (empty means valid); `validate_skills.main(argv=None) -> int`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_skills.py
import re
from pathlib import Path

import pytest

from dockit.tools import validate_skills

SKILLS = Path(__file__).resolve().parent.parent / "skills"
NAMES = ["doc-ingest", "doc-extract", "doc-convert", "pdf-codegen", "pdf-ops"]
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


@pytest.mark.parametrize("name", NAMES)
def test_every_skill_validates(name):
    assert validate_skills.validate_skill(SKILLS / name) == []


@pytest.mark.parametrize("name", NAMES)
def test_frontmatter_matches_the_spec(name):
    front = validate_skills.parse_frontmatter(SKILLS / name / "SKILL.md")
    assert front["name"] == name
    assert NAME_RE.match(front["name"]) and len(front["name"]) <= 64
    assert 1 <= len(front["description"]) <= 1024
    assert "compatibility" in front


@pytest.mark.parametrize("name", NAMES)
def test_body_stays_under_the_progressive_disclosure_budget(name):
    body = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    assert len(body.splitlines()) < 500


@pytest.mark.parametrize("name", NAMES)
def test_descriptions_carry_trigger_keywords(name):
    description = validate_skills.parse_frontmatter(
        SKILLS / name / "SKILL.md")["description"].lower()
    assert "use when" in description or "use for" in description


def test_referenced_files_all_exist():
    for name in NAMES:
        body = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
        for target in re.findall(r"\]\((references/[^)]+)\)", body):
            assert (SKILLS / name / target).is_file(), f"{name} -> {target}"


def test_no_skill_mentions_an_agpl_backend():
    for name in NAMES:
        text = " ".join(p.read_text(encoding="utf-8")
                        for p in (SKILLS / name).rglob("*.md"))
        assert "ghostscript" not in text.lower()
        assert "pymupdf" not in text.lower() or "AGPL" in text


def test_validator_rejects_a_broken_skill(tmp_path):
    bad = tmp_path / "Bad-Name"
    bad.mkdir()
    (bad / "SKILL.md").write_text("---\nname: mismatch\n---\nbody\n")
    problems = validate_skills.validate_skill(bad)
    assert any("name" in p for p in problems)
    assert any("description" in p for p in problems)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_skills.py -v`
Expected: FAIL, `ModuleNotFoundError: No module named 'dockit.tools'`

- [ ] **Step 3: Write `src/dockit/tools/validate_skills.py`**

Create `src/dockit/tools/__init__.py` (empty) and:

```python
"""Validate skills against the Agent Skills specification.

Checked: name pattern and directory match, description length, body length,
and that every referenced file exists. No YAML dependency; the frontmatter
we author is flat key/value with an optional nested metadata block.
"""

import re
import sys
from pathlib import Path

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_BODY_LINES = 500


def parse_frontmatter(path) -> dict:
    text = Path(path).read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    _, _, rest = text.partition("---\n")
    block, _, _ = rest.partition("\n---")
    front: dict = {}
    current_key = None
    for line in block.splitlines():
        if not line.strip():
            continue
        if line.startswith("  ") and current_key:
            front.setdefault(current_key, {})
            sub_key, _, sub_value = line.strip().partition(":")
            if isinstance(front[current_key], dict):
                front[current_key][sub_key.strip()] = sub_value.strip().strip('"')
            continue
        key, _, value = line.partition(":")
        current_key = key.strip()
        front[current_key] = value.strip().strip('"')
    return front


def validate_skill(path) -> list[str]:
    path = Path(path)
    problems: list[str] = []
    skill_md = path / "SKILL.md"
    if not skill_md.is_file():
        return [f"{path}: no SKILL.md"]

    front = parse_frontmatter(skill_md)
    name = front.get("name", "")
    if not name:
        problems.append("missing name")
    else:
        if not NAME_RE.match(name):
            problems.append(f"name {name!r} must be lowercase, hyphen-separated")
        if len(name) > MAX_NAME:
            problems.append(f"name exceeds {MAX_NAME} characters")
        if name != path.name:
            problems.append(f"name {name!r} does not match directory {path.name!r}")

    description = front.get("description", "")
    if not description:
        problems.append("missing description")
    elif len(description) > MAX_DESCRIPTION:
        problems.append(f"description exceeds {MAX_DESCRIPTION} characters")

    body = skill_md.read_text(encoding="utf-8")
    if len(body.splitlines()) >= MAX_BODY_LINES:
        problems.append(f"SKILL.md is {len(body.splitlines())} lines; "
                        f"keep it under {MAX_BODY_LINES}")

    for target in re.findall(r"\]\((references/[^)]+)\)", body):
        if not (path / target).is_file():
            problems.append(f"broken reference: {target}")
    return problems


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    root = Path(argv[0]) if argv else Path("skills")
    failed = False
    for skill in sorted(p for p in root.iterdir() if p.is_dir()):
        problems = validate_skill(skill)
        status = "ok" if not problems else "FAIL"
        print(f"{status} {skill.name}")
        for problem in problems:
            print(f"     - {problem}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Write `skills/doc-ingest/SKILL.md`**

```markdown
---
name: doc-ingest
description: Turns a PDF, scan, or image into a docpack — a small indexed directory of per-page text, tables, and layout that an agent can query without loading the whole document. Handles digital text layers and OCR for scans automatically. Use when the user provides a PDF, scanned document, or photo of a document and you need to read, search, or understand its contents.
license: MIT
compatibility: Requires Python 3.14, the dockit venv (run ./setup.sh), tesseract-ocr, and poppler-utils. No network access needed.
---

# doc-ingest

Every other document skill starts here. This is the only step that touches the
original file.

## The command

    dockit ingest <input> -o <docpack-dir>

`<input>` may be a PDF, PNG, JPG, or TIFF.

## Then read the manifest, and only the manifest

    Read <docpack-dir>/manifest.json

**Never open `text.txt`.** It holds the entire document and exists only so
`dockit grep` has something to scan. Opening it defeats the point of this skill.

The manifest gives you, per page: character count, token estimate, table count,
image count, the first heading, and OCR confidence. Use it to decide which pages
matter, then pull only those.

## Getting content, cheaply

| You want | Command |
| --- | --- |
| The structure | `dockit outline <docpack>` |
| Where something is said | `dockit grep <docpack> "<pattern>" --context 2` |
| Specific pages | `dockit slice <docpack> --pages 3-5 --max-tokens 1500` |
| One table | `dockit table <docpack> p0003_t01 --format md` |

These four are the only commands that return document text, and every one of
them is bounded by `--max-tokens` (default 1500). If a result says
`"truncated": true`, narrow the query rather than raising the budget.

## Options that matter

    dockit ingest scan.pdf -o dp --ocr force --lang eng+ind
    dockit ingest photo.jpg -o dp --preprocess deskew,denoise,contrast
    dockit ingest big.pdf -o dp --pages 1-20 --render

- `--ocr auto` (default) OCRs only pages with no usable text layer. `force`
  OCRs everything; `never` fails loudly on a scan instead of guessing.
- `--lang` accepts `eng`, `ind`, or `eng+ind`. Those are the languages
  installed; anything else fails with the list.
- `--pages` limits the work on a long document. Start here when a PDF is large.
- `--render` writes page images. Only pass it if you will look at them.

## Reading the receipt

    {"ok":true,"cmd":"ingest","out":["dp/"],
     "stats":{"pages":42,"kind":"mixed","ocr_pages":9,"tables":7,
              "est_tokens_full":41200,"est_tokens_manifest":900},
     "warnings":["pages 7,22 OCR confidence <0.80"],
     "next":"read dp/manifest.json"}

`kind` is `digital`, `scanned`, or `mixed`. When warnings name low-confidence
pages, treat text from those pages as unreliable and check the page image before
quoting it.

## When it goes wrong

| Receipt code | What to do |
| --- | --- |
| `ENCRYPTED` | Ask the user for the password, then `--password <pw>` |
| `NO_TEXT_LAYER` | You passed `--ocr never` on a scan. Drop that flag. |
| `BAD_INPUT` on `--lang` | Use `eng`, `ind`, or `eng+ind` |
| `MISSING_BACKEND` | Run `dockit doctor`, then the install hint it prints |
| `DAMAGED` | The file is corrupt. Say so; do not retry silently. |

Details: [OCR tuning](references/ocr-tuning.md) ·
[layout and reading order](references/layout.md) ·
[troubleshooting](references/troubleshooting.md)

## Next

- Named fields → the `doc-extract` skill
- Word, HTML, JSON, searchable PDF → the `doc-convert` skill
- Split, merge, compare, compress → the `pdf-ops` skill (no docpack needed)
```

- [ ] **Step 5: Write the remaining four SKILL.md files**

Follow the same shape as `doc-ingest`: frontmatter with `name`, `description`
containing "Use when" plus trigger keywords, `license: MIT`, and a
`compatibility` line naming the venv and system packages. Then: the one command,
how to read the receipt, a decision table, escape hatches, and a "Next" section.

`skills/doc-extract/SKILL.md` — description: "Pulls named fields (invoice number, dates, totals, line items) out of a docpack using a JSON schema of deterministic rules, escalating only the fields it cannot resolve. Use when the user asks for specific values from a document rather than its whole text." Body covers: `dockit fields <docpack> --schema schemas/invoice.json`; that `resolved` entries carry `confidence` and `source`; that **you only read the files named in `slices`, never the document**; that after resolving one by hand you run `dockit fields-learn` so the next document of that type needs no model call; and `dockit schema-new <docpack> -o schemas/mine.json` for a new document type. Links [schema authoring](references/schema-authoring.md), [strategies](references/strategies.md), [tables](references/tables.md).

`skills/doc-convert/SKILL.md` — description: "Converts a docpack into Word (.docx), semantic HTML, JSON, or a searchable PDF with an invisible OCR text layer. Use when the user wants a document in a different format." Body: the four `--to` targets, that `pdf-searchable` requires `--source <original.pdf>`, that `--to json --schema` emits the field shape rather than the document tree, and `--embed-images` for a single self-contained HTML file. Links [backends](references/backends.md), which states plainly that PyMuPDF is an opt-in AGPL backend that setup.sh does not install, and that Ghostscript is never called.

`skills/pdf-codegen/SKILL.md` — description: "Generates runnable TCPDF or FPDF PHP source that reconstructs a document, either as a reusable template or as a position-faithful replica. Use when the user wants PHP code that produces a PDF like the one they have." Body: the `--mode flow` versus `--mode absolute` decision table from the spec, that `--verify` needs `--lib-path` because TCPDF/FPDF are not installed here, and that font mapping is the usual failure. Links [tcpdf](references/tcpdf.md), [fpdf](references/fpdf.md), [fonts](references/fonts.md), [templating](references/templating.md).

`skills/pdf-ops/SKILL.md` — description: "Splits, merges, inserts, compares, compresses, and rasterizes PDFs directly, with no ingest step. Use when the user asks to cut up, combine, diff, shrink, or screenshot a PDF." Body: all six commands with their flags; that `compare` writes side-by-side images for changed pages only, so you open those and no others; that `compress` reports whether text stayed selectable; and that compression uses pikepdf rather than Ghostscript for licensing reasons. No `references/` directory — this skill needs none.

- [ ] **Step 6: Write the reference files**

Each reference file is focused and loaded on demand. Required content:

- `doc-ingest/references/ocr-tuning.md`: the `--psm` modes and when each helps, recovering low-confidence pages by raising DPI and adding `--preprocess contrast`, multi-language with `eng+ind`, and the fact that only `eng`, `ind`, `osd` are installed.
- `doc-ingest/references/layout.md`: the block shape, `role` values, how columns are detected via the gutter heuristic, and how reading order is assigned.
- `doc-ingest/references/troubleshooting.md`: encrypted files, damaged xref tables, zero-text-layer scans, and pages that render blank.
- `doc-extract/references/schema-authoring.md`: the schema JSON shape, field types, and how to write a schema for a new document type.
- `doc-extract/references/strategies.md`: all six strategy kinds with a worked example each and their confidence values.
- `doc-extract/references/tables.md`: lattice versus stream, why a `stream` result carries confidence 0.6, and what to do when a borderless table is missed.
- `doc-convert/references/backends.md`: the dependency table from the spec with licenses, plus the AGPL statement.
- `pdf-codegen/references/{tcpdf,fpdf}.md`: the API subset each generator emits and the differences between them.
- `pdf-codegen/references/fonts.md`: the mapping table from `codegen/fonts.py` and what to do about a font with no core equivalent.
- `pdf-codegen/references/templating.md`: turning a `flow`-mode file into a template by replacing values with variables.

- [ ] **Step 7: Run the test to verify it passes**

Run: `uv run pytest tests/test_skills.py -v`
Expected: PASS, 27 tests (5 names × 4 parametrized checks, plus 3 standalone).

- [ ] **Step 8: Run the validator directly**

Run: `uv run python -m dockit.tools.validate_skills skills`
Expected: `ok doc-convert`, `ok doc-extract`, `ok doc-ingest`, `ok pdf-codegen`, `ok pdf-ops`, exit 0.

---

### Task 20: Installation, documentation and worked examples

**Files:**
- Create: `install.sh`, `README.md`, `AGENTS.md`, `.claude-plugin/plugin.json`
- Create: `examples/01-read-a-report.md`, `examples/02-extract-invoice-fields.md`, `examples/03-convert-and-codegen.md`, `examples/04-pdf-operations.md`, `examples/build_samples.py`
- Test: `tests/test_install.py`

**Interfaces:**
- Consumes: `skills/`, `bin/dockit`.
- Produces: `install.sh` with `--project`, `--dry-run`, `--force`, `--uninstall`.

`~/.claude/skills/` and `~/.agents/skills/` together cover Claude Code, Cursor, Codex, GitHub Copilot and Gemini CLI — Cursor reads `.claude/skills/` and `~/.claude/skills/` for compatibility as well as its own `.agents/` paths.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_install.py
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = {"doc-ingest", "doc-extract", "doc-convert", "pdf-codegen", "pdf-ops"}


def test_dry_run_changes_nothing(tmp_path):
    done = subprocess.run(["bash", str(ROOT / "install.sh"), "--dry-run",
                           "--home", str(tmp_path)],
                          capture_output=True, text=True)
    assert done.returncode == 0
    assert not (tmp_path / ".claude").exists()
    assert "doc-ingest" in done.stdout


def test_install_symlinks_into_both_roots(tmp_path):
    subprocess.run(["bash", str(ROOT / "install.sh"), "--home", str(tmp_path)],
                   capture_output=True, text=True, check=True)
    for root in (tmp_path / ".claude" / "skills", tmp_path / ".agents" / "skills"):
        assert {p.name for p in root.iterdir()} == NAMES
        assert all(p.is_symlink() for p in root.iterdir())


def test_install_is_idempotent(tmp_path):
    for _ in range(2):
        subprocess.run(["bash", str(ROOT / "install.sh"), "--home", str(tmp_path)],
                       capture_output=True, text=True, check=True)
    assert len(list((tmp_path / ".claude" / "skills").iterdir())) == 5


def test_project_mode_installs_locally(tmp_path):
    subprocess.run(["bash", str(ROOT / "install.sh"), "--project",
                    "--target", str(tmp_path)],
                   capture_output=True, text=True, check=True)
    assert {p.name for p in (tmp_path / ".claude" / "skills").iterdir()} == NAMES
    assert {p.name for p in (tmp_path / ".agents" / "skills").iterdir()} == NAMES


def test_uninstall_removes_only_our_symlinks(tmp_path):
    subprocess.run(["bash", str(ROOT / "install.sh"), "--home", str(tmp_path)],
                   check=True, capture_output=True)
    stranger = tmp_path / ".claude" / "skills" / "someone-elses"
    stranger.mkdir()
    subprocess.run(["bash", str(ROOT / "install.sh"), "--uninstall",
                    "--home", str(tmp_path)], check=True, capture_output=True)
    assert {p.name for p in (tmp_path / ".claude" / "skills").iterdir()} == \
        {"someone-elses"}


def test_plugin_manifest_is_valid_json():
    manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] and manifest["version"]


def test_agents_md_points_at_the_cli_without_duplicating_the_skills():
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "bin/dockit" in text
    assert "manifest.json" in text
    assert len(text.splitlines()) < 60


def test_every_example_names_a_real_command():
    known = {"ingest", "outline", "grep", "slice", "table", "fields",
             "fields-learn", "schema-new", "convert", "codegen", "split",
             "insert", "merge", "compare", "compress", "rasterize", "doctor"}
    for example in (ROOT / "examples").glob("*.md"):
        for line in example.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("dockit "):
                assert stripped.split()[1] in known, f"{example.name}: {stripped}"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run pytest tests/test_install.py -v`
Expected: FAIL, `install.sh` does not exist.

- [ ] **Step 3: Write `install.sh`**

```bash
#!/usr/bin/env bash
# Symlink dockit's skills into the directories agents discover.
# ~/.claude/skills and ~/.agents/skills together cover Claude Code, Cursor,
# Codex, GitHub Copilot and Gemini CLI.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOME_DIR="$HOME"
TARGET=""
MODE="user"
DRY_RUN=0
FORCE=0
UNINSTALL=0

while [ $# -gt 0 ]; do
  case "$1" in
    --home)      HOME_DIR="$2"; shift 2 ;;
    --target)    TARGET="$2"; shift 2 ;;
    --project)   MODE="project"; shift ;;
    --dry-run)   DRY_RUN=1; shift ;;
    --force)     FORCE=1; shift ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help)
      echo "usage: install.sh [--project] [--target DIR] [--home DIR]"
      echo "                  [--dry-run] [--force] [--uninstall]"
      exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

if [ "$MODE" = "project" ]; then
  BASE="${TARGET:-$PWD}"
else
  BASE="$HOME_DIR"
fi
ROOTS=("$BASE/.claude/skills" "$BASE/.agents/skills")

for dest_root in "${ROOTS[@]}"; do
  [ "$DRY_RUN" -eq 1 ] || mkdir -p "$dest_root"
  for skill in "$ROOT"/skills/*/; do
    name="$(basename "$skill")"
    dest="$dest_root/$name"

    if [ "$UNINSTALL" -eq 1 ]; then
      if [ -L "$dest" ]; then
        [ "$DRY_RUN" -eq 1 ] && echo "would remove $dest" || rm "$dest"
      fi
      continue
    fi

    if [ "$DRY_RUN" -eq 1 ]; then
      echo "would link $name -> $dest"
      continue
    fi
    if [ -e "$dest" ] && [ ! -L "$dest" ]; then
      if [ "$FORCE" -eq 1 ]; then rm -rf "$dest"
      else echo "skipping $dest (exists and is not a symlink; use --force)" >&2
           continue
      fi
    fi
    ln -sfn "${skill%/}" "$dest"
    echo "linked $name -> $dest"
  done
done

if [ "$UNINSTALL" -eq 0 ] && [ "$DRY_RUN" -eq 0 ]; then
  echo
  echo "Installed. Restart your agent so it rediscovers skills."
fi
```

- [ ] **Step 4: Write `.claude-plugin/plugin.json` and `AGENTS.md`**

```json
{
  "name": "dockit",
  "version": "0.1.0",
  "description": "Token-efficient PDF and scanned-document skills: extract text, tables and fields; convert to Word, HTML, JSON, TCPDF, FPDF and searchable PDF; split, insert, compare, compress and rasterize.",
  "author": "project-ai",
  "license": "MIT",
  "skills": ["./skills/doc-ingest", "./skills/doc-extract",
             "./skills/doc-convert", "./skills/pdf-codegen", "./skills/pdf-ops"]
}
```

`AGENTS.md` — a pointer, not a copy of the skills (keep it under 60 lines):

```markdown
# dockit

Local, offline PDF and scanned-document toolkit for coding agents.

If your agent supports Agent Skills, the five skills under `skills/` are
discovered automatically after `./install.sh`. If it does not, use the CLI.

## Setup

    ./setup.sh          # bootstraps uv, the venv, and dependencies
    ./bin/dockit doctor # reports which backends are present

## The one rule

`dockit ingest` turns any PDF or image into a `docpack/`. Read
`docpack/manifest.json` — never `docpack/text.txt`, which holds the whole
document and exists only for `dockit grep` to scan.

    ./bin/dockit ingest report.pdf -o docpack/
    ./bin/dockit outline docpack/
    ./bin/dockit grep docpack/ "revenue" --context 2
    ./bin/dockit slice docpack/ --pages 3-5 --max-tokens 1500

Every command prints one JSON receipt and no document text. The four retrieval
commands above are the exception, and they are bounded by `--max-tokens`.

    ./bin/dockit --help    # the full command list

## Conventions

- Python 3.14 via `uv`. No `pip`; there is none on this machine.
- No AGPL dependencies: PyMuPDF and Ghostscript are never used.
- Tests: `uv run pytest -q`. Fixtures are generated, never committed.
```

- [ ] **Step 5: Write `README.md` and the examples**

`README.md` covers, for a human reader: what the toolkit is, `./setup.sh` then
`./install.sh`, the docpack idea in one paragraph with the 41,200-versus-900
token comparison, a table of the five skills, the full command list, the
licensing stance, and how to run the tests.

`examples/build_samples.py` generates the sample PDFs the examples use, reusing
`tests/fixtures.py` so there is one generator:

```python
"""Build the sample PDFs the examples refer to."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests import fixtures  # noqa: E402

OUT = Path(__file__).resolve().parent / "samples"


def main() -> int:
    OUT.mkdir(exist_ok=True)
    fixtures.make_text_pdf(OUT / "report.pdf")
    fixtures.make_table_pdf(OUT / "tables.pdf")
    fixtures.make_invoice_pdf(OUT / "invoice.pdf")
    fixtures.make_scanned(OUT / "report.pdf", OUT / "scan.pdf")
    print(f"wrote samples to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

The four example files are copy-pasteable runbooks, each opening with
`uv run python examples/build_samples.py`:

1. `01-read-a-report.md` — ingest `report.pdf`, read the manifest, `outline`,
   `grep`, `slice` one page. Shows the receipt at each step and states the token
   cost of each choice.
2. `02-extract-invoice-fields.md` — ingest `invoice.pdf`, run `fields` with the
   bundled invoice schema, then the unresolved-field path: read the slice, and
   `fields-learn` the working strategy so the next invoice costs nothing.
3. `03-convert-and-codegen.md` — the four `convert` targets against
   `report.pdf` and `scan.pdf`, then `codegen` in both modes for both targets,
   including what `--verify` reports without `--lib-path`.
4. `04-pdf-operations.md` — `split` by range and by `--every`, `merge`,
   `insert`, `compare` against an edited copy showing only changed pages
   reported, `compress` with the before/after receipt, and `rasterize`.

- [ ] **Step 6: Make `install.sh` executable and run the test**

Run: `chmod +x install.sh && uv run pytest tests/test_install.py -v`
Expected: PASS, 8 tests.

- [ ] **Step 7: Install for real and confirm discovery**

Run: `./install.sh && ls -l ~/.claude/skills/ ~/.agents/skills/`
Expected: five symlinks in each directory, each pointing into `/var/www/project-ai/skills/`.

- [ ] **Step 8: Run the examples end to end**

Run: `uv run python examples/build_samples.py && ./bin/dockit ingest examples/samples/invoice.pdf -o /tmp/inv && ./bin/dockit fields /tmp/inv --schema schemas/invoice.json`
Expected: the fields receipt reports `"resolved": 5, "unresolved": 0`.

- [ ] **Step 9: Final verification**

Run: `uv run pytest -q && uv run python -m dockit.tools.validate_skills skills && ./bin/dockit doctor`
Expected: all tests pass (roughly 150), all five skills validate, and `doctor` reports no missing backends.

---

## Self-Review

**Spec coverage.** Every section of the spec maps to a task: §4.1 docpack → Task 3; §4.2 receipts → Task 1, with the wording corrected in Task 8 Step 6; §4.3 retrieval → Task 8; §5.1 ingest → Tasks 4–7; §5.2 extract → Tasks 9–11; §5.3 convert → Tasks 12–13; §5.4 codegen → Tasks 14–15; §5.5 ops → Tasks 16–18; §6 dependencies → Task 1 with the no-Ghostscript rule enforced by a test in Task 17; §7 layout → the File Structure table; §8 install → Task 20; §9 testing → Task 2 and each task's own tests.

**One spec correction found and folded in.** §4.2 claimed no command prints document text, which the retrieval commands necessarily contradict. Task 8 Step 6 amends the spec to bound rather than forbid it.

**One interface inconsistency found and fixed.** `strategies.apply` returns a 3-tuple `(value, confidence, page)`; the Task 9 tests unpack two values. The note after Task 9 Step 4 states the arity explicitly and tells the implementer to slice.

**Naming checked across tasks.** `est_tokens`, `DocPack.write_slice`, `raster.render_pages`, `raster.render_page_image`, `page_similarity`, `parse_pages` and `page_stem` are each defined once and referenced with the same signature everywhere. `ingest()`'s `preprocess` parameter is renamed to `preprocess_steps` in Task 7 to stop it shadowing the module, and Task 7 Step 5 says to update the `cli.py` call site.

**Known deferrals, stated rather than hidden.** Codegen verification cannot run on this machine because TCPDF and FPDF are not installed; Task 15 makes the skip explicit and testable rather than pretending otherwise. Bookmark-based splitting has no fixture, since `fpdf2` writes no outline; Task 16 tests the error path and leaves the happy path to the first real bookmarked PDF.

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-08-31-dockit-pdf-agent-skills.md`. Two execution options:

**1. Subagent-Driven (recommended)** — I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** — Execute tasks in this session using executing-plans, batch execution with checkpoints

Which approach?


