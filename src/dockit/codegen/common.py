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
from . import geometry, ops, rows
from ..convert.docx_layout import ALIGN_TOL, infer_alignment, text_column
from .fonts import map_font

MODES = ("flow", "absolute", "template")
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
                pack, page["n"], tables_by_page.get(page["n"], []),
                flowing_tables=mode == "template")
        warnings.extend(page_warnings)

        entry = {"n": page["n"], "width": width, "height": height,
                 "orient": orient, "ops": page_ops}
        if mode == "template":
            entry["rows"] = _template_rows(pack, page["n"], page_ops)
            warnings.extend(_band_warnings(page["n"], page_ops))
        out_pages.append(entry)

    if mode == "template":
        warnings.extend(_margin_drift_warnings(out_pages))

    return {"unit": "pt", "mode": mode, "pages": out_pages,
            "source": manifest["source"], "warnings": _dedupe(warnings)}


def _is_scanned(pack, n: int) -> bool:
    """Whether page `n` was read by OCR: its index entry records a
    confidence, which a digital page never has."""
    for entry in pack.manifest().get("pages_index", []):
        if entry.get("n") == n:
            return entry.get("ocr_conf") is not None
    return False


def _absolute_ops(pack, n, entries, *,
                  flowing_tables: bool = False) -> tuple[list[dict], list[str]]:
    """One page's placed ops, with each table's own rules drawn once.

    Absolute output suppresses only a rule that emitted `Cell` borders will
    replace end-to-end.  "Replace end-to-end" is `ops.consumed_rules`' whole
    subtlety: borders are drawn at normalized grid geometry, not necessarily
    at the cell bboxes that selected their codes.

    Template output sets ``flowing_tables`` and uses broader ownership.  Its
    table moves with document flow, so every rule recognized as one of its
    measured cell edges must move with it rather than remain source-anchored.
    `flow` never calls this function and never emitted a rule.
    """
    warnings: list[str] = []
    built: list[dict] = []
    for builder in (ops.graphic_ops, ops.run_ops, ops.image_ops):
        page_ops, page_warnings = builder(pack, n)
        built.extend(page_ops)
        warnings.extend(page_warnings)
    if _is_scanned(pack, n):
        # A scanned page's text is OCR read off its image, and the image
        # is on the page: printed over it in a substitute face the text
        # doubled every line (example3, gelombang3). It is emitted
        # invisibly -- text render mode 3, the searchable-PDF convention
        # -- so the page stays the scan and the text stays selectable.
        for op in built:
            if op["op"] == "run":
                op["invisible"] = True

    rules = [op for op in built if op["op"] == "rule"]
    has_stub = any(block.get("role") == "table" for block in pack.page_blocks(n))
    emitted_text = any(op["op"] == "run" for op in built)
    skip_tables = emitted_text and not has_stub
    consumed: set[int] = set()
    for entry in entries:
        suspect = entry.get("suspect")
        # The two reasons a table gets skipped are independent and both
        # get their own warning when they apply, rather than one hiding
        # the other -- a stream table can be BOTH stub-less (its content
        # never gets excluded from prose; see ingest/__init__.py) AND
        # flagged suspect, and a reader of the receipt needs to see the
        # real reason (suspect), not just that the no-stub rule also
        # happened to fire.
        #
        # Only `low_token_reality` justifies withholding the grid: it
        # means the cells are not page words at all (see
        # ingest/tables.py). `duplicate_header` is a different, milder
        # claim -- "this may be two tables merged into one" -- and the
        # table is still real, ruled content that a reader can go check;
        # gating on any truthy `suspect` would delete it. Named
        # explicitly (rather than "any suspect") so a third reason added
        # later does not silently start suppressing tables too.
        skip = False
        if skip_tables:
            warnings.append(
                f"table {entry['id']}: text is already in the page text stream "
                "(no table stub block); table skipped to avoid duplication")
            skip = True
        if suspect == "low_token_reality":
            warnings.append(
                f"table {entry['id']}: flagged suspect ({suspect}); table "
                "skipped to avoid drawing a garbage grid over prose")
            skip = True
        if skip:
            continue
        table, table_warnings = ops.table_ops(pack, entry, rules)
        built.extend(table)
        warnings.extend(table_warnings)
        if not table:
            continue
        # Collected AFTER the skip checks, and per emitted table: a table
        # nobody draws leaves its rules to be drawn as rules, or the lines
        # disappear from the page entirely.
        #
        # The guard above keys on an emitted table op, not on the skip
        # flags, because there is a THIRD non-emission path they do not
        # cover: `ops.table_ops` returns ([], []) when `table_rows` is
        # empty or all-blank. Do not replace it with `if skip: continue`
        # -- that reads as redundant and is not.
        cells = pack.table_cells(entry["id"])
        taken = (ops.table_owned_rules(cells, rules) if flowing_tables
                 else ops.consumed_rules(cells, rules))
        if taken:
            consumed.update(taken)
            ownership = ("owned by flowing table" if flowing_tables
                         else "drawn as cell borders")
            warnings.append(
                f"table {entry['id']}: {len(taken)} rule"
                f"{'' if len(taken) == 1 else 's'} {ownership}; "
                "not emitted separately")

    # By object identity, not by value: `graphic_ops` builds each rule dict
    # once per page and hands those same objects to `table_ops`, while two
    # rules on one page can be geometrically identical -- dropping by value
    # would take a rule no table draws along with the one it does.
    if consumed:
        owned = {id(rules[index]) for index in consumed}
        built = [op for op in built if id(op) not in owned]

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


# Row boundaries from two different tables this close together (points)
# are the same boundary. tes2's two columns are ruled to the same 11.34pt
# grid and their measured tops agree to the hundredth; a whole point of
# slack still cannot merge two boundaries that are a row apart.
BOUNDARY_TOL = 1.5

# A gutter narrower than this measures 0.00mm once converted, and
# `Cell(0.00, ...)` stretches to the right margin instead of stepping
# nothing -- see `emit.steps_cursor`. Such a gutter gets no column at all.
GUTTER_MIN_PT = 0.05


def _table_tops(op: dict) -> list[float]:
    """A table's row tops, measured or derived from its own heights."""
    tops = op.get("tops")
    if tops:
        return list(tops)
    out, y = [], op["y"]
    for height in op["heights"]:
        out.append(y)
        y += height
    return out


def _side_by_side_bands(tables: list[dict]) -> list[list[dict]]:
    """The page's table ops grouped into bands, each ordered left to right.

    A band of one is the ordinary case and stays a band of one.

    The grouping is NOT re-derived here. `ingest.tables.detect_adjacent`
    already decides which tables are two columns of one printed table, on
    four calibrated signals -- vertical overlap against the TALLER table,
    a real gutter, equal column counts, identical header text -- and its
    verdict is on the receipt as a warning and on the manifest entry as
    `adjacent`. `ops.table_ops` carries that link onto the op. Measuring
    the same thing a second way here would be a second calibration to keep
    in step, and a looser one would re-admit exactly the false positives
    that comment enumerates (a grade-scale legend or a semester summary
    parked beside a long course list).

    `adjacent` links point leftward and each table is claimed at most once
    on each side, so following them builds left-to-right chains.
    """
    by_id = {op["id"]: op for op in tables if op.get("id")}
    linked: dict[int, list[dict]] = {}
    bands: list[list[dict]] = []
    # Left to right, so a link's target is always already in a band. A
    # table with no measured x sorts first and never joins one.
    for op in sorted(tables, key=lambda op: (op.get("x") is not None,
                                             op.get("x") or 0.0)):
        band = None
        if op.get("x") is not None and op.get("heights"):
            left = by_id.get(op.get("adjacent"))
            band = linked.get(id(left)) if left is not None else None
        if band is None:
            band = []
            bands.append(band)
        band.append(op)
        linked[id(op)] = band
    return bands


def _band_warnings(n: int, page_ops: list[dict]) -> list[str]:
    """Every side-by-side band this page's flow will emit as one grid.

    A structure change, so it is disclosed on codegen's own receipt rather
    than left to the ingest warning: `codegen` runs against a docpack that
    may have been built in another session, and the reader of THIS receipt
    is the one who has to check that the two halves' columns line up.
    """
    out = []
    for band in _side_by_side_bands(
            [op for op in page_ops if op["op"] == "table"]):
        if len(band) > 1:
            names = ", ".join(op.get("id") or "?" for op in band)
            out.append(f"page {n}: tables {names} sit side-by-side; the "
                       "flow emits them as one grid with a gutter column, "
                       "since a flowing row cannot place two tables abreast")
    return out


def _nearest(boundaries: list[float], value: float) -> int:
    return min(range(len(boundaries)),
               key=lambda index: abs(boundaries[index] - value))


def _merge_band(band: list[dict]) -> dict:
    """Two or more side-by-side tables as ONE grid, columns concatenated.

    Template mode's whole vocabulary is a flowing `Cell` chain ended by
    `Ln()`, so it has no way to put one table beside another: emitted as
    two ops they stack, the second one's text lands a table-height below
    the grid the anchored layer drew for it, and tes2's two 21-course
    columns take four pages instead of two. The only representation the
    flow can actually place side by side is a single row whose cells run
    all the way across, which is also what ingest already warns the docx
    path will build ("will be merged into one wider table").

    The two tables are NOT row-for-row alike -- tes2's left column wraps
    four course names into double-height rows where the right column does
    not -- so the merged grid is laid on the UNION of both tables' row
    boundaries, and a source row that now covers two of them becomes a
    rowspan. That is machinery `_table_lines` already has, for a source
    rowspan; nothing about the emission side needs to change.
    """
    if len(band) == 1:
        return band[0]

    marks: list[float] = []
    for op in band:
        tops = _table_tops(op)
        marks.extend(tops)
        marks.append(tops[-1] + op["heights"][-1])
    boundaries: list[float] = []
    for value in sorted(marks):
        if not boundaries or value - boundaries[-1] > BOUNDARY_TOL:
            boundaries.append(round(value, 2))
    nrows = len(boundaries) - 1
    if nrows < 1:
        return band[0]

    widths: list[float] = []
    offsets: list[int] = []
    for index, op in enumerate(band):
        if index:
            previous = band[index - 1]
            gap = op["x"] - (previous["x"] + sum(previous["widths"]))
            if gap > GUTTER_MIN_PT:
                widths.append(round(gap, 2))
        offsets.append(len(widths))
        widths.extend(op["widths"])
    ncols = len(widths)

    face = band[0]["fonts"][0][0] if band[0].get("fonts") else None
    out_rows = [["" for _ in range(ncols)] for _ in range(nrows)]
    borders = [["" for _ in range(ncols)] for _ in range(nrows)]
    aligns = [["left" for _ in range(ncols)] for _ in range(nrows)]
    colors = [[None for _ in range(ncols)] for _ in range(nrows)]
    fonts = [[list(face) if face else None for _ in range(ncols)]
             for _ in range(nrows)]
    spans = [[[1, 1] for _ in range(ncols)] for _ in range(nrows)]

    for op, offset in zip(band, offsets):
        tops = _table_tops(op)
        op_spans = op.get("spans")
        for index, cells in enumerate(op["rows"]):
            start = _nearest(boundaries, tops[index])
            if start >= nrows:
                continue
            for column, text in enumerate(cells):
                if column >= len(op["widths"]):
                    # A ragged row with more cells than the grid has
                    # columns: its overflow has no width here and would
                    # otherwise land in the NEXT table's columns.
                    break
                target = offset + column
                colspan, rowspan = (tuple(op_spans[index][column])
                                    if op_spans else (1, 1))
                if not colspan:
                    # Covered by a rowspan from an earlier row: the
                    # covering cell below marks every row it now spans,
                    # so this only has to not overwrite that marking.
                    continue
                end = min(index + max(rowspan, 1) - 1, len(tops) - 1)
                stop = _nearest(boundaries, tops[end] + op["heights"][end])
                out_rows[start][target] = text
                borders[start][target] = op["borders"][index][column]
                aligns[start][target] = op["aligns"][index][column]
                if op.get("colors"):
                    colors[start][target] = op["colors"][index][column]
                if op.get("fonts"):
                    fonts[start][target] = op["fonts"][index][column]
                spans[start][target] = [colspan, max(stop - start, 1)]
                for covered in range(start + 1, min(stop, nrows)):
                    spans[covered][target] = [0, 0]

    heights = [round(boundaries[index + 1] - boundaries[index], 2)
               for index in range(nrows)]
    return {"op": "table", "x": band[0]["x"], "y": boundaries[0],
            "rows": out_rows, "widths": widths, "heights": heights,
            "tops": boundaries[:-1], "fonts": fonts, "borders": borders,
            "colors": colors, "spans": spans, "aligns": aligns}


def _template_rows(pack, n, page_ops) -> list[dict]:
    """The page's runs as aligned visual rows.

    Alignment is inferred per BLOCK, because a block is the unit that has
    enough lines for the inference to mean anything, and then applied to the
    rows those lines fall in. `infer_alignment` and `text_column` are
    imported from the docx converter unchanged -- one alignment rule for the
    whole project, and the Word path must stay untouched.

    `infer_alignment` no longer takes `page_center`: it deliberately tests a
    line only against its own COLUMN's margins, never the physical page.
    On ijazah1 that column is `[71.04, 877.81]` -- centre ~474.4 -- while
    the page itself centres at 467.76, a gap wide enough on its own to fail
    every masthead block's margin check. Recovering a page-centred verdict
    is therefore done locally, with `rows.resolve_center`, which only ever
    promotes a block `infer_alignment` called "left"; a "center", "right"
    or "justify" verdict is left exactly as returned.
    """
    runs = [op for op in page_ops if op["op"] == "run"]
    tables = [_merge_band(band) for band in _side_by_side_bands(
        [op for op in page_ops if op["op"] == "table"])]
    if not runs and not tables:
        return []

    built: list[dict] = []
    if runs:
        blocks = pack.page_blocks(n)
        column = text_column(blocks)
        page_center = None
        for entry in pack.manifest()["pages_index"]:
            if entry["n"] == n and entry.get("width"):
                page_center = float(entry["width"]) / 2
                break

        lines = pack.page_lines(n)
        lines_by_block: dict[str, list[list[float]]] = {}
        for line in lines:
            lines_by_block.setdefault(line.get("block"), []).append(line["bbox"])
        def _align(bboxes):
            """One block's alignment: inferred, then narrowed, then widened.

            `resolve_full_width` runs FIRST and only ever narrows "center"
            to "left"; `resolve_center` runs second and only ever promotes
            "left" to "center". They cannot fight over the same block --
            `resolve_center` refuses a line that touches either column
            edge, which is the only shape `resolve_full_width` acts on --
            but the order still says which reading wins if one is ever
            relaxed: the source's own margins beat a page-centre guess.
            """
            inferred = rows.resolve_full_width(
                bboxes, infer_alignment(bboxes, column), column, ALIGN_TOL)
            return rows.resolve_center(bboxes, inferred, column,
                                       page_center, ALIGN_TOL)

        align_by_block = {block_id: _align(bboxes)
                          for block_id, bboxes in lines_by_block.items()}

        def _line_for(run):
            """The line a run was built from, by (top, x-range) -- exact.

            `ops._line_runs` copies the owning line's own top into every run it
            emits from that line, and derives the run's x from that same
            line's words, so this match is not a heuristic on the preferred
            path.
            """
            for line in lines:
                x0, top, x1, _bottom = line["bbox"]
                if abs(top - run["y"]) <= 0.01 and x0 - 0.01 <= run["x"] <= x1 + 0.01:
                    return line
            return None

        def block_id_for(run):
            """A run's owning block id.

            Two blocks can share a y-range -- on ijazah1 page 1, `b10` (DEKAN)
            and `b12` (REKTOR) both cover 456.62-470.3pt, one to the left of
            the column and one to the right -- so picking the first block
            whose vertical span contains the run is ambiguous and order-
            dependent. Binding through the run's own line sidesteps that
            entirely, since the line already carries the correct block id.

            The fallback -- vertical containment over blocks -- only fires
            when `page_lines` was empty and `ops._block_runs` built the runs
            instead (one run per block segment, evenly dividing the block's
            height): there is exactly one run per block there, so the
            overlap ambiguity above cannot arise on that path.
            """
            line = _line_for(run)
            if line is not None:
                return line.get("block")
            for block in blocks:
                x0, top, x1, bottom = block["bbox"]
                if top - 1.0 <= run["y"] <= bottom + 1.0:
                    return block["id"]
            return None

        tol = rows.tolerance(runs)
        built = rows.group(runs, tol=tol)
        for row in built:
            row["cells"] = [{**cell, "block": block_id_for(cell)}
                            for cell in row["cells"]]
            block_id = row["cells"][0]["block"]
            block_align = align_by_block.get(block_id, "left")
            row["align"] = rows.resolve_align(row, block_align, column)
            row["anchor"] = row["gap_before"] > rows.ANCHOR_GAP
            row["block"] = block_id

    for row in built:
        row["kind"] = "text"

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
                row["gap_before"] = (round(gap, 2)
                                     if abs(gap) >= rows.GAP_EPSILON
                                     else 0.0)
            row["anchor"] = row["gap_before"] > rows.ANCHOR_GAP
            previous_bottom = row["bottom"]
        built = merged
    return built


# Two pages laid out to the same grid can still differ by a fraction of a
# millimetre in their measured minimum x. Only a real difference is worth a
# warning.
MARGIN_DRIFT_MM = 1.0


def _margin_drift_warnings(out_pages: list[dict]) -> list[str]:
    """Pages whose own derived left margin disagrees with the document's.

    The generated config block carries ONE `$mar_side` and is deliberately
    the only one: per-page layout variables would destroy the single
    editable surface that is the point of this mode. It is the smallest
    any page needs (`template._document_side_margin`), so a page laid out
    further in is held at its own x by `template._lead_pad`'s leading cell
    and is not misplaced -- but it is still a page laid out to a different
    grid than the one a reader will edit, and the receipt says so.
    """
    from . import template

    def has_text(page):
        # A page with no runs derives a 0.0 margin, which is the absence of
        # a measurement, not a disagreement with one.
        return any(op["op"] == "run" for op in page["ops"])

    pages = [p for p in out_pages if has_text(p)]
    if not pages:
        return []
    # The reference is the config block's own value -- the smallest margin
    # over the pages that place something -- because that is what every
    # page really flows against.
    document = template.mm(template._document_side_margin(pages, 0.0))
    return [f"page {page['n']}: derived left margin "
            f"{template.layout_vars(page)['mar_side']:.2f}mm differs from "
            f"the document's {document:.2f}mm; the config block uses the "
            "document's and indents this page to it"
            for page in pages
            if abs(template.layout_vars(page)["mar_side"] - document)
            > MARGIN_DRIFT_MM]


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
