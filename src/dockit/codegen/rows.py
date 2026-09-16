"""Run ops -> the visual rows a flowing template emits.

Pure data: no docpack, and deliberately no import from `dockit.convert`.
Template mode needs one gap that `convert.docx_layout.infer_alignment` does
not cover, and closing it here rather than there is what keeps the Word
converters unaffected, part for part.

Every coordinate is a point measured from the page top, the convention the
rest of this package uses. Millimetres happen at emit time, not here.
"""

import statistics

# A row's members are the runs whose tops agree to within a fraction of the
# page's own line height. 0.4 was chosen against the reference document,
# where intra-row jitter is 1.5pt and the smallest real inter-row gap is
# 15.6pt: 0.4 * 15.12 = 6.05 separates them with room on both sides.
TOL_RATIO = 0.4
TOL_FLOOR = 2.0
TOL_CAP = 8.0

# A gap smaller than this is measurement noise, not layout, and must not
# become a visible Ln() in the generated file.
#
# Applied to the gap's MAGNITUDE, so an overlap survives it. Two rows of
# a source can overlap: `tes9`'s certificate prints a label and the taller
# value beside it as two rows whose boxes cross by 2.8-6.0pt, six times on
# one page. Clamping a negative gap to zero made the flow bank every one
# of those overlaps as extra height it never gives back -- 23.97pt of it,
# which pushed a one-page certificate onto a second page. A negative
# `Ln()` is how a flowing document says "this row is printed beside the
# one above, not under it", and it stays relative, so the row still moves
# when a bound value above it changes length.
GAP_EPSILON = 1.0

# The HORIZONTAL window for deciding that a cell's edge sits on the text
# column's edge, or on the page margin.
#
# Deliberately not `tol`. `tol` is the VERTICAL row-grouping window, derived
# from run heights (0.4 * median line height, clamped to 2-8pt); it answers
# "were these runs on the same line?", which has nothing to do with "is this
# edge flush?". Using it for both is a category error, and it was measurably
# wrong: on ijazah1 `resolve_align` accepted a right edge 92.85pt short of
# the column as "hugging" it, so the right-hand promotion never meant
# anything.
#
# 3.0pt is bounded from both sides. Below: a terminal glyph's right side
# bearing leaves a couple of points between the inked edge pdfplumber
# reports and the advance edge the line was laid out to, so a genuinely
# flush line can measure ~2.8pt short and must still snap. Above: one space
# in the 15.12pt body face advances ~4.2pt (0.278em in Helvetica), and a
# one-space indent is real layout that must never be swallowed.
EDGE_TOL = 3.0

# A gap this large reads as a deliberate seam -- the 82.8pt before the
# signature block on the reference page. The emitter marks these so the
# fragile points of a flowing document are visible.
ANCHOR_GAP = 40.0


def tolerance(run_ops: list[dict]) -> float:
    """The y-agreement window for one page, clamped to a sane band.

    Median, not mean: one display-size line on an otherwise 15pt page would
    drag a mean past the real inter-row gap and merge two rows.
    """
    heights = [op["h"] for op in run_ops if op.get("h")]
    if not heights:
        return TOL_FLOOR
    raw = round(TOL_RATIO * statistics.median(heights), 2)
    return min(TOL_CAP, max(TOL_FLOOR, raw))


def group(run_ops: list[dict], *, tol: float) -> list[dict]:
    """Runs -> rows, in reading order, each with the gap above it.

    A row's `top`/`bottom` span every cell in it, because a chain row's two
    cells can differ in height and the taller one owns the row.
    """
    ordered = sorted(run_ops, key=lambda op: (op["y"], op["x"]))
    built: list[dict] = []
    for op in ordered:
        if built and abs(op["y"] - built[-1]["top"]) <= tol:
            built[-1]["cells"].append(op)
            built[-1]["bottom"] = max(built[-1]["bottom"], op["y"] + op["h"])
            continue
        built.append({"top": op["y"], "bottom": op["y"] + op["h"],
                      "cells": [op], "gap_before": 0.0})

    for row in built:
        row["cells"].sort(key=lambda op: op["x"])

    for index in range(1, len(built)):
        gap = built[index]["top"] - built[index - 1]["bottom"]
        built[index]["gap_before"] = (round(gap, 2)
                                     if abs(gap) >= GAP_EPSILON else 0.0)
    return built


def resolve_align(row: dict, block_align: str,
                  column: list[float] | None) -> str:
    """The row's alignment: the block's, unless a lone run hugs the right.

    `infer_alignment` needs two or more lines before it will report "right",
    so a single-line right-aligned run comes back "left". That gap is closed
    here, for one cell only, and only when the block inference had nothing
    positive to say -- a "center" verdict was reached with the whole block's
    evidence and outranks this.

    The edge test uses `EDGE_TOL`. This function used to take the caller's
    `tol` -- the vertical row-grouping window -- and use it as a horizontal
    edge tolerance; that parameter is gone rather than deprecated, so no
    caller can reintroduce the mix-up. See `EDGE_TOL`.
    """
    if block_align != "left" or column is None or len(row["cells"]) != 1:
        return block_align
    cell = row["cells"][0]
    right_edge = cell["x"] + cell["w"]
    hugs_right = abs(column[1] - right_edge) <= EDGE_TOL
    clear_of_left = cell["x"] - column[0] > EDGE_TOL
    return "right" if hugs_right and clear_of_left else block_align


def resolve_full_width(bboxes: list[list[float]], block_align: str,
                       column: list[float] | None, tol: float) -> str:
    """"center" demoted to "left" for a block that fills its own column.

    `infer_alignment` calls a block centred when every line's two margins
    against the column agree. A line flush with BOTH column edges satisfies
    that with two margins of zero -- and a BODY block flush with both edges
    is one of the blocks `text_column` measured the column FROM, so the
    test is circular there: it proves nothing about the block and
    everything about itself.

    `infer_alignment` already knows this shape and has a name for it --
    "justify" -- but reaches it only from two lines up, because one line
    cannot show that the lines before it were stretched to the margins.
    A single full-width line falls through to the centre test instead.

    tes3 page 1's top line is the instance: "Nomor Ijazah Nasional : ..."
    at the left margin and "Nomor Transkrip : ..." at the right, one line
    spanning 31.18-586.05 of a column measured at 31.18-586.05. Called
    centred, its two runs were each re-centred inside their own measured
    boxes in template mode and the left one started at x=112.35 -- 81pt
    inside the margin the source set it at.

    Only ever narrows "center"; a "left", "right" or "justify" verdict is
    returned untouched, and so is a block that reaches only one edge.
    """
    if block_align != "center" or column is None or not bboxes:
        return block_align
    col_x0, col_x1 = column
    fills = all(abs(box[0] - col_x0) <= tol and abs(box[2] - col_x1) <= tol
                for box in bboxes)
    return "left" if fills else block_align


def resolve_center(bboxes: list[list[float]], block_align: str,
                   column: list[float] | None, page_center: float | None,
                   tol: float) -> str:
    """The block's alignment: unaltered, unless the PAGE (not the column)
    proves it centred.

    `infer_alignment` only ever tests a line against the COLUMN's own
    margins, so it never fires on ijazah1: the body column is
    `[71.04, 877.81]`, whose centre is ~474.4, while the physical page
    centre is 467.76 -- a ~6.7pt disagreement that alone exceeds most
    blocks' margin tolerance. That column/page split is the entire
    regression this function exists to close, reproducing the two branches
    the shared function had before `page_center` was removed from it.

    Single line: centred only when it is inset from BOTH column edges --
    otherwise a line flush with one edge is margin content, not a title --
    and its own midpoint lands on the page centre.

    Multiple lines: centred only when neither edge is constant (a constant
    edge is left- or right-aligned prose, already correctly named) and the
    lines' own midpoints agree with each other AND with the page centre --
    two conditions, because an internally symmetric sidebar sitting away
    from the page centre (ijazah1's DEKAN/REKTOR name-and-NIP pairs, each
    flush to its own column edge) must not be promoted just for being
    internally consistent.

    `tol` is the caller's horizontal `ALIGN_TOL`, not this module's own
    `EDGE_TOL` -- rows.py imports nothing from `convert`, so the caller
    threads it through rather than this function guessing at a constant
    that has to match the shared function's tolerance by construction.

    Only ever called when `infer_alignment` said "left": a "right",
    "center" or "justify" verdict was reached with evidence this function
    is not in a position to second-guess.
    """
    if block_align != "left" or page_center is None or not bboxes:
        return block_align

    if len(bboxes) == 1:
        if column is None:
            return block_align
        col_x0, col_x1 = column
        line = bboxes[0]
        is_inset = line[0] > col_x0 + tol and line[2] < col_x1 - tol
        centred = abs((line[0] + line[2]) / 2 - page_center) <= tol
        return "center" if is_inset and centred else block_align

    lefts = [b[0] for b in bboxes]
    rights = [b[2] for b in bboxes]
    left_const = max(lefts) - min(lefts) <= tol
    right_const = max(rights) - min(rights) <= tol
    if left_const or right_const:
        return block_align

    centres = [(b[0] + b[2]) / 2 for b in bboxes]
    shared_centre = max(centres) - min(centres) <= tol
    on_page_centre = abs(sum(centres) / len(centres) - page_center) <= tol
    return "center" if shared_centre and on_page_centre else block_align
