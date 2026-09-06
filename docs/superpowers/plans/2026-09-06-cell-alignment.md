# Per-Cell Text Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Place a table cell's text where the source places it — centred, left, right, and top/middle/bottom — instead of dropping every cell's text at the top left of its box.

**Architecture:** Ingest gains a per-cell text extent (`lines`) measured from characters, bumping the docpack to v3. The converter gains two pure functions that compare that extent against the cell's own rectangle, and an emission edge that writes the result through python-docx's own alignment APIs.

**Tech Stack:** Python, pdfplumber (MIT), python-docx. No new dependency.

**Spec:** `docs/superpowers/specs/2026-09-06-cell-alignment-design.md`

## Global Constraints

- **No AGPL dependencies. PyMuPDF and Ghostscript are never used.** (`AGENTS.md`)
- No new dependency of any kind in this plan.
- `docx`, `docx-exact`, `html`, `json`, `pdf-searchable` and both `codegen` targets must be unchanged, and their tests must stay green **with no edits to those test files**.
- OOXML child elements must appear in their schema-mandated order. This project has shipped out-of-order children twice; both times it reached review. Prefer python-docx's own APIs over hand-built elements wherever one exists.
- Every stage after ingest reads a docpack and nothing else. The source PDF is never reopened after ingest.
- `DOCPACK_VERSION` becomes **3**. `docx-layout` rejects anything older with a repairable `BAD_INPUT` naming re-ingestion.
- Horizontal tolerance is **1.0 pt**. Vertical tolerance is **0.25 × the cell's font size**. The ambiguous vertical answer is **"top"**.
- Whitespace-only characters are excluded from a cell's text extent.
- This worktree holds the user's untracked personal documents and real student transcripts, in a repo with a GitHub remote. **Stage files by name; never `git add -A`.** Never delete, move, or modify an untracked file.
- Write any ingest/convert output under `/tmp/` and delete it when done — it contains real student data.
- Invoke git as `/usr/bin/git -C <worktree> ...`; a shell hook rewrites bare `git` into a form the worktree guard rejects.
- Do **not** run the full test suite. A watchdog has killed agents mid-suite on this project. Run the targeted files each task names; the controller runs the full suite at each task boundary.

---

## File Structure

| File | Responsibility in this plan |
|---|---|
| `src/dockit/ingest/tables.py` | Measure each cell's text extent (`_cell_lines`) and put it on the cell record |
| `src/dockit/docpack.py` | `DOCPACK_VERSION` 2 → 3; let `require_version` name the reason it needs |
| `src/dockit/convert/docx_layout.py` | The two pure inference functions, and the emission edge in `_emit_table` |
| `tests/test_ingest_tables.py` | Unit tests for `_cell_lines`, and the record's new shape |
| `tests/test_convert_docx_layout.py` | Unit tests for the inference, and emission-level tests |
| `skills/doc-convert/SKILL.md` | The user-facing description of the new behaviour |

---

### Task 1: ingest measures each cell's text extent, and the docpack goes to v3

**Files:**
- Modify: `src/dockit/ingest/tables.py` (add `_cell_lines` and `_cell_record`; use them where `entry["cell_records"]` is built)
- Modify: `src/dockit/docpack.py:15` (`DOCPACK_VERSION`), `src/dockit/docpack.py:235` (`require_version`)
- Modify: `src/dockit/convert/docx_layout.py:1145` (`pack.require_version(2)` → `3`)
- Test: `tests/test_ingest_tables.py`

**Interfaces:**
- Produces: `_cell_lines(chars, bbox, font_size) -> list[list[float]]`, and a cell record shaped `{"bbox": [...], "font": {...} | None, "lines": [[x0, top, x1, bottom], ...]}`.
- Consumes: `_chars_in(chars, bbox)`, already in this module (added in `f58f2bd`), and `_font_of(words, chars, bbox)`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_ingest_tables.py`. The `_char` helper already exists in that file from `f58f2bd`; reuse it rather than redefining it.

```python
def test_cell_lines_group_characters_into_lines_by_font_size():
    """Two runs of glyphs a full line pitch apart are two lines; glyphs
    on one baseline are one. The band is half the font size -- 4.5pt at
    9pt -- against a real line pitch of 11pt or more, so the two cases
    are never confused."""
    from dockit.ingest.tables import _cell_lines

    top_line = [_char(c, 20.0 + i, 21.0 + i) for i, c in enumerate("AB")]
    lower = [dict(ch, top=25.0, bottom=34.0) for ch in top_line]
    lines = _cell_lines(top_line + lower, (10.0, 5.0, 60.0, 40.0), 9.0)

    assert len(lines) == 2
    assert lines[0] == [20.0, 10.0, 22.0, 19.0]
    assert lines[1] == [20.0, 25.0, 22.0, 34.0]


def test_cell_lines_exclude_whitespace_characters():
    """A trailing space would push the measured right edge outward and
    turn a centred cell into a left-aligned one. This is the likeliest
    way for cell alignment to fail quietly, so it is pinned here rather
    than left to the reader of the implementation."""
    from dockit.ingest.tables import _cell_lines

    glyphs = [_char(c, 20.0 + i, 21.0 + i) for i, c in enumerate("AB")]
    padded = glyphs + [_char(" ", 22.0, 30.0)]

    assert (_cell_lines(padded, (10.0, 5.0, 60.0, 40.0), 9.0)
            == _cell_lines(glyphs, (10.0, 5.0, 60.0, 40.0), 9.0))


def test_cell_lines_without_a_font_size_return_one_union_line():
    """An unmeasurable font size is not a reason to guess a line pitch.
    One union box is the conservative answer, and it still supports the
    horizontal question being asked of it."""
    from dockit.ingest.tables import _cell_lines

    glyphs = [_char("A", 20.0, 21.0)] + [
        dict(_char("B", 20.0, 21.0), top=25.0, bottom=34.0)]

    assert len(_cell_lines(glyphs, (10.0, 5.0, 60.0, 40.0), None)) == 1


def test_cell_lines_of_an_empty_region_are_empty():
    from dockit.ingest.tables import _cell_lines

    assert _cell_lines([], (10.0, 5.0, 60.0, 40.0), 9.0) == []


def test_each_table_cell_carries_its_own_text_extent(table_pdf, tmp_path):
    """The record gains `lines` beside `bbox` and `font`. Every cell
    holding text must report at least one line, and every line must sit
    inside the cell that owns it -- an extent wider than its own cell
    would make every margin comparison against it meaningless."""
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    cells = pack.table_cells(table_id)
    rows = pack.table_rows(table_id)

    present = [c for row in cells for c in row if c is not None]
    assert present
    assert all("lines" in c for c in present)

    for r, row in enumerate(cells):
        for c, rec in enumerate(row):
            if rec is None:
                continue
            x0, top, x1, bottom = rec["bbox"]
            for line in rec["lines"]:
                assert x0 - 0.01 <= line[0] and line[2] <= x1 + 0.01
                assert top - 0.01 <= line[1] and line[3] <= bottom + 0.01
            if (rows[r][c] or "").strip():
                assert rec["lines"], f"cell ({r},{c}) has text but no extent"


def test_the_docpack_version_is_three(table_pdf, tmp_path):
    from dockit.ingest import ingest

    assert ingest(table_pdf, tmp_path / "dp")["version"] == 3


def test_require_version_names_the_reason_it_was_given(table_pdf, tmp_path):
    """`require_version`'s message enumerates what the caller needs. A
    second caller wanting something else would otherwise inherit a
    message naming data it does not read."""
    import pytest

    from dockit.docpack import DocPack
    from dockit.errors import DockitError
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    with pytest.raises(DockitError) as caught:
        pack.require_version(99, reason="per-cell text extents")
    assert "per-cell text extents" in str(caught.value)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_ingest_tables.py -q -k "cell_lines or text_extent or version_is_three or names_the_reason"`
Expected: FAIL — `_cell_lines` does not exist, `lines` is not on the record, the version is 2, and `require_version` takes no `reason`.

- [ ] **Step 3: Add `_cell_lines` and `_cell_record` to `src/dockit/ingest/tables.py`**

Put both directly after `_font_of`.

```python
def _cell_lines(chars, bbox, font_size) -> list[list[float]]:
    """The bounding box of each line of text inside `bbox`, in reading
    order, or `[]` for a region with no glyphs.

    Measured from CHARACTERS, never words. A word is the wrong unit
    here for the same reason it was the wrong unit for a cell's font
    (see `_font_of`): pdfplumber merges two adjacent cell texts into one
    word wherever the source draws them with no gap, so a cell can hold
    text and own no word at all. Characters are also what extract_table
    assigns to cells, so text, font and extent all rest on one basis.

    Whitespace is excluded. A trailing space inside a cell would push
    the measured right edge outward and turn a centred cell into a
    left-aligned one -- the quietest way for the alignment inference
    downstream to be wrong.

    Two characters share a line when their vertical centres differ by
    less than HALF the font size: 4.5pt on the reference document's 9pt
    table, against a real line pitch of 11pt or more. Membership is
    tested against the group's FIRST member rather than its last, which
    bounds drift across a long line -- the same rule `graphics.merge_collinear`
    uses for its lanes. Without a measurable font size there is no
    pitch to reason from, so the whole cell is one line.
    """
    inside = [c for c in _chars_in(chars, bbox)
              if (c.get("text") or "").strip()]
    if not inside:
        return []
    inside.sort(key=lambda c: ((c["top"] + c["bottom"]) / 2, c["x0"]))
    band = (float(font_size) / 2.0) if font_size else None
    groups = [[inside[0]]]
    for char in inside[1:]:
        centre = (char["top"] + char["bottom"]) / 2
        first = (groups[-1][0]["top"] + groups[-1][0]["bottom"]) / 2
        if band is not None and abs(centre - first) >= band:
            groups.append([char])
        else:
            groups[-1].append(char)
    return [[round(min(c["x0"] for c in g), 2),
             round(min(c["top"] for c in g), 2),
             round(max(c["x1"] for c in g), 2),
             round(max(c["bottom"] for c in g), 2)]
            for g in groups]


def _cell_record(words, chars, bbox) -> dict:
    """One cell's geometry, face and text extent.

    The font is measured first because the line-grouping band is
    derived from its size -- the two are not independent, and computing
    them in one place keeps them from drifting onto different sizes.
    """
    font = _font_of(_words_in(words, bbox), chars, bbox)
    return {
        "bbox": [round(float(v), 2) for v in bbox],
        "font": font,
        "lines": _cell_lines(chars, bbox, (font or {}).get("size")),
    }
```

- [ ] **Step 4: Use `_cell_record` where the records are built**

In `extract_tables`, replace the `entry["cell_records"] = [...]` comprehension body. Keep the long comment above it — it explains why per-cell data exists at all — and add one sentence recording that the extent now rides along with the font.

```python
                    entry["cell_records"] = [
                        [None if cell is None
                         else _cell_record(page_words, page_chars, cell)
                         for cell in row]
                        for row in cell_bbox]
```

- [ ] **Step 5: Bump the version and let `require_version` name its reason**

In `src/dockit/docpack.py`, set `DOCPACK_VERSION = 3`, and give `require_version` an optional `reason` whose default preserves today's message verbatim so no existing caller or test changes:

```python
    def require_version(self, minimum: int,
                        reason: str = "the per-line, graphics and image "
                                      "placement data") -> None:
```

and use it in the raise:

```python
            raise DockitError(
                "BAD_INPUT",
                f"this docpack is version {version}; version {minimum} or "
                f"later is needed for {reason} this conversion reads",
                hint="re-ingest the source PDF with this version of dockit")
```

- [ ] **Step 6: Make `docx-layout` demand v3**

At `src/dockit/convert/docx_layout.py:1145`, change `pack.require_version(2)` to:

```python
    pack.require_version(
        3, reason="the per-line, graphics, image placement and per-cell "
                  "text extent data")
```

- [ ] **Step 7: Run the tests**

Run: `uv run pytest tests/test_ingest_tables.py tests/test_convert_docx_layout.py -q`
Expected: PASS. Report the counts.

- [ ] **Step 8: Commit**

```bash
/usr/bin/git -C <worktree> add src/dockit/ingest/tables.py src/dockit/docpack.py src/dockit/convert/docx_layout.py tests/test_ingest_tables.py
/usr/bin/git -C <worktree> commit -m "feat: measure each table cell's text extent, and bump the docpack to v3"
```

---

### Task 2: the pure alignment inference

**Files:**
- Modify: `src/dockit/convert/docx_layout.py` (add two functions and two constants beside `ALIGN_TOL`)
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: cell records shaped `{"bbox": [...], "font": {...} | None, "lines": [[...], ...]}` from Task 1.
- Produces: `cell_alignment(lines, bbox, tol=CELL_ALIGN_TOL) -> "left" | "center" | "right"` and `cell_vertical(lines, bbox, font_size) -> "top" | "center" | "bottom"`, plus `CELL_ALIGN_TOL = 1.0` and `CELL_VALIGN_FRACTION = 0.25`.

- [ ] **Step 1: Write the failing tests**

```python
def _cell_box():
    return [100.0, 200.0, 200.0, 220.0]


def test_a_cell_whose_margins_agree_is_centred():
    assert dl.cell_alignment([[145.0, 205.0, 155.0, 215.0]],
                             _cell_box()) == "center"


def test_a_cell_hugging_its_left_edge_is_left_aligned():
    assert dl.cell_alignment([[102.0, 205.0, 150.0, 215.0]],
                             _cell_box()) == "left"


def test_a_single_line_cell_can_still_be_right_aligned():
    """The case `infer_alignment` deliberately refuses, and the reason
    this is a separate function rather than that one widened.

    A block's column is the page's text column, so one short line
    sitting anywhere in it is genuinely ambiguous and guessing "right"
    would be a guess. A cell's box is tight around its content, so both
    margins are measured and meaningful. The reference document settles
    that this is not hypothetical: its `516.5` summary cell is a single
    line with 40.8pt of space to its left and 2.8pt to its right.
    """
    assert dl.cell_alignment([[160.0, 205.0, 197.2, 215.0]],
                             _cell_box()) == "right"


def test_a_cell_with_no_text_extent_is_left_aligned():
    """No glyphs means no alignment to recover. Left is both today's
    rendering and the honest answer."""
    assert dl.cell_alignment([], _cell_box()) == "left"


def test_a_wrapped_cell_reads_from_its_widest_line():
    """Several left-aligned lines have a small left margin and a large
    right one between them, so a wrapped cell still reads left rather
    than being called centred by its union box."""
    lines = [[102.0, 202.0, 190.0, 209.0], [102.0, 211.0, 140.0, 218.0]]
    assert dl.cell_alignment(lines, _cell_box()) == "left"


def test_vertical_tolerance_scales_with_the_font():
    """A lattice cell's box comes from ruling positions that do not
    centre the text exactly, not from any per-glyph ink difference --
    pdfplumber derives a character's top/bottom from font metrics, so
    the measured within-line centre spread on the reference document is
    exactly 0.000. The reference document's `Nilai` header reads 2.4pt
    above against 1.3pt below on plainly centred text -- a fixed 1.0pt
    tolerance would call it bottom-aligned, while a quarter of its 9pt
    font (2.25pt) does not.
    """
    box = [100.0, 200.0, 200.0, 213.7]
    lines = [[140.0, 202.4, 160.0, 212.4]]
    assert dl.cell_vertical(lines, box, 9.0) == "center"
    assert dl.cell_vertical(lines, box, 1.0) == "bottom"


def test_text_in_the_upper_half_of_a_tall_cell_is_top_aligned():
    lines = [[140.0, 202.0, 160.0, 209.0]]
    assert dl.cell_vertical(lines, [100.0, 200.0, 200.0, 240.0], 9.0) == "top"


def test_vertical_alignment_defaults_to_top_when_unmeasurable():
    """No extent, or no font size to scale the tolerance by. Getting
    vertical alignment wrong is more visible than leaving it alone,
    because a mis-set vAlign moves one cell's text against its
    neighbours in the same row."""
    assert dl.cell_vertical([], _cell_box(), 9.0) == "top"
    assert dl.cell_vertical([[140.0, 205.0, 160.0, 215.0]],
                            _cell_box(), None) == "top"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_convert_docx_layout.py -q -k "cell_alignment or centred or left_aligned or right_aligned or wrapped_cell or vertical"`
Expected: FAIL with `AttributeError: module 'dockit.convert.docx_layout' has no attribute 'cell_alignment'`.

- [ ] **Step 3: Add the constants and the two functions**

Put the constants beside `ALIGN_TOL` near the top of the module, and the functions immediately after `infer_alignment` so the contrast between them is visible in one screen.

```python
# A cell's box is tight around its content, so its margins are small and
# a fixed tolerance is right. Measured on the reference document: centred
# cells agree to within 0.1pt while the one left-aligned column shows
# 2.8pt against 103.0pt. No plausible value in that gap behaves
# differently.
CELL_ALIGN_TOL = 1.0

# Vertical cannot use a fixed number. A lattice cell's box comes from
# ruling positions that do not centre the text exactly, and the reference
# table holds two font sizes -- a 9pt header (14 cells) over a 7pt body
# (347 cells) -- so a fixed point value would be tuned for one band and
# wrong for the other. A quarter of the font size is 2.25pt in the header
# and 1.75pt in the body, which absorbs the header's `Nilai` cell (2.4pt
# above against 1.3pt below, on plainly centred text) in both bands.
CELL_VALIGN_FRACTION = 0.25


def cell_alignment(lines: list[list[float]], bbox: list[float],
                   tol: float = CELL_ALIGN_TOL) -> str:
    """"left" | "center" | "right" for one cell's text.

    Deliberately NOT `infer_alignment` with different arguments.
    That function refuses to call a single line right-aligned, and it is
    right to: a block's column is the page's text column, and one short
    line sitting anywhere inside it is genuinely ambiguous. A cell is the
    opposite -- its box is tight around its content by construction, so
    both margins are small, measured and meaningful, and one line is
    enough. Giving `infer_alignment` a flag that reverses one of its own
    stated rules would leave its docstring true only half the time.

    No extent means no alignment to recover: "left", which is what the
    cell renders as today.
    """
    if not lines:
        return "left"
    left = min(line[0] for line in lines) - bbox[0]
    right = bbox[2] - max(line[2] for line in lines)
    if abs(left - right) <= tol:
        return "center"
    return "left" if left < right else "right"


def cell_vertical(lines: list[list[float]], bbox: list[float],
                  font_size: float | None) -> str:
    """"top" | "center" | "bottom" for one cell's text.

    The ambiguous answer is "top", not the nearer edge: a mis-set
    `w:vAlign` moves one cell's text against its neighbours in the same
    row, which is more visible than leaving it where it already sits.
    An unmeasurable font size is not an argument for guessing a
    tolerance in points, so it takes the same default.
    """
    if not lines or not font_size or font_size <= 0:
        return "top"
    above = min(line[1] for line in lines) - bbox[1]
    below = bbox[3] - max(line[3] for line in lines)
    if abs(above - below) <= float(font_size) * CELL_VALIGN_FRACTION:
        return "center"
    return "top" if above < below else "bottom"
```

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_convert_docx_layout.py -q`
Expected: PASS. Report the count.

- [ ] **Step 5: Commit**

```bash
/usr/bin/git -C <worktree> add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
/usr/bin/git -C <worktree> commit -m "feat: infer a table cell's horizontal and vertical text alignment"
```

---

### Task 3: emit the alignment

**Files:**
- Modify: `src/dockit/convert/docx_layout.py` (`_emit_table`'s write loop, around lines 949-972)
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: `cell_alignment`, `cell_vertical` from Task 2; the `lines` key from Task 1.
- Produces: no new public name.

- [ ] **Step 1: Write the failing tests**

`spanned_table_pdf` and `table_pdf` are existing fixtures in this file's conftest.

```python
def test_a_centred_cell_emits_a_centred_paragraph(table_pdf, tmp_path):
    """End to end: ingest a real PDF, convert it, and read the emitted
    XML. `w:jc` inside a table cell is the whole point of this feature,
    and no unit test on the pure layer can show it arrived."""
    import zipfile

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "<w:tbl>" in xml
    assert 'w:val="center"' in xml


def test_every_cell_gets_an_explicit_vertical_alignment(table_pdf, tmp_path):
    """`w:vAlign` is written for every cell holding a record, so a cell's
    vertical position is stated rather than inherited from whatever Word
    defaults to."""
    import re
    import zipfile

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    records = sum(1 for row in pack.table_cells(table_id)
                  for c in row if c is not None)
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert len(re.findall(r"<w:vAlign ", xml)) == records


def test_alignment_survives_a_merge(spanned_table_pdf, tmp_path):
    """A merged cell takes the alignment of the record that owns it. Its
    bbox is already the union of what it covers, so the margins compare
    against the right box -- this pins that no special case is needed,
    and that merging does not strip the alignment written to the cell."""
    import re
    import zipfile

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    spanned = [tc for tc in re.findall(r"<w:tc>.*?</w:tc>", xml, re.DOTALL)
               if "<w:gridSpan " in tc]
    assert spanned
    assert all("<w:vAlign " in tc for tc in spanned)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_convert_docx_layout.py -q -k "centred_cell_emits or explicit_vertical or survives_a_merge"`
Expected: FAIL — no `w:vAlign` is written at all today, so the count assertion reports 0 against the record count.

- [ ] **Step 3: Add the two enum maps beside the other emission helpers**

```python
# python-docx's own enums rather than hand-built `w:jc` / `w:vAlign`:
# this project has shipped OOXML children out of their schema-mandated
# order twice, and both times the library would have got it right.
_CELL_H_ALIGN = {"left": "LEFT", "center": "CENTER", "right": "RIGHT"}
_CELL_V_ALIGN = {"top": "TOP", "center": "CENTER", "bottom": "BOTTOM"}
```

- [ ] **Step 4: Write the alignment in `_emit_table`'s write loop**

Replace the twenty-line comment beginning "One idea considered here: infer cell text alignment from" — it records that this was unimplemented and why, and it is now implemented — with the code that does it. Put this immediately after `fmt.space_after = Pt(0)`:

```python
            from docx.enum.table import WD_ALIGN_VERTICAL
            from docx.enum.text import WD_ALIGN_PARAGRAPH

            lines = record.get("lines") or []
            size = (record.get("font") or {}).get("size")
            paragraph.alignment = getattr(
                WD_ALIGN_PARAGRAPH,
                _CELL_H_ALIGN[cell_alignment(lines, record["bbox"])])
            cell.vertical_alignment = getattr(
                WD_ALIGN_VERTICAL,
                _CELL_V_ALIGN[cell_vertical(lines, record["bbox"], size)])
```

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/test_convert_docx_layout.py -q` and `uv run pytest tests/test_convert_docx_exact.py tests/test_convert_docx_advanced.py -q`
Expected: PASS, and the regression pair unchanged and unedited. Report both counts.

- [ ] **Step 6: Commit**

```bash
/usr/bin/git -C <worktree> add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
/usr/bin/git -C <worktree> commit -m "feat: place a table cell's text where the source places it"
```

---

### Task 4: acceptance against the real document, and documentation

**Files:**
- Modify: `skills/doc-convert/SKILL.md`
- Test: manual, recorded in the report

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Convert the reference document**

```bash
rm -rf /tmp/ca && uv run ./bin/dockit ingest file_input/tes.pdf -o /tmp/ca
uv run ./bin/dockit convert /tmp/ca --to docx-layout -o /tmp/ca.docx
```

- [ ] **Step 2: Count what was emitted**

```bash
uv run python - <<'PY'
import re, zipfile
xml = zipfile.ZipFile('/tmp/ca.docx').read('word/document.xml').decode()
tcs = re.findall(r"<w:tc>.*?</w:tc>", xml, re.DOTALL)
def jc(tc):
    m = re.search(r'<w:jc w:val="(\w+)"', tc)
    return m.group(1) if m else "left"
def va(tc):
    m = re.search(r'<w:vAlign w:val="(\w+)"', tc)
    return m.group(1) if m else None
import collections
print('tc elements   :', len(tcs))
print('horizontal    :', collections.Counter(jc(t) for t in tcs))
print('vertical      :', collections.Counter(va(t) for t in tcs))
print('gridSpan      :', xml.count('<w:gridSpan '))
print('vMerge restart:', xml.count('w:vMerge w:val="restart"'))
print('vMerge cont   :', xml.count('<w:vMerge/>'))
for side in ('top','bottom','start','end'):
    print(f'  w:{side:7s}', xml.count(f'<w:{side} '))
PY
rm -rf /tmp/ca /tmp/ca.docx
```

**Expected**, and every number here was measured from the docpack before this plan was written, by applying the Task 2 rules to the reference table's 361 non-`None` cell records:

- **horizontal: 301 centre, 59 left, 1 right.** The 59 left are the two `Mata Kuliah` columns (31 + 26 rows of body text) plus the two summary labels `Jumlah SKS` and `Indeks Prestasi Kumulatif (IPK)`, which sit left inside their wide merged spans. The single right is `516.5`.
- **vertical: 341 centre, 20 top.** All 20 are in the four row-spanning groups (rows 3, 13, 20, 26), where a cell covering two rows holds its text in the upper one.
- **0 cells with no text extent**, and **6 multi-line cells**.
- **Unchanged from before this plan:** `gridSpan` 7, `vMerge restart` 32, `<w:vMerge/>` 32, border sides top 364 / bottom 396 / start 394 / end 394.

Note the counts above are over cell RECORDS. The `tc` element count includes vMerge continuation cells, which hold no record and therefore no `w:jc`; expect the horizontal counter to show those as the `left` default on top of the 59. **Report the raw numbers you get rather than reconciling them to these.** That instruction has caught six genuine defects across this project's plans, four of them in the plan rather than the implementation, and three of them were the plan author's arithmetic.

- [ ] **Step 3: Document it**

Add a paragraph to the `## --to docx-layout` section of `skills/doc-convert/SKILL.md`, after the paragraph describing merged cells and before the "Choose `docx-exact` when…" guidance, in that file's existing voice — plain, declarative, giving the reason alongside the behaviour. Cover: a cell's text is placed where the source places it, horizontally and vertically, inferred from where the glyphs sit inside the cell's own rectangle; and a cell whose alignment cannot be established keeps Word's default rather than being guessed at.

Also update the sentence stating that `docx-layout` needs a **docpack v2** — it now needs **v3**, and the reason list gains the per-cell text extent.

- [ ] **Step 4: Commit**

```bash
/usr/bin/git -C <worktree> add skills/doc-convert/SKILL.md
/usr/bin/git -C <worktree> commit -m "docs: document per-cell text alignment in docx-layout"
```

---

## Self-Review

**Spec coverage:**

| Spec section | Task |
|---|---|
| §3 what ingest stores; characters not words; whitespace excluded; line banding | 1 |
| §3 `DOCPACK_VERSION` 2 → 3 | 1 |
| §4 v2 rejected with a repairable `BAD_INPUT` | 1 (steps 5-6) |
| §5 `cell_alignment`, `cell_vertical`; the divergence from `infer_alignment` | 2 |
| §5 empty and unmeasurable cells | 2 |
| §6 tolerances, horizontal fixed and vertical font-relative | 2 |
| §7 emission through python-docx's own APIs; merged cells need no special case | 3 |
| §9 the three verification cases | 2 (centre/left, single-line right, trailing space is in Task 1 where the whitespace exclusion lives) |
| §9 emission-level counts on the reference document | 4 |
| §1 non-goals — column widths, key/value, table splitting | none, by design |

**Placeholder scan:** none. Every code step carries the code.

**Type consistency:** `_cell_lines(chars, bbox, font_size) -> list[list[float]]` in Task 1 is consumed as `record["lines"]` in Task 3 and as the first argument of `cell_alignment`/`cell_vertical` in Task 2, all as `list[list[float]]`. `cell_alignment` and `cell_vertical` return the plain strings the two enum maps in Task 3 are keyed by, and those maps cover exactly the three values each function can return, so no lookup can miss.

**One risk the plan cannot settle in advance:** whether `cell.vertical_alignment` set on a cell that is later merged survives the merge, or must be written after it. Task 3's `test_alignment_survives_a_merge` names it and requires the implementer to find out rather than assume; if it does not survive, the write must move after the merge loop, which is the same ordering lesson `e3a4f32` taught for borders.
