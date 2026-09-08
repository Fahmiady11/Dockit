# PHP Codegen Template Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `dockit codegen --mode template`, emitting `example_report`-idiomatic PHP — millimetre units, a named layout block, `Cell` chains per visual row, inferred alignment, optional field-schema placeholders — that someone edits and reuses instead of a frozen replica.

**Architecture:** A third emit mode over the existing absolute op stream. `rows.py` groups run ops into visual rows and resolves per-row alignment as pure data; `common.build_ir` stamps those rows onto each page for `mode="template"`; `template.py` turns rows into PHP with no `SetXY` at all — vertical from `Ln()` gaps, horizontal from alignment. `flow`, `absolute`, and every Word converter are untouched.

**Tech Stack:** Python 3.14, pytest, PHP CLI (`php -l`), FPDF/TCPDF only when `--lib-path` is supplied. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-09-08-codegen-template-mode-design.md`

## Global Constraints

- **The Word converters' output must be unchanged.** `git diff --stat <base>..HEAD -- src/dockit/convert/` must print NOTHING. Importing from `convert/docx_layout.py` is allowed; editing anything under `src/dockit/convert/` is forbidden.
- **Hash zip MEMBER CONTENT, never archive bytes.** A `.docx` is a zip whose entry mtimes have two-second granularity, so archive bytes differ between runs a minute apart while the content is identical. Always use:

  ```python
  def content_hash(path):
      z = zipfile.ZipFile(path)
      h = hashlib.sha256()
      for name in sorted(z.namelist()):
          h.update(name.encode())
          h.update(z.read(name))
      return h.hexdigest()[:16]
  ```

- Word baseline content hashes that must still match at the end:

  | docpack | `to_docx` | `to_docx_exact` | `to_docx_layout` |
  | --- | --- | --- | --- |
  | `ijazah1` | `1b8efa8e7f917072` | `86bc244901815485` | `463744793c5a80df` |
  | `tes` | `7132e86e6a60d104` | `c6f6b21c19edecb7` | `eae41420186bc648` |
  | `tes3` | `8fb552f7a3e3ce1d` | `307f1a0cdc8cc8d1` | `9306b0a5e8edd083` |

- The five Word test files (`test_convert_docx_layout.py`, `test_convert_docx_exact.py`, `test_convert_docx_advanced.py`, `test_convert_docx_html.py`, `test_layout_ir.py`) must report **exactly 297 passed** — the same number, not merely "no failures".
- **`flow` and `absolute` output must not change.**
- "Every coordinate is a point measured from the page top: `bbox = [x0, top, x1, bottom]`. Never read `y0`/`y1`." Millimetres appear only at emit time: `mm = round(pt * 25.4 / 72, 2)`.
- **Font size stays in POINTS.** `SetFont`'s third argument is points in both libraries regardless of the document unit. It is the only non-mm number in generated output.
- "Font handling stays inside the five PDF core fonts. **No `AddFont`**, no font files. An unmapped family is reported as a warning, never worked around."
- "`codegen` must always leave a runnable `.php` behind. Only two exceptions are raised anywhere in this work: `BAD_INPUT` … and `NOT_FOUND` from `DocPack`."
- Every `python`/`pytest` means `.venv/bin/python -m pytest`. **Never use the `rtk` shell wrapper** — it has misreported results, including mangling a `diff` exit code so a failing comparison printed as identical. Use `/usr/bin/diff`, `/usr/bin/grep`, plain `php`.
- Commit straight to `dockit-implementation`. No worktree, no branch, no push.

- **Two pre-existing failures are excluded from every suite gate and are NOT yours to fix.** `tests/test_convert_html_fidelity.py` is untracked work belonging to someone else and its failures are order-dependent; `test_install.py::test_the_mit_claim_is_backed_by_a_licence_file` fails because the README was rewritten without the literal string `MIT-licensed`. Always run the suite as:

  ```bash
  .venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py \
    --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file
  ```

  Baseline under that command is **779 passed, 1 skipped, 1 deselected**. Do not edit `README.md`, `tests/test_install.py`, or the html fidelity file.

### Strict-assertion policy (spec §10.1) — binds every test in this plan

- **Assert equality, not membership.** Where a whole string is impractical, assert the complete statement line, never a fragment.
- **Assert exact counts.** `assert php.count("SetXY(") == 0`, never a range.
- **Every test states, in a comment, the wrong implementation it would catch.** If the answer is "none", delete the test.
- **Every numeric expectation is hand-derived in the docstring**, showing pt, the conversion, and the mm result.
- **Negative assertions accompany positive ones at mode boundaries.**
- **No float tolerance and no `pytest.approx` on emitted PHP.**
- At least one test per emitted construct runs the real pipeline: docpack → `build_ir` → generate → `php -l`.

---

### Task 0: Capture baselines

Writes no source and makes no commit. Both later gates compare against these.

**Files:** none modified.

**Interfaces:**
- Consumes: nothing.
- Produces: `/tmp/tpl_base/` holding the Word hashes and the `flow`/`absolute` outputs the final gate diffs against.

- [ ] **Step 1: Confirm the tree is clean where it matters**

Run:
```bash
git status --short src/dockit/codegen/ src/dockit/cli.py
git log --oneline -1
```
Expected: no output from the first command. `src/dockit/convert/` IS expected to be dirty — those four files carry changes predating this work and must stay untouched.

- [ ] **Step 2: Capture the Word baseline**

Run:
```bash
mkdir -p /tmp/tpl_base
.venv/bin/python - <<'PY' | tee /tmp/tpl_base/word_hashes.txt
import hashlib, warnings, pathlib, zipfile
warnings.filterwarnings("ignore")

def content_hash(path):
    """Zip MEMBER content -- entry mtimes vary between runs, content does not."""
    z = zipfile.ZipFile(path)
    h = hashlib.sha256()
    for name in sorted(z.namelist()):
        h.update(name.encode()); h.update(z.read(name))
    return h.hexdigest()[:16]

from dockit.ingest import ingest
from dockit.docpack import DocPack
from dockit.convert import docx, docx_exact, docx_layout
packs = {"ijazah1": "ijazah1"}
for name, src in (("tes", "file_input/tes.pdf"), ("tes3", "file_input/tes3.pdf")):
    d = f"/tmp/tpl_base/dp_{name}"
    if not pathlib.Path(d).exists():
        ingest(src, d)
    packs[name] = d
for pname, proot in sorted(packs.items()):
    pack = DocPack.open(proot)
    for label, fn in (("to_docx", docx.to_docx),
                      ("to_docx_exact", docx_exact.to_docx_exact),
                      ("to_docx_layout", docx_layout.to_docx_layout)):
        out = f"/tmp/tpl_base/{pname}_{label}.docx"
        fn(pack, out)
        print("%-8s %-16s %s" % (pname, label, content_hash(out)))
PY
```
Expected: nine rows matching the Global Constraints table exactly. **If any hash differs, STOP** — the tree is not at the state the spec was written against, and the whole Word gate is void until that is explained.

- [ ] **Step 3: Capture the flow and absolute baseline**

Run:
```bash
for m in flow absolute; do for t in fpdf tcpdf; do
  .venv/bin/python -m dockit codegen "$(pwd)/ijazah1" --target $t --mode $m \
    -o /tmp/tpl_base/${m}_${t}.php >/dev/null
done; done
ls -1 /tmp/tpl_base/*.php
```
Expected: four files.

- [ ] **Step 4: Record the suite baseline**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
.venv/bin/python -m pytest tests/test_convert_docx_layout.py tests/test_convert_docx_exact.py \
  tests/test_convert_docx_advanced.py tests/test_convert_docx_html.py tests/test_layout_ir.py -q 2>&1 | tail -1
```
Expected: full suite `779 passed, 1 skipped, 1 deselected`; Word files `297 passed`. Note both numbers — every later task compares against them.

---

### Task 1: Row grouping

**Files:**
- Create: `src/dockit/codegen/rows.py`
- Test: `tests/test_codegen_rows.py`

**Interfaces:**
- Consumes: nothing. Pure data in, pure data out — no docpack, no imports from `dockit.convert`.
- Produces:
  - `TOL_FLOOR = 2.0`, `TOL_CAP = 8.0`, `GAP_EPSILON = 1.0`, `ANCHOR_GAP = 40.0`
  - `tolerance(run_ops: list[dict]) -> float`
  - `group(run_ops: list[dict], *, tol: float) -> list[dict]` — each row is `{"top": float, "bottom": float, "cells": list[dict], "gap_before": float}`, `cells` ordered by `x`
  - `resolve_align(row: dict, block_align: str, column: list[float] | None, tol: float) -> str`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_codegen_rows.py`:

```python
from dockit.codegen import rows


def _run(x, y, w, h=15.12, text="x"):
    return {"op": "run", "x": x, "y": y, "w": w, "h": h, "text": text,
            "family": "helvetica", "style": "", "size": 15.12,
            "color": "#000000", "align": "L"}


def test_tolerance_is_four_tenths_of_the_median_line_height():
    """ijazah1 page 1: heights min 13.92, median 15.12, max 29.41.
    0.4 * 15.12 = 6.048 -> 6.05, which sits between the 1.5pt intra-row
    jitter and the 15.6pt smallest inter-row gap.
    Catches: a mean instead of a median (the 29.41 display line would drag
    a mean up past the 15.6pt gap and merge two real rows)."""
    ops = [_run(0, 0, 10, h) for h in (13.92, 15.12, 15.12, 15.12, 29.41)]
    assert rows.tolerance(ops) == 6.05


def test_tolerance_is_clamped_at_the_floor_and_the_cap():
    """A page of tiny type must not get a sub-point tolerance, and a page of
    display type must not get one so wide it merges distinct rows.
    Catches: an unclamped 0.4*median."""
    assert rows.tolerance([_run(0, 0, 10, 1.0)]) == rows.TOL_FLOOR
    assert rows.tolerance([_run(0, 0, 10, 90.0)]) == rows.TOL_CAP


def test_tolerance_of_no_runs_is_the_floor():
    assert rows.tolerance([]) == rows.TOL_FLOOR


def test_two_runs_within_the_tolerance_are_one_row():
    """The real DEKAN/REKTOR pair: y 455.2 and 456.6, 1.4pt apart, at
    x 71.0 and 676.6. They are one visual row with two cells.
    Catches: grouping by exact y equality, which would stack them."""
    built = rows.group([_run(676.62, 456.6, 64.0, text="REKTOR"),
                        _run(71.04, 455.2, 55.2, text="DEKAN")], tol=6.05)
    assert len(built) == 1
    assert [c["text"] for c in built[0]["cells"]] == ["DEKAN", "REKTOR"]


def test_runs_beyond_the_tolerance_are_separate_rows():
    """15.6pt is the smallest real inter-row gap on ijazah1; it must split.
    Catches: a tolerance wide enough to merge consecutive body lines."""
    built = rows.group([_run(0, 100.0, 10, text="a"),
                        _run(0, 115.6, 10, text="b")], tol=6.05)
    assert [c["cells"][0]["text"] for c in built] == ["a", "b"]


def test_cells_within_a_row_are_ordered_left_to_right():
    """Catches: preserving input order, which would emit a Cell chain in the
    wrong order and put REKTOR before DEKAN."""
    built = rows.group([_run(300, 50, 10, text="mid"),
                        _run(600, 51, 10, text="right"),
                        _run(10, 50.5, 10, text="left")], tol=6.05)
    assert [c["text"] for c in built[0]["cells"]] == ["left", "mid", "right"]


def test_row_top_and_bottom_span_all_its_cells():
    """A chain row's height is the tallest cell's extent, not the first's.
    Catches: taking top/bottom from cells[0]."""
    built = rows.group([_run(0, 100.0, 10, h=12.0), _run(200, 101.0, 10, h=20.0)],
                       tol=6.05)
    assert built[0]["top"] == 100.0
    assert built[0]["bottom"] == 121.0


def test_gap_before_is_measured_from_the_previous_rows_bottom():
    """Row 1 spans 100.0-115.12; row 2 starts at 140.0. Gap = 24.88.
    Catches: measuring top-to-top (which would give 40.0 and double-count
    the first row's own height)."""
    built = rows.group([_run(0, 100.0, 10), _run(0, 140.0, 10)], tol=6.05)
    assert built[1]["gap_before"] == 24.88


def test_the_first_rows_gap_before_is_zero():
    """The caller positions the first row from the top margin, not from a Ln.
    Catches: a None that would crash the emitter's formatting."""
    built = rows.group([_run(0, 53.58, 10)], tol=6.05)
    assert built[0]["gap_before"] == 0.0


def test_a_sub_epsilon_gap_is_flattened_to_zero():
    """Measurement jitter must not become a visible Ln(0.4).
    Catches: emitting every computed gap verbatim."""
    built = rows.group([_run(0, 100.0, 10, h=15.0), _run(0, 115.4, 10)], tol=6.05)
    assert built[1]["gap_before"] == 0.0


def test_a_negative_gap_is_flattened_to_zero():
    """Overlapping lines occur in real documents; Ln() cannot move up.
    Catches: passing a negative through to Ln()."""
    built = rows.group([_run(0, 100.0, 10, h=30.0), _run(0, 110.0, 10)], tol=6.05)
    assert built[1]["gap_before"] == 0.0


def test_resolve_align_passes_a_block_alignment_through():
    """A multi-cell row keeps whatever the block-level inference said.
    Catches: an override that fires on chain rows and re-centres a
    two-column signature line."""
    row = {"top": 455.2, "bottom": 470.0,
           "cells": [_run(71.04, 455.2, 55.2), _run(676.62, 456.6, 64.0)],
           "gap_before": 0.0}
    assert rows.resolve_align(row, "left", [71.04, 877.81], 6.05) == "left"


def test_resolve_align_promotes_a_lone_right_hugging_run_to_right():
    """infer_alignment needs two lines to report 'right', so the single-line
    'Nomor: 001055542112025100011' (x 603.12-784.96 against a column ending
    at 877.81) comes back 'left'. Its right edge is 92.85pt short of the
    column, so this row is NOT promoted -- see the next test for one that is.
    Catches: an override with no distance check, which would call every
    single-line row right-aligned."""
    row = {"top": 53.58, "bottom": 67.5,
           "cells": [_run(603.12, 53.58, 181.84)], "gap_before": 0.0}
    assert rows.resolve_align(row, "left", [71.04, 877.81], 6.05) == "left"


def test_resolve_align_promotes_a_run_flush_with_the_column_right_edge():
    """Right edge 875.0 is within tol of the column's 877.81, and the left
    edge is far inside it, so this is right-aligned.
    Catches: never promoting, leaving right-aligned content emitted as 'L'."""
    row = {"top": 53.58, "bottom": 67.5,
           "cells": [_run(700.0, 53.58, 175.0)], "gap_before": 0.0}
    assert rows.resolve_align(row, "left", [71.04, 877.81], 6.05) == "right"


def test_resolve_align_does_not_promote_when_the_block_says_center():
    """A centred line can also end near the column edge; the block-level
    inference already had the whole block's evidence and wins.
    Catches: an override that outranks a positive inference."""
    row = {"top": 53.58, "bottom": 67.5,
           "cells": [_run(700.0, 53.58, 175.0)], "gap_before": 0.0}
    assert rows.resolve_align(row, "center", [71.04, 877.81], 6.05) == "center"


def test_resolve_align_without_a_column_returns_the_block_alignment():
    """A single-block page has no measurable column; nothing to promote against.
    Catches: a None-column crash."""
    row = {"top": 0.0, "bottom": 15.0, "cells": [_run(700.0, 0.0, 175.0)],
           "gap_before": 0.0}
    assert rows.resolve_align(row, "left", None, 6.05) == "left"


def test_group_on_the_real_reference_page_finds_the_signature_chain_rows():
    """End-to-end against the real docpack: ijazah1 page 1 has 23 runs which
    must collapse to 20 rows -- three of them chain rows (DEKAN/REKTOR, the
    two names, the two NIPs), the rest single-cell.
    Catches: any tolerance that merges body lines or splits the pairs."""
    from dockit.docpack import DocPack
    from dockit.codegen import common
    ir = common.build_ir(DocPack.open("ijazah1"), mode="absolute")
    runs = [o for o in ir["pages"][0]["ops"] if o["op"] == "run"]
    assert len(runs) == 23
    built = rows.group(runs, tol=rows.tolerance(runs))
    assert len(built) == 20
    assert sum(1 for r in built if len(r["cells"]) == 2) == 3
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_codegen_rows.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'dockit.codegen.rows'`

- [ ] **Step 3: Write the implementation**

Create `src/dockit/codegen/rows.py`:

```python
"""Run ops -> the visual rows a flowing template emits.

Pure data: no docpack, and deliberately no import from `dockit.convert`.
Template mode needs one gap that `convert.docx_layout.infer_alignment` does
not cover, and closing it here rather than there is what keeps the Word
converters unaffected, part for part.

Every coordinate is a point measured from the page top, the convention the
rest of this package uses. Millimetres happen at emit time, not here.
"""

import statistics

# A row's members are the runs whose tops agree to within a fraction of the
# page's own line height. 0.4 was chosen against the reference document,
# where intra-row jitter is 1.5pt and the smallest real inter-row gap is
# 15.6pt: 0.4 * 15.12 = 6.05 separates them with room on both sides.
TOL_RATIO = 0.4
TOL_FLOOR = 2.0
TOL_CAP = 8.0

# A gap smaller than this is measurement noise, not layout, and must not
# become a visible Ln() in the generated file.
GAP_EPSILON = 1.0

# A gap this large reads as a deliberate seam -- the 82.8pt before the
# signature block on the reference page. The emitter marks these so the
# fragile points of a flowing document are visible.
ANCHOR_GAP = 40.0


def tolerance(run_ops: list[dict]) -> float:
    """The y-agreement window for one page, clamped to a sane band.

    Median, not mean: one display-size line on an otherwise 15pt page would
    drag a mean past the real inter-row gap and merge two rows.
    """
    heights = [op["h"] for op in run_ops if op.get("h")]
    if not heights:
        return TOL_FLOOR
    raw = round(TOL_RATIO * statistics.median(heights), 2)
    return min(TOL_CAP, max(TOL_FLOOR, raw))


def group(run_ops: list[dict], *, tol: float) -> list[dict]:
    """Runs -> rows, in reading order, each with the gap above it.

    A row's `top`/`bottom` span every cell in it, because a chain row's two
    cells can differ in height and the taller one owns the row.
    """
    ordered = sorted(run_ops, key=lambda op: (op["y"], op["x"]))
    built: list[dict] = []
    for op in ordered:
        if built and abs(op["y"] - built[-1]["top"]) <= tol:
            built[-1]["cells"].append(op)
            built[-1]["bottom"] = max(built[-1]["bottom"], op["y"] + op["h"])
            continue
        built.append({"top": op["y"], "bottom": op["y"] + op["h"],
                      "cells": [op], "gap_before": 0.0})

    for row in built:
        row["cells"].sort(key=lambda op: op["x"])

    for index in range(1, len(built)):
        gap = built[index]["top"] - built[index - 1]["bottom"]
        built[index]["gap_before"] = round(gap, 2) if gap >= GAP_EPSILON else 0.0
    return built


def resolve_align(row: dict, block_align: str, column: list[float] | None,
                  tol: float) -> str:
    """The row's alignment: the block's, unless a lone run hugs the right.

    `infer_alignment` needs two or more lines before it will report "right",
    so a single-line right-aligned run comes back "left". That gap is closed
    here, for one cell only, and only when the block inference had nothing
    positive to say -- a "center" verdict was reached with the whole block's
    evidence and outranks this.
    """
    if block_align != "left" or column is None or len(row["cells"]) != 1:
        return block_align
    cell = row["cells"][0]
    right_edge = cell["x"] + cell["w"]
    hugs_right = abs(column[1] - right_edge) <= tol
    clear_of_left = cell["x"] - column[0] > tol
    return "right" if hugs_right and clear_of_left else block_align
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_codegen_rows.py -v`
Expected: 17 passed

- [ ] **Step 5: Run the full suite and the Word gate**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
git diff --stat -- src/dockit/convert/ | tail -1
```
Expected: `796 passed, 1 skipped, 1 deselected` (779 + 17). The `git diff --stat` must print NOTHING for `src/dockit/convert/` beyond the four pre-existing dirty files — compare against the Task 0 record; no new file may appear.

- [ ] **Step 6: Commit**

```bash
git add src/dockit/codegen/rows.py tests/test_codegen_rows.py
git commit -m "feat: group run ops into visual rows for template mode

Rows are the unit a flowing template emits: runs whose tops agree within a
fraction of the page's median line height. On the reference document that
window is 6.05pt, between 1.5pt of intra-row jitter and a 15.6pt smallest
inter-row gap, so the two-column signature lines group correctly while body
lines stay apart.

Also closes one alignment gap locally rather than in convert/docx_layout.py:
infer_alignment needs two lines before it reports 'right', so a lone
right-hugging run is promoted here. Editing the shared inference would put
the Word converters at risk for a codegen-only need."
```

---

### Task 2: Template emitter core

**Files:**
- Create: `src/dockit/codegen/template.py`
- Modify: `src/dockit/codegen/common.py` (`MODES`, template routing, row stamping)
- Test: `tests/test_codegen_template.py`

**Interfaces:**
- Consumes: `rows.tolerance`, `rows.group`, `rows.resolve_align` (Task 1); `geometry`, `fonts`, `emit.php_string` (phase 1); `convert.docx_layout.infer_alignment` and `text_column` — **imported, never edited**.
- Produces:
  - `common.MODES == ("flow", "absolute", "template")`
  - For `mode="template"`, each page dict additionally carries `"rows": list[dict]` with each row's `"align"` resolved, and each row's `"anchor"` bool (`gap_before > rows.ANCHOR_GAP`)
  - `template.mm(pt: float) -> float`
  - `template.layout_vars(page: dict) -> dict` with keys `mar_side`, `mar_top`, `p_width`, `p_height`, `r_width`, `linesize`, `d_font`, `d_size`
  - `template.generate(ir: dict, *, lib_path: str | None = None, class_name: str = "FPDF") -> str`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_codegen_template.py`:

```python
from dockit.codegen import common, template
from dockit.docpack import DocPack


def _ir():
    return common.build_ir(DocPack.open("ijazah1"), mode="template")


def test_mm_converts_points_at_the_pdf_ratio():
    """71.04pt * 25.4/72 = 25.0613... -> 25.06.
    935.52pt * 25.4/72 = 330.0288 -> 330.03.
    609.60pt * 25.4/72 = 215.0466... -> 215.05.
    Catches: a 25.4/72.27 TeX-point ratio, or truncation instead of rounding."""
    assert template.mm(71.04) == 25.06
    assert template.mm(935.52) == 330.03
    assert template.mm(609.60) == 215.05


def test_template_mode_is_accepted_and_absolute_is_unchanged():
    """Negative half of the mode boundary: adding a third mode must not
    perturb the second.
    Catches: routing template through a path that also alters absolute."""
    assert common.MODES == ("flow", "absolute", "template")
    absolute = common.build_ir(DocPack.open("ijazah1"), mode="absolute")
    assert "rows" not in absolute["pages"][0]
    assert absolute["pages"][0]["ops"][0]["op"] in {"run", "rule", "box",
                                                    "image", "table"}


def test_template_ir_carries_rows_with_resolved_alignment():
    """ijazah1 page 1: 23 runs -> 20 rows. The masthead block is centred and
    the signature row is left.
    Catches: stamping every row 'left', which is what the run ops carry."""
    page = _ir()["pages"][0]
    assert len(page["rows"]) == 20
    aligns = [r["align"] for r in page["rows"]]
    assert aligns.count("center") == 16
    assert page["rows"][0]["align"] == "left"


def test_layout_vars_derive_from_the_measured_page():
    """min content x 71.04pt -> 25.06mm; min content y 53.58pt -> 18.90mm;
    page 935.52 x 609.60pt -> 330.03 x 215.05mm; median line 15.12pt ->
    5.33mm. Modal font across 23 runs is helvetica at 15.12pt, 16 of them.
    Catches: hardcoded A4 margins, or a mean font size instead of the mode."""
    v = template.layout_vars(_ir()["pages"][0])
    assert v["mar_side"] == 25.06
    assert v["mar_top"] == 18.90
    assert v["p_width"] == 330.03
    assert v["p_height"] == 215.05
    assert v["linesize"] == 5.33
    assert v["d_font"] == "helvetica"
    assert v["d_size"] == 15.12


def test_the_config_block_is_emitted_verbatim():
    """The whole block, asserted line for line -- this is the file's contract
    with whoever edits it.
    Catches: a reordered or renamed variable, and a missing points comment."""
    php = template.generate(_ir())
    for line in ("$mar_side  = 25.06;   // mm",
                 "$mar_top   = 18.90;   // mm",
                 "$p_width   = 330.03;  // mm",
                 "$p_height  = 215.05;  // mm",
                 "$r_width   = $p_width - ($mar_side * 2);",
                 "$linesize  = 5.33;    // mm",
                 "$border    = 0;",
                 "$d_font    = 'helvetica';",
                 "$d_size    = 15.12;   // POINTS, not mm"):
        assert line in php, line


def test_template_output_contains_no_setxy_and_no_points():
    """The defining property of this mode. absolute keeps SetXY; template
    must not have a single one.
    Catches: reusing emit.page_ops, which positions every op absolutely."""
    php = template.generate(_ir())
    assert php.count("SetXY(") == 0
    assert php.count("SetX(") == 0
    absolute = common.build_ir(DocPack.open("ijazah1"), mode="absolute")
    from dockit.codegen.fpdf import generate as absolute_generate
    assert absolute_generate(absolute).count("SetXY(") > 0


def test_the_document_opens_in_millimetres_at_the_measured_size():
    """Catches: emitting 'A4', or the pt page size, or the wrong orientation."""
    php = template.generate(_ir())
    assert "$pdf = new FPDF('L', 'mm', array(330.03, 215.05));" in php


def test_a_single_cell_row_emits_one_full_width_cell():
    """'Terakreditasi Baik Sekali, ...' is a centred single-cell row of
    height 13.92pt -> 4.91mm. Full width so the alignment has the column to
    work against -- that is what re-centres a longer value.
    Catches: emitting the measured run width, which would pin the text."""
    php = template.generate(_ir())
    assert ("$pdf->Cell($r_width, 4.91, 'Terakreditasi Baik Sekali, Keputusan "
            "BAN-PT Nomor 8320/SK/BAN-PT/Ak.KP/S/X/2022, tanggal 19 Agustus "
            "2025', $border, 1, 'C');") in php


def test_a_chain_row_emits_cells_with_padding_and_one_line_break():
    """DEKAN at x 71.04 w 55.2pt -> 19.47mm; gap to REKTOR at 676.62 is
    550.38pt -> 194.17mm; REKTOR w 64.0pt -> 22.58mm. Only the last cell
    carries ln=1.
    Catches: stacking the pair as two rows, or breaking after every cell."""
    php = template.generate(_ir())
    assert "$pdf->Cell(19.47, 5.84, 'DEKAN', $border, 0, 'L');" in php
    assert "$pdf->Cell(194.17, 5.84, '', $border, 0, 'L');" in php
    assert "$pdf->Cell(22.58, 5.84, 'REKTOR', $border, 1, 'L');" in php


def test_vertical_rhythm_uses_ln_and_never_a_zero():
    """Gaps become Ln(); a flattened sub-epsilon gap must emit nothing.
    Catches: emitting Ln(0) for jitter, which clutters the file."""
    php = template.generate(_ir())
    assert "$pdf->Ln(" in php
    assert "$pdf->Ln(0);" not in php
    assert "$pdf->Ln(0.0);" not in php


def test_an_anchored_seam_is_commented():
    """The signature block's row starts at 539.42pt, and the gap above it is
    67.68pt -- over the 40pt ANCHOR_GAP threshold, so the emitter marks it.
    539.42pt * 25.4/72 = 190.2977... -> 190.30mm.
    Catches: silently flowing past the points a reader most needs to see."""
    php = template.generate(_ir())
    assert "// anchored in source at y=190.30mm" in php


def test_setfont_is_written_against_the_config_variables_when_modal():
    """16 of 23 runs are helvetica 15.12; those emit against $d_font/$d_size
    so an editor changes the document's face in one place.
    Catches: emitting the literal family and size on every call."""
    php = template.generate(_ir())
    assert "$pdf->SetFont($d_font, '', $d_size);" in php


def test_setfont_is_suppressed_when_unchanged():
    """Consecutive rows in the same face must not restate it.
    Catches: a SetFont before every Cell, tripling the file."""
    php = template.generate(_ir())
    assert php.count("$pdf->SetFont($d_font, '', $d_size);") < 16


def test_tcpdf_target_differs_only_in_its_preamble():
    """Catches: a TCPDF path that diverges in the row emission itself."""
    php = template.generate(_ir(), class_name="TCPDF")
    assert "$pdf = new TCPDF('L', 'mm', array(330.03, 215.05)" in php
    assert "$pdf->Cell(19.47, 5.84, 'DEKAN', $border, 0, 'L');" in php


def test_generated_template_lints(tmp_path):
    """The real pipeline end to end: docpack -> build_ir -> generate -> php -l.
    Catches: any syntax error a string assertion would miss."""
    import shutil, subprocess
    if shutil.which("php") is None:
        import pytest
        pytest.skip("php is not installed")
    out = tmp_path / "t.php"
    out.write_text(template.generate(_ir()), encoding="utf-8")
    done = subprocess.run(["php", "-l", str(out)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_codegen_template.py -v`
Expected: FAIL — `ImportError: cannot import name 'template'`

- [ ] **Step 3: Add template mode to `build_ir`**

In `src/dockit/codegen/common.py`, change `MODES` and add row stamping. Replace the `MODES` line:

```python
MODES = ("flow", "absolute", "template")
```

Add the import beside the existing ones:

```python
from . import geometry, ops, rows
from ..convert.docx_layout import infer_alignment, text_column
```

In `build_ir`, where the mode is dispatched, route `template` to the absolute builders and then stamp rows. Replace the `if mode == "flow": ... else: ...` dispatch with:

```python
        if mode == "flow":
            page_ops, page_warnings = _flow_ops(
                pack, page["n"], tables_by_page.get(page["n"], []))
        else:
            page_ops, page_warnings = _absolute_ops(
                pack, page["n"], tables_by_page.get(page["n"], []))
        warnings.extend(page_warnings)

        entry = {"n": page["n"], "width": width, "height": height,
                 "orient": orient, "ops": page_ops}
        if mode == "template":
            entry["rows"] = _template_rows(pack, page["n"], page_ops)
        out_pages.append(entry)
```

and add the helper:

```python
def _template_rows(pack, n, page_ops) -> list[dict]:
    """The page's runs as aligned visual rows.

    Alignment is inferred per BLOCK, because a block is the unit that has
    enough lines for the inference to mean anything, and then applied to the
    rows those lines fall in. `infer_alignment` and `text_column` are
    imported from the docx converter unchanged -- one alignment rule for the
    whole project, and the Word path must stay untouched.
    """
    runs = [op for op in page_ops if op["op"] == "run"]
    if not runs:
        return []

    blocks = pack.page_blocks(n)
    column = text_column(blocks)
    page_center = None
    for entry in pack.manifest()["pages_index"]:
        if entry["n"] == n and entry.get("width"):
            page_center = float(entry["width"]) / 2
            break

    lines_by_block: dict[str, list[list[float]]] = {}
    for line in pack.page_lines(n):
        lines_by_block.setdefault(line.get("block"), []).append(line["bbox"])
    align_by_block = {
        block_id: infer_alignment(bboxes, column, page_center=page_center)
        for block_id, bboxes in lines_by_block.items()}

    # A run carries no block id, so it is matched to one by vertical
    # containment -- the same line geometry produced both.
    def block_align_for(run):
        for block in blocks:
            x0, top, x1, bottom = block["bbox"]
            if top - 1.0 <= run["y"] <= bottom + 1.0:
                return align_by_block.get(block["id"], "left")
        return "left"

    tol = rows.tolerance(runs)
    built = rows.group(runs, tol=tol)
    for row in built:
        block_align = block_align_for(row["cells"][0])
        row["align"] = rows.resolve_align(row, block_align, column, tol)
        row["anchor"] = row["gap_before"] > rows.ANCHOR_GAP
    return built
```

- [ ] **Step 4: Write the emitter**

Create `src/dockit/codegen/template.py`:

```python
"""Template mode: rows -> PHP in the `example_report` idiom.

Fully flowing. There is no `SetXY` here at all: vertical position comes from
`Ln()` gaps between rows, horizontal from each row's alignment against
`$r_width`. That is what lets a longer value re-centre itself, and it is the
whole difference from `absolute`, which pins every run.

Everything emitted is millimetres EXCEPT a font size, which both libraries
take in points whatever unit the document was constructed with.
"""

import statistics

from . import rows
from .emit import php_string
from .fonts import map_font  # noqa: F401  (kept for parity with the other emitters)

MM_PER_PT = 25.4 / 72
DEFAULT_REQUIRE_FPDF = "require_once __DIR__ . '/fpdf/fpdf.php';"
DEFAULT_REQUIRE_TCPDF = "require_once __DIR__ . '/vendor/autoload.php';"


def mm(pt: float) -> float:
    """Points -> millimetres, 2dp. The only unit conversion in this module."""
    return round(float(pt) * MM_PER_PT, 2)


def layout_vars(page: dict) -> dict:
    """The named layout block, derived from the page's own measurements.

    `d_font`/`d_size` are the MODAL family and size, not the mean: the point
    is that most `SetFont` calls can then be written against the variables,
    which is what makes the face editable in one place.
    """
    runs = [op for op in page["ops"] if op["op"] == "run"]
    if runs:
        mar_side = mm(min(op["x"] for op in runs))
        mar_top = mm(min(op["y"] for op in runs))
        linesize = mm(statistics.median([op["h"] for op in runs]))
        faces: dict[tuple, int] = {}
        for op in runs:
            key = (op["family"], op["size"])
            faces[key] = faces.get(key, 0) + 1
        family, size = max(faces.items(), key=lambda kv: kv[1])[0]
    else:
        mar_side = mar_top = linesize = 0.0
        family, size = "helvetica", 11.0
    return {"mar_side": mar_side, "mar_top": mar_top,
            "p_width": mm(page["width"]), "p_height": mm(page["height"]),
            "r_width": mm(page["width"]) - mar_side * 2,
            "linesize": linesize, "d_font": family, "d_size": size}


def _config_block(v: dict) -> list[str]:
    return [
        f"$mar_side  = {v['mar_side']};   // mm",
        f"$mar_top   = {v['mar_top']};   // mm",
        f"$p_width   = {v['p_width']};  // mm",
        f"$p_height  = {v['p_height']};  // mm",
        "$r_width   = $p_width - ($mar_side * 2);",
        f"$linesize  = {v['linesize']};    // mm",
        "$border    = 0;",
        f"$d_font    = {php_string(v['d_font'])};",
        f"$d_size    = {v['d_size']};   // POINTS, not mm",
    ]


class _Font:
    """Tracks the last emitted face so an unchanged one is not restated."""

    def __init__(self, modal: tuple):
        self.modal = modal
        self.current = None

    def line(self, family: str, style: str, size: float) -> list[str]:
        key = (family, style, size)
        if key == self.current:
            return []
        self.current = key
        if (family, size) == self.modal:
            return [f"$pdf->SetFont($d_font, {php_string(style)}, $d_size);"]
        return [f"$pdf->SetFont({php_string(family)}, {php_string(style)}, "
                f"{size});"]


def _row_lines(row: dict, font: _Font, r_width_expr: str) -> list[str]:
    """One visual row: a full-width Cell, or a padded chain of them."""
    out: list[str] = []
    if row["gap_before"]:
        out.append(f"$pdf->Ln({mm(row['gap_before'])});")
    if row.get("anchor"):
        out.append(f"// anchored in source at y={mm(row['top'])}mm")

    height = mm(row["bottom"] - row["top"])
    cells = row["cells"]

    if len(cells) == 1:
        cell = cells[0]
        out += font.line(cell["family"], cell["style"], cell["size"])
        out.append(f"$pdf->Cell({r_width_expr}, {height}, "
                   f"{php_string(cell['text'])}, $border, 1, "
                   f"{php_string(row['align'])});")
        return out

    for index, cell in enumerate(cells):
        out += font.line(cell["family"], cell["style"], cell["size"])
        last = index == len(cells) - 1
        out.append(f"$pdf->Cell({mm(cell['w'])}, {height}, "
                   f"{php_string(cell['text'])}, $border, "
                   f"{1 if last else 0}, {php_string(row['align'])});")
        if not last:
            gap = cells[index + 1]["x"] - (cell["x"] + cell["w"])
            if gap > 0:
                out.append(f"$pdf->Cell({mm(gap)}, {height}, '', $border, 0, "
                           "'L');")
    return out


def generate(ir: dict, *, lib_path: str | None = None,
             class_name: str = "FPDF") -> str:
    is_tcpdf = class_name.upper().startswith("TCPDF")
    default_require = DEFAULT_REQUIRE_TCPDF if is_tcpdf else DEFAULT_REQUIRE_FPDF
    require = (f"require_once {php_string(lib_path)};" if lib_path
               else default_require)

    pages = ir["pages"]
    first = pages[0] if pages else {"orient": "P", "width": 595.28,
                                    "height": 841.89, "ops": [], "rows": []}
    v = layout_vars(first)

    lines = [
        "<?php",
        f"// Generated by dockit from {ir['source']} (mode: template).",
        "// This file FLOWS: a row's position depends on the height of",
        "// everything above it. A block that must sit at a fixed position",
        "// should use SetY -- the anchored-seam comments below mark where.",
        require,
        "",
    ] + _config_block(v) + [""]

    ctor = (f"{php_string(first['orient'])}, 'mm', "
            f"array($p_width, $p_height)")
    if is_tcpdf:
        lines.append(f"$pdf = new {class_name}({ctor}, true, 'UTF-8', false);")
        lines.append("$pdf->SetPrintHeader(false);")
        lines.append("$pdf->SetPrintFooter(false);")
    else:
        lines.append(f"$pdf = new {class_name}({ctor});")
    lines += ["$pdf->SetMargins($mar_side, $mar_top, $mar_side);",
              "$pdf->SetAutoPageBreak(true, $mar_top);", ""]

    modal = (v["d_font"], v["d_size"])
    for page in pages:
        lines.append("$pdf->AddPage();")
        font = _Font(modal)
        for row in page.get("rows", []):
            lines += _row_lines(row, font, "$r_width")
        lines.append("")

    lines += [("$pdf->Output(__DIR__ . '/output.pdf', 'F');" if is_tcpdf
               else "$pdf->Output('F', __DIR__ . '/output.pdf');"), ""]
    return "\n".join(lines)
```

Note the constructor is emitted with the literal orientation but the `$p_width`/`$p_height` VARIABLES, so editing the config block actually changes the page.

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_codegen_template.py -v`
Expected: 15 passed

- [ ] **Step 6: Verify the mode boundary and the Word gate**

Run:
```bash
for m in flow absolute; do for t in fpdf tcpdf; do
  .venv/bin/python -m dockit codegen "$(pwd)/ijazah1" --target $t --mode $m -o /tmp/chk_${m}_${t}.php >/dev/null
  /usr/bin/diff -q /tmp/tpl_base/${m}_${t}.php /tmp/chk_${m}_${t}.php && echo "$m/$t identical" || echo "$m/$t CHANGED"
done; done
git diff --stat -- src/dockit/convert/
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
```
Expected: four `identical` lines; `src/dockit/convert/` showing only the four pre-existing dirty files from Task 0; `811 passed, 1 skipped, 1 deselected` (796 + 15).

- [ ] **Step 7: Commit**

```bash
git add src/dockit/codegen/template.py src/dockit/codegen/common.py \
        tests/test_codegen_template.py
git commit -m "feat: add template mode emitter

--mode template emits example_report-idiomatic PHP: millimetre units, a named
layout block whose values are derived from the page's own measurements, and a
Cell chain per visual row. Fully flowing -- no SetXY anywhere -- so vertical
position comes from Ln() gaps and horizontal from inferred alignment, which
is what lets a longer value re-centre itself.

build_ir gains the mode and stamps aligned rows onto each page. Alignment is
inferred per block by convert/docx_layout.infer_alignment, imported unchanged:
the Word converters output must stay identical part for part."
```

---

### Task 3: Tables in the flow

**Files:**
- Modify: `src/dockit/codegen/template.py` (append `_table_lines`, call it from `generate`)
- Modify: `src/dockit/codegen/common.py` (`_template_rows` returns table ops interleaved)
- Test: `tests/test_codegen_template.py` (append)

**Interfaces:**
- Consumes: the `table` op from phase 1 — `{"op": "table", "x", "y", "rows", "widths", "heights", "fonts", "borders", "tops"}`.
- Produces: rows list may contain `{"kind": "table", "op": <table op>, "gap_before": float}` entries alongside text rows. Text rows gain `"kind": "text"`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_template.py`:

```python
def test_a_table_emits_a_cell_grid_in_the_flow(tmp_path):
    """A genuine table document (the table_pdf fixture has a stub block, so
    the phase-1 anti-duplication rule keeps its table op). Its grid must emit
    as Cell chains with Ln between rows, and still no SetXY.
    Catches: dropping tables entirely in template mode, or positioning the
    grid absolutely inside an otherwise flowing file."""
    from tests import fixtures
    from dockit.ingest import ingest
    src = fixtures.make_table_pdf(tmp_path / "t.pdf")
    ingest(src, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    php = template.generate(ir)
    assert php.count("SetXY(") == 0
    assert "$pdf->Ln(" in php
    header = fixtures.GROUND_TRUTH["table"]["header"][0]
    assert php.count(f"'{header}'") == 1


def test_a_table_row_breaks_only_on_its_last_cell(tmp_path):
    """Catches: ln=1 on every cell, which would stack a table one cell per
    line."""
    from tests import fixtures
    from dockit.ingest import ingest
    src = fixtures.make_table_pdf(tmp_path / "t.pdf")
    ingest(src, tmp_path / "dp")
    php = template.generate(common.build_ir(DocPack.open(tmp_path / "dp"),
                                            mode="template"))
    grid = [ln for ln in php.splitlines() if ln.startswith("$pdf->Cell(")]
    assert any(ln.rstrip().endswith("0, 'L');") for ln in grid)
    assert any(ln.rstrip().endswith("1, 'L');") for ln in grid)


def test_the_false_positive_table_is_still_skipped_in_template_mode():
    """ijazah1's stream table has no stub block, so its text is already in
    the run stream. The phase-1 rule must apply here too.
    Catches: reintroducing the duplicate-text bug in the new mode."""
    ir = _ir()
    php = template.generate(ir)
    assert any("skipped to avoid duplication" in w for w in ir["warnings"])
    assert php.count("'KEMENTERIAN PENDIDIKAN, KEBUDAYAAN, RISET, DAN "
                     "TEKNOLOGI'") == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_codegen_template.py -k table -v`
Expected: FAIL — tables are absent from template output

- [ ] **Step 3: Interleave table ops into the rows list**

In `src/dockit/codegen/common.py`, at the end of `_template_rows`, before the return, tag text rows and merge tables in document order:

```python
    for row in built:
        row["kind"] = "text"

    tables = [op for op in page_ops if op["op"] == "table"]
    if tables:
        merged = built + [{"kind": "table", "op": op, "top": op["y"],
                           "bottom": op["y"] + sum(op["heights"]),
                           "cells": [], "align": "left", "anchor": False,
                           "gap_before": 0.0} for op in tables]
        merged.sort(key=lambda r: r["top"])
        previous_bottom = None
        for row in merged:
            if previous_bottom is None:
                row["gap_before"] = 0.0
            else:
                gap = row["top"] - previous_bottom
                row["gap_before"] = round(gap, 2) if gap >= rows.GAP_EPSILON else 0.0
            row["anchor"] = row["gap_before"] > rows.ANCHOR_GAP
            previous_bottom = row["bottom"]
        built = merged
    return built
```

- [ ] **Step 4: Emit the grid**

In `src/dockit/codegen/template.py`, add the table emitter and dispatch on `kind`:

```python
def _table_lines(row: dict, font: _Font) -> list[str]:
    """A table grid, flowing: a Cell chain per row, Ln between them.

    No SetX: in a flowing document the cursor is already at the left margin
    after each Ln, which is where a full-width grid starts.
    """
    op = row["op"]
    out: list[str] = []
    if row["gap_before"]:
        out.append(f"$pdf->Ln({mm(row['gap_before'])});")
    for index, cells in enumerate(op["rows"]):
        height = mm(op["heights"][index])
        for column, text in enumerate(cells):
            width = mm(op["widths"][column] if column < len(op["widths"])
                       else op["widths"][-1])
            family, style, size = op["fonts"][index][column]
            border = op["borders"][index][column]
            out += font.line(family, style, size)
            last = column == len(cells) - 1
            out.append(f"$pdf->Cell({width}, {height}, {php_string(text)}, "
                       f"{php_string(border) if border else '0'}, "
                       f"{1 if last else 0}, 'L');")
    return out
```

and in `generate`, replace the row loop body:

```python
        for row in page.get("rows", []):
            if row.get("kind") == "table":
                lines += _table_lines(row, font)
            else:
                lines += _row_lines(row, font, "$r_width")
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_codegen_template.py -v`
Expected: 18 passed

- [ ] **Step 6: Full suite and Word gate**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
git diff --stat -- src/dockit/convert/
```
Expected: `814 passed, 1 skipped, 1 deselected`; no new file under `src/dockit/convert/`.

- [ ] **Step 7: Commit**

```bash
git add src/dockit/codegen/template.py src/dockit/codegen/common.py \
        tests/test_codegen_template.py
git commit -m "feat: emit table grids inside the template flow

Tables sort into the row stream by their measured top and emit as Cell chains
with Ln between rows, so a grid participates in the flow rather than being
pinned. The phase-1 rule that skips a table whose text is still in the page's
text stream applies unchanged in this mode."
```

---

### Task 4: Field placeholders

**Files:**
- Create: `src/dockit/codegen/placeholders.py`
- Modify: `src/dockit/codegen/template.py` (substitute and declare)
- Test: `tests/test_codegen_template.py` (append)

**Interfaces:**
- Consumes: `dockit.fields.resolve(pack, schema)` returning `{"resolved": {name: {"value", "confidence", "source"}}, ...}`.
- Produces:
  - `placeholders.bind(run_ops: list[dict], resolved: dict) -> tuple[dict[str, str], list[str]]` — `({run_text: php_var_name}, warnings)`
  - `template.generate(..., bindings: dict[str, str] | None = None, declarations: dict[str, str] | None = None)`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_template.py`:

```python
from dockit.codegen import placeholders


def _run(text):
    return {"op": "run", "x": 0, "y": 0, "w": 10, "h": 15.12, "text": text,
            "family": "helvetica", "style": "", "size": 15.12,
            "color": "#000000", "align": "L"}


def test_bind_substitutes_a_value_matching_exactly_one_run():
    """Catches: no binding at all, and binding by identity rather than text."""
    runs = [_run("ANDI SULISTIAWATI"), _run("Dengan ini menyatakan bahwa")]
    bindings, warns = placeholders.bind(
        runs, {"nama": {"value": "ANDI SULISTIAWATI"}})
    assert bindings == {"ANDI SULISTIAWATI": "$nama"}
    assert warns == []


def test_bind_ignores_surrounding_whitespace():
    """Catches: a strict equality that misses a value the extractor trimmed."""
    bindings, _ = placeholders.bind([_run("  ANDI SULISTIAWATI  ")],
                                    {"nama": {"value": "ANDI SULISTIAWATI"}})
    assert bindings == {"  ANDI SULISTIAWATI  ": "$nama"}


def test_bind_refuses_a_value_matching_more_than_one_run():
    """Guessing which occurrence was meant is worse than a literal.
    Catches: binding the first match and silently rewriting the wrong one."""
    runs = [_run("2025"), _run("2025")]
    bindings, warns = placeholders.bind(runs, {"tahun": {"value": "2025"}})
    assert bindings == {}
    assert warns == ["field tahun: value matches 2 runs; left as a literal"]


def test_bind_reports_a_value_absent_from_the_text():
    """The field resolved from a table cell or a slice, not a run.
    Catches: a silent no-op that leaves the user wondering."""
    bindings, warns = placeholders.bind([_run("x")], {"nim": {"value": "999"}})
    assert bindings == {}
    assert warns == ["field nim: value not found in page text; "
                     "no placeholder emitted"]


def test_bind_never_matches_a_substring():
    """'25' inside 'Lulus pada Tanggal 25 Juli 2025' must not be rewritten.
    Catches: an `in` test instead of equality -- the failure mode that would
    corrupt sentences."""
    bindings, warns = placeholders.bind(
        [_run("Lulus pada Tanggal 25 Juli 2025")], {"hari": {"value": "25"}})
    assert bindings == {}
    assert warns[0].startswith("field hari: value not found")


def test_generate_emits_the_variable_and_declares_it():
    """The generated file must still run unchanged, so the declaration keeps
    the original value.
    Catches: substituting without declaring, producing an undefined variable."""
    ir = _ir()
    php = template.generate(
        ir, bindings={"ANDI SULISTIAWATI": "$nama"},
        declarations={"$nama": "ANDI SULISTIAWATI"})
    assert "$nama = 'ANDI SULISTIAWATI';" in php
    assert "$pdf->Cell($r_width, 10.38, $nama, $border, 1, 'C');" in php
    assert php.count("'ANDI SULISTIAWATI'") == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_codegen_template.py -k "bind or declares" -v`
Expected: FAIL — no `placeholders` module

- [ ] **Step 3: Write `placeholders.py`**

Create `src/dockit/codegen/placeholders.py`:

```python
"""Resolved field values -> PHP variables in template output.

Binding is by EXACT text equality after stripping, never substring. A
substring match on a short value -- a year, a two-digit day -- would rewrite
fragments of unrelated sentences, and a wrong placeholder in a template is
harder to notice than a missing one.

Position is not used because it is not reliably available: `fields.resolve`
fills `source.bbox` only from a bbox strategy, so regex, anchor and
table-cell strategies leave it None.
"""


def bind(run_ops: list[dict], resolved: dict) -> tuple[dict[str, str], list[str]]:
    """`({run text: "$name"}, warnings)` for the fields that bind cleanly."""
    bindings: dict[str, str] = {}
    warnings: list[str] = []
    for name, hit in sorted(resolved.items()):
        wanted = str(hit["value"]).strip()
        matches = [op["text"] for op in run_ops if op["text"].strip() == wanted]
        if not matches:
            warnings.append(f"field {name}: value not found in page text; "
                            "no placeholder emitted")
            continue
        if len(matches) > 1:
            warnings.append(f"field {name}: value matches {len(matches)} runs; "
                            "left as a literal")
            continue
        bindings[matches[0]] = f"${name}"
    return bindings, warnings
```

- [ ] **Step 4: Wire substitution into the emitter**

In `src/dockit/codegen/template.py`, give `generate` the two new keyword arguments and thread them through. Change the signature:

```python
def generate(ir: dict, *, lib_path: str | None = None,
             class_name: str = "FPDF",
             bindings: dict[str, str] | None = None,
             declarations: dict[str, str] | None = None) -> str:
```

Add the declarations to the config block, after `_config_block(v)`:

```python
    if declarations:
        lines.append("")
        lines.append("// Fill these in per document:")
        for var, value in sorted(declarations.items()):
            lines.append(f"{var} = {php_string(value)};")
```

Give `_row_lines` and `_table_lines` the bindings, and emit a bound run's variable UNQUOTED. In `_row_lines`, replace each `php_string(cell['text'])` with a call to:

```python
def _value(text: str, bindings: dict[str, str] | None) -> str:
    """A PHP literal, or the bare variable this text is bound to."""
    if bindings and text in bindings:
        return bindings[text]
    return php_string(text)
```

Thread `bindings` from `generate` into both row emitters as a parameter.

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_codegen_template.py -v`
Expected: 24 passed

- [ ] **Step 6: Full suite and Word gate**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
git diff --stat -- src/dockit/convert/
```
Expected: `820 passed, 1 skipped, 1 deselected`; nothing new under `src/dockit/convert/`.

- [ ] **Step 7: Commit**

```bash
git add src/dockit/codegen/placeholders.py src/dockit/codegen/template.py \
        tests/test_codegen_template.py
git commit -m "feat: bind resolved field values to template placeholders

A field whose value matches exactly one run becomes a PHP variable, declared
at the top with its original value so the generated file still runs unchanged.
Matching is exact text equality, never substring: a short value would
otherwise rewrite fragments of unrelated sentences. A value matching several
runs is left literal and reported, because guessing the occurrence is worse
than not substituting."
```

---

### Task 5: CLI wiring

**Files:**
- Modify: `src/dockit/cli.py` (`_cmd_codegen`, the `codegen` parser)
- Modify: `src/dockit/codegen/fpdf.py`, `src/dockit/codegen/tcpdf.py` (delegate on template mode)
- Test: `tests/test_cli.py` (append)

**Interfaces:**
- Consumes: everything from Tasks 1-4.
- Produces: `dockit codegen ... --mode template [--fields schema.json]`, with placeholder warnings on the receipt.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_cli.py`:

```python
def test_codegen_template_mode_writes_flowing_php(tmp_path, capsys):
    """The real command end to end.
    Catches: a mode accepted by build_ir but not reachable from the CLI."""
    import json
    from dockit.cli import main
    out = tmp_path / "t.php"
    main(["codegen", "ijazah1", "--target", "fpdf", "--mode", "template",
          "-o", str(out)])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert receipt["ok"] is True
    assert receipt["stats"]["mode"] == "template"
    php = out.read_text(encoding="utf-8")
    assert php.count("SetXY(") == 0
    assert "$r_width   = $p_width - ($mar_side * 2);" in php


def test_fields_outside_template_mode_is_rejected(tmp_path, capsys):
    """--fields only means something where placeholders exist.
    Catches: silently ignoring the flag in absolute mode."""
    import json
    from dockit.cli import main
    schema = tmp_path / "s.json"
    schema.write_text('{"fields": {}}', encoding="utf-8")
    code = main(["codegen", "ijazah1", "--target", "fpdf", "--mode", "absolute",
                 "-o", str(tmp_path / "a.php"), "--fields", str(schema)])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert code != 0
    assert receipt["ok"] is False
    assert receipt["error"]["code"] == "BAD_INPUT"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_cli.py -k "template or fields_outside" -v`
Expected: FAIL — `--mode` rejects `template`, `--fields` is unknown

- [ ] **Step 3: Add the CLI surface**

In `src/dockit/cli.py`, in the `codegen` parser, widen the mode choices and add the flag:

```python
    codegen_parser.add_argument("--mode", default="flow",
                                choices=("flow", "absolute", "template"))
    codegen_parser.add_argument("--fields", default=None,
                                help="field schema JSON; template mode only")
```

In `_cmd_codegen`, before building the IR:

```python
    if args.fields and args.mode != "template":
        raise DockitError("BAD_INPUT",
                          "--fields applies to --mode template only",
                          hint=f"drop --fields, or use --mode template")
```

After `ir = common.build_ir(...)`, resolve and bind:

```python
    bindings = declarations = None
    if args.fields:
        from .fields import resolve
        from .fields.schema import load
        from .codegen import placeholders

        outcome = resolve(pack, load(args.fields))
        runs = [op for page in ir["pages"] for op in page["ops"]
                if op["op"] == "run"]
        bindings, field_warnings = placeholders.bind(runs, outcome["resolved"])
        ir["warnings"].extend(field_warnings)
        declarations = {var: text for text, var in bindings.items()}
```

and pass them to the generator when the mode is template.

- [ ] **Step 4: Delegate from both emitters**

At the top of `generate` in BOTH `src/dockit/codegen/fpdf.py` and `src/dockit/codegen/tcpdf.py`, add:

```python
    if ir["mode"] == "template":
        from . import template
        return template.generate(ir, lib_path=lib_path, class_name=class_name,
                                 bindings=bindings, declarations=declarations)
```

with `bindings=None, declarations=None` added to each generator's keyword arguments so `_cmd_codegen` can pass them uniformly.

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_cli.py -v`
Expected: all passed

- [ ] **Step 6: Full suite, mode boundary, Word gate**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
for m in flow absolute; do for t in fpdf tcpdf; do
  .venv/bin/python -m dockit codegen "$(pwd)/ijazah1" --target $t --mode $m -o /tmp/c2_${m}_${t}.php >/dev/null
  /usr/bin/diff -q /tmp/tpl_base/${m}_${t}.php /tmp/c2_${m}_${t}.php && echo "$m/$t identical" || echo "$m/$t CHANGED"
done; done
git diff --stat -- src/dockit/convert/
```
Expected: `822 passed, 1 skipped, 1 deselected`; four `identical`; nothing new under `convert/`.

- [ ] **Step 7: Commit**

```bash
git add src/dockit/cli.py src/dockit/codegen/fpdf.py src/dockit/codegen/tcpdf.py \
        tests/test_cli.py
git commit -m "feat: expose template mode and --fields on the CLI

--mode template reaches the new emitter through both targets. --fields is
accepted only there and raises BAD_INPUT elsewhere rather than being ignored,
and its binding warnings join the receipt's existing ones."
```

---

### Task 6: Word gate, real render, and docs

**Files:**
- Modify: `skills/pdf-codegen/SKILL.md`
- Modify: `skills/pdf-codegen/references/templating.md`
- Test: `tests/test_codegen_template.py` (append the render test)

**Interfaces:**
- Consumes: the finished feature.
- Produces: no new API.

- [ ] **Step 1: Add the conditional real-render test**

Append to `tests/test_codegen_template.py`:

```python
def test_template_output_renders_when_a_library_is_available(tmp_path):
    """The end-to-end proof: generate, run the PHP against a real FPDF, and
    confirm a PDF comes out. Skips with a reason when no library is present,
    exactly as --verify does.
    Catches: PHP that lints but cannot run -- an undefined variable, a wrong
    argument count, a call the library does not have."""
    import os, shutil, subprocess
    lib = os.environ.get("DOCKIT_FPDF_PATH")
    if not lib or not os.path.isfile(lib) or shutil.which("php") is None:
        import pytest
        pytest.skip("set DOCKIT_FPDF_PATH to a real fpdf.php to run this")
    out = tmp_path / "t.php"
    out.write_text(template.generate(_ir(), lib_path=lib), encoding="utf-8")
    done = subprocess.run(["php", str(out)], capture_output=True, text=True,
                          cwd=tmp_path, timeout=120)
    assert done.returncode == 0, done.stderr[:400]
    assert (tmp_path / "output.pdf").is_file()
```

- [ ] **Step 2: Run it both ways**

Run:
```bash
.venv/bin/python -m pytest tests/test_codegen_template.py -k renders -v
```
Expected: skipped, with the reason shown.

Then, if a real FPDF is available (download to a scratch directory; do NOT add it to the repo — the spec forbids vendoring):
```bash
DOCKIT_FPDF_PATH=/path/to/fpdf.php .venv/bin/python -m pytest tests/test_codegen_template.py -k renders -v
```
Expected: passed. Report which of the two you observed.

- [ ] **Step 3: Update `SKILL.md`**

In the `--mode` table, add the row:

```markdown
| `template` | Millimetre units, a named layout block, a `Cell` chain per visual row, inferred alignment, and optional `--fields` placeholders. Fully flowing — no `SetXY` — so a longer value re-centres itself | Producing a file you will **edit and reuse** with new data |
```

Add a short subsection after it stating: template mode is single-record (variables declared once, no `foreach`); font sizes remain in points while every other number is millimetres; a table whose text is already in the page text stream is skipped as in absolute mode; and the file flows, so content needing a fixed position should use `SetY` — the generated `// anchored in source at y=…mm` comments mark where the seams are.

Document the two placeholder warnings verbatim:

```markdown
| `field <name>: value matches N runs; left as a literal` | The value occurs more than once; pick the occurrence by hand. |
| `field <name>: value not found in page text; no placeholder emitted` | The field resolved from a table cell or slice, not from a text run. |
```

- [ ] **Step 4: Rewrite `references/templating.md`**

Replace the manual grep-and-substitute procedure with: run `--mode template`, optionally with `--fields`; what the config block contains and which value is in points; how a chain row differs from a text row; and the anchoring caveat. Keep the manual route in a final short section titled "Without a field schema", since a document with no schema still gets literals.

- [ ] **Step 5: Verify every documented string exists**

Run:
```bash
for s in "value matches" "value not found in page text" "anchored in source at y=" \
         "POINTS, not mm"; do
  /usr/bin/grep -rqF "$s" src/dockit/codegen/ && echo "ok: $s" || echo "MISSING: $s"
done
.venv/bin/python -m pytest tests/test_skills.py -q 2>&1 | tail -1
```
Expected: four `ok:` lines and the skill validator passing. A `MISSING:` means the doc and the code disagree — fix the doc.

- [ ] **Step 6: The full Word gate**

Run:
```bash
git diff --stat -- src/dockit/convert/
.venv/bin/python - <<'PY'
import hashlib, warnings, zipfile
warnings.filterwarnings("ignore")
from dockit.docpack import DocPack
from dockit.convert import docx, docx_exact, docx_layout

def content_hash(path):
    """Zip MEMBER content -- entry mtimes vary between runs, content does not."""
    z = zipfile.ZipFile(path); h = hashlib.sha256()
    for name in sorted(z.namelist()):
        h.update(name.encode()); h.update(z.read(name))
    return h.hexdigest()[:16]

EXPECT = {
 ("ijazah1","to_docx"):"1b8efa8e7f917072", ("ijazah1","to_docx_exact"):"86bc244901815485",
 ("ijazah1","to_docx_layout"):"463744793c5a80df",
 ("tes","to_docx"):"7132e86e6a60d104", ("tes","to_docx_exact"):"c6f6b21c19edecb7",
 ("tes","to_docx_layout"):"eae41420186bc648",
 ("tes3","to_docx"):"8fb552f7a3e3ce1d", ("tes3","to_docx_exact"):"307f1a0cdc8cc8d1",
 ("tes3","to_docx_layout"):"9306b0a5e8edd083"}
packs = {"ijazah1":"ijazah1", "tes":"/tmp/tpl_base/dp_tes", "tes3":"/tmp/tpl_base/dp_tes3"}
bad = 0
for pname, proot in sorted(packs.items()):
    pack = DocPack.open(proot)
    for label, fn in (("to_docx",docx.to_docx),("to_docx_exact",docx_exact.to_docx_exact),
                      ("to_docx_layout",docx_layout.to_docx_layout)):
        out = f"/tmp/tpl_base/chk_{pname}_{label}.docx"
        fn(pack, out)
        got = content_hash(out)
        ok = got == EXPECT[(pname,label)]
        bad += 0 if ok else 1
        print(("ok   " if ok else "DIFF "), pname, label, got)
print("MISMATCHES:", bad)
PY
.venv/bin/python -m pytest tests/test_convert_docx_layout.py tests/test_convert_docx_exact.py \
  tests/test_convert_docx_advanced.py tests/test_convert_docx_html.py tests/test_layout_ir.py -q 2>&1 | tail -1
```
Expected: `git diff --stat` shows only the four pre-existing dirty files; `MISMATCHES: 0`; and exactly `297 passed`. **Any mismatch stops the work** — Word regression is the one thing this plan may not trade away.

- [ ] **Step 7: Commit**

```bash
git add skills/pdf-codegen/ tests/test_codegen_template.py
git commit -m "docs: document template mode in the pdf-codegen skill

The skill described flow output plus a manual grep-and-substitute procedure
as the route to a reusable template. That procedure is now a mode. Records
what the config block holds, that font size alone stays in points, the two
placeholder warnings, and the anchoring caveat a flowing document carries."
```

---

## Final verification

- [ ] **Full suite**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file
```
Expected: `823 passed, 1 skipped, 1 deselected` — the Task 0 baseline of 779 plus exactly the 44 tests this plan adds. A different number means a test was skipped or lost.

- [ ] **Success criteria 1-6 on the reference docpack**

Run:
```bash
.venv/bin/python -m dockit codegen "$(pwd)/ijazah1" --target fpdf --mode template -o /tmp/final_tpl.php
/usr/bin/grep -c "SetXY(" /tmp/final_tpl.php || echo "0 SetXY (correct)"
/usr/bin/grep -m1 "new FPDF" /tmp/final_tpl.php
/usr/bin/grep -m1 "DEKAN" /tmp/final_tpl.php
/usr/bin/grep -m1 "Terakreditasi" /tmp/final_tpl.php
/usr/bin/grep -m1 "Nomor: 0010" /tmp/final_tpl.php
php -l /tmp/final_tpl.php
```
Expected: zero `SetXY`; the constructor in `mm` with `array($p_width, $p_height)`; `DEKAN` in a chain row ending `0, 'L');`; `Terakreditasi` with `'C'`; `Nomor: 0010…` with `'R'`; lint clean.

- [ ] **Criterion 7 — placeholders**

Build a two-field schema against `ijazah1` (one field whose value is unique, one whose value occurs twice), run with `--fields`, and confirm the receipt carries one binding and one `matches 2 runs` warning, and that the generated file declares the bound variable.

- [ ] **Criterion 8 — flow and absolute unchanged**

Run the four-way diff against `/tmp/tpl_base/` from Task 0. All four must be identical.

- [ ] **Criterion 9 — Word untouched**

Re-run Task 6 Step 6 in full. `MISMATCHES: 0`, exactly `297 passed`, and no modified file under `src/dockit/convert/`.

---

## Self-Review

**Spec coverage:**

| Spec section | Task |
| --- | --- |
| §2.1 Word guarantee | 0 (baseline), every task's gate step, 6 step 6 (full check) |
| §3.1 Modules | 1 (`rows.py`), 2 (`template.py`, `common.py`), 4 (`placeholders.py`), 5 (CLI, emitters) |
| §3.2 template routes as absolute | 2 step 3 |
| §4 Row grouping | 1 |
| §5.1 Units and config block | 2 |
| §5.2 Text rows | 2 |
| §5.3 Chain rows | 2 |
| §5.4 Alignment + right override | 1 (`resolve_align`), 2 (`_template_rows`) |
| §5.5 Tables | 3 |
| §6 Placeholders | 4 |
| §7 CLI and receipt | 5 |
| §8 Error handling | 5 (the `--fields` `BAD_INPUT`) |
| §9 Anchored content | 1 (`ANCHOR_GAP`), 2 (the seam comment), 6 (documented) |
| §10 Testing strategy | Global Constraints; every task's tests |
| §11 Success criteria | Final verification |
| §12 Files in scope | File Structure |
| §13 Non-goals | Nothing in any task adds a loop, a subclass, `AddFont`, or DB scaffolding |

**Placeholder scan:** none — every step carries its actual code or its actual command.

**Type consistency:** `rows.group` returns dicts with `top`/`bottom`/`cells`/`gap_before`; Task 2 adds `align`/`anchor`, Task 3 adds `kind` and the table variant — every consumer reads only keys some task sets. `template.generate`'s signature grows in Task 4 and both call sites (Task 5's emitters) pass the new keywords. `placeholders.bind` returns `(dict, list)` and its one caller unpacks two values.

**One deviation from the spec, deliberate:** §5.5 says a table emits `SetX` to its left edge. Task 3 drops the `SetX`, because in a flowing document the cursor is already at the left margin after each `Ln` — and a `SetX` would be the only absolute horizontal positioning in a mode defined by not having any. The spec sentence predates the decision that template mode emits no `SetX` at all (§11 criterion 1 says "no `SetXY`"; the same reasoning covers `SetX`). Flagged here rather than silently diverging.
