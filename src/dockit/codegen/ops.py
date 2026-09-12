"""docpack sidecars -> the drawing ops both PHP emitters consume.

One builder per op kind, each reading its own sidecar and returning
`(ops, warnings)`. Nothing here raises: a missing sidecar, an unmapped
font, a run without word geometry and an image without a placement all
degrade with a warning, because `codegen` has to leave a runnable .php
behind whatever the docpack turns out to be missing.
"""

from . import fit, geometry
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


def _run_size(text, family, style, size, width) -> float:
    """A run's size, narrowed if the substituted face overruns its width.

    Measured against the run's own `w` rather than `w - 2*fit.PAD`: `w` is
    the extent the line really covered on the page, and it is what
    `tests/fidelity/metrics.py` scores an overflow against. A `Cell`'s
    padding still shifts the whole line right by `fit.PAD`; that offset
    applies to every run, overflowing or not, and is not this function's
    to correct.
    """
    if not width or not text.strip():
        return size
    return fit.fitted_size(text, family, style, size, width)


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
            width = round(x1 - x0, 2)
            size = round(float(font.get("size") or DEFAULT_SIZE), 2)
            built.append({
                "op": "run", "x": round(x0, 2), "y": top,
                "w": width, "h": height, "text": text,
                "family": family, "style": style,
                # `w` is the width this line REALLY occupied on the page,
                # in the font the page used. `map_font` may have had to
                # substitute a core font for it, and the substitute's
                # advance widths are its own: the same string at the same
                # size measures wider, and `Cell` prints the excess over
                # whatever is drawn to the right instead of wrapping. The
                # run is one real source line, so wrapping it is not the
                # answer either -- everything below it would have to
                # re-flow. Narrow the face just enough to put the line
                # back inside the width it had.
                "size": _run_size(text, family, style, size, width),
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
                "size": _run_size(segment, family, style,
                                  round(float(font.get("size")
                                              or DEFAULT_SIZE), 2), width),
                "color": font.get("color"), "align": "L",
            })
    return built, warnings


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


# The pre-geometry fallback constants, kept verbatim from the original
# build so a pack without cell geometry generates exactly what it did
# before -- 515pt is A4 portrait's width between 40pt margins.
UNIFORM_TABLE_WIDTH = 515.0
UNIFORM_ROW_HEIGHT = 18.0
FALLBACK_CELL_FONT = ("helvetica", 10.0)

# A rule and the cell edge it draws are measured independently, so they
# agree to within about a point rather than exactly.
BORDER_TOL = 1.0
# Coordinates emitted into PHP are rounded to two decimal places.  A border
# only replaces a source rule when it lands on that same rounded axis and its
# segments cover the rule end-to-end; BORDER_TOL is intentionally looser for
# recognising imperfectly measured cell edges.
EMITTED_BORDER_TOL = 0.01


def table_ops(pack, entry: dict, rules: list[dict]) -> tuple[list[dict], list[str]]:
    """One table, as a single grid op.

    `rules` is the `op == "rule"` subset of this page's `graphic_ops`
    output -- exactly what `common._absolute_ops` passes -- not that
    return value whole; it still mixes in `"box"` ops, which have no
    `dir` and are not single edges. Passing the unfiltered list is a
    caller error. A cell edge with a rule along it is drawn as a `Cell`
    border, which is how the reference reports in `example_report/fpdf`
    draw their lattices and underlines.
    """
    rows = pack.table_rows(entry["id"])
    if not rows or not any(rows):
        return [], []

    cells = pack.table_cells(entry["id"])
    if not cells or not any(cell for row in cells for cell in row):
        return _uniform_table(entry, rows)
    return _measured_table(entry, rows, cells, rules)


def _edges(values: list[float]) -> list[float]:
    """Sorted distinct grid lines from a flat list of cell boundaries.

    Two cells meeting at one printed rule report that rule's position
    independently, and the two measurements agree to about a point rather
    than exactly, so boundaries within `BORDER_TOL` are one edge. The same
    tolerance `_rule_covers` uses, for the same reason, rather than a
    second constant that could drift away from it.
    """
    edges: list[float] = []
    for value in sorted(values):
        if not edges or value - edges[-1] > BORDER_TOL:
            edges.append(round(value, 2))
    return edges


def _ragged_grid(cells, ncols: int):
    """The pre-reconstruction geometry, for cells that do not share edges.

    A column is as wide as its WIDEST measured cell and a row as tall as
    its tallest. That over-counts wherever a cell spans -- which is why
    `_grid` reconstructs from the edges when it can -- but it is the right
    answer for a stream table, whose bboxes are text extents rather than
    ruled cells and so have no shared edges to reconstruct from.

    Every cell reports a `[1, 1]` span here: without a reconstructed grid
    there is nothing for a span to be measured against.
    """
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

    first = next((cell for row in cells for cell in row if cell), None)
    x, y, _, _ = geometry.to_rect(first["bbox"])

    tops = []
    for index, row in enumerate(cells):
        measured = [geometry.to_rect(cell["bbox"])[1] for cell in row if cell]
        if measured:
            tops.append(round(min(measured), 2))
        elif index == 0:
            tops.append(round(y, 2))
        else:
            tops.append(round(tops[index - 1] + heights[index - 1], 2))

    spans = [[[0, 0] if not cell else [1, 1] for cell in row] for row in cells]
    return x, y, widths, heights, tops, spans


def _grid(cells, ncols: int):
    """`(x, y, widths, heights, tops, spans)` -- the geometry the grid is
    drawn at, reconstructed from the cells' own boundaries.

    Widths and heights come from the DISTINCT edges, not from a per-column
    or per-row maximum. The maximum is wrong wherever a cell spans, because
    pdfplumber reports that cell's whole bbox at every index it covers, so
    summing the maxima counts the span once per column it crosses. On
    `dp_tes` page 1 -- 7 cells spanning columns and 32 spanning rows -- the
    maxima summed to 881.58pt of width against a 555.59pt printed table and
    346.52pt of height against 299.06pt, which put the right edge 326pt off
    the sheet and left five rows overprinting the row below. The distinct
    edges reproduce both printed extents exactly.

    `spans` carries each cell's `[colspan, rowspan]` so a spanning cell can
    be drawn at its real extent, with `[0, 0]` where another cell covers
    the position. A covered position is already `None` here and `''` in
    `table_rows`, but the op does not carry `cells`, so the generators need
    this to tell "empty cell" from "not a cell at all".

    A row with no measured cell keeps the previous behaviour: its top
    follows the row above, so `tops` is always exactly `len(cells)` long.
    """
    xs = [value for row in cells for cell in row if cell
          for value in (cell["bbox"][0], cell["bbox"][2])]
    ys = [value for row in cells for cell in row if cell
          for value in (cell["bbox"][1], cell["bbox"][3])]
    x_edges, y_edges = _edges(xs), _edges(ys)

    # Reconstruction is only meaningful when the cells actually share their
    # boundaries -- a lattice table, where every bbox is a ruled cell. A
    # stream table's bboxes are text extents that stop wherever the text
    # does, so two cells in one column end at different x and every such
    # mismatch would become its own column. The declared shape is the
    # check: `ncols` columns and `len(cells)` rows must come back out. When
    # they do not, the cells are ragged and the per-column/per-row maximum
    # -- which is what shipped before, and is right for that shape -- is
    # used unchanged.
    aligned = (len(x_edges) - 1 == ncols and len(y_edges) - 1 == len(cells))
    if not aligned:
        return _ragged_grid(cells, ncols)

    widths = [round(x_edges[i + 1] - x_edges[i], 2)
              for i in range(len(x_edges) - 1)]

    def _extent(edges: list[float], low: float, high: float) -> tuple[int, int]:
        """The half-open range of `edges` cells that `low`..`high` covers."""
        covered = [i for i in range(len(edges) - 1)
                   if low <= edges[i] + BORDER_TOL
                   and high >= edges[i + 1] - BORDER_TOL]
        return (covered[0], covered[-1] + 1) if covered else (0, 0)

    heights, tops, spans = [], [], []
    for index, row in enumerate(cells):
        measured = [cell for cell in row if cell]
        if measured:
            top = round(min(cell["bbox"][1] for cell in measured), 2)
            start, _ = _extent(y_edges, top, top)
            start = next((i for i in range(len(y_edges) - 1)
                          if abs(y_edges[i] - top) <= BORDER_TOL), start)
            tops.append(y_edges[start])
            heights.append(round(y_edges[start + 1] - y_edges[start], 2)
                           if start + 1 < len(y_edges) else UNIFORM_ROW_HEIGHT)
        elif index == 0:
            tops.append(round(y_edges[0], 2) if y_edges else 0.0)
            heights.append(UNIFORM_ROW_HEIGHT)
        else:
            tops.append(round(tops[index - 1] + heights[index - 1], 2))
            heights.append(UNIFORM_ROW_HEIGHT)

        row_spans = []
        for cell in row:
            if not cell:
                row_spans.append([0, 0])
                continue
            c0, c1 = _extent(x_edges, cell["bbox"][0], cell["bbox"][2])
            r0, r1 = _extent(y_edges, cell["bbox"][1], cell["bbox"][3])
            row_spans.append([max(1, c1 - c0), max(1, r1 - r0)])
        spans.append(row_spans)

    x = x_edges[0] if x_edges else 0.0
    y = tops[0] if tops else 0.0
    return x, y, widths, heights, tops, spans


def _row_parts(row, widths, height, row_spans, row_faces) -> int:
    """How many lines the row's neediest cell wants, and the row has room for.

    1 means "leave this row alone": either nothing in it wraps, or a span
    already crosses it -- `_fit_cells` has rows to work with there, and
    subdividing would have to re-measure every span over the new boundary.

    A line of type needs at least its own point size of vertical room --
    the em box -- so `height // size` is how many lines the row can hold.
    That is deliberately the loosest honest test: tes2's transcript rows
    are 22.68pt and set 8pt type over two lines, which is 1.42 times the
    size per line, and a stricter leading factor invented here would
    refuse exactly the rows this is for.
    """
    wanted, tallest = 1, 0.0
    limit = min(len(row), len(row_spans), len(row_faces))
    for column in range(limit):
        colspan, rowspan = row_spans[column]
        if not colspan or rowspan != 1:
            return 1
        family, style, size = row_faces[column]
        tallest = max(tallest, size)
        text = row[column]
        if not text or not fit.measurable(text):
            continue
        room = sum(widths[column:column + colspan]) - 2 * fit.PAD
        wanted = max(wanted, len(fit.wrap(text, family, style, size, room)))
    if wanted < 2 or tallest <= 0:
        return 1
    return max(1, min(wanted, int(height // tallest)))


def _split_rows(rows, widths, heights, tops, spans, faces, borders, colors):
    """Give a row the sub-rows its cells were really set over.

    `_fit_cells` re-distributes a wrapped cell down the rows it ALREADY
    spans -- the shape `dp_tes` hands it, where a two-line cell arrives as
    one rowspan-2 cell over a covered row. A plain lattice hands it
    nothing to work with: pdfplumber recovers one ruled row per printed
    row, so on `dp_tes2` "NILAI HURUF", "FPT21 03" and "DASAR-DASAR
    PERLINDUNGAN TANAMAN" -- each set over two lines inside one 22.68pt
    row -- arrive as plain rowspan-1 cells. The only answer left there is
    to shrink, and these need far more than `fit.MIN_SCALE` allows: 65
    cells still overprinted the column beside them by 528pt in total.

    So the rows that need them are given their sub-rows here, BEFORE
    `_fit_cells` runs. A row whose neediest cell wants N lines and whose
    own height has room for N becomes N sub-rows tiling exactly the same
    extent, with every cell in it a rowspan-N cell at the first sub-row.
    `_fit_cells` then does exactly what it already does and nothing new:
    the wrapped cells split down their span one line per sub-row, and a
    one-line cell keeps the whole span and is drawn at the row's full
    height, unchanged.

    Mutates all seven lists in place, by slice assignment, because
    `_measured_table` holds its own references to them. They are left
    untouched unless they all agree about the table's shape --
    `table_rows` and `table_cells` are two independent readings and a
    malformed pack can disagree.
    """
    lists = (rows, heights, tops, spans, faces, borders, colors)
    if len({len(each) for each in lists}) != 1:
        return

    out = tuple([] for _ in lists)
    for index, row in enumerate(rows):
        parts = _row_parts(row, widths, heights[index], spans[index],
                           faces[index])
        if parts < 2:
            for bucket, source in zip(out, lists):
                bucket.append(source[index])
            continue
        # Offsets are cut from the row's own height and the last one is
        # the height itself, so the sub-rows tile the original extent
        # exactly -- `tops[i] + heights[i] == tops[i + 1]` still holds,
        # which is what `metrics.row_overruns` scores.
        height, top = heights[index], tops[index]
        offsets = [round(height * part / parts, 2) for part in range(parts)]
        offsets.append(height)
        for part in range(parts):
            first = part == 0
            out[0].append(list(row) if first else [""] * len(row))
            out[1].append(round(offsets[part + 1] - offsets[part], 2))
            out[2].append(round(top + offsets[part], 2))
            out[3].append([[colspan, parts] if first else [0, 0]
                           for colspan, _ in spans[index]])
            out[4].append([list(face) for face in faces[index]])
            out[5].append(list(borders[index]) if first
                          else [""] * len(borders[index]))
            out[6].append(list(colors[index]))

    for target, source in zip(lists, out):
        target[:] = source


def _fit_cells(rows, widths, tops, spans, faces, borders, colors):
    """Make every cell's text fit the box its column and row give it.

    `Cell` never wraps, so a string wider than its column prints straight
    over the column beside it. Two shapes of answer, in this order:

    * **Split down the rows the cell already spans.** A cell the source
      printed over two lines arrives here as ONE rowspan-2 cell holding
      both lines' text -- the row beneath it is a covered `[0, 0]`
      position with nothing of its own to draw. So the wrapped lines are
      handed back to those rows as ordinary rowspan-1 cells, one line
      each. Nothing about the drawn result changes except where the text
      sits: the border codes are split with the text, `T` staying with
      the first line and `B` with the last, so the same four edges are
      stroked over the same total extent and no rule appears between the
      lines. Both generators then draw it with no change at all -- no
      `MultiCell`, no cursor arithmetic, and nothing that template mode's
      SetXY-free contract would forbid.
    * **Shrink to fit**, when there are no rows to split into -- a
      single-row cell, or a line that needs more lines than the cell has
      rows. `fit.MIN_SCALE` floors it.

    Between those two, a cell whose rowspan is at least 2 but whose FULL
    size wraps into more lines than that rowspan holds gets one more try:
    the same floor-shrink the single-line fallback would apply, re-wrapped.
    `dp_tes5`'s "Kode Matakuliah Code" header is the case this is for --
    at its recorded 9pt it wraps to 3 lines ("Kode" / "Matakuliah" /
    "Code") but only spans 2 rows, so without this it fell straight to a
    single squashed line that still overflowed its column at the floor
    (7.56pt measures 81.07pt in a 76.54pt box). Shrunk first, the same
    text wraps to exactly 2 lines ("Kode Matakuliah" / "Code") that split
    across the rows normally. If the shrink still does not get it under
    the rowspan, the single-line fallback below is unchanged.

    Mutates the per-cell lists in place; `rows` must already be a copy.
    `table_rows` and `table_cells` are two independent readings of one
    table and a malformed pack can disagree about the shape, so every
    index is checked rather than assumed.
    """
    for index, row in enumerate(rows):
        if index >= min(len(spans), len(tops), len(faces), len(borders)):
            break
        for column, text in enumerate(row):
            if column >= min(len(spans[index]), len(widths),
                             len(faces[index]), len(borders[index])):
                break
            colspan, rowspan = spans[index][column]
            if not colspan or not text or not fit.measurable(text):
                continue
            family, style, size = faces[index][column]
            room = sum(widths[column:column + colspan]) - 2 * fit.PAD
            lines = fit.wrap(text, family, style, size, room)
            rowspan = min(rowspan, len(tops) - index, len(rows) - index)
            while rowspan > 1 and len(rows[index + rowspan - 1]) <= column:
                rowspan -= 1
            if rowspan > 1 and len(lines) > rowspan:
                shrunk = fit.fitted_size(text, family, style, size, room)
                retry = fit.wrap(text, family, style, shrunk, room)
                if 2 <= len(retry) <= rowspan:
                    lines, size = retry, shrunk
            if len(lines) < 2 or len(lines) > rowspan:
                faces[index][column][2] = fit.fitted_size(
                    text, family, style, size, room)
                continue
            border = borders[index][column]
            for offset, line in enumerate(lines):
                last = offset == len(lines) - 1
                target = index + offset
                rows[target][column] = line
                # The final line keeps whatever is left of the span, so a
                # three-row cell wrapping into two still stops at its own
                # bottom edge rather than a row early.
                spans[target][column] = [colspan,
                                         rowspan - offset if last else 1]
                edges = border
                if offset:
                    edges = edges.replace("T", "")
                if not last:
                    edges = edges.replace("B", "")
                borders[target][column] = edges
                faces[target][column] = [family, style, size]
                colors[target][column] = colors[index][column]


def _measured_table(entry, rows, cells, rules) -> tuple[list[dict], list[str]]:
    ncols = max((len(row) for row in cells), default=0) or len(rows[0])
    x, y, widths, heights, tops, spans = _grid(cells, ncols)
    # Copied before `_fit_cells` rewrites a wrapped cell's text into the
    # rows below it: `rows` is the docpack's own table reading, and the
    # pack is read by more than this.
    rows = [list(row) for row in rows]

    warnings: list[str] = []
    faces, borders, colors = [], [], []
    for row in cells:
        row_default = next((cell["font"] for cell in row
                            if cell and cell.get("font")), {})
        face_row, border_row, color_row = [], [], []
        for cell in row:
            font = (cell or {}).get("font") or row_default or {}
            family, style, warning = map_font(font)
            if warning:
                warnings.append(warning)
            face_row.append([family, style,
                             round(float(font.get("size")
                                         or FALLBACK_CELL_FONT[1]), 2)])
            border_row.append(_cell_border(cell, rules) if cell else "")
            color_row.append(font.get("color"))
        faces.append(face_row)
        borders.append(border_row)
        colors.append(color_row)

    _split_rows(rows, widths, heights, tops, spans, faces, borders, colors)
    _fit_cells(rows, widths, tops, spans, faces, borders, colors)

    return ([{"op": "table", "x": x, "y": y, "rows": rows, "widths": widths,
              "heights": heights, "fonts": faces, "borders": borders,
              "tops": tops, "colors": colors, "spans": spans}],
            warnings)


def _uniform_table(entry, rows) -> tuple[list[dict], list[str]]:
    """Today's geometry-free behaviour, kept exactly, plus a warning.

    The only change is position: the grid starts at the manifest entry's
    own bbox rather than a hardcoded x=40 with no y, so it can sort into
    document position with everything else on the page.
    """
    ncols = len(rows[0])
    width = round(UNIFORM_TABLE_WIDTH / ncols, 2)
    bbox = entry.get("bbox") or [40.0, 0.0, 40.0 + UNIFORM_TABLE_WIDTH, 0.0]
    x, y, _, _ = geometry.to_rect(bbox)
    family, size = FALLBACK_CELL_FONT
    faces = [[[family, "B" if index == 0 else "", size] for _ in row]
             for index, row in enumerate(rows)]
    tops = [round(y + index * UNIFORM_ROW_HEIGHT, 2) for index in range(len(rows))]
    return ([{"op": "table", "x": x, "y": y, "rows": rows,
              "widths": [width] * ncols,
              "heights": [UNIFORM_ROW_HEIGHT] * len(rows),
              "fonts": faces,
              "borders": [["LTRB" for _ in row] for row in rows],
              "tops": tops,
              "colors": [[None for _ in row] for row in rows]}],
            [f"table {entry['id']}: no cell geometry; emitted with "
             "uniform widths"])


def _cell_edges(cell) -> tuple[tuple[str, tuple[float, float, float, float]], ...]:
    """A cell's four ("L"/"T"/"R"/"B", segment) pairs, in that order.

    The single definition of a cell's edge geometry, used by `_cell_border`
    to ask which of the cell's edges have a rule along them. That answers
    which border CODES the cell carries; it does not say where the border
    is drawn, because `emit._table_lines` strokes it at the grid geometry
    `_grid` computes, not at the cell's bbox. `_emitted_borders` is what
    knows the difference, and `consumed_rules` suppresses against that --
    a rule suppressed without its edge being drawn is a line that vanishes
    from the output.

    Segments are `(ax, ay, bx, by)` in pdfplumber's top-down space, which
    is what `_rule_covers` expects.
    """
    x, y, width, height = geometry.to_rect(cell["bbox"])
    return (("L", (x, y, x, y + height)),
            ("T", (x, y, x + width, y)),
            ("R", (x + width, y, x + width, y + height)),
            ("B", (x, y + height, x + width, y + height)))


def _cell_border(cell, rules) -> str:
    """The subset of "LTRB" whose edges have a rule along them."""
    return "".join(code for code, segment in _cell_edges(cell)
                   if any(_rule_covers(rule, segment) for rule in rules))


def _emitted_borders(cells, rules) -> list[tuple[float, float, float, float]]:
    """Every segment a `Cell` border of this table will actually stroke.

    Two geometries are in play and they are not the same one. `_cell_border`
    reads a cell's own bbox edges to decide which of "LTRB" that cell
    carries; `emit._table_lines` then strokes those codes against the GRID
    -- column left at `x + sum(widths[:c])`, column right a whole
    `widths[c]` further on, row top at `tops[r]` and row bottom
    `heights[r]` below it -- where a width is the per-column MAXIMUM cell
    width. On `dp_tes` page 1 the two disagree by hundreds of points, so a
    rule can sit on a cell edge while no border is stroked anywhere near
    it. This yields the stroked segments, in `_rule_covers`' `(ax, ay, bx,
    by)` form, so `consumed_rules` can prove what is drawn end-to-end.

    A `None` cell draws no border (`_measured_table` records `""` for it)
    and contributes nothing.
    """
    # `table_ops`' own guard, repeated: a grid with no non-null cell has no
    # measured geometry, so it is drawn by `_uniform_table`, which never
    # consults `rules` and so redraws none of them.
    if not any(cell for row in cells for cell in row):
        return []
    x, _y, widths, heights, tops, spans = _grid(
        cells, max(len(row) for row in cells))

    edges = [x]
    for width in widths:
        edges.append(round(edges[-1] + width, 2))

    segments: list[tuple[float, float, float, float]] = []
    for index, row in enumerate(cells):
        for column, cell in enumerate(row):
            if not cell:
                continue
            # A spanning cell's border is stroked around its whole extent,
            # so the segment reaches to the far edge of the last column and
            # row it covers -- not one cell on.
            colspan, rowspan = spans[index][column]
            border = _cell_border(cell, rules)
            top = tops[index]
            last = min(index + rowspan - 1, len(tops) - 1)
            bottom = round(tops[last] + heights[last], 2)
            left = edges[column]
            right = edges[min(column + colspan, len(edges) - 1)]
            if "L" in border:
                segments.append((left, top, left, bottom))
            if "T" in border:
                segments.append((left, top, right, top))
            if "R" in border:
                segments.append((right, top, right, bottom))
            if "B" in border:
                segments.append((left, bottom, right, bottom))
    return segments


def consumed_rules(cells, rules: list[dict]) -> list[int]:
    """Indices into `rules` of every rule a border of this table redraws.

    Suppression has to be guarded on the segments that are STROKED, not the
    cell edge that was measured: `_cell_border` derives a cell's border
    codes from its own bbox, while `emit._table_lines` draws them at the
    grid `_grid` builds from per-column maximum widths and per-row
    `tops`/`heights`. `_emitted_borders` supplies those real segments, then
    `_segments_cover_rule` requires their co-linear union to cover the
    source rule end-to-end. Merely landing one short border on a long rule
    is not replacement, nor is drawing the border on a nearby axis.

    `common._absolute_ops` drops what is reported here from the page's op
    stream: emitting them as `Line` calls as well draws the lattice twice
    -- 35 of `dp_tes` page 1's 52 rules, and all 14 of `dp_tes3` page 1's.

    Indices, not the dicts: rule dicts are unhashable, and the caller
    removes by object identity, for which an index into the list it already
    holds is the direct answer.

    `cells` is `pack.table_cells(...)`'s return value -- `None` when the
    pack captured no cell geometry, and possibly holding `None` cells. Both
    yield `[]`, which is correct rather than merely safe: without cell
    geometry `table_ops` takes the `_uniform_table` path, which never
    consults `rules`, so nothing it emits would redraw a suppressed rule.
    """
    if not cells:
        return []
    segments = _emitted_borders(cells, rules)
    return [index for index, rule in enumerate(rules)
            if _segments_cover_rule(rule, segments)]


def table_owned_rules(cells, rules: list[dict]) -> list[int]:
    """Indices of rules that describe at least one measured table edge.

    This is deliberately broader than :func:`consumed_rules`.  A flowing
    template delegates its lattice to the generated table even when that
    table's normalized grid will stroke the edge at a slightly different
    coordinate.  Absolute output cannot make that trade-off and continues
    to require exact end-to-end replacement through ``consumed_rules``.
    """
    if not cells:
        return []
    edges = [segment for row in cells for cell in row if cell
             for _code, segment in _cell_edges(cell)]
    return [index for index, rule in enumerate(rules)
            if any(_rule_covers(rule, edge) for edge in edges)]


def _segments_cover_rule(rule, segments) -> bool:
    """Whether co-linear emitted segments replace all of ``rule``.

    ``_rule_covers`` answers the opposite question: whether a source rule is
    close and long enough to assign one cell-edge border code.  Suppression
    needs stronger evidence.  The border segments must be on the same rounded
    axis and their union must cover the source rule without gaps.
    """
    horizontal = rule["dir"] == "h"
    axis = rule["y"] if horizontal else rule["x"]
    start = rule["x"] if horizontal else rule["y"]
    length = rule["w"] if horizontal else rule["h"]
    end = start + length
    if end < start:
        start, end = end, start

    intervals = []
    for ax, ay, bx, by in segments:
        if horizontal:
            if ay != by or abs(ay - axis) > EMITTED_BORDER_TOL:
                continue
            intervals.append((min(ax, bx), max(ax, bx)))
        else:
            if ax != bx or abs(ax - axis) > EMITTED_BORDER_TOL:
                continue
            intervals.append((min(ay, by), max(ay, by)))

    covered = start
    for left, right in sorted(intervals):
        if right < covered - EMITTED_BORDER_TOL:
            continue
        if left > covered + EMITTED_BORDER_TOL:
            break
        covered = max(covered, right)
        if covered >= end - EMITTED_BORDER_TOL:
            return True
    return False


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
