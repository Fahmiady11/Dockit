"""Template mode: rows -> PHP in the `example_report` idiom.

Fully flowing. There is no `SetXY` here at all: vertical position comes from
`Ln()` gaps between rows, horizontal from each row's alignment against
`$r_width`. That is what lets a longer value re-centre itself, and it is the
whole difference from `absolute`, which pins every run.

Everything emitted is millimetres EXCEPT a font size, which both libraries
take in points whatever unit the document was constructed with.
"""

import statistics

from . import geometry, rows
from .emit import (ALIGN_CODE, cell_align, fpdf_safe, php_string,
                   steps_cursor)

MM_PER_PT = 25.4 / 72
# Both resolve against a composer install -- see `fpdf.DEFAULT_REQUIRE`.
DEFAULT_REQUIRE_FPDF = "require_once __DIR__ . '/vendor/autoload.php';"
DEFAULT_REQUIRE_TCPDF = "require_once __DIR__ . '/vendor/autoload.php';"

# The ops this module lifts out of the flow. It is `geometry.GRAPHIC_OPS`
# -- box and rule, the background layer `order_ops` sorts ahead of every
# content op -- PLUS `image`, which `order_ops` does NOT put in that layer:
# an image sorts among the content ops by (y, x), alongside `run` and
# `table`. It is added here because `Image()`, like `Line()` and `Rect()`,
# takes its own coordinates and never moves the cursor, so it cannot be
# placed by a flowing row. `GRAPHIC_OPS` is referenced rather than
# retyped so the two definitions of the background layer cannot drift.
GRAPHIC_KINDS = geometry.GRAPHIC_OPS + ("image",)

GRAPHIC_HEADER = [
    "// --- anchored layer: absolute mm coordinates, does NOT flow with",
    "// the rows below. Line/Rect/Image take their own coordinates and",
    "// never move the cursor, so drawing them here is safe -- but they",
    "// also never re-position when a bound value changes length. That is",
    "// correct for a masthead or a footer outline; a rule that must",
    "// follow the text belongs in the flow, placed by hand.",
]


def mm(pt: float) -> float:
    """Points -> millimetres, 2dp. The only unit conversion in this module."""
    return round(float(pt) * MM_PER_PT, 2)


def _num(value: float) -> str:
    """A millimetre or point value, always rendered to 2dp.

    `f"{value}"` drops a trailing zero (18.9, not 18.90), which is wrong
    twice over here: the config block's own docstring-derived numbers
    assert the trailing zero, and a reader scanning a column of Cell
    widths does not want some at 1dp and some at 2."""
    return f"{value:.2f}"


def layout_vars(page: dict) -> dict:
    """The named layout block, derived from the page's own measurements.

    `d_font`/`d_size` are the MODAL family and size, not the mean: the point
    is that most `SetFont` calls can then be written against the variables,
    which is what makes the face editable in one place.
    """
    runs = [op for op in page["ops"] if op["op"] == "run"]
    if runs:
        mar_side_pt = min(op["x"] for op in runs)
        mar_side = mm(mar_side_pt)
        mar_top = mm(min(op["y"] for op in runs))
        linesize = mm(statistics.median([op["h"] for op in runs]))
        faces: dict[tuple, int] = {}
        for op in runs:
            key = (op["family"], op["size"])
            faces[key] = faces.get(key, 0) + 1
        family, size = max(faces.items(), key=lambda kv: kv[1])[0]
    else:
        mar_side_pt = 0.0
        mar_side = mar_top = linesize = 0.0
        family, size = "helvetica", 11.0
    return {"mar_side": mar_side, "mar_top": mar_top,
            "mar_side_pt": mar_side_pt,
            "p_width": mm(page["width"]), "p_height": mm(page["height"]),
            "r_width": mm(page["width"]) - mar_side * 2,
            "linesize": linesize, "d_font": family, "d_size": size}


def _config_block(v: dict) -> list[str]:
    return [
        f"$mar_side  = {_num(v['mar_side'])};   // mm",
        f"$mar_top   = {_num(v['mar_top'])};   // mm",
        f"$p_width   = {_num(v['p_width'])};  // mm",
        f"$p_height  = {_num(v['p_height'])};  // mm",
        "$r_width   = $p_width - ($mar_side * 2);",
        f"$linesize  = {_num(v['linesize'])};    // mm",
        "$border    = 0;",
        f"$d_font    = {php_string(v['d_font'])};",
        f"$d_size    = {_num(v['d_size'])};   // POINTS, not mm",
    ]


def _graphic_lines(page: dict) -> list[str]:
    """The page's boxes, rules and images at their own mm coordinates.

    Filtered from `page["ops"]`, never re-sorted, because `order_ops` has
    already put those ops in the order they must be drawn in: boxes first,
    then rules, so a filled box cannot paint over the lattice it frames.
    Images are not in that background layer -- `order_ops` sorts them
    among the content ops by (y, x) -- but a filter preserves order, so
    lifting them out leaves them after every box and rule, and the whole
    block is emitted before the first row (`generate`), which is why every
    `Image()` still precedes every `Cell`.

    Line width is converted like any other length. FPDF's own default is
    0.567pt, which is 0.2mm in a mm-unit document, so passing an
    unconverted 0.567 would draw a line nearly three times too thick. The
    last graphic's width stays in effect for whatever follows, exactly as
    `emit._State` leaves it in absolute mode.

    A rule's far endpoint is converted from the SUM in points --
    `mm(x + w)`, not `mm(x) + mm(w)`. On the reference fixture those give
    105.83 and 105.84; absolute mode adds in points too.
    """
    graphics = [op for op in page["ops"] if op["op"] in GRAPHIC_KINDS]
    if not graphics:
        return []

    out = list(GRAPHIC_HEADER)
    width = None
    for op in graphics:
        kind = op["op"]
        if kind == "rule":
            value = mm(op["width"])
            if value != width:
                width = value
                out.append(f"$pdf->SetLineWidth({_num(value)});")
            if op["dir"] == "h":
                out.append(
                    f"$pdf->Line({_num(mm(op['x']))}, {_num(mm(op['y']))}, "
                    f"{_num(mm(op['x'] + op['w']))}, {_num(mm(op['y']))});")
            else:
                out.append(
                    f"$pdf->Line({_num(mm(op['x']))}, {_num(mm(op['y']))}, "
                    f"{_num(mm(op['x']))}, {_num(mm(op['y'] + op['h']))});")
        elif kind == "box":
            style = ("DF" if op["stroke"] and op["fill"]
                     else "F" if op["fill"] else "D")
            if op["fill"]:
                red, green, blue = geometry.rgb(op["fill"])
                out.append(f"$pdf->SetFillColor({red}, {green}, {blue});")
            if op["stroke"]:
                value = mm(op["width"])
                if value != width:
                    width = value
                    out.append(f"$pdf->SetLineWidth({_num(value)});")
            out.append(
                f"$pdf->Rect({_num(mm(op['x']))}, {_num(mm(op['y']))}, "
                f"{_num(mm(op['w']))}, {_num(mm(op['h']))}, "
                f"{php_string(style)});")
        elif kind == "image":
            out.append(
                f"$pdf->Image(__DIR__ . "
                f"{php_string('/images/' + op['name'])}, "
                f"{_num(mm(op['x']))}, {_num(mm(op['y']))}, "
                f"{_num(mm(op['w']))}, {_num(mm(op['h']))});")
    out.append("")
    return out


class _Font:
    """Tracks the last emitted face so an unchanged one is not restated."""

    def __init__(self, modal: tuple):
        self.modal = modal
        self.current = None

    def line(self, family: str, style: str, size: float) -> list[str]:
        key = (family, style, size)
        if key == self.current:
            return []
        self.current = key
        if (family, size) == self.modal:
            return [f"$pdf->SetFont($d_font, {php_string(style)}, $d_size);"]
        return [f"$pdf->SetFont({php_string(family)}, {php_string(style)}, "
                f"{size});"]


def _value(text: str, bindings: dict[str, str] | None, *,
          transliterate: bool = False) -> str:
    """A PHP literal, or the bare variable this text is bound to.

    `transliterate` must be `True` only when `class_name` is FPDF's (see
    `generate`'s `is_tcpdf`) -- FPDF's Latin-1 core fonts cannot encode a
    character like U+2019 straight through (`emit.fpdf_safe`), while
    TCPDF's UTF-8 input handling already renders it correctly and must be
    left alone.
    """
    if bindings and text in bindings:
        return bindings[text]
    if transliterate:
        text = fpdf_safe(text)
    return php_string(text)


def _lead_pad(x: float, v: dict) -> float:
    """The indent, in mm, a row starting at `x` needs to hold its position.

    A flowing row starts at the left margin, so anything measured further in
    loses its horizontal position entirely -- 187.7mm of it, for the
    reference document's `Nomor:` line. An empty leading `Cell` restores it
    without a single `SetX`, which is the one thing this mode may not emit.

    0.0 means "already at the margin, emit nothing", so a row that is
    correctly placed today is untouched. The threshold is `rows.EDGE_TOL`,
    the horizontal constant -- NOT the vertical row-grouping window.
    """
    if x <= v["mar_side_pt"] + rows.EDGE_TOL:
        return 0.0
    return round(mm(x) - v["mar_side"], 2)


def _row_lines(row: dict, font: _Font, r_width_expr: str,
              bindings: dict[str, str] | None = None,
              v: dict | None = None, *,
              transliterate: bool = False) -> list[str]:
    """One visual row: a full-width Cell, or a padded chain of them."""
    out: list[str] = []
    if row["gap_before"]:
        out.append(f"$pdf->Ln({_num(mm(row['gap_before']))});")
    if row.get("anchor"):
        out.append(f"// anchored in source at y={_num(mm(row['top']))}mm")

    height = _num(mm(row["bottom"] - row["top"]))
    cells = row["cells"]
    align = ALIGN_CODE.get(row["align"], "L")
    # A centred row keeps the full-width path even when it is indented:
    # re-centring a longer value against `$r_width` is the whole point of
    # 'C', and a leading pad would freeze it at the measured indent instead.
    pad = 0.0 if (v is None or align == "C") else _lead_pad(cells[0]["x"], v)
    if pad:
        out.append(f"$pdf->Cell({_num(pad)}, {height}, '', $border, 0, 'L');")

    if len(cells) == 1:
        cell = cells[0]
        out += font.line(cell["family"], cell["style"], cell["size"])
        width = _num(mm(cell["w"])) if pad else r_width_expr
        out.append(f"$pdf->Cell({width}, {height}, "
                   f"{_value(cell['text'], bindings, transliterate=transliterate)}, "
                   f"$border, 1, {php_string(align)});")
        return out

    for index, cell in enumerate(cells):
        out += font.line(cell["family"], cell["style"], cell["size"])
        last = index == len(cells) - 1
        out.append(f"$pdf->Cell({_num(mm(cell['w']))}, {height}, "
                   f"{_value(cell['text'], bindings, transliterate=transliterate)}, "
                   f"$border, {1 if last else 0}, {php_string(align)});")
        if not last:
            gap = cells[index + 1]["x"] - (cell["x"] + cell["w"])
            # A gap narrower than half a hundredth of a millimetre rounds
            # to 0.00, and `Cell(0.00, ...)` stretches to the right margin
            # rather than stepping nothing -- it would push every cell
            # after it off the page. See `emit.steps_cursor`.
            if gap > 0 and steps_cursor(mm(gap)):
                out.append(f"$pdf->Cell({_num(mm(gap))}, {height}, '', "
                           "$border, 0, 'L');")
    return out


def _table_lines(row: dict, font: _Font,
                 bindings: dict[str, str] | None = None,
                 v: dict | None = None, *,
                 transliterate: bool = False) -> list[str]:
    """A table grid, flowing: a Cell chain per row, Ln between them.

    No SetX: in a flowing document the cursor is already at the left margin
    after each Ln, and an indented grid gets there with an empty leading
    Cell -- on EVERY grid row, because each row's `ln=1` returns the cursor
    to the margin again.

    A cell's align code comes from `emit.cell_align` reading the same
    `aligns` matrix absolute mode reads, so one grid cannot be aligned
    two ways by the two modes. It is a per-CELL answer here, unlike a
    flowing text row's single `row["align"]`: the source centres a
    table's headings and its short values but ranges the course-name
    column left, and the grid has to reproduce both in one row.
    """
    op = row["op"]
    aligns = op.get("aligns")
    out: list[str] = []
    if row["gap_before"]:
        out.append(f"$pdf->Ln({_num(mm(row['gap_before']))});")
    pad = 0.0 if v is None or op.get("x") is None else _lead_pad(op["x"], v)
    spans = op.get("spans")
    tops, heights = op.get("tops"), op["heights"]
    for index, cells in enumerate(op["rows"]):
        height = _num(mm(heights[index]))
        if pad:
            out.append(f"$pdf->Cell({_num(pad)}, {height}, '', "
                       "$border, 0, 'L');")
        covered_until = 0
        for column, text in enumerate(cells):
            last = column == len(cells) - 1
            if column < covered_until:
                # Covered by a colspan earlier in THIS row: that cell's
                # own width already accounted for this column, so nothing
                # steps the cursor over it a second time. If it was the
                # row's last column, though, the covering cell's own
                # `Cell` did not carry `ln=1` (it was not itself last), so
                # this position still owes the row its line break.
                if last:
                    out.append(f"$pdf->Cell(0, {height}, '', 0, 1, 'L');")
                continue
            colspan, rowspan = (spans[index][column] if spans else (1, 1))
            if not colspan:
                # Covered by a rowspan from an EARLIER row: no text, no
                # border, but the column still has to be stepped over --
                # see emit._table_lines for the same reasoning.
                width = mm(op["widths"][column])
                if not steps_cursor(width):
                    # Measures nothing, so `Cell` would stretch it to the
                    # right margin instead of stepping over it (see
                    # `emit.steps_cursor`). The row still owes its line
                    # break if this was the last column.
                    if last:
                        out.append(f"$pdf->Cell(0, {height}, '', 0, 1, 'L');")
                    continue
                out.append(f"$pdf->Cell({_num(width)}, "
                           f"{height}, '', 0, {1 if last else 0}, 'L');")
                continue
            covered_until = column + colspan
            # Summed in POINTS before conversion, like every other length
            # here: mm(120) is 42.33 while mm(60) + mm(60) is 42.34.
            width = _num(mm(sum(op["widths"][column:column + colspan])))
            cell_height = height
            spanning = False
            if tops and rowspan > 1:
                end = min(index + rowspan - 1, len(tops) - 1)
                cell_height = _num(mm(tops[end] + heights[end] - tops[index]))
                spanning = cell_height != height
            family, style, size = op["fonts"][index][column]
            border = op["borders"][index][column]
            out += font.line(family, style, size)
            # `ln=1` breaks by the CELL's height, and a rowspan cell is
            # taller than the row it starts in -- it would step the
            # flowing cursor past every row its span covers, which those
            # rows then step past again, stretching the grid by the span.
            # Break by the ROW's own height instead, with the same empty
            # `Cell` the covered-last-column case above uses. Absolute
            # mode needs none of this: every row there is placed by its
            # own `SetXY`.
            out.append(f"$pdf->Cell({width}, {cell_height}, "
                       f"{_value(text, bindings, transliterate=transliterate)}, "
                       f"{php_string(border) if border else '0'}, "
                       f"{1 if last and not spanning else 0}, "
                       f"{php_string(cell_align(aligns, index, column))});")
            if last and spanning:
                out.append(f"$pdf->Cell(0, {height}, '', 0, 1, 'L');")
    return out


def _add_page(page: dict, first: dict) -> str:
    """`AddPage(...)`, sized only when this page differs from the first.

    The millimetre counterpart of `emit.page_break`. The config block stays
    single -- it is the template's editable surface, and per-page variables
    would defeat that -- but a page whose size or orientation differs must
    still say so here, or it silently inherits page 1's `array(w, h)`.
    """
    if (page.get("orient"), page.get("width"), page.get("height")) == (
            first.get("orient"), first.get("width"), first.get("height")):
        return "$pdf->AddPage();"
    return (f"$pdf->AddPage({php_string(page['orient'])}, "
            f"array({_num(mm(page['width']))}, "
            f"{_num(mm(page['height']))}));")


def generate(ir: dict, *, lib_path: str | None = None,
             class_name: str = "FPDF",
             bindings: dict[str, str] | None = None,
             declarations: dict[str, str] | None = None) -> str:
    is_tcpdf = class_name.upper().startswith("TCPDF")
    # FPDF's Latin-1 core fonts cannot encode a character like U+2019
    # straight through (see `emit.fpdf_safe`); TCPDF's UTF-8 input handling
    # already renders it correctly, so this must stay False for TCPDF.
    transliterate = not is_tcpdf
    default_require = DEFAULT_REQUIRE_TCPDF if is_tcpdf else DEFAULT_REQUIRE_FPDF
    require = (f"require_once {php_string(lib_path)};" if lib_path
               else default_require)

    pages = ir["pages"]
    first = pages[0] if pages else {"orient": "P", "width": 595.28,
                                    "height": 841.89, "ops": [], "rows": []}
    v = layout_vars(first)

    lines = [
        "<?php",
        f"// Generated by dockit from {ir['source']} (mode: template).",
        "// This file FLOWS: a row's position depends on the height of",
        "// everything above it. A block that must sit at a fixed position",
        "// should use SetY -- the anchored-seam comments below mark where.",
        require,
        "",
    ] + _config_block(v)

    if declarations:
        lines.append("")
        lines.append("// Fill these in per document:")
        for var, value in sorted(declarations.items()):
            lines.append(f"{var} = "
                         f"{php_string(fpdf_safe(value) if transliterate else value)};")

    lines.append("")

    ctor = (f"{php_string(first['orient'])}, 'mm', "
            f"array({_num(v['p_width'])}, {_num(v['p_height'])})")
    if is_tcpdf:
        lines.append(f"$pdf = new {class_name}({ctor}, true, 'UTF-8', false);")
        lines.append("$pdf->SetPrintHeader(false);")
        lines.append("$pdf->SetPrintFooter(false);")
    else:
        lines.append(f"$pdf = new {class_name}({ctor});")
    lines += ["$pdf->SetMargins($mar_side, $mar_top, $mar_side);",
              "$pdf->SetAutoPageBreak(true, $mar_top);", ""]

    modal = (v["d_font"], v["d_size"])
    for page in pages:
        lines.append(_add_page(page, first))
        lines += _graphic_lines(page)
        font = _Font(modal)
        for row in page.get("rows", []):
            if row.get("kind") == "table":
                lines += _table_lines(row, font, bindings, v,
                                      transliterate=transliterate)
            else:
                lines += _row_lines(row, font, "$r_width", bindings, v,
                                    transliterate=transliterate)
        lines.append("")

    lines += [("$pdf->Output(__DIR__ . '/output.pdf', 'F');" if is_tcpdf
               else "$pdf->Output('F', __DIR__ . '/output.pdf');"), ""]
    return "\n".join(lines)
