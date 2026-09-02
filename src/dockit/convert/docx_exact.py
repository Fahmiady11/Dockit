"""docpack -> position-precise Word (``--to docx-exact``).

Builds a coordinate-compression grid table per page: an invisible Word table
whose row/column boundaries are the union of every content region's edges on
that page. Each text block or table cell is merged across the grid cells its
own bbox spans, then filled with its own text/font -- reproducing the SOURCE
PDF's on-page positions and (as closely as Word allows) fonts using only
python-docx's public, documented API. Deliberately NOT floating/DrawingML
shapes and NOT raw OOXML injection (both were considered and rejected --
see the feature brief), and NOT a rasterized background image: this
converter is purely data-driven from the docpack (blocks.json, tables/*.csv,
the manifest) and never re-opens the original PDF.

Font substitution is an accepted, disclosed limitation: font name/size are
passed through as-is, and Word will substitute if the exact font isn't
installed wherever the file is later opened.
"""

from pathlib import Path

from .. import backends
from ..errors import DockitError

_BOUND_ROUND = 1     # decimal places boundaries are rounded to before dedup


def _round_bound(value: float) -> float:
    return round(float(value), _BOUND_ROUND)


def _nearest_index(value: float, bounds: list[float]) -> int:
    """Index of the bound in `bounds` nearest to `value`.

    Matching by nearest value rather than exact equality tolerates the
    ordinary float noise between a region's edge and the boundary it should
    land on (both were rounded the same way when the boundary list was
    built, so in practice they already agree exactly -- this guards the
    case where they don't).
    """
    value = _round_bound(value)
    return min(range(len(bounds)), key=lambda i: abs(bounds[i] - value))


def build_grid(regions: list[dict], page_width: float, page_height: float) -> dict:
    """Partition a page into a grid from the union of every region's edges.

    Pure and PDF/docx-independent -- takes and returns plain dicts/lists,
    no pdfplumber or python-docx objects involved, so it is directly unit-
    testable on hand-built bboxes alone. This is the highest-risk, most
    novel logic in the whole feature (see the feature brief), given the
    same isolated-unit-test discipline as textlayer._gap_threshold.

    `regions` is a list of dicts, each at minimum
    ``{"bbox": [x0, top, x1, bottom], ...}`` (PDF points, top-down -- this
    codebase's established convention everywhere else). Any extra keys on a
    region (e.g. "kind"/"payload") are carried through untouched onto the
    copy returned in the result.

    Returns ``{"x_bounds": [...], "y_bounds": [...], "regions": [...]}``:
      - x_bounds / y_bounds: the sorted, deduplicated union of every
        region's x0/x1 (resp. top/bottom), PLUS 0 and page_width (resp.
        page_height) so the grid always spans the full page even when no
        region reaches an edge. Every boundary is rounded to 1 decimal
        place before dedup, so ordinary float noise between two "equal"
        edges does not produce two near-duplicate boundaries a point apart.
      - regions: a copy of the input list, each with a "col_range" and
        "row_range" added -- a half-open ``(lo, hi)`` index pair into
        x_bounds/y_bounds. A region spanning grid columns 0 and 1 (i.e. the
        cells [x_bounds[0], x_bounds[1]) and [x_bounds[1], x_bounds[2]))
        gets col_range (0, 2).

    This partitions the page into ``(len(y_bounds)-1) x (len(x_bounds)-1)``
    grid cells; the caller builds the actual Word table from that.
    """
    xs = {_round_bound(0.0), _round_bound(page_width)}
    ys = {_round_bound(0.0), _round_bound(page_height)}
    for region in regions:
        x0, top, x1, bottom = region["bbox"]
        xs.add(_round_bound(x0))
        xs.add(_round_bound(x1))
        ys.add(_round_bound(top))
        ys.add(_round_bound(bottom))
    x_bounds = sorted(xs)
    y_bounds = sorted(ys)

    out_regions = []
    for region in regions:
        x0, top, x1, bottom = region["bbox"]
        c0 = _nearest_index(x0, x_bounds)
        c1 = _nearest_index(x1, x_bounds)
        r0 = _nearest_index(top, y_bounds)
        r1 = _nearest_index(bottom, y_bounds)
        # A degenerate (zero-width/height, or two edges that rounded onto
        # the same boundary) region would otherwise claim no grid cell at
        # all -- widen it to its immediate next boundary instead of
        # silently dropping its content.
        if c1 <= c0:
            c1 = min(c0 + 1, len(x_bounds) - 1)
        if r1 <= r0:
            r1 = min(r0 + 1, len(y_bounds) - 1)
        merged = dict(region)
        merged["col_range"] = (c0, c1)
        merged["row_range"] = (r0, r1)
        out_regions.append(merged)
    return {"x_bounds": x_bounds, "y_bounds": y_bounds, "regions": out_regions}


# --- region gathering (docpack -> plain region dicts for build_grid) ------


def _stub_region(block: dict) -> dict:
    """Fallback when a table stub block cannot be resolved to any real
    table data (no table_id at all, or the table_id names no known
    table/CSV -- e.g. a hand-built or corrupted docpack). Keeps the stub's
    own short reference text visible as an ordinary text region rather than
    silently dropping the block."""
    font = block.get("font") or {}
    name = font.get("name") or ""
    return {"bbox": block["bbox"], "kind": "text",
            "payload": {"text": block.get("text", ""), "font_name": name,
                        "font_size": font.get("size") or None,
                        "bold": "bold" in name.lower()}}


def _text_region(block: dict) -> dict:
    font = block.get("font") or {}
    name = font.get("name") or ""
    return {"bbox": block["bbox"], "kind": "text",
            "payload": {"text": block.get("text", ""), "font_name": name,
                        "font_size": font.get("size") or None,
                        "bold": "bold" in name.lower()}}


def _table_regions(pack, block: dict) -> list[dict]:
    table_id = block.get("table_id")
    if not table_id:
        return [_stub_region(block)]
    entry = pack.table_entry(table_id)
    cell_bbox = entry.get("cell_bbox") if entry else None
    if cell_bbox:
        try:
            rows_text = pack.table_rows(table_id)
        except DockitError:
            return [_stub_region(block)]
        regions = []
        for ri, bbox_row in enumerate(cell_bbox):
            if ri >= len(rows_text):
                continue
            text_row = rows_text[ri]
            for ci, cell_bb in enumerate(bbox_row):
                if cell_bb is None or ci >= len(text_row):
                    continue
                # Cell text carries no font metadata (cell_bbox is bbox-only)
                # -- Word's document default font is used for these cells.
                regions.append({"bbox": cell_bb, "kind": "text",
                                "payload": {"text": text_row[ci], "font_name": "",
                                            "font_size": None, "bold": False}})
        return regions or [_stub_region(block)]
    # stream-strategy table (or an older docpack shape): no per-cell bboxes
    # -- one region for the whole table, rendered as an ordinary nested
    # Word table (same construction as to_docx's bordered table) inside
    # whatever single grid cell this region occupies. Accepted lower-
    # fidelity fallback specific to already-distrusted stream tables.
    try:
        rows_text = pack.table_rows(table_id)
    except DockitError:
        return [_stub_region(block)]
    if not rows_text:
        return [_stub_region(block)]
    return [{"bbox": block["bbox"], "kind": "table", "payload": {"rows": rows_text}}]


def _page_regions(pack, page_no: int) -> list[dict]:
    regions = []
    for block in pack.page_blocks(page_no):
        if block["role"] == "table":
            regions.extend(_table_regions(pack, block))
        else:
            regions.append(_text_region(block))
    return regions


# --- Word table construction (docx-side, needs python-docx) ---------------


def _apply_grid(document, grid: dict) -> None:
    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.shared import Pt

    x_bounds, y_bounds = grid["x_bounds"], grid["y_bounds"]
    n_cols = max(len(x_bounds) - 1, 1)
    n_rows = max(len(y_bounds) - 1, 1)
    table = document.add_table(rows=n_rows, cols=n_cols)
    # No `.style` is assigned -- a freshly created table with no explicit
    # style carries no <w:tblStyle> or border XML at all (verified by
    # inspecting the generated XML directly), and Word's own default table
    # look for such a table is borderless. That is exactly the invisible
    # positioning grid this feature needs, achieved via the public API with
    # no low-level border-removal XML required. "Table Grid" (bordered) is
    # used deliberately below for the stream-fallback NESTED table, matching
    # to_docx's existing bordered-table convention for genuine tabular data.
    table.autofit = False

    col_widths = [x_bounds[i + 1] - x_bounds[i] for i in range(len(x_bounds) - 1)]
    row_heights = [y_bounds[i + 1] - y_bounds[i] for i in range(len(y_bounds) - 1)]
    for c, width in enumerate(col_widths):
        table.columns[c].width = Pt(width)
        # python-docx quirk, verified empirically: setting a Column's width
        # does NOT propagate to already-created cells -- each _Cell keeps
        # reporting the template's default column width until its OWN
        # `.width` is set. Both must be set for the grid to actually take
        # the intended widths.
        for row in table.rows:
            row.cells[c].width = Pt(width)
    for r, height in enumerate(row_heights):
        table.rows[r].height = Pt(height)
        table.rows[r].height_rule = WD_ROW_HEIGHT_RULE.EXACTLY

    for region in grid["regions"]:
        r0, r1 = region["row_range"]
        c0, c1 = region["col_range"]
        cell = table.cell(r0, c0)
        if r1 - 1 > r0 or c1 - 1 > c0:
            cell = cell.merge(table.cell(r1 - 1, c1 - 1))
        _fill_cell(cell, region)


def _fill_cell(cell, region: dict) -> None:
    from docx.shared import Pt

    payload = region["payload"]
    if region["kind"] == "table":
        rows = payload["rows"]
        if not rows or not rows[0]:
            return
        nested = cell.add_table(rows=len(rows), cols=len(rows[0]))
        nested.style = "Table Grid"
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                if c < len(nested.rows[r].cells):
                    nested.rows[r].cells[c].text = text
        return
    text = payload.get("text") or ""
    if not text:
        return
    paragraph = cell.paragraphs[0]
    run = paragraph.add_run(text)
    size = payload.get("font_size")
    if size:
        run.font.size = Pt(size)
    run.font.bold = bool(payload.get("bold"))
    name = payload.get("font_name")
    if name:
        run.font.name = name


def to_docx_exact(pack, out) -> Path:
    backends.require("docx")
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.shared import Pt

    manifest = pack.manifest()
    document = Document()

    for index, page in enumerate(manifest["pages_index"]):
        width, height = page.get("width"), page.get("height")
        if width is None or height is None:
            raise DockitError(
                "BAD_INPUT",
                "docpack is missing page dimensions needed for docx-exact -- "
                "re-run `dockit ingest` with this version of dockit to "
                "regenerate it",
                hint="re-ingest the source PDF")

        section = (document.sections[0] if index == 0
                  else document.add_section(WD_SECTION.NEW_PAGE))
        section.page_width = Pt(width)
        section.page_height = Pt(height)
        # A page's own coordinate origin (0,0 top-left) must line up
        # exactly with the grid built in build_grid, with no implicit Word
        # margin offset to account for.
        section.top_margin = Pt(0)
        section.bottom_margin = Pt(0)
        section.left_margin = Pt(0)
        section.right_margin = Pt(0)

        regions = _page_regions(pack, page["n"])
        grid = build_grid(regions, width, height)
        _apply_grid(document, grid)

    out = Path(out)
    document.save(str(out))
    return out
