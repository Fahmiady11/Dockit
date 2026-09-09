"""docpack sidecars -> the drawing ops both PHP emitters consume.

One builder per op kind, each reading its own sidecar and returning
`(ops, warnings)`. Nothing here raises: a missing sidecar, an unmapped
font, a run without word geometry and an image without a placement all
degrade with a warning, because `codegen` has to leave a runnable .php
behind whatever the docpack turns out to be missing.
"""

from . import geometry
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
            built.append({
                "op": "run", "x": round(x0, 2), "y": top,
                "w": round(x1 - x0, 2), "h": height, "text": text,
                "family": family, "style": style,
                "size": round(float(font.get("size") or DEFAULT_SIZE), 2),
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
                "size": round(float(font.get("size") or DEFAULT_SIZE), 2),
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


def _measured_table(entry, rows, cells, rules) -> tuple[list[dict], list[str]]:
    ncols = max((len(row) for row in cells), default=0) or len(rows[0])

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

    # A cell bbox is a text extent, not a row pitch -- the gap between
    # rows is not in `heights`, so accumulating it via Ln() drifts
    # cumulatively over a tall table. Each row's own measured top is
    # carried instead, so every row is positioned absolutely. A row with
    # no non-null cell (no geometry of its own) falls back to the
    # previous row's top plus that row's height -- or, for row 0, the
    # table's own `y` -- so `tops` is always exactly `len(rows)` long.
    tops = []
    for index, row in enumerate(cells):
        measured = [geometry.to_rect(cell["bbox"])[1] for cell in row if cell]
        if measured:
            tops.append(round(min(measured), 2))
        elif index == 0:
            tops.append(round(y, 2))
        else:
            tops.append(round(tops[index - 1] + heights[index - 1], 2))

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

    return ([{"op": "table", "x": x, "y": y, "rows": rows, "widths": widths,
              "heights": heights, "fonts": faces, "borders": borders,
              "tops": tops, "colors": colors}],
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

    The single definition of a cell's edge geometry. `_cell_border` asks
    which edges have a rule along them; `consumed_rules` asks which rules
    lie along an edge. They must agree on the segments exactly -- a rule
    suppressed without its edge being drawn is a line that vanishes from
    the output -- so neither computes them itself.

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


def consumed_rules(cells, rules: list[dict]) -> list[int]:
    """Indices into `rules` of every rule drawn as one of `cells`' borders.

    The inverse of `_cell_border`, over the same `_cell_edges` segments and
    the same `_rule_covers` predicate, so a rule reported here is exactly a
    rule some cell already draws. `common._absolute_ops` drops those from
    the page's op stream: emitting them as `Line` calls as well draws the
    lattice twice -- 50 of `dp_tes` page 1's 52 rules, and all 14 of
    `dp_tes3` page 1's.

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
    return sorted({index for row in cells for cell in row if cell
                   for _code, segment in _cell_edges(cell)
                   for index, rule in enumerate(rules)
                   if _rule_covers(rule, segment)})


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
