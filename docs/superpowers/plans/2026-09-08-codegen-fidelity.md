# PHP Codegen Fidelity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `dockit codegen --mode absolute` emit PHP whose render matches the source page, by reading the page-size, line, graphics, image and per-cell table data a v4 docpack already carries.

**Architecture:** Two new focused modules (`geometry.py` for page setup and op ordering, `ops.py` for one builder per op kind) plus a shared `emit.py` so the five new op kinds are written once rather than twice. `build_ir` stays the single entry point and aggregates warnings. The IR grows additively: the existing `text` op is untouched and remains what `flow` mode emits, so `flow` output stays byte-identical.

**Tech Stack:** Python 3.14, pytest, pdfplumber-derived docpack sidecars, PHP CLI (`php -l`) for generated-source validation. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-09-08-codegen-fidelity-design.md`

## Global Constraints

- Every coordinate is a **point measured from the page top**: `bbox = [x0, top, x1, bottom]`. Never read `y0`/`y1`. This is the convention every other consumer in this repo assumes.
- Font handling stays inside the five PDF core fonts (`helvetica`, `times`, `courier`, `symbol`, `zapfdingbats`). **No `AddFont`**, no font files. An unmapped family is reported as a warning, never worked around.
- Neither TCPDF nor FPDF is installed on this machine. Generated code is verified by `php -l` plus string assertions. `--verify` continues to report `{"ran": false, "similarity": null}` with an actionable warning unless `--lib-path` is supplied.
- **`codegen` must always leave a runnable `.php` behind.** Only two exceptions are raised anywhere in this work: `BAD_INPUT` for an unknown `--mode`/`--target` and `NOT_FOUND` from `DocPack`. Every other shortfall — missing sidecar, unmapped font, null image bbox, empty `words` list, missing page dimensions — is a warning on the receipt.
- **`flow` mode output must stay byte-identical** to the current implementation. `tests/test_codegen_fpdf.py:71` asserts `new FPDF('P', 'pt', 'A4')` for flow mode and must keep passing unchanged.
- A4 portrait fallback dimensions are exactly `(595.28, 841.89)`.
- Hairline line width is `0.567` (0.2mm), the default both libraries use.
- Every `python` and `pytest` in this plan means **the dockit venv's**: run `source .venv/bin/activate` first, or prefix with `.venv/bin/`. Verified working: `.venv/bin/python -m dockit codegen "$(pwd)/ijazah1" --target fpdf --mode flow -o /tmp/x.php` emits `{"ok":true,...,"pages":2}`.
- Suite must be green at the end of every task. A task that changes a signature updates its call sites and its existing tests in the same commit.

**Deliberate addition beyond spec §4.2:** the spec listed six changed files and two new ones; this plan adds a third new module, `src/dockit/codegen/emit.py`. Reason: `fpdf.py` and `tcpdf.py` already duplicate their whole op loop, and five new op kinds would double that duplication. `emit.py` holds the op→PHP-lines functions the two libraries share identically (`SetFont`, `SetTextColor`, `SetFillColor`, `SetXY`, `Cell`, `Line`, `Rect`, `Image`); each emitter keeps its own preamble, constructor and `Output` call, which is where the two libraries genuinely differ.

## File Structure

| File | Status | Responsibility |
| --- | --- | --- |
| `src/dockit/codegen/geometry.py` | create | Page size/orientation from a `pages_index` entry; `bbox -> (x, y, w, h)`; `#rrggbb -> (r,g,b)`; two-layer op ordering |
| `src/dockit/codegen/ops.py` | create | One builder per op kind, each reading its own docpack sidecar and returning `(ops, warnings)` |
| `src/dockit/codegen/emit.py` | create | Op → PHP call lines shared by both libraries, with SetFont/colour change-tracking |
| `src/dockit/codegen/fonts.py` | modify | `map_font` reads the structured font record, returns a fallback warning |
| `src/dockit/codegen/common.py` | modify | `build_ir` delegates, aggregates warnings, orders absolute-mode ops |
| `src/dockit/codegen/fpdf.py` | modify | FPDF preamble + per-page setup; delegates ops to `emit.py` |
| `src/dockit/codegen/tcpdf.py` | modify | TCPDF preamble + per-page setup; `php_string` newline handling; delegates ops to `emit.py` |
| `src/dockit/codegen/verify.py` | modify | Source-page → replica-index pairing |
| `src/dockit/cli.py` | modify | `_cmd_codegen`: warnings on the receipt, `images/` copy |
| `tests/test_codegen_geometry.py` | create | `geometry.py` unit tests |
| `tests/test_codegen_ops.py` | create | `ops.py` and `fonts.py` unit tests |
| `tests/test_codegen_fpdf.py` | modify | FPDF emitter assertions |
| `tests/test_codegen_tcpdf.py` | modify | TCPDF emitter assertions; `map_font` call-site update |
| `tests/test_cli.py` | modify | receipt warnings, `images/` copy |
| `~/.claude/skills/pdf-codegen/SKILL.md` | modify | absolute-mode behaviour, warning surface |
| `~/.claude/skills/pdf-codegen/references/fonts.md` | modify | structured mapping, no longer silent |

---

### Task 0: Capture the flow-mode baseline

Flow mode must stay byte-identical (Global Constraints, success criterion
5). That is only checkable against output generated *before* any change,
so capture it first. This task writes no source and makes no commit.

**Files:** none modified.

**Interfaces:**
- Consumes: nothing.
- Produces: `/tmp/flow_before_fpdf.php` and `/tmp/flow_before_tcpdf.php`, read by the Final verification section.

- [ ] **Step 1: Confirm the tree is at the pre-change state**

Run: `git log --oneline -1 && git status --short src/dockit/codegen/`
Expected: the codegen directory is clean. If it is not, stop — the
baseline would already include changes.

- [ ] **Step 2: Generate and keep both flow-mode outputs**

Run:
```bash
python -m dockit codegen "$(pwd)/ijazah1" --target fpdf --mode flow \
  -o /tmp/flow_before_fpdf.php
python -m dockit codegen "$(pwd)/ijazah1" --target tcpdf --mode flow \
  -o /tmp/flow_before_tcpdf.php
wc -l /tmp/flow_before_fpdf.php /tmp/flow_before_tcpdf.php
```
Expected: both files exist and are non-empty. `ijazah1/` is the v4
reference docpack in the repo root.

- [ ] **Step 3: Record the current suite state**

Run: `python -m pytest -q 2>&1 | tail -3`
Expected: green. Note the passed count — every later task compares
against it.

---

### Task 1: Geometry primitives

**Files:**
- Create: `src/dockit/codegen/geometry.py`
- Test: `tests/test_codegen_geometry.py`

**Interfaces:**
- Consumes: nothing (pure functions, no docpack).
- Produces:
  - `A4_PORTRAIT: tuple[float, float]` = `(595.28, 841.89)`
  - `page_setup(entry: dict) -> tuple[str, float, float, str | None]` → `(orient, width, height, warning)`
  - `to_rect(bbox) -> tuple[float, float, float, float]` → `(x, y, w, h)`
  - `rgb(color: str | None) -> tuple[int, int, int]`
  - `GRAPHIC_OPS: tuple[str, ...]` = `("box", "rule")`
  - `order_ops(ops: list[dict]) -> list[dict]`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_codegen_geometry.py`:

```python
from dockit.codegen import geometry


def test_portrait_page_keeps_its_recorded_size():
    orient, width, height, warning = geometry.page_setup(
        {"n": 1, "width": 595.28, "height": 841.89})
    assert (orient, width, height, warning) == ("P", 595.28, 841.89, None)


def test_landscape_is_detected_from_the_recorded_size():
    orient, width, height, warning = geometry.page_setup(
        {"n": 1, "width": 935.52, "height": 609.6})
    assert (orient, width, height, warning) == ("L", 935.52, 609.6, None)


def test_a_square_page_reads_as_portrait():
    """Only a strictly wider page is landscape; equal sides stay 'P' so a
    square page does not flip orientation on a rounding artefact."""
    orient, _, _, warning = geometry.page_setup(
        {"n": 1, "width": 500.0, "height": 500.0})
    assert orient == "P"
    assert warning is None


def test_a_page_without_dimensions_falls_back_to_a4_and_warns():
    """A hand-built docpack (see tests/test_codegen_tcpdf.py's
    build_manifest call) records no width/height. That must degrade, not
    raise -- codegen always leaves a runnable .php behind."""
    orient, width, height, warning = geometry.page_setup({"n": 3})
    assert (orient, width, height) == ("P", 595.28, 841.89)
    assert warning == "page 3: no recorded page size; assumed A4 portrait"


def test_a_zero_dimension_is_treated_as_absent():
    _, width, height, warning = geometry.page_setup(
        {"n": 1, "width": 0, "height": 841.89})
    assert (width, height) == (595.28, 841.89)
    assert warning is not None


def test_to_rect_converts_top_down_bbox_to_x_y_w_h():
    assert geometry.to_rect([10.111, 20.222, 30.333, 40.444]) == (
        10.11, 20.22, 20.22, 20.22)


def test_rgb_parses_a_hex_colour():
    assert geometry.rgb("#ff8000") == (255, 128, 0)


def test_rgb_defaults_to_black_for_anything_unparseable():
    assert geometry.rgb(None) == (0, 0, 0)
    assert geometry.rgb("") == (0, 0, 0)
    assert geometry.rgb("nope") == (0, 0, 0)
    assert geometry.rgb("#zzzzzz") == (0, 0, 0)


def test_order_ops_puts_graphics_before_content():
    """A filled box sorted purely by y would paint over every run above
    it, so background and content are separate layers rather than one
    sort."""
    ops = [
        {"op": "run", "x": 40.0, "y": 50.0, "text": "top"},
        {"op": "box", "x": 0.0, "y": 400.0, "stroke": False, "fill": "#eeeeee"},
        {"op": "run", "x": 40.0, "y": 420.0, "text": "over the box"},
    ]
    assert [op["op"] for op in geometry.order_ops(ops)] == ["box", "run", "run"]


def test_order_ops_puts_boxes_before_rules():
    ops = [
        {"op": "rule", "x": 0.0, "y": 10.0},
        {"op": "box", "x": 0.0, "y": 500.0},
    ]
    assert [op["op"] for op in geometry.order_ops(ops)] == ["box", "rule"]


def test_order_ops_sorts_a_table_into_document_position():
    """Defect 9: build_ir appended every text op then every table op, so a
    table between two paragraphs emitted after both."""
    ops = [
        {"op": "run", "x": 40.0, "y": 700.0, "text": "after"},
        {"op": "run", "x": 40.0, "y": 100.0, "text": "before"},
        {"op": "table", "x": 40.0, "y": 300.0, "rows": [["a"]]},
    ]
    assert [op.get("text", op["op"]) for op in geometry.order_ops(ops)] == [
        "before", "table", "after"]


def test_order_ops_keeps_a_jittered_row_left_to_right():
    """Runs on one visual line differ by sub-point amounts. Rounding the
    sort key keeps them in reading order instead of interleaving by
    jitter."""
    ops = [
        {"op": "run", "x": 300.0, "y": 100.04, "text": "second"},
        {"op": "run", "x": 40.0, "y": 100.0, "text": "first"},
    ]
    assert [op["text"] for op in geometry.order_ops(ops)] == ["first", "second"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_codegen_geometry.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'dockit.codegen.geometry'`

- [ ] **Step 3: Write the implementation**

Create `src/dockit/codegen/geometry.py`:

```python
"""Page geometry and op ordering for PHP code generation.

Every coordinate here is a point measured from the page TOP -- the
pdfplumber convention every other consumer in this codebase assumes.
Keeping the bbox conversion in one function is what stops a future op
builder from quietly reading `y0`/`y1` and flipping a page.
"""

A4_PORTRAIT = (595.28, 841.89)


def page_setup(entry: dict) -> tuple[str, float, float, str | None]:
    """`(orient, width, height, warning)` for one `pages_index` entry.

    A hand-built docpack records no dimensions at all, so absence is
    degraded (A4 portrait, warning naming the page) rather than raised:
    codegen always has to leave a runnable .php behind. A zero counts as
    absent -- a page cannot be zero points wide, so the value is missing
    rather than meant.
    """
    width, height = entry.get("width"), entry.get("height")
    if not width or not height:
        return ("P", A4_PORTRAIT[0], A4_PORTRAIT[1],
                f"page {entry.get('n')}: no recorded page size; "
                "assumed A4 portrait")
    width, height = float(width), float(height)
    return ("L" if width > height else "P",
            round(width, 2), round(height, 2), None)


def to_rect(bbox) -> tuple[float, float, float, float]:
    """`[x0, top, x1, bottom]` -> `(x, y, w, h)`, all rounded to 2dp."""
    x0, top, x1, bottom = (float(value) for value in bbox)
    return (round(x0, 2), round(top, 2),
            round(x1 - x0, 2), round(bottom - top, 2))


def rgb(color) -> tuple[int, int, int]:
    """`'#rrggbb'` -> `(r, g, b)`; black for anything unparseable.

    Black rather than an exception because a malformed colour is a
    document-shaped surprise, and the ingest convention for those is to
    degrade. Black is also what an absent colour means.
    """
    text = (color or "").strip().lstrip("#")
    if len(text) != 6:
        return (0, 0, 0)
    try:
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    except ValueError:
        return (0, 0, 0)


# Ops that paint the page's background, drawn before any content. A filled
# box sorted purely by `y` would cover every run above it.
GRAPHIC_OPS = ("box", "rule")


def order_ops(ops: list[dict]) -> list[dict]:
    """Graphics layer first, then content in reading order.

    Boxes precede rules so a lattice's strokes survive a filled backdrop.
    Content rounds its `y` key to 0.1pt: runs on one visual line differ by
    sub-point amounts, and an unrounded key interleaves them by jitter
    instead of reading left to right. Sorting `table` in the same pass as
    `run` is what puts a table back into document position.

    Absolute mode only. A `flow`-mode `text` op carries `x`/`y` of None,
    and flow output must stay byte-identical, so `build_ir` does not call
    this there.
    """
    graphics = [op for op in ops if op["op"] in GRAPHIC_OPS]
    content = [op for op in ops if op["op"] not in GRAPHIC_OPS]
    graphics.sort(key=lambda op: (GRAPHIC_OPS.index(op["op"]),
                                  op["y"], op["x"]))
    content.sort(key=lambda op: (round(op["y"], 1), op["x"]))
    return graphics + content
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_codegen_geometry.py -v`
Expected: 12 passed

- [ ] **Step 5: Run the full suite**

Run: `python -m pytest -q`
Expected: no new failures (`geometry.py` has no callers yet)

- [ ] **Step 6: Commit**

```bash
git add src/dockit/codegen/geometry.py tests/test_codegen_geometry.py
git commit -m "feat: add codegen geometry primitives

Page size and orientation from a pages_index entry, the single top-down
bbox conversion, hex colour parsing, and two-layer op ordering that keeps
a filled box behind the runs it would otherwise cover."
```

---

### Task 2: Structured font mapping with a fallback warning

**Files:**
- Modify: `src/dockit/codegen/fonts.py:17-31`
- Modify: `src/dockit/codegen/common.py:52`
- Modify: `tests/test_codegen_tcpdf.py:10-13`
- Test: `tests/test_codegen_ops.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `map_font(font: dict) -> tuple[str, str, str | None]` → `(family, style, warning)`. **Signature change** from `map_font(name: str) -> tuple[str, str]`. The only production call site is `common.py:52`; the only test call sites are `tests/test_codegen_tcpdf.py:10-13`. Both are updated in this task's commit.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_codegen_ops.py` with the font section (later tasks append to this file):

```python
from dockit.codegen import fonts


def test_map_font_reads_the_structured_style_fields():
    """Defect 4: the old mapping re-derived bold/italic by substring-
    matching the embedded name while font.bold/font.italic sat unread
    beside it."""
    assert fonts.map_font({"name": "AAAAAV+Garamond-Bold", "family": "Garamond",
                           "bold": True, "italic": False})[1] == "B"
    assert fonts.map_font({"name": "X+Whatever", "family": "Times",
                           "bold": True, "italic": True})[1] == "BI"
    assert fonts.map_font({"name": "X+Whatever", "family": "Times",
                           "bold": False, "italic": False})[1] == ""


def test_map_font_matches_the_clean_family_before_the_embedded_name():
    """'AAAAAV+Times-Bold' normalises to 'timesbold', which matches no
    alias; the family field carries the clean 'Times New Roman'."""
    family, style, warning = fonts.map_font(
        {"name": "AAAAAV+TimesLTStd-Bold", "family": "Times New Roman",
         "bold": True, "italic": False})
    assert (family, style, warning) == ("times", "B", None)


def test_map_font_falls_back_to_the_name_for_a_v1_font_record():
    """A hand-built pack's font record carries neither `family` nor the
    bold/italic booleans. The old substring heuristic survives for
    exactly that case."""
    assert fonts.map_font({"name": "ABCDEF+Helvetica-Bold"}) == (
        "helvetica", "B", None)
    assert fonts.map_font({"name": "Times-BoldItalic"}) == ("times", "BI", None)
    assert fonts.map_font({"name": "Courier"}) == ("courier", "", None)


def test_map_font_warns_by_name_when_it_cannot_map_a_family():
    """Defect 11: the fallback was silent, and the pdf-codegen skill
    documents an unmapped font as the single most common cause of a low
    similarity score."""
    family, style, warning = fonts.map_font(
        {"name": "AAAAAV+Garamond-Bold", "family": "Garamond",
         "bold": True, "italic": False})
    assert (family, style) == ("helvetica", "B")
    assert warning == "Garamond -> helvetica (core-font fallback)"


def test_map_font_warning_names_the_embedded_font_when_family_is_absent():
    _, _, warning = fonts.map_font({"name": "ZZZZZZ+Wingdings-Nonsense"})
    assert warning == "Wingdings-Nonsense -> helvetica (core-font fallback)"


def test_map_font_tolerates_an_empty_record():
    assert fonts.map_font({})[0] == "helvetica"
    assert fonts.map_font(None)[0] == "helvetica"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_codegen_ops.py -v`
Expected: FAIL — `TypeError` / `AttributeError`, because `map_font` takes a string and returns a 2-tuple

- [ ] **Step 3: Rewrite `map_font`**

Replace `src/dockit/codegen/fonts.py:17-31` (the whole `map_font` body; keep `CORE` and `FALLBACK` as they are) with:

```python
def map_font(font: dict | None) -> tuple[str, str, str | None]:
    """`(family, style, warning)` for one block, run or cell font record.

    `family`, `bold` and `italic` are read in preference to the embedded
    name: `AAAAAV+Garamond-Bold` normalises to `garamondbold`, which
    matches no alias, while `family` carries the clean `Garamond`. The
    name-substring heuristic survives only as the fallback for a v1
    pack's font record, which carries neither key.

    `warning` is non-None exactly when the family fell back. This is the
    whole of the silent-fallback fix: the mapping itself does not improve
    -- we stay inside the five core fonts by design -- its silence ends.
    """
    font = font or {}
    embedded = (font.get("name") or "").split("+")[-1]
    lowered = embedded.lower().replace(" ", "").replace("-", "").replace("_", "")

    if "bold" in font or "italic" in font:
        style = (("B" if font.get("bold") else "")
                 + ("I" if font.get("italic") else ""))
    else:
        style = ""
        if "bold" in lowered or lowered.endswith("bd"):
            style += "B"
        if "italic" in lowered or "oblique" in lowered:
            style += "I"

    declared = (font.get("family") or "").lower().replace(" ", "")
    for candidate in (declared, lowered):
        if not candidate:
            continue
        for canonical, aliases in CORE.values():
            if any(alias in candidate for alias in aliases):
                return canonical, style, None

    label = font.get("family") or embedded or "unknown"
    return FALLBACK, style, f"{label} -> {FALLBACK} (core-font fallback)"
```

- [ ] **Step 4: Update the production call site**

In `src/dockit/codegen/common.py:52`, change:

```python
            family, style = map_font(block["font"]["name"])
```

to:

```python
            family, style, _ = map_font(block["font"])
```

The dropped warning is wired up in Task 6; this keeps the module importable and the suite green now.

- [ ] **Step 5: Update the existing font tests**

In `tests/test_codegen_tcpdf.py:10-13`, replace the four asserts with the dict-taking, 3-tuple-returning form:

```python
    assert fonts.map_font({"name": "ABCDEF+Helvetica-Bold"}) == (
        "helvetica", "B", None)
    assert fonts.map_font({"name": "Times-BoldItalic"}) == ("times", "BI", None)
    assert fonts.map_font({"name": "Courier"}) == ("courier", "", None)
    assert fonts.map_font({"name": "Wingdings-Nonsense"}) == (
        "helvetica", "", "Wingdings-Nonsense -> helvetica (core-font fallback)")
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `python -m pytest tests/test_codegen_ops.py tests/test_codegen_tcpdf.py -v`
Expected: all passed

- [ ] **Step 7: Run the full suite**

Run: `python -m pytest -q`
Expected: green

- [ ] **Step 8: Commit**

```bash
git add src/dockit/codegen/fonts.py src/dockit/codegen/common.py \
        tests/test_codegen_ops.py tests/test_codegen_tcpdf.py
git commit -m "feat: map fonts from the structured record and report fallbacks

map_font took an embedded font name and re-derived bold/italic by
substring-matching it, while font.family/bold/italic sat unread beside
it. It now takes the whole record, prefers the clean family, keeps the
name heuristic only for a v1 pack that has no such fields, and returns a
warning naming any family that fell back to helvetica."
```

---

### Task 3: Run ops — per-line placement and the block fallback

**Files:**
- Create: `src/dockit/codegen/ops.py`
- Modify: `tests/test_codegen_ops.py` (append)

**Interfaces:**
- Consumes: `geometry.to_rect`, `geometry.A4_PORTRAIT`, `fonts.map_font` (Tasks 1-2).
- Produces:
  - `DEFAULT_SIZE: float` = `11.0`
  - `run_ops(pack, n: int) -> tuple[list[dict], list[str]]` emitting ops shaped `{"op": "run", "x", "y", "w", "h", "text", "family", "style", "size", "color", "align"}`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_ops.py`:

```python
from dockit.codegen import ops
from dockit.docpack import DocPack


def _pack(tmp_path, blocks, lines=None, pages=None, name="dp"):
    """A hand-built docpack carrying exactly the sidecars a test needs.

    Follows the idiom in tests/test_codegen_tcpdf.py:77 -- DocPack.create
    plus build_manifest -- so a test can exercise one sidecar's absence
    without ingesting a PDF for it.
    """
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", blocks)
    if lines is not None:
        pack.write_page_lines(1, lines)
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=pages or [{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0,
                         "images": 0, "heading": None, "ocr_conf": None,
                         "width": 595.28, "height": 841.89}],
        tables=[]))
    return pack


BLOCK = {"id": "p0001_b01", "page": 1, "bbox": [40.0, 100.0, 300.0, 114.0],
         "role": "body", "text": "hello", "order": 0,
         "font": {"name": "AAAA+Times", "family": "Times", "size": 12.0,
                  "bold": False, "italic": False, "color": "#000000"}}


def test_run_ops_emits_one_op_per_run_from_the_line_sidecar(tmp_path):
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [
                  {"text": "regular ", "words": [[40.0, 90.0]],
                   "font": {"name": "AAAA+Times", "family": "Times",
                            "size": 12.0, "bold": False, "italic": False,
                            "color": "#000000"}},
                  {"text": "bold", "words": [[92.0, 140.0]],
                   "font": {"name": "AAAB+Times-Bold", "family": "Times",
                            "size": 12.0, "bold": True, "italic": False,
                            "color": "#ff0000"}}]}]
    built, warnings = ops.run_ops(_pack(tmp_path, [BLOCK], lines), 1)
    assert [(op["text"], op["style"], op["x"], op["w"]) for op in built] == [
        ("regular ", "", 40.0, 50.0), ("bold", "B", 92.0, 48.0)]
    assert [op["y"] for op in built] == [100.0, 100.0]
    assert [op["h"] for op in built] == [14.0, 14.0]
    assert built[1]["color"] == "#ff0000"
    assert built[0]["align"] == "L"
    assert warnings == []


def test_run_ops_splits_a_multi_line_block_when_there_is_no_line_sidecar(tmp_path):
    """Defect 3, the largest measured fidelity loss: 5 of 13 blocks on
    ijazah1 page 1 carry embedded newlines, and the old build emitted one
    Cell per block. Neither library honours \\n inside Cell, so those
    lines overprinted on a single baseline. The degraded path must split
    too, not only the preferred one."""
    block = dict(BLOCK, text="one\ntwo\nthree",
                 bbox=[40.0, 100.0, 300.0, 142.0])
    built, warnings = ops.run_ops(_pack(tmp_path, [block], lines=[]), 1)
    assert [op["text"] for op in built] == ["one", "two", "three"]
    assert [op["y"] for op in built] == [100.0, 114.0, 128.0]
    assert [op["h"] for op in built] == [14.0, 14.0, 14.0]
    assert warnings == ["page 1: no line geometry; emitted block-level"]


def test_run_ops_gives_a_heading_implicit_bold_only_on_the_degraded_path(tmp_path):
    """Today's build adds 'B' to an unstyled heading. That guess is worth
    keeping where there is no better information, and worth dropping where
    the line sidecar reports the real face."""
    block = dict(BLOCK, role="heading", text="Title")
    built, _ = ops.run_ops(_pack(tmp_path, [block], lines=[]), 1)
    assert built[0]["style"] == "B"

    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "Title", "words": [[40.0, 90.0]],
                        "font": dict(BLOCK["font"])}]}]
    built, _ = ops.run_ops(_pack(tmp_path, [block], lines, name="d2"), 1)
    assert built[0]["style"] == ""


def test_run_ops_does_not_warn_about_a_page_with_no_blocks_at_all(tmp_path):
    """ijazah1 page 2 has zero blocks and zero lines. A blank page is not
    a degraded page, so it must not carry a degradation warning."""
    built, warnings = ops.run_ops(_pack(tmp_path, [], lines=[]), 1)
    assert built == []
    assert warnings == []


def test_run_ops_skips_the_table_stub_block(tmp_path):
    """A 'table'-role block's text is the ingest-internal
    '[table ... -- see tables/....csv]' reference (ingest/roles.py:
    make_table_stub_block), never renderable content."""
    stub = dict(BLOCK, id="p0001_b02", role="table",
                text="[table p0001_t01 -- see tables/p0001_t01.csv]",
                bbox=[40.0, 200.0, 300.0, 214.0])
    lines = [{"block": "p0001_b02", "bbox": [40.0, 200.0, 300.0, 214.0],
              "runs": [{"text": stub["text"], "words": [[40.0, 300.0]],
                        "font": dict(BLOCK["font"])}]}]
    built, _ = ops.run_ops(_pack(tmp_path, [BLOCK, stub], lines), 1)
    assert built == []

    built, _ = ops.run_ops(_pack(tmp_path, [BLOCK, stub], lines=[], name="d3"), 1)
    assert [op["text"] for op in built] == ["hello"]


def test_run_ops_skips_a_run_with_no_word_geometry(tmp_path):
    """A run's x-extent comes from its words. Without them there is no
    recoverable position, so the run is reported rather than placed at a
    guessed x."""
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "unplaceable", "words": [],
                        "font": dict(BLOCK["font"])}]}]
    built, warnings = ops.run_ops(_pack(tmp_path, [BLOCK], lines), 1)
    assert built == []
    assert warnings == ["page 1: run without word geometry skipped: "
                        "'unplaceable'"]


def test_run_ops_carries_a_font_fallback_warning_up(tmp_path):
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "hello", "words": [[40.0, 90.0]],
                        "font": {"name": "AAAA+Garamond", "family": "Garamond",
                                 "size": 12.0, "bold": False,
                                 "italic": False, "color": "#000000"}}]}]
    _, warnings = ops.run_ops(_pack(tmp_path, [BLOCK], lines), 1)
    assert warnings == ["Garamond -> helvetica (core-font fallback)"]


def test_run_ops_defaults_a_missing_font_size(tmp_path):
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "hello", "words": [[40.0, 90.0]],
                        "font": {"name": "Times", "family": "Times",
                                 "size": None}}]}]
    built, _ = ops.run_ops(_pack(tmp_path, [BLOCK], lines), 1)
    assert built[0]["size"] == ops.DEFAULT_SIZE


def test_run_ops_on_a_real_ingest_matches_the_line_count(text_pdf, tmp_path):
    """The whole point of the preferred path: more ops than the old
    block-level build produced, one per line rather than one per block."""
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    built, _ = ops.run_ops(pack, 1)
    assert len(built) >= len(pack.page_lines(1))
    assert all("\n" not in op["text"] for op in built)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_codegen_ops.py -v`
Expected: FAIL — `ImportError: cannot import name 'ops' from 'dockit.codegen'`

- [ ] **Step 3: Write the implementation**

Create `src/dockit/codegen/ops.py`:

```python
"""docpack sidecars -> the drawing ops both PHP emitters consume.

One builder per op kind, each reading its own sidecar and returning
`(ops, warnings)`. Nothing here raises: a missing sidecar, an unmapped
font, a run without word geometry and an image without a placement all
degrade with a warning, because `codegen` has to leave a runnable .php
behind whatever the docpack turns out to be missing.
"""

from . import geometry
from .fonts import map_font

DEFAULT_SIZE = 11.0


def run_ops(pack, n: int) -> tuple[list[dict], list[str]]:
    """One page's text, placed per run where the geometry allows it.

    Prefers `page_lines`, which carries a bbox per line and a font per
    run. Falls back to `page_blocks` when that sidecar is empty -- an
    OCR'd page has no line geometry (OCR recovers text, not positions)
    and a pack older than v4 has none at all. Both paths split on
    newlines, because neither library honours `\\n` inside `Cell`.
    """
    blocks = pack.page_blocks(n)
    lines = pack.page_lines(n)
    if lines:
        return _line_runs(lines, {block["id"]: block for block in blocks}, n)
    return _block_runs(blocks, n)


def _line_runs(lines, blocks, n) -> tuple[list[dict], list[str]]:
    built: list[dict] = []
    warnings: list[str] = []
    for line in lines:
        owner = blocks.get(line.get("block"))
        if owner is not None and owner.get("role") == "table":
            continue
        _, top, _, height = geometry.to_rect(line["bbox"])
        for run in line.get("runs") or []:
            text = run.get("text") or ""
            if not text.strip():
                continue
            words = run.get("words") or []
            if not words:
                warnings.append(f"page {n}: run without word geometry "
                                f"skipped: {text.strip()!r}")
                continue
            font = run.get("font") or {}
            family, style, warning = map_font(font)
            if warning:
                warnings.append(warning)
            x0, x1 = float(words[0][0]), float(words[-1][1])
            built.append({
                "op": "run", "x": round(x0, 2), "y": top,
                "w": round(x1 - x0, 2), "h": height, "text": text,
                "family": family, "style": style,
                "size": round(float(font.get("size") or DEFAULT_SIZE), 2),
                "color": font.get("color"), "align": "L",
            })
    return built, warnings


def _block_runs(blocks, n) -> tuple[list[dict], list[str]]:
    """The degraded path: one op per newline-separated segment of a block.

    The block's measured height is divided evenly across its segments.
    That is an estimate, but it is a far better one than the old
    `min(bottom - top, size * 1.4)` single Cell, which put every line of
    a seven-line block on one baseline.

    A heading with no style keeps today's implicit bold. That guess is
    worth making where nothing better is recorded, and worth dropping on
    the preferred path where the run's real face is known.
    """
    renderable = [block for block in blocks if block.get("role") != "table"]
    if not renderable:
        # A page with no blocks is blank, not degraded.
        return [], []

    built: list[dict] = []
    warnings = [f"page {n}: no line geometry; emitted block-level"]
    for block in renderable:
        segments = (block.get("text") or "").split("\n")
        x, top, width, height = geometry.to_rect(block["bbox"])
        step = round(height / max(len(segments), 1), 2)
        font = block.get("font") or {}
        family, style, warning = map_font(font)
        if warning:
            warnings.append(warning)
        if block.get("role") == "heading" and not style:
            style = "B"
        for index, segment in enumerate(segments):
            if not segment.strip():
                continue
            built.append({
                "op": "run", "x": x, "y": round(top + index * step, 2),
                "w": width, "h": step, "text": segment,
                "family": family, "style": style,
                "size": round(float(font.get("size") or DEFAULT_SIZE), 2),
                "color": font.get("color"), "align": "L",
            })
    return built, warnings
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_codegen_ops.py -v`
Expected: all passed

- [ ] **Step 5: Run the full suite**

Run: `python -m pytest -q`
Expected: green (`ops.py` has no callers yet)

- [ ] **Step 6: Commit**

```bash
git add src/dockit/codegen/ops.py tests/test_codegen_ops.py
git commit -m "feat: build run ops from per-line docpack geometry

Text is now placed per run, from the line sidecar's bbox and each run's
own font, instead of one Cell per block. Blocks carrying embedded
newlines -- 5 of 13 on the reference ijazah page -- no longer collapse
onto a single baseline; the block-level fallback for OCR'd pages and
pre-v4 packs splits on newlines too and says so in a warning."
```

---

### Task 4: Graphic and image ops

**Files:**
- Modify: `src/dockit/codegen/ops.py` (append)
- Modify: `tests/test_codegen_ops.py` (append)

**Interfaces:**
- Consumes: `geometry.to_rect` (Task 1).
- Produces:
  - `HAIRLINE: float` = `0.567`
  - `graphic_ops(pack, n: int) -> tuple[list[dict], list[str]]` emitting `{"op": "rule", "x", "y", "w", "h", "width", "dir"}` and `{"op": "box", "x", "y", "w", "h", "width", "stroke", "fill"}`
  - `image_ops(pack, n: int) -> tuple[list[dict], list[str]]` emitting `{"op": "image", "name", "x", "y", "w", "h"}`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_ops.py`:

```python
def _graphics_pack(tmp_path, graphics=None, images=None, name="gp"):
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", [])
    if graphics is not None:
        pack.write_page_graphics(1, graphics)
    if images is not None:
        pack.write_page_images(1, images)
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))
    return pack


def test_graphic_ops_emits_horizontal_and_vertical_rules(tmp_path):
    """Defect 6: page_graphics had no caller in codegen at all, so table
    borders and underlines -- the dominant visual structure in this
    document family -- were absent from generated PHP."""
    pack = _graphics_pack(tmp_path, graphics={
        "rules": [{"bbox": [40.0, 200.0, 500.0, 201.0], "width": 1.42,
                   "dir": "h"},
                  {"bbox": [40.0, 200.0, 41.0, 400.0], "width": 0.0,
                   "dir": "v"}],
        "boxes": []})
    built, warnings = ops.graphic_ops(pack, 1)
    assert [(op["dir"], op["width"]) for op in built] == [("h", 1.42), ("v", 0.0)]
    assert built[0]["x"] == 40.0 and built[0]["w"] == 460.0
    assert warnings == []


def test_graphic_ops_emits_boxes_by_stroke_and_fill(tmp_path):
    pack = _graphics_pack(tmp_path, graphics={"rules": [], "boxes": [
        {"bbox": [10.0, 10.0, 100.0, 50.0], "width": 0.5,
         "stroke": True, "fill": "#eeeeee"},
        {"bbox": [10.0, 60.0, 100.0, 100.0], "width": 0.5,
         "stroke": True, "fill": None},
        {"bbox": [10.0, 110.0, 100.0, 150.0], "width": 0.0,
         "stroke": False, "fill": "#ff0000"},
    ]})
    built, _ = ops.graphic_ops(pack, 1)
    assert [(op["stroke"], op["fill"]) for op in built] == [
        (True, "#eeeeee"), (True, None), (False, "#ff0000")]


def test_graphic_ops_drops_a_box_that_is_neither_stroked_nor_filled(tmp_path):
    """It draws nothing, so emitting a Rect for it is noise in the
    generated source."""
    pack = _graphics_pack(tmp_path, graphics={"rules": [], "boxes": [
        {"bbox": [10.0, 10.0, 100.0, 50.0], "width": 0.0,
         "stroke": False, "fill": None}]})
    built, _ = ops.graphic_ops(pack, 1)
    assert built == []


def test_graphic_ops_is_empty_when_the_sidecar_is_absent(tmp_path):
    """page_graphics returns both lists empty for a pack that has no such
    file; absence is legitimate, not an error."""
    built, warnings = ops.graphic_ops(_graphics_pack(tmp_path, name="g2"), 1)
    assert (built, warnings) == ([], [])


def test_graphic_ops_infers_a_missing_direction_from_the_aspect(tmp_path):
    pack = _graphics_pack(tmp_path, graphics={
        "rules": [{"bbox": [40.0, 200.0, 500.0, 201.0], "width": 1.0}],
        "boxes": []}, name="g3")
    built, _ = ops.graphic_ops(pack, 1)
    assert built[0]["dir"] == "h"


def test_image_ops_emits_a_placement(tmp_path):
    """Defect 7: page_images had no caller in codegen, so the bytes
    write_image had already written were never referenced."""
    pack = _graphics_pack(tmp_path, images=[
        {"name": "p0001_i01.png", "bbox": [71.0, 53.6, 191.0, 113.6],
         "src": "image"}], name="i1")
    built, warnings = ops.image_ops(pack, 1)
    assert built == [{"op": "image", "name": "p0001_i01.png", "x": 71.0,
                      "y": 53.6, "w": 120.0, "h": 60.0}]
    assert warnings == []


def test_image_ops_skips_an_image_with_no_recorded_placement(tmp_path):
    """ingest records placement as optional (images.py:191 writes
    boxes.get(...), which can be None). An image without a rectangle has
    no position to draw at."""
    pack = _graphics_pack(tmp_path, images=[
        {"name": "p0001_i01.png", "bbox": None, "src": "annot"}], name="i2")
    built, warnings = ops.image_ops(pack, 1)
    assert built == []
    assert warnings == ["page 1: image p0001_i01.png has no recorded "
                        "placement; skipped"]


def test_graphic_and_image_ops_on_a_real_ingest(table_pdf, image_pdf, tmp_path):
    from dockit.ingest import ingest
    ingest(table_pdf, tmp_path / "t")
    rules, _ = ops.graphic_ops(DocPack.open(tmp_path / "t"), 1)
    assert rules, "a bordered table page should yield rules"

    ingest(image_pdf, tmp_path / "i")
    placed, _ = ops.image_ops(DocPack.open(tmp_path / "i"), 1)
    assert placed and all(op["w"] > 0 and op["h"] > 0 for op in placed)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_codegen_ops.py -k "graphic or image" -v`
Expected: FAIL — `AttributeError: module 'dockit.codegen.ops' has no attribute 'graphic_ops'`

- [ ] **Step 3: Write the implementation**

Append to `src/dockit/codegen/ops.py`:

```python
# The 0.2mm hairline both libraries default to. pdfplumber reports a
# stroked line's width as 0 when the PDF sets none, and a 0 passed to
# SetLineWidth would draw the thinnest line the device can manage --
# device-dependent, so pin it instead.
HAIRLINE = 0.567


def graphic_ops(pack, n: int) -> tuple[list[dict], list[str]]:
    """One page's vector rules and boxes.

    `dir` is trusted when present and inferred from the aspect when not,
    matching `ingest.graphics.orientation`'s own rule: thin in height and
    wider than tall is horizontal.
    """
    data = pack.page_graphics(n)
    built: list[dict] = []

    for rule in data.get("rules") or []:
        x, y, width, height = geometry.to_rect(rule["bbox"])
        built.append({
            "op": "rule", "x": x, "y": y, "w": width, "h": height,
            "width": round(float(rule.get("width") or 0.0), 2),
            "dir": rule.get("dir") or ("h" if width >= height else "v"),
        })

    for box in data.get("boxes") or []:
        stroke, fill = bool(box.get("stroke")), box.get("fill")
        if not stroke and not fill:
            continue
        x, y, width, height = geometry.to_rect(box["bbox"])
        built.append({
            "op": "box", "x": x, "y": y, "w": width, "h": height,
            "width": round(float(box.get("width") or 0.0), 2),
            "stroke": stroke, "fill": fill,
        })

    return built, []


def image_ops(pack, n: int) -> tuple[list[dict], list[str]]:
    """One page's image placements.

    `name` is the file `write_image` wrote into the docpack's `images/`
    directory; `_cmd_codegen` copies that directory next to the generated
    .php so the emitted path resolves.
    """
    built: list[dict] = []
    warnings: list[str] = []
    for record in pack.page_images(n):
        if not record.get("bbox"):
            warnings.append(f"page {n}: image {record.get('name')} has no "
                            "recorded placement; skipped")
            continue
        x, y, width, height = geometry.to_rect(record["bbox"])
        built.append({"op": "image", "name": record["name"], "x": x, "y": y,
                      "w": width, "h": height})
    return built, warnings
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_codegen_ops.py -v`
Expected: all passed

- [ ] **Step 5: Run the full suite**

Run: `python -m pytest -q`
Expected: green

- [ ] **Step 6: Commit**

```bash
git add src/dockit/codegen/ops.py tests/test_codegen_ops.py
git commit -m "feat: build rule, box and image ops from the page sidecars

page_graphics and page_images had no caller in codegen, so rules, filled
boxes and every placed image were absent from generated PHP. Boxes carry
the stroke flag and fill colour ingest already records; a box that is
neither is dropped, and an image with no recorded placement is reported
rather than drawn at a guessed position."
```

---

### Task 5: Table ops from per-cell geometry

**Files:**
- Modify: `src/dockit/codegen/ops.py` (append)
- Modify: `tests/test_codegen_ops.py` (append)

**Interfaces:**
- Consumes: `geometry.to_rect` (Task 1), `fonts.map_font` (Task 2), `graphic_ops`'s rule ops (Task 4) — passed in as `rules`.
- Produces:
  - `UNIFORM_TABLE_WIDTH: float` = `515.0`, `UNIFORM_ROW_HEIGHT: float` = `18.0`, `BORDER_TOL: float` = `1.0`
  - `table_ops(pack, entry: dict, rules: list[dict]) -> tuple[list[dict], list[str]]` emitting one `{"op": "table", "x", "y", "rows", "widths", "heights", "fonts", "borders"}`
  - `fonts` is a per-cell `[family, style, size]` grid; `borders` a per-cell edge string drawn from `"LTRB"`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_ops.py`:

```python
def _table_pack(tmp_path, rows, cells=None, entry_bbox=None, name="tp"):
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", [])
    pack.write_table("p0001_t01", rows)
    if cells is not None:
        pack.write_table_cells("p0001_t01", cells)
    entry = {"id": "p0001_t01", "page": 1, "row_count": len(rows),
             "cols": len(rows[0]), "header": rows[0], "strategy": "lattice",
             "confidence": 0.9, "bbox": entry_bbox or [40.0, 200.0, 300.0, 260.0],
             "continues": None, "adjacent": None, "suspect": None}
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[entry]))
    return pack, entry


def _cell(x0, top, x1, bottom, *, size=10.0, bold=False):
    return {"bbox": [x0, top, x1, bottom],
            "font": {"name": "AAAA+Times", "family": "Times", "size": size,
                     "bold": bold, "italic": False, "color": "#000000"},
            "lines": []}


def test_table_ops_takes_widths_and_heights_from_the_cell_geometry(tmp_path):
    """Defect 8: column width was 515.0/ncols, row height a literal 18,
    and cell font a literal helvetica at 10pt, while table_cells offered
    per-cell bbox and font."""
    rows = [["A", "B"], ["1", "2"]]
    cells = [[_cell(40.0, 200.0, 140.0, 220.0, bold=True),
              _cell(140.0, 200.0, 300.0, 220.0, bold=True)],
             [_cell(40.0, 220.0, 140.0, 245.0),
              _cell(140.0, 220.0, 300.0, 245.0)]]
    pack, entry = _table_pack(tmp_path, rows, cells)
    built, warnings = ops.table_ops(pack, entry, [])
    assert len(built) == 1
    table = built[0]
    assert table["widths"] == [100.0, 160.0]
    assert table["heights"] == [20.0, 25.0]
    assert (table["x"], table["y"]) == (40.0, 200.0)
    assert table["fonts"][0][0] == ["times", "B", 10.0]
    assert table["fonts"][1][0] == ["times", "", 10.0]
    assert warnings == []


def test_table_ops_uses_the_per_column_maximum_width(tmp_path):
    """One short measured cell must not narrow its whole column."""
    rows = [["A", "B"], ["1", "2"]]
    cells = [[_cell(40.0, 200.0, 90.0, 220.0), _cell(140.0, 200.0, 300.0, 220.0)],
             [_cell(40.0, 220.0, 140.0, 240.0), _cell(140.0, 220.0, 300.0, 240.0)]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t2")
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["widths"] == [100.0, 160.0]


def test_table_ops_inherits_a_null_cells_font_from_its_row(tmp_path):
    rows = [["A", "B"], ["1", "2"]]
    cells = [[_cell(40.0, 200.0, 140.0, 220.0, bold=True), None],
             [_cell(40.0, 220.0, 140.0, 240.0), None]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t3")
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["fonts"][0][1] == ["times", "B", 10.0]
    assert built[0]["fonts"][1][1] == ["times", "", 10.0]


def test_table_ops_derives_cell_borders_from_coincident_rules(tmp_path):
    """This is what connects the rules built in Task 4 to the table they
    belong to: a cell edge with a rule along it gets that edge drawn."""
    rows = [["A"]]
    cells = [[_cell(40.0, 200.0, 140.0, 220.0)]]
    rules = [{"op": "rule", "x": 40.0, "y": 200.0, "w": 100.0, "h": 0.5,
              "width": 1.0, "dir": "h"},
             {"op": "rule", "x": 40.0, "y": 200.0, "w": 0.5, "h": 20.0,
              "width": 1.0, "dir": "v"}]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t4")
    built, _ = ops.table_ops(pack, entry, rules)
    assert built[0]["borders"][0][0] == "LT"


def test_table_ops_gives_no_borders_when_the_page_has_no_rules(tmp_path):
    rows = [["A"]]
    pack, entry = _table_pack(tmp_path, rows, [[_cell(40.0, 200.0, 140.0, 220.0)]],
                              name="t5")
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["borders"][0][0] == ""


def test_table_ops_falls_back_to_uniform_widths_without_cell_geometry(tmp_path):
    """table_cells returns None for a v1 pack, or when geometry was not
    captured. Today's uniform behaviour is kept exactly, plus a warning
    saying so."""
    rows = [["A", "B", "C"], ["1", "2", "3"]]
    pack, entry = _table_pack(tmp_path, rows, cells=None, name="t6")
    built, warnings = ops.table_ops(pack, entry, [])
    table = built[0]
    assert table["widths"] == [round(515.0 / 3, 2)] * 3
    assert table["heights"] == [18.0, 18.0]
    assert table["fonts"][0][0] == ["helvetica", "B", 10.0]
    assert table["fonts"][1][0] == ["helvetica", "", 10.0]
    assert warnings == ["table p0001_t01: no cell geometry; emitted with "
                        "uniform widths"]


def test_table_ops_positions_the_uniform_fallback_at_the_manifest_bbox(tmp_path):
    """The old build hardcoded x=40 and left y unset, so the table could
    not sort into document position."""
    rows = [["A"]]
    pack, entry = _table_pack(tmp_path, rows, cells=None,
                              entry_bbox=[71.04, 300.0, 500.0, 400.0], name="t7")
    built, _ = ops.table_ops(pack, entry, [])
    assert (built[0]["x"], built[0]["y"]) == (71.04, 300.0)


def test_table_ops_emits_nothing_for_an_empty_table(tmp_path):
    pack, entry = _table_pack(tmp_path, [[]], cells=None, name="t8")
    pack.write_table("p0001_t01", [])
    built, warnings = ops.table_ops(pack, entry, [])
    assert (built, warnings) == ([], [])


def test_table_ops_on_a_real_ingest_uses_measured_widths(table_pdf, tmp_path):
    from dockit.ingest import ingest
    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]
    rules, _ = ops.graphic_ops(pack, entry["page"])
    built, warnings = ops.table_ops(pack, entry, rules)
    assert built
    assert len(set(built[0]["widths"])) > 1, "measured columns are not uniform"
    assert "no cell geometry" not in " ".join(warnings)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_codegen_ops.py -k table -v`
Expected: FAIL — `AttributeError: module 'dockit.codegen.ops' has no attribute 'table_ops'`

- [ ] **Step 3: Write the implementation**

Append to `src/dockit/codegen/ops.py`:

```python
# The pre-geometry fallback constants, kept verbatim from the original
# build so a pack without cell geometry generates exactly what it did
# before -- 515pt is A4 portrait's width between 40pt margins.
UNIFORM_TABLE_WIDTH = 515.0
UNIFORM_ROW_HEIGHT = 18.0
FALLBACK_CELL_FONT = ("helvetica", 10.0)

# A rule and the cell edge it draws are measured independently, so they
# agree to within about a point rather than exactly.
BORDER_TOL = 1.0


def table_ops(pack, entry: dict, rules: list[dict]) -> tuple[list[dict], list[str]]:
    """One table, as a single grid op.

    `rules` are this page's rule ops (from `graphic_ops`); a cell edge
    with a rule along it is drawn as a `Cell` border, which is how the
    reference reports in `example_report/fpdf` draw their lattices and
    underlines.
    """
    rows = pack.table_rows(entry["id"])
    if not rows or not any(rows):
        return [], []

    cells = pack.table_cells(entry["id"])
    if not cells:
        return _uniform_table(entry, rows)
    return _measured_table(entry, rows, cells, rules)


def _measured_table(entry, rows, cells, rules) -> tuple[list[dict], list[str]]:
    ncols = max((len(row) for row in cells), default=0) or len(rows[0])

    widths = []
    for column in range(ncols):
        measured = [geometry.to_rect(cells[r][column]["bbox"])[2]
                    for r in range(len(cells))
                    if column < len(cells[r]) and cells[r][column]]
        widths.append(round(max(measured), 2) if measured
                      else round(UNIFORM_TABLE_WIDTH / ncols, 2))

    heights = []
    for row in cells:
        measured = [geometry.to_rect(cell["bbox"])[3] for cell in row if cell]
        heights.append(round(max(measured), 2) if measured
                       else UNIFORM_ROW_HEIGHT)

    warnings: list[str] = []
    faces, borders = [], []
    for row in cells:
        row_default = next((cell["font"] for cell in row if cell), {})
        face_row, border_row = [], []
        for cell in row:
            font = (cell or {}).get("font") or row_default
            family, style, warning = map_font(font)
            if warning:
                warnings.append(warning)
            face_row.append([family, style,
                             round(float(font.get("size")
                                         or FALLBACK_CELL_FONT[1]), 2)])
            border_row.append(_cell_border(cell, rules) if cell else "")
        faces.append(face_row)
        borders.append(border_row)

    first = next((cell for row in cells for cell in row if cell), None)
    x, y, _, _ = geometry.to_rect(first["bbox"])
    return ([{"op": "table", "x": x, "y": y, "rows": rows, "widths": widths,
              "heights": heights, "fonts": faces, "borders": borders}],
            warnings)


def _uniform_table(entry, rows) -> tuple[list[dict], list[str]]:
    """Today's geometry-free behaviour, kept exactly, plus a warning.

    The only change is position: the grid starts at the manifest entry's
    own bbox rather than a hardcoded x=40 with no y, so it can sort into
    document order with everything else on the page.
    """
    ncols = len(rows[0])
    width = round(UNIFORM_TABLE_WIDTH / ncols, 2)
    bbox = entry.get("bbox") or [40.0, 0.0, 40.0 + UNIFORM_TABLE_WIDTH, 0.0]
    x, y, _, _ = geometry.to_rect(bbox)
    family, size = FALLBACK_CELL_FONT
    faces = [[[family, "B" if index == 0 else "", size] for _ in row]
             for index, row in enumerate(rows)]
    return ([{"op": "table", "x": x, "y": y, "rows": rows,
              "widths": [width] * ncols,
              "heights": [UNIFORM_ROW_HEIGHT] * len(rows),
              "fonts": faces,
              "borders": [["LTRB" for _ in row] for row in rows]}],
            [f"table {entry['id']}: no cell geometry; emitted with "
             "uniform widths"])


def _cell_border(cell, rules) -> str:
    """The subset of "LTRB" whose edges have a rule along them."""
    x, y, width, height = geometry.to_rect(cell["bbox"])
    edges = ""
    for code, segment in (("L", (x, y, x, y + height)),
                          ("T", (x, y, x + width, y)),
                          ("R", (x + width, y, x + width, y + height)),
                          ("B", (x, y + height, x + width, y + height))):
        if any(_rule_covers(rule, segment) for rule in rules):
            edges += code
    return edges


def _rule_covers(rule, segment) -> bool:
    ax, ay, bx, by = segment
    rx, ry, rw, rh = rule["x"], rule["y"], rule["w"], rule["h"]
    if rule["dir"] == "h":
        if ay != by:
            return False
        return (abs(ry - ay) <= BORDER_TOL
                and rx <= ax + BORDER_TOL and rx + rw >= bx - BORDER_TOL)
    if ax != bx:
        return False
    return (abs(rx - ax) <= BORDER_TOL
            and ry <= ay + BORDER_TOL and ry + rh >= by - BORDER_TOL)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_codegen_ops.py -v`
Expected: all passed

- [ ] **Step 5: Run the full suite**

Run: `python -m pytest -q`
Expected: green

- [ ] **Step 6: Commit**

```bash
git add src/dockit/codegen/ops.py tests/test_codegen_ops.py
git commit -m "feat: build table ops from per-cell geometry and page rules

Column widths and row heights now come from the per-cell bboxes
table_cells records, each cell draws in its own font, and a cell edge
with a coincident rule along it gets that border drawn. A pack without
cell geometry keeps the previous uniform grid verbatim and says so, but
starts at the manifest bbox so it can sort into document position."
```

---

### Task 6: Rewire `build_ir`

**Files:**
- Modify: `src/dockit/codegen/common.py` (whole `build_ir`, and the module docstring)
- Modify: `tests/test_codegen_ops.py` (append)

**Interfaces:**
- Consumes: everything from Tasks 1-5.
- Produces the new IR:
  ```python
  {"unit": "pt", "mode": str, "source": str, "warnings": list[str],
   "pages": [{"n": int, "width": float, "height": float, "orient": str,
              "ops": list[dict]}]}
  ```
  The top-level `"format": "A4"` key is **removed** — page size is per-page now. `flow` mode still emits only `text` ops, unchanged in shape and order.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_ops.py`:

```python
from dockit.codegen import common
from dockit.errors import DockitError
import pytest


def test_build_ir_absolute_carries_per_page_size_and_orientation(tmp_path):
    """Defect 1: both emitters opened with a hardcoded portrait A4, so
    every absolute coordinate landed on a page of the wrong size. The
    reference ijazah page is 935.52 x 609.6pt landscape."""
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [BLOCK])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 935.52, "height": 609.6}],
        tables=[]))
    ir = common.build_ir(pack, mode="absolute")
    assert "format" not in ir
    assert ir["pages"][0]["orient"] == "L"
    assert (ir["pages"][0]["width"], ir["pages"][0]["height"]) == (935.52, 609.6)


def test_build_ir_absolute_orders_graphics_before_content(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [BLOCK])
    pack.write_page_graphics(1, {"rules": [], "boxes": [
        {"bbox": [0.0, 400.0, 595.0, 500.0], "width": 0.0,
         "stroke": False, "fill": "#eeeeee"}]})
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))
    kinds = [op["op"] for op in common.build_ir(pack, mode="absolute")["pages"][0]["ops"]]
    assert kinds[0] == "box"


def test_build_ir_collects_and_dedupes_warnings(tmp_path):
    """Two Garamond runs must not produce the same warning twice, and the
    first-seen order is preserved so the receipt reads predictably."""
    garamond = {"name": "AAAA+Garamond", "family": "Garamond", "size": 12.0,
                "bold": False, "italic": False, "color": "#000000"}
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "one", "words": [[40.0, 90.0]], "font": garamond},
                       {"text": "two", "words": [[92.0, 140.0]], "font": garamond}]}]
    pack = _pack(tmp_path, [BLOCK], lines)
    ir = common.build_ir(pack, mode="absolute")
    assert ir["warnings"] == ["Garamond -> helvetica (core-font fallback)"]


def test_build_ir_reports_a_page_with_no_recorded_size(tmp_path):
    """A hand-built pack records no width/height (see
    tests/test_codegen_tcpdf.py:83). That degrades with a warning."""
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [BLOCK])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None}],
        tables=[]))
    ir = common.build_ir(pack, mode="absolute")
    assert "page 1: no recorded page size; assumed A4 portrait" in ir["warnings"]
    assert ir["pages"][0]["width"] == 595.28


def test_build_ir_flow_mode_still_emits_only_block_text_ops(text_pdf, tmp_path):
    """flow mode is the seed for hand-edited templates and must not
    change: its ops keep the 'text' shape, in block order, with x/y of
    None."""
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    assert {op["op"] for page in ir["pages"] for op in page["ops"]} <= {"text",
                                                                       "table"}
    text = [op for page in ir["pages"] for op in page["ops"]
            if op["op"] == "text"]
    assert text and all(op["x"] is None and op["y"] is None for op in text)


def test_build_ir_absolute_emits_no_text_ops(text_pdf, tmp_path):
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    kinds = {op["op"] for page in ir["pages"] for op in page["ops"]}
    assert "text" not in kinds
    assert "run" in kinds


def test_build_ir_honours_the_pages_filter(text_pdf, tmp_path):
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), pages=[2],
                         mode="absolute")
    assert [page["n"] for page in ir["pages"]] == [2]


def test_build_ir_still_rejects_an_unknown_mode(tmp_path):
    with pytest.raises(DockitError) as excinfo:
        common.build_ir(_pack(tmp_path, [BLOCK]), mode="sideways")
    assert excinfo.value.code == "BAD_INPUT"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_codegen_ops.py -k build_ir -v`
Expected: FAIL — the IR still has `"format": "A4"`, no `warnings`, no `orient`, and absolute mode still emits `text` ops

- [ ] **Step 3: Rewrite `build_ir`**

Replace the whole of `src/dockit/codegen/common.py` with:

```python
"""docpack -> a drawing IR both PHP generators consume.

Both generators emit in points, matching pdfplumber's coordinate space --
`bbox` is `[x0, top, x1, bottom]` measured from the page top -- so a
block's bounding box transfers into `SetXY`/`Cell` calls with no
conversion.

Two modes, two op vocabularies:

`flow` emits one `text` op per block, in block order, with no
coordinates, and the generators turn each into a `MultiCell` that the
library wraps and paginates itself. It is the starting point for a
hand-edited template, and its output is deliberately frozen.

`absolute` emits placed ops -- `run`, `rule`, `box`, `image`, `table` --
built by `ops.py` from the per-line, graphics, image and per-cell table
sidecars, ordered by `geometry.order_ops` into a background layer and a
content layer. It is the mode `--verify` measures.

Nothing here raises except `BAD_INPUT` on an unknown mode. Every
shortfall in the docpack -- a missing sidecar, an unmapped font, a page
with no recorded size -- becomes a string in `ir["warnings"]`, which
`_cmd_codegen` puts on the receipt. `codegen` always has to leave a
runnable .php behind.
"""

from ..errors import DockitError
from . import geometry, ops
from .fonts import map_font

MODES = ("flow", "absolute")
DEFAULT_SIZE = ops.DEFAULT_SIZE


def build_ir(pack, *, pages=None, mode: str = "flow") -> dict:
    if mode not in MODES:
        raise DockitError("BAD_INPUT", f"unknown codegen mode: {mode}",
                          hint=f"use one of {', '.join(MODES)}")

    manifest = pack.manifest()
    wanted = set(pages) if pages else {p["n"] for p in manifest["pages_index"]}
    tables_by_page: dict[int, list[dict]] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry)

    warnings: list[str] = []
    out_pages = []
    for page in manifest["pages_index"]:
        if page["n"] not in wanted:
            continue
        orient, width, height, warning = geometry.page_setup(page)
        if warning:
            warnings.append(warning)

        if mode == "flow":
            page_ops, page_warnings = _flow_ops(
                pack, page["n"], tables_by_page.get(page["n"], []))
        else:
            page_ops, page_warnings = _absolute_ops(
                pack, page["n"], tables_by_page.get(page["n"], []))
        warnings.extend(page_warnings)

        out_pages.append({"n": page["n"], "width": width, "height": height,
                          "orient": orient, "ops": page_ops})

    return {"unit": "pt", "mode": mode, "pages": out_pages,
            "source": manifest["source"], "warnings": _dedupe(warnings)}


def _absolute_ops(pack, n, entries) -> tuple[list[dict], list[str]]:
    warnings: list[str] = []
    built: list[dict] = []
    for builder in (ops.graphic_ops, ops.run_ops, ops.image_ops):
        page_ops, page_warnings = builder(pack, n)
        built.extend(page_ops)
        warnings.extend(page_warnings)

    rules = [op for op in built if op["op"] == "rule"]
    for entry in entries:
        table, table_warnings = ops.table_ops(pack, entry, rules)
        built.extend(table)
        warnings.extend(table_warnings)

    return geometry.order_ops(built), warnings


def _flow_ops(pack, n, entries) -> tuple[list[dict], list[str]]:
    """The frozen pre-fidelity op stream, block-level and unordered.

    Kept byte-for-byte compatible: one `text` op per non-table block with
    `x`/`y` of None, then one `table` op per table, in manifest order. The
    only change is that a font fallback now surfaces as a warning instead
    of being discarded.
    """
    built: list[dict] = []
    warnings: list[str] = []
    for block in pack.page_blocks(n):
        if block["role"] == "table" or not block["text"].strip():
            continue
        family, style, warning = map_font(block["font"])
        if warning:
            warnings.append(warning)
        size = block["font"]["size"] or DEFAULT_SIZE
        if block["role"] == "heading" and not style:
            style = "B"
        _, top, _, _ = geometry.to_rect(block["bbox"])
        bottom = float(block["bbox"][3])
        built.append({
            "op": "text", "x": None, "y": None, "w": 0,
            "h": round(min(bottom - top, size * 1.4), 2),
            "text": block["text"], "family": family, "style": style,
            "size": round(size, 2), "role": block["role"],
        })

    for entry in entries:
        rows = pack.table_rows(entry["id"])
        if not rows:
            continue
        width = ops.UNIFORM_TABLE_WIDTH / len(rows[0])
        built.append({"op": "table", "x": None, "y": None, "rows": rows,
                      "widths": [round(width, 2)] * len(rows[0])})
    return built, warnings


def _dedupe(warnings: list[str]) -> list[str]:
    """First-seen order, no repeats -- a receipt reporting the same font
    fallback once per run is unreadable."""
    seen: set[str] = set()
    out = []
    for warning in warnings:
        if warning not in seen:
            seen.add(warning)
            out.append(warning)
    return out
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_codegen_ops.py -v`
Expected: all passed

- [ ] **Step 5: Run the codegen suite — the emitters still read the old IR**

Run: `python -m pytest tests/test_codegen_fpdf.py tests/test_codegen_tcpdf.py -v`
Expected: FAIL on absolute-mode tests (the emitters do not know the new ops yet), PASS on flow-mode tests. This is the expected intermediate state; Task 7 closes it. Do not patch the emitters here.

- [ ] **Step 6: Commit**

```bash
git add src/dockit/codegen/common.py tests/test_codegen_ops.py
git commit -m "feat: rewire build_ir onto the geometry and ops modules

Absolute mode now emits placed run/rule/box/image/table ops, ordered
into a background and a content layer, with per-page size and
orientation replacing the top-level 'format' key. Warnings are collected
and deduped for the receipt. flow mode's op stream is unchanged apart
from surfacing a font fallback it used to discard.

The emitters still read the old IR and their absolute-mode tests fail
until the next commit."
```

---

### Task 7: Emitters

**Files:**
- Create: `src/dockit/codegen/emit.py`
- Modify: `src/dockit/codegen/fpdf.py` (whole file)
- Modify: `src/dockit/codegen/tcpdf.py` (whole file)
- Modify: `tests/test_codegen_fpdf.py`, `tests/test_codegen_tcpdf.py` (append; and extend `FPDF_STUB`)

**Interfaces:**
- Consumes: the IR from Task 6; `geometry.rgb` (Task 1).
- Produces:
  - `emit.php_string(value: str) -> str` — moved here from `tcpdf.py`, which re-exports it for compatibility
  - `emit.page_ops(ops: list[dict]) -> list[str]` — **absolute-mode ops only**
  - `emit.flow_page_ops(ops: list[dict], *, table_preamble: bool) -> list[str]` — the frozen pre-change flow loop, verbatim
  - `emit.constructor_args(page: dict, mode: str) -> str`
  - `emit.page_break(page: dict, first: dict, mode: str) -> str`
  - `tcpdf.php_string` stays importable (`fpdf.py` imports it today)

**Why flow emission is a separate function.** Routing flow ops through the
new absolute machinery breaks byte-identity three ways, and byte-identity is
binding (Global Constraints, success criterion 5):

1. `_State` suppresses a repeated `SetFont`; the old flow loop emitted one
   before **every** `MultiCell` unconditionally.
2. A flow table op carries no `fonts`/`heights`/`borders`, so the shared
   table path would default to `'LTRB'`, `18.0` and `helvetica`/`10.0` where
   the old output has `1`, `18`, and a bold header row at `10`.
3. `tcpdf.py:60` emits an extra `$pdf->SetFont('helvetica', '', 10);` before
   each flow table that `fpdf.py` does not. A single shared code path drops
   it. `table_preamble=True` is how TCPDF keeps it.

So `flow_page_ops` is a transcription of the two pre-change loops, not a
re-derivation. Do not "improve" it.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_fpdf.py`:

```python
def _landscape_pack(tmp_path):
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "AAAA+Times", "family": "Times", "size": 12.0,
            "bold": True, "italic": False, "color": "#ff0000"}
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "role": "body",
                             "bbox": [40.0, 100.0, 300.0, 114.0],
                             "text": "hello", "order": 0, "font": font}])
    pack.write_page_lines(1, [{"block": "p0001_b01",
                               "bbox": [40.0, 100.0, 300.0, 114.0],
                               "runs": [{"text": "hello",
                                         "words": [[40.0, 90.0]],
                                         "font": font}]}])
    pack.write_page_graphics(1, {
        "rules": [{"bbox": [40.0, 200.0, 500.0, 201.0], "width": 1.42,
                   "dir": "h"}],
        "boxes": [{"bbox": [10.0, 300.0, 200.0, 340.0], "width": 0.5,
                   "stroke": True, "fill": "#eeeeee"}]})
    pack.write_page_images(1, [{"name": "p0001_i01.png", "src": "image",
                                "bbox": [71.0, 400.0, 191.0, 460.0]}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 1,
                "heading": None, "ocr_conf": None,
                "width": 935.52, "height": 609.6}],
        tables=[]))
    return pack


def test_absolute_mode_opens_the_real_page_size(tmp_path):
    """Defect 1 + 2: a hardcoded portrait A4 with 40pt margins and auto
    page break, under coordinates that are already page-absolute."""
    ir = common.build_ir(_landscape_pack(tmp_path), mode="absolute")
    php = generate(ir)
    assert "new FPDF('L', 'pt', array(935.52, 609.6))" in php
    assert "$pdf->SetMargins(0, 0, 0);" in php
    assert "$pdf->SetAutoPageBreak(false);" in php
    assert "SetMargins(40, 40, 40)" not in php


def test_flow_mode_preamble_is_unchanged(text_pdf, tmp_path):
    """flow mode is the template seed and must stay byte-identical."""
    ingest(text_pdf, tmp_path / "dp")
    php = generate(common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow"))
    assert "new FPDF('P', 'pt', 'A4')" in php
    assert "$pdf->SetMargins(40, 40, 40);" in php
    assert "$pdf->SetAutoPageBreak(true, 40);" in php


def test_absolute_mode_emits_run_colour_rules_boxes_and_images(tmp_path):
    php = generate(common.build_ir(_landscape_pack(tmp_path), mode="absolute"))
    assert "$pdf->SetTextColor(255, 0, 0);" in php
    assert "$pdf->SetXY(40.0, 100.0);" in php
    assert "$pdf->Cell(50.0, 14.0, 'hello', 0, 0, 'L');" in php
    assert "$pdf->SetLineWidth(1.42);" in php
    assert "$pdf->Line(40.0, 200.0, 500.0, 200.0);" in php
    assert "$pdf->SetFillColor(238, 238, 238);" in php
    assert "$pdf->Rect(10.0, 300.0, 190.0, 40.0, 'DF');" in php
    assert ("$pdf->Image(__DIR__ . '/images/p0001_i01.png', "
            "71.0, 400.0, 120.0, 60.0);") in php


def test_absolute_mode_sets_a_repeated_font_and_colour_only_once(tmp_path):
    """Generated source has to stay readable; re-stating an unchanged
    SetFont before every Cell triples its length."""
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "AAAA+Times", "family": "Times", "size": 12.0,
            "bold": False, "italic": False, "color": "#000000"}
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "role": "body",
                             "bbox": [40.0, 100.0, 300.0, 200.0],
                             "text": "a", "order": 0, "font": font}])
    pack.write_page_lines(1, [
        {"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
         "runs": [{"text": "a", "words": [[40.0, 60.0]], "font": font}]},
        {"block": "p0001_b01", "bbox": [40.0, 120.0, 300.0, 134.0],
         "runs": [{"text": "b", "words": [[40.0, 60.0]], "font": font}]}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 2, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))
    php = generate(common.build_ir(pack, mode="absolute"))
    assert php.count("SetFont('times'") == 1
    assert php.count("SetTextColor(0, 0, 0)") == 1


def test_absolute_mode_generated_php_has_no_newline_inside_a_cell(
        text_pdf, tmp_path):
    """Success criterion 2. Neither library honours \\n inside Cell."""
    ingest(text_pdf, tmp_path / "dp")
    php = generate(common.build_ir(DocPack.open(tmp_path / "dp"),
                                   mode="absolute"))
    for line in php.splitlines():
        assert not (line.strip().startswith("$pdf->Cell(") and "\\n" in line)


def test_absolute_mode_php_lints(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    php = tmp_path / "out.php"
    php.write_text(generate(common.build_ir(DocPack.open(tmp_path / "dp"),
                                            mode="absolute")),
                   encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stdout


def test_a_mixed_size_document_sizes_each_addpage(tmp_path):
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "Times", "family": "Times", "size": 12.0}
    for n in (1, 2):
        pack.write_page(n, "", [{"id": f"p{n:04d}_b01", "page": n,
                                 "role": "body", "text": "x", "order": 0,
                                 "bbox": [10.0, 10.0, 100.0, 24.0],
                                 "font": font}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89},
               {"n": 2, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 935.52, "height": 609.6}],
        tables=[]))
    php = generate(common.build_ir(pack, mode="absolute"))
    assert "$pdf->AddPage('L', array(935.52, 609.6));" in php
```

Append to `tests/test_codegen_tcpdf.py`:

```python
def test_tcpdf_absolute_mode_opens_the_real_page_size_and_zero_margins(tmp_path):
    from tests.test_codegen_fpdf import _landscape_pack
    php = tcpdf.generate(common.build_ir(_landscape_pack(tmp_path),
                                         mode="absolute"))
    assert "new TCPDF('L', 'pt', array(935.52, 609.6), true, 'UTF-8', false)" in php
    assert "$pdf->SetMargins(0, 0, 0);" in php
    assert "$pdf->SetAutoPageBreak(false);" in php


def test_tcpdf_flow_mode_preamble_is_unchanged(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    php = tcpdf.generate(common.build_ir(DocPack.open(tmp_path / "dp"),
                                         mode="flow"))
    assert "new TCPDF('P', 'pt', 'A4', true, 'UTF-8', false)" in php
    assert "$pdf->SetMargins(40, 40, 40);" in php
    assert "$pdf->SetAutoPageBreak(true, 40);" in php


def test_php_string_escapes_a_newline_into_a_double_quoted_literal(tmp_path):
    """A PHP single-quoted literal does not interpret \\n, so a string
    carrying one has to switch quoting. Strings without a newline keep
    single quotes so existing generated output is unchanged."""
    from dockit.codegen import emit
    assert emit.php_string("plain") == "'plain'"
    assert emit.php_string("O'Brien") == "'O\\'Brien'"
    assert emit.php_string("a\nb") == '"a\\nb"'
    assert emit.php_string('has "quotes" and $var\n') == (
        '"has \\"quotes\\" and \\$var\\n"')


def test_tcpdf_re_exports_php_string_for_its_existing_importers(tmp_path):
    from dockit.codegen import emit, tcpdf as tcpdf_module
    assert tcpdf_module.php_string is emit.php_string
```

Extend `FPDF_STUB` in `tests/test_codegen_fpdf.py` so the render-through test still runs against the new calls — add these methods inside the class:

```php
    public function SetTextColor($r, $g = -1, $b = -1) {}
    public function SetFillColor($r, $g = -1, $b = -1) {}
    public function SetDrawColor($r, $g = -1, $b = -1) {}
    public function SetLineWidth($w) {}
    public function Line($x1, $y1, $x2, $y2) {}
    public function Rect($x, $y, $w, $h, $style = '') {}
    public function Image($file, $x = null, $y = null, $w = 0, $h = 0) {}
```

and change its `AddPage` and constructor signatures to accept the new arguments:

```php
    public function __construct($orientation = 'P', $unit = 'pt', $size = 'A4') {}
    public function AddPage($orientation = '', $size = '') {}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_codegen_fpdf.py tests/test_codegen_tcpdf.py -v`
Expected: FAIL — no `emit` module; absolute-mode assertions unmet

- [ ] **Step 3: Write `emit.py`**

Create `src/dockit/codegen/emit.py`:

```python
"""Ops -> the PHP call lines TCPDF and FPDF share.

The two libraries differ in their constructor, their header/footer
switches and their `Output` argument order, so each generator keeps its
own preamble. Everything between `AddPage` and `Output` -- `SetFont`,
`SetTextColor`, `SetFillColor`, `SetLineWidth`, `SetXY`, `Cell`, `Line`,
`Rect`, `Image` -- is the same call in both, and lives here so five op
kinds are not written twice.
"""

from . import geometry
from .ops import HAIRLINE


def php_string(value: str) -> str:
    """A PHP literal for `value`.

    Single-quoted by default, because a single-quoted literal needs only
    backslash and quote escaped and that is what this generator has
    always emitted. A value carrying a newline switches to double quotes:
    a single-quoted literal does not interpret `\\n`, so the newline
    would land in the PDF as a literal backslash-n or a raw line break
    inside the source. Double quotes also mean `$` has to be escaped.
    """
    if "\n" not in value and "\r" not in value:
        return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"
    escaped = (value.replace("\\", "\\\\")
                    .replace('"', '\\"')
                    .replace("$", "\\$")
                    .replace("\r", "\\r")
                    .replace("\n", "\\n"))
    return f'"{escaped}"'


def constructor_args(page: dict, mode: str) -> str:
    """The orientation and size arguments for one document's constructor.

    `flow` mode keeps the frozen `'P', 'pt', 'A4'` triple. `absolute`
    opens the page's real recorded size, because a coordinate measured on
    a 935.52 x 609.6pt page means nothing on A4.
    """
    if mode == "flow":
        return "'P', 'pt', 'A4'"
    return (f"{php_string(page['orient'])}, 'pt', "
            f"array({page['width']}, {page['height']})")


def page_break(page: dict, first: dict, mode: str) -> str:
    """`AddPage(...)`, sized only when this page differs from the first.

    A document may mix page sizes; re-stating the constructor's own size
    on every page would be noise.
    """
    if mode == "flow" or (page["orient"], page["width"], page["height"]) == (
            first["orient"], first["width"], first["height"]):
        return "$pdf->AddPage();"
    return (f"$pdf->AddPage({php_string(page['orient'])}, "
            f"array({page['width']}, {page['height']}));")


class _State:
    """The last font, text colour, fill colour and line width emitted.

    Suppressing an unchanged setter is not an optimisation: generated
    source is meant to be read, and re-stating SetFont before every Cell
    triples its length.
    """

    def __init__(self):
        self.font = None
        self.text_color = None
        self.fill_color = None
        self.line_width = None

    def font_line(self, family, style, size):
        key = (family, style, size)
        if key == self.font:
            return []
        self.font = key
        return [f"$pdf->SetFont({php_string(family)}, "
                f"{php_string(style)}, {size});"]

    def text_color_line(self, color):
        key = geometry.rgb(color)
        if key == self.text_color:
            return []
        self.text_color = key
        return [f"$pdf->SetTextColor({key[0]}, {key[1]}, {key[2]});"]

    def fill_color_line(self, color):
        key = geometry.rgb(color)
        if key == self.fill_color:
            return []
        self.fill_color = key
        return [f"$pdf->SetFillColor({key[0]}, {key[1]}, {key[2]});"]

    def line_width_line(self, width):
        value = round(width or HAIRLINE, 3)
        if value == self.line_width:
            return []
        self.line_width = value
        return [f"$pdf->SetLineWidth({value});"]


def page_ops(ops: list[dict]) -> list[str]:
    """One page's ABSOLUTE-mode ops as PHP lines.

    Flow mode does not come through here -- see `flow_page_ops`, which is a
    transcription of the frozen pre-change loop.
    """
    state = _State()
    lines: list[str] = []
    for op in ops:
        kind = op["op"]
        if kind == "run":
            lines += state.font_line(op["family"], op["style"], op["size"])
            lines += state.text_color_line(op["color"])
            lines.append(f"$pdf->SetXY({op['x']}, {op['y']});")
            lines.append(f"$pdf->Cell({op['w']}, {op['h']}, "
                         f"{php_string(op['text'])}, 0, 0, "
                         f"{php_string(op['align'])});")
        elif kind == "rule":
            lines += state.line_width_line(op["width"])
            if op["dir"] == "h":
                lines.append(f"$pdf->Line({op['x']}, {op['y']}, "
                             f"{round(op['x'] + op['w'], 2)}, {op['y']});")
            else:
                lines.append(f"$pdf->Line({op['x']}, {op['y']}, {op['x']}, "
                             f"{round(op['y'] + op['h'], 2)});")
        elif kind == "box":
            style = ("DF" if op["stroke"] and op["fill"]
                     else "F" if op["fill"] else "D")
            if op["fill"]:
                lines += state.fill_color_line(op["fill"])
            if op["stroke"]:
                lines += state.line_width_line(op["width"])
            lines.append(f"$pdf->Rect({op['x']}, {op['y']}, {op['w']}, "
                         f"{op['h']}, {php_string(style)});")
        elif kind == "image":
            lines.append(f"$pdf->Image(__DIR__ . "
                         f"{php_string('/images/' + op['name'])}, "
                         f"{op['x']}, {op['y']}, {op['w']}, {op['h']});")
        elif kind == "table":
            lines += _table_lines(op, state)
    return lines


def _table_lines(op, state) -> list[str]:
    """An absolute-mode table grid at its measured geometry.

    `SetX` before every row because `Cell(..., ln=0)` leaves the cursor at
    the end of the last cell, and the next row has to start back at the
    table's own left edge rather than the page margin.
    """
    lines = [f"$pdf->SetXY({op['x']}, {op['y']});"]
    faces = op["fonts"]
    borders = op["borders"]
    heights = op["heights"]
    widths = op["widths"]
    for index, row in enumerate(op["rows"]):
        height = heights[index]
        lines.append(f"$pdf->SetX({op['x']});")
        for column, cell in enumerate(row):
            width = widths[column] if column < len(widths) else widths[-1]
            family, style, size = faces[index][column]
            border = borders[index][column]
            lines += state.font_line(family, style, size)
            lines.append(f"$pdf->Cell({width}, {height}, "
                         f"{php_string(cell)}, "
                         f"{php_string(border) if border else '0'}, 0, 'L');")
        lines.append(f"$pdf->Ln({height});")
    return lines


def flow_page_ops(ops: list[dict], *, table_preamble: bool) -> list[str]:
    """The FROZEN pre-change flow loop, transcribed.

    This is a compatibility surface, not a design: `flow` mode seeds
    hand-edited templates and its output must stay byte-identical (success
    criterion 5). Three details are load-bearing and must not be
    "improved":

    * `SetFont` is emitted before EVERY `MultiCell`, never suppressed --
      the change-tracking `_State` deliberately does not apply here.
    * A table's cells are `Cell(width, 18, text, 1, 0, 'L')` with an
      integer 18 and an integer border 1, and the header row is bold at
      size 10. The flow table op carries no measured geometry to use
      instead.
    * `table_preamble` emits the extra `SetFont('helvetica', '', 10);`
      that the TCPDF generator has always written before a flow table and
      the FPDF generator has not.

    MultiCell, unlike Cell, does honour a newline, which is why flow mode
    can keep passing a whole block's text in one call.
    """
    lines: list[str] = []
    for op in ops:
        if op["op"] == "text":
            lines.append(f"$pdf->SetFont({php_string(op['family'])}, "
                         f"{php_string(op['style'])}, {op['size']});")
            lines.append(f"$pdf->MultiCell(0, {op['h']}, "
                         f"{php_string(op['text'])}, 0, 'L');")
            if op["role"] == "heading":
                lines.append("$pdf->Ln(6);")
        elif op["op"] == "table":
            if table_preamble:
                lines.append("$pdf->SetFont('helvetica', '', 10);")
            for index, row in enumerate(op["rows"]):
                lines.append(f"$pdf->SetFont('helvetica', "
                             f"{php_string('B' if index == 0 else '')}, 10);")
                for width, cell in zip(op["widths"], row):
                    lines.append(f"$pdf->Cell({width}, 18, "
                                 f"{php_string(cell)}, 1, 0, 'L');")
                lines.append("$pdf->Ln(18);")
    return lines
```

- [ ] **Step 4: Rewrite `fpdf.py`**

Replace the whole of `src/dockit/codegen/fpdf.py` with:

```python
"""IR -> FPDF PHP source.

FPDF has no `writeHTML`, so flow mode is `MultiCell`; absolute mode is
`SetXY` + `Cell` per run. The op emission itself is shared with the TCPDF
generator (see `emit.py`); what differs is the constructor, the absence
of TCPDF's header/footer switches, and `Output`'s argument order.
"""

from . import emit
from .emit import php_string

DEFAULT_REQUIRE = "require_once __DIR__ . '/fpdf/fpdf.php';"


def generate(ir: dict, *, lib_path: str | None = None,
             class_name: str = "FPDF") -> str:
    require = (f"require_once {php_string(lib_path)};" if lib_path
               else DEFAULT_REQUIRE)
    mode = ir["mode"]
    pages = ir["pages"]
    first = pages[0] if pages else {"orient": "P", "width": 595.28,
                                    "height": 841.89}

    lines = [
        "<?php",
        f"// Generated by dockit from {ir['source']} (mode: {mode}).",
        "// Regenerate rather than hand-editing; edits are lost on the next run.",
        require,
        "",
        f"$pdf = new {class_name}({emit.constructor_args(first, mode)});",
    ]
    if mode == "absolute":
        # Every coordinate below is already page-absolute, so a margin or
        # an automatic break would shift all of them.
        lines += ["$pdf->SetMargins(0, 0, 0);",
                  "$pdf->SetAutoPageBreak(false);", ""]
    else:
        lines += ["$pdf->SetMargins(40, 40, 40);",
                  "$pdf->SetAutoPageBreak(true, 40);", ""]

    for page in pages:
        lines.append(emit.page_break(page, first, mode))
        if mode == "flow":
            lines += emit.flow_page_ops(page["ops"], table_preamble=False)
        else:
            lines += emit.page_ops(page["ops"])
        lines.append("")

    lines += ["$pdf->Output('F', __DIR__ . '/output.pdf');", ""]
    return "\n".join(lines)
```

- [ ] **Step 5: Rewrite `tcpdf.py`**

Replace the whole of `src/dockit/codegen/tcpdf.py` with:

```python
"""IR -> TCPDF PHP source.

TCPDF is not installed on this machine, so this module is verified by
`php -l` and string-content assertions rather than by rendering (see
tests/test_codegen_tcpdf.py). The op emission is shared with the FPDF
generator; what differs is the constructor's extra arguments, the
header/footer switches, and `Output`'s argument order.

`php_string` is re-exported because `fpdf.py` and existing tests import
it from here; it lives in `emit.py` now that both generators need it.
"""

from . import emit
from .emit import php_string  # noqa: F401  (re-exported for importers)

DEFAULT_REQUIRE = "require_once __DIR__ . '/vendor/autoload.php';"


def generate(ir: dict, *, lib_path: str | None = None,
             class_name: str = "TCPDF") -> str:
    require = (f"require_once {php_string(lib_path)};" if lib_path
               else DEFAULT_REQUIRE)
    mode = ir["mode"]
    pages = ir["pages"]
    first = pages[0] if pages else {"orient": "P", "width": 595.28,
                                    "height": 841.89}

    lines = [
        "<?php",
        f"// Generated by dockit from {ir['source']} (mode: {mode}).",
        "// Regenerate rather than hand-editing; edits are lost on the next run.",
        require,
        "",
        f"$pdf = new {class_name}({emit.constructor_args(first, mode)}, "
        "true, 'UTF-8', false);",
        "$pdf->SetPrintHeader(false);",
        "$pdf->SetPrintFooter(false);",
    ]
    if mode == "absolute":
        lines += ["$pdf->SetMargins(0, 0, 0);",
                  "$pdf->SetAutoPageBreak(false);", ""]
    else:
        lines += ["$pdf->SetMargins(40, 40, 40);",
                  "$pdf->SetAutoPageBreak(true, 40);", ""]

    for page in pages:
        lines.append(emit.page_break(page, first, mode))
        if mode == "flow":
            # table_preamble=True: this generator has always written an
            # extra SetFont('helvetica', '', 10) before a flow table.
            lines += emit.flow_page_ops(page["ops"], table_preamble=True)
        else:
            lines += emit.page_ops(page["ops"])
        lines.append("")

    lines += ["$pdf->Output(__DIR__ . '/output.pdf', 'F');", ""]
    return "\n".join(lines)
```

- [ ] **Step 6: Run the codegen tests**

Run: `python -m pytest tests/test_codegen_fpdf.py tests/test_codegen_tcpdf.py -v`
Expected: all passed

- [ ] **Step 7: Run the full suite**

Run: `python -m pytest -q`
Expected: green

- [ ] **Step 8: Commit**

```bash
git add src/dockit/codegen/emit.py src/dockit/codegen/fpdf.py \
        src/dockit/codegen/tcpdf.py tests/test_codegen_fpdf.py \
        tests/test_codegen_tcpdf.py
git commit -m "feat: emit placed ops against the page's real size

Absolute mode now opens the page size the docpack recorded, drops the
margins and auto page break that were shifting every absolute
coordinate, and emits runs, rules, filled boxes, images and measured
table grids. SetFont and the colour setters are suppressed when
unchanged so the source stays readable, and a string carrying a newline
switches to a double-quoted literal. Op emission is shared between the
two generators rather than written twice; flow mode output is unchanged."
```

---

### Task 8: Verify pairing, receipt warnings, images copy

**Files:**
- Modify: `src/dockit/codegen/verify.py:73-90`
- Modify: `src/dockit/cli.py:272-298`
- Modify: `tests/test_cli.py` (append)
- Modify: `tests/test_codegen_fpdf.py` (append)

**Interfaces:**
- Consumes: `ir["warnings"]` and the `image` op from Tasks 6-7; `verify_generated`'s existing `pages=` argument.
- Produces: no new public API. `verify_generated`'s return shape is unchanged.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_fpdf.py`:

```python
def test_verify_pairs_a_filtered_source_page_with_the_right_replica_page(
        text_pdf, tmp_path, monkeypatch):
    """Defect 12: verify_generated rendered replica page n for source
    page n. With --pages 3 the replica has one page, so the comparison
    asked for a page that does not exist."""
    from dockit.codegen import verify as verify_module
    from dockit.ingest import raster

    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    php = tmp_path / "out.php"
    php.write_text("<?php file_put_contents(__DIR__.'/output.pdf', 'x');",
                   encoding="utf-8")
    (tmp_path / "fpdf").mkdir()
    (tmp_path / "fpdf" / "fpdf.php").write_text("<?php", encoding="utf-8")

    asked = []

    def fake_render(path, n, dpi=100):
        asked.append((Path(path).name, n))
        return Image.new("L", (10, 10), color=255)

    monkeypatch.setattr(raster, "render_page_image", fake_render)
    verify_module.verify_generated(php, pack, text_pdf, pages=[2],
                                   lib_path=str(tmp_path / "fpdf" / "fpdf.php"))
    assert ("output.pdf", 1) in asked, asked
    assert ("output.pdf", 2) not in asked
```

Append to `tests/test_cli.py`:

```python
def test_codegen_receipt_carries_a_font_fallback_warning(tmp_path, capsys):
    """Defect 11: an unmapped font silently became helvetica, and the
    pdf-codegen skill documents that as the single most common cause of a
    low similarity score.

    Built by hand rather than from a fixture PDF because every fixture is
    set in helvetica, which maps cleanly and so cannot exercise the
    fallback at all.
    """
    import json
    from dockit.cli import main
    from dockit.docpack import DocPack

    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "AAAAAV+Garamond", "family": "Garamond", "size": 12.0,
            "bold": False, "italic": False, "color": "#000000"}
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "role": "body",
                             "bbox": [40.0, 100.0, 300.0, 114.0],
                             "text": "hello", "order": 0, "font": font}])
    pack.write_manifest(pack.build_manifest(
        source="x.pdf", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 5, "est_tokens": 2, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))

    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "absolute", "-o", str(tmp_path / "out.php")])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert receipt["ok"] is True
    assert receipt["stats"]["mode"] == "absolute"
    assert "Garamond -> helvetica (core-font fallback)" in receipt["warnings"]


def test_codegen_receipt_has_no_warnings_for_a_clean_document(text_pdf,
                                                              tmp_path, capsys):
    """The fixtures are helvetica at a recorded A4 size, so nothing should
    degrade. A warning here means a false positive in the warning path."""
    import json
    from dockit.cli import main

    main(["ingest", str(text_pdf), "-o", str(tmp_path / "dp")])
    capsys.readouterr()
    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "absolute", "-o", str(tmp_path / "out.php")])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert "warnings" not in receipt, receipt.get("warnings")


def test_codegen_copies_the_images_directory_next_to_the_php(image_pdf,
                                                             tmp_path, capsys):
    """The generated Image() call is __DIR__-relative, so without the copy
    it references a path that does not exist beside the .php."""
    import json
    from dockit.cli import main

    main(["ingest", str(image_pdf), "-o", str(tmp_path / "dp")])
    capsys.readouterr()
    out = tmp_path / "gen" / "out.php"
    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "absolute", "-o", str(out)])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert (out.parent / "images").is_dir()
    assert any(p.suffix == ".png" for p in (out.parent / "images").iterdir())
    assert str(out.parent / "images") in receipt["out"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_cli.py -k codegen tests/test_codegen_fpdf.py -k verify_pairs -v`
Expected: FAIL — verify asks for replica page 2; no `images/` directory is copied

- [ ] **Step 3: Fix the verify pairing**

In `src/dockit/codegen/verify.py`, replace the comparison loop (currently `for n in (pages or [...]):` at line 78 through the end of the function) with:

```python
    scores = []
    # The generated PHP only contains the pages `build_ir` was given, so
    # the replica's page 1 is the FIRST requested source page, not source
    # page 1. Pairing them by number compared page 3 against a replica
    # page 3 that does not exist.
    requested = pages or [p["n"] for p in pack.manifest()["pages_index"]]
    for index, n in enumerate(requested, start=1):
        try:
            original = raster.render_page_image(source_pdf, n, dpi=100)
            replica = raster.render_page_image(produced, index, dpi=100)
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

- [ ] **Step 4: Wire warnings and the images copy into the CLI**

In `src/dockit/cli.py`, replace `_cmd_codegen`'s body from the `source = gen(ir, ...)` line to its `receipt.emit(...)` call with:

```python
    source = gen(ir, lib_path=args.lib_path)
    out_path = Path(_ensure_parent(args.out))
    out_path.write_text(source, encoding="utf-8")
    written = [args.out]

    # The generated Image() calls are __DIR__-relative, so the bytes have
    # to sit beside the .php or the PHP fails at run time.
    if any(op["op"] == "image" for page in ir["pages"] for op in page["ops"]):
        images = Path(args.docpack) / "images"
        if images.is_dir():
            destination = out_path.parent / "images"
            shutil.copytree(images, destination, dirs_exist_ok=True)
            written.append(str(destination))

    stats = {"target": args.target, "mode": args.mode, "pages": len(ir["pages"])}
    warnings = list(ir.get("warnings") or [])
    if args.verify:
        from .codegen import verify as codegen_verify

        source_pdf = args.source or pack.manifest()["source"]
        result = codegen_verify.verify_generated(
            args.out, pack, source_pdf, pages=pages, lib_path=args.lib_path)
        stats["verify"] = result
        warnings.extend(result.get("warnings") or [])

    receipt.emit("codegen", out=written, stats=stats, warnings=warnings,
                 next_="php -l " + args.out)
    return 0
```

Add `import shutil` to the module's imports if it is not already there.

- [ ] **Step 5: Run tests to verify they pass**

Run: `python -m pytest tests/test_cli.py tests/test_codegen_fpdf.py -v`
Expected: all passed

- [ ] **Step 6: Run the full suite**

Run: `python -m pytest -q`
Expected: green

- [ ] **Step 7: Commit**

```bash
git add src/dockit/codegen/verify.py src/dockit/cli.py tests/test_cli.py \
        tests/test_codegen_fpdf.py
git commit -m "fix: pair filtered pages in verify and surface codegen warnings

verify_generated rendered replica page n for source page n, so --pages 3
compared against a replica page that does not exist; the replica's pages
are the requested ones in order. The receipt now carries the IR's
warnings, including every core-font fallback, and codegen copies the
docpack's images/ beside the generated .php so its __DIR__-relative
Image() calls resolve."
```

---

### Task 9: Update the pdf-codegen skill

**Files:**
- Modify: `~/.claude/skills/pdf-codegen/SKILL.md`
- Modify: `~/.claude/skills/pdf-codegen/references/fonts.md`
- Modify: `~/.claude/skills/pdf-codegen/references/fpdf.md`, `references/tcpdf.md`

**Interfaces:**
- Consumes: the finished behaviour from Tasks 1-8.
- Produces: no code.

- [ ] **Step 1: Run the skill validator to see the current state**

Run: `python -m pytest tests/test_skills.py -v`
Expected: PASS (records the baseline before editing)

- [ ] **Step 2: Correct the font-mapping claims**

In `SKILL.md`, the "Font mapping is the usual failure" section currently says:

> A font this mapping doesn't recognize silently falls back to `helvetica` — no warning is raised at generation time.

Replace that sentence with:

```markdown
A font this mapping doesn't recognize falls back to `helvetica` and is
reported on the receipt as `<family> -> helvetica (core-font fallback)`,
once per family. Check the receipt's `warnings` before you spend time
debugging a low similarity score — an unmapped family is still the most
common cause, it is just no longer silent.
```

Also update the reference to `dockit.codegen.fonts.map_font` to note it
takes the whole font record, not a name string.

In `references/fonts.md`, add the structured-field rule: `bold`/`italic`
come from the record's own booleans, the family is matched on `font.family`
first and the `+`-stripped embedded name second, and the name-substring
heuristic applies only to a pre-v4 pack whose font record has neither
field.

- [ ] **Step 3: Describe what absolute mode now does**

In `SKILL.md`'s `--mode flow` vs `--mode absolute` table, replace the
`absolute` row's Output cell with:

```markdown
| `absolute` | The page at its recorded size and orientation, with `SetXY` + `Cell` per text run, `Line`/`Rect` for the source's rules and filled boxes, `Image` for each placed image, and table grids at their measured column widths and row heights | Reproducing an **existing layout** as faithfully as possible |
```

Add a short subsection after that table:

```markdown
### What `absolute` mode reads

Fidelity comes from docpack sidecars, so a **v4 docpack gives the best
result**. Page size and orientation come from the manifest; text position
from `pages/NNNN.lines.json`; rules and filled boxes from
`pages/NNNN.graphics.json`; image placement from `pages/NNNN.images.json`;
table column widths, row heights, per-cell fonts and per-cell borders from
`tables/<id>.bbox.json`.

Where a sidecar is missing the generator degrades and says so on the
receipt rather than failing:

| Warning | Meaning |
| --- | --- |
| `page N: no line geometry; emitted block-level` | An OCR'd page, or a pre-v4 docpack. Text is placed per block, split on newlines. Re-ingest for per-line placement. |
| `page N: no recorded page size; assumed A4 portrait` | A hand-built docpack. Coordinates land on A4. |
| `table <id>: no cell geometry; emitted with uniform widths` | Pre-v2 table data. Columns are evenly divided. |
| `page N: image <name> has no recorded placement; skipped` | Ingest captured the bytes but no rectangle. |
| `<family> -> helvetica (core-font fallback)` | Outside the five core fonts. |

When any image is emitted, `codegen` also copies the docpack's `images/`
directory next to the generated `.php`, because the `Image()` calls it
writes are `__DIR__`-relative. Both are listed in the receipt's `out`.
```

- [ ] **Step 4: Note the mode difference in the library references**

In `references/fpdf.md` and `references/tcpdf.md`, state that the
constructor's page size is `'A4'` in flow mode and the recorded
`array(width, height)` in absolute mode, and that absolute mode sets
`SetMargins(0, 0, 0)` with `SetAutoPageBreak(false)` because its
coordinates are already page-absolute.

- [ ] **Step 5: Run the skill validator**

Run: `python -m pytest tests/test_skills.py -v`
Expected: PASS

- [ ] **Step 6: Verify every documented warning string actually exists**

Run:
```bash
for s in "no line geometry; emitted block-level" \
         "no recorded page size; assumed A4 portrait" \
         "no cell geometry; emitted with uniform widths" \
         "has no recorded placement; skipped" \
         "(core-font fallback)"; do
  grep -rqF "$s" src/dockit/codegen/ && echo "ok: $s" || echo "MISSING: $s"
done
```
Expected: five `ok:` lines. A `MISSING:` line means the doc and the code disagree — fix the doc, not the grep.

- [ ] **Step 7: Commit**

```bash
git add ~/.claude/skills/pdf-codegen/
git commit -m "docs: update pdf-codegen skill for absolute-mode fidelity

The skill documented a silent font fallback and an absolute mode that
emitted only text at a hardcoded A4. Both changed: it now records what
each sidecar contributes, the five warnings the receipt can carry, and
the images/ copy the generated Image() calls depend on."
```

---

## Final verification

- [ ] **Full suite**

Run: `python -m pytest -q`
Expected: green

- [ ] **Success criterion 1-4 against the real reference docpack**

Run:
```bash
python -m dockit codegen ijazah1 --target fpdf --mode absolute -o /tmp/ij.php
grep -c "\$pdf->Cell(" /tmp/ij.php
grep -F "array(935.52, 609.6)" /tmp/ij.php
grep -F "core-font fallback" -r /tmp/ij.php || true
php -l /tmp/ij.php
```
Expected: the constructor line contains `'L', 'pt', array(935.52, 609.6)`; the receipt printed by the command carries a `Garamond -> helvetica (core-font fallback)` warning; `php -l` reports no syntax errors.

- [ ] **Success criterion 2 — no newline reaches a `Cell`**

Run: `grep -n '\$pdf->Cell(' /tmp/ij.php | grep '\\n' || echo "clean"`
Expected: `clean`

- [ ] **Success criterion 5 — flow output unchanged**

Run:
Diff the finished tree's flow output against the baseline captured in
Task 0:

```bash
python -m dockit codegen "$(pwd)/ijazah1" --target fpdf --mode flow \
  -o /tmp/flow_after_fpdf.php
python -m dockit codegen "$(pwd)/ijazah1" --target tcpdf --mode flow \
  -o /tmp/flow_after_tcpdf.php
diff /tmp/flow_before_fpdf.php /tmp/flow_after_fpdf.php \
  && diff /tmp/flow_before_tcpdf.php /tmp/flow_after_tcpdf.php \
  && echo "flow output identical"
```

Expected: `flow output identical`. If it differs, the diff is the bug —
flow mode is frozen. Pass the same absolute docpack path in both runs;
the generated header line embeds the docpack's recorded source.

- [ ] **Success criterion 7 — filtered verify pairing**

Run: `python -m dockit codegen ijazah1 --target fpdf --mode absolute --pages 2 -o /tmp/p2.php --verify`
Expected: the receipt's `verify` reports `{"ran": false, ...}` with the "TCPDF/FPDF not found" warning (no library is installed), and no traceback.

- [ ] **Success criterion 6 — a degraded pack still generates**

Run:
```bash
python -m dockit ingest ijazah1.docx -o /tmp/dp_ocr 2>/dev/null || \
  echo "skip: needs a scanned source"
```
Expected: covered by `tests/test_codegen_ops.py::test_run_ops_splits_a_multi_line_block_when_there_is_no_line_sidecar` and `::test_build_ir_reports_a_page_with_no_recorded_size`; the manual run is optional.

---

## Self-Review

**Spec coverage** — every spec section maps to a task:

| Spec section | Task |
| --- | --- |
| §5 Geometry and page setup | 1 (primitives), 7 (constructor, margins, `AddPage` sizing) |
| §6 Text ops, both paths | 3 |
| §7 Rules, boxes, images | 4 (ops), 7 (emission), 8 (`images/` copy) |
| §8 Tables | 5 |
| §9 Fonts and warnings | 2 (mapping), 6 (aggregation), 8 (receipt) |
| §10 Verify | 8 |
| §11 Error handling | Global Constraints; asserted in Task 6 step 1 (`BAD_INPUT` retained) |
| §12 Testing strategy | Tasks 1-8 step 1, plus Task 9 step 6 |
| §13 Success criteria | Final verification |
| §14 Files in scope | File Structure, plus the `emit.py` addition flagged in Global Constraints |
| §15 Non-goals | Nothing in any task touches template mode, `AddFont`, or flow-mode alignment |

**Two deviations from the spec, both deliberate and both flagged above:**

1. `emit.py` is a third new module the spec did not list. Reason in Global Constraints: without it the five new op kinds are written twice.
2. The spec put font tests in a file it did not name; they live in `tests/test_codegen_ops.py` (Task 2) to keep to the two new test files §14 lists.

**Type consistency** — checked across tasks: `map_font` returns a 3-tuple everywhere it is called (`ops._line_runs`, `ops._block_runs`, `ops._measured_table`, `common._flow_ops`); `geometry.to_rect` returns `(x, y, w, h)` and every caller unpacks four values in that order; `run_ops`/`graphic_ops`/`image_ops`/`table_ops` all return `(ops, warnings)`, which is what `common._absolute_ops` relies on; `table_ops` takes `rules` as its third positional argument in both its definition (Task 5) and its call site (Task 6); `emit.php_string` is the one definition, re-exported from `tcpdf` for `fpdf.py` and the existing tests.
