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
        built[index]["gap_before"] = round(gap, 2) if gap >= GAP_EPSILON else 0.0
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
