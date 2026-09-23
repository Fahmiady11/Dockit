"""Template mode: rows -> PHP in the `example_report` idiom.

Fully flowing. There is no `SetXY` and no `SetX` here at all: vertical
position comes from `Ln()` gaps between rows, horizontal from each row's
alignment against `$r_width`. That is what lets a longer value re-centre
itself, and it is the whole difference from `absolute`, which pins every run.

The one exception is `_page_top_lines`' single `SetY` per page, which sets
where a page's flow STARTS and pins nothing inside it -- see that function
for why a page has to be able to disagree with `$mar_top`.

Everything emitted is millimetres EXCEPT a font size, which both libraries
take in points whatever unit the document was constructed with.
"""

import math
import statistics

from . import geometry, rows
from .emit import (ALIGN_CODE, FPDF_SUBCLASS, cell_align, cell_color,
                   cell_padding, fpdf_safe, fpdf_subclass_lines, php_string,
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

    `mar_bot` is what is left under the page's own flow. It used to not
    exist and `generate` passed `mar_top` to `SetAutoPageBreak`, which is a
    different measurement entirely: tes6 page 1's first line sits 55.71mm
    down, so the break fired 55.71mm above the paper's bottom edge and tore
    a 49-row transcript in half 8mm before it had actually ended. Deriving
    it from the content means the source's own pages fit on one page each,
    which is the only pagination a faithful template can claim.
    """
    runs = [op for op in page["ops"] if op["op"] == "run"]
    if runs:
        # Tables too: a grid whose left edge stands OUTSIDE every run's
        # x (example1's key/value box starts 2.8pt left of its labels)
        # cannot be walked back with a leading pad, so the margin has
        # to be the grid's own -- or every one of its rows flows 2.8pt
        # right of the anchored rules drawn around it.
        mar_side_pt = min(op["x"] for op in page["ops"]
                          if op["op"] in ("run", "table") and op.get("x") is not None)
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
            "mar_bot": _bottom_margin(page) or 0.0,
            "mar_side_pt": mar_side_pt,
            "p_width": mm(page["width"]), "p_height": mm(page["height"]),
            "r_width": mm(page["width"]) - mar_side * 2,
            "linesize": linesize, "d_font": family, "d_size": size}


def _row_advance(row: dict) -> float:
    """The millimetres one emitted row moves the flowing cursor.

    The gap `_row_lines`/`_table_lines` open with, plus the height of every
    `Cell` in the row that carries `ln=1`. A text row emits exactly one
    such cell, its own measured height; a grid emits one per grid row, and
    a rowspan's taller cell is followed by an empty `Cell` that breaks by
    the ROW's height instead (see `_table_lines`), so the sum is the same
    either way. A leading pad cell carries `ln=0` and moves nothing.

    Converted row by row, NOT summed in points and converted once: the
    generated file holds one 2dp millimetre per `Cell` and the PHP cursor
    really does accumulate those. Over tes6 page 1's 49-row transcript
    they add up 0.36mm BELOW the source's own last baseline, which is
    exactly the margin by which a trigger derived from the source geometry
    would fire one row early -- the reason this is measured off the
    emitted arithmetic rather than read off the ops.

    And a height asked for is not always the height taken: TCPDF raises
    any `Cell` shorter than its own font to the font's height, silently,
    in `Cell()` itself. The generated file sets `setCellHeightRatio(1)`
    and `SetCellPadding(0)`, so that floor is exactly the font size --
    a cell asked for at 8.50pt under a 9.0pt face advances 9.0.
    """
    advance = mm(row["gap_before"]) if row["gap_before"] else 0.0
    if row.get("kind") == "table":
        fonts = row["op"].get("fonts") or ()
        return advance + sum(
            mm(_taken_height(height, fonts[index] if index < len(fonts) else ()))
            for index, height in enumerate(row["op"]["heights"]))
    return advance + mm(_taken_height(row["bottom"] - row["top"],
                                      row.get("cells") or ()))


def _taken_height(asked: float, cells) -> float:
    """`asked` points of `Cell` height, or the font's, whichever TCPDF takes.

    An UPPER bound, deliberately, and it is the sum's floor that is being
    bounded. Only ONE cell in a row carries `ln=1` and advances the
    cursor, and which one it is depends on where the row's colspans fall
    -- on `tes`'s transcript five of the seven grid rows set in 9pt end
    in a colspan whose own 7pt face is what the break inherits, and only
    the two that do not are really raised. Reading that off the ops
    means walking the same `covered_until` the emitter walks, in a second
    place that has to keep agreeing with it; taking the row's TALLEST
    font instead needs nothing but the row.

    Erring high is the safe direction here and erring low is not. This
    feeds `_bottom_margin`, where a flow bottom read too HIGH gives a
    margin too large, a break trigger above the last row, and a page the
    source never had -- which is the whole defect this models. Read too
    low it gives a slightly smaller margin, a trigger further down the
    paper, and nothing else: on `tes` the bound is 1.19mm against the
    0.18mm really taken, and the trigger moves 1mm down a 333mm page.
    """
    sizes = [size for size in
             (cell.get("size") if isinstance(cell, dict) else
              (cell[2] if cell and len(cell) > 2 else None)
              for cell in cells)
             if size]
    return max([asked, *sizes]) if sizes else asked


def _flow_bottom(page: dict) -> float | None:
    """Where the page's last emitted row really ends, in mm down the page.

    `None` when the page places nothing -- the absence of a measurement,
    not a page whose content reaches the paper's edge.

    The start is `min(row["top"])`, which is where the page's flow begins
    whether or not `_page_top_lines` had to say so: when it matches
    `$mar_top` the page already opens there, and when it does not, that is
    the `SetY` that function emits.
    """
    page_rows = page.get("rows") or []
    if not page_rows:
        return None
    y = mm(min(row["top"] for row in page_rows))
    for row in page_rows:
        y = round(y + _row_advance(row), 2)
    return y


# Clearance under the last row, so the page-break trigger cannot land ON
# it. `SetAutoPageBreak`'s trigger is `pageHeight - margin` in PHP floats
# while the cursor is an independent sum of 2dp millimetres, and TCPDF's
# and FPDF's cells do not sum to the same height either: over example2's
# 46 rows TCPDF's flow ran 1.3pt below FPDF's and reached the 47th row
# 0.08pt past the trigger the source's bottom rule had set -- one row on
# a page of its own. A tenth of a millimetre covered the float noise;
# a whole one covers a page-long flow's rounding, and is still under
# three points of the paper's edge.
BREAK_SLACK_MM = 1.0


def _bottom_margin(page: dict) -> float | None:
    """The margin that leaves this page's own flow un-broken.

    Floored, never rounded, to 2dp: rounding could hand back a margin a
    hundredth of a millimetre LARGER than the clearance measured, which is
    a trigger above the last row and so the page break this exists to
    prevent.
    """
    bottom = _flow_bottom(page)
    if bottom is None:
        return None
    clearance = mm(page["height"]) - bottom - BREAK_SLACK_MM
    return max(0.0, math.floor(clearance * 100) / 100)


def _document_bottom_margin(pages: list[dict], fallback: float) -> float:
    """The break trigger every page can live under: the SMALLEST clearance.

    The rest of the config block is page 1's and deliberately so -- one
    editable surface, and `common._margin_drift_warnings` reports a page
    that disagrees rather than growing a second block for it. The bottom
    margin cannot be settled that way, and neither can the side margin
    (`_document_side_margin`), because those failures are not the same
    size as a top margin's. A top margin that is wrong for a page displaces that
    page, and `_page_top_lines` now puts it back; a bottom margin that is
    wrong for ANY page tears that page in half at a row boundary and
    invents a page that was never in the source.

    So: the minimum over the pages that place something. A page that places
    nothing reports `None` and is skipped -- a blank final page would
    otherwise pull the whole document's trigger to the paper's edge.
    """
    measured = [value for value in (_bottom_margin(page) for page in pages)
                if value is not None]
    return min(measured) if measured else fallback


def _document_side_margin(pages: list[dict], fallback: float) -> float:
    """The left margin every page can flow from: the SMALLEST, in points.

    A flowing row starts at `$mar_side` and `_lead_pad` walks it further
    in with an empty leading `Cell`. That works in one direction only, so
    a page laid out LEFT of page 1's margin cannot be placed at all: its
    rows pile up against the margin while a row indented past the margin
    keeps its true x, and the page comes apart internally. `tes5` page 2
    starts at 10.00mm where page 1 starts at 13.00mm, so its whole left
    column was drawn 8.45pt right of the source while the wrapped
    continuation of its thesis title -- the one row indented past 13mm --
    stayed where the source drew it, 8.45pt left of the value it
    continues.

    Taking the minimum keeps the config block a single editable surface
    (the same answer `_document_bottom_margin` gives, for the same
    reason: a margin that is wrong for ANY page breaks that page) and
    costs the pages above it nothing but a lead cell they can already
    carry.

    Points, not millimetres: `_lead_pad` compares against `mar_side_pt`
    and rounding the comparison to 2dp millimetres first would move an
    edge by up to 0.014pt for nothing.
    """
    # Tables count as well as runs, for the reason `layout_vars` gives:
    # example1's page-2 key/value box starts 2.8pt left of every run on
    # the document, and a margin set by the runs alone flowed the box
    # 2.8pt right of the rules anchored around it.
    placed = [[op for op in page["ops"]
               if op["op"] in ("run", "table") and op.get("x") is not None]
              for page in pages]
    measured = [min(op["x"] for op in ops) for ops in placed if ops]
    return min(measured) if measured else fallback


def _config_block(v: dict) -> list[str]:
    return [
        f"$mar_side  = {_num(v['mar_side'])};   // mm",
        f"$mar_top   = {_num(v['mar_top'])};   // mm",
        f"$mar_bot   = {_num(v['mar_bot'])};   // mm",
        f"$p_width   = {_num(v['p_width'])};  // mm",
        f"$p_height  = {_num(v['p_height'])};  // mm",
        "$r_width   = $p_width - ($mar_side * 2);",
        f"$linesize  = {_num(v['linesize'])};    // mm",
        "$border    = 0;",
        f"$d_font    = {php_string(v['d_font'])};",
        f"$d_size    = {_num(v['d_size'])};   // POINTS, not mm",
    ]


def _page_top_lines(page: dict, v: dict) -> list[str]:
    """`SetY` restoring a page's OWN first line, when it is not page 1's.

    The vertical twin of `_lead_pad`, and it closes the same kind of hole.
    `$mar_top` is measured off page 1, and `SetMargins` then applies it to
    every page the document opens, so a later page laid out to a different
    top starts its flow that far from where it was measured. Meanwhile
    `_graphic_lines` goes on drawing THAT page's boxes and rules at their
    true source coordinates, because an anchored graphic has no flow to
    move with. The two layers then disagree by exactly the difference --
    on tes6 page 2 by 47.24mm, which is what floated the page frame clear
    of the biodata it is supposed to enclose and left the frame empty with
    its content hanging below it.

    Restoring the page's own top brings the flow back onto the graphics
    rather than dragging the graphics after the flow, and the two stay
    together for the whole page: a row's y is its predecessor's plus a gap
    and a height, both measured, so the flow reproduces the source's
    spacing exactly once its starting point agrees.

    `SetY` is the only vertical placement this module emits and this is the
    only place it emits one: before a page's first row, where it chooses
    where the flow begins and pins nothing within it. Every row after it
    still flows, so a longer bound value still pushes the rest of the page
    down. `SetX`/`SetXY` stay forbidden -- those would freeze a row's
    horizontal position against the re-centring that is the point of the
    mode (see `_lead_pad`).

    Compared at emitted precision, not raw: both sides reach the file as
    2dp millimetres, so a difference that rounds away is not a difference
    the generated document could express, and emitting a `SetY` for it
    would be noise in a file meant to be read.
    """
    page_rows = page.get("rows") or []
    if not page_rows:
        return []
    top = mm(min(row["top"] for row in page_rows))
    if _num(top) == _num(v["mar_top"]):
        return []
    return [f"// this page starts at {_num(top)}mm, not $mar_top -- its "
            "anchored",
            "// layer below is drawn at those same source coordinates.",
            f"$pdf->SetY({_num(top)});"]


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


class _State:
    """Tracks the last emitted face and text colour, so neither is restated.

    `emit._State`'s counterpart, and it answers the same question for the
    same reason -- generated source is meant to be read, and a setter
    before every `Cell` triples its length. The two halves have different
    lifetimes, which is why `generate` builds ONE of these for the whole
    document and calls `new_page` at each page break:

    * the FACE is forgotten at a page break, so every page opens by naming
      the font it flows in. That is what this module has always emitted (a
      fresh tracker per page) and it costs one line a page.
    * the COLOUR is not, because it does not reset either: `SetTextColor`
      survives `AddPage` in both libraries, so a tracker that forgot a
      white left in effect would draw the next page's first rows in it.
    """

    def __init__(self, modal: tuple):
        self.modal = modal
        self.current = None
        self.visible = True
        # Both libraries open a document in black, so this starts at the
        # colour that is really in effect rather than at "unknown" --
        # `emit._State` starts from `None` and states black once, which is
        # right for a mode that places and colours every op on its own
        # terms, and is a line of noise in one meant to be hand-edited. A
        # document whose text is all black emits no `SetTextColor` at all.
        self.color = (0, 0, 0)

    def render_line(self, visible: bool) -> list[str]:
        """See `emit._State.render_line`."""
        if visible == self.visible:
            return []
        self.visible = visible
        return [f"$pdf->setTextRenderingMode(0, {'true' if visible else 'false'}, false);"]

    def line(self, family: str, style: str, size: float) -> list[str]:
        key = (family, style, size)
        if key == self.current:
            return []
        self.current = key
        if (family, size) == self.modal:
            return [f"$pdf->SetFont($d_font, {php_string(style)}, $d_size);"]
        return [f"$pdf->SetFont({php_string(family)}, {php_string(style)}, "
                f"{size});"]

    def color_line(self, color) -> list[str]:
        """`SetTextColor` when a run's colour is not the one in effect.

        This module emitted none at all until tes9, which sets two of its
        three "Jezy M 1" blocks in pure white -- an underlay the source
        page places for alignment and which is meant to stay invisible.
        With no colour statement they were drawn in whatever was last in
        effect, which is black, so a stray "Jezy M 1" printed over the
        "Direktur,/Director," signature line. Every other document's text
        happens to be black, which is why a mode that never coloured
        anything looked correct for seven of them.

        Absolute mode has always been right here
        (`emit._State.text_color_line`); this is that rule, parsing the
        hex through the same `geometry.rgb`, so the two modes cannot
        disagree about a colour or about what an absent one means.
        """
        key = geometry.rgb(color)
        if key == self.color:
            return []
        self.color = key
        return [f"$pdf->SetTextColor({key[0]}, {key[1]}, {key[2]});"]

    def new_page(self) -> None:
        """Forget the face at a page break. The colour is not forgotten.
        The render mode is: FPDF's is a `Tr` in the page's own content
        stream, which the next page does not inherit."""
        self.current = None
        self.visible = True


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


def _chain_pieces(cells: list[dict]) -> list[tuple[str, float, dict | None]]:
    """A multi-cell row's emitted chain as `(kind, width_mm, cell)` pieces.

    Measured before a single line is written, because a centred chain has
    to know its own total width before it knows how far in to start. The
    gap rule is `emit.steps_cursor`'s: a gap that rounds away to 0.00mm is
    never emitted, so it must not count toward the total either.
    """
    pieces: list[tuple[str, float, dict | None]] = []
    for index, cell in enumerate(cells):
        pieces.append(("cell", mm(cell["w"]), cell))
        if index == len(cells) - 1:
            continue
        gap = cells[index + 1]["x"] - (cell["x"] + cell["w"])
        # A gap narrower than half a hundredth of a millimetre rounds to
        # 0.00, and `Cell(0.00, ...)` stretches to the right margin rather
        # than stepping nothing -- it would push every cell after it off
        # the page. See `emit.steps_cursor`.
        if gap > 0 and steps_cursor(mm(gap)):
            pieces.append(("gap", mm(gap), None))
    return pieces


def _centre_pad(chain: float, v: dict | None) -> float:
    """The indent, in mm, that centres a `chain`-wide row in the column.

    A centred row of ONE cell is emitted `$r_width` wide and 'C' does the
    centring for free. A chain cannot use that path: every cell is
    measured tight around its own text, so 'C' inside one only centres
    that text in its own box and the chain as a whole starts at the left
    margin. tes7 page 1's "Dengan ini memberikan kepada" + "," is one such
    row -- a bold run and a roman comma, two faces on one line -- and it
    rendered 340pt left of where the source drew it.

    0.0 -- emit nothing -- when the chain is as wide as the column or
    wider: there is no slack to centre it in, and a negative pad would
    push the row off the left edge of the page.
    """
    if v is None:
        return 0.0
    slack = v["r_width"] - chain
    return round(slack / 2, 2) if slack > 0 else 0.0


def _row_lines(row: dict, state: _State, r_width_expr: str,
              bindings: dict[str, str] | None = None,
              v: dict | None = None, *,
              transliterate: bool = False,
              exact_heights: bool = False) -> list[str]:
    """One visual row: a full-width Cell, or a padded chain of them.

    `exact_heights`: see `_table_lines`. A text row is as tall as its
    ink, which for a 7pt face is 6.5pt, and TCPDF's `Cell` raised every
    one of example3's rows to the 7pt em -- 3.5pt of drift by the foot
    of the page, and the page's own footer line on a second sheet.
    """
    tail = ", false, '', 0, true" if exact_heights else ""
    out: list[str] = []
    out += state.render_line(not any(cell.get("invisible")
                                     for cell in row["cells"]))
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
        out += state.line(cell["family"], cell["style"], cell["size"])
        out += state.color_line(cell.get("color"))
        width = _num(mm(cell["w"])) if pad else r_width_expr
        out.append(f"$pdf->Cell({width}, {height}, "
                   f"{_value(cell['text'], bindings, transliterate=transliterate)}, "
                   f"$border, 1, {php_string(align)}{tail});")
        return out

    pieces = _chain_pieces(cells)
    chain = sum(width for _kind, width, _cell in pieces)
    if align == "C" and _centre_pad(chain, v):
        # Written as an expression, not the measured number, so the chain
        # re-centres when `$mar_side` is edited -- the same reason a
        # single-cell centred row is emitted against `$r_width`.
        out.append(f"$pdf->Cell(({r_width_expr} - {_num(chain)}) / 2, "
                   f"{height}, '', $border, 0, 'L');")

    for index, (kind, width, cell) in enumerate(pieces):
        if kind == "gap":
            out.append(f"$pdf->Cell({_num(width)}, {height}, '', "
                       "$border, 0, 'L');")
            continue
        out += state.line(cell["family"], cell["style"], cell["size"])
        out += state.color_line(cell.get("color"))
        last = index == len(pieces) - 1
        out.append(f"$pdf->Cell({_num(width)}, {height}, "
                   f"{_value(cell['text'], bindings, transliterate=transliterate)}, "
                   f"$border, {1 if last else 0}, {php_string(align)}{tail});")
    return out


def _table_lines(row: dict, state: _State,
                 bindings: dict[str, str] | None = None,
                 v: dict | None = None, *,
                 transliterate: bool = False,
                 exact_heights: bool = False) -> list[str]:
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

    `exact_heights` is TCPDF's: its `Cell` raises any height under the
    font's em to the em, and in a FLOW that inflation is paid by every
    row below. Two tables set abreast are merged into one band stack
    (`common._side_by_side_bands`), and a seam of one table slices a
    row of the other -- example3's summary block cut a 1.21mm slice
    off a 3.92mm course row, which TCPDF drew 2.47mm tall and pushed
    the page's foot onto a second sheet. `ignore_min_height` holds the
    grid to the source's own heights. FPDF's `Cell` has no minimum and
    no such argument.
    """
    op = row["op"]
    aligns = op.get("aligns")
    tail = ", false, '', 0, true" if exact_heights else ""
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
                    out.append(f"$pdf->Cell(0, {height}, '', 0, 1, 'L'{tail});")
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
                        out.append(f"$pdf->Cell(0, {height}, '', 0, 1, 'L'{tail});")
                    continue
                out.append(f"$pdf->Cell({_num(width)}, "
                           f"{height}, '', 0, {1 if last else 0}, 'L'{tail});")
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
            out += state.line(family, style, size)
            out += state.color_line(cell_color(op.get("colors"), index, column))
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
                       f"{php_string(cell_align(aligns, index, column))}"
                       f"{tail});")
            if last and spanning:
                out.append(f"$pdf->Cell(0, {height}, '', 0, 1, 'L'{tail});")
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
    v["mar_bot"] = _document_bottom_margin(pages, v["mar_bot"])
    v["mar_side_pt"] = _document_side_margin(pages, v["mar_side_pt"])
    v["mar_side"] = mm(v["mar_side_pt"])
    v["r_width"] = v["p_width"] - v["mar_side"] * 2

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
        # Make a TCPDF `Cell` advance the cursor by the millimetres it was
        # given, which is what FPDF does and what every height in this file
        # assumes. TCPDF's defaults do neither: `cell_padding` is derived
        # from the font size and added around the content, and
        # `cell_height_ratio` (1.25) raises any height below one leaded
        # line to that line. A flowing page then grows a little at every
        # row -- tes6's 9pt rows are 3.17mm where TCPDF's floor is 3.97mm
        # -- and by the foot of a 60-row page the text has walked some
        # 48mm clear of the boxes and rules `_graphic_lines` drew at the
        # source's own coordinates, and off the page's end besides.
        # Absolute mode needs neither call: every cell there is placed by
        # its own `SetXY`, so nothing accumulates.
        lines.append("$pdf->SetCellPadding(0);")
        lines.append("$pdf->setCellHeightRatio(1);")
    else:
        # The same flattening for FPDF, which needs a subclass to reach
        # `$cMargin` at all (see `emit.fpdf_subclass_lines`). Without it
        # the two targets disagree about every left-aligned cell on the
        # page by one millimetre: template mode's grid columns are the
        # text extents the source set, not the rules around them, so the
        # library's own inset is a millimetre of drift, not an inset --
        # measured on `tes`, the "PANCASILA" cell landed at x=53.86
        # against the source's 51.02 while TCPDF's own template put it at
        # 51.31. FPDF has no `cell_height_ratio`, so there is nothing here
        # to match `setCellHeightRatio(1)`: its `Cell` already advances by
        # exactly the height it is given.
        lines += fpdf_subclass_lines(class_name)
        lines.append("")
        lines.append(f"$pdf = new {FPDF_SUBCLASS}({ctor});")
        lines.append(cell_padding(0))
    lines += ["$pdf->SetMargins($mar_side, $mar_top, $mar_side);",
              "$pdf->SetAutoPageBreak(true, $mar_bot);", ""]

    modal = (v["d_font"], v["d_size"])
    # One state for the whole document, re-opened per page: the face is
    # re-stated at every page break and the text colour is not, because
    # only the face is worth a line a page and only the colour survives
    # `AddPage` in the PHP. See `_State`.
    state = _State(modal)
    for page in pages:
        lines.append(_add_page(page, first))
        lines += _page_top_lines(page, v)
        lines += _graphic_lines(page)
        state.new_page()
        for row in page.get("rows", []):
            if row.get("kind") == "table":
                lines += _table_lines(row, state, bindings, v,
                                      transliterate=transliterate,
                                      exact_heights=is_tcpdf)
            else:
                lines += _row_lines(row, state, "$r_width", bindings, v,
                                    transliterate=transliterate,
                                    exact_heights=is_tcpdf)
        lines.append("")

    lines += [("$pdf->Output(__DIR__ . '/output.pdf', 'F');" if is_tcpdf
               else "$pdf->Output('F', __DIR__ . '/output.pdf');"), ""]
    return "\n".join(lines)
