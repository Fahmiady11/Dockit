# docx-layout rows and page furniture — Implementation Plan (plan 2b)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put the two shapes docx-layout's flow cannot place into template-native containers that reflow: items printed abreast into one 1×N row table, and items in the page's edge zones into the page section's own header/footer (with PAGE/NUMPAGES fields for a numbered footer).

**Architecture:** Inside a column, `_abreast_rows` generalises `_paragraph_rows` to N consecutive band-sharing paragraphs and `_emit_abreast_row` renders them through the existing 1×N frame (`_open_column_frame`) with each cell flowing from the band's top. Per page, `edge_zone_blocks` splits the page's blocks into body and furniture BEFORE the layout is built; margins are derived from the body alone; after the page's sections are emitted, `_emit_page_furniture` writes the furniture into every section of that page as an unlinked header/footer at the item's own distance from the page edge. Gate (spec §5.4): corpus does not regress AND held-out pass rate rises above 8/31.

**Tech Stack:** Python 3.14 (uv), python-docx + lxml, LibreOffice `soffice` for the metric, pytest.

**Spec:** `docs/superpowers/specs/2026-09-18-docx-layout-embed-and-frames-design.md` §1 (revised priority), §4 (rows and page furniture), §5.4 (gate). Replaces plan `2026-09-19-docx-layout-selective-frames.md`, whose two commits were reverted (`32fbb5c`, `c65d6fe`).

## Global Constraints

- Python 3.14 via `uv`; `uv run pytest -q`; no `pip`. No AGPL dependencies.
- Same emitters (`_emit_paragraph`, `_emit_table`, kv and columnar tables); only the container changes. No `w:framePr`, no `w:tblpPr`, no DrawingML.
- Rows (spec §4.1): a maximal run of ≥ 2 consecutive paragraph items, each sharing a band with the previous (`_beside_image`'s test: overlap ≥ `IMAGE_ROW_BAND_OVERLAP` = 0.8 of the shorter) and disjoint in x, band height < `SHORT_SECTION_MAX_HEIGHT_PT` = 24.0 → one 1×N borderless row; partners ordered by x; boundaries at gutter midpoints; the last cell takes `overhang` when its ink reaches the column's right edge (within `ALIGN_TOL`); cells flow from band top less `_short_band_lead`.
- Furniture (spec §4.2): a block lying WHOLLY inside the top or bottom `EDGE_ZONE_FRACTION` = 0.06 of the page height leaves the body: footer blocks go to every section of the page as an unlinked footer, header blocks as an unlinked header; `footer_distance` = page height − bottom of the lowest footer block; `header_distance` = top of the highest header block; each furniture paragraph keeps its text (lines joined by `w:br`), font, left indent = block x0 − page left margin, exact line spacing from its lines. Body margins are derived from the body blocks and images only; the bottom margin is at least `page height − min(footer block tops)` and the top margin at least `max(header block bottoms)` so the body never reaches the furniture.
- Footer text matching `^(Hal(aman)?|Page)\s*(\d+)\s*(dari|of|/)\s*(\d+)$` (case-insensitive) is written as prefix + `PAGE` field + separator + `NUMPAGES` field, the source numbers as the fields' cached text. Anything else verbatim.
- `_paragraph_rows`, table-anchored `_image_rows`, the signature gates and `band_rules` stay; `_abreast_rows` runs after `_image_rows` and `_paragraph_rows` and only over items neither took.
- The fonts phase and every width defence stay. Corpus gate must not regress; baselines re-pinned only if the phase is kept. Held-out bar: pass rate > 8/31.
- `example_holdout/` measured only. Fonts never committed. Test output pristine. Commit messages end with the session's attribution lines.

---

## File map

| file | responsibility |
| --- | --- |
| `src/dockit/convert/docx_layout.py` (modify) | `_abreast_rows`, `_emit_abreast_row`, the consumption in `_render_ir_column`; `EDGE_ZONE_FRACTION`, `edge_zone_blocks`, `_furniture_paragraph`, `_page_number_runs`, `_emit_page_furniture`; margin derivation and the per-page call in `_write_docx_layout` |
| `tests/test_convert_docx_layout.py` (modify) | unit + end-to-end tests |
| `tests/baselines/*.docx.json` (re-pin if kept) | |
| `.agents/HANDOFF.md`, spec §5.4 / §4.4 (modify) | phase outcome |

Anchors in `docx_layout.py` at HEAD `7727e5d` (search by name): `IMAGE_ROW_BAND_OVERLAP` / `_beside_image` (~4770), `_image_rows` (~4827), `_paragraph_rows` (~4887), `_emit_paragraph_row` (~4933), `_render_ir_column` and its `paragraph_rows = _paragraph_rows(` consumption (~5064 / ~5130), `_open_column_frame` (~6166), `_emit_short_two_columns` / `_short_band_lead` (~6283 / ~6327), `_column_left_edge` (~6147); in `_write_docx_layout`: `blocks = pack.page_blocks(page_no)` (~6597), `split_wide_gap_blocks` call, the `content = (...)` / `left_margin` / `page_bottom_margin = bottom_margin(...)` block (~6650-6658), `page_section = (document.sections[0] if index == 0 else _add_section(document, WD_SECTION.NEW_PAGE))` (~6586), `for record in page_images:` at the end of the page loop (~7136). `docx._apply_font(run, font)` in `src/dockit/convert/docx.py`.

---

### Task 1: Spike — header/footer distance in LibreOffice (throwaway, not committed)

**Files:**
- Create in the scratchpad only: `spike_footer.py`

**Interfaces:**
- Produces: decision `FOOTER_DISTANCE_OK = True|False` recorded under "Decisions" at the end of this plan (does LibreOffice place a footer paragraph's ink where `footer_distance` = page height − ink bottom says, with an exact 9pt line and left indent; and does a body bottom margin equal to page height − footer top keep the body from spilling?).

- [ ] **Step 1: Write and run the spike**

```python
"""Throwaway. A 935.43pt page with body text to y=872, a footer 'Hal 1 dari 2'
at x=504.5 whose ink should land at top=895.6..904.6, and a 1pt line at 933.4."""
import subprocess
from docx import Document
from docx.enum.section import WD_SECTION
from docx.shared import Pt
import pdfplumber

W, H = 595.28, 935.43
d = Document()
s = d.sections[0]
s.page_width, s.page_height = Pt(W), Pt(H)
s.left_margin, s.right_margin, s.top_margin = Pt(39.7), Pt(30.5), Pt(115.6)
s.bottom_margin = Pt(H - 895.6)            # body may not reach the footer
for i in range(60):                        # ~60 lines of 12pt exact = 720pt of body
    p = d.add_paragraph(f"body line {i}")
    p.paragraph_format.line_spacing = Pt(12); p.paragraph_format.space_before = Pt(0); p.paragraph_format.space_after = Pt(0)
s.footer.is_linked_to_previous = False
s.footer_distance = Pt(H - 934.4)          # lowest furniture block's bottom
f1 = s.footer.paragraphs[0]; f1.text = "Hal 1 dari 2"
f1.paragraph_format.left_indent = Pt(504.5 - 39.7); f1.paragraph_format.line_spacing = Pt(9)
f1.paragraph_format.space_before = Pt(0); f1.paragraph_format.space_after = Pt(0)
f2 = s.footer.add_paragraph("Powered by TCPDF"); f2.paragraph_format.line_spacing = Pt(1)
f2.paragraph_format.space_before = Pt(933.4 - 904.6); f2.paragraph_format.space_after = Pt(0)
f2.runs[0].font.size = Pt(1)
d.save("spike_footer.docx")
subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "spike_footer.docx"], check=True, capture_output=True)
with pdfplumber.open("spike_footer.pdf") as pdf:
    print("pages", len(pdf.pages))
    for w in pdf.pages[0].extract_words():
        if w["text"] in ("Hal", "Powered", "59"):
            print(w["text"], round(w["x0"], 1), round(w["top"], 1), round(w["bottom"], 1))
```

Run: `cd <scratchpad> && mkdir -p spike2 && cd spike2 && /var/www/project-ai/.venv/bin/python spike_footer.py`
Expected: `pages 1`; `Hal` at x≈504.5, top≈895.6 (±2); `Powered` top≈933 (±2); body line 59 above 895.6. If `Hal` lands elsewhere, note the delta: LibreOffice may measure `footer_distance` to the footer's BOX bottom rather than ink; a constant offset is fine (apply it in Task 3 as the exact-line lead the same way `_emit_paragraph` does). If pages > 1, the body/footer margin interplay spills: record it and Task 3 must set the body bottom margin from the footer top plus the footer's own height.

- [ ] **Step 2: Record the decision**

Append `Task 1: FOOTER_DISTANCE_OK = True|False (Hal at x/top = …, Powered top = …, pages = …)` under "Decisions". Send `spike_footer.docx` to the user for a Word check via the controller (non-blocking).

---

### Task 2: N-abreast rows

**Files:**
- Modify: `src/dockit/convert/docx_layout.py` (after `_paragraph_rows`; `_render_ir_column`'s row consumption)
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: `_beside_image(a, b)`, `_paragraph_rows(items, skip)`, `_image_rows(items)`, `_open_column_frame(document, boundaries, left, right) -> (row, edges)`, `_render_ir_column(...)`, `_short_band_lead(columns, kv_by_block, decorations)`, `LayoutColumn`, `SHORT_SECTION_MAX_HEIGHT_PT`, `ALIGN_TOL`, `_tidy_paragraphs_after_nested_tables`.
- Produces:
  - `_abreast_rows(items, skip=frozenset()) -> dict[int, dict]` — `{first index: {"partners": tuple (ordered by x), "indices": tuple, "bbox": tuple}}` for every maximal run of ≥ 2 consecutive paragraph items, each beside the previous, band height < `SHORT_SECTION_MAX_HEIGHT_PT`; indices in `skip` are never part of a run.
  - `_emit_abreast_row(document, pack, row, border_rules, kv_by_block, kv_box_by_block, decorations, *, left, right, overhang=0.0) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
def test_three_labels_on_one_baseline_are_one_row_of_three():
    """Three signature labels abreast -- 'Mengetahui' | 'Menyetujui' |
    'Mahasiswa' -- in one column. `_paragraph_rows` pairs only two;
    `_abreast_rows` takes the whole run as one row, partners by x."""
    a = _ir_item("a", [40.0, 700.0, 120.0, 710.0])
    b = _ir_item("b", [240.0, 700.0, 320.0, 710.0])
    c = _ir_item("c", [440.0, 700.0, 520.0, 710.0])
    d = _ir_item("d", [40.0, 760.0, 300.0, 770.0])

    rows = dl._abreast_rows([b, a, c, d])

    assert list(rows) == [0]
    assert rows[0]["partners"] == (a, b, c)
    assert rows[0]["indices"] == (0, 1, 2)
    assert rows[0]["bbox"] == (40.0, 700.0, 520.0, 710.0)
    # Two items only, or a stack, is not this function's shape: the pair
    # path (`_paragraph_rows`) or the flow keeps them.
    assert dl._abreast_rows([a, b]) == {}
    assert dl._abreast_rows([a, d]) == {}
    # A run taller than a short band stays in the flow.
    tall = [_ir_item(i, [x, 0.0, x + 60.0, 30.0]) for i, x in (("t1", 10.0), ("t2", 100.0), ("t3", 200.0))]
    assert dl._abreast_rows(tall) == {}
    # Indices in `skip` (taken by an image row) never join a run.
    assert dl._abreast_rows([a, b, c], skip={1}) == {}


def test_three_labels_abreast_render_as_one_row_table_and_reflow(tmp_path):
    """End to end: one borderless 1x3 table, each label in its own cell at
    its own x, the block below it flowing from the row's foot. Catches:
    the pre-fix flow, which paired two and set the third a line under
    them. Cells are real cells: a longer label would wrap inside its
    cell, not overprint its neighbour -- which is why this is a table
    and not a page frame."""
    from docx.oxml.ns import qn

    labels = [("a", (40.0, 700.0, 120.0, 710.0), "Mengetahui"),
              ("b", (240.0, 700.0, 320.0, 710.0), "Menyetujui"),
              ("c", (440.0, 700.0, 520.0, 710.0), "Mahasiswa")]
    below = _fidelity_block("d", (40.0, 760.0, 300.0, 770.0), "Nama Dosen")
    blocks = [_fidelity_block(i, box, text) for i, box, text in labels] + [below]
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 842.0,
                    "blocks": blocks, "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "abreast.docx")))

    assert len(document.tables) == 1
    row = document.tables[0].rows[0]
    assert [cell.text for cell in row.cells] == ["Mengetahui", "Menyetujui", "Mahasiswa"]
    grid = [int(col.get(qn("w:w"))) / 20.0
            for col in document.tables[0]._tbl.tblGrid.findall(qn("w:gridCol"))]
    # Boundaries at the gutter midpoints: (120 + 240) / 2 = 180 and
    # (320 + 440) / 2 = 380, from the page's left margin 40.
    edges = [40.0]
    for width in grid:
        edges.append(edges[-1] + width)
    assert edges[1] == pytest.approx(180.0, abs=0.1)
    assert edges[2] == pytest.approx(380.0, abs=0.1)
    assert document.tables[0]._tbl.tblPr.find(qn("w:tblBorders")) is None
    nama = next(p for p in document.paragraphs if p.text == "Nama Dosen")
    # 760 - 710 less the paragraph's own lead, as any flowing block.
    assert 44.0 <= nama.paragraph_format.space_before.pt <= 50.0


def test_the_pair_path_still_takes_a_pair(tmp_path):
    """Two items abreast are `_paragraph_rows`' (unchanged): one 1x2 row."""
    a = _fidelity_block("a", (287.2, 416.6, 393.1, 425.6), "NIP. 1970")
    b = _fidelity_block("b", (457.3, 416.6, 563.2, 425.6), "NIP. 1971")
    lines = [_fidelity_line(x["id"], x["bbox"], x["text"]) for x in (a, b)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [a, b], "lines": lines}])
    document = Document(str(dl.to_docx_layout(pack, tmp_path / "pair.docx")))
    assert len(document.tables) == 1 and len(document.tables[0].columns) == 2
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_convert_docx_layout.py -k "one_row_of_three or render_as_one_row_table or pair_path_still"`
Expected: first two FAIL (`AttributeError: _abreast_rows`; the e2e sees no 1×3 table); the third PASSES already (regression guard).

- [ ] **Step 3: Implement**

After `_paragraph_rows`:

```python
def _abreast_rows(items, skip=frozenset()) -> dict[int, dict]:
    """`{first item index: row}` for every maximal run of THREE or more
    consecutive paragraphs printed abreast.

    A row is `{"partners", "indices", "bbox"}`, partners ordered by x.
    Each item after the first shares a band with the one before it and
    clears it in x (`_beside_image`'s test), and the run stands no
    taller than a short band. `_paragraph_rows` takes pairs and runs
    first; this takes what it leaves, so three signature labels on one
    baseline -- which the pair path set as a pair plus a third label a
    line under them -- become one 1xN row, a real table whose cells
    grow with their content and push what is below (spec §4.1). Page
    frames were tried for this shape and withdrawn: a frame does not
    move when the paragraph above it gains a line.
    """
    rows: dict[int, dict] = {}
    index = 0
    while index < len(items):
        if index in skip or items[index].kind != "paragraph":
            index += 1
            continue
        end = index
        while (end + 1 < len(items) and end + 1 not in skip
               and _beside_image(items[end], items[end + 1])):
            end += 1
        run = items[index:end + 1]
        if len(run) >= 3:
            partners = tuple(sorted(run, key=lambda item: item.bbox[0]))
            bbox = (partners[0].bbox[0], min(i.bbox[1] for i in run),
                    partners[-1].bbox[2], max(i.bbox[3] for i in run))
            if bbox[3] - bbox[1] < SHORT_SECTION_MAX_HEIGHT_PT:
                rows[index] = {"partners": partners,
                               "indices": tuple(range(index, end + 1)),
                               "bbox": bbox}
                index = end + 1
                continue
        index += 1
    return rows


def _emit_abreast_row(document, pack, row, border_rules, kv_by_block,
                      kv_box_by_block, decorations, *, left: float,
                      right: float, overhang: float = 0.0) -> None:
    """N paragraphs abreast as one borderless 1xN row.

    `_open_column_frame` with the boundaries at the gutter midpoints --
    partners carry their own `w:ind` from their cell, so the boundary is
    free to sit where it is honest -- and, when the last partner's ink
    reaches the column's edge, the frame runs on by `overhang` into the
    page margin, the room a key/value value column takes for the same
    reason. Every cell flows from the band's top less the tallest first
    lead (`_short_band_lead`), so the lower-starting partners keep their
    offset as `space_before`.
    """
    from .layout_ir import LayoutColumn

    partners = row["partners"]
    boundaries = [(a.bbox[2] + b.bbox[0]) / 2.0 for a, b in zip(partners, partners[1:])]
    if partners[-1].bbox[2] >= right - ALIGN_TOL:
        right += max(0.0, overhang)
    columns = [LayoutColumn(bbox=item.bbox, items=(item,)) for item in partners]
    table_row, edges = _open_column_frame(document, boundaries, left, right)
    band_top = row["bbox"][1] - _short_band_lead(columns, kv_by_block, decorations)
    for cell, column, cell_edges in zip(table_row.cells, columns, edges):
        _render_ir_column(
            cell, pack, column, border_rules, kv_by_block, kv_box_by_block,
            decorations, cell_edges, band_top, (left + right) / 2.0,
            confined=True,
        )
```

In `_render_ir_column`, where `paragraph_rows = _paragraph_rows(column.items, skip=...)` is computed and `consumed` is built: compute `abreast_rows = _abreast_rows(column.items, skip={indices of image rows} | {indices of paragraph rows})`, add their `indices[1:]` to `consumed`, and in the loop — right after the `paragraph_row` branch — add a branch mirroring it:

```python
        abreast_row = abreast_rows.get(index)
        if abreast_row is not None:
            gap = round(max(0.0, infer_gaps(prev_block, {"bbox": list(abreast_row["bbox"])})
                            - _short_band_lead(
                                [LayoutColumn(bbox=p.bbox, items=(p,))
                                 for p in abreast_row["partners"]],
                                kv_by_block, decorations)), 2)
            if prev_emitted_table or gap > 0:
                _emit_table_separator(document, gap)
            _emit_abreast_row(
                document, pack, abreast_row, border_rules, kv_by_block,
                kv_box_by_block, decorations, left=column_bounds[0],
                right=column_bounds[1], overhang=overhang,
            )
            prev_block = {"bbox": list(abreast_row["bbox"])}
            prev_emitted_table = True
            continue
```

Also let `row = image_row or paragraph_row or abreast_row` feed the `item_bbox` used by the `lead_gap_as_spacer` branch (search `row = image_row if image_row is not None else paragraph_row`).

- [ ] **Step 4: Run the tests and the suite**

Run: `uv run pytest -q tests/test_convert_docx_layout.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
git commit -m "feat: set three or more paragraphs printed abreast as one row"
```

---

### Task 3: Edge-zone blocks become the page's header/footer

**Files:**
- Modify: `src/dockit/convert/docx_layout.py` (`EDGE_ZONE_FRACTION`, `edge_zone_blocks`, `_page_number_runs`, `_furniture_paragraph`, `_emit_page_furniture`; `_write_docx_layout`'s block/margin setup and end of the page loop)
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: `docx._apply_font(run, font)`, `exact_line_lead`, `line_spacing_value(infer_spacing(bboxes, size), size)`, `expand_wide_gaps(run)`, `bottom_margin(height, content_bottom)`, python-docx `section.header/footer` (`is_linked_to_previous`, `paragraphs`, `add_paragraph`), `section.header_distance/footer_distance`.
- Produces:
  - `EDGE_ZONE_FRACTION = 0.06`
  - `edge_zone_blocks(blocks, page_height) -> tuple[list[dict], list[dict], list[dict]]` — `(body, header, footer)`: header = blocks wholly inside the top zone, footer = wholly inside the bottom zone (each sorted by top), body = the rest in original order. A `role == "table"` block is never furniture.
  - `_page_number_runs(text) -> list[tuple[str, str | None]] | None` — `[(text, field_instr|None), ...]` pieces for a page-number footer, else None; e.g. `"Hal 1 dari 2"` → `[("Hal ", None), ("1", "PAGE"), (" dari ", None), ("2", "NUMPAGES")]`.
  - `_furniture_paragraph(container, block, lines, *, left_margin, gap_above) -> paragraph` — adds one paragraph to a header/footer container: runs from the lines (joined with `w:br`, fonts applied, page-number fields when `_page_number_runs` matches a one-line block), `left_indent` = bbox x0 − left_margin, exact line spacing, `space_before` = gap_above less the exact-line lead, `space_after` 0.
  - `_emit_page_furniture(document, sections, header, footer, lines_by_block, *, page_height, left_margin) -> None` — for every section in `sections` (the Word sections this page produced): unlinked header/footer, paragraphs from the blocks, `header_distance` = top of the first header block (less its lead), `footer_distance` = page_height − bottom of the last footer block. Sections after the first of the page get the SAME content (not linked — LibreOffice and Word may consult different sections for a page's furniture).

- [ ] **Step 1: Write the failing tests**

```python
def test_edge_zone_blocks_split_a_page_into_body_header_and_footer():
    body = _fidelity_block("body", (59.5, 396.2, 531.2, 872.4), "rows")
    hal = _fidelity_block("hal", (504.5, 895.6, 549.9, 904.6), "Hal 1 dari 2")
    powered = _fidelity_block("pw", (2.8, 933.4, 19.0, 934.4), "Powered by TCPDF")
    header = _fidelity_block("hdr", (200.0, 10.0, 400.0, 20.0), "UNIVERSITAS")
    straddle = _fidelity_block("s", (59.5, 870.0, 531.2, 890.0), "half in")
    table = _fidelity_block("t1", (30.0, 900.0, 200.0, 930.0), "[table t1]",
                            role="table", table_id="t1")

    body_blocks, head, foot = dl.edge_zone_blocks(
        [powered, header, body, hal, straddle, table], 935.43)

    assert [b["id"] for b in body_blocks] == ["body", "s", "t1"]
    assert [b["id"] for b in head] == ["hdr"]
    assert [b["id"] for b in foot] == ["hal", "pw"]


def test_a_numbered_footer_becomes_page_fields():
    assert dl._page_number_runs("Hal 1 dari 2") == [
        ("Hal ", None), ("1", "PAGE"), (" dari ", None), ("2", "NUMPAGES")]
    assert dl._page_number_runs("Halaman 3 / 10") == [
        ("Halaman ", None), ("3", "PAGE"), (" / ", None), ("10", "NUMPAGES")]
    assert dl._page_number_runs("Page 2 of 2") == [
        ("Page ", None), ("2", "PAGE"), (" of ", None), ("2", "NUMPAGES")]
    assert dl._page_number_runs("Powered by TCPDF") is None
    assert dl._page_number_runs("Hal 1") is None


def test_the_footer_leaves_the_body_and_lands_in_the_section_footer(tmp_path):
    """`tes12` page 1: 'Hal 1 dari 2' and the 1pt 'Powered by TCPDF' line
    are the page's furniture. The body flows without them, the section's
    footer holds them at their own x and distance from the page's foot,
    and the body's bottom margin keeps the flow above the footer."""
    from docx.oxml.ns import qn
    from docx.shared import Pt

    body = _fidelity_block("body", (59.5, 396.2, 531.2, 405.2), "KURINS10 Pendidikan")
    hal = _fidelity_block("hal", (504.5, 895.6, 549.94, 904.6), "Hal 1 dari 2")
    powered = _fidelity_block("pw", (2.8, 933.4, 19.0, 934.4), "Powered by TCPDF")
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in (body, hal, powered)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [body, hal, powered], "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "footer.docx")))

    texts = [p.text for p in document.paragraphs]
    assert "Hal 1 dari 2" not in texts and "Powered by TCPDF" not in texts
    section = document.sections[0]
    assert section.footer.is_linked_to_previous is False
    footer_paragraphs = [p for p in section.footer.paragraphs]
    assert [p.text for p in footer_paragraphs] == ["Hal 1 dari 2", "Powered by TCPDF"]
    hal_p = footer_paragraphs[0]
    # x: the page's left margin is the ink's own leftmost, 2.8 here.
    assert hal_p.paragraph_format.left_indent.pt == pytest.approx(504.5 - 2.8, abs=0.05)
    fields = hal_p._p.findall(".//" + qn("w:fldSimple"))
    assert [f.get(qn("w:instr")).strip() for f in fields] == ["PAGE", "NUMPAGES"]
    assert section.footer_distance.pt == pytest.approx(935.43 - 934.4, abs=0.05)
    # The body's bottom margin reaches the footer's top, so the flow
    # cannot run into it; the body is not walled off above its content.
    assert section.bottom_margin.pt >= 935.43 - 895.6 - 0.05
    body_p = next(p for p in document.paragraphs if p.text == "KURINS10 Pendidikan")
    assert body_p.paragraph_format.space_before.pt < 300


def test_a_repeated_header_lands_in_the_section_header(tmp_path):
    header = _fidelity_block("hdr", (200.0, 10.0, 400.0, 20.0), "UNIVERSITAS")
    body = _fidelity_block("body", (59.5, 100.0, 531.2, 110.0), "isi")
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in (header, body)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 842.0,
                    "blocks": [header, body], "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "header.docx")))

    section = document.sections[0]
    assert section.header.is_linked_to_previous is False
    assert [p.text for p in section.header.paragraphs] == ["UNIVERSITAS"]
    assert section.header_distance.pt <= 10.0 + 0.05
    assert section.top_margin.pt >= 20.0 - 0.05
    assert "UNIVERSITAS" not in [p.text for p in document.paragraphs]


def test_every_section_of_a_page_carries_the_same_footer(tmp_path):
    """A page with a native two-column band produces several Word
    sections; a reader may take a page's footer from any of them, so all
    of them carry it, unlinked."""
    hal = _fidelity_block("hal", (504.5, 895.6, 549.94, 904.6), "Hal 1 dari 2")
    left = _fidelity_block("l", (40.0, 100.0, 250.0, 400.0), "kiri\\n" * 10)
    right = _fidelity_block("r", (300.0, 100.0, 540.0, 400.0), "kanan\\n" * 10)
    below = _fidelity_block("b", (40.0, 450.0, 540.0, 460.0), "bawah")
    lines = []
    for block in (left, right):
        for i in range(10):
            lines.append(_fidelity_line(block["id"], [block["bbox"][0], 100.0 + 30 * i,
                                                      block["bbox"][2], 110.0 + 30 * i], "kiri" if block is left else "kanan"))
    lines += [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in (below, hal)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [left, right, below, hal], "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "multi.docx")))

    assert len(document.sections) >= 2
    for section in document.sections:
        assert section.footer.is_linked_to_previous is False
        assert [p.text for p in section.footer.paragraphs] == ["Hal 1 dari 2"]
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_convert_docx_layout.py -k "edge_zone_blocks or numbered_footer or leaves_the_body or repeated_header or same_footer"`
Expected: FAIL (`AttributeError: edge_zone_blocks` / no footer content).

- [ ] **Step 3: Implement the pure parts**

```python
# The top and bottom slice of a page whose blocks are its furniture --
# page numbers, 'Powered by TCPDF', a repeated header -- and never flow
# in the source. `tes12`'s 'Hal 1 dari 2' sits at y 895.6 on a 935.43pt
# page (the bottom 4.3%) and its 1pt 'Powered by TCPDF' at 933.4; both
# were pushed onto a page of their own by drift they had no part in.
EDGE_ZONE_FRACTION = 0.06

_PAGE_NUMBER = re.compile(
    r"^(?P<prefix>(?:Hal(?:aman)?|Page)\s*)(?P<page>\d+)"
    r"(?P<sep>\s*(?:dari|of|/)\s*)(?P<total>\d+)$", re.IGNORECASE)


def edge_zone_blocks(blocks: list[dict], page_height: float):
    """`(body, header, footer)`: the page's blocks with the furniture
    taken out. A block wholly inside the top zone is header, wholly
    inside the bottom zone footer, each sorted by top; a block that only
    straddles a zone stays in the body, and a table is never furniture."""
    zone = page_height * EDGE_ZONE_FRACTION
    body, header, footer = [], [], []
    for block in blocks:
        top, bottom = block["bbox"][1], block["bbox"][3]
        if block.get("role") == "table":
            body.append(block)
        elif bottom <= zone:
            header.append(block)
        elif top >= page_height - zone:
            footer.append(block)
        else:
            body.append(block)
    header.sort(key=lambda b: b["bbox"][1])
    footer.sort(key=lambda b: b["bbox"][1])
    return body, header, footer


def _page_number_runs(text: str):
    """`[(text, field), ...]` for a page-number line, else None: the two
    numbers become `PAGE` and `NUMPAGES` fields with the source's numbers
    as their cached text, so a template that grows a page still numbers
    itself."""
    match = _PAGE_NUMBER.match(text.strip())
    if match is None:
        return None
    return [(match.group("prefix"), None), (match.group("page"), "PAGE"),
            (match.group("sep"), None), (match.group("total"), "NUMPAGES")]
```

(`import re` is already at the top of the module — verify; add if not.)

- [ ] **Step 4: Implement the emitters**

```python
def _furniture_paragraph(container, block: dict, lines: list[dict], *,
                         left_margin: float, gap_above: float):
    """One header/footer paragraph for a furniture block: its lines
    joined by hard breaks, its runs' fonts, its x as a left indent from
    the page margin, exact line spacing, and the gap down from the
    furniture above it as `space_before` less the exact-line lead --
    the same accounting `_emit_paragraph` keeps for the flow."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    from .docx import _apply_font

    paragraphs = container.paragraphs
    paragraph = (paragraphs[0] if paragraphs and not paragraphs[0].text
                 and not paragraphs[0].runs else container.add_paragraph())
    size = (block.get("font") or {}).get("size")
    bboxes = [line["bbox"] for line in lines] or [block["bbox"]]
    spacing = line_spacing_value(infer_spacing(bboxes, size), size)
    fmt = paragraph.paragraph_format
    fmt.line_spacing = spacing
    fmt.space_before = Pt(round(max(0.0, gap_above - exact_line_lead(spacing, bboxes)), 2))
    fmt.space_after = Pt(0)
    indent = block["bbox"][0] - left_margin
    if indent > 0:
        fmt.left_indent = Pt(round(indent, 2))
    fields = _page_number_runs(block.get("text", "")) if len(lines) == 1 else None
    for index, line in enumerate(lines):
        if index:
            paragraph.add_run().add_break()
        if fields is not None:
            font = (line.get("runs") or [{}])[0].get("font")
            for text, instr in fields:
                if instr is None:
                    _apply_font(paragraph.add_run(text), font)
                    continue
                field = OxmlElement("w:fldSimple")
                field.set(qn("w:instr"), f" {instr} ")
                run = paragraph.add_run(text)
                _apply_font(run, font)
                paragraph._p.remove(run._r)
                field.append(run._r)
                paragraph._p.append(field)
            continue
        for run_spec in line.get("runs") or []:
            _apply_font(paragraph.add_run(expand_wide_gaps(run_spec)),
                        run_spec.get("font"))
    return paragraph


def _emit_page_furniture(document, sections, header: list[dict],
                         footer: list[dict], lines_by_block: dict, *,
                         page_height: float, left_margin: float) -> None:
    """Write a page's header and footer blocks into EVERY Word section
    the page produced, unlinked, with the distances the blocks measure.

    One page is several sections whenever it holds a two-column band or a
    band rule (continuous breaks), and Word and LibreOffice do not agree
    on which of a page's sections supplies its furniture -- so all of
    them carry the same content, and the question never arises. The
    distances are the blocks' own: `header_distance` is where the first
    header block's box starts, `footer_distance` how far the last footer
    block's bottom stands above the page's foot.
    """
    from docx.shared import Pt

    for section in sections:
        for part, blocks, distance_attr in (
                (section.header, header, "header_distance"),
                (section.footer, footer, "footer_distance")):
            if not blocks:
                continue
            part.is_linked_to_previous = False
            for paragraph in list(part.paragraphs)[1:]:
                paragraph._p.getparent().remove(paragraph._p)
            previous_bottom = None
            for block in blocks:
                lines = lines_by_block.get(block["id"], [])
                gap = (0.0 if previous_bottom is None
                       else max(0.0, block["bbox"][1] - previous_bottom))
                _furniture_paragraph(part, block, lines,
                                     left_margin=left_margin, gap_above=gap)
                previous_bottom = block["bbox"][3]
            if distance_attr == "header_distance":
                first = blocks[0]
                bboxes = [l["bbox"] for l in lines_by_block.get(first["id"], [])] or [first["bbox"]]
                size = (first.get("font") or {}).get("size")
                lead = exact_line_lead(line_spacing_value(infer_spacing(bboxes, size), size), bboxes)
                section.header_distance = Pt(round(max(0.0, first["bbox"][1] - lead), 2))
            else:
                section.footer_distance = Pt(round(max(0.0, page_height - blocks[-1]["bbox"][3]), 2))
```

Apply the Task 1 spike's finding here: if LibreOffice measured `footer_distance` to the footer box's bottom rather than its ink, add the last block's descender/lead the same way the header does.

- [ ] **Step 5: Wire `_write_docx_layout`**

1. Right after `blocks, page_lines = split_wide_gap_blocks(blocks, page_lines)`:
```python
        blocks, header_blocks, footer_blocks = edge_zone_blocks(blocks, height)
```
   (`height` is the page height variable in that scope — check its name; `width`/`height` are set from `page["width"]`/`page["height"]` earlier in the loop.) Keep `lines_by_block` built from ALL `page_lines` (the furniture emitter reads it).
2. In the margin block: `content` is built from `blocks` (now body only) and images, as today; then
```python
        if header_blocks:
            top_margin = max(top_margin, max(b["bbox"][3] for b in header_blocks))
        if footer_blocks:
            page_bottom_margin = max(page_bottom_margin,
                                     height - min(b["bbox"][1] for b in footer_blocks))
        margins = (left_margin, right_margin, top_margin, page_bottom_margin)
```
   BUT `left_margin`/`right_margin` must still count the furniture's ink (a footer at x 2.8 defines the page's left edge for the furniture's indent): compute `left_margin`/`right_margin` from body + furniture + images, and `top_margin`/`bottom` from body + images only. Restructure the `content` list accordingly (two lists).
3. Note the index of the page's first Word section before the section loop: `page_first_section = len(document.sections) - 1` right after `page_section = (...)` is created. At the END of the page loop (after `for record in page_images: ...`), add:
```python
        if header_blocks or footer_blocks:
            _emit_page_furniture(
                document, list(document.sections)[page_first_section:],
                header_blocks, footer_blocks, lines_by_block,
                page_height=height, left_margin=left_margin)
```
4. `bottom_margin(height, ...)` and the `paired_bottoms` rule that sets `page_bottom_margin = 0.0` (search `page_bottom_margin = 0.0`) both run on body content; when they set 0 but footer blocks exist, the footer-derived minimum must still win — apply the `max(...)` AFTER that rule too (or move the furniture minimum to where `margins` is last assigned).

- [ ] **Step 6: Run the tests, the suite, then the corpus gate**

Run: `uv run pytest -q tests/test_convert_docx_layout.py tests/test_convert_docx_embed.py tests/test_convert_fonts_embed.py` → PASS. Then `uv run pytest -q tests/test_docx_layout_fidelity.py`: expected no regression; tes12 pages should drop 3 → 2 (its footer and the 1pt line are furniture now). Report every document's numbers; do NOT re-pin; do NOT loosen. If a corpus document regresses because a body block was taken as furniture (e.g. a signature line in the bottom 6% of a short page), report the document and block and STOP with BLOCKED.

- [ ] **Step 7: Commit**

```bash
git add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
git commit -m "feat: put a page's edge-zone blocks in its section header and footer"
```

---

### Task 4: Phase gate — corpus, held-out, decide, record

**Files:**
- Modify: `tests/baselines/*.docx.json` (re-pin only if kept)
- Modify: `.agents/HANDOFF.md`, spec §5.4 and §4.4

- [ ] **Step 1: Corpus** — `uv run pytest -q tests/test_docx_layout_fidelity.py` (14 passed expected) and `uv run pytest -q` once (only the pre-existing `test_every_corpus_document_has_a_baseline` may fail).
- [ ] **Step 2: Held-out** — `./bin/fidelity-report --holdout` (31 docs, ~10 min). Full table; per-document deltas vs the pre-plan-2 table in the fonts handoff entry (pass rate 8/31 under `matched > 0`, extra_wraps 606); list every document whose `pages` changed.
- [ ] **Step 3: Decide (spec §5.4)** — kept when the corpus does not regress AND the held-out pass rate rises above 8/31. Kept → `./bin/docx-baselines`, confirm the gate passes, commit `tests/baselines/*.docx.json` ("test: re-pin docx-layout baselines after the rows-and-furniture phase"). Not kept → BLOCKED with the numbers; do not revert.
- [ ] **Step 4: Removal candidates (spec §4.4)** — in a scratch worktree (`git worktree add <scratchpad>/cand HEAD`, `PYTHONPATH=<worktree>/src`), disable `_paragraph_rows` (make it return `{}`) and run the corpus gate there: does `_abreast_rows` + the flow place tes12/tes7 within the gate? Record the numbers; no code change.
- [ ] **Step 5: Handoff and spec** — append "# Pembaruan Claude — <date> (fase baris & furnitur halaman docx-layout)" to `.agents/HANDOFF.md` in the file's style: why frames were withdrawn (template-ability), what was built per commit, spike result, corpus and held-out before/after with pass rate, decision, removal candidates with numbers, rulings, seen-but-not-done (e.g. a footer whose text differs per page other than the number; header/footer fonts; LibreOffice vs Word footer distance if the spike found an offset). Amend spec §5.4 (phase-2 outcome) and §4.4 (candidates). Commit "docs: record the rows-and-furniture phase gate".

## Decisions

- Task 1: FOOTER_DISTANCE_OK = True (LibreOffice 26.2: Hal asked 504.5/895.6 → rendered 504.6/895.1; Powered 933.4 → 934.0; no offset to compensate. Variant with bottom_margin=20 was inconclusive (body too short); Task 3 sets the body bottom margin from the footer top regardless. Word check pending with the user.)
