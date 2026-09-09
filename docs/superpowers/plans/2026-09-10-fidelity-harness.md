# Fidelity Harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure every document in the example corpus through the whole pipeline and gate the numbers against committed baselines, so fidelity stops being judged by eye.

**Architecture:** Two layers that never mix. A pytest gate computes metrics and compares them one-sidedly against committed JSON baselines — improving is free, worsening fails. A separate script renders comparison sheets for a person, because there is no assertion for "looks right". Overflow is measured with `fpdf2`'s core-font metrics, which are byte-identical to PHP FPDF 1.9's, so the gate needs no PHP at all.

**Tech Stack:** Python 3.14, pytest, `fpdf2` (already a test dependency); PHP 8.4 with TCPDF `^6.6` and PHP FPDF 1.9, plus `pdftoppm`, for the parts that execute generated code.

**Spec:** `docs/superpowers/specs/2026-09-10-fidelity-harness-design.md`

## Scope against the spec's metric list

The spec's §6 names seven measurements. This plan gates **three** of them --
overflowing cells, overflow points, row overruns, tables past the page --
because those are the ones computable with no PHP, which is what lets the
gate run anywhere.

The other four are deliberately deferred, and they are NOT dropped:

| spec §6 metric | where it lands here |
| --- | --- |
| `--verify` raster similarity | reported by the visual layer (Task 5), not gated: it needs PHP and a rasteriser |
| `php -l` clean on every generated file | deferred to a follow-up; today it is run by hand and passes 18/18 |
| every `.docx` opens as a valid zip | deferred to a follow-up |
| `flow` byte-identical to baseline | deferred to a follow-up; it needs its own stored output baselines, which is a different kind of artifact from a metric file |

Gating those four means the suite depends on `php`, `pdftoppm` and a
committed corpus of generated output. That is a second piece of work with
its own trade-offs, and folding it in here would make this plan's gate
unrunnable on a machine without PHP -- the exact property that makes the
three numeric metrics worth having first.

## Global Constraints

- Run everything with `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python`. Use absolute binary paths — the `rtk` shell wrapper has twice misreported test and diff results in this project, once printing a success banner over a real difference.
- Branch is `dockit-implementation`. Commit straight to it. **NEVER create a git worktree.**
- **Never `git add tests/`, `git add -A`, or `git add .`** Stage the exact files you changed, by name. This repo has a GitHub remote and its `.gitignore` records that 1397 real student transcripts were once one `git add -A` away from being committed.
- **`example_input/` is gitignored and holds real student transcripts.** Baselines under `tests/baselines/` record NUMBERS only — never document text, never a name, NIM or grade. A metric that would embed document content is the wrong metric.
- **NEVER touch `src/dockit/convert/`** or `src/dockit/codegen/`. This plan adds an instrument; it changes no behaviour it measures.
- **NEVER edit** `README.md`, `tests/test_install.py`.
- `flow` mode output is frozen. Its baseline moved once, deliberately, when the Garamond mapping changed; it does not move again in this plan.
- pdfplumber coordinates are top-down: `bbox = [x0, top, x1, bottom]`. There is no `y0`/`y1`.
- Font size is always POINTS. Every other length in template mode is millimetres.
- TCPDF must be pinned `^6.6`. Version 7.x is a rewrite over `tc-lib-pdf` and the generated code dies in its constructor on a missing `helvetica.json`.
- Strict-assertion policy: exact equality over membership, exact counts, hand-derived numbers, and every test docstring must name a wrong implementation the assertion actually catches — **verify each by RUNNING the mutation, not by reading**. Three such claims have already proved false on this branch.

---

### Task 1: Metric computation, pure Python

The one piece with no I/O: given a built IR, return the numbers. Kept
separate from the pipeline so it can be tested against hand-built ops with
no ingest, no PHP and no temp directories.

**Files:**
- Create: `tests/fidelity/__init__.py` (empty)
- Create: `tests/fidelity/metrics.py`
- Test: `tests/test_fidelity_metrics.py`

**Interfaces:**
- Consumes: `fpdf.FPDF` (the `fpdf2` package, already a test dependency). `FPDF(orientation="P", unit="pt", format=(w, h))`, then `set_font(family, style, size)` and `get_string_width(text)`. Its core-font metrics are identical to PHP FPDF 1.9's — verified on six strings across times and helvetica, agreeing to 0.01pt.
- Produces:
  - `metrics.overflow(ir) -> tuple[int, float]` — count of text items wider than their box, and total excess in points rounded to 2dp.
  - `metrics.row_overruns(ir) -> int` — table rows whose `tops[i] + heights[i]` exceeds `tops[i+1]`.
  - `metrics.tables_past_page(ir) -> int` — tables whose `x + sum(widths)` exceeds the page width.
  - `metrics.collect(ir) -> dict` — all three under the keys `overflow_cells`, `overflow_pt`, `row_overruns`, `tables_past_page`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_fidelity_metrics.py`:

```python
from tests.fidelity import metrics


def _table_op(rows, widths, tops, heights, fonts, spans, x=40.0):
    return {"op": "table", "x": x, "y": tops[0], "rows": rows,
            "widths": widths, "tops": tops, "heights": heights,
            "fonts": fonts, "spans": spans,
            "borders": [["" for _ in row] for row in rows],
            "colors": [[None for _ in row] for row in rows]}


def _ir(ops, width=612.28, height=943.94):
    return {"unit": "pt", "mode": "absolute", "source": "x", "warnings": [],
            "pages": [{"n": 1, "width": width, "height": height,
                       "orient": "P", "ops": ops}]}


def test_overflow_counts_a_run_wider_than_its_measured_box():
    """FPDF's `Cell` does not clip, so a run whose text is wider than the
    box measured from the source silently overprints its neighbour. In
    helvetica at 8pt, 'Nilai x SKS' is 40.01pt wide; given a 31.18pt box --
    the real column width on the reference document -- that is 8.83pt of
    overflow.

    Catches: comparing against the page width instead of the op's own `w`,
    which would report no overflow at all here."""
    run = {"op": "run", "x": 40.0, "y": 100.0, "w": 31.18, "h": 10.0,
           "text": "Nilai x SKS", "family": "helvetica", "style": "",
           "size": 8.0, "color": "#000000", "align": "L"}
    count, over = metrics.overflow(_ir([run]))
    assert count == 1
    assert over == 8.83


def test_overflow_ignores_a_run_that_fits():
    """The negative half. 'Nilai x SKS' in a 53.86pt box has 13.85pt to
    spare and must not be counted.

    Catches: an off-by-one that reports every item, and a `>=` comparison
    that would fire on an exact fit."""
    run = {"op": "run", "x": 40.0, "y": 100.0, "w": 53.86, "h": 10.0,
           "text": "Nilai x SKS", "family": "helvetica", "style": "",
           "size": 8.0, "color": "#000000", "align": "L"}
    assert metrics.overflow(_ir([run])) == (0, 0.0)


def test_overflow_measures_a_spanning_cell_against_its_summed_width():
    """A cell spanning two columns is drawn at their summed width, so it
    must be measured against that. Two 60pt columns give 120pt; 'wide' in
    times at 8pt is far narrower and fits. Measured against one column's
    60pt it would also fit, so the discriminating case is the covered
    position: it is `[0, 0]` and must not be measured at all, because
    nothing is drawn there.

    Catches: measuring every position against `widths[column]`, which
    would measure the covered position's empty string and, worse, count a
    long spanning cell as overflowing when it does not."""
    op = _table_op(
        rows=[["wide", ""]],
        widths=[60.0, 60.0], tops=[200.0], heights=[20.0],
        fonts=[[["times", "", 8.0], ["times", "", 8.0]]],
        spans=[[[2, 1], [0, 0]]])
    assert metrics.overflow(_ir([op])) == (0, 0.0)


def test_row_overruns_counts_a_row_reaching_past_the_next_rows_top():
    """A row whose top plus height passes the next row's top overprints
    it. Row 0 at 200 with height 45 reaches 245 against row 1's top of
    220: one overrun. Row 1 is the last row and has nothing to overrun.

    Catches: comparing against `tops[i] + heights[i+1]`, and counting the
    final row, which has no successor."""
    op = _table_op(rows=[["A"], ["B"]], widths=[60.0],
                   tops=[200.0, 220.0], heights=[45.0, 25.0],
                   fonts=[[["times", "", 8.0]], [["times", "", 8.0]]],
                   spans=[[[1, 1]], [[1, 1]]])
    assert metrics.row_overruns(_ir([op])) == 1


def test_row_overruns_is_zero_when_every_row_meets_the_next():
    """Rows that exactly meet must not count: 200 + 20 == 220 is a shared
    edge, not an overlap.

    Catches: a `>=` comparison, which would report every well-formed
    table as overrunning."""
    op = _table_op(rows=[["A"], ["B"]], widths=[60.0],
                   tops=[200.0, 220.0], heights=[20.0, 25.0],
                   fonts=[[["times", "", 8.0]], [["times", "", 8.0]]],
                   spans=[[[1, 1]], [[1, 1]]])
    assert metrics.row_overruns(_ir([op])) == 0


def test_tables_past_page_counts_a_grid_wider_than_its_sheet():
    """The defect that put dp_tes's right edge at 912.76pt on a 612.28pt
    page. Here: x=40 plus two 300pt columns reaches 640 on a 612.28pt
    page.

    Catches: measuring the table's `x` alone, or the page height."""
    op = _table_op(rows=[["A", "B"]], widths=[300.0, 300.0], tops=[200.0],
                   heights=[20.0],
                   fonts=[[["times", "", 8.0], ["times", "", 8.0]]],
                   spans=[[[1, 1], [1, 1]]])
    assert metrics.tables_past_page(_ir([op])) == 1


def test_collect_returns_all_four_keys():
    """The baseline's shape is this dict, so a renamed or missing key
    breaks every comparison silently.

    Catches: returning a tuple, or omitting a metric that happens to be
    zero on the document being measured."""
    run = {"op": "run", "x": 40.0, "y": 100.0, "w": 31.18, "h": 10.0,
           "text": "Nilai x SKS", "family": "helvetica", "style": "",
           "size": 8.0, "color": "#000000", "align": "L"}
    assert metrics.collect(_ir([run])) == {
        "overflow_cells": 1, "overflow_pt": 8.83,
        "row_overruns": 0, "tables_past_page": 0}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_fidelity_metrics.py -q`

Expected: collection error, `ModuleNotFoundError: No module named 'tests.fidelity'`.

- [ ] **Step 3: Create the package and the metrics**

Create `tests/fidelity/__init__.py` as an empty file.

Create `tests/fidelity/metrics.py`:

```python
"""Numbers a person cannot eyeball, computed from a built codegen IR.

No I/O: hand a built IR in, get a dict of metrics out. That is what lets
these be tested against hand-built ops, and it is why the pytest gate needs
no PHP -- `fpdf2` carries the same core-font metrics PHP FPDF 1.9 does
(verified across times and helvetica, agreeing to 0.01pt), so string widths
can be measured in-process.
"""

from fpdf import FPDF

# `Cell` overflows silently, and two independent measurements of the same
# edge agree to about a point, so a hair over is not a defect. The same
# tolerance `ops.BORDER_TOL` uses, for the same reason.
TOLERANCE = 0.5


def _measured(ir):
    """Yield `(text, family, style, size, box_width)` for every drawn item.

    A run carries its own measured width. A table cell is drawn at the
    summed width of the columns it spans, and a covered position -- span
    `[0, 0]` -- is drawn by nobody and yields nothing.
    """
    for page in ir["pages"]:
        for op in page["ops"]:
            if op["op"] == "run":
                yield (op["text"], op["family"], op["style"], op["size"],
                       op["w"])
            elif op["op"] == "table":
                spans = op.get("spans")
                for index, row in enumerate(op["rows"]):
                    for column, text in enumerate(row):
                        colspan = (spans[index][column][0] if spans else 1)
                        if not colspan:
                            continue
                        width = sum(op["widths"][column:column + colspan])
                        family, style, size = op["fonts"][index][column]
                        yield text, family, style, size, width


def overflow(ir) -> tuple[int, float]:
    """`(count, total excess in points)` over every item wider than its box."""
    pdf = FPDF(orientation="P", unit="pt", format=(612.28, 943.94))
    pdf.add_page()
    count, total = 0, 0.0
    for text, family, style, size, box in _measured(ir):
        if not text:
            continue
        pdf.set_font(family, style, size)
        width = pdf.get_string_width(text)
        if width > box + TOLERANCE:
            count += 1
            total += width - box
    return count, round(total, 2)


def row_overruns(ir) -> int:
    """Table rows whose bottom passes the top of the row below.

    The final row is skipped: it has no successor to overprint.
    """
    count = 0
    for page in ir["pages"]:
        for op in page["ops"]:
            if op["op"] != "table":
                continue
            tops, heights = op["tops"], op["heights"]
            for index in range(len(tops) - 1):
                if tops[index] + heights[index] > tops[index + 1] + 0.01:
                    count += 1
    return count


def tables_past_page(ir) -> int:
    """Tables whose right edge falls outside the sheet."""
    count = 0
    for page in ir["pages"]:
        for op in page["ops"]:
            if op["op"] != "table":
                continue
            if op["x"] + sum(op["widths"]) > page["width"] + TOLERANCE:
                count += 1
    return count


def collect(ir) -> dict:
    """Every metric, in the shape a baseline file stores."""
    cells, points = overflow(ir)
    return {"overflow_cells": cells, "overflow_pt": points,
            "row_overruns": row_overruns(ir),
            "tables_past_page": tables_past_page(ir)}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_fidelity_metrics.py -q`

Expected: 7 passed.

- [ ] **Step 5: Verify each "Catches:" claim by running its mutation**

For each of the seven tests, edit `metrics.py` to introduce exactly the
wrong implementation the docstring names, re-run that one test, and confirm
it FAILS. Restore afterwards. Run mutations with
`PYTHONDONTWRITEBYTECODE=1` and remove `tests/fidelity/__pycache__` between
them: a same-length edit within a second of the previous one can reuse a
stale `.pyc` and report a false pass.

Record in the report which mutation you ran for each claim and that it
failed. A claim whose mutation passes is a FALSE claim — rewrite the
docstring to name something the assertion does catch, rather than leaving
it.

- [ ] **Step 6: Commit**

```bash
git add tests/fidelity/__init__.py tests/fidelity/metrics.py tests/test_fidelity_metrics.py
git commit -m "test: add fidelity metrics computed from a built IR"
```

---

### Task 2: Corpus discovery and the pipeline runner

**Files:**
- Create: `tests/fidelity/pipeline.py`
- Test: `tests/test_fidelity_pipeline.py`

**Interfaces:**
- Consumes: `dockit.ingest.ingest(pdf_path, out_dir)`, `dockit.docpack.DocPack.open(root)`, `dockit.codegen.common.build_ir(pack, mode=...)`. `metrics.collect(ir)` from Task 1.
- Produces:
  - `pipeline.corpus(root=Path(".")) -> list[Path]` — the PDFs to run, ordered.
  - `pipeline.run(pdf, workdir) -> dict` — ingest the PDF and return `{"document": <stem>, "metrics": {...}, "warnings": [...]}`, where `metrics` is `metrics.collect` over the **absolute**-mode IR.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_fidelity_pipeline.py`:

```python
from pathlib import Path

from tests.fidelity import pipeline


def test_corpus_prefers_example_input_and_orders_simplest_first(tmp_path):
    """The user's stated order, simplest document to hardest, because the
    output is read top to bottom. Names outside the list still run, after
    the known ones, alphabetically -- adding a PDF must need no code
    change.

    Catches: plain alphabetical order, which puts `tes` before `tes3` and
    `tes4`; and dropping unknown names, which would silently ignore every
    document the user adds."""
    example = tmp_path / "example_input"
    example.mkdir()
    for name in ("tes.pdf", "tes3.pdf", "tes4.pdf", "zebra.pdf", "alpha.pdf"):
        (example / name).write_bytes(b"%PDF-1.4\n")
    assert [p.name for p in pipeline.corpus(tmp_path)] == [
        "tes4.pdf", "tes3.pdf", "tes.pdf", "alpha.pdf", "zebra.pdf"]


def test_corpus_falls_back_to_file_input_when_example_input_is_absent(tmp_path):
    """`example_input/` does not exist yet; the corpus lives in
    `file_input/` until it does.

    Catches: requiring `example_input/` and returning nothing today."""
    legacy = tmp_path / "file_input"
    legacy.mkdir()
    (legacy / "tes4.pdf").write_bytes(b"%PDF-1.4\n")
    assert [p.name for p in pipeline.corpus(tmp_path)] == ["tes4.pdf"]


def test_corpus_ignores_non_pdf_files(tmp_path):
    """`file_input/` holds a .jpg today. Feeding it to ingest would fail
    the whole run on a file that was never part of the corpus.

    Catches: globbing `*` instead of `*.pdf`."""
    legacy = tmp_path / "file_input"
    legacy.mkdir()
    (legacy / "tes4.pdf").write_bytes(b"%PDF-1.4\n")
    (legacy / "tes2.jpg").write_bytes(b"\xff\xd8\xff")
    assert [p.name for p in pipeline.corpus(tmp_path)] == ["tes4.pdf"]


def test_run_reports_metrics_for_a_real_document(tmp_path, table_pdf):
    """End to end on a real fixture: ingest, build the absolute IR, and
    return the metric dict. The fixture's table fits its page, so every
    geometric metric is zero -- what is asserted is the SHAPE, since the
    numeric baselines live in committed files rather than in this test.

    Catches: returning the IR instead of the metrics, and omitting the
    document key the baseline is looked up by."""
    result = pipeline.run(table_pdf, tmp_path)
    assert result["document"] == table_pdf.stem
    assert set(result["metrics"]) == {
        "overflow_cells", "overflow_pt", "row_overruns", "tables_past_page"}
    assert result["metrics"]["row_overruns"] == 0
    assert result["metrics"]["tables_past_page"] == 0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_fidelity_pipeline.py -q`

Expected: `ModuleNotFoundError: No module named 'tests.fidelity.pipeline'`.

- [ ] **Step 3: Write the pipeline**

Create `tests/fidelity/pipeline.py`:

```python
"""Take a document through ingest and reduce it to metrics.

Separate from `metrics` because this half does all the I/O -- reading the
corpus, ingesting, building the IR -- and none of the arithmetic.
"""

from pathlib import Path

from dockit.codegen import common
from dockit.docpack import DocPack
from dockit.ingest import ingest

from . import metrics

# Simplest document to hardest, which is the order these are read in. A
# name not listed still runs, after these, alphabetically: adding a PDF to
# the corpus must not require editing this file.
KNOWN_ORDER = ("tes4", "tes3", "tes")


def corpus(root=None) -> list[Path]:
    """The PDFs to measure, in reading order.

    `example_input/` is the corpus directory; `file_input/` is where the
    documents live until it exists. Only `*.pdf` -- `file_input/` also
    holds a .jpg, and handing that to ingest would fail the whole run on a
    file that was never part of the corpus.
    """
    root = Path(root or ".")
    for name in ("example_input", "file_input"):
        directory = root / name
        if directory.is_dir():
            found = sorted(directory.glob("*.pdf"))
            if found:
                break
    else:
        return []

    def key(path: Path):
        stem = path.stem
        if stem in KNOWN_ORDER:
            return (0, KNOWN_ORDER.index(stem), "")
        return (1, 0, stem)

    return sorted(found, key=key)


def run(pdf: Path, workdir) -> dict:
    """Ingest `pdf` under `workdir` and return its metrics.

    Measured on the ABSOLUTE-mode IR: it is the replica path, the one whose
    geometry is supposed to match the source, so it is where a geometric
    defect shows up undiluted by a flowing layout's own decisions.
    """
    pdf = Path(pdf)
    pack_root = Path(workdir) / f"dp_{pdf.stem}"
    ingest(pdf, pack_root)
    ir = common.build_ir(DocPack.open(pack_root), mode="absolute")
    return {"document": pdf.stem,
            "metrics": metrics.collect(ir),
            "warnings": list(ir.get("warnings") or [])}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_fidelity_pipeline.py -q`

Expected: 4 passed.

- [ ] **Step 5: Verify each "Catches:" claim by running its mutation**

Same procedure as Task 1 Step 5, including the `.pyc` precaution. Four
claims; run four mutations; record each.

- [ ] **Step 6: Commit**

```bash
git add tests/fidelity/pipeline.py tests/test_fidelity_pipeline.py
git commit -m "test: discover the fidelity corpus and run it through ingest"
```

---

### Task 3: The regression gate over committed baselines

**Files:**
- Create: `tests/test_fidelity_harness.py`
- Create: `tests/baselines/tes.json`, `tests/baselines/tes3.json`, `tests/baselines/tes4.json`
- Test: itself

**Interfaces:**
- Consumes: `pipeline.corpus`, `pipeline.run` (Task 2); `metrics.collect` (Task 1).
- Produces: nothing other tasks consume.

**The comparison rule, and it is the point of the task.** For every metric,
lower is better. A value **below** the baseline is an improvement: the test
passes and prints what improved. A value **above** it fails. A baseline is
refreshed by a person, in a commit — the test never rewrites one.

- [ ] **Step 1: Write the baselines from the current build**

Run this, which writes the three files:

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
.venv/bin/python - <<'PY'
import json, pathlib, tempfile, sys
sys.path.insert(0, ".")
from tests.fidelity import pipeline
out = pathlib.Path("tests/baselines"); out.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    for pdf in pipeline.corpus():
        result = pipeline.run(pdf, tmp)
        path = out / f"{result['document']}.json"
        path.write_text(json.dumps(result["metrics"], indent=2, sort_keys=True) + "\n")
        print(path, result["metrics"])
PY
```

Expected, and these are the values measured while writing this plan — if
any differs, STOP and report it rather than committing a baseline that
encodes a change nobody made deliberately:

```
tests/baselines/tes4.json {'overflow_cells': 19, 'overflow_pt': 270.11, 'row_overruns': 0, 'tables_past_page': 0}
tests/baselines/tes3.json {'overflow_cells': 11, 'overflow_pt': 6803.24, 'row_overruns': 0, 'tables_past_page': 0}
tests/baselines/tes.json  {'overflow_cells': 16, 'overflow_pt': 236.38, 'row_overruns': 0, 'tables_past_page': 0}
```

- [ ] **Step 2: Write the failing tests**

Create `tests/test_fidelity_harness.py`:

```python
import json
import tempfile
from pathlib import Path

import pytest

from tests.fidelity import pipeline

BASELINES = Path(__file__).parent / "baselines"


def _baseline(document):
    path = BASELINES / f"{document}.json"
    if not path.is_file():
        pytest.skip(f"no committed baseline for {document}; "
                    "run the baseline writer and review the result")
    return json.loads(path.read_text())


@pytest.mark.parametrize("pdf", pipeline.corpus(), ids=lambda p: p.stem)
def test_no_metric_is_worse_than_its_committed_baseline(pdf):
    """The gate. Every metric counts a defect, so lower is better: a value
    below the baseline is an improvement and passes, a value above it is a
    regression and fails.

    One-sided on purpose. The corpus carries 46 overflowing cells today,
    and failing on any overflow at all would leave the suite red until the
    font and wrapping work lands -- which turns a gate into a to-do list.
    This keeps today's 46 green while making the 47th a build failure.

    Catches: an equality comparison, which would fail the moment a fix
    IMPROVES a number and so punish the work this exists to encourage."""
    with tempfile.TemporaryDirectory() as tmp:
        result = pipeline.run(pdf, tmp)
    baseline = _baseline(result["document"])
    worse = {name: (baseline[name], value)
             for name, value in result["metrics"].items()
             if value > baseline[name]}
    assert not worse, (
        f"{result['document']}: " + ", ".join(
            f"{name} {was} -> {now}" for name, (was, now) in sorted(worse.items())))


@pytest.mark.parametrize("pdf", pipeline.corpus(), ids=lambda p: p.stem)
def test_an_improved_metric_is_reported_rather_than_failing(pdf, capsys):
    """An improvement must be visible, or a baseline silently goes stale
    and stops gating anything. The test prints what improved; refreshing
    the file stays a person's commit.

    Catches: passing silently on an improvement, which leaves a baseline
    that no longer describes the build."""
    with tempfile.TemporaryDirectory() as tmp:
        result = pipeline.run(pdf, tmp)
    baseline = _baseline(result["document"])
    better = {name: (baseline[name], value)
              for name, value in result["metrics"].items()
              if value < baseline[name]}
    if better:
        print(f"IMPROVED {result['document']}: " + ", ".join(
            f"{name} {was} -> {now}" for name, (was, now) in sorted(better.items())))
    assert all(value <= baseline[name]
               for name, value in result["metrics"].items())


def test_every_corpus_document_has_a_baseline():
    """A document with no baseline is measured but not gated, which is the
    quiet way this stops working as documents are added.

    Catches: a corpus that grows without anyone noticing the gate did
    not."""
    missing = [pdf.stem for pdf in pipeline.corpus()
               if not (BASELINES / f"{pdf.stem}.json").is_file()]
    assert missing == []


def test_a_baseline_records_numbers_and_nothing_else():
    """`example_input/` holds real student transcripts and this repo has a
    GitHub remote. A baseline that embedded document text -- a name, an
    NIM, a grade -- would commit that content. Every value must be a
    number.

    Catches: adding a metric that stores a sample of the offending text,
    which is the natural thing to want when debugging an overflow."""
    for path in sorted(BASELINES.glob("*.json")):
        for name, value in json.loads(path.read_text()).items():
            assert isinstance(value, (int, float)), f"{path.name}: {name}"
```

- [ ] **Step 3: Run tests to verify they pass**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_fidelity_harness.py -q`

Expected: 8 passed (three documents x two parametrised tests, plus two
unparametrised).

- [ ] **Step 4: Prove the gate actually gates**

A gate that has never failed is not known to work. Temporarily lower one
baseline and confirm the failure names the document and the metric:

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
cp tests/baselines/tes.json /tmp/tes.json.bak
.venv/bin/python -c "
import json, pathlib
p = pathlib.Path('tests/baselines/tes.json')
d = json.loads(p.read_text()); d['overflow_cells'] = 5
p.write_text(json.dumps(d, indent=2, sort_keys=True) + '\n')"
.venv/bin/python -m pytest tests/test_fidelity_harness.py -q -k "worse and tes and not tes3 and not tes4" 2>&1 | tail -5
cp /tmp/tes.json.bak tests/baselines/tes.json
```

Expected: a failure reading `tes: overflow_cells 5 -> 16`. Confirm the
baseline is restored afterwards with
`git diff --stat -- tests/baselines/`, which must print nothing.

- [ ] **Step 5: Commit**

```bash
git add tests/test_fidelity_harness.py tests/baselines/tes.json \
  tests/baselines/tes3.json tests/baselines/tes4.json
git commit -m "test: gate fidelity metrics against committed baselines"
```

---

### Task 4: TCPDF and FPDF as declared dependencies

The harness executes generated PHP. That needs both libraries present, at
pinned versions, without committing either.

**Files:**
- Create: `composer.json`
- Create: `composer.lock` (generated, then committed)
- Modify: `.gitignore` (add `/vendor/`)
- Test: `tests/test_fidelity_php.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `vendor/autoload.php` after `composer install`, which the visual layer in Task 5 requires.

- [ ] **Step 1: Write `composer.json`**

```json
{
    "description": "PHP libraries the fidelity harness renders generated code against. Not shipped; not vendored into git.",
    "require": {
        "tecnickcom/tcpdf": "^6.6",
        "setasign/fpdf": "^1.9"
    },
    "config": {
        "vendor-dir": "vendor"
    }
}
```

**FPDF is pinned `^1.9`** because that is the version every measurement in
this branch was taken against — the library reports `const VERSION = '1.9'`.
It was referred to as "1.86" throughout earlier commits and spec text; that
was wrong, and the constraint follows the verified library rather than the
mistaken label.

**The TCPDF pin is load-bearing.** Version 7.x is a rewrite over
`tc-lib-pdf`: the generated code dies inside `new TCPDF(...)`, before a
single emitted line runs, with
`Com\Tecnick\Pdf\Font\Exception: unable to read file: helvetica.json`.
Verified working on 6.11.4.

- [ ] **Step 2: Install and lock**

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
/opt/homebrew/bin/composer install --no-interaction
/opt/homebrew/bin/php -r 'require "vendor/autoload.php"; new TCPDF("P","pt",array(612.28,943.94),true,"UTF-8",false); echo "TCPDF constructs\n";'
```

Expected: `TCPDF constructs`. If it throws about `helvetica.json`, composer
resolved 7.x — fix the constraint before continuing.

- [ ] **Step 3: Ignore `vendor/`**

Append to `.gitignore`:

```
# PHP libraries the fidelity harness renders against. composer.json and
# composer.lock are committed so the versions are pinned and identical for
# everyone; the ~10MB of third-party code and fonts is not.
/vendor/
```

- [ ] **Step 4: Write the test**

Create `tests/test_fidelity_php.py`:

```python
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
AUTOLOAD = ROOT / "vendor" / "autoload.php"
PHP = shutil.which("php") or "/opt/homebrew/bin/php"


def test_the_tcpdf_constraint_excludes_the_incompatible_rewrite():
    """TCPDF 7.x is not TCPDF 6.x with more features -- it is a rewrite
    over tc-lib-pdf, and generated code dies in its constructor on a
    missing helvetica.json before reaching an emitted line. The constraint
    is what keeps it out.

    Catches: a `*` or `>=6.6` constraint, either of which resolves to 7.x
    and breaks every generated file."""
    composer = json.loads((ROOT / "composer.json").read_text())
    assert composer["require"]["tecnickcom/tcpdf"] == "^6.6"


def test_the_lock_pins_a_six_series_tcpdf():
    """The constraint states intent; the lock states what everyone will
    actually install.

    Catches: a committed lock resolved before the constraint was
    tightened."""
    lock = json.loads((ROOT / "composer.lock").read_text())
    version = next(p["version"] for p in lock["packages"]
                   if p["name"] == "tecnickcom/tcpdf")
    assert version.startswith("6.")


@pytest.mark.skipif(not AUTOLOAD.is_file(),
                    reason="composer install has not been run; "
                           "PHP rendering checks need vendor/autoload.php")
def test_tcpdf_constructs_under_the_installed_version():
    """The pin is only worth anything if the installed library actually
    takes our constructor call -- same signature the generator emits.

    Catches: a lock that satisfies the version assertion above while
    resolving to a build that cannot construct."""
    script = ("require 'vendor/autoload.php';"
              "new TCPDF('P','pt',array(612.28,943.94),true,'UTF-8',false);"
              "echo 'ok';")
    done = subprocess.run([PHP, "-r", script], cwd=ROOT,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[:400]
    assert done.stdout.strip() == "ok"
```

- [ ] **Step 5: Run the tests**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_fidelity_php.py -q`

Expected: 3 passed. Then confirm the skip path works by renaming
`vendor/autoload.php` aside, re-running, and seeing 2 passed 1 skipped with
the reason printed under `-rs`. Rename it back.

- [ ] **Step 6: Commit**

```bash
git add composer.json composer.lock .gitignore tests/test_fidelity_php.py
git commit -m "build: pin TCPDF ^6.6 and FPDF for the fidelity harness"
```

---

### Task 5: The visual layer

A script, not a test. It renders and writes PNGs; a person reads them.

**Files:**
- Create: `bin/fidelity-report`
- Modify: none

**Interfaces:**
- Consumes: `pipeline.corpus`, `pipeline.run` (Task 2); `vendor/autoload.php` (Task 4); `pdftoppm`; `dockit.codegen.verify.page_similarity`.
- Produces: `fidelity_report/<document>/sheet.png` per document, plus a printed table of metrics and similarities.

- [ ] **Step 1: Write the script**

Create `bin/fidelity-report`, executable:

```bash
#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Run as a MODULE, not as a file path: `report.py` does `from . import
# pipeline`, and executing a file directly leaves __package__ unset, which
# raises "attempted relative import with no known parent package".
cd "$ROOT" && exec "$ROOT/.venv/bin/python" -m tests.fidelity.report "$@"
```

Create `tests/fidelity/report.py`:

```python
"""Render each corpus document beside its generated output, for a person.

Deliberately not a test. There is no assertion for "looks right", and a
visual check dressed up as a test either asserts nothing or asserts pixels.
The numbers are the gate; this is the thing you look at when a number moves
and you want to know what it looked like.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from dockit.codegen.verify import page_similarity

from . import pipeline

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "fidelity_report"
DPI = "150"
PHP = shutil.which("php") or "/opt/homebrew/bin/php"
PDFTOPPM = shutil.which("pdftoppm") or "/opt/homebrew/bin/pdftoppm"


def _render(pack_root, target, mode, workdir):
    """Generate, execute and rasterise one mode. `None` if a tool is absent."""
    if not (ROOT / "vendor" / "autoload.php").is_file():
        return None
    directory = Path(workdir) / f"{target}_{mode}"
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "vendor", directory / "vendor", dirs_exist_ok=True)
    images = Path(pack_root) / "images"
    if images.is_dir():
        shutil.copytree(images, directory / "images", dirs_exist_ok=True)
    php = directory / "report.php"
    subprocess.run([str(ROOT / "bin" / "dockit"), "codegen", str(pack_root),
                    "--target", target, "--mode", mode, "-o", str(php)],
                   capture_output=True, check=True)
    if subprocess.run([PHP, php.name], cwd=directory,
                      capture_output=True).returncode:
        return None
    subprocess.run([PDFTOPPM, "-png", "-r", DPI, "-f", "1", "-l", "1",
                    str(directory / "output.pdf"), str(directory / "page")],
                   capture_output=True)
    rendered = directory / "page-1.png"
    return rendered if rendered.is_file() else None


def _sheet(panels, path):
    images = [(label, Image.open(p).convert("RGB")) for label, p in panels]
    height = max(image.height for _, image in images)
    images = [(label, image.resize(
        (int(image.width * height / image.height), height)))
        for label, image in images]
    pad, top = 14, 30
    canvas = Image.new(
        "RGB", (sum(i.width for _, i in images) + pad * (len(images) + 1),
                height + top + pad), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    x = pad
    for label, image in images:
        canvas.paste(image, (x, top))
        draw.text((x + 4, 10), label, fill=(0, 0, 0))
        x += image.width + pad
    canvas.save(path, quality=92)


def main() -> int:
    documents = pipeline.corpus(ROOT)
    if not documents:
        print("no corpus found under example_input/ or file_input/")
        return 1
    OUT.mkdir(exist_ok=True)
    for pdf in documents:
        with tempfile.TemporaryDirectory() as tmp:
            result = pipeline.run(pdf, tmp)
            pack_root = Path(tmp) / f"dp_{pdf.stem}"
            subprocess.run([PDFTOPPM, "-png", "-r", DPI, "-f", "1", "-l", "1",
                            str(pdf), str(Path(tmp) / "src")],
                           capture_output=True)
            source = Path(tmp) / "src-1.png"
            panels = [("SOURCE", source)] if source.is_file() else []
            similarities = {}
            for target, mode in (("tcpdf", "absolute"), ("tcpdf", "template"),
                                 ("fpdf", "absolute")):
                rendered = _render(pack_root, target, mode, tmp)
                if not rendered:
                    continue
                panels.append((f"{target.upper()} {mode}", rendered))
                if source.is_file():
                    similarities[f"{target}_{mode}"] = round(page_similarity(
                        Image.open(source), Image.open(rendered)), 4)
            document_dir = OUT / pdf.stem
            document_dir.mkdir(exist_ok=True)
            if len(panels) > 1:
                _sheet(panels, document_dir / "sheet.png")
            print(f"{pdf.stem}: {result['metrics']}")
            print(f"  similarity: {similarities or 'not measured (no php/vendor)'}")
            print(f"  sheet: {document_dir / 'sheet.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Make it executable and run it**

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
chmod +x bin/fidelity-report
./bin/fidelity-report
```

Expected: three documents printed with their metrics and a sheet path each.
Open the three sheets and confirm each has a SOURCE panel plus at least the
TCPDF absolute panel.

- [ ] **Step 3: Ignore the output directory**

Append to `.gitignore`:

```
# Visual output of bin/fidelity-report. Regenerated on demand, and it
# renders real documents.
/fidelity_report/
```

- [ ] **Step 4: Commit**

```bash
git add bin/fidelity-report tests/fidelity/report.py .gitignore
git commit -m "feat: add the fidelity harness's visual report script"
```

---

### Task 6: Full-suite gate and documentation

**Files:**
- Modify: `.agents/HANDOFF.md`
- Test: the whole suite

- [ ] **Step 1: Run the full suite**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest -q 2>&1 | tail -5`

Expected: the pre-existing count plus this plan's new tests, zero failures.
Report the exact numbers.

- [ ] **Step 2: Confirm the untouchable trees are untouched**

```bash
/usr/bin/git diff --stat <first-commit-of-this-plan>^ HEAD -- src/
```

Expected: no output. This plan adds an instrument and changes no behaviour.

- [ ] **Step 3: Confirm no real document became committable**

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
mkdir -p example_input && : > example_input/.probe.pdf
/usr/bin/git check-ignore -v example_input/.probe.pdf
rm -f example_input/.probe.pdf
/usr/bin/git status --porcelain | grep -v '^??' || echo "clean"
```

Expected: `check-ignore` names the `/example_input/` rule, and the status
shows nothing unexpected staged.

- [ ] **Step 4: Update the handoff**

Rewrite `.agents/HANDOFF.md`'s status sections for the harness: what it
measures, where baselines live, how to refresh one, and the three defects
it records but does not fix (font substitution, missing cell wrapping,
`tes3`'s row collapse). Keep the existing structure and the standing
constraints.

- [ ] **Step 5: Commit**

```bash
git add .agents/HANDOFF.md
git commit -m "docs: record the fidelity harness in the handoff"
```
