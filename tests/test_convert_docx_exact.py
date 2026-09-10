import pytest
from docx import Document
from docx.enum.table import WD_ROW_HEIGHT_RULE

from dockit import convert
from dockit.convert import docx_exact
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures

# --- build_grid: pure, isolated unit tests --------------------------------
#
# No PDF/docx objects at all -- hand-built bbox lists only. This is the
# highest-risk, most novel logic in the whole docx-exact feature (see the
# feature brief), so it gets the same isolated-unit-test discipline as
# textlayer._gap_threshold.


def test_build_grid_separates_non_overlapping_regions():
    """Two regions side by side with a real gutter between them must land
    in separate, non-overlapping column ranges -- the grid must never merge
    them into one column just because they're both content."""
    regions = [
        {"bbox": [0, 0, 50, 20], "name": "left"},
        {"bbox": [60, 0, 120, 20], "name": "right"},
    ]
    grid = docx_exact.build_grid(regions, page_width=200, page_height=20)
    assert grid["x_bounds"] == [0, 50, 60, 120, 200]
    assert grid["y_bounds"] == [0, 20]
    by_name = {r["name"]: r for r in grid["regions"]}
    assert by_name["left"]["col_range"] == (0, 1)
    assert by_name["right"]["col_range"] == (2, 3)
    # Disjoint column ranges: the gutter (grid column 1, x in [50, 60)) is
    # claimed by neither region.
    assert by_name["left"]["col_range"][1] <= by_name["right"]["col_range"][0]


def test_the_positioning_grid_zeroes_its_cell_margins(text_pdf, tmp_path):
    """Word's `TableNormal` carries 108 dxa -- 5.4pt -- of left and right
    cell margin. docx_layout's own `_zero_cell_margins` docstring calls
    that "THE measured root cause of the grid converter's text loss" and
    names THIS converter as where it was measured, but the fix only ever
    landed there: docx-exact emitted no `tblCellMar` at all.

    Every cell in this target is a positioning cell, so the margin is not
    merely lost width -- it displaces the text it holds. Measured against
    `example_input/tes2.pdf`: the median horizontal error over 73
    distinctive word anchors was +6.2pt, against a vertical error that
    was already a near-constant -6, i.e. the grid was placing rows
    correctly and pushing every column right by about one cell margin.

    Catches: emitting no `tblCellMar` (the pre-fix state), and setting
    only the side margins while leaving top/bottom to shift rows."""
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-exact", tmp_path / "o.docx")
    document = Document(str(out))
    assert document.tables, "docx-exact always emits a positioning grid"
    for index, table in enumerate(document.tables):
        margins = table._tbl.tblPr.find(qn("w:tblCellMar"))
        assert margins is not None, f"table {index} has no tblCellMar"
        for side in ("top", "start", "bottom", "end"):
            element = margins.find(qn(f"w:{side}"))
            assert element is not None, f"table {index}: no {side} margin"
            assert element.get(qn("w:w")) == "0", (
                f"table {index}: {side} margin is "
                f"{element.get(qn('w:w'))}, expected 0")


def test_resolve_vertical_overlaps_trims_non_adjacent_regions_too():
    """The `tes7` crash, isolated: a wide "spanning" region (its text
    merges two source lines via an embedded newline, so its bbox is the
    union of both) vertically AND horizontally overlaps a column region
    that sits several positions LATER in reading order, with unrelated
    regions from another column in between. The original version of this
    function only ever compared a region to the very next one in the
    list, so this overlap survived all the way to `_apply_grid`, which
    raised `docx-exact: grid cell claimed by more than one region`.

    Catches: reverting to comparing only consecutive regions, which
    leaves `region[0]` and `region[3]` here overlapping."""
    regions = [
        {"bbox": [0, 0, 100, 20], "name": "spanning"},
        {"bbox": [0, 30, 20, 40], "name": "left_unrelated_1"},
        {"bbox": [0, 40, 20, 50], "name": "left_unrelated_2"},
        {"bbox": [60, 15, 90, 25], "name": "right_column"},
    ]
    resolved = docx_exact._resolve_vertical_overlaps(regions)
    by_name = {r["name"]: r for r in resolved}
    spanning_bottom = by_name["spanning"]["bbox"][3]
    assert spanning_bottom <= by_name["right_column"]["bbox"][1]
    # The two, in-between, non-overlapping regions must be untouched.
    assert by_name["left_unrelated_1"]["bbox"] == [0, 30, 20, 40]
    assert by_name["left_unrelated_2"]["bbox"] == [0, 40, 20, 50]


def test_resolve_vertical_overlaps_still_trims_the_adjacent_hairline_case():
    """The original, narrower case this function was built for: a small
    header line's bbox pokes a fraction of a point past the very next
    line's nominal top. Must still work after generalising to check every
    following region, not just the next one."""
    regions = [
        {"bbox": [0, 100, 200, 112.77], "name": "header"},
        {"bbox": [0, 112.18, 200, 130], "name": "title"},
    ]
    resolved = docx_exact._resolve_vertical_overlaps(regions)
    by_name = {r["name"]: r for r in resolved}
    assert by_name["header"]["bbox"] == [0, 100, 200, 112.18]
    assert by_name["title"]["bbox"] == [0, 112.18, 200, 130]


def test_resolve_vertical_overlaps_leaves_side_by_side_content_alone():
    """Two regions that vertically overlap but never share horizontal
    space (genuinely side by side, e.g. two columns on the same row) must
    not be trimmed just because one happens to come later in the list."""
    regions = [
        {"bbox": [0, 0, 40, 20], "name": "left"},
        {"bbox": [0, 25, 40, 35], "name": "unrelated"},
        {"bbox": [60, 5, 100, 15], "name": "right"},
    ]
    resolved = docx_exact._resolve_vertical_overlaps(regions)
    by_name = {r["name"]: r for r in resolved}
    assert by_name["left"]["bbox"] == [0, 0, 40, 20]
    assert by_name["right"]["bbox"] == [60, 5, 100, 15]


def test_build_grid_region_spanning_multiple_cells():
    """A wide region whose span crosses boundaries introduced by OTHER
    regions (in a different row) must cover every grid column it visually
    spans, not just one cell."""
    regions = [
        {"bbox": [0, 0, 100, 10], "name": "wide"},
        {"bbox": [40, 10, 60, 20], "name": "narrow"},
    ]
    grid = docx_exact.build_grid(regions, page_width=100, page_height=20)
    assert grid["x_bounds"] == [0, 40, 60, 100]
    by_name = {r["name"]: r for r in grid["regions"]}
    # "wide" spans x=0..100, i.e. every one of the 3 grid columns.
    assert by_name["wide"]["col_range"] == (0, 3)
    assert by_name["narrow"]["col_range"] == (1, 2)


def test_build_grid_edge_touching_regions():
    """Two regions that share an exact edge (one's x1 == the other's x0)
    must produce exactly one shared boundary, not two near-duplicates a
    fraction of a point apart, and must land in adjacent (not overlapping)
    column ranges."""
    regions = [
        {"bbox": [0, 0, 50, 10], "name": "a"},
        {"bbox": [50, 0, 100, 10], "name": "b"},
    ]
    grid = docx_exact.build_grid(regions, page_width=100, page_height=10)
    assert grid["x_bounds"] == [0, 50, 100]
    by_name = {r["name"]: r for r in grid["regions"]}
    assert by_name["a"]["col_range"] == (0, 1)
    assert by_name["b"]["col_range"] == (1, 2)


def test_build_grid_region_not_reaching_page_edges():
    """A region that doesn't touch any page edge still gets 0 and
    page_width/page_height as outer boundaries, so the grid spans the full
    page -- leaving the margins as their own (empty) grid cells."""
    regions = [{"bbox": [20, 30, 180, 90], "name": "middle"}]
    grid = docx_exact.build_grid(regions, page_width=200, page_height=120)
    assert grid["x_bounds"] == [0, 20, 180, 200]
    assert grid["y_bounds"] == [0, 30, 90, 120]
    region = grid["regions"][0]
    assert region["col_range"] == (1, 2)
    assert region["row_range"] == (1, 2)


def test_build_grid_degenerate_zero_extent_bbox_still_claims_a_cell():
    """A region whose bbox has zero width or height (e.g. a rounding
    collision) must not vanish from the grid -- it should still claim at
    least one grid cell rather than getting a col/row range with 0 span."""
    regions = [{"bbox": [10, 10, 10, 10], "name": "point"}]
    grid = docx_exact.build_grid(regions, page_width=100, page_height=100)
    region = grid["regions"][0]
    c0, c1 = region["col_range"]
    r0, r1 = region["row_range"]
    assert c1 > c0
    assert r1 > r0


def test_build_grid_spans_the_full_page_even_with_no_regions():
    grid = docx_exact.build_grid([], page_width=300, page_height=400)
    assert grid["x_bounds"] == [0, 300]
    assert grid["y_bounds"] == [0, 400]
    assert grid["regions"] == []


# --- ingest-side additive schema (Part A) ---------------------------------


def test_pages_index_carries_page_dimensions(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    for page in manifest["pages_index"]:
        assert page["width"] == pytest.approx(595.28, abs=0.01)
        assert page["height"] == pytest.approx(841.89, abs=0.01)


def test_lattice_table_writes_a_cell_bbox_sidecar(table_pdf, tmp_path):
    manifest = ingest(table_pdf, tmp_path / "dp")
    entry = manifest["tables"][0]
    assert entry["strategy"] == "lattice"
    cell_bbox = DocPack.open(tmp_path / "dp").table_cell_bbox(entry["id"])
    assert cell_bbox is not None
    assert len(cell_bbox) == entry["row_count"]
    assert len(cell_bbox[0]) == entry["cols"]


def test_cell_bbox_is_never_a_manifest_field(table_pdf, tmp_path):
    """The manifest is the small index every agent reads first, and its
    whole value rests on staying a small fraction of the document. Per-cell
    geometry scales with cell count, so it must live in the sidecar ONLY --
    never inline, where it once cost 20x the document's own text."""
    manifest = ingest(table_pdf, tmp_path / "dp")
    assert manifest["tables"]  # sanity: there is a lattice table to check
    for entry in manifest["tables"]:
        assert "cell_bbox" not in entry
    # ...and not smuggled in anywhere else in the manifest either.
    raw = (tmp_path / "dp" / "manifest.json").read_text(encoding="utf-8")
    assert "cell_bbox" not in raw
    # The sidecar sits beside the table's own CSV.
    sidecar = tmp_path / "dp" / "tables" / f"{manifest['tables'][0]['id']}.bbox.json"
    assert sidecar.is_file()


def test_stream_table_sidecar_does_not_change_exact_conversion(
    borderless_table_pdf, tmp_path
):
    manifest = ingest(borderless_table_pdf, tmp_path / "dp")
    entry = manifest["tables"][0]
    assert entry["strategy"] == "stream"
    assert (tmp_path / "dp" / "tables" / f"{entry['id']}.bbox.json").is_file()

    pack = DocPack.open(tmp_path / "dp")
    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")
    document = Document(str(out))
    assert len(document.tables) == 1
    assert not [nested for row in document.tables[0].rows
                for cell in row.cells for nested in cell.tables]
    truth = fixtures.GROUND_TRUTH["borderless_table"]
    for text in truth["header"] + [cell for row in truth["rows"] for cell in row]:
        assert _cell_ranges_by_text(document, text)


def test_table_with_blank_middle_row_keeps_cell_bbox_aligned(
    table_with_blank_row_pdf, tmp_path
):
    """The alignment hazard from the feature brief: tables.py's blank-row
    filter shifts row indices in the CSV, and cell_bbox must be filtered by
    the EXACT same mask or text/bbox silently misalign. Verified here
    against an independent recomputation straight from pdfplumber, not
    against tables.py's own internals."""
    import pdfplumber

    from dockit.ingest import tables as tables_mod

    with pdfplumber.open(table_with_blank_row_pdf) as pdf:
        page = pdf.pages[0]
        raw_table = page.find_tables(table_settings=tables_mod._LATTICE)[0]
        raw_text_rows = [[(c or "").strip() for c in row] for row in raw_table.extract()]
        keep_mask = [any(row) for row in raw_text_rows]
        expected_rows = [row for row, keep in zip(raw_text_rows, keep_mask) if keep]
        expected_bbox = [
            [[round(float(v), 2) for v in cell] if cell is not None else None
             for cell in row.cells]
            for row, keep in zip(raw_table.rows, keep_mask) if keep
        ]

    manifest = ingest(table_with_blank_row_pdf, tmp_path / "dp")
    entry = manifest["tables"][0]
    truth = fixtures.GROUND_TRUTH["table_with_blank_row"]

    assert entry["row_count"] == 3  # header + 2 data rows; blank row dropped
    rows = DocPack.open(tmp_path / "dp").table_rows(entry["id"])
    assert rows == [truth["header"], truth["row1"], truth["row2"]]
    assert rows == expected_rows

    cell_bbox = DocPack.open(tmp_path / "dp").table_cell_bbox(entry["id"])
    assert cell_bbox == expected_bbox
    # The load-bearing check: row2 ("Gadget"/../..) must carry the bbox of
    # the FOURTH physical row (after the blank one), not the blank row's own
    # bbox -- a misaligned filter would put the blank row's y-range here.
    gadget_row_bbox = cell_bbox[2]
    assert gadget_row_bbox[0][1] > cell_bbox[1][0][3]  # top > row1's bottom


def test_table_stub_block_carries_table_id(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    table_block = next(b for b in blocks if b["role"] == "table")
    assert table_block["table_id"] == "p0001_t01"
    # Purely additive -- the old reference text is still there too.
    assert "p0001_t01" in table_block["text"]


# --- end-to-end docx-exact conversion -------------------------------------


def _cell_ranges_by_text(document, needle):
    hits = []
    for t_index, table in enumerate(document.tables):
        for r, row in enumerate(table.rows):
            for c, cell in enumerate(row.cells):
                if needle in cell.text:
                    hits.append((t_index, r, c))
    return hits


def test_docx_exact_is_wired_into_convert_targets():
    assert "docx-exact" in convert.TARGETS


def test_docx_exact_positions_and_separates_regions(docx_exact_pdf, tmp_path):
    ingest(docx_exact_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    manifest = pack.manifest()
    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")

    document = Document(str(out))
    truth = fixtures.GROUND_TRUTH["docx_exact"]
    page = manifest["pages_index"][0]

    assert len(document.sections) == 1
    section = document.sections[0]
    assert section.page_width.pt == pytest.approx(page["width"], abs=0.5)
    assert section.page_height.pt == pytest.approx(page["height"], abs=0.5)
    assert section.top_margin.pt == 0
    assert section.left_margin.pt == 0

    table = document.tables[0]
    # The grid's own columns/rows must sum back to exactly the page size --
    # no implicit margin or slack anywhere in the partition.
    assert sum(c.width.pt for c in table.columns) == pytest.approx(
        page["width"], abs=0.5)
    assert sum(r.height.pt for r in table.rows) == pytest.approx(
        page["height"], abs=0.5)
    for row in table.rows:
        assert row.height_rule == WD_ROW_HEIGHT_RULE.EXACTLY

    heading_hits = _cell_ranges_by_text(document, truth["heading"])
    left_hits = _cell_ranges_by_text(document, "Left block text")
    right_hits = _cell_ranges_by_text(document, "Right block text")
    widget_hits = _cell_ranges_by_text(document, "Widget")
    gadget_hits = _cell_ranges_by_text(document, "Gadget")
    header_hits = _cell_ranges_by_text(document, "Item")

    assert heading_hits and left_hits and right_hits and widget_hits and gadget_hits
    assert header_hits

    # Side-by-side paragraphs must NOT be merged into the same cell/column.
    left_cols = {c for _, _, c in left_hits}
    right_cols = {c for _, _, c in right_hits}
    assert not (left_cols & right_cols)

    # The table (header + 2 rows) sits below both paragraphs and below the
    # heading -- strictly increasing row indices top to bottom.
    heading_row = min(r for _, r, _ in heading_hits)
    para_row = min(r for _, r, _ in left_hits + right_hits)
    header_row = min(r for _, r, _ in header_hits)
    widget_row = min(r for _, r, _ in widget_hits)
    gadget_row = min(r for _, r, _ in gadget_hits)
    assert heading_row < para_row < header_row < widget_row < gadget_row


def test_docx_exact_plain_text_page_has_no_tables_involved(text_pdf, tmp_path):
    """Regression: a page with no tables at all still converts cleanly --
    a pure text grid, one section per page, real content present."""
    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    manifest = pack.manifest()
    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")

    document = Document(str(out))
    assert len(document.sections) == len(manifest["pages_index"]) == 2
    for section, page in zip(document.sections, manifest["pages_index"]):
        assert section.page_width.pt == pytest.approx(page["width"], abs=0.5)
        assert section.page_height.pt == pytest.approx(page["height"], abs=0.5)

    hits = _cell_ranges_by_text(document, fixtures.GROUND_TRUTH["text"]["heading"])
    assert hits
    hits2 = _cell_ranges_by_text(document, fixtures.GROUND_TRUTH["text"]["page2_heading"])
    assert hits2
    # The two headings are on different pages -> different grid tables.
    assert hits[0][0] != hits2[0][0]


def test_docx_exact_stream_table_falls_back_to_nested_table(tmp_path):
    """A legacy/manual stream table with no optional per-cell geometry must
    fall back to one region for the whole table, rendered as a plain nested
    Word table, without crashing -- and its content must still be present,
    even though it isn't per-cell positioned."""
    pack = DocPack.create(tmp_path / "dp")
    blocks = [
        {"id": "p0001_b01", "page": 1, "bbox": [10.0, 10.0, 100.0, 30.0],
         "role": "body", "text": "Above the table",
         "font": {"name": "Helvetica", "size": 11.0}, "order": 0},
        {"id": "p0001_b02", "page": 1, "bbox": [10.0, 40.0, 200.0, 100.0],
         "role": "table", "text": "[table p0001_t01 -- see tables/p0001_t01.csv]",
         "font": {"name": "", "size": 0.0}, "table_id": "p0001_t01", "order": 1},
    ]
    pack.write_page(1, "", blocks)
    pack.write_table("p0001_t01", [["A", "B"], ["1", "2"]])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None, "width": 300.0, "height": 300.0}],
        tables=[{"id": "p0001_t01", "page": 1, "row_count": 2, "cols": 2,
                 "header": ["A", "B"], "strategy": "stream", "confidence": 0.6,
                 "continues": None, "suspect": None}]))
    # Deliberately no sidecar write: this models an old-v4 or hand-built
    # docpack and puts the table on the compatibility fallback path.

    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")
    document = Document(str(out))
    assert len(document.sections) == 1
    assert len(document.tables) == 1  # only the outer grid is a top-level table

    nested_texts = []
    for row in document.tables[0].rows:
        for cell in row.cells:
            for nested in cell.tables:
                nested_texts.append([[c.text for c in r.cells] for r in nested.rows])
    assert ["A", "B"] in [r for rows in nested_texts for r in rows]
    assert ["1", "2"] in [r for rows in nested_texts for r in rows]


def test_docx_exact_reads_per_cell_geometry_from_the_sidecar(
    table_with_blank_row_pdf, tmp_path
):
    """The move to a sidecar must not silently demote docx-exact to its
    no-geometry fallback. Proven positively (real per-cell regions, whose
    grid positions agree with the sidecar's own bboxes) AND negatively (no
    nested table anywhere -- the fallback's signature).
    """
    ingest(table_with_blank_row_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    cell_bbox = pack.table_cell_bbox("p0001_t01")
    assert cell_bbox  # precondition: the sidecar is the only source here
    assert "cell_bbox" not in (pack.table_entry("p0001_t01") or {})

    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")
    document = Document(str(out))

    # Negative: the fallback builds a NESTED table inside a grid cell. Only
    # the one per-page grid table may exist.
    assert len(document.tables) == 1
    assert not [nested for row in document.tables[0].rows
                for cell in row.cells for nested in cell.tables]

    # Positive: every cell landed in the Word grid row/column whose own
    # boundary is that cell's sidecar bbox top-left corner. Positions are
    # computed from the grid rather than searched for by text -- substring
    # matching would find "1" inside "10.00".
    page = pack.manifest()["pages_index"][0]
    grid = docx_exact.build_grid(docx_exact._page_regions(pack, 1),
                                 page["width"], page["height"])
    truth = fixtures.GROUND_TRUTH["table_with_blank_row"]
    rows_text = pack.table_rows("p0001_t01")
    assert rows_text == [truth["header"], truth["row1"], truth["row2"]]
    word_rows = list(document.tables[0].rows)
    checked = 0
    for ri, bbox_row in enumerate(cell_bbox):
        for ci, cell_bb in enumerate(bbox_row):
            if cell_bb is None:
                continue
            r = docx_exact._nearest_index(cell_bb[1], grid["y_bounds"])
            c = docx_exact._nearest_index(cell_bb[0], grid["x_bounds"])
            # Boundaries are rounded to 1dp before dedup, hence the tolerance.
            assert grid["y_bounds"][r] == pytest.approx(cell_bb[1], abs=0.1)
            assert grid["x_bounds"][c] == pytest.approx(cell_bb[0], abs=0.1)
            assert word_rows[r].cells[c].text == rows_text[ri][ci]
            checked += 1
    assert checked == 9  # 3 rows x 3 cols, blank row already dropped

    # Sanity that the check above discriminates: the blank physical row's
    # own y-band carries no text, so the geometry really is per-cell and
    # not one big block.
    blank_row = docx_exact._nearest_index(88.35, grid["y_bounds"])
    assert all(not cell.text for cell in word_rows[blank_row].cells)


def test_docx_exact_uses_an_old_docpacks_inline_cell_bbox(tmp_path):
    """Backward compatibility (see DocPack.table_cell_bbox): a docpack
    ingested before the sidecar existed carries `cell_bbox` inline on its
    manifest table entry. It must keep full per-cell positioning -- real
    per-cell regions, no nested-table fallback -- rather than being
    silently demoted. Built from an old-shaped manifest directly, since
    current ingest can no longer produce one."""
    cell_bbox = [[[0.0, 40.0, 100.0, 60.0], [100.0, 40.0, 200.0, 60.0]],
                 [[0.0, 60.0, 100.0, 80.0], [100.0, 60.0, 200.0, 80.0]]]
    rows_text = [["Item", "Qty"], ["Widget", "3"]]

    pack = DocPack.create(tmp_path / "dp")
    blocks = [
        {"id": "p0001_b01", "page": 1, "bbox": [10.0, 10.0, 100.0, 30.0],
         "role": "body", "text": "Above the table",
         "font": {"name": "Helvetica", "size": 11.0}, "order": 0},
        {"id": "p0001_b02", "page": 1, "bbox": [0.0, 40.0, 200.0, 80.0],
         "role": "table", "text": "[table p0001_t01 -- see tables/p0001_t01.csv]",
         "font": {"name": "", "size": 0.0}, "table_id": "p0001_t01", "order": 1},
    ]
    pack.write_page(1, "", blocks)
    pack.write_table("p0001_t01", rows_text)
    # Deliberately NO write_table_cell_bbox: the old inline field is the
    # only source of geometry in this docpack.
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None, "width": 300.0, "height": 300.0}],
        tables=[{"id": "p0001_t01", "page": 1, "row_count": 2, "cols": 2,
                 "header": ["Item", "Qty"], "strategy": "lattice",
                 "confidence": 0.9, "continues": None, "adjacent": None,
                 "suspect": None, "cell_bbox": cell_bbox}]))
    assert not list((tmp_path / "dp" / "tables").glob("*.bbox.json"))

    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")
    document = Document(str(out))

    # Per-cell, not the fallback: one grid table, no nested table in it.
    assert len(document.tables) == 1
    assert not [nested for row in document.tables[0].rows
                for cell in row.cells for nested in cell.tables]
    # Each cell in its own grid cell, laid out per its inline bbox: the two
    # columns are distinct columns, the two rows distinct rows.
    positions = {text: _cell_ranges_by_text(document, text)[0]
                 for row in rows_text for text in row}
    assert positions["Item"][2] != positions["Qty"][2]      # distinct columns
    assert positions["Item"][1] != positions["Widget"][1]   # distinct rows
    assert positions["Item"][1] < positions["Widget"][1]    # header on top


def test_docx_exact_requires_page_dimensions(tmp_path):
    """An older docpack (predating Part A.1) whose pages_index entries lack
    width/height must raise a clean BAD_INPUT, not a raw crash."""
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None}],
        tables=[]))

    with pytest.raises(DockitError) as caught:
        convert.run(pack, "docx-exact", tmp_path / "o.docx")
    assert caught.value.code == "BAD_INPUT"


# --- Finding 1: paragraph spacing must be reset, not inherited from the ---
# --- blank Document() template's docDefaults ------------------------------


def test_fill_cell_resets_paragraph_spacing_to_single_and_zero():
    """Reviewer finding: the blank `Document()` template's docDefaults apply
    10pt trailing space + 1.15x line spacing to any paragraph that doesn't
    explicitly override it, and every grid row uses
    WD_ROW_HEIGHT_RULE.EXACTLY (a hard height that CLIPS overflow rather
    than growing) -- so an unreset paragraph in a tightly-sized multi-line
    cell is a real clipping risk. `_fill_cell` must explicitly set
    space_before/space_after to 0 and line_spacing to single (1.0) on every
    paragraph it fills, not rely on inherited defaults.

    Checked directly on the python-docx object model rather than an
    end-to-end conversion: `paragraph_format.space_before` reads back
    |None| when nothing was ever set on the paragraph (i.e. it would be
    silently inheriting the docDefaults) and only reads back an explicit
    Length/float when this code path itself set it -- so a passing
    assertion here can only mean the reset genuinely happened, not that a
    template default happened to match.
    """
    from docx import Document
    from docx.shared import Pt

    document = Document()
    table = document.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)

    region = {"kind": "text",
              "payload": {"text": "Two lines\nof heading text", "font_name": "",
                          "font_size": 8.0, "bold": True}}
    docx_exact._fill_cell(cell, region)

    paragraph = cell.paragraphs[0]
    pf = paragraph.paragraph_format
    assert pf.space_before == Pt(0)
    assert pf.space_after == Pt(0)
    assert pf.line_spacing == 1.0

    # Also confirm this is an explicit override in the raw XML, not just an
    # object-model illusion -- a <w:spacing> element with before/after/line
    # actually present on this paragraph's pPr, not inherited from styles.xml.
    xml = paragraph._p.xml
    assert "<w:spacing" in xml
    assert 'w:before="0"' in xml
    assert 'w:after="0"' in xml


def test_fill_cell_untouched_paragraph_would_inherit_docdefaults():
    """Control for the test above: WITHOUT the reset, a freshly-added
    paragraph+run in a blank `Document()` template reads back
    space_before/space_after/line_spacing as unset (|None|) on the object
    model -- proving those values in the test above come from _fill_cell's
    own reset, not from python-docx always reporting zero/single by
    default."""
    from docx import Document

    document = Document()
    table = document.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)
    paragraph = cell.paragraphs[0]
    paragraph.add_run("untouched")

    pf = paragraph.paragraph_format
    assert pf.space_before is None
    assert pf.space_after is None
    assert pf.line_spacing is None


def test_fill_cell_table_kind_resets_nested_table_paragraph_spacing():
    """Re-review finding: the fix above only covered the direct per-cell
    text path. `_fill_cell`'s `kind == "table"` branch (the
    stream-strategy nested-fallback path used when a table has no
    cell_bbox) builds a nested Word table and fills its cells via
    `nested_cell.text = text`, which -- before this test's fix -- created
    paragraphs with NO spacing reset at all. The outer grid cell hosting
    that nested table is still WD_ROW_HEIGHT_RULE.EXACTLY, so a
    multi-line nested-cell paragraph is exactly the same clipping risk
    Finding 1 was meant to eliminate.

    Checked by descending into `cell.tables`, NOT just `cell.paragraphs`
    (the outer grid cell's own paragraph list is empty here -- all the
    content lives inside the nested table) -- that limitation in the
    prior test suite's assertions is exactly how this gap went unnoticed.
    """
    from docx import Document
    from docx.shared import Pt

    document = Document()
    table = document.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)

    region = {"kind": "table",
              "payload": {"rows": [["row one\nline two of row one", "B"],
                                    ["1", "2"]]}}
    docx_exact._fill_cell(cell, region)

    assert cell.paragraphs == [] or all(not p.text for p in cell.paragraphs)
    assert len(cell.tables) == 1
    nested = cell.tables[0]
    checked = 0
    for row in nested.rows:
        for nested_cell in row.cells:
            for paragraph in nested_cell.paragraphs:
                pf = paragraph.paragraph_format
                assert pf.space_before == Pt(0)
                assert pf.space_after == Pt(0)
                assert pf.line_spacing == 1.0
                checked += 1
    assert checked > 0  # sanity: the loop actually found real cells
    # Verified directly against python-docx: `_Cell.text = text` (used by
    # this branch) always produces exactly one paragraph/run per cell --
    # an embedded "\n" becomes a <w:br/> line break *within* that run, not
    # a second paragraph. So resetting every paragraph in the loop above
    # (rather than assuming exactly one) is defensive-but-correct, and
    # this fixture's embedded newline is exercised as a line break, not a
    # second paragraph.
    assert all(len(nc.paragraphs) == 1 for row in nested.rows for nc in row.cells)


def test_docx_exact_end_to_end_cell_paragraphs_have_reset_spacing(
    docx_exact_pdf, tmp_path
):
    """End-to-end: every text-bearing paragraph in a real converted
    docx-exact grid table has the spacing reset applied, not just the
    isolated _fill_cell unit above."""
    from docx.shared import Pt

    ingest(docx_exact_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")

    document = Document(str(out))
    checked = 0
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    if not paragraph.text:
                        continue
                    pf = paragraph.paragraph_format
                    assert pf.space_before == Pt(0)
                    assert pf.space_after == Pt(0)
                    assert pf.line_spacing == 1.0
                    checked += 1
    assert checked > 0  # sanity: the loop actually found real text cells


def test_docx_exact_row_height_roughly_fits_its_font_size(docx_exact_pdf, tmp_path):
    """Sanity check (not pixel-perfect Word-rendering verification, which
    isn't feasible in an automated test): the heading region's own grid row
    must be at least tall enough for one line of its own font size. This
    doesn't re-verify Word's rendering, only that the row-height sizing
    this feature already does isn't wildly inconsistent with the content
    it's sizing for -- the actual clipping-risk root cause is the spacing
    reset verified above."""
    truth = fixtures.GROUND_TRUTH["docx_exact"]
    ingest(docx_exact_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")

    document = Document(str(out))
    heading_hits = _cell_ranges_by_text(document, truth["heading"])
    assert heading_hits
    t_index, r, _ = heading_hits[0]
    table = document.tables[t_index]
    row_height_pt = table.rows[r].height.pt
    # The heading was drawn at 18pt Helvetica-Bold, one line -- a single-line
    # row must be at least (roughly) one font-size tall.
    assert row_height_pt >= 18.0 * 0.9


# --- Finding 2: large per-cell tables must not be quadratic in row count --


def test_docx_exact_large_lattice_table_completes_quickly(tmp_path):
    """Root-cause perf fix for Finding 2: `_apply_grid` used to call
    `table.cell(r, c)` per region, which rebuilds python-docx's full-table
    `_cells` list (walking every <w:tc> in the WHOLE table, accounting for
    gridSpan/vMerge) on every single call -- O(total_cells) per call, so a
    table with one region per real cell (this feature's whole design) was
    O(regions * total_cells), measured at ~O(rows^2): 1.45s/5.79s/13.34s at
    455/910/1365 per-cell regions. Building `list(table.rows)` once and
    indexing `row.cells[c]` (which only walks ONE row's own <w:tc>
    elements) turns this into ~O(regions * cols) -- effectively linear
    since column count doesn't grow with table size.

    This table (300 rows x 3 cols = 900 regions) is in the same ballpark as
    the reviewer's 910-region case. 5s is a generous bound, loose enough not
    to flake on a slow CI box, while still failing hard on a reintroduced
    quadratic regression (which took ~5-6s at this exact region count
    before this fix, and only gets worse from there).
    """
    import time

    n_rows, n_cols = 300, 3
    col_w, row_h = 100.0, 20.0
    page_w, page_h = n_cols * col_w, n_rows * row_h + 40.0

    cell_bbox = []
    table_rows_text = []
    for r in range(n_rows):
        top = 40.0 + r * row_h
        bottom = top + row_h
        row_bbox = []
        row_text = []
        for c in range(n_cols):
            x0 = c * col_w
            x1 = x0 + col_w
            row_bbox.append([x0, top, x1, bottom])
            row_text.append(f"r{r}c{c}")
        cell_bbox.append(row_bbox)
        table_rows_text.append(row_text)

    pack = DocPack.create(tmp_path / "dp")
    blocks = [
        {"id": "p0001_b01", "page": 1, "bbox": [10.0, 5.0, 200.0, 30.0],
         "role": "body", "text": "Ledger",
         "font": {"name": "Helvetica", "size": 11.0}, "order": 0},
        {"id": "p0001_b02", "page": 1, "bbox": [0.0, 40.0, page_w, page_h],
         "role": "table", "text": "[table p0001_t01 -- see tables/p0001_t01.csv]",
         "font": {"name": "", "size": 0.0}, "table_id": "p0001_t01", "order": 1},
    ]
    pack.write_page(1, "", blocks)
    pack.write_table("p0001_t01", table_rows_text)
    pack.write_table_cell_bbox("p0001_t01", cell_bbox)
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None, "width": page_w, "height": page_h}],
        tables=[{"id": "p0001_t01", "page": 1, "row_count": n_rows, "cols": n_cols,
                 "header": table_rows_text[0], "strategy": "lattice", "confidence": 0.9,
                 "continues": None, "suspect": None}]))

    t0 = time.time()
    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")
    elapsed = time.time() - t0
    assert elapsed < 5.0, (
        f"docx-exact took {elapsed:.2f}s for a {n_rows}x{n_cols} "
        f"({n_rows * n_cols}-region) table -- looks like the O(rows^2) "
        f"per-cell-region regression is back")

    document = Document(str(out))
    assert _cell_ranges_by_text(document, "r0c0")
    assert _cell_ranges_by_text(document, f"r{n_rows - 1}c{n_cols - 1}")


# --- Finding 3: two regions must never silently claim the same grid cell --


def test_apply_grid_raises_on_overlapping_regions():
    """Defense-in-depth, not reachable via any real current code path (each
    table's regions are cleanly scoped by table_id/cell_bbox and never
    overlap) -- but if two regions' row/col ranges ever DO genuinely
    overlap, `_apply_grid` must raise a loud internal error rather than
    silently concatenating both regions' text into one merged cell with no
    separator."""
    from docx import Document

    document = Document()
    grid = {
        "x_bounds": [0, 50, 100],
        "y_bounds": [0, 20],
        "regions": [
            {"bbox": [0, 0, 100, 20], "kind": "text", "col_range": (0, 2),
             "row_range": (0, 1),
             "payload": {"text": "first", "font_name": "", "font_size": None,
                         "bold": False}},
            {"bbox": [0, 0, 50, 20], "kind": "text", "col_range": (0, 1),
             "row_range": (0, 1),
             "payload": {"text": "second", "font_name": "", "font_size": None,
                         "bold": False}},
        ],
    }
    with pytest.raises(AssertionError):
        docx_exact._apply_grid(document, grid)


# --- Task 5: font enrichment reaches docx-exact's text and table regions --


def test_text_region_prefers_family_over_subset_prefixed_name():
    """Fix-round replacement for a prior test of the same name that used
    `heading_prose_table_pdf`: that fixture is fpdf2's base-14 `helvetica`,
    which is never subset-embedded, so `fonts.describe()` derives a
    `family` identical to `name` for it -- the `"+" not in name` assertion
    passed identically whether `_text_region` read `font["family"]` or the
    old `font["name"]`, giving zero regression protection for the actual
    bug (a real subset-prefixed name, e.g. "BAAAAA+LiberationSerif", being
    fed to Word verbatim). This drives `_text_region` directly with a block
    whose `name`/`family` genuinely differ, so it fails against the
    pre-fix behaviour (`family` reads back "BAAAAA+LiberationSerif")."""
    from dockit.convert import docx_exact

    block = {"bbox": [0, 0, 10, 10], "text": "x",
             "font": {"name": "BAAAAA+LiberationSerif", "family": "LiberationSerif",
                      "size": 11, "bold": None, "italic": None}}
    assert docx_exact._text_region(block)["payload"]["font_name"] == "LiberationSerif"


def test_docx_exact_table_cells_use_the_table_font(table_pdf,
                                                   tmp_path):
    """Table-cell regions used to hard-code font_name ""/font_size None, so
    every cell rendered in Word's default face. They now carry the table's
    measured body font, and the first row its header font."""
    from dockit.convert import docx_exact
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]
    regions = docx_exact._page_regions(pack, 1)

    cells = [r for r in regions if r["kind"] == "text"
             and r["payload"].get("cell_row") is not None]
    assert cells, "fixture should produce per-cell regions"
    header_cells = [r for r in cells if r["payload"]["cell_row"] == 0]
    body_cells = [r for r in cells if r["payload"]["cell_row"] > 0]
    assert header_cells and body_cells
    for region in header_cells:
        assert region["payload"]["font_name"] == entry["header_font"]["family"]
        assert region["payload"]["bold"] is True
    for region in body_cells:
        assert region["payload"]["font_name"] == entry["font"]["family"]
        assert region["payload"]["bold"] is False


# --- Fix round: unknown bold/italic must stay None, never become False ----


def test_text_region_preserves_unknown_bold_and_italic_as_none():
    """An OCR-derived block (or any block whose weight/slant is genuinely
    unknown) reports `bold`/`italic` as `None` by design (see
    docx.py._apply_font's own docstring). `_text_region` used to collapse
    that through `bool(None) == False`, writing an explicit "not bold"/
    "not italic" onto the payload -- indistinguishable downstream from a
    real measurement. The payload must carry `None` through unchanged."""
    from dockit.convert import docx_exact

    block = {"bbox": [0, 0, 10, 10], "text": "x",
             "font": {"name": "Helvetica", "family": "Helvetica",
                      "size": 11, "bold": None, "italic": None}}
    payload = docx_exact._text_region(block)["payload"]
    assert payload["bold"] is None
    assert payload["italic"] is None


def test_fill_cell_leaves_run_bold_and_italic_unset_when_unknown():
    """Pins the corrected behaviour end to end: a payload with `bold`/
    `italic` of `None` (unknown, not "measured as not-bold") must leave
    `run.font.bold`/`run.font.italic` as `None` -- i.e. `_fill_cell` must
    not write an unconditional `bool(None)` onto the run, which would be
    indistinguishable from Word's own inherited default being overridden
    with an explicit "not bold"."""
    from docx import Document

    document = Document()
    table = document.add_table(rows=1, cols=1)
    cell = table.cell(0, 0)

    region = {"kind": "text",
              "payload": {"text": "unknown weight", "font_name": "",
                          "font_size": None, "bold": None, "italic": None}}
    docx_exact._fill_cell(cell, region)

    run = cell.paragraphs[0].runs[0]
    assert run.font.bold is None
    assert run.font.italic is None


def test_stream_table_nested_cells_carry_the_table_font(tmp_path):
    """The stream-table nested fallback must apply the measured fonts too.

    Task 5 stopped table cells discarding their font -- but only on the
    lattice/per-cell path. A table with no per-cell geometry renders as
    one nested Word table, and that branch set text and paragraph spacing
    and nothing else, so every face was silently dropped. Such a table
    has the same two scalars as any other (`tables._font_of` runs
    whatever the strategy, and `header_bbox` has a stream fallback
    precisely so `header_font` exists), and `docx.py` already applied
    them -- this pins the two converters agreeing.

    Same hand-built, sidecar-less docpack as
    test_docx_exact_stream_table_falls_back_to_nested_table, with the two
    font scalars filled in and deliberately DIFFERENT (bold header over
    plain body), so applying the body font to row 0 would be caught.
    """
    pack = DocPack.create(tmp_path / "dp")
    blocks = [
        {"id": "p0001_b01", "page": 1, "bbox": [10.0, 40.0, 200.0, 100.0],
         "role": "table", "text": "[table p0001_t01 -- see tables/p0001_t01.csv]",
         "font": {"name": "", "size": 0.0}, "table_id": "p0001_t01", "order": 0},
    ]
    pack.write_page(1, "", blocks)
    pack.write_table("p0001_t01", [["A", "B"], ["1", "2"]])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None, "width": 300.0, "height": 300.0}],
        tables=[{"id": "p0001_t01", "page": 1, "row_count": 2, "cols": 2,
                 "header": ["A", "B"], "strategy": "stream", "confidence": 0.6,
                 "continues": None, "suspect": None,
                 "font": {"name": "AAAAAA+LiberationSerif", "size": 9.0,
                          "family": "LiberationSerif", "bold": False,
                          "italic": False, "color": "#000000"},
                 "header_font": {"name": "AAAAAA+LiberationSerif-Bold",
                                 "size": 10.0, "family": "LiberationSerif",
                                 "bold": True, "italic": False,
                                 "color": "#000000"}}]))

    from docx.shared import Pt

    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")
    document = Document(str(out))
    nested = [t for row in document.tables[0].rows for cell in row.cells
              for t in cell.tables]
    assert len(nested) == 1, "the table renders as one nested table"
    table = nested[0]

    header_runs = [run for cell in table.rows[0].cells
                   for paragraph in cell.paragraphs for run in paragraph.runs]
    body_runs = [run for row in table.rows[1:] for cell in row.cells
                 for paragraph in cell.paragraphs for run in paragraph.runs]
    assert len(header_runs) == 2 and len(body_runs) == 2
    for run in header_runs:
        # The PARSED family, never the subset-prefixed raw name.
        assert run.font.name == "LiberationSerif"
        assert run.font.bold is True
        assert run.font.size == Pt(10.0)
    for run in body_runs:
        assert run.font.name == "LiberationSerif"
        assert run.font.bold is False
        assert run.font.size == Pt(9.0)


def test_stream_table_payload_survives_a_docpack_with_no_font():
    """A docpack written before font enrichment carries no `font` on its
    table entries. The nested path must then set nothing at all rather
    than crash or fabricate a face."""
    from docx import Document

    document = Document()
    cell = document.add_table(rows=1, cols=1).cell(0, 0)
    region = {"kind": "table",
              "payload": {"rows": [["A", "B"], ["1", "2"]]}}
    docx_exact._fill_cell(cell, region)

    runs = [run for row in cell.tables[0].rows for c in row.cells
            for paragraph in c.paragraphs for run in paragraph.runs]
    assert runs
    for run in runs:
        assert run.font.name is None
        assert run.font.bold is None
        assert run.font.size is None
