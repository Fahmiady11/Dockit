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


def test_lattice_table_manifest_entry_carries_cell_bbox(table_pdf, tmp_path):
    manifest = ingest(table_pdf, tmp_path / "dp")
    entry = manifest["tables"][0]
    assert entry["strategy"] == "lattice"
    assert entry["cell_bbox"] is not None
    assert len(entry["cell_bbox"]) == entry["row_count"]
    assert len(entry["cell_bbox"][0]) == entry["cols"]


def test_stream_table_manifest_entry_has_no_cell_bbox(borderless_table_pdf, tmp_path):
    manifest = ingest(borderless_table_pdf, tmp_path / "dp")
    entry = manifest["tables"][0]
    assert entry["strategy"] == "stream"
    assert entry.get("cell_bbox") is None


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

    assert entry["cell_bbox"] == expected_bbox
    # The load-bearing check: row2 ("Gadget"/../..) must carry the bbox of
    # the FOURTH physical row (after the blank one), not the blank row's own
    # bbox -- a misaligned filter would put the blank row's y-range here.
    gadget_row_bbox = entry["cell_bbox"][2]
    assert gadget_row_bbox[0][1] > entry["cell_bbox"][1][0][3]  # top > row1's bottom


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
    """A table entry with no cell_bbox (stream-strategy, or an older-shaped
    manifest entry) must fall back to one region for the whole table,
    rendered as a plain nested Word table, without crashing -- and its
    content must still be present, even though it isn't per-cell
    positioned."""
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
                 "continues": None, "suspect": None, "cell_bbox": None}]))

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
