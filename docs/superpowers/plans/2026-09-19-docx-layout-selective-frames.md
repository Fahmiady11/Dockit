# docx-layout selective frames — Implementation Plan (plan 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Place the sections docx-layout's flow cannot place — a one-column section whose items are not a vertical stack, and items in the page's edge zones — as page-anchored `w:framePr` paragraphs / `w:tblpPr` tables, so their position no longer depends on everything above them.

**Architecture:** A pure gate `framed_items(section, page_height)` decides, per section, which item indices are framed (after every existing gate, and treating `_image_rows`/`_paragraph_rows` pairs as single flow units so nothing placed correctly today changes). `_emit_framed_section` emits framed items through the existing emitters and then stamps `w:framePr` (paragraphs) or `w:tblpPr` (tables) with page coordinates from the source bbox; unframed items of the same section flow as today. The flow after a fully framed section receives a separator of the section's height; edge-zone items receive none and leave the flow where it was (`frame_bottoms`). The phase gate (spec §5.4): corpus does not regress AND held-out pass rate rises (8/31 under `matched > 0`).

**Tech Stack:** Python 3.14 (uv), python-docx + lxml, LibreOffice `soffice` for the metric, pytest.

**Spec:** `docs/superpowers/specs/2026-09-18-docx-layout-embed-and-frames-design.md` §4 (frames), §5.4 (gate). Spikes are done: `FRAMEPR_OK = True` on LibreOffice AND Word (plan 1, Task 2; user-confirmed 2026-09-19).

## Global Constraints

- Python 3.14 via `uv`; `uv run pytest -q`; no `pip`. No AGPL dependencies.
- Same emitters (`_emit_paragraph`, `_emit_table`, kv and columnar tables); a frame only changes WHERE an item is placed.
- Frame mechanics (spec §4.1): paragraph → `<w:framePr w:x w:y w:w w:hAnchor="page" w:vAnchor="page" w:wrap="none" w:hRule="auto"/>` with `x` = bbox x0, `y` = the paragraph's BOX top (bbox top less the exact-line lead), `w` = bbox width plus the page margin past it when the ink reaches the column's edge; table → `<w:tblpPr w:tblpX w:tblpY w:horzAnchor="page" w:vertAnchor="page"/>`. All in twips (pt × 20), integers. No DrawingML.
- Gate (spec §4.2): framed only when (1) a ONE-column section's flow units are not a vertical stack (two consecutive units share a band by `_beside_image`'s test, overlap ≥ 0.8 of the shorter), or (2) an item lies wholly inside the top or bottom 6% of the page height (`EDGE_ZONE_FRACTION = 0.06`). Never: prose that stacks, key/value, tables, columnar grids in a stack, native two-column sections, anything inside a table cell, and any section an existing gate (signature, paired, parallel, short, beside, band) already takes.
- Flow (spec §4.3): a fully framed section → one `_emit_table_separator` of the section's height; edge-zone frames → no separator and the flow does not move (`frame_bottoms[section_index] = flow_top` when nothing flowed).
- Existing gates and `_paragraph_rows` / table-anchored `_image_rows` stay (spec §4.4); removal candidates are only LISTED in the handoff after measurement.
- Every existing width defence stays; the fonts phase stays.
- Corpus gate `tests/test_docx_layout_fidelity.py` must not regress (baselines re-pinned only if the phase is kept). Held-out pass rate before this plan: **8/31** (`matched > 0` rule); the phase is kept when it rises.
- `example_holdout/` is measured, never used to motivate a fix. Fonts are never committed. Test output must be pristine.
- Commit messages: plain, explain why; end with the attribution lines the session provides.

---

## File map

| file | responsibility |
| --- | --- |
| `src/dockit/convert/docx_layout.py` (modify) | `EDGE_ZONE_FRACTION`, `flow_units(items)`, `framed_items(section, page_height)`, `_frame_paragraph(paragraph, bbox, box_top, width)`, `_frame_table(table, bbox)`, `_emit_framed_section(...)`, the loop wiring in `_write_docx_layout` |
| `tests/test_convert_docx_layout.py` (modify) | unit tests for the gate and the stamps; end-to-end tests on tes12-shaped fixtures |
| `tests/baselines/*.docx.json` (re-pin if kept) | |
| `.agents/HANDOFF.md`, spec §5.4 (modify) | phase-2 outcome |

Anchors in `docx_layout.py` at HEAD `66191e0` (search by name, not line): `IMAGE_ROW_BAND_OVERLAP` / `_beside_image` (~4770), `_image_rows` (~4827), `_paragraph_rows` (~4887), `_render_ir_column` (~5064), `exact_line_lead` (~1837), `_emit_table_separator` (~3341), `_set_table_indent` (~3281), the section loop in `_write_docx_layout` (`for section_index, layout_section in enumerate(layout.sections):` ~6881), the gate chain `signature/paired/parallel/short/beside` (~6910-6920), `framed = {` (~6856), `frame_bottoms` (~6819), `flow_top = (frame_bottoms.get(-1, top_margin) ...` (~6977).

---

### Task 1: The gate — `flow_units` and `framed_items`

**Files:**
- Modify: `src/dockit/convert/docx_layout.py` (add after `_paragraph_rows`)
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: `_image_rows(items) -> {first index: {"indices": tuple, "bbox": tuple, ...}}`, `_paragraph_rows(items, skip) -> {first index: {"indices": (i, i+1), "bbox": tuple, ...}}`, `_beside_image(a, b)` (band overlap ≥ `IMAGE_ROW_BAND_OVERLAP` and x-disjoint; `a` may be any object with `.bbox`, `b` must be a paragraph — see note in Step 3), `SHORT_SECTION_MAX_HEIGHT_PT`.
- Produces:
  - `EDGE_ZONE_FRACTION = 0.06`
  - `flow_units(items) -> list[tuple[tuple[int, ...], tuple[float, float, float, float]]]` — `(item indices, union bbox)` per unit, in item order; an `_image_rows`/`_paragraph_rows` row is one unit.
  - `framed_items(section, page_height: float) -> frozenset[int]` — item indices to frame; empty for a two-column section or a stack with nothing in an edge zone.

- [ ] **Step 1: Write the failing tests**

```python
def test_flow_units_treat_a_row_as_one_unit():
    """`tes12` page 2's legend and signature stack: the table anchors an
    image row over all six items, so the section is ONE unit and a
    stack -- nothing here is framed, the row keeps its placement."""
    from dockit.convert.layout_ir import LayoutItem

    table = LayoutItem(kind="table", bbox=(28.35, 300.53, 238.11, 430.36),
                       payload={"block": {"id": "t1", "role": "table",
                                          "bbox": [28.35, 300.53, 238.11, 430.36]}})
    items = sorted([
        table,
        _ir_item("b09", [455.7, 303.2, 564.8, 323.5]),
        _ir_item("b10", [324.1, 314.5, 356.2, 323.5]),
        _ir_item("b11", [272.6, 405.2, 562.5, 414.2]),
        _ir_item("b12", [287.2, 416.6, 393.1, 425.6]),
        _ir_item("b13", [457.3, 416.6, 563.2, 425.6]),
    ], key=lambda item: (item.bbox[1], item.bbox[0]))

    units = dl.flow_units(items)

    assert [indices for indices, _ in units] == [(0, 1, 2, 3, 4, 5)]
    assert units[0][1] == (28.35, 300.53, 564.8, 430.36)
    assert dl.framed_items(_ir_section(items), 935.43) == frozenset()


def test_three_paragraphs_abreast_are_not_a_stack_and_are_framed():
    """Three labels on one baseline -- 'Mengetahui' | 'Menyetujui' |
    'Mahasiswa' -- in a one-column section. `_paragraph_rows` pairs the
    first two; the third shares their band and pairs with nothing, so
    the section is not a stack and every item is framed."""
    a = _ir_item("a", [40.0, 700.0, 120.0, 710.0])
    b = _ir_item("b", [240.0, 700.0, 320.0, 710.0])
    c = _ir_item("c", [440.0, 700.0, 520.0, 710.0])

    units = dl.flow_units([a, b, c])
    assert [indices for indices, _ in units] == [(0, 1), (2,)]
    assert dl.framed_items(_ir_section([a, b, c]), 842.0) == frozenset({0, 1, 2})


def test_a_stack_is_not_framed_and_a_two_column_section_never_is():
    a = _ir_item("a", [40.0, 100.0, 300.0, 110.0])
    b = _ir_item("b", [40.0, 120.0, 300.0, 130.0])
    assert dl.framed_items(_ir_section([a, b]), 842.0) == frozenset()
    left = _ir_item("l", [40.0, 100.0, 200.0, 400.0])
    right = _ir_item("r", [300.0, 100.0, 500.0, 400.0])
    assert dl.framed_items(_ir_section([left], [right]), 842.0) == frozenset()


def test_an_item_wholly_in_an_edge_zone_is_framed_alone():
    """`tes12` page 1: 'Hal 1 dari 2' at y 895.6-904.6 on a 935.43pt page
    lies inside the bottom 6% (from 879.3), the body above it does not.
    A repeated header in the top 6% is the same shape."""
    body = _ir_item("body", [59.5, 396.2, 531.2, 872.4])
    footer = _ir_item("hal", [504.5, 895.6, 549.9, 904.6])
    header = _ir_item("hdr", [200.0, 10.0, 400.0, 20.0])
    section = _ir_section([header, body, footer])

    assert dl.framed_items(section, 935.43) == frozenset({0, 2})
    # An item that merely touches the zone is not wholly inside it.
    straddling = _ir_item("s", [59.5, 870.0, 531.2, 890.0])
    assert dl.framed_items(_ir_section([body, straddling]), 935.43) == frozenset()
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_convert_docx_layout.py -k "flow_units or abreast_are_not_a_stack or never_is or edge_zone_is_framed"`
Expected: FAIL — `AttributeError: module ... has no attribute 'flow_units'`.

- [ ] **Step 3: Implement**

Add after `_paragraph_rows` in `docx_layout.py`:

```python
# The top and bottom slice of a page whose items never flow in the
# source: page numbers, 'Powered by TCPDF', a repeated header. `tes12`'s
# 'Hal 1 dari 2' sits at y 895.6 on a 935.43pt page (the bottom 4.3%)
# and its 1pt 'Powered by TCPDF' at 933.4; both were pushed onto a page
# of their own by drift they had no part in.
EDGE_ZONE_FRACTION = 0.06


def flow_units(items):
    """`[(item indices, union bbox), ...]` in item order: what the flow
    would emit as ONE thing. A row `_image_rows` or `_paragraph_rows`
    reads is one unit -- those rows are placed correctly today, and a
    frame must not second-guess them (spec §4.2)."""
    image_rows = _image_rows(items)
    paragraph_rows = _paragraph_rows(
        items, skip={index for row in image_rows.values()
                     for index in row["indices"]})
    starts = {row["indices"][0]: row for rows in (image_rows, paragraph_rows)
              for row in rows.values()}
    covered = {index for row in starts.values() for index in row["indices"][1:]}
    units = []
    for index, item in enumerate(items):
        if index in covered:
            continue
        row = starts.get(index)
        if row is None:
            units.append(((index,), tuple(item.bbox)))
        else:
            units.append((tuple(row["indices"]), tuple(row["bbox"])))
    return units


def _share_a_band(a_bbox, b_bbox) -> bool:
    """`_beside_image`'s vertical test on two bboxes: the overlap covers
    at least `IMAGE_ROW_BAND_OVERLAP` of the shorter one."""
    overlap = min(a_bbox[3], b_bbox[3]) - max(a_bbox[1], b_bbox[1])
    shorter = min(a_bbox[3] - a_bbox[1], b_bbox[3] - b_bbox[1])
    return shorter > 0 and overlap >= shorter * IMAGE_ROW_BAND_OVERLAP


def framed_items(section, page_height: float) -> frozenset[int]:
    """Indices of the section's items to place as page frames.

    A ONE-column section only (a native two-column section is placed by
    its columns, and everything an earlier section gate takes never
    reaches this). Two reasons, spec §4.2:

    1. the section's flow units are not a vertical stack: two consecutive
       units share a band. A flow puts one under the other; the source
       put them abreast. Every item of such a section is framed -- the
       stack is the thing that was wrong, not one item of it.
    2. an item lies WHOLLY inside the top or bottom `EDGE_ZONE_FRACTION`
       of the page. Such items never flowed in the source and are the
       ones drift pushes onto a page of their own.
    """
    if len(section.columns) != 1:
        return frozenset()
    items = section.columns[0].items
    units = flow_units(items)
    if any(_share_a_band(a, b) for (_, a), (_, b) in zip(units, units[1:])):
        return frozenset(range(len(items)))
    zone = page_height * EDGE_ZONE_FRACTION
    return frozenset(
        index for index, item in enumerate(items)
        if item.bbox[3] <= zone or item.bbox[1] >= page_height - zone)
```

Note: `_beside_image(a, b)` requires `b.kind == "paragraph"`; units are bboxes, so the band test is re-stated on bboxes in `_share_a_band` (same numbers, same constant).

- [ ] **Step 4: Run the tests**

Run: `uv run pytest -q tests/test_convert_docx_layout.py -k "flow_units or abreast_are_not_a_stack or never_is or edge_zone_is_framed"`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
git commit -m "feat: read which items of a section the flow cannot place"
```

---

### Task 2: The stamps — `_frame_paragraph` and `_frame_table`

**Files:**
- Modify: `src/dockit/convert/docx_layout.py` (add before `_emit_image_row`)
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Produces:
  - `_frame_paragraph(paragraph, x: float, box_top: float, width: float) -> None` — writes `w:framePr` (twips, ints) into the paragraph's `pPr` at schema position (before `w:widowControl`… i.e. via `insert_element_before` with the full successor list starting `"w:widowControl"`), zeroes `space_before`/`space_after`.
  - `_frame_table(table, x: float, top: float) -> None` — writes `w:tblpPr` into `tblPr` (schema position: right after `w:tblStyle`, before `w:tblOverlap`/`w:bidiVisual`/`w:tblStyleRowBandSize`/`w:tblStyleColBandSize`/`w:tblW`), and removes any `w:tblInd`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_framed_paragraph_carries_page_coordinates_in_twips():
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Pt

    paragraph = Document().add_paragraph("Hal 1 dari 2")
    paragraph.paragraph_format.space_before = Pt(23.2)
    paragraph.paragraph_format.line_spacing = Pt(9)

    dl._frame_paragraph(paragraph, x=504.5, box_top=895.6, width=45.44 + 45.38)

    p_pr = paragraph._p.pPr
    frame = p_pr.find(qn("w:framePr"))
    assert frame is not None
    assert frame.get(qn("w:x")) == str(round(504.5 * 20))
    assert frame.get(qn("w:y")) == str(round(895.6 * 20))
    assert frame.get(qn("w:w")) == str(round((45.44 + 45.38) * 20))
    assert frame.get(qn("w:hAnchor")) == "page"
    assert frame.get(qn("w:vAnchor")) == "page"
    assert frame.get(qn("w:wrap")) == "none"
    assert frame.get(qn("w:hRule")) == "auto"
    # A frame is placed by its coordinates; the flow's spacing must not move it.
    assert paragraph.paragraph_format.space_before.pt == 0
    assert paragraph.paragraph_format.space_after.pt == 0
    # framePr precedes spacing in CT_PPr's sequence.
    children = [child.tag.split("}")[1] for child in p_pr]
    assert children.index("framePr") < children.index("spacing")


def test_a_framed_table_carries_page_coordinates_and_no_indent():
    from docx import Document
    from docx.oxml.ns import qn

    document = Document()
    table = document.add_table(rows=1, cols=1)
    dl._set_table_indent(table, 25.5)

    dl._frame_table(table, x=28.35, top=300.53)

    tbl_pr = table._tbl.tblPr
    pos = tbl_pr.find(qn("w:tblpPr"))
    assert pos is not None
    assert pos.get(qn("w:tblpX")) == str(round(28.35 * 20))
    assert pos.get(qn("w:tblpY")) == str(round(300.53 * 20))
    assert pos.get(qn("w:horzAnchor")) == "page"
    assert pos.get(qn("w:vertAnchor")) == "page"
    assert tbl_pr.find(qn("w:tblInd")) is None
    children = [child.tag.split("}")[1] for child in tbl_pr]
    assert children.index("tblpPr") < children.index("tblW")
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_convert_docx_layout.py -k "framed_paragraph_carries or framed_table_carries"`
Expected: FAIL — `AttributeError: _frame_paragraph`.

- [ ] **Step 3: Implement**

```python
def _twips(points: float) -> str:
    return str(int(round(points * 20)))


def _frame_paragraph(paragraph, x: float, box_top: float, width: float) -> None:
    """Anchor a paragraph to the PAGE at (`x`, `box_top`), `width` wide.

    `w:framePr` is Word's own positioned paragraph -- what a text box
    was before DrawingML -- and LibreOffice imports it as a frame at the
    same coordinates (spike, plan 1 Task 2: 300/500 asked, 300.1/501.6
    rendered; Word placed it identically). The text stays a paragraph:
    editable, fonts and fits intact. `wrap="none"` keeps the flow from
    reserving room around it, which is the point: a frame's place does
    not depend on anything above it.

    `box_top` is where the paragraph's BOX starts, not its ink: an exact
    line seats the glyphs at the foot of the box, so the ink lands one
    `exact_line_lead` below -- the same rule `_emit_paragraph` follows
    for `space_before`. Spacing is zeroed: the frame's position is its
    coordinates, and the space the flow would have spent above it must
    not move it a second time.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    p_pr = paragraph._p.get_or_add_pPr()
    existing = p_pr.find(qn("w:framePr"))
    if existing is not None:
        p_pr.remove(existing)
    frame = OxmlElement("w:framePr")
    frame.set(qn("w:x"), _twips(x))
    frame.set(qn("w:y"), _twips(box_top))
    frame.set(qn("w:w"), _twips(max(1.0, width)))
    frame.set(qn("w:hAnchor"), "page")
    frame.set(qn("w:vAnchor"), "page")
    frame.set(qn("w:wrap"), "none")
    frame.set(qn("w:hRule"), "auto")
    # CT_PPr's sequence: pStyle, keepNext, keepLines, pageBreakBefore,
    # framePr, widowControl, numPr, ... -- insert ahead of the first
    # successor present, as `_apply_decorations` does for `w:pBdr`.
    p_pr.insert_element_before(
        frame, "w:widowControl", "w:numPr", "w:suppressLineNumbers",
        "w:pBdr", "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku",
        "w:wordWrap", "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE",
        "w:autoSpaceDN", "w:bidi", "w:adjustRightInd", "w:snapToGrid",
        "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents",
        "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment",
        "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle",
        "w:rPr", "w:sectPr", "w:pPrChange")


def _frame_table(table, x: float, top: float) -> None:
    """Anchor a table to the PAGE at (`x`, `top`): `w:tblpPr`, the
    floating-table position Word and LibreOffice both honour. Any
    `w:tblInd` is dropped -- an indent is measured from a margin the
    frame no longer sits against."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tbl_pr = table._tbl.tblPr
    for stale in tbl_pr.findall(qn("w:tblpPr")) + tbl_pr.findall(qn("w:tblInd")):
        tbl_pr.remove(stale)
    pos = OxmlElement("w:tblpPr")
    pos.set(qn("w:tblpX"), _twips(x))
    pos.set(qn("w:tblpY"), _twips(top))
    pos.set(qn("w:horzAnchor"), "page")
    pos.set(qn("w:vertAnchor"), "page")
    # CT_TblPr's sequence: tblStyle, tblpPr, tblOverlap, bidiVisual,
    # tblStyleRowBandSize, tblStyleColBandSize, tblW, ...
    tbl_pr.insert_element_before(
        pos, "w:tblOverlap", "w:bidiVisual", "w:tblStyleRowBandSize",
        "w:tblStyleColBandSize", "w:tblW", "w:jc", "w:tblCellSpacing",
        "w:tblInd", "w:tblBorders", "w:shd", "w:tblLayout", "w:tblCellMar",
        "w:tblLook", "w:tblCaption", "w:tblDescription", "w:tblPrChange")
```

- [ ] **Step 4: Run the tests**

Run: `uv run pytest -q tests/test_convert_docx_layout.py -k "framed_paragraph_carries or framed_table_carries"`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
git commit -m "feat: stamp a paragraph or table with its page position"
```

---

### Task 3: `_emit_framed_section` and the loop wiring

**Files:**
- Modify: `src/dockit/convert/docx_layout.py` — new `_emit_framed_section` before `_paired_grid_columns`; the section loop in `_write_docx_layout` (the gate chain after `beside`, the `framed = {` dict, the `one_word_column` list, and the branch order)
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: `framed_items`, `_frame_paragraph`, `_frame_table`, `_emit_paragraph(document, block, lines, column, prev_block, *, page_center, slack, paragraph_index, margin_room)` (returns the last paragraph; `paragraph_index` receives `(block bbox, paragraph, box_top)` for EVERY paragraph it emits — including the parts of a block split by `paragraph_line_groups`), `_emit_table(document, pack, block, rules)`, `_render_ir_column(...)`, `_emit_table_separator(document, gap_pt)`, `page_edge_right_indent`'s rule (`ALIGN_TOL`, the page margin room), `frame_bottoms`, `LayoutColumn`.
- Produces: `_emit_framed_section(document, pack, layout_section, framed: frozenset[int], border_rules, kv_by_block, kv_box_by_block, decorations, *, left, right, page_width, page_height, flow_top, page_center) -> float` — returns where the flow stands afterwards (`flow_top` unchanged when only edge-zone items were framed and nothing flowed; the section's bottom otherwise).

- [ ] **Step 1: Write the failing tests**

```python
def test_three_labels_abreast_become_three_page_frames(tmp_path):
    """Three signature labels on one baseline in a one-column section
    (`_paragraph_rows` pairs two, the third has no partner): every item
    is a page frame at its own x/y, nothing is stacked, and the flow
    receives one separator the section's height so the block under it
    lands where it did. Catches: the pre-fix flow, which set the third
    label a line under the pair."""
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

    framed = {p.text: p._p.pPr.find(qn("w:framePr"))
              for p in document.paragraphs if p.text}
    for text, x in (("Mengetahui", 40.0), ("Menyetujui", 240.0), ("Mahasiswa", 440.0)):
        assert framed[text] is not None, text
        assert framed[text].get(qn("w:x")) == str(round(x * 20))
        assert framed[text].get(qn("w:hAnchor")) == "page"
    assert framed["Nama Dosen"] is None
    # The flow spent the section's height (10pt) as a separator, and the
    # next block's own gap (760 - 710 = 50, less its lead) as space_before.
    separators = [p for p in document.paragraphs if not p.text
                  and p.paragraph_format.line_spacing is not None]
    assert any(abs(p.paragraph_format.line_spacing.pt - 10.0) < 0.1 for p in separators)
    nama = next(p for p in document.paragraphs if p.text == "Nama Dosen")
    assert 45.0 <= nama.paragraph_format.space_before.pt <= 50.0


def test_a_footer_in_the_edge_zone_is_framed_and_the_flow_stays_put(tmp_path):
    """`tes12` page 1's 'Hal 1 dari 2': framed at its own page position,
    box top = its ink top less the exact-line lead; the body above it
    flows as before; no separator is spent on it."""
    from docx.oxml.ns import qn

    body = _fidelity_block("body", (59.5, 396.2, 531.2, 405.2), "KURINS10 Pendidikan")
    footer = _fidelity_block("hal", (504.5, 895.6, 549.94, 904.6), "Hal 1 dari 2")
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in (body, footer)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [body, footer], "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "footer.docx")))

    hal = next(p for p in document.paragraphs if p.text == "Hal 1 dari 2")
    frame = hal._p.pPr.find(qn("w:framePr"))
    assert frame is not None
    assert frame.get(qn("w:x")) == str(round(504.5 * 20))
    # Box top: ink top 895.6 less the lead of a 9pt line in its exact box.
    spacing = hal.paragraph_format.line_spacing.pt
    lead = dl.exact_line_lead(hal.paragraph_format.line_spacing, [[504.5, 895.6, 549.94, 904.6]])
    assert frame.get(qn("w:y")) == str(round((895.6 - lead) * 20))
    # The ink reaches the page's right edge: the frame takes the margin.
    assert int(frame.get(qn("w:w"))) >= round((549.94 - 504.5 + (595.28 - 549.94)) * 20) - 1
    body_p = next(p for p in document.paragraphs if p.text == "KURINS10 Pendidikan")
    assert body_p._p.pPr.find(qn("w:framePr")) is None
    # No separator of the footer's height, no ~490pt gap paragraph.
    assert all(p.paragraph_format.line_spacing is None
               or p.paragraph_format.line_spacing.pt < 100
               for p in document.paragraphs if not p.text)


def test_a_table_beside_a_stack_stays_on_its_image_row_not_a_frame(tmp_path):
    """The tes12 page-2 shape is placed by the table-anchored image row
    today (plan 1's `_image_rows`); `framed_items` reads it as one unit
    and frames nothing -- the outer 1x2 frame table is still what is
    emitted, and no `w:tblpPr` / `w:framePr` appears."""
    from docx.oxml.ns import qn

    legend_bbox = [28.35, 300.53, 238.11, 430.36]
    legend = _fidelity_block("t1", legend_bbox, "[table p0001_t01]",
                             role="table", table_id="p0001_t01")
    table = {"id": "p0001_t01", "page": 1, "strategy": "lattice",
             "confidence": 0.9, "bbox": legend_bbox,
             "rows": [["Nilai", "Bobot"], ["A", "4.00"]],
             "cells": [[_cell(28.35, 300.53, 133.23, 365.0),
                        _cell(133.23, 300.53, 238.11, 365.0)],
                       [_cell(28.35, 365.0, 133.23, 430.36),
                        _cell(133.23, 365.0, 238.11, 430.36)]]}
    bandung = _fidelity_block("b09", (455.7, 303.2, 564.8, 323.5), "Bandung,\nKetua")
    direktur = _fidelity_block("b10", (324.1, 314.5, 356.2, 323.5), "Direktur")
    lines = [_fidelity_line("b10", direktur["bbox"], "Direktur"),
             _fidelity_line("b09", [490.2, 303.2, 530.3, 313.2], "Bandung,"),
             _fidelity_line("b09", [455.7, 314.5, 564.8, 323.5], "Ketua")]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [legend, bandung, direktur], "lines": lines}],
        [table])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "row.docx")))

    xml = document.element.body.xml
    assert "w:tblpPr" not in xml and "w:framePr" not in xml
    assert len(document.tables) == 1  # the outer image-row frame
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_convert_docx_layout.py -k "three_labels_abreast or footer_in_the_edge_zone or stays_on_its_image_row"`
Expected: the first two FAIL (no framePr); the third PASSES already (it pins today's behaviour — keep it as the regression guard).

- [ ] **Step 3: Implement `_emit_framed_section`**

```python
def _emit_framed_section(document, pack, layout_section, framed, border_rules,
                         kv_by_block, kv_box_by_block, decorations, *,
                         left: float, right: float, page_width: float,
                         page_height: float, flow_top: float,
                         page_center: float) -> float:
    """Place the items in `framed` as page frames and flow the rest.

    Each framed item is emitted through the emitter it would have had --
    `_emit_paragraph` or `_emit_table` -- and then stamped with its
    source position (`_frame_paragraph`, `_frame_table`). A paragraph is
    laid out in a column exactly its own bbox wide (plus the page margin
    when its ink reaches the page's right edge, the `page_edge_right_indent`
    rule), so its indents are zero and its alignment is its own; its
    box top is its ink top less the exact-line lead of the lines it
    holds (`exact_line_lead` on the paragraph's own spacing) -- the
    `paragraph_index` entry gives the part's bbox and paragraph. A block
    `_emit_paragraph` splits into several paragraphs yields several
    entries, and each is framed at its own top.

    Returns where the flow stands afterwards. A section framed whole
    took no flow space, so a separator its own height is spent and the
    flow stands at its bottom, where the next section expects it. A
    section that only had edge-zone items framed flowed the rest through
    `_render_ir_column`, and the flow stands wherever that left it; when
    nothing flowed at all (a footer-only section) the flow has not moved
    and `flow_top` is returned unchanged -- the reason `frame_bottoms`
    exists (spec §4.3).
    """
    from .layout_ir import LayoutColumn

    items = layout_section.columns[0].items
    for index in sorted(framed):
        item = items[index]
        if item.kind == "table":
            _emit_table(document, pack, item.payload["block"], border_rules)
            if document.tables:
                _frame_table(document.tables[-1], item.bbox[0], item.bbox[1])
            continue
        if item.kind != "paragraph":
            continue
        block = item.payload["block"]
        lines = list(item.payload.get("lines", ()))
        x0, x1 = item.bbox[0], item.bbox[2]
        room = (page_width - x1) if x1 >= right - ALIGN_TOL else FIT_MARGIN_PT
        column = [x0, x1 + room]
        entries: list = []
        _emit_paragraph(document, block, lines, column, None,
                        page_center=(x0 + x1) / 2.0, paragraph_index=entries)
        for bbox, paragraph, _recorded_top in entries:
            # `_emit_paragraph` records the box top as ink top less
            # `space_before`, and with no block above there is no gap
            # for it to give the lead back through -- so the lead is
            # taken off here, from the lines this paragraph holds.
            part_lines = [line["bbox"] for line in lines
                          if line["bbox"][1] >= bbox[1] - 0.01
                          and line["bbox"][3] <= bbox[3] + 0.01] or [list(bbox)]
            lead = exact_line_lead(paragraph.paragraph_format.line_spacing,
                                   part_lines)
            _frame_paragraph(paragraph, x0, bbox[1] - lead, (x1 - x0) + room)
    flowing = [item for index, item in enumerate(items) if index not in framed]
    if not flowing:
        if len(framed) == len(items) and not _all_in_edge_zone(items, page_height):
            _emit_table_separator(
                document, max(1.0, layout_section.bbox[3] - flow_top))
            return layout_section.bbox[3]
        return flow_top
    column = LayoutColumn(
        bbox=(min(i.bbox[0] for i in flowing), min(i.bbox[1] for i in flowing),
              max(i.bbox[2] for i in flowing), max(i.bbox[3] for i in flowing)),
        items=tuple(flowing))
    _render_ir_column(
        document, pack, column, border_rules, kv_by_block, kv_box_by_block,
        decorations, (left, right), flow_top, page_center,
        overhang=page_width - right)
    return column.bbox[3]


def _all_in_edge_zone(items, page_height: float) -> bool:
    zone = page_height * EDGE_ZONE_FRACTION
    return all(item.bbox[3] <= zone or item.bbox[1] >= page_height - zone
               for item in items)
```

`_emit_paragraph`'s `column` parameter is a `[x0, x1]` list (see its existing callers: `column_bounds`); `prev_block=None` makes `infer_gaps` answer 0 and `_frame_paragraph` zeroes the spacing anyway. Check `infer_gaps(None, block)` really tolerates None (read `infer_gaps`, ~line 2260); if it does not, pass `{"bbox": [x0, item.bbox[1], x1, item.bbox[1]]}`.

- [ ] **Step 4: Wire the loop**

In `_write_docx_layout`:

1. Where `framed = {` is built, add a parallel dict computed the same way for every section index:
```python
        frames_by_section = {
            index: (frozenset() if framed[index] or index in signatures
                    or index in consumed_sections
                    else framed_items(section, height))
            for index, section in enumerate(layout.sections)
        }
```
   and make `framed[index]` also True when `frames_by_section[index]` is non-empty (a framed section sits in a one-column Word section, like a paired or short one). Because `framed` is consulted inside its own comprehension, compute `frames_by_section` FIRST from the gate results (`_paired_grid_columns` etc. are already available as `paired_columns`) and then `framed`.
2. In the gate chain after `beside`:
```python
            frames = (frozenset() if signature is not None or paired is not None
                      or parallel is not None or short is not None
                      or beside is not None
                      else frames_by_section[section_index])
```
3. Before the `for column_index, layout_column in enumerate(layout_section.columns):` native branch (after the `short` branch), add:
```python
            if frames:
                landed = _emit_framed_section(
                    document, pack, layout_section, frames, border_rules,
                    kv_by_block, kv_box_by_block, decorations,
                    left=left_margin, right=available_right,
                    page_width=width, page_height=height,
                    flow_top=flow_top, page_center=width / 2.0,
                )
                frame_bottoms[section_index] = landed
                continue
```
   The Word section for this branch must be one column: the `framed[...]` truth already routes it through the `reuse_previous_one_column` / `_set_word_columns(..., 1)` path used by `signature`/`paired`/`short` — verify by reading that block; if the branch that sets `render_bounds` keys off `signature/paired/parallel/short` only, add `or frames` to the condition that picks the single-column layout.
4. `frame_bottoms[section_index] = landed` is what the next section's `flow_top` reads (`frame_bottoms.get(section_index - 1, layout.sections[section_index - 1].bbox[3])`), so a footer-only section leaves the flow where it stood.

- [ ] **Step 5: Run the three tests and the docx-layout suite**

Run: `uv run pytest -q tests/test_convert_docx_layout.py`
Expected: PASS (all). If an existing test's document now frames something (a fixture with an item in the top/bottom 6%), read the test: if its fixture models a real corpus shape that today renders correctly, that is a gate false positive — report it and STOP (the gate needs the controller); if the fixture merely happens to put a block near an edge with no placement assertion, the framed output is acceptable and the test's assertion should be checked, not silenced.

- [ ] **Step 6: Corpus gate**

Run: `uv run pytest -q tests/test_docx_layout_fidelity.py`
Expected: no regression on any of the 12 documents (pages, mean_dx, mean_dy, extra_wraps, matched). Report the per-document numbers before/after from the test output and `tests/baselines/*.docx.json`. Do NOT re-pin. tes12 is the document that should move: p2's 'Hal 2 dari 2' and 'Powered by TCPDF' are framed, so pages should drop 3 → 2.

- [ ] **Step 7: Commit**

```bash
git add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
git commit -m "feat: frame the items a section's flow cannot place"
```

---

### Task 4: Phase gate — corpus, held-out, decide, record

**Files:**
- Modify: `tests/baselines/*.docx.json` (re-pin only if kept)
- Modify: `.agents/HANDOFF.md`, `docs/superpowers/specs/2026-09-18-docx-layout-embed-and-frames-design.md` §5.4 and §4.4

**Interfaces:**
- Consumes: `./bin/fidelity-report --holdout` (31 documents, ~10 min), `./bin/docx-baselines`, `uv run pytest -q tests/test_docx_layout_fidelity.py`.

- [ ] **Step 1: Corpus**

Run: `uv run pytest -q tests/test_docx_layout_fidelity.py` — expected 14 passed; then `uv run pytest -q` once (the only expected failure is the pre-existing `test_every_corpus_document_has_a_baseline`).

- [ ] **Step 2: Held-out**

Run: `./bin/fidelity-report --holdout`. Capture the full table. Compare per document against the pre-plan-2 table in the fonts-phase handoff entry (pass rate 8/31 under `matched > 0`; extra_wraps 606). Compute the new pass rate and the sum of extra_wraps; list every document whose `pages` changed.

- [ ] **Step 3: Decide (spec §5.4)**

Kept when the corpus does not regress AND the held-out pass rate rises above 8/31. If kept: `./bin/docx-baselines`, confirm the gate passes against the new baselines, commit `tests/baselines/*.docx.json` as "test: re-pin docx-layout baselines after the frames phase". If NOT kept: report BLOCKED with the numbers — the controller decides; do not revert anything yourself.

- [ ] **Step 4: Removal candidates (spec §4.4)**

Do not remove any gate. For `_paragraph_rows` and the table-anchored `_image_rows`: temporarily disable each in a scratch checkout (`git stash` is NOT allowed on the working tree — use `git worktree add <scratchpad>/cand HEAD`, edit there, run the corpus gate there with `PYTHONPATH=<worktree>/src`) and record whether tes12's numbers stay within the gate with the frames alone. List the result under "Kandidat pencabutan" in the handoff; no code change.

- [ ] **Step 5: Handoff and spec**

Append to `.agents/HANDOFF.md` in the file's style ("# Pembaruan Claude — <date> (fase frame docx-layout)"): what was built per commit, the gate rule and its numbers, corpus and held-out tables before/after, the decision, removal candidates with their measurements, rulings, and what was seen but not done. Amend spec §5.4 with the phase-2 outcome (kept / reverted, with numbers) and §4.4 with the candidates. Commit as "docs: record the frames phase gate".

- [ ] **Step 6: Commit**

```bash
git add tests/baselines/*.docx.json .agents/HANDOFF.md docs/superpowers/specs/2026-09-18-docx-layout-embed-and-frames-design.md
git commit -m "docs: record the frames phase gate"
```
