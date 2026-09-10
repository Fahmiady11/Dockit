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

Fonts are read from the docpack's own measurements, not passed through
blind: the PARSED family is used (never the raw, often subset-prefixed
`name`, which names no installed font), and bold/italic ride along, with
None preserved as UNKNOWN rather than collapsed to False. A size that is
only a glyph-height estimate (an OCR'd page) is left unset -- see
fonts.size_is_estimated. Font substitution remains an accepted, disclosed
limitation: Word will substitute if the exact family isn't installed
wherever the file is later opened.
"""

from pathlib import Path

from .. import backends
from ..errors import DockitError
from ..ingest import fonts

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


def _real_size(font: dict) -> float | None:
    """A font's size only when it is a genuine point size.

    An OCR'd page reports a glyph-height estimate under the same key (see
    fonts.size_is_estimated); writing it as a Word point size renders
    scanned body text ~24% too small and contradicts the spec's
    non-goals. docx.py._apply_font applies the identical rule, so both
    converters treat a scan the same way.
    """
    return None if fonts.size_is_estimated(font) else (font.get("size") or None)


def _payload_font(font: dict) -> dict:
    """The four run-level keys a region payload carries, from a docpack
    font dict. Same shape and same rules as `_text_region`'s payload --
    parsed `family` (never the raw subset-prefixed `name`), no estimated
    size, and bold/italic passed through with None kept as UNKNOWN."""
    return {"font_name": font.get("family") or "",
            "font_size": _real_size(font),
            "bold": font.get("bold"),
            "italic": font.get("italic")}


def _text_region(block: dict) -> dict:
    font = block.get("font") or {}
    # `family`, never `name`: the raw name is often subset-prefixed
    # ("BAAAAA+LiberationSerif"), which names no installed font and makes
    # Word substitute silently. Falls back to the raw name for a docpack
    # written before font enrichment existed.
    family = font.get("family") or font.get("name") or ""
    # `bold`/`italic` are carried through as-is, None included: None means
    # UNKNOWN (an OCR'd block, or a font dict predating this enrichment),
    # and collapsing that to `bool(None) == False` would write an explicit
    # "not bold" onto the run instead of leaving Word's own default stand
    # (see docx.py._apply_font, which this mirrors).
    return {"bbox": block["bbox"], "kind": "text",
            "payload": {"text": block.get("text", ""),
                        "font_name": family,
                        "font_size": _real_size(font),
                        "bold": font.get("bold"),
                        "italic": font.get("italic")}}


def _stub_region(block: dict) -> dict:
    """Fallback when a table stub block cannot be resolved to any real
    table data (no table_id at all, or the table_id names no known
    table/CSV -- e.g. a hand-built or corrupted docpack). Keeps the stub's
    own short reference text visible as an ordinary text region rather than
    silently dropping the block -- a table stub block has the same
    bbox/font/text shape as any other text block, so this is just
    `_text_region` under a name that documents why it's called here."""
    return _text_region(block)


def _table_regions(pack, block: dict) -> list[dict]:
    table_id = block.get("table_id")
    if not table_id:
        return [_stub_region(block)]
    # Per-cell geometry lives in a per-table sidecar (tables/<id>.bbox.json),
    # not on the manifest entry -- this converter is its only consumer, and
    # inline it swamped the manifest (see DocPack.write_table_cell_bbox).
    # `table_cell_bbox` returns None for a table that has none (a stream
    # table, or a hand-built docpack) and falls back to an older docpack's
    # manifest `cell_bbox` field; either way None takes the whole-table
    # nested-table path below.
    cell_bbox = pack.table_cell_bbox(table_id)
    if cell_bbox:
        try:
            rows_text = pack.table_rows(table_id)
        except DockitError:
            return [_stub_region(block)]
        entry = pack.table_entry(table_id) or {}
        body_font = entry.get("font") or {}
        header_font = entry.get("header_font") or body_font
        # `ri == 0` means "the header row" only for a table that has one.
        # For a CONTINUATION table it does not: ingest copies the parent's
        # header onto the manifest entry, never into the child's CSV, so
        # this CSV's row 0 is a data row. The rule is self-neutralising
        # there today -- `header_font` for a continuation is itself
        # measured on that same physical data row, so header_font and
        # body_font agree and row 0 gets the right face either way. It is
        # a coincidence worth naming: docx.py handles the same case
        # explicitly, by resolving the group's members (_resolve_member)
        # before deciding which row is the header.
        regions = []
        for ri, bbox_row in enumerate(cell_bbox):
            if ri >= len(rows_text):
                continue
            text_row = rows_text[ri]
            cell_font = header_font if ri == 0 else body_font
            for ci, cell_bb in enumerate(bbox_row):
                if cell_bb is None or ci >= len(text_row):
                    continue
                # Table font is two per-table scalars, not per-cell (see
                # ingest/tables.py._font_of): the header row gets the
                # header font, every other row the body font. Enough for
                # a real table, which uses one or two faces, and it does
                # not make the manifest grow with cell count.
                # `bold`/`italic` are carried through as-is (None included)
                # for the same reason as _text_region: a table-stub block's
                # font is genuinely unknown, and `bool(None)` would write an
                # explicit "not bold" instead of leaving it unset.
                regions.append({"bbox": cell_bb, "kind": "text",
                                "payload": {"text": text_row[ci],
                                            "font_name": cell_font.get("family") or "",
                                            "font_size": _real_size(cell_font),
                                            "bold": cell_font.get("bold"),
                                            "italic": cell_font.get("italic"),
                                            "cell_row": ri}})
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
    # Lower fidelity in POSITION, not in font: a stream table has the same
    # two measured scalars as any other (tables._font_of runs whatever the
    # strategy, and header_bbox has a stream fallback specifically so
    # header_font exists here), and docx.py already applies them to stream
    # tables. Carrying them into the payload keeps the two converters
    # agreeing instead of this path silently discarding every face.
    entry = pack.table_entry(table_id) or {}
    body_font = entry.get("font") or {}
    header_font = entry.get("header_font") or body_font
    return [{"bbox": block["bbox"], "kind": "table",
             "payload": {"rows": rows_text,
                         "header_font": _payload_font(header_font),
                         "body_font": _payload_font(body_font)}}]


def _resolve_vertical_overlaps(regions: list[dict]) -> list[dict]:
    """Trim away vertical overlaps between any two regions that share
    horizontal space, not only ones adjacent in reading order.

    `pack.page_blocks` returns blocks in top-to-bottom reading order (see
    roles.finalize_block_order), which is why the ORIGINAL version of this
    only compared consecutive regions: a small header line sitting
    directly above a much larger title commonly produces bboxes whose
    extracted line-height (font ascent/descent) pokes a fraction of a
    point past the next line's nominal top -- e.g. one line ending at
    y=112.77 and the next starting at y=112.18, a real overlap seen on an
    actual document, not a rounding artifact.

    Consecutive-only stopped being enough once a page's reading order can
    interleave columns (`_mixed_column_groups`'s spanning/left/right
    split, `roles.finalize_block_order`'s column-major ordering): a wide
    "spanning" block -- one whose text merges two source lines with an
    embedded newline, so its bbox is the union of both -- can vertically
    overlap a LEFT/RIGHT column block that sits many positions later in
    the list, with unrelated blocks from OTHER columns in between. On
    `tes7`, block 25 ("${university_city}, ${tglijasah}\n${fotomhs}",
    y 449.42-470.54, spanning almost the full page width) overlaps block
    29 ("Wakil Rektor", y 463.1-475.1) four list positions later; nothing
    adjacent to either ever overlaps. Left alone, build_grid hands back
    overlapping row/col ranges for two distinct regions, which
    _apply_grid treats as an unrecoverable invariant violation -- exactly
    the crash this document produced before this fix.

    Every EARLIER region is checked against every region that follows it
    (not just the next one); its bottom edge is trimmed down to the
    lowest top edge among all following regions it overlaps, both
    vertically and horizontally. Side-by-side content (no horizontal
    overlap) is left untouched, same as before.
    """
    resolved = [dict(r) for r in regions]
    for i, a in enumerate(resolved):
        ax0, atop, ax1, abottom = a["bbox"]
        limit = abottom
        for b in resolved[i + 1:]:
            bx0, btop, bx1, bbottom = b["bbox"]
            if limit <= btop or btop <= atop:
                continue
            if ax1 <= bx0 or bx1 <= ax0:
                continue
            limit = btop
        if limit < abottom:
            a["bbox"] = [ax0, atop, ax1, limit]
    return resolved


def _page_regions(pack, page_no: int) -> list[dict]:
    regions = []
    for block in pack.page_blocks(page_no):
        if block["role"] == "table":
            regions.extend(_table_regions(pack, block))
        else:
            regions.append(_text_region(block))
    return _resolve_vertical_overlaps(regions)


# --- Word table construction (docx-side, needs python-docx) ---------------


def _zero_cell_margins(table) -> None:
    """Set every side of `tblCellMar` to zero.

    Word's `TableNormal` carries 108 dxa -- 5.4pt -- of left and right
    cell margin. `convert/docx_layout._zero_cell_margins` calls that
    "THE measured root cause of the grid converter's text loss" and
    names THIS converter as where it was measured, but the fix only
    landed there; here every cell is a POSITIONING cell, so the margin
    does not merely narrow a cell, it displaces the text inside it.
    Measured against `example_input/tes2.pdf`: a median horizontal
    error of +6.2pt across 73 distinctive word anchors, against a
    vertical error already near-constant at -6 -- the grid was placing
    rows correctly and pushing every column right by one cell margin.

    Written here rather than imported from `docx_layout`: that module
    pulls in the whole native-flow converter, and this one is meant to
    stand on `build_grid` alone. Same insertion rule, for the same
    schema reason -- `CT_TblPrBase`'s sequence is `... tblLayout,
    tblCellMar, tblLook ...`, and `document.add_table()` plus
    `table.autofit = False` have already written `tblW`, `tblLook` and
    `tblLayout`, so a plain append would land it last.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    margins = OxmlElement("w:tblCellMar")
    for side in ("top", "start", "bottom", "end"):
        element = OxmlElement(f"w:{side}")
        element.set(qn("w:w"), "0")
        element.set(qn("w:type"), "dxa")
        margins.append(element)
    table._tbl.tblPr.insert_element_before(margins, "w:tblLook")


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
    _zero_cell_margins(table)

    # Build the row list ONCE and index into it from here on, rather than
    # `table.cell(r, c)` or repeated `table.rows[r]` lookups. python-docx's
    # `Table.cell()` rebuilds a full-table `_cells` list -- walking every
    # `<w:tc>` in the WHOLE table and accounting for every gridSpan/vMerge --
    # on EVERY call, and `_Rows.__getitem__` similarly materializes the
    # entire row sequence on every call. This feature calls into the grid
    # once per region (one region per real source-table cell, by design), so
    # with either of those the per-region cost is O(total table cells) and
    # the whole loop is O(regions * total_cells) -- measured as effectively
    # O(rows^2) on a table with hundreds of per-cell regions (1.45s / 5.79s /
    # 13.34s at 455/910/1365 regions). `row.cells[c]` only walks that ONE
    # row's own `<w:tc>` elements (column count, which does not grow with
    # table size), so building the row list up front and reusing it turns
    # the whole loop into ~O(regions * cols) -- confirmed empirically:
    # the same 455/910/1365/2730-region sizes complete in ~0.04/0.07/0.11/
    # 0.22s with this change, i.e. linear rather than quadratic.
    rows_list = list(table.rows)

    col_widths = [x_bounds[i + 1] - x_bounds[i] for i in range(len(x_bounds) - 1)]
    row_heights = [y_bounds[i + 1] - y_bounds[i] for i in range(len(y_bounds) - 1)]
    for c, width in enumerate(col_widths):
        table.columns[c].width = Pt(width)
        # python-docx quirk, verified empirically: setting a Column's width
        # does NOT propagate to already-created cells -- each _Cell keeps
        # reporting the template's default column width until its OWN
        # `.width` is set. Both must be set for the grid to actually take
        # the intended widths.
        for row in rows_list:
            row.cells[c].width = Pt(width)
    for r, height in enumerate(row_heights):
        rows_list[r].height = Pt(height)
        rows_list[r].height_rule = WD_ROW_HEIGHT_RULE.EXACTLY

    claimed: dict[tuple[int, int], dict] = {}
    for region in grid["regions"]:
        r0, r1 = region["row_range"]
        c0, c1 = region["col_range"]
        for r in range(r0, r1):
            for c in range(c0, c1):
                prior = claimed.get((r, c))
                if prior is not None:
                    # Not reachable via any current real code path -- each
                    # table's regions are cleanly scoped by table_id/
                    # cell_bbox and text regions never overlap a table's
                    # cell regions. Defense-in-depth against a future bug in
                    # region-gathering: silently concatenating two regions'
                    # text into one merged cell with no separator would be a
                    # much worse failure than a loud crash, so this must
                    # never pass silently. An internal programming invariant
                    # (not a user-input problem, so AssertionError, not
                    # DockitError -- there is no repair hint a caller could
                    # act on here).
                    raise AssertionError(
                        f"docx-exact: grid cell (row={r}, col={c}) claimed "
                        f"by more than one region -- internal invariant "
                        f"violation, region-gathering must never produce "
                        f"overlapping row/col ranges")
                claimed[(r, c)] = region
        cell = rows_list[r0].cells[c0]
        if r1 - 1 > r0 or c1 - 1 > c0:
            cell = cell.merge(rows_list[r1 - 1].cells[c1 - 1])
        _fill_cell(cell, region)


def _apply_run_font(run, payload: dict) -> None:
    """Set one run's face from a region payload's four font keys.

    None means UNKNOWN (see _text_region/_table_regions), not "not
    bold"/"not italic" -- leave the run's font.bold/italic unset so
    Word's own default stands, mirroring docx.py._apply_font. Shared by
    the per-cell text path and the nested stream-table path so the two
    cannot drift.
    """
    from docx.shared import Pt

    size = payload.get("font_size")
    if size:
        run.font.size = Pt(size)
    if payload.get("bold") is not None:
        run.font.bold = bool(payload["bold"])
    if payload.get("italic") is not None:
        run.font.italic = bool(payload["italic"])
    name = payload.get("font_name")
    if name:
        run.font.name = name


def _fill_cell(cell, region: dict) -> None:
    from docx.shared import Pt

    payload = region["payload"]
    if region["kind"] == "table":
        rows = payload["rows"]
        if not rows or not rows[0]:
            return
        nested = cell.add_table(rows=len(rows), cols=len(rows[0]))
        nested.style = "Table Grid"
        # Two per-table scalars, exactly like the per-cell path and like
        # docx.py: row 0 gets the header face, every other row the body
        # face. Both default to {} for a docpack written before font
        # enrichment, in which case nothing is set at all.
        header_font = payload.get("header_font") or {}
        body_font = payload.get("body_font") or {}
        for r, row in enumerate(rows):
            row_font = header_font if r == 0 else body_font
            for c, text in enumerate(row):
                if c < len(nested.rows[r].cells):
                    nested_cell = nested.rows[r].cells[c]
                    nested_cell.text = text
                    # Same clipping hazard as the per-cell text path below:
                    # the outer grid cell hosting this nested table is still
                    # WD_ROW_HEIGHT_RULE.EXACTLY, so the unreset docDefaults
                    # (10pt trailing space + 1.15x line spacing) can overflow
                    # and clip. `.text =` can, in principle, produce more
                    # than one paragraph (it splits on embedded newlines),
                    # so reset every paragraph the cell ends up with, not
                    # just the first.
                    for paragraph in nested_cell.paragraphs:
                        pf = paragraph.paragraph_format
                        pf.space_before = Pt(0)
                        pf.space_after = Pt(0)
                        pf.line_spacing = 1.0
                        # Same face rule as the per-cell path, applied to
                        # every run `.text =` produced.
                        for run in paragraph.runs:
                            _apply_run_font(run, row_font)
        return
    text = payload.get("text") or ""
    if not text:
        return
    paragraph = cell.paragraphs[0]
    run = paragraph.add_run(text)
    _apply_run_font(run, payload)
    # The blank `Document()` template's docDefaults apply 10pt trailing
    # space plus 1.15x line spacing to any paragraph that doesn't override
    # it (verified against a real generated file's styles.xml). Every grid
    # row uses WD_ROW_HEIGHT_RULE.EXACTLY -- a hard height sized tightly to
    # the source bbox's real content height -- and Word CLIPS overflow in an
    # "Exactly" row rather than growing it. Left unreset, that default
    # spacing is reliably enough on top of a real multi-line cell's own font
    # size to overflow and clip content; single-spacing with zero
    # before/after uses only the space the run's own font size needs.
    pf = paragraph.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing = 1.0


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
