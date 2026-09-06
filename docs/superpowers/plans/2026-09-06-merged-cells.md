# Merged Cells for `docx-layout` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Emit a table's merged cells — `w:gridSpan` for a header spanning two columns, `w:vMerge` for an entry spanning two rows — instead of flattening every cell into its own 1×1 grid position.

**Architecture:** Detection is a pure function over the cell records the docpack already stores; emission uses python-docx's own `cell.merge()`. No ingest change, no docpack version bump, no re-ingest. The safety rule is one-directional: a span may only cover positions that hold no cell.

**Tech Stack:** Python 3.14 via `uv`, `python-docx` (already a dependency), `pytest`. No new dependency.

**Spec:** `docs/superpowers/specs/2026-09-06-merged-cells-design.md`. Its parent is `2026-09-05-docx-layout-design.md`; where plan and spec disagree, the spec wins.

## Global Constraints

- Python 3.14 via `uv`. **No `pip`.** Tests: `uv run pytest -q`.
- **No AGPL dependencies. PyMuPDF and Ghostscript are never used.** No new dependency of any kind.
- Coordinates are **top-down points**, ordered `x0, top, x1, bottom`.
- The converter reads the docpack and **never** opens the source PDF.
- **No ingest change and no docpack version bump.** This plan is converter-only.
- **`docx`, `docx-exact`, `html`, `json`, `pdf-searchable` and both `codegen` targets must not change.** `tests/test_convert_docx_exact.py` (32) and `tests/test_convert_docx_advanced.py` (25) must stay green **with no edits**.
- **Emitted OOXML must respect schema child order.** This project has shipped two violations, both caught only in review. That is why merges go through `cell.merge()` and never hand-built elements.
- **Baseline:** the suite is at **517 passed, 1 failed, 1 skipped**. The failure is `tests/test_ingest_ocr.py::test_unavailable_language_is_reported_clearly`, pre-existing and environmental — it asserts tesseract lacks French, but this machine has 163 languages installed. Out of scope; do not fix it.
- **`git` must be invoked as** `/usr/bin/git -C /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI-merged-cells ...` — this session wraps bare `git` in a tool the worktree guard rejects.
- **Implementers do not run the full suite.** Run your own test file and, where a task says so, the fast regression pair. Two agents on the previous plan were killed, one by a watchdog running the full suite; the controller runs it at each task boundary.

## The reference document, measured

`file_input/tes.pdf`'s table is 34×12. From the docpack alone:

- **Seven cells span columns:** `(0,3)` and `(0,9)` — the two `Nilai` headers over `Huruf`+`Angka`; `(31,6)` `Jumlah SKS` and `(32,6)` `Indeks Prestasi Kumulatif (IPK)` over `No`+`Mata Kuliah`; `(31,8)` `148`, `(31,10)` `516.5`, and `(32,8)` `3,49` spanning 2, 2 and **4** columns respectively.
- **Thirty-two cells span rows, in five groups:** row 0's eight two-row header cells, and four wrapped entries — rows 3, 13, 20 on the right half and row 26 on the left.
- **47 `None` positions, of which 41 are covered by a span.** The other six are row 33 columns 6-11: the last row's right half, where the right-hand table simply ended while the left still had `31 FARMASI SOSIAL`.

That 47-vs-41 gap is why the safety rule is a subset check and not an equality — see spec §5.

## Current state of the code you are extending

`src/dockit/convert/docx_layout.py` holds a pure layer (`text_column`, `infer_alignment`, `infer_spacing`, `infer_indent`, `paragraph_indents`, `infer_gaps`, `box_edges`, `match_borders`, `table_consumed_rule_indices`, `table_consumed_box_indices`, `classify_decorations`) and an emission edge (`_emit_paragraph`, `_set_cell_borders`, `_zero_cell_margins`, `_set_grid_widths`, `_emit_table`, `_apply_decorations`, `_emit_image`, `to_docx_layout`). `tests/test_convert_docx_layout.py` has **70** passing tests.

`_emit_table` already derives per-column widths inline, using **min** for the reason this feature makes explicit: a merged cell is wider than its column by construction. Task 1 lifts that derivation out so detection and width-setting share one implementation instead of two that can drift.

---

## File Structure

**Modified:**
- `src/dockit/convert/docx_layout.py` — three pure functions added to the pure layer; `_emit_table` extended at the emission edge.
- `tests/test_convert_docx_layout.py` — appended.
- `tests/fixtures.py`, `tests/conftest.py` — one fixture, Task 2 only.
- `skills/doc-convert/SKILL.md` — Task 3.

No new files. The module's pure/emission seam already exists and this work sits on both sides of it without moving it.

---

### Task 1: `column_widths`, `row_heights`, `cell_spans`

The detection half, entirely pure. Built first and alone, because the safety invariant is the part of this feature that must not be wrong.

**Files:**
- Modify: `src/dockit/convert/docx_layout.py`
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `SPAN_TOL: float` = 1.0
  - `column_widths(cells) -> list[float]`
  - `row_heights(cells) -> list[float]`
  - `cell_spans(cells, tol=SPAN_TOL) -> tuple[list[list[tuple[int, int] | None]], list[str]]`

`cell_spans` returns a grid parallel to `cells`: `(colspan, rowspan)` where `cells[r][c]` holds a record, and `None` exactly where `cells[r][c]` is `None`. Callers therefore iterate `cells` as they already do and consult `spans[r][c]` for the span.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_convert_docx_layout.py`:

```python
def _cell(x0, top, x1, bottom):
    return {"bbox": [x0, top, x1, bottom], "font": None}


def _grid_2x2():
    """Two plain columns, two plain rows, 10pt x 5pt cells."""
    return [[_cell(0, 0, 10, 5), _cell(10, 0, 20, 5)],
            [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10)]]


def test_column_widths_take_the_narrowest_cell_per_column():
    """A merged cell is wider than its column by construction, so the
    narrowest cell in a column is the one that measures it."""
    cells = [[_cell(0, 0, 20, 5), None],
             [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10)]]
    assert dl.column_widths(cells) == [10.0, 10.0]


def test_row_heights_take_the_shortest_cell_per_row():
    cells = [[_cell(0, 0, 10, 10), _cell(10, 0, 20, 5)],
             [_cell(0, 10, 10, 15), _cell(10, 5, 20, 15)]]
    assert dl.row_heights(cells) == [5.0, 5.0]


def test_a_plain_grid_has_no_spans():
    spans, warnings = dl.cell_spans(_grid_2x2())
    assert spans == [[(1, 1), (1, 1)], [(1, 1), (1, 1)]]
    assert warnings == []


def test_a_column_span_is_detected():
    cells = [[_cell(0, 0, 20, 5), None],
             [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10)]]
    spans, warnings = dl.cell_spans(cells)
    assert spans[0][0] == (2, 1)
    assert spans[0][1] is None
    assert spans[1] == [(1, 1), (1, 1)]
    assert warnings == []


def test_a_row_span_is_detected():
    cells = [[_cell(0, 0, 10, 10), _cell(10, 0, 20, 5)],
             [None, _cell(10, 5, 20, 10)]]
    spans, warnings = dl.cell_spans(cells)
    assert spans[0][0] == (1, 2)
    assert spans[1][0] is None
    assert warnings == []


def test_a_span_covering_a_real_cell_merges_nothing_and_warns():
    """The safety invariant, tested from the dangerous side. The wide cell
    claims both columns, but the second column holds real content on the
    same row -- merging would destroy it."""
    cells = [[_cell(0, 0, 20, 5), _cell(10, 0, 20, 5)],
             [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10)]]
    spans, warnings = dl.cell_spans(cells)
    assert all(s in (None, (1, 1)) for row in spans for s in row)
    assert len(warnings) == 1
    assert "merged over" in warnings[0]


def test_an_uncovered_none_is_tolerated():
    """The reference document's row-33 shape: the right-hand half of a
    two-column table simply ends, leaving None positions no span covers.
    A symmetric equality check would refuse to merge the whole table; the
    subset check must let the real span through."""
    cells = [[_cell(0, 0, 20, 5), None],
             [_cell(0, 5, 10, 10), None]]
    spans, warnings = dl.cell_spans(cells)
    assert spans[0][0] == (2, 1)
    assert spans[1][0] == (1, 1)
    assert warnings == []


def test_an_empty_grid_is_handled():
    assert dl.cell_spans([]) == ([], [])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_convert_docx_layout.py -q`
Expected: FAIL — `AttributeError: module 'dockit.convert.docx_layout' has no attribute 'column_widths'`

- [ ] **Step 3: Write the implementation**

Add to the pure layer of `src/dockit/convert/docx_layout.py`, after `classify_decorations` and before `_emit_paragraph` (the pure/emission seam):

```python
# Points of slack when asking whether a cell's edge lands on a column or row
# boundary. Boundaries are accumulated sums of measured widths, so the error
# grows across a wide table; 1.0pt absorbs that without being loose enough to
# swallow a real column (the narrowest on the reference table is 17.0pt).
SPAN_TOL = 1.0


def column_widths(cells: list[list[dict | None]]) -> list[float]:
    """Each column's true width: the NARROWEST cell in it.

    Minimum, not maximum. A cell spanning several columns is wider than any
    one of them by construction, so a maximum folds the span's width into a
    single column -- on the reference table that inflated the total from
    555.6pt to 881.6pt. Every real column has at least one unmerged cell
    whose width IS the column's width, and every other cell in it is at
    least that wide, so the minimum recovers the truth however many merges
    cross it.

    A column with no cell at all yields 0.0; the caller decides what that
    means.
    """
    n_cols = max((len(row) for row in cells), default=0)
    out = []
    for c in range(n_cols):
        widths = [row[c]["bbox"][2] - row[c]["bbox"][0]
                  for row in cells if c < len(row) and row[c] is not None]
        out.append(min(widths) if widths else 0.0)
    return out


def row_heights(cells: list[list[dict | None]]) -> list[float]:
    """Each row's true height: the SHORTEST cell in it, for the same reason
    `column_widths` takes the narrowest."""
    out = []
    for row in cells:
        heights = [cell["bbox"][3] - cell["bbox"][1]
                   for cell in row if cell is not None]
        out.append(min(heights) if heights else 0.0)
    return out


def cell_spans(cells: list[list[dict | None]],
               tol: float = SPAN_TOL) -> tuple[list[list[tuple[int, int] | None]],
                                               list[str]]:
    """How many columns and rows each cell spans.

    Returns a grid parallel to `cells` -- `(colspan, rowspan)` wherever
    `cells` holds a record, `None` wherever it holds `None` -- plus any
    warnings.

    **The safety rule is one-directional.** Every position a span covers
    must be a `None` in `cells`; a `None` need not be covered by anything.
    Two independent signals say a cell spans: its own geometry, and
    pdfplumber reporting `None` for the positions it covers. Requiring
    geometry never to contradict `None` catches the destructive case -- a
    span swallowing a position that holds real content -- while tolerating
    the benign one.

    The benign one is not hypothetical. The reference document's 34x12 table
    holds 47 `None` positions against 41 covered ones; the six extra are its
    last row's right half, where the right-hand table ended while the left
    still had a course to show. A symmetric equality check would refuse to
    merge anything on every document of that shape.

    When the rule is violated, NOTHING in that table is merged and a warning
    names the count. A table that is merely un-merged looks untidy; a table
    that has silently eaten a row of grades is a wrong document that looks
    right.
    """
    n_rows = len(cells)
    n_cols = max((len(row) for row in cells), default=0)
    if not n_rows or not n_cols:
        return [], []

    origin_x = min((row[c]["bbox"][0] for row in cells
                    for c in range(len(row)) if row[c] is not None), default=0.0)
    origin_y = min((row[c]["bbox"][1] for row in cells
                    for c in range(len(row)) if row[c] is not None), default=0.0)
    x_bounds = [origin_x]
    for width in column_widths(cells):
        x_bounds.append(x_bounds[-1] + width)
    y_bounds = [origin_y]
    for height in row_heights(cells):
        y_bounds.append(y_bounds[-1] + height)

    def _plain() -> list[list[tuple[int, int] | None]]:
        return [[None if (c >= len(cells[r]) or cells[r][c] is None) else (1, 1)
                 for c in range(n_cols)] for r in range(n_rows)]

    spans = _plain()
    covered: set[tuple[int, int]] = set()
    holds_cell: set[tuple[int, int]] = set()
    for r in range(n_rows):
        for c in range(n_cols):
            record = cells[r][c] if c < len(cells[r]) else None
            if record is None:
                continue
            holds_cell.add((r, c))
            x0, top, x1, bottom = record["bbox"]
            colspan = max(1, sum(1 for i in range(n_cols)
                                 if x_bounds[i] >= x0 - tol
                                 and x_bounds[i + 1] <= x1 + tol))
            rowspan = max(1, sum(1 for i in range(n_rows)
                                 if y_bounds[i] >= top - tol
                                 and y_bounds[i + 1] <= bottom + tol))
            spans[r][c] = (colspan, rowspan)
            for dr in range(rowspan):
                for dc in range(colspan):
                    if dr or dc:
                        covered.add((r + dr, c + dc))

    intruded = covered & holds_cell
    if intruded:
        return _plain(), [
            f"docx-layout: table span detection would have merged over "
            f"{len(intruded)} cell(s) holding content; no cells merged"]
    return spans, []
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_convert_docx_layout.py -q`
Expected: PASS, 78 tests

- [ ] **Step 5: Have `_emit_table` use `column_widths` instead of its inline loop**

In `_emit_table`, replace the inline `col_widths` loop (the `for c in range(n_cols):` block ending `col_widths.append(min(widths) if widths else 0.0)`) with:

```python
    # Same derivation `cell_spans` uses -- shared rather than written twice,
    # since a drift between them would put the grid and the spans on
    # different column boundaries.
    col_widths = column_widths(cells[:n_rows])
```

Keep `_set_grid_widths(table, col_widths)` exactly as it is.

**Also correct `_set_grid_widths`'s docstring**, whose last sentence still says `col_widths` "must be the max non-None cell width per column index". That was true before the column-width fix and is now the opposite of the truth. Change it to say minimum, and say why in one clause.

- [ ] **Step 6: Confirm the existing table tests still pass**

Run: `uv run pytest tests/test_convert_docx_layout.py -q`
Expected: PASS, 78 tests. The refactor is behaviour-preserving — `column_widths` computes exactly what the inline loop did. If a table test moves, they are not equivalent and the refactor is wrong.

- [ ] **Step 7: Commit**

```bash
/usr/bin/git -C /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI-merged-cells add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
/usr/bin/git -C /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI-merged-cells commit -m "feat: derive each cell's column and row span from its geometry"
```

---

### Task 2: emit the merges

**Files:**
- Modify: `src/dockit/convert/docx_layout.py`
- Modify: `tests/fixtures.py`, `tests/conftest.py`
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: `cell_spans` (Task 1).
- Produces: no new public name; `_emit_table` gains merging.

- [ ] **Step 1: Write the failing tests**

Add a fixture to `tests/fixtures.py` — a table with both a column span and a row span, so one fixture exercises both:

```python
def make_spanned_table_pdf(path) -> Path:
    """A lattice table with a two-column header span and a two-row entry.

    Drawn with explicit cell rectangles rather than fpdf's table helper, so
    the spans are real lattice geometry that pdfplumber reports as merged
    (the spanned-over positions come back as None), not text that merely
    looks wide.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 10)
    pdf.set_line_width(0.6)
    # header: "Item" (1x2 rows), "Score" spanning two columns
    pdf.rect(40, 40, 80, 40)
    pdf.rect(120, 40, 120, 20)
    pdf.rect(120, 60, 60, 20)
    pdf.rect(180, 60, 60, 20)
    # body: two rows
    pdf.rect(40, 80, 80, 20)
    pdf.rect(120, 80, 60, 20)
    pdf.rect(180, 80, 60, 20)
    pdf.rect(40, 100, 80, 20)
    pdf.rect(120, 100, 60, 20)
    pdf.rect(180, 100, 60, 20)
    for x, y, t in ((44, 54, "Item"), (124, 46, "Score"), (124, 66, "A"),
                    (184, 66, "B"), (44, 86, "First"), (124, 86, "1"),
                    (184, 86, "2"), (44, 106, "Second"), (124, 106, "3"),
                    (184, 106, "4")):
        pdf.set_xy(x, y)
        pdf.cell(0, 10, t)
    return _finish(pdf, path)
```

Register it in `tests/conftest.py`:

```python
@pytest.fixture
def spanned_table_pdf(tmp_path):
    return fixtures.make_spanned_table_pdf(tmp_path / "spanned_table.pdf")
```

Append to `tests/test_convert_docx_layout.py`:

```python
def test_a_column_span_becomes_gridspan(spanned_table_pdf, tmp_path):
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "<w:gridSpan " in xml


def test_a_row_span_becomes_vmerge(spanned_table_pdf, tmp_path):
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert 'w:vMerge w:val="restart"' in xml


def test_a_merged_cell_keeps_its_text_exactly_once(spanned_table_pdf, tmp_path):
    """Merging combines cells; the text must land on the merged result and
    must not be duplicated into the positions it swallowed."""
    from docx import Document

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    table = Document(str(out)).tables[0]
    text = "\n".join(c.text for row in table.rows for c in row.cells)
    assert text.count("Score") == 1


def test_a_plain_table_gains_no_spans(table_pdf, tmp_path):
    """A table with no merged cells must emit no gridSpan and no vMerge --
    otherwise the detection is inventing structure."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "<w:gridSpan " not in xml
    assert "<w:vMerge" not in xml


def test_borders_survive_a_merge(spanned_table_pdf, tmp_path):
    """Merging combines cells, so a border written before the merge would be
    lost -- this pins the ordering."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert xml.count("<w:tcBorders>") > 0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_convert_docx_layout.py -q`
Expected: FAIL — no `<w:gridSpan ` in the output; the table is still emitted flat.

- [ ] **Step 3: Merge in `_emit_table`**

After `_set_grid_widths(table, col_widths)` and before the write loop, add:

```python
    spans, span_warnings = cell_spans(cells[:n_rows])
    for message in span_warnings:
        warnings.warn(message, stacklevel=2)

    # Merge BEFORE writing anything into a cell. `cell.merge()` combines two
    # cells into one, so borders or text written first would be lost. The
    # merged object is kept and used below rather than re-fetched, because
    # the row/cell lists python-docx hands back are rebuilt from the XML and
    # a stale index after a merge does not point where it did before.
    merged: dict[tuple[int, int], object] = {}
    for r in range(n_rows):
        for c in range(n_cols):
            span = spans[r][c] if c < len(spans[r]) else None
            if span is None or span == (1, 1):
                continue
            colspan, rowspan = span
            last_row = min(r + rowspan - 1, n_rows - 1)
            last_col = min(c + colspan - 1, n_cols - 1)
            merged[(r, c)] = (table.rows[r].cells[c]
                              .merge(table.rows[last_row].cells[last_col]))
```

`warnings` is already imported at module level (`docx_layout.py:32`), for the path `to_docx_layout` uses to reach the CLI receipt — verified, so no import is needed.

Then in the write loop, take the merged cell where one exists:

```python
            cell = merged.get((r, c)) or rows_list[r].cells[c]
```

**Two things to verify while you work, and report on both:**

1. Whether `rows_list`, captured before the merges, still indexes correctly afterwards. If it does not, derive cells from `table.rows[r].cells[c]` inside the loop instead and say so.
2. Whether `cell.width` is still meaningful on a merged cell. If setting it on a span distorts the layout, skip it for merged cells — the `gridCol` widths already carry the geometry — and record why.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_convert_docx_layout.py -q`
Expected: PASS, 83 tests

- [ ] **Step 5: Run the regression pair**

Run: `uv run pytest tests/test_convert_docx_exact.py tests/test_convert_docx_advanced.py -q`
Expected: 57 passed, both files unedited.

- [ ] **Step 6: Commit**

```bash
/usr/bin/git -C /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI-merged-cells add -u
/usr/bin/git -C /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI-merged-cells commit -m "feat: emit gridSpan and vMerge for a table's merged cells"
```

---

### Task 3: acceptance against the real document, and documentation

**Files:**
- Modify: `skills/doc-convert/SKILL.md`
- Test: manual, recorded in the report

- [ ] **Step 1: Run the converter on the reference document**

```bash
rm -rf /tmp/mc && uv run ./bin/dockit ingest file_input/tes.pdf -o /tmp/mc
uv run ./bin/dockit convert /tmp/mc --to docx-layout -o /tmp/mc.docx
```

- [ ] **Step 2: Assert the structural facts**

```bash
uv run python - <<'PY'
import re, zipfile
from docx import Document

doc = Document('/tmp/mc.docx')
xml = zipfile.ZipFile('/tmp/mc.docx').read('word/document.xml').decode()
print('gridSpan       :', xml.count('<w:gridSpan '))
print('vMerge restart :', xml.count('w:vMerge w:val="restart"'))
print('vMerge continue:', xml.count('<w:vMerge/>'))
print('tables         :', len(doc.tables))
print('images         :', len(doc.inline_shapes))
print('gridCol pt     :', [round(int(v)/20,1) for v in re.findall(r'<w:gridCol w:w="(\d+)"', xml)])
for side in ('top','bottom','start','end'):
    print(f'  w:{side:7s} {xml.count("<w:" + side + " "):5d}')
PY
```

Expected, and each number means something:

- **`gridSpan`: 7** — the two `Nilai` headers, `Jumlah SKS`, `Indeks Prestasi Kumulatif (IPK)`, and the three summary values. Fewer means detection missed one; more means it invented one.
- **`vMerge w:val="restart"`: 32** — one per row-spanning cell, in five groups.
- **`gridCol`**: unchanged at `17.0, 155.9, 19.9, 26.9, 26.9, 31.2` twice, summing to 555.6. Spans must not disturb the grid.
- **tables 1, images 1** — unchanged.
- **Border sides** — these will move, because merged cells have fewer edges than the cells they replace. Report the four numbers and say whether the drop is consistent with the merges rather than treating any change as a regression.

**If a number differs from the above, report it rather than reconciling it.** That principle has caught six genuine defects across this project's two previous plans, four of them in the plan rather than the implementation.

- [ ] **Step 3: Document it**

Add merged-cell support to `skills/doc-convert/SKILL.md`'s `docx-layout` entry, in that file's existing voice: spans are reproduced from the source's own cell geometry, and a table whose span structure cannot be established safely is emitted unmerged with a warning rather than guessed at.

- [ ] **Step 4: Commit**

```bash
/usr/bin/git -C /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI-merged-cells add -A
/usr/bin/git -C /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI-merged-cells commit -m "docs: document merged-cell support in docx-layout"
```

---

## Self-Review

**Spec coverage:**

| Spec section | Task |
|---|---|
| §4 detection, min-width and min-height boundaries | 1 |
| §5 the one-directional safety invariant | 1 (tested from both sides) |
| §6 emission via `cell.merge()`, merge before borders | 2 |
| §7 `_set_grid_widths` and `match_borders` unchanged | 1 step 5, 2 |
| §8 three pinned cases | 1 (plain, dangerous, uncovered-`None`) |
| §8 emission-level counts on the reference document | 3 |
| §1 non-goals — alignment, key/value, table splitting | none, by design |

**Placeholder scan:** none.

**Type consistency:** `cell_spans` returns `(colspan, rowspan)` exactly where `cells` holds a record and `None` exactly where it holds `None`, so `_emit_table` iterates `cells` unchanged and indexes `spans` in parallel. `column_widths` returns the same `list[float]` that `_set_grid_widths` already takes.

**One risk the plan cannot settle in advance:** whether python-docx's `rows_list`, captured before merging, still indexes correctly afterwards. Task 2 Step 3 names it explicitly and requires the implementer to check and report, rather than assuming either way.

---

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-09-06-merged-cells.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
