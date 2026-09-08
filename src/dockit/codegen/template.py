"""Template mode: rows -> PHP in the `example_report` idiom.

Fully flowing. There is no `SetXY` here at all: vertical position comes from
`Ln()` gaps between rows, horizontal from each row's alignment against
`$r_width`. That is what lets a longer value re-centre itself, and it is the
whole difference from `absolute`, which pins every run.

Everything emitted is millimetres EXCEPT a font size, which both libraries
take in points whatever unit the document was constructed with.
"""

import statistics

from . import rows
from .emit import php_string

MM_PER_PT = 25.4 / 72
DEFAULT_REQUIRE_FPDF = "require_once __DIR__ . '/fpdf/fpdf.php';"
DEFAULT_REQUIRE_TCPDF = "require_once __DIR__ . '/vendor/autoload.php';"

# `resolve_align`/`infer_alignment` speak the full word; TCPDF/FPDF's `Cell`
# takes the one-letter code. Kept as a mapping, not a `[0].upper()` slice, so
# an unrecognised word still falls back to 'L' instead of raising.
ALIGN_CODE = {"left": "L", "center": "C", "right": "R"}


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
        mar_side = mm(min(op["x"] for op in runs))
        mar_top = mm(min(op["y"] for op in runs))
        linesize = mm(statistics.median([op["h"] for op in runs]))
        faces: dict[tuple, int] = {}
        for op in runs:
            key = (op["family"], op["size"])
            faces[key] = faces.get(key, 0) + 1
        family, size = max(faces.items(), key=lambda kv: kv[1])[0]
    else:
        mar_side = mar_top = linesize = 0.0
        family, size = "helvetica", 11.0
    return {"mar_side": mar_side, "mar_top": mar_top,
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


def _value(text: str, bindings: dict[str, str] | None) -> str:
    """A PHP literal, or the bare variable this text is bound to."""
    if bindings and text in bindings:
        return bindings[text]
    return php_string(text)


def _row_lines(row: dict, font: _Font, r_width_expr: str,
              bindings: dict[str, str] | None = None) -> list[str]:
    """One visual row: a full-width Cell, or a padded chain of them."""
    out: list[str] = []
    if row["gap_before"]:
        out.append(f"$pdf->Ln({_num(mm(row['gap_before']))});")
    if row.get("anchor"):
        out.append(f"// anchored in source at y={_num(mm(row['top']))}mm")

    height = _num(mm(row["bottom"] - row["top"]))
    cells = row["cells"]
    align = ALIGN_CODE.get(row["align"], "L")

    if len(cells) == 1:
        cell = cells[0]
        out += font.line(cell["family"], cell["style"], cell["size"])
        out.append(f"$pdf->Cell({r_width_expr}, {height}, "
                   f"{_value(cell['text'], bindings)}, $border, 1, "
                   f"{php_string(align)});")
        return out

    for index, cell in enumerate(cells):
        out += font.line(cell["family"], cell["style"], cell["size"])
        last = index == len(cells) - 1
        out.append(f"$pdf->Cell({_num(mm(cell['w']))}, {height}, "
                   f"{_value(cell['text'], bindings)}, $border, "
                   f"{1 if last else 0}, {php_string(align)});")
        if not last:
            gap = cells[index + 1]["x"] - (cell["x"] + cell["w"])
            if gap > 0:
                out.append(f"$pdf->Cell({_num(mm(gap))}, {height}, '', "
                           "$border, 0, 'L');")
    return out


def _table_lines(row: dict, font: _Font,
                 bindings: dict[str, str] | None = None) -> list[str]:
    """A table grid, flowing: a Cell chain per row, Ln between them.

    No SetX: in a flowing document the cursor is already at the left margin
    after each Ln, which is where a full-width grid starts.
    """
    op = row["op"]
    out: list[str] = []
    if row["gap_before"]:
        out.append(f"$pdf->Ln({mm(row['gap_before'])});")
    for index, cells in enumerate(op["rows"]):
        height = _num(mm(op["heights"][index]))
        for column, text in enumerate(cells):
            width = _num(mm(op["widths"][column]))
            family, style, size = op["fonts"][index][column]
            border = op["borders"][index][column]
            out += font.line(family, style, size)
            last = column == len(cells) - 1
            out.append(f"$pdf->Cell({width}, {height}, "
                       f"{_value(text, bindings)}, "
                       f"{php_string(border) if border else '0'}, "
                       f"{1 if last else 0}, 'L');")
    return out


def generate(ir: dict, *, lib_path: str | None = None,
             class_name: str = "FPDF",
             bindings: dict[str, str] | None = None,
             declarations: dict[str, str] | None = None) -> str:
    is_tcpdf = class_name.upper().startswith("TCPDF")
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
            lines.append(f"{var} = {php_string(value)};")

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
        lines.append("$pdf->AddPage();")
        font = _Font(modal)
        for row in page.get("rows", []):
            if row.get("kind") == "table":
                lines += _table_lines(row, font, bindings)
            else:
                lines += _row_lines(row, font, "$r_width", bindings)
        lines.append("")

    lines += [("$pdf->Output(__DIR__ . '/output.pdf', 'F');" if is_tcpdf
               else "$pdf->Output('F', __DIR__ . '/output.pdf');"), ""]
    return "\n".join(lines)
