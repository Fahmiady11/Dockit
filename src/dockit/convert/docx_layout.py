"""docpack -> native Word flow (``--to docx-layout``).

Rebuilds a digital PDF as Word's OWN constructs -- real paragraphs with
real alignment, real tables whose borders come from the source's own
vector rules, real placed images -- instead of replicating coordinates.

The distinction from `docx_exact` is the whole point. That converter
positions text on an invisible grid, which fights Word's layout engine:
positionally accurate, never tidy, never editable, and every cell losing
an argument with Word's own cell metrics. This one supplies layout
*intent* and lets Word lay the page out. Ruling positions drift a few
points as a result; that is the trade, and it is recorded in the design's
non-goals rather than hidden.

Structure mirrors `docx_exact`: every piece of judgment is a pure
function over plain dicts, and `python-docx` is touched only at the
emission edge. The pure core is where the tests are.

Open question: every source line becomes a
hard `<w:br/>` (see `_emit_paragraph`), so a multi-line paragraph does not
rewrap when edited in Word -- a change made to one line does not reflow
onto the next. Joining a block's lines with spaces instead would let
prose rewrap, but it would also mash a multi-line "Label : Value" biodata
block (one fact per source line) into one run-on line; the two shapes
need different treatment and telling them apart is new per-block
inference, not a mechanical fix, so it is deliberately NOT done here.
`skills/doc-convert/SKILL.md` states the current behaviour (line breaks
preserved, not rewrapping) rather than the aspirational one.
"""

import dataclasses
import re
import statistics
import warnings
from pathlib import Path

from .. import backends
from ..errors import DockitError
from . import fonts_embed
from .layout_ir import LayoutColumn, build_page_layout, split_side_by_side

# family -> (tier, the embedded face's files by cut -- `fonts_embed.CUTS`)
# for the document being written. A tier-3 fallback is fitted to the
# source's ink per run; an embedded own face or metric clone (tier 1/2)
# already sets the source's widths and is fitted only past
# `OWN_FACE_FIT_TOLERANCE`, where the generator itself condensed the
# text (`_fit_run`). Filled by `to_docx_layout` per document and
# emptied when it returns, so a family planned for one pack fits
# neither the runs of the next nor a paragraph emitted on its own.
_WIDTH_FIT: dict[str, tuple[int, dict[str, Path]]] = {}

# Points of slack when deciding whether two edges "agree". Sized for the
# sub-point wobble in extracted line bboxes, not for design tolerance: a
# real centred title's two margins on the reference document agree to
# within 2pt, while a left-aligned block's disagree by hundreds.
ALIGN_TOL = 6.0
PAIRED_GRID_GAP_MIN_PT = 48.0
PAIRED_CELL_INSET_PT = 12.0
# Below this a two-column section goes in a 1x2 table, not native Word
# columns, because Word/LibreOffice balance a short continuous
# two-column section and move the content (`layout_ir._builder_section`
# records the measurement). The number is the old
# `layout_ir.MIN_TWO_COLUMN_HEIGHT_PT`, and it is unchanged because the
# corpus leaves a clean gap right there. The two-column bands that need
# the frame are 7.0pt (`tes5` p2, the boxed 'Prestasi Akademik' /
# 'Keterangan Nilai' headings), 8.0, 10.1, 11.0, 11.2, 17.0, 17.9, 19.3
# and 20.3pt. The shortest section that must KEEP native columns is
# `tes7` p1's signature pair at 25.7pt, then 31.7, 41.1, 41.7, 42.0,
# 87.4, 112.5 and 117.6pt. Nothing in the corpus falls between 20.3 and
# 25.7, so 24.0 separates them with ~3.7pt of slack on either side.
SHORT_SECTION_MAX_HEIGHT_PT = 24.0

# The bottom margin this target will ask for, at most. See the margin
# block in `to_docx_layout` for why this one is a ceiling rather than a
# measurement: a content-derived bottom margin leaves a text area exactly
# as tall as the source's content and so has no room for Word's own
# rendering to differ by a fraction, which spills the last block onto a
# second page.
#
# 20pt is a printable margin -- comfortably inside the ~12pt unprintable
# border of a typical desktop printer -- and small enough to reclaim most
# of a page foot's blank space as slack. On the reference document it
# turns 0.02pt of slack into 114pt.
#
# Applied through `min()`, never `max()`: a source whose content genuinely
# runs closer than this to the page bottom keeps its own smaller gap.
# Forcing 20pt there would shrink the text area below what the content
# needs and spill the very block this constant exists to keep.
BOTTOM_MARGIN_FLOOR = 20.0

# Room the flow keeps to drift when the content ends within this much
# past the floor. `holdout24`'s foot row of logos ends 22pt above the
# sheet edge; the 20pt floor left 2pt for a flow 1.7pt down by then
# plus the section break's own 1pt paragraph, and the whole 53pt row
# went to a second page. A gap of floor + room or more still gets the
# floor; a gap under the floor still gets nothing.
BOTTOM_DRIFT_ROOM = 6.0

# A cell's box is tight around its content, so its margins are small and
# a fixed tolerance is right. Measured on the reference document: centred
# cells agree to within 0.1pt while the one left-aligned column shows
# 2.8pt against 103.0pt. No plausible value in that gap behaves
# differently.
CELL_ALIGN_TOL = 1.0

# The fixed tolerance is not enough on its own, because the ink is not
# where the generator thinks the text is. `tes5`'s table header is set
# with `-0.200 Tc` and centred by the UNSPACED string width, so a
# 15-character line's ink sits (n-1) x 0.1 = 1.4pt left of the cell's
# centre and its margins differ by 2.8pt: 'Nama Matakuliah' reads 54.42
# against 57.22 in a 175.8pt cell and was rendered flush left, 54pt
# from where the source drew it. `tes6` page 2's grade column has a
# constant 1.2pt offset instead (11.23 against 8.84 on every row) and
# rendered flush RIGHT, 8.8pt off.
#
# What separates those from a genuinely left-aligned cell is not the
# size of the disagreement but its size RELATIVE TO THE SLACK -- how far
# the text could have been moved. Left-aligned text with padding p in a
# cell with slack s sits at (2p - s) / s from the centre, which is close
# to -1 whenever there is room to be left-aligned in; centred text with
# an offset b sits at 2b / s, which shrinks as the cell widens. This
# fraction bounds the cost of a wrong call by construction: a cell
# called centred was at most (fraction / 2) x slack from centred.
#
# Bounded on both sides by the corpus. Centred cells that must pass:
# `tes6` '3.51 - 4.00' at 2.39 / 20.07 = 0.119 (the largest), 'IPK' at
# 0.055, `tes5` 'Nama Matakuliah' at 0.025 and 'Subject' at 0.008.
# Left-aligned cells that must fail: `tes` row 23's 'UNDANG-UNDANG DAN
# ETIKA KESEHATAN', a 149pt name in a 156pt cell with the column's own
# 2.84pt padding, at 1.18 / 6.86 = 0.172 (the smallest); every other
# left cell in the corpus is at 0.49 or above. 0.15 sits between 0.119
# and 0.172, and a left cell that DID slip under it would move by at
# most 0.075 x its own slack -- under 0.5pt for that one.
CELL_ALIGN_SLACK_FRACTION = 0.15

# Two lines of one cell that differ in width settle the question the
# margins cannot: their left edges agree, or their centres do, or their
# right edges do, and only one of those can hold once the widths differ
# by more than twice this. `tes5`'s bilingual headers are the case --
# 'Kode Matakuliah' over 'Code' has left edges 23.8pt apart, right
# edges 21.6pt apart and centres 1.10pt apart (the `Tc` bias above,
# applied to a 15-character line and a 4-character one). A fixed 1.0pt
# would miss that pair, so this is its own tolerance: 2.0 covers the
# 1.10, and the narrowest pair that relies on it, 'SKS' over 'Credits',
# still has its edges 4.52 and 3.72pt apart. 'Nilai' over 'Grade'
# differ in width by only 2.8pt, so every edge agrees within 2.0 and
# the pair falls back to the margins, which already read it centred.
CELL_LINE_AGREE_TOL = 2.0

# Vertical cannot use a fixed number. A lattice cell's box comes from
# ruling positions that do not centre the text exactly, and this one
# reference table holds two font sizes -- a 9pt header (14 cells) over a
# 7pt body (347 cells) -- so a fixed point value would be tuned for one
# band and wrong for the other. A quarter of the font size is 2.25pt in
# the header and 1.75pt in the body, which absorbs the header's `Nilai`
# cell (2.4pt above against 1.3pt below, on plainly centred text) in both
# bands.
#
# Raised from 0.25 to 0.375 against `tes2`, where a quarter turned out to
# sit BELOW the measurement's own systematic bias. `above` and `below`
# are measured to the line's INK box, which does not reach the font's
# ascent or descent, so centred text reads as sitting low by a fixed
# amount rather than by nothing. Every one of that table's 44 data rows
# reports the same 8.37pt above against 6.31pt below at 8pt -- a
# difference of 2.06pt, 0.257em -- on text the source plainly centres.
# At 0.25 the whole table came out `vAlign="bottom"` (130 cells of 132),
# which only became visible once rows carried a height floor and had
# slack to sag into.
#
# Bounded on both sides, not tuned to one document: it must exceed the
# 0.257em bias the ink box introduces, and stay far below the 1.83em
# that genuinely bottom-aligned text reads in these same cells (14.68pt
# of slack over an 8pt line). 0.375 sits an order of magnitude clear of
# the upper bound.
#
# 3/8 rather than a rounder 0.35 because it is exactly representable in
# binary: the boundary test asks whether a difference of EXACTLY
# `font_size * CELL_VALIGN_FRACTION` still reads "center", and with a
# non-dyadic fraction that question cannot be posed without the
# arithmetic drifting off the boundary it is trying to sit on.
CELL_VALIGN_FRACTION = 0.375

# How much better a block's line CENTRES must agree than its edges do
# before the block is read as centred on a box nobody handed us -- see
# `centred_by_measurement`. A fraction, not a distance: what is being
# asked is whether the source placed these lines by their centre or by
# an edge, and the answer scales with how ragged the block is.
#
# Calibrated over every multi-line block in the corpus whose line edges
# disagree at all. Only six exist, and the ratio separates them into
# two groups with nothing in between:
#
# | block                                     | centres / edges |
# |-------------------------------------------|-----------------|
# | `tes8` p1 address (3 lines)               | 0.000           |
# | `tes5` p2 'Pekanbaru, ...' / 'Dekan'      | 0.022           |
# | `tes3` 'Bandung,' / 'Dekan'               | 0.000           |
# | `tes10` p1 masthead (6 lines)             | 0.131           |
# | ------------------------------------------ | -------------- |
# | `tes5` p2 'Mengetahui' / 'Rektor'         | 0.465           |
# | `tes6` p1 footer legend / page number     | 1.008           |
# | `tes6` p2 biodata values (10 lines)       | 1.240           |
#
# The first four are centred in the source to within half a point (the
# `tes10` masthead to within 0.15pt over five of its six lines). The
# last three are not: `tes5`'s 'Mengetahui / Approved by' and 'Rektor /
# Rector' sit 5.96pt apart on an axis, which is half a line height and
# visible, and the two `tes6` blocks are plain two-column runs whose
# centres wander further than their edges do.
#
# 0.25 sits in the empty band with room on both sides -- 0.119 above the
# widest accepted block and 0.215 below the narrowest rejected one.
CENTER_EVIDENCE_RATIO = 0.25

# A page axis (`page_axis`) is a measurement only when enough lines agree
# on it: at least this many, and at least this share of the page's
# measurable lines. An ijazah centres ~16 of its ~28 body lines on one
# axis; a left-aligned page's line centres scatter with their lengths and
# never gather this many within `ALIGN_TOL`.
PAGE_AXIS_MIN_LINES = 5
PAGE_AXIS_MIN_SHARE = 1 / 3
# A line this wide relative to the text column says nothing about how it
# was aligned -- left, centred and justified all put it edge to edge --
# so it neither votes for an axis nor is centred by one.
PAGE_AXIS_MAX_WIDTH_SHARE = 0.9


def page_axis(line_bboxes: list[list[float]], column: list[float] | None,
              tol: float = ALIGN_TOL) -> float | None:
    """The axis most of a page's centred lines share, or None.

    `text_column` measures the column from every body block, so one line
    printed off the axis -- an ijazah's legal footer starting at the left
    margin -- widens it until the column's centre is no longer where the
    page's text was centred (7fa6476d: column 60-704, centre 382, while
    sixteen lines centre on 372-373). Each of those lines alone is one line
    and `infer_alignment` rightly will not call one line centred on its own
    evidence; the page, though, has sixteen of them. The axis is the median
    of the largest group of line centres within `tol` of each other, taken
    only when that group is big enough to be a measurement
    (`PAGE_AXIS_MIN_LINES`, `PAGE_AXIS_MIN_SHARE`). Lines nearly as wide as
    the column (`PAGE_AXIS_MAX_WIDTH_SHARE`) do not vote.
    """
    width = None if column is None else column[1] - column[0]
    mids = sorted(
        (b[0] + b[2]) / 2.0 for b in line_bboxes
        if width is None or width <= 0
        or (b[2] - b[0]) < PAGE_AXIS_MAX_WIDTH_SHARE * width
    )
    if not mids:
        return None
    best: list[float] = []
    for mid in mids:
        group = [m for m in mids if abs(m - mid) <= tol]
        if len(group) > len(best):
            best = group
    if (len(best) < PAGE_AXIS_MIN_LINES
            or len(best) < PAGE_AXIS_MIN_SHARE * len(mids)):
        return None
    return best[len(best) // 2]


def centred_on_axis(line_bboxes: list[list[float]], axis: float | None,
                    column: list[float] | None,
                    tol: float = ALIGN_TOL) -> bool:
    """Whether a block sits on the page's measured axis (`page_axis`).

    One line on it counts: the evidence is the page's, not the line's.
    Several lines count when a strict majority is on it -- a block of
    bilingual lines (`Jakarta, 09 Januari 2002 / Jakarta , January 09,
    2002`) carries a line or two the source set a few points off, which
    must not turn the whole block left-aligned. Membership allows twice
    `tol`: the axis is a page-wide median, and a centred line's ink sits
    within a few points of it either way (a trailing space the source
    centred with, an italic overhang). A line nearly as wide as the column
    is no evidence (`PAGE_AXIS_MAX_WIDTH_SHARE`).
    """
    if axis is None or not line_bboxes:
        return False
    width = None if column is None else column[1] - column[0]
    if width is not None and width > 0 and any(
            (b[2] - b[0]) >= PAGE_AXIS_MAX_WIDTH_SHARE * width
            for b in line_bboxes):
        return False
    on = sum(1 for b in line_bboxes
             if abs((b[0] + b[2]) / 2.0 - axis) <= 2 * tol)
    return on * 2 > len(line_bboxes)


def centred_by_measurement(line_bboxes: list[list[float]],
                           tol: float = ALIGN_TOL) -> bool:
    """True when a block's lines were placed by their CENTRE, not an edge.

    The column tests in `infer_alignment` both need a box: they ask
    whether a line's two margins against some known box agree. That
    question cannot be put at all when the box on offer is not the one
    the source centred in -- and after `_emit_image_row` carves a
    letterhead's text out of the page column at the crest's edge, it
    never is. `tes10`'s masthead centres on 304.17 while the cell that
    now holds it centres on 345.81, so every margin test against that
    cell fails by 41.64pt and the whole masthead renders flush left,
    'DAN TEKNOLOGI' 114pt from where the source prints it.

    The evidence that survives losing the box is the block's own shape.
    Lines set flush left share a left edge and their centres scatter by
    however much their lengths differ; lines set centred share a CENTRE
    and their edges scatter instead. So the test is comparative, and
    needs no box: the centres must agree markedly better than both edges
    do -- `CENTER_EVIDENCE_RATIO` says how much better.

    `tol` gates the evidence, not the answer. Edges that agree to within
    `tol` are the same edge as far as every other test here is
    concerned, and a block whose edges do not disagree has said nothing
    about which of them places it: `tes3`'s 'Bandung,' over 'Dekan' is
    centred, but on 5.10pt of evidence, and is left where it is.
    """
    if len(line_bboxes) < 2:
        return False
    mids = [(b[0] + b[2]) / 2.0 for b in line_bboxes]
    lefts = [b[0] for b in line_bboxes]
    rights = [b[2] for b in line_bboxes]
    edge_spread = min(max(lefts) - min(lefts), max(rights) - min(rights))
    if edge_spread <= tol:
        return False
    return (max(mids) - min(mids)) <= CENTER_EVIDENCE_RATIO * edge_spread


def measured_center(line_bboxes: list[list[float]],
                    tol: float = ALIGN_TOL) -> float | None:
    """The axis a block's lines were centred on, or None if they share none.

    The MEDIAN of the line centres, not the mean and not the midpoint of
    the block's bbox. `tes10`'s masthead prints 'FAKULTAS KEDOKTERAN DAN
    KEDOKTERAN HEWAN' 14.87pt right of the axis its other five lines
    share -- the source's own doing, and visible in the source. The mean
    is dragged 2.48pt off by it and the bbox midpoint 6.35pt; the median
    lands on 304.17, where five of the six lines already are.

    None when the lines do not agree on an axis at all. A MAJORITY must
    fall within `tol` of the median before the median is treated as a
    measurement rather than an average of unrelated numbers. A block of
    two lines whose centres are 20pt apart is centred on neither of
    them, and is left to the column. A block of ONE line is trivially
    its own majority, and rightly: its centre is not an average of
    anything, it is where the source put the line.
    """
    if not line_bboxes:
        return None
    mids = sorted((b[0] + b[2]) / 2.0 for b in line_bboxes)
    median = mids[len(mids) // 2]
    agreeing = sum(1 for m in mids if abs(m - median) <= tol)
    if agreeing * 2 <= len(mids):
        return None
    return median


def bottom_margin(page_height: float, content_bottom: float) -> float:
    """The bottom margin to ask Word for, in points.

    The one margin this target does not measure. Left, right and top are
    derived from the content and Word honours them exactly, because they
    position content. The bottom competes with flow for space, and
    deriving it produces a text area exactly as tall as the source's own
    content extent -- 786.00pt against 785.98pt on the reference
    document, 0.02pt of slack. Under flow that is not a tight fit but no
    fit at all: Word's rendered height for a paragraph or a table row is
    never precisely its source extent, so accumulated fractions push the
    last block to a second page. That was the reference document's
    signature block (feedback item 10), with 134pt of blank paper below
    it that the derived margin walled off.

    `BOTTOM_MARGIN_FLOOR` is never exceeded, and a page whose content
    runs closer than that to the sheet edge asks for NOTHING; a gap
    within `BOTTOM_DRIFT_ROOM` past the floor asks for that much less
    than the gap. All three say the same thing: the bottom margin must
    not be what spills the flow. Asking for 20pt where the content leaves 1pt would wall
    out the very block this exists to keep -- and so, for the same
    reason, would asking for the 1pt.

    That last point is `tes9`. Its page carries a 1pt 'Powered by TCPDF'
    line 1.01pt above the sheet edge, and handing that 1.01pt to the
    margin made the text area 581.50pt against a content extent of
    581.49 -- a hundredth of a point of slack for a flow whose boxes are
    never exactly the source's ink. A margin that thin is not a margin
    anyone reads; it is the content reaching the page, and its only
    effect is to take the last point away from the flow.

    Content that already fitted does not move. Position comes from the
    top margin and the flow above, so a smaller bottom margin relocates
    nothing -- it only stops being a wall.
    """
    gap = max(0.0, page_height - content_bottom)
    if gap < BOTTOM_MARGIN_FLOOR:
        return 0.0
    # Within `BOTTOM_DRIFT_ROOM` past the floor the margin gives that
    # room back to the flow, whose boxes are never exactly the source's
    # ink: 22pt of gap asks for 16, so a row that drifted 2pt still fits.
    return round(min(BOTTOM_MARGIN_FLOOR, gap - BOTTOM_DRIFT_ROOM), 2)


# The top and bottom slice of a page whose blocks are its furniture --
# page numbers, 'Powered by TCPDF', a repeated header -- and never flow
# in the source. `tes12`'s 'Hal 1 dari 2' sits at y 895.6 on a 935.43pt
# page (the bottom 4.3%) and its 1pt 'Powered by TCPDF' at 933.4; both
# were pushed onto a page of their own by drift they had no part in.
EDGE_ZONE_FRACTION = 0.06

# The zone alone is not a furniture test: fpdf2's default margin puts an
# 18pt heading at y 31.5-49.5 of A4's 50.5pt zone, `tes5`'s 2x2 top band
# starts at 34.2, and `tes9`'s signature names stand in the bottom 6% of
# a landscape page. What separates furniture from those is that it is
# CUT OFF from the body: a block in the zone that is a heading, that
# shares a vertical span with a body block, or that stands closer than
# this to one is body. Measured on the corpus: the body blocks the zone
# alone took have gaps of 1.0 (`tes7` 'NSIN'), 2.3 and 4.1 (`tes9`'s
# signature lines) and 4.2 (`tes6` page 1's footer note) to the block
# beside them; real furniture has 23.2 (`tes12` page 1's 'Hal 1 dari
# 2'), 29.2, 32.7 and more.
FURNITURE_GAP = 12.0

# A page-number line: any prefix text ending in a page WORD (`Hal`,
# `Halaman`, `Page` -- `tes6`'s bilingual 'Halaman/ Page : 2/2' ends in
# two) and whatever non-digits follow it, then `N`, a separator, `M`.
# The prefix runs up to the first digit, so 'Halaman/ Page : ' is kept
# whole and the two numbers are the only pieces that become fields.
_PAGE_NUMBER = re.compile(
    r"^(?P<prefix>.*?\b(?:Hal(?:aman)?|Page)\b\D*)(?P<page>\d+)"
    r"(?P<sep>\s*(?:dari|of|/)\s*)(?P<total>\d+)$", re.IGNORECASE)


def _vertical_gap(a: list[float], b: list[float]) -> float:
    """How far apart two boxes stand vertically, x ignored: negative
    when their spans overlap, else the space between them."""
    return max(a[1] - b[3], b[1] - a[3])


def _cut_off_from(block: dict, body: list[dict],
                  spans: list[list[float]] = ()) -> bool:
    """Whether a zone candidate is separated from every body block, and
    from every extra body `span` (an image), by `FURNITURE_GAP` or more
    (a negative gap is an overlap). Never when there is no body BLOCK
    at all: furniture is furniture OF a body of text, and a page whose
    only text stands in a zone -- a fixture's lone 'Sealed Document'
    line, a 'Figure 1' caption above the page's one image -- has
    nothing for it to be the header or footer of."""
    return bool(body) and all(
        _vertical_gap(block["bbox"], other) >= FURNITURE_GAP
        for other in [b["bbox"] for b in body] + list(spans))


def edge_zone_blocks(blocks: list[dict], page_height: float,
                     body_spans: list[list[float]] = ()):
    """`(body, header, footer)`: the page's blocks with the furniture
    taken out. `body_spans` are bboxes that are body without being
    blocks -- the page's images: a logo beside an address line keeps the
    line with it, and an image is never furniture.

    A block wholly inside the top zone is a header candidate, wholly
    inside the bottom zone a footer candidate; a block that only
    straddles a zone stays in the body, and a table or a heading is
    never furniture. A candidate is then demoted to the body when it
    is not cut off from it -- its vertical span overlaps a body block's
    (`tes5`'s 2x2 top band, whose first row is in the zone and whose
    second straddles), or the nearest body block stands closer than
    `FURNITURE_GAP` (`tes9`'s signature lines under the names), or the
    page has no body block at all (`_cut_off_from`). Demoted to a
    fixpoint: a demoted candidate is body, and can then pull its own
    neighbour down with it. Header and footer come back sorted by top,
    the body in its original order."""
    zone = page_height * EDGE_ZONE_FRACTION
    body, candidates = [], []
    for index, block in enumerate(blocks):
        top, bottom = block["bbox"][1], block["bbox"][3]
        if block.get("role") in ("table", "heading"):
            body.append((index, block))
        elif bottom <= zone or top >= page_height - zone:
            candidates.append((index, block))
        else:
            body.append((index, block))
    demoted = True
    while demoted:
        demoted = False
        for candidate in list(candidates):
            if not _cut_off_from(candidate[1], [b for _, b in body], body_spans):
                candidates.remove(candidate)
                body.append(candidate)
                demoted = True
    header = [b for _, b in candidates if b["bbox"][3] <= zone]
    footer = [b for _, b in candidates if b["bbox"][3] > zone]
    header.sort(key=lambda b: b["bbox"][1])
    footer.sort(key=lambda b: b["bbox"][1])
    return [b for _, b in sorted(body, key=lambda pair: pair[0])], header, footer


def _page_number_runs(text: str):
    """`[(text, field), ...]` for a page-number line, else None: the two
    numbers become `PAGE` and `NUMPAGES` fields with the source's numbers
    as their cached text, so a template that grows a page still numbers
    itself."""
    match = _PAGE_NUMBER.match(text.strip())
    if match is None:
        return None
    return [(match.group("prefix"), None), (match.group("page"), "PAGE"),
            (match.group("sep"), None), (match.group("total"), "NUMPAGES")]


def text_column(blocks: list[dict]) -> list[float] | None:
    """The page's body text column as ``[x0, x1]``, or None if unknown.

    Measured from body-role blocks only. Headings are excluded because a
    centred masthead is wider than the column it sits above and would
    inflate it; table blocks because a full-bleed table would do the same.

    None -- not a guess -- when fewer than two body blocks exist. One
    block cannot establish a column (it IS the only evidence, so every
    alignment test against it is circular), and `infer_alignment` answers
    "left" rather than inventing one.
    """
    xs = [b["bbox"] for b in blocks if b.get("role") == "body"]
    if len(xs) < 2:
        return None
    return [min(b[0] for b in xs), max(b[2] for b in xs)]


def infer_alignment(line_bboxes: list[list[float]],
                    column: list[float] | None,
                    tol: float = ALIGN_TOL,
                    *, page_center: float | None = None,
                    axis: float | None = None) -> str:
    """"left" | "center" | "right" | "justify" for one block's lines.

    Order matters, and it is not the obvious one. A SINGLE line satisfies
    "left edges are constant" and "right edges are constant" both,
    trivially -- so testing constancy first would call every centred title
    left-aligned. Centre is therefore tested before either edge rule, and
    it is the only test that consults the column: a centred line's two
    margins agree, and nothing about the line alone can tell you that.

    Without a column the answer is "left", unless the block's own lines
    say otherwise -- `centred_by_measurement` reads centring off the
    shape of the block instead of off a box, which is the only thing
    left when the box on offer is not the one the source used. This
    design still does not guess centre from ONE line: the comparative
    test needs at least two, the same principle as the report-anatomy
    design's "ambiguous regions warn rather than guess".

    "justify" needs two BODY lines for the same reason "right" needs two
    lines, and it is the same hazard the first paragraph describes one
    step further in. The column is measured FROM the text -- `text_column`
    from the body blocks, a native Word column's bounds from its widest
    line (see `native_column_widths`) -- so the widest line in a column
    reaches both of that column's edges by construction. A block of two
    lines offers exactly one body line, and if that line is the widest
    its column has, "it fills the column edge to edge" is not a
    measurement of the block, it is the definition of the column read
    back. `tes11`'s left signature block is that shape: 'Prof. PHILIPHI
    DE ROZARI, S.Si., M.Si., M.Sc., Ph.D.' over 'NIP. 197411142000021001'
    is the only block in its native column, so the column IS 94.15-412.26
    and the name IS 94.16-412.26, and the block was called justified on
    that arithmetic alone -- then set justified, in a box `slack` narrower
    than the column (`paragraph_indents`), and 'Ph.D.' wrapped to a line
    of its own. Two body lines agreeing on both edges is evidence, because
    the second line did not set the column and had to land there.

    Nothing is lost by the extra line. A single body line that really does
    span the column is already as wide as justification could stretch it,
    so left, centred or justified it starts and ends in the same place --
    the only thing `w:jc="both"` can still do to it is what it did here.
    """
    if not line_bboxes:
        return "left"

    lefts = [b[0] for b in line_bboxes]
    rights = [b[2] for b in line_bboxes]
    left_const = max(lefts) - min(lefts) <= tol
    right_const = max(rights) - min(rights) <= tol

    if column is not None:
        col_x0, col_x1 = column
        # Justified: every line but the last fills the column edge to edge.
        # Checked before centre because a justified block's margins also
        # happen to agree (both are ~zero). Two body lines minimum -- one
        # is the column's own measurement handed back; see the docstring.
        if len(line_bboxes) >= 3:
            body = line_bboxes[:-1]
            if all(abs(b[0] - col_x0) <= tol and abs(b[2] - col_x1) <= tol
                   for b in body):
                return "justify"
        centred_in_column = all(
            abs((b[0] - col_x0) - (col_x1 - b[2])) <= tol
            for b in line_bboxes
        )
        centred_on_page = (
            page_center is not None
            and all(abs((b[0] + b[2]) / 2.0 - page_center) <= tol
                    for b in line_bboxes)
        )
        if centred_in_column or centred_on_page:
            return "center"

    # Last, and without a column: a block can be centred on a box this
    # function was never given -- see `centred_by_measurement`. Tested
    # after both column rules so that a block the column DOES explain is
    # still explained by the column, and after "justify" so that a
    # justified block, whose centres agree as well as its edges do by
    # construction, is never diverted here.
    if centred_by_measurement(line_bboxes, tol):
        return "center"

    # And last of the centring tests: the page's own axis (`page_axis`),
    # for the blocks the column cannot explain because the column is
    # wider than the text that was centred.
    if centred_on_axis(line_bboxes, axis, column, tol):
        return "center"

    if len(line_bboxes) >= 2 and right_const and not left_const:
        return "right"
    return "left"


def cell_alignment(lines: list[list[float]], bbox: list[float],
                   tol: float = CELL_ALIGN_TOL) -> str:
    """"left" | "center" | "right" for one cell's text.

    Deliberately NOT `infer_alignment` with different arguments. That
    function refuses to call a single line right-aligned, and it is right
    to: a block's column is the page's text column, and one short line
    sitting anywhere inside it is genuinely ambiguous. A cell is the
    opposite -- its box is tight around its content by construction, so
    both margins are small, measured and meaningful, and one line is
    enough. Giving `infer_alignment` a flag that reverses one of its own
    stated rules would leave its docstring true only half the time.

    No extent means no alignment to recover: "left", which is what the
    cell renders as today.

    Margins are signed and compared as such, not clamped or made
    absolute: a character is assigned to a cell by its centre during
    ingest, so a glyph straddling a cell edge can push a line's extent
    slightly past the cell's own bbox, making a margin negative. Left as
    a signed value, a negative margin is simply "very close to that
    edge", which is the correct reading -- clamping it to zero or taking
    its absolute value would either wash out real position or invert
    which side reads smaller.

    Two readings, in order. A cell of several lines is asked which of
    their edges AGREE -- left, centre or right -- because lines of
    different widths can only share one of those, and that is the whole
    answer (`CELL_LINE_AGREE_TOL`); the lines of `tes5`'s bilingual
    headers share a centre and nothing else. Lines that agree on more
    than one edge (near-equal widths) or on none settle nothing and fall
    through to the margins of their union, as a single line does. There
    the margins must agree within `tol`, OR within
    `CELL_ALIGN_SLACK_FRACTION` of the slack they add up to: the ink of
    centred text is not exactly centred (see that constant), and how far
    it may be off scales with how much room it had, not with a fixed
    number of points.
    """
    if not lines:
        return "left"
    if len(lines) >= 2:
        lefts = [line[0] for line in lines]
        rights = [line[2] for line in lines]
        centres = [(line[0] + line[2]) / 2.0 for line in lines]
        spreads = {
            "left": max(lefts) - min(lefts),
            "center": max(centres) - min(centres),
            "right": max(rights) - min(rights),
        }
        agreeing = [edge for edge, spread in spreads.items()
                    if spread <= CELL_LINE_AGREE_TOL]
        if len(agreeing) == 1:
            return agreeing[0]
    left = min(line[0] for line in lines) - bbox[0]
    right = bbox[2] - max(line[2] for line in lines)
    slack = left + right
    if abs(left - right) <= tol:
        return "center"
    if slack > 0 and abs(left - right) <= slack * CELL_ALIGN_SLACK_FRACTION:
        return "center"
    return "left" if left < right else "right"


def _cell_insets(lines: list[list[float]], bbox: list[float],
                 align: str) -> tuple[float, float]:
    """``(left, right)`` indent in points for one cell's paragraph: the
    ink's distance from the edge the text is aligned to, or 0.

    Only the aligned edge: a left-aligned cell's right margin is where its
    longest line happened to stop, not a position anyone set. The inset
    is the SMALLEST over the lines, since a wrapped continuation may
    start further in and the paragraph's indent is one number. Capped so
    the widest line keeps `FIT_MARGIN_PT` of the cell -- see
    `fitting_right_indent` for why a box sized to the ink exactly wraps.
    """
    if not lines or align == "center":
        return 0.0, 0.0
    width = float(bbox[2]) - float(bbox[0])
    widest = max(line[2] - line[0] for line in lines)
    room = max(0.0, width - widest - fit_margin(widest))
    if align == "left":
        inset = min(line[0] - float(bbox[0]) for line in lines)
        return round(max(0.0, min(inset, room)), 2), 0.0
    inset = min(float(bbox[2]) - line[2] for line in lines)
    return 0.0, round(max(0.0, min(inset, room)), 2)


def cell_vertical(lines: list[list[float]], bbox: list[float],
                  font_size: float | None) -> str:
    """"top" | "center" | "bottom" for one cell's text.

    The ambiguous answer is "top", not the nearer edge: a mis-set
    `w:vAlign` moves one cell's text against its neighbours in the same
    row, which is more visible than leaving it where it already sits. An
    unmeasurable font size is not an argument for guessing a tolerance in
    points, so it takes the same default -- and a font size of zero
    counts as unmeasurable too, not as a valid zero-width tolerance.

    Margins are signed, for the same reason as `cell_alignment`: a
    straddling glyph can make "above" or "below" negative, and a signed
    comparison still reads that as close to the edge it overshot rather
    than flipping to the far side.
    """
    if not lines or not font_size or font_size <= 0:
        return "top"
    above = min(line[1] for line in lines) - bbox[1]
    below = bbox[3] - max(line[3] for line in lines)
    if abs(above - below) <= float(font_size) * CELL_VALIGN_FRACTION:
        return "center"
    return "top" if above < below else "bottom"


# Points of slack when asking whether two lines' colons share a column.
#
# Two bounds, not one, and they are not remotely the same size:
#
# - The FALSE-SPLIT bound (the tight side) is 2.18pt, the gap between
#   `JUDUL SKRIPSI`'s colon at 112.74 and `PREDIKAT`'s at 114.92. The
#   tolerance must be AT LEAST this or `colon_columns`' own "a cluster of
#   one is dropped" rule drops BOTH boxed regions -- not degrades, vanishes
#   from the feature entirely, since neither colon is ever a two-member
#   cluster on its own below that gap. This is the whole of the user's "the
#   colons should line up" complaint (feedback item 8): fall under 2.18 and
#   two of the three regions this feature exists for disappear silently.
# - The FALSE-MERGE bound (the comfortable side) is 92.88pt, the distance
#   from that same pair's cluster to the next colon column, biodata's at
#   205.62 -- measured from the skripsi/predikat cluster's FIRST member
#   (112.74), because `colon_columns` tests new membership against a
#   cluster's first member, not its most recent or its nearest (see its own
#   docstring). The genuine nearest-neighbour gap to PREDIKAT's 114.92 is
#   only 90.70pt, but that number is not what this code merges at: under
#   first-member clustering the tolerance has to reach 92.88, not 90.70,
#   before biodata's column would merge in.
#
# So the operative window is [2.18, 92.88), and the chosen 3.0 sits only
# 0.82pt above its LOWER bound -- 1.38x, not the ~31x headroom "3.0 against
# 92.88" suggests taken alone. The margin against a false merge is
# generous; the margin against a false split is not, and a future document
# whose boxed pair's colons sit much more than ~0.82pt further apart than
# this one's would lose both regions rather than merely misalign them.
#
# Biodata's own seven colons are identical to the stored precision, so
# this tolerance is inert there and only ever decides the skripsi/predikat
# pair.
KV_COLON_TOL = 3.0


def _tokens_with_x(line: dict):
    """Yield ``(token, x0, x1, font)`` for every word of `line`, in reading
    order, skipping any run whose `text` and `words` disagree.

    A run's `words` is parallel to `text.split(" ")` by construction (see
    `_runs_of_line`), so a token's index in that split IS its index in
    `words`. When the two lengths differ, the docpack was written by a
    different rule and the only safe answer is to skip that run: a
    misaligned index reports one token's position for another, which is
    worse than reporting nothing.
    """
    for run in line.get("runs") or []:
        tokens = (run.get("text") or "").split(" ")
        positions = run.get("words") or []
        if len(tokens) != len(positions):
            continue
        font = run.get("font")
        for token, pair in zip(tokens, positions):
            yield token, float(pair[0]), float(pair[1]), font


# How many times a run's own typical inter-word gap a gap must exceed
# before it is read as deliberate separation rather than a space.
#
# `tes2` page 2's summary line is the case: nine gaps, eight of them
# 2.22-2.23pt and one of 12.29pt, where the source puts "Total Mutu : 384"
# a clear distance after "... Lulus : 131.00". Extraction wrote all nine
# as a single " ", so the two halves arrived touching.
#
# 2.5 sits well clear of the widest variation a justified line produces
# between its own words, and far below the 5.5x this document's real gap
# reaches, so the rule fires on separation and not on typesetting.
WIDE_GAP_FACTOR = 2.5


def expand_wide_gaps(run: dict) -> str:
    """`run`'s text with a deliberately wide gap widened back out.

    Extraction writes ONE space between two words however far apart they
    are, so a line laid out as two halves arrives as one sentence. The
    positions that say otherwise are still in the record: the count comes
    from the gap measured against the run's OWN median gap, so it is
    stated in that run's spaces rather than in points, and survives the
    substituted font being wider than the embedded one it replaces.

    Deliberately conservative in two ways. A run whose `text` and
    `words` disagree is returned untouched, the same rule
    `_tokens_with_x` follows. And the count is floored, never rounded
    up -- the replacement font is normally the wider one, so a gap of n
    source spaces already renders wider than n. A run with fewer than
    three gaps, where a median is not a measurement of anything, is
    measured against its face's own space instead -- see `_gap_unit`:
    example6's 'Jumlah Mutu   418' has two gaps, one of them the 90pt
    the source left between the label and its value.
    """
    text = run.get("text") or ""
    tokens = text.split(" ")
    positions = run.get("words") or []
    if len(tokens) != len(positions) or len(tokens) < 2:
        return text
    gaps = [float(positions[i + 1][0]) - float(positions[i][1])
            for i in range(len(tokens) - 1)]
    unit = _gap_unit(gaps, (run.get("font") or {}).get("size"))
    if unit is None:
        return text
    out = [tokens[0]]
    for token, gap in zip(tokens[1:], gaps):
        count = int(gap / unit) if gap >= unit * WIDE_GAP_FACTOR else 1
        out.append(" " * max(1, count) + token)
    return "".join(out)


# A space of a text face is about a quarter of its size (Helvetica 0.278
# em, Times 0.25 em), and a justified line stretches one to half an em
# at the very most. A measured "typical gap" wider than that is not a
# space at all but a wide gap that happened to be the median -- a line of
# three words, two of them a value's width apart -- and the face's own
# space stands in for it.
SPACE_EM = 0.27
MAX_SPACE_EM = 0.6


def _gap_unit(gaps: list[float], size) -> float | None:
    """The width of one space for a line or run with these word `gaps`
    set at `size`: the median gap when there are enough gaps for a
    median and it is a plausible space, else the face's own space."""
    size = float(size or 0)
    unit = _median(gaps) if len(gaps) >= 3 else 0.0
    if unit > 0 and (size <= 0 or unit <= size * MAX_SPACE_EM):
        return unit
    if size > 0:
        return size * SPACE_EM
    return unit if unit > 0 else None


def _line_gap_unit(line: dict) -> float | None:
    """`line`'s own typical inter-word gap, across all its runs, or None.

    Measured over the whole line rather than per run because the runs
    that need it are the short ones: a two-word italic phrase has one
    gap, which is not a median of anything, and its neighbours are the
    runs it must be spaced against.
    """
    positions: list[list[float]] = []
    for run in line.get("runs") or []:
        tokens = (run.get("text") or "").split(" ")
        words = run.get("words") or []
        if len(tokens) != len(words):
            return None
        positions.extend(words)
    if len(positions) < 4:
        return None
    gaps = [float(positions[i + 1][0]) - float(positions[i][1])
            for i in range(len(positions) - 1)]
    unit = _median(gaps)
    return unit if unit > 0 else None


# A gap below this fraction of the line's word gap is letter spacing, not
# a space: a font change INSIDE a word leaves a few tenths of a point,
# where a real space leaves a whole one.
RUN_GAP_FRACTION = 0.5


def run_lead_spaces(line: dict) -> list[str]:
    """What belongs BEFORE each of `line`'s runs, parallel to them.

    A line is split into runs at every font change, and the space that
    separated the two words either side of that change is not stored
    anywhere -- each run carries only its own text. So an italic phrase
    mid-sentence came out welded to its neighbours: `tes2` page 2 reads
    "Media ElektronikFlipbook DiaryTerhadap Penurunan" where the source
    has spaces on both sides of "Flipbook Diary".

    The gap is real and recorded -- 2.22pt on that line, exactly its
    other word gaps -- so the separator is measured the same way
    `expand_wide_gaps` measures an intra-run one, against the line's own
    median. A run whose geometry cannot be trusted yields no separators
    at all rather than guessed ones.
    """
    runs = line.get("runs") or []
    leads = [""] * len(runs)
    unit = _line_gap_unit(line)
    if unit is None:
        return leads
    previous = None
    for index, run in enumerate(runs):
        words = run.get("words") or []
        if not words:
            continue
        if previous is not None:
            gap = float(words[0][0]) - previous
            if gap >= unit * WIDE_GAP_FACTOR:
                leads[index] = " " * int(gap / unit)
            elif gap >= unit * RUN_GAP_FRACTION:
                leads[index] = " "
        previous = float(words[-1][1])
    return leads


def line_text_with_spacing(line: dict) -> str:
    """One line record's text with its own word spacing restated.

    The two halves of the measurement a line carries, applied together:
    `expand_wide_gaps` for a gap INSIDE a run and `run_lead_spaces` for
    the one at a font change between two runs. Both decline on geometry
    they cannot trust and fall back to a single space, so the worst case
    is the text extraction already produced.
    """
    runs = line.get("runs") or []
    return "".join(lead + expand_wide_gaps(run)
                   for lead, run in zip(run_lead_spaces(line), runs))


def cell_text_from_lines(text: str, bbox: list[float],
                         lines: list[dict]) -> str:
    """`text` respaced from the line records that fall inside `bbox`.

    A table cell is the one emitter that still wrote its text exactly as
    the CSV has it, one space per gap however wide -- and a full-width
    row is exactly where that costs the most, because such a row is a
    whole line of the source laid out by whitespace. `tes3` page 2 has
    four: "Jumlah Bobot Kredit (SKS)", "Jumlah (Kredit x Angka)" and
    "Indeks Prestasi Kumulatif (IPK)" are three labels of different
    lengths whose colons all sit at x=201.26, and the CSV renders all
    three as "label : value" with the colon one space after the label --
    three different columns where the source has one. The same row also
    puts "Yudisium :" 158pt after "525.3" and the CSV puts it one space
    after.

    Lines are selected by CENTRE, the same containment test
    `ingest/tables.py` applies to a cell's words and characters, so a
    line whose bbox merely grazes a neighbouring cell does not count as
    being in it. They are used in the order given, which is reading
    order, and joined with ONE space -- what the CSV itself does with a
    cell's newlines (`ingest/tables._clean`), so a multi-line cell comes
    out of here spelled the way the emitter has always spelled it.

    The guard is the point of this function: the respaced text must
    equal `text` once both are collapsed to single spaces, or `text` is
    returned untouched. Line records and the lattice's cell assignment
    are two independent readings of one page, and they can disagree --
    a word pdfplumber merged across a rule, a cell the lattice widened.
    Where they do, this changes nothing at all. So the worst outcome
    of a mismatch is a cell that keeps today's spacing; a cell's WORDS
    can never be changed by geometry.
    """
    pieces = cell_pieces_from_lines(text, bbox, lines)
    if pieces is None:
        return text
    return " ".join("".join(piece for piece, _font in line)
                    for line in pieces)


def cell_pieces_from_lines(text: str, bbox: list[float],
                           lines: list[dict]
                           ) -> list[list[tuple[str, dict | None]]] | None:
    """``[[(text, font), ...], ...]`` for a cell -- one inner list per
    line record inside `bbox`, one piece per run of it -- or None when
    the records cannot stand in for `text`.

    The measurement `cell_text_from_lines` makes, kept per run: a cell
    is one run in the CSV but not in the source. `tes5`'s table header
    sets 'Kode Matakuliah' bold over 'Code' italic in every cell, and
    one font for the whole cell made both lines bold. Each run keeps
    the font its own line record carries; the emitter applies it per
    piece. Runs of one line are joined by `run_lead_spaces` and carry
    it; the lines are kept apart, so the emitter chooses what separates
    them and `cell_text_from_lines` puts the CSV's one space there.

    None, never a guess, under the same guard as `cell_text_from_lines`:
    no line records, none inside the cell, or a respaced text whose
    words are not `text`'s words. The caller then falls back to `text`
    in the cell's one recorded font, the behaviour a docpack ingested
    before line records existed still gets.
    """
    if not lines:
        return None
    x0, top, x1, bottom = bbox
    inside = [line for line in lines
              if (line.get("bbox")
                  and x0 <= (line["bbox"][0] + line["bbox"][2]) / 2 <= x1
                  and top <= (line["bbox"][1] + line["bbox"][3]) / 2 <= bottom)]
    if not inside:
        return None
    pieces = [[(lead + expand_wide_gaps(run), run.get("font"))
               for lead, run in zip(run_lead_spaces(line),
                                    line.get("runs") or [])]
              for line in inside]
    spaced = " ".join("".join(piece for piece, _font in line)
                      for line in pieces)
    if spaced.split() != text.split():
        return None
    return pieces


def cell_lines_inside(bbox: list[float], lines: list[dict]) -> list[dict]:
    """The line records whose centre lies in `bbox` -- the selection
    `cell_pieces_from_lines` makes, in the same order, for a caller that
    needs the records' geometry beside the pieces."""
    x0, top, x1, bottom = bbox
    return [line for line in lines
            if (line.get("bbox")
                and x0 <= (line["bbox"][0] + line["bbox"][2]) / 2 <= x1
                and top <= (line["bbox"][1] + line["bbox"][3]) / 2 <= bottom)]


def _substitute_width(text: str, font: dict | None) -> float | None:
    """`text`'s width in the core face `font` maps to, or None when it
    cannot be measured (a non-Latin-1 string, no font at all)."""
    from ..codegen import fit
    from ..codegen.fonts import map_font
    if not text or not fit.measurable(text):
        return None
    size = float((font or {}).get("size") or 0)
    if size <= 0:
        return None
    family, style, _warning = map_font(font)
    return fit.width(text, family, style, size)


def cell_breaks_fit(pieces, record: dict) -> bool:
    """Whether every one of a cell's source lines fits the cell on its
    own -- so the source's breaks can be written as breaks.

    Each line is measured in the core face its font maps to, the same
    metrics the PHP generators fit their cells with, against the cell's
    width less the inset the ink had from its edge and `FIT_MARGIN_PT`.
    A line that does not fit is one Word would wrap again, which with a
    hard break would turn two source lines into three; those cells keep
    the one-space join and leave the wrapping to Word.
    """
    bbox = record.get("bbox") or []
    if len(bbox) != 4:
        return False
    inside = cell_lines_inside(bbox, record.get("line_records") or [])
    if len(inside) != len(pieces):
        return False
    cell_font = record.get("font")
    for line, line_pieces in zip(inside, pieces):
        inset = max(0.0, float(line["bbox"][0]) - float(bbox[0]))
        room = (float(bbox[2]) - float(bbox[0])) - inset - FIT_MARGIN_PT
        widths = []
        for piece, font in line_pieces:
            measured = _substitute_width(piece, font or cell_font)
            if measured is None:
                return False
            widths.append(measured)
        if sum(widths) > room:
            return False
    return True


# The same floor `codegen.fit.MIN_SCALE` shrinks a line to, and the
# overflow under which nothing is shrunk at all: a half-percent shrink
# rounds to the same half-point `w:sz` and changes nothing but the
# width-fitting math beside it -- on `tes` it broke "Angka" in two.
CELL_MIN_SCALE = 0.83
CELL_SHRINK_SLACK = 0.01


def cell_shrink(pieces, text: str, record: dict, cell_font) -> float:
    """The factor a ONE-line cell's type is scaled by so its line fits
    the cell in the substitute face -- 1.0 when it already does, when
    the cell has several lines (Word wraps those or keeps their breaks),
    or when nothing can be measured. Floored at `CELL_MIN_SCALE`."""
    bbox = record.get("bbox") or []
    if len(bbox) != 4:
        return 1.0
    if pieces is not None:
        if len(pieces) != 1:
            return 1.0
        line = [(piece, font or cell_font) for piece, font in pieces[0]]
    else:
        if not text or "\n" in text:
            return 1.0
        line = [(text, cell_font)]
    measured = 0.0
    for piece, font in line:
        width = _substitute_width(piece, font)
        if width is None:
            return 1.0
        measured += width
    inside = cell_lines_inside(bbox, record.get("line_records") or [])
    inset = max(0.0, float(inside[0]["bbox"][0]) - float(bbox[0])) \
        if len(inside) == 1 else 0.0
    room = (float(bbox[2]) - float(bbox[0])) - inset - FIT_MARGIN_PT
    if measured <= room * (1 + CELL_SHRINK_SLACK) or measured <= 0:
        return 1.0
    return max(CELL_MIN_SCALE, room / measured)


def _scaled_font(font, scale: float):
    size = (font or {}).get("size")
    if not font or not size:
        return font
    return {**font, "size": round(float(size) * scale, 2)}


def _scaled_pieces(pieces, scale: float):
    return [[(piece, _scaled_font(font, scale)) for piece, font in line]
            for line in pieces]


def cell_lines_share_left(record: dict, tol: float = 1.0) -> bool:
    """Whether most of a cell's source lines start at one x -- at least
    two of them, and more than half -- the shape of a left-set block
    with a continuation or two indented under a value."""
    bbox = record.get("bbox") or []
    inside = cell_lines_inside(bbox, record.get("line_records") or []) \
        if len(bbox) == 4 else []
    if len(inside) < 2:
        return False
    lefts = [float(line["bbox"][0]) for line in inside]
    origin = min(lefts)
    shared = sum(1 for left in lefts if abs(left - origin) <= tol)
    return shared >= 2 and shared * 2 > len(lefts)


def cell_blank_lines(pieces, record: dict) -> list[int]:
    """How many empty lines precede each of a cell's source lines: the
    whole pitches the gap from the line above (or, for the first line,
    from the cell's top) holds beyond one, at the cell's own median
    pitch. All zeros for a cell set line under line, and for one whose
    records cannot be matched to `pieces`."""
    bbox = record.get("bbox") or []
    inside = cell_lines_inside(bbox, record.get("line_records") or []) \
        if len(bbox) == 4 else []
    if len(inside) != len(pieces) or not inside:
        return [0] * len(pieces)
    tops = [float(line["bbox"][1]) for line in inside]
    heights = [float(line["bbox"][3]) - float(line["bbox"][1]) for line in inside]
    pitches = sorted(b - a for a, b in zip(tops, tops[1:]) if b > a)
    if pitches:
        pitch = pitches[len(pitches) // 2]
    else:
        pitch = heights[0] * 1.2 if heights[0] > 0 else 0.0
    if pitch <= 0:
        return [0] * len(pieces)
    out = []
    for index, top in enumerate(tops):
        previous = float(bbox[1]) - (pitch - heights[0]) if index == 0 else tops[index - 1]
        out.append(max(0, int(round((top - previous) / pitch)) - 1))
    return out


def cell_lines_share_centre(record: dict, tol: float = 2.0) -> bool:
    """Whether every one of a cell's source lines is centred on one x --
    a two-line bilingual header, a centred title -- so the cell may be
    set centred as a whole."""
    bbox = record.get("bbox") or []
    inside = cell_lines_inside(bbox, record.get("line_records") or []) \
        if len(bbox) == 4 else []
    if not inside:
        return False
    centres = [(float(l["bbox"][0]) + float(l["bbox"][2])) / 2 for l in inside]
    return max(centres) - min(centres) <= tol


def cell_line_indents(pieces, record: dict, force: bool = False) -> list[str]:
    """Leading spaces for each of a cell's source lines: the distance
    the line stood from the cell's LEFT-MOST line, in spaces of that
    line's own gap unit, when it is a wide gap; else nothing.

    Measured against the cell's own left-most ink rather than its edge
    so the paragraph indent (`_cell_insets`, applied to every line) is
    not paid twice. A cell whose lines are centred has no left-most
    line to speak of and gets no indents, because a centred line
    prefixed with spaces would move off centre."""
    bbox = record.get("bbox") or []
    inside = cell_lines_inside(bbox, record.get("line_records") or []) \
        if len(bbox) == 4 else []
    if len(inside) != len(pieces):
        return [""] * len(pieces)
    lefts = [float(line["bbox"][0]) for line in inside]
    rights = [float(line["bbox"][2]) for line in inside]
    if not force and cell_alignment([[l, 0.0, r, 0.0] for l, r in zip(lefts, rights)],
                                    bbox) != "left" and not cell_lines_share_left(record):
        return [""] * len(pieces)
    origin = min(lefts)
    out = []
    for line, left in zip(inside, lefts):
        unit = _line_gap_unit(line)
        if unit is None:
            size = float(((line.get("runs") or [{}])[0].get("font") or {})
                         .get("size") or 0)
            unit = 0.25 * size if size else None
        gap = left - origin
        if unit and gap >= unit * WIDE_GAP_FACTOR:
            out.append(" " * int(round(gap / unit)))
        else:
            out.append("")
    return out


def _label_colon(token: str) -> str | None:
    """The value glued to a label's colon, "" if none, or None if this
    token is not a label colon at all.

    Extraction only inserts a space between two words when the gap
    between them is wide enough, so a colon and the value beside it can
    arrive as ONE token. `tes2` page 2 reads "Keterangan :A : Coba (4)":
    2.93pt was not enough, so ":" and "A" fused. Matching the bare token
    then skipped the LABEL's colon and took the one inside the value
    13.8pt further along, which is what stopped that line sharing a
    colon column with "Judul Skripsi" -- both sit at exactly 121.890118
    in the source.

    Only a LEADING colon counts, which is what keeps `line_colon_x`'s
    promise that a value containing one -- a time, a ratio -- cannot
    move the column: "09:30" does not start with a colon.
    """
    return token[1:] if token.startswith(":") else None


def line_colon_x(line: dict) -> float | None:
    """The x0 of the first ``":"`` token of `line`, or None.

    None for four distinct reasons, all deliberate: the line has no colon;
    the colon is the line's FIRST token, so there is no label and no
    key/value row to build; every run's text and positions disagree; or
    every token before the colon is an empty string (e.g. leading blanks
    from a run whose text starts with a space), which leaves `labelled`
    False exactly as if the colon really were first.

    Only the first colon counts. A value that itself contains one -- a
    time, a ratio -- must not move the column, and this is the one place
    the design tests text rather than geometry, so it is kept as narrow as
    possible.
    """
    labelled = False
    for token, x0, _x1, _font in _tokens_with_x(line):
        if _label_colon(token) is not None:
            return x0 if labelled else None
        if token:
            labelled = True
    return None


def line_value_x(line: dict) -> float | None:
    """The x0 of the first token after `line`'s first ``":"``, or None when
    the colon is last (a label with no value on its own line)."""
    seen_colon = False
    for token, x0, _x1, _font in _tokens_with_x(line):
        if seen_colon and token:
            return x0
        glued = _label_colon(token)
        if glued is not None:
            # A glued token carries ONE x0, the colon's. The value's own
            # x is simply not in the record, and neither the colon's x0
            # (on top of the colon) nor the token's x1 (past the value's
            # first character) is it. `_emit_kv_table` takes the minimum
            # over the block's rows, so declining here still leaves the
            # column set by the rows that can measure it.
            if glued:
                return None
            seen_colon = True
    return None


def line_has_value(line: dict) -> bool:
    """Whether anything at all is printed after `line`'s label colon.

    Deliberately NOT ``line_value_x(line) is not None``. That answers a
    narrower question -- where the value's left edge is -- and returns
    None for a value the extractor fused onto the colon, because a glued
    token carries only the colon's x. `tes2` page 2's "Keterangan :A"
    has a value; it just has no measurable one. Asking "is there a
    value" through the x would call that line value-less, which is the
    opposite of the truth.

    Only the FIRST colon counts, the same one `line_colon_x` reports, so
    the two always describe the same colon.
    """
    seen_colon = False
    for token, _x0, _x1, _font in _tokens_with_x(line):
        if seen_colon:
            if token:
                return True
            continue
        glued = _label_colon(token)
        if glued is not None:
            if glued:
                return True
            seen_colon = True
    return False


def _leads_with_colon(line: dict) -> bool:
    """`line`'s FIRST non-empty token is a colon (bare or glued to its
    value), so the line is a value with no label of its own."""
    for token, _x0, _x1, _font in _tokens_with_x(line):
        if _label_colon(token) is not None:
            return True
        if token:
            return False
    return False


def value_column_x(lines: list[dict]) -> float | None:
    """Where a COLON-LED block's values start, or None when `lines` are
    not one.

    `tes6` page 2 prints the biodata's values as their own block
    ('p0002_b01'), the labels as another ('p0002_b02'): every line but
    two is a leading colon and the value beside it, and `line_colon_x`
    correctly refuses the whole block -- the colon is each line's FIRST
    token, so there is no label and no key/value row to build (see
    `_label_colon`). It stays one paragraph, and a paragraph has ONE
    left edge: the thesis title's two continuation lines, which the
    source sets at 286.30 under the value they continue, came out at
    280.70 flush with the colons, 5.6pt left of where they belong.

    The column returned is the minimum over the lines that can measure
    it -- `line_value_x`, the same minimum `_emit_kv_table` takes over
    its rows -- because a value's first glyph carries its own left
    bearing: 'Mr.', '1754201043' and 'Memuaskan' all start at 285.38
    where 'Efektivitas' starts at 286.30, and the minimum is the one
    number every row agrees is inside the value column.

    None unless at least HALF the lines are value-only. Ordinary prose
    is the thing this must not touch: one line of it beginning with a
    colon is a sentence, not a column, and a block whose lines are
    mostly labelled (`label : value`) is a key/value grid that
    `kv_run_of` owns and that never reaches this path.
    """
    if not lines:
        return None
    led = [line for line in lines if _leads_with_colon(line)]
    if len(led) * 2 < len(lines):
        return None
    xs = [x for x in (line_value_x(line) for line in led) if x is not None]
    return min(xs) if xs else None


def _plan_fonts(pack) -> dict[str, fonts_embed.Plan]:
    """One plan per family the pack's lines use, trimmed to the cuts
    they use.

    A plan comes back with every cut the vendor dir has, and a cut a
    run never names is 0.3-0.7 MB of embedded file nobody sets: with
    all four cuts of every family `tes9` (23 KB, six families) wrote a
    3.8 MB docx and `tes12` 3.3 MB, against the spec's "+100-400 KB".
    Regular is always kept -- it is the cut `_fit_run` measures against
    when the plan lacks the run's own, and the one a reader falls back
    to for any other."""
    used: set[tuple[str, str]] = set()
    for page in pack.manifest().get("pages_index", []):
        for line in pack.page_lines(page["n"]):
            for run in line.get("runs") or []:
                font = run.get("font") or {}
                if font.get("family"):
                    used.add((font["family"],
                              fonts_embed.cut_for(font.get("bold"), font.get("italic"))))
    plans = {}
    for family in sorted({family for family, _ in used}):
        plan = fonts_embed.plan_for(family, pack, fonts_embed.VENDOR_DIR)
        if plan is not None:
            cuts = {cut for fam, cut in used if fam == family} | {"regular"}
            plans[family] = dataclasses.replace(
                plan, files={cut: path for cut, path in plan.files.items()
                             if cut in cuts})
    return plans


def _fit_run(run, text: str, font: dict | None, ink: float | None,
             gaps: list[float] | tuple[float, ...] = ()) -> None:
    """Scale and track `run` so the embedded face sets `text` at the
    source's `ink` width (`fonts_embed.width_fit`). `tes12`'s 'Hal 1
    dari 2' is 45.44pt of Segoe UI ink at 9pt; the class fallback (tier
    3) sets it ~10% wider, and without the fit every such run pushes
    the words after it off their measured x. A run in the source's OWN
    face (tier 1/2) is fitted only past `OWN_FACE_FIT_TOLERANCE`: its
    advances already match the ink, and what is farther off is the
    generator's own condensing -- `holdout24`'s masthead line at ~75%
    horizontal scale, which unfitted ran a quarter wide and wrapped.

    Nothing when the family has no fallback file, the size is unknown
    or the ink is (a run whose text and positions disagree): a wrong
    fit is worse than none. Nothing either when one of `gaps` -- the
    source's inter-word gaps -- is wide: the ink across a wide gap is
    whitespace the run's spaces only approximate (`expand_wide_gaps`
    states it in source spaces; a run of fewer than four tokens keeps
    its one), and a fit would put the difference into the glyphs.
    Measured on `tes12`: the grade rows '2 45 45 3.50 B' (31-34pt
    between 8pt Noto Sans words) would be scaled 328%, 'T P' 371% and
    'Predikat :' 502%. Wide is `WIDE_GAP_FACTOR` spaces of the fallback
    face at this size -- the width the emitted " " will actually have.

    `text` is the string the run EMITS, expanded gaps and all, since
    that is what the fit scales: 'a b c d' with its last gap widened to
    'a b c   d' fits at 59% of DejaVu Sans, the raw string at 71%.
    Measured with the cut the run will be set in -- a bold run against
    the fallback's bold file, whose advances differ from the regular's
    ('Hal 1 dari 2' fits DejaVu Sans at 87%, DejaVu Sans Bold at 77%)
    -- falling back to the regular file for a cut the plan lacks.
    """
    family = (font or {}).get("family")
    size = (font or {}).get("size")
    tier, files = _WIDTH_FIT.get(family) or (None, None)
    if not files or not size or ink is None:
        return
    cut = fonts_embed.cut_for(font.get("bold"), font.get("italic"))
    path = files.get(cut) or files.get("regular")
    if path is None:
        return
    space = fonts_embed.text_width(" ", float(size), path)
    if not space or any(gap >= WIDE_GAP_FACTOR * space for gap in gaps):
        return
    from .docx import apply_width_fit

    tolerance = (fonts_embed.FIT_TOLERANCE if tier == 3
                 else fonts_embed.OWN_FACE_FIT_TOLERANCE)
    apply_width_fit(run, fonts_embed.width_fit(text, float(size), ink, path,
                                               tolerance))


def _run_ink(run: dict) -> tuple[float | None, list[float]]:
    """``(ink, gaps)`` of `run` for `_fit_run`: x1 of its last word minus
    x0 of its first, and the gap before each word after the first.
    ``(None, [])`` for a run whose text and positions disagree -- the
    same rule `_run_pieces` and `expand_wide_gaps` refuse it by -- since
    its ink then belongs to words other than the ones being set."""
    words = run.get("words") or []
    tokens = (run.get("text") or "").split(" ")
    if not words or len(tokens) != len(words):
        return None, []
    gaps = [float(words[i + 1][0]) - float(words[i][1])
            for i in range(len(words) - 1)]
    return float(words[-1][1]) - float(words[0][0]), gaps


def _emit_line_runs(paragraph, line: dict) -> None:
    """`line`'s runs appended to `paragraph`: each with the space a font
    change dropped before it (`run_lead_spaces`), its wide gaps widened
    back out (`expand_wide_gaps`), its font, and its tier-three width
    fit. The one path a line's runs take into a paragraph, whether the
    paragraph is in the flow (`_emit_paragraph`) or a section's header
    or footer (`_furniture_paragraph`)."""
    from .docx import _apply_font

    leads = run_lead_spaces(line)
    for lead, run_spec in zip(leads, line["runs"]):
        text = expand_wide_gaps(run_spec)
        run = paragraph.add_run(lead + text)
        _apply_font(run, run_spec.get("font"))
        ink, gaps = _run_ink(run_spec)
        _fit_run(run, text, run_spec.get("font"), ink, gaps)


def _emit_piece(paragraph, spec: dict):
    """A `split_at_xs`/`split_at_colon` piece as a run of `paragraph`,
    with its font and, for a tier-3 family, its width fit -- the one
    path the kv and columnar table emitters put a dealt piece through,
    so a piece is fitted by the same rule as `_emit_paragraph`'s run."""
    from .docx import _apply_font

    run = paragraph.add_run(spec["text"])
    _apply_font(run, spec.get("font"))
    _fit_run(run, spec["text"], spec.get("font"), spec.get("ink"),
             spec.get("gaps") or ())
    return run

def _run_pieces(line: dict):
    """Yield ``(run, tokens, positions, separators)`` for each run of
    `line`, `separators` parallel to `tokens` and holding what belongs
    BEFORE each token: the run's own lead (`run_lead_spaces`) before its
    first word, then one " " per gap -- or several, when the gap is
    deliberately wide (`WIDE_GAP_FACTOR`, the same measurement
    `expand_wide_gaps` makes). `separators` is None for a run whose text
    and positions disagree, which the caller emits verbatim.

    Shared by `split_at_colon` and `split_at_x` so the two splits rebuild
    word spacing by one rule.
    """
    leads = run_lead_spaces(line)
    unit = _line_gap_unit(line)
    for index, run in enumerate(line.get("runs") or []):
        tokens = (run.get("text") or "").split(" ")
        positions = run.get("words") or []
        if len(tokens) != len(positions):
            yield run, tokens, positions, None
            continue
        separators = [leads[index]]
        for i in range(len(tokens) - 1):
            gap = float(positions[i + 1][0]) - float(positions[i][1])
            separators.append(" " * int(gap / unit)
                              if unit and gap >= unit * WIDE_GAP_FACTOR
                              else " ")
        yield run, tokens, positions, separators


def split_at_x(line: dict, x: float, tol: float = KV_COLON_TOL):
    """`line`'s runs split into ``(left_runs, right_runs)`` at a word x:
    every token whose x0 is at or right of ``x - tol`` goes right, the
    rest left. Same ``{"text", "font"}`` pieces as `split_at_colon`, and
    the same rule that a side's first piece carries no leading separator.

    This is how a bilingual row's translation line is dealt into the
    cells above it: `tes5` page 1's 'Faculty FACULTY OF AGRICULTURE' is
    one run with 'Faculty' at x 36.9 under the label 'Fakultas' and
    'FACULTY' at 150.2, exactly where the value 'Fakultas Pertanian'
    starts -- the colon is printed on the first line only. Splitting at
    the run's value x puts each half under its own first line. A run
    whose text and positions disagree cannot be dealt and stays whole on
    the left.

    The two-way case of `split_at_xs`, kept as the name every existing
    caller and test uses.
    """
    left, right = split_at_xs(line, [x], tol)
    return left, right


def split_at_xs(line: dict, xs: list[float],
                tol: float = KV_COLON_TOL) -> list[list[dict]]:
    """`line`'s runs dealt into ``len(xs) + 1`` groups at the ascending
    word x boundaries `xs`: a token whose x0 is at or right of
    ``xs[i] - tol`` goes in group ``i + 1`` at least, so group 0 is
    everything left of the first boundary and the last group everything
    at or right of the last. Same ``{"text", "font"}`` pieces and the
    same spacing rebuild (`_run_pieces`) as `split_at_colon`, plus each
    piece's ``"ink"`` (x1 of its last word minus x0 of its first) and
    ``"gaps"`` for `_fit_run`; and the same rule that a group's first
    piece carries no leading separator -- it starts a cell, and the
    gutter it was measured across is the table's, not the text's.

    This is how a columnar block's line is dealt into its cells: `tes5`
    page 2's 'Nilai Huruf   Bobot Nilai   Level' is ONE run whose words
    sit in three groups 35 and 45pt apart, and `_emit_columnar_table`
    splits it at the midpoints of those two gutters. A run whose text
    and positions disagree cannot be dealt and stays whole in group 0.
    """
    groups: list[list[dict]] = [[] for _ in range(len(xs) + 1)]
    for run, tokens, positions, separators in _run_pieces(line):
        font = run.get("font")
        if separators is None:
            groups[0].append({"text": run.get("text") or "", "font": font,
                              "ink": None, "gaps": []})
            continue
        taken: list[str] = []
        # The piece's ink is x1 of its last word minus x0 of its first,
        # and its gaps those between the words it took -- what
        # `_fit_run` sets the piece at in a fallback face. The gutter
        # it was dealt across belongs to the table, not the ink.
        first_x0 = last_x1 = 0.0
        gaps: list[float] = []
        side = groups[0]
        for i, token in enumerate(tokens):
            x0 = float(positions[i][0])
            wanted = groups[sum(1 for x in xs if x0 >= x - tol)]
            if wanted is not side:
                if taken:
                    side.append({"text": "".join(taken), "font": font,
                                 "ink": last_x1 - first_x0, "gaps": gaps})
                    taken = []
                side = wanted
            if not taken:
                first_x0 = x0
                gaps = []
            else:
                gaps.append(x0 - last_x1)
            last_x1 = float(positions[i][1])
            taken.append(separators[i] + token if (taken or side) else token)
        if taken:
            side.append({"text": "".join(taken), "font": font,
                         "ink": last_x1 - first_x0, "gaps": gaps})
    return groups


def split_at_colon(line: dict):
    """`line`'s runs split into ``(label_runs, value_runs, colon_font)``.

    Each side is a list of ``{"text", "font"}`` in the shape
    `_emit_paragraph` already consumes, so a caller applies fonts through
    the same `_apply_font` path rather than a second one.

    The colon itself appears in neither side: it is emitted as the middle
    column's own text, and carrying it in a side too would print it twice.
    `colon_font` is the font of the run the colon came from, which is what
    makes the emitted colon match the label it belongs to -- bold for
    `PREDIKAT`, plain for biodata.

    A split can fall INSIDE a run, and usually does: biodata's whole line
    and `PREDIKAT`'s are one run each, because their label and value share
    a font. Both sides then inherit that run's font object.

    Word spacing is rebuilt from the geometry rather than written as one
    " " per gap, so a value keeps both the separation the source put
    inside it and the spaces around a mid-sentence font change. A side's
    FIRST piece never carries a leading separator: it starts a cell.
    """
    label: list[dict] = []
    value: list[dict] = []
    colon_font = None
    side = label
    for run, tokens, positions, separators in _run_pieces(line):
        font = run.get("font")
        if separators is None:
            side.append({"text": run.get("text") or "", "font": font})
            continue
        taken: list[str] = []
        for i, token in enumerate(tokens):
            glued = _label_colon(token)
            if glued is not None and colon_font is None and (label or taken):
                if taken:
                    side.append({"text": "".join(taken), "font": font})
                    taken = []
                colon_font = font
                side = value
                # Whatever was fused onto the colon is the start of the
                # value, and it is the only copy of those characters --
                # dropping it would lose the "A" out of "A : Coba (4)".
                if glued:
                    taken.append(glued)
                continue
            taken.append(separators[i] + token if (taken or side) else token)
        if taken:
            side.append({"text": "".join(taken), "font": font})
    return label, value, colon_font


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return round((ordered[middle - 1] + ordered[middle]) / 2.0, 2)


def colon_columns(lines_by_block: dict[str, list[dict]],
                  tol: float = KV_COLON_TOL) -> list[dict]:
    """Every colon column on a page: ``{"x", "xs", "blocks", "count"}``.

    `x` is the cluster's MEDIAN colon x, which is what gets emitted. The
    median rather than an endpoint because it minimises the largest
    displacement from the source: for the skripsi/predikat pair it moves
    each by 1.09pt, where picking either end would leave one exactly right
    and the other out by the full 2.18. For biodata's seven identical
    colons it displaces nothing.

    Membership is tested against the cluster's FIRST member, never the
    previous one. Chaining off the previous member lets a run of small
    steps drift a cluster arbitrarily wide -- four colons 2.5pt apart would
    become one 7.5pt cluster under a 3.0pt tolerance. Same discipline
    `_cell_lines` uses for its line bands, and for the same reason.

    A cluster of one is dropped. A single `label : value` line does not
    establish that a layout is columnar, and converting it alone would turn
    an ordinary sentence containing a colon into a table.

    A cluster in which NO line prints anything after its colon
    (`line_has_value`) is dropped too, however many members it has. A
    dangling colon is punctuation until something stands beside it: the
    two-sided `label : value` shape is the whole evidence that a colon
    marks a column rather than ends a sentence. `tes10` page 1 is the
    counter-example this exists for -- an ordinary three-line prose
    paragraph ends "...Ujian Seminar Proposal Mahasiswa :" with its colon
    at 246.57, and an unrelated sentence two blocks down ends "Oleh dosen
    penguji yang terdiri atas :" at 249.56. Nothing relates them but
    2.99pt, a hair inside `tol`, and that coincidence was enough to make
    a column, tear the last line off its paragraph into a one-row grid,
    and lose the colon entirely (a table with no value anywhere gets a
    zero-wide colon column -- see `_emit_kv_table`).

    Members that merely JOIN a column are not required to be two-sided.
    `tes10`'s "Nama :" and "NIM :" carry no value at all and still belong
    in the grid: their colons sit at exactly the 163.00 of "Judul
    Penelitian : "xxxxxxxx"", which is the two-sided line that earns the
    column for all three.
    """
    found: list[tuple[float, str, bool]] = []
    for block_id, lines in lines_by_block.items():
        for line in lines:
            x = line_colon_x(line)
            if x is not None:
                found.append((x, block_id, line_has_value(line)))
    found.sort(key=lambda entry: entry[0])

    clusters: list[list[tuple[float, str, bool]]] = []
    for entry in found:
        if clusters and entry[0] - clusters[-1][0][0] <= tol:
            clusters[-1].append(entry)
        else:
            clusters.append([entry])

    return [{"x": _median([e[0] for e in cluster]),
             "xs": [e[0] for e in cluster],
             "blocks": sorted({e[1] for e in cluster}),
             "count": len(cluster)}
            for cluster in clusters
            if len(cluster) >= 2 and any(e[2] for e in cluster)]


def _owning_column(line: dict, columns: list[dict],
                   tol: float) -> dict | None:
    """The colon column `line`'s own colon falls in, or None.

    None both when the line has no colon at all and when its colon is
    too far from every column -- the caller distinguishes the two by
    asking `line_colon_x` itself.
    """
    x = line_colon_x(line)
    if x is None:
        return None
    match = min(columns, key=lambda c: abs(c["x"] - x))
    return match if abs(match["x"] - x) <= tol else None


def _fits_kv_row(line: dict, colon_x: float, value_x: float | None,
                 tol: float) -> bool:
    """Whether every word of `line` sits in the label cell (ends at or
    before the colon column) or in the value cell (starts at or right of
    `value_x`), so the line can be dealt into a grid row by `split_at_x`.

    False for a line with no measurable word at all: nothing to deal.
    False for any word that crosses the colon column -- that is prose
    running under the grid, not a row of it. With no `value_x` measured
    yet (every key line so far ends in its colon) only the label cell
    can take words.
    """
    tokens = [(x0, x1) for token, x0, x1, _font in _tokens_with_x(line)
              if token]
    if not tokens:
        return False
    for x0, x1 in tokens:
        if x1 <= colon_x + tol:
            continue
        if value_x is not None and x0 >= value_x - tol:
            continue
        return False
    return True


def kv_run_of(lines: list[dict], columns: list[dict],
              tol: float = KV_COLON_TOL) -> tuple[dict, int, int] | None:
    """The longest ``(column, start, stop)`` slice of `lines` that is one
    key/value grid, or None when no slice is.

    A run starts at a key line -- one whose colon falls in a column -- and
    extends over further key lines of the SAME column and over
    continuations: lines with no colon starting at the value x the run has
    measured so far. Anything else ends it. Lines outside the run stay
    prose, and the caller emits them as paragraphs around the table.

    This deliberately reverses an earlier rule that a block mixing the two
    kinds was left ALONE, on the reasoning that partial conversion reads
    worse than none. `tes2` page 2 is the counter-example: one block holds
    a summary line whose colon sits 23.5pt off, two rows that do share a
    column, the second's wrapped continuation, and a date pushed to the
    right margin. Under the old rule those two rows lost their alignment
    because of the three lines around them -- and the alignment is the
    whole point of the feature.

    The safety the old rule was reaching for is already supplied by
    `colon_columns`, which drops a cluster of one: a stray colon in a
    prose paragraph never becomes a column, so there is nothing for a run
    to attach to and the paragraph is untouched.

    The continuation test is TIGHT -- within `tol` of the value x, not
    merely at or right of it. The date on that page starts at 368.23,
    far right of the 127.56 value column but plainly not part of it; the
    loose test would have swallowed it into the last value cell.

    A colonless line can also continue the run from the LABEL x, when
    it is laid out as a row of the same grid: every word of it either
    ends before the colon column or starts at the value x
    (`_fits_kv_row`). That is a bilingual transcript's shape. `tes5`
    page 1 prints each label's English translation on the line under
    it, in italic, with no colon -- 'Nama : Mr. Joel Denesik PhD' over
    'Name', and 'Fakultas : Fakultas Pertanian' over 'Faculty  FACULTY
    OF AGRICULTURE', where the translated value starts at 150.2, the
    value x of the row above. Ending the run there left one grid row
    and six paragraphs of prose whose spacing only approximated the
    columns ('STRATA 1 (S1)' landed 15.3pt right of its source).

    The label rule is what keeps a following PARAGRAPH out: prose
    starting at the label margin runs across the colon column, and one
    word straddling it is enough to end the run. So the date above
    still ends its run (it starts at neither x), and a sentence that
    happens to sit under a grid still ends its run (it crosses the
    colon column), while a translation cannot cross it -- in the source
    it is a cell of the label column.
    """
    if not lines or not columns:
        return None

    best: tuple[dict, int, int] | None = None
    index = 0
    while index < len(lines):
        column = _owning_column(lines[index], columns, tol)
        if column is None:
            index += 1
            continue
        value_x = None
        label_x = None
        cursor = index
        while cursor < len(lines):
            line = lines[cursor]
            if line_colon_x(line) is not None:
                if _owning_column(line, columns, tol) is not column:
                    break
                label_x = line["bbox"][0]
                candidate = line_value_x(line)
                if candidate is not None:
                    value_x = (candidate if value_x is None
                               else min(value_x, candidate))
            elif value_x is not None and abs(line["bbox"][0] - value_x) <= tol:
                pass
            elif (label_x is not None
                  and abs(line["bbox"][0] - label_x) <= tol
                  and _fits_kv_row(line, column["x"], value_x, tol)):
                pass
            else:
                break
            cursor += 1
        if best is None or cursor - index > best[2] - best[1]:
            best = (column, index, cursor)
        index = max(cursor, index + 1)
    return best


# A vertical gap this wide, crossed by no word on any line of a block,
# is a column gutter; narrower is word spacing.
#
# From the corpus. `tes5` page 2's grade scale ('Nilai Huruf / Bobot
# Nilai / Level' over 'Grade / Point / Level', 'A / 4 / Coba', 'B / 3 /
# Coba 2') is the block this exists for: its two gutters are 35.4 and
# 44.5pt on the widest line and 52.5-66.6pt on the others, and the word
# gaps INSIDE its groups are 1.8pt. Every other block of three or more
# lines in the seven documents that is not a key/value grid has no
# clean gap wider than 3.7pt (`tes4`'s colonless label list, whose
# values start where the longest label ends); the key/value blocks
# reach 10.3-103.1pt at their colon column, and they are refused before
# this number is asked. 18 is five times the widest prose gap and half
# the narrowest real gutter.
COLUMNAR_GUTTER_MIN_PT = 18.0

# Fewer lines than this and the same gaps are a heading over a subtitle,
# or two names signing side by side -- a shape the paired grid and the
# two-column band already own, and one the "same groups on every line"
# test could not tell from a coincidence.
COLUMNAR_MIN_LINES = 3


def columnar_groups(lines: list[dict],
                    gutter_min: float = COLUMNAR_GUTTER_MIN_PT
                    ) -> list[tuple[float, float]] | None:
    """The ``[(x0, x1), ...]`` extents of the N >= 2 columns `lines` are
    set in, or None when they are prose.

    A columnar block is a paragraph the source laid out as a borderless
    grid: `tes5` page 2's grade scale is four lines under 'Keterangan
    Nilai', every cell centred in one of three columns, and nothing
    rules it -- pdfplumber's stream strategy did not find it either. As
    a paragraph it rendered as four right-aligned lines with the
    columns collapsed to single spaces.

    The test is geometric and asks for the columns to repeat: the union
    of every line's word extents is merged into spans, and a gap of at
    least `gutter_min` between two spans is a gutter no word on ANY
    line crosses. That is the "same N groups on every line" rule in one
    pass -- a centred heading stack, whose lines have different word
    counts at different places, merges into a single span and answers
    None; so does justified prose, whose word gaps never line up down
    three lines. Then every line must put a word in at least two of the
    groups, which is what keeps out a block whose lines simply sit at
    different x -- `tes6` page 1's '*) NH : Nilai Huruf' on the left
    with 'Halaman/ Page : 1/2' on the right, one group each.

    Two refusals on text rather than geometry, both deliberate. Fewer
    than `COLUMNAR_MIN_LINES` lines is not a grid (see that constant).
    And a colon on more than half the lines is a key/value block, which
    has a label-to-colon gutter of its own: the caller checks
    `kv_by_block` first, and this is the fallback for a block
    `kv_run_of` declined -- `tes2` page 2's 'Jumlah SKS yang Lulus :
    131.00     Total Mutu : 384' is one line and out on the count alone.

    A line with no trusted word position at all (every run's text and
    `words` disagree, see `_tokens_with_x`) cannot be placed in a group,
    and the block stays prose rather than being dealt on a guess.
    """
    if len(lines) < COLUMNAR_MIN_LINES:
        return None
    per_line: list[list[tuple[float, float]]] = []
    for line in lines:
        extents = [(x0, x1) for token, x0, x1, _font in _tokens_with_x(line)
                   if token]
        if not extents:
            return None
        per_line.append(extents)
    colons = sum(line_colon_x(line) is not None for line in lines)
    if 2 * colons > len(lines):
        return None

    # The columns are where the FULLEST rows put their words. A header
    # row is allowed to disagree: `4be8866f`'s summary sets 'SKS' centred
    # over the 'Beban' and 'Lulus' columns, and measured over every line
    # that one word bridged the two into one span, so 'Beban Lulus' had
    # only one group and the whole grid fell back to prose. With two or
    # more rows of the fullest width the columns come from those; else
    # from every line, as before.
    fullest = max(len(extents) for extents in per_line)
    body = [extents for extents in per_line if len(extents) == fullest]
    if len(body) < 2:
        body = per_line
    merged: list[list[float]] = []
    for x0, x1 in sorted(extent for extents in body for extent in extents):
        if merged and x0 <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], x1)
        else:
            merged.append([x0, x1])
    groups: list[list[float]] = []
    start = merged[0][0]
    for previous, span in zip(merged, merged[1:]):
        if span[0] - previous[1] >= gutter_min:
            groups.append([start, previous[1]])
            start = span[0]
    groups.append([start, merged[-1][1]])
    if len(groups) < 2:
        return None

    # A column the fullest rows set as two ("80 4": 'AM' and 'IP' 14pt
    # apart, under the 18pt gutter) is split where EVERY fullest row
    # leaves the same gap of at least COLUMNAR_INNER_GUTTER_PT.
    groups = _split_repeated_gutters(groups, body)

    # Every other line's words must land: in one column (which grows to
    # hold a word aligned with it -- 'Beban' left-aligned over its '20's)
    # or across two neighbouring ones (a spanning header). Members first,
    # so a header sitting in a gutter ('SKS' over 'Beban'/'Lulus') is
    # measured against the columns its neighbours have already widened.
    # A word nowhere near a column is prose, and the block with it.
    others = [extents for extents in per_line if extents not in body]
    for extents in others:
        for x0, x1 in extents:
            member = _columnar_member((x0, x1), groups)
            if member is not None:
                group = groups[member]
                group[0] = min(group[0], x0)
                group[1] = max(group[1], x1)
    # Widened columns must still stand apart -- by the inner gutter, since
    # `_split_repeated_gutters` may already have set two closer than
    # `gutter_min` on the fullest rows' own evidence.
    for previous, group in zip(groups, groups[1:]):
        if group[0] - previous[1] < COLUMNAR_INNER_GUTTER_PT:
            return None
    for extents in others:
        for extent in extents:
            if _columnar_place(extent, groups, gutter_min) is None:
                return None
    for extents in per_line:
        occupied: set[int] = set()
        for extent in extents:
            placed = _columnar_place(extent, groups, gutter_min)
            if placed is None:
                return None
            occupied |= set(range(placed[1], placed[-1] + 1))
        if len(occupied) < 2:
            return None
    return [(left, right) for left, right in groups]


# A word is a column's member when it overlaps the column and shares an
# edge with it (within this many points) or has its centre inside it.
COLUMNAR_EDGE_TOL = 3.0
# The narrowest gap that splits a column when every fullest row leaves it.
COLUMNAR_INNER_GUTTER_PT = 8.0


def _columnar_member(extent: tuple[float, float], groups) -> int | None:
    """The column `extent` belongs to: it overlaps the column and either
    starts or ends on the column's edge (a left-aligned header over
    left-aligned numbers, 'Beban' 122-150 over '20' 122-133) or has its
    centre inside. None for a word that only brushes a column -- 'SKS'
    155-175 reaching 6pt into 'Lulus' 169-180 is not in that column."""
    x0, x1 = extent
    centre = (x0 + x1) / 2.0
    best = None
    for index, (left, right) in enumerate(groups):
        overlap = min(x1, right) - max(x0, left)
        if overlap <= 0:
            continue
        if (abs(x0 - left) <= COLUMNAR_EDGE_TOL or abs(x1 - right) <= COLUMNAR_EDGE_TOL
                or left <= centre <= right):
            if best is None or overlap > best[1]:
                best = (index, overlap)
    return None if best is None else best[0]


def _columnar_place(extent: tuple[float, float], groups,
                    gutter_min: float) -> tuple | None:
    """Where one word of a columnar block sits: ``("cell", i)`` for a
    member of column `i` (`_columnar_member`), ``("span", i, j)`` when
    it bridges columns `i`..`j` (a header centred over two of them, or one
    sitting in their gutter within `gutter_min` of both), ``("cell", i)``
    again for a word that merely overlaps one column, None when it is
    nowhere near a column."""
    x0, x1 = extent
    member = _columnar_member(extent, groups)
    if member is not None:
        return ("cell", member)
    near = [index for index, (left, right) in enumerate(groups)
            if x1 > left - gutter_min and x0 < right + gutter_min]
    if len(near) >= 2 and near == list(range(near[0], near[-1] + 1)):
        return ("span", near[0], near[-1])
    touching = [index for index, (left, right) in enumerate(groups)
                if x1 > left and x0 < right]
    if len(touching) == 1:
        return ("cell", touching[0])
    return None


def _split_repeated_gutters(groups: list[list[float]],
                            body: list[list[tuple[float, float]]]
                            ) -> list[list[float]]:
    """Split a column where every fullest row leaves the same gap of at
    least COLUMNAR_INNER_GUTTER_PT -- two narrow numeric columns closer
    than the block-level gutter ('80 4' under 'AM IP'). A row with fewer
    than two words in the column, or rows whose gaps do not line up,
    leave the column whole."""
    out: list[list[float]] = []
    for left, right in groups:
        per_row = []
        for extents in body:
            inside = sorted(e for e in extents if e[1] > left and e[0] < right)
            per_row.append(inside)
        if any(len(inside) < 2 for inside in per_row):
            out.append([left, right])
            continue
        # Free bands of the first row, kept only where every row is free too.
        bands = [(a[1], b[0]) for a, b in zip(per_row[0], per_row[0][1:])
                 if b[0] - a[1] >= COLUMNAR_INNER_GUTTER_PT]
        cuts = []
        for lo, hi in bands:
            if all(not any(e[0] < hi and e[1] > lo for e in inside) for inside in per_row[1:]):
                cuts.append((lo, hi))
        if not cuts:
            out.append([left, right])
            continue
        start = left
        for lo, hi in cuts:
            out.append([start, lo])
            start = hi
        out.append([start, right])
    return out


# Word takes line spacing as a multiple. Extracted geometry produces both
# overlapping lines (a tightly-set table) and lines a page apart (a block
# whose grouping went wrong), and neither is a spacing instruction -- the
# clamp keeps a measurement error from becoming a layout instruction.
MIN_SPACING = 0.8
MAX_SPACING = 3.0


def infer_spacing(line_bboxes: list[list[float]],
                  font_size: float | None) -> float:
    """A block's line spacing as a multiple of its font size.

    Measured top-to-top rather than bottom-to-top: the top edge of a line
    bbox is stable, while the bottom moves with whichever descender the
    line happens to contain.
    """
    if not font_size or font_size <= 0 or len(line_bboxes) < 2:
        return 1.0
    pitches = [line_bboxes[i][1] - line_bboxes[i - 1][1]
               for i in range(1, len(line_bboxes))]
    ratio = statistics.median(pitches) / float(font_size)
    return round(max(MIN_SPACING, min(MAX_SPACING, ratio)), 3)


# How much wider than a block's own TIGHTEST line pitch a gap must be
# before it stops being line spacing and becomes a paragraph break,
# as a fraction of the block's font size.
#
# A Word paragraph has ONE line spacing. Every line of it is set at the
# block's median pitch (`infer_spacing`), which is exactly right for a
# block whose lines are evenly spaced and quietly wrong for one whose
# are not: the median lands between the two pitches and every line after
# the first sits somewhere neither of them is. `tes10` page 1 is the
# case this exists for. Its left signature column is ONE block whose
# line tops step 13.8, 21.0, 48.4, 13.8 -- a name, a NIP, a blank
# signing space, the next name -- and a single 17.4pt spacing compressed
# the 48.4pt signing space to nothing, lifting 'Dr. Xxxxxxxxxxxx' 31pt
# up the page. The right-hand column happens to arrive as TWO blocks
# split at its own signing space, so it kept its geometry, and the two
# columns the source prints in lockstep drifted apart.
#
# Calibrated on the whole corpus, over every multi-line block in
# tes.pdf and tes2..tes10 (58 of them, 13 with any variation at all).
# The blocks whose variation is ordinary noise -- mixed cap heights, a
# line with no descender -- top out at 0.18em of spread: `tes4` page 1's
# biodata (16.80..19.44pt on a 15.1pt font, 0.175em), `tes5` page 2's
# grade scale (0.18em), `tes6` page 2's biodata (0.16em), `tes8` page
# 1's address (0.08em). The blocks with a real break inside them start
# at 0.50em: `tes6` page 1's footer pair (3.40 then 7.94pt on a 9pt
# font), `tes10`'s signature columns (0.58em), its evaluation list
# (0.71em), its masthead's drop to the title (1.22em). Nothing in the
# corpus falls between 0.18 and 0.50, and 0.35 is the middle of that
# empty band.
#
# Measured against the block's own TIGHTEST pitch, not its median: the
# tightest is the one pitch a block demonstrably sets its lines at, and
# it is stable under exactly the skew that makes the median useless
# here -- a block with one big gap in it has a median pulled halfway
# into the gap, and nothing then looks anomalous next to it.
PARAGRAPH_BREAK_GAP_EM = 0.35


# How wide the blank strip between two lines of one block may be, as a
# multiple of its font size, before they stop being one visual row.
#
# Ingest groups lines into a block by vertical gap and font size alone
# (`textlayer._starts_new_block`), so two pieces of one printed row can
# arrive as two lines -- a label and the value beside it, set in
# different faces, whose bands overlap but do not coincide. `tes9`'s
# certificate has three: 'di' / 'Surabaya', 'diterima tahun' / '1940',
# and 'dengan Nomor Induk Mahasiswa' / '1029384711'. Stacked, each read
# as two lines where the source prints one.
#
# Every such pair in the corpus is one of six, and the GAP separates
# them cleanly. The three that are one row clear each other by 15.49,
# 15.56 and 31.98pt -- 1.55, 1.56 and 2.91 times their font size. The
# three that are not are at opposite ends of the page and must stay
# stacked: `tes7` page 1's date beside its photo placeholder at 218.87pt
# (18.2em) and `tes6` page 1's footer legend beside its page number at
# 394.97 and 397.47pt (44.2em). Nothing lies between 2.91 and 18.2, and
# 6.0 is a comfortable middle.
#
# Band overlap, which `split_side_by_side` uses as its evidence, does
# NOT separate them: the pairs that are one row overlap by 0.54-0.57 of
# the shorter line and `tes6`'s footer, which is not one row, overlaps
# by 0.62.
SIDE_BY_SIDE_GAP_MAX_EM = 6.0


def _row_bbox(row: list[dict]) -> list[float]:
    return [min(line["bbox"][0] for line in row),
            min(line["bbox"][1] for line in row),
            max(line["bbox"][2] for line in row),
            max(line["bbox"][3] for line in row)]


def side_by_side_rows(lines: list[dict],
                      font_size: float | None) -> list[list[dict]]:
    """`lines` grouped into the visual ROWS they occupy.

    One row per line unless two CONSECUTIVE lines were printed beside
    each other: horizontally disjoint, overlapping each other's band,
    and no further apart than `SIDE_BY_SIDE_GAP_MAX_EM` of the font
    size. Every other document in the corpus gets one row per line and
    is untouched by this.

    The later line must lie to the RIGHT of the earlier one. That is
    reading order, it is the only direction the corpus attests, and it
    is the only one a tab stop can express -- a stop left of where the
    line already is would be skipped for the next one and throw the text
    across the page, the same reason `hanging_value_lines` refuses to
    tab leftwards.

    One row per line, always, without a font size: the gap has no scale
    to be measured against.
    """
    if not lines:
        return []
    rows = [[lines[0]]]
    for line in lines[1:]:
        previous = rows[-1][-1]
        _ax0, atop, ax1, abottom = previous["bbox"]
        bx0, btop, _bx1, bbottom = line["bbox"]
        beside = (font_size and font_size > 0
                  and bx0 >= ax1
                  and btop < abottom and atop < bbottom
                  and bx0 - ax1 <= font_size * SIDE_BY_SIDE_GAP_MAX_EM)
        if beside:
            rows[-1].append(line)
        else:
            rows.append([line])
    return rows


# A one-line block is cut into two at a word gap of at least this many
# times its font size, with at least `WIDE_GAP_SPLIT_WORDS` words each
# side. `tes12` page 2's two names share one baseline 50.2pt apart at 9pt
# (5.6x), five words each; nothing else in the corpus reaches both bars
# without a colon: `tes7`'s 'Nomor Induk Mahasiswa : ${nim}' (4.0x) is a
# key/value row, `tes9`'s 'Born on   June 03, 1999' (7.1x) two and three
# words, `tes12`'s own 'Kode MK   Nama Mata Kuliah' (10.9x) two and three.
WIDE_GAP_SPLIT_EM = 5.0
WIDE_GAP_SPLIT_WORDS = 3
# A gap this many ems wide separates two texts whatever their length:
# example6's signature row prints 'NIP.' at x 133 and 'NIP. 0001183' at
# x 440 on one baseline, 300pt (35 em) apart, one word on the left. The
# widest gap a phrase ever holds in the corpus is `tes9`'s 'Born on
# June 03, 1999' at 7 em; a form's label-to-value gap is a colon's, and
# a colon line is never split here.
WIDE_GAP_LONE_EM = 12.0

# How much of the shorter line's height two lines must share to stand
# BESIDE each other rather than one under the other; consecutive lines
# of a flow overlap by a point or two at most.
BESIDE_LINE_OVERLAP = 0.5


def split_beside_lines(blocks: list[dict], lines: list[dict]
                       ) -> tuple[list[dict], list[dict]]:
    """`(blocks, lines)` with every line that stands BESIDE its block's
    other lines -- sharing a band with a neighbour and clear of every
    line it shares one with in x -- cut out into a `__besideN` block of
    its own; other blocks and lines are the same objects.

    Ingest stacks a column's lines into a block by their gaps, and a
    short line printed at the far side of the page between two of them
    joins it: `tes6` page 1's 'Halaman/ Page : 1/2' (x 496-568, y
    800.7-809.7) sits between '*) NH : Nilai Huruf' (797-806) and 'NA :
    Nilai Angka' (808-817), both at x 25-101. As the block's middle
    line it made the paragraph three lines tall where the source has
    two rows, and the last line spilled the page. Cut here, before the
    IR, the page number reaches `_band_rows` as an item printed abreast
    of the note, and `edge_zone_blocks` as the footer it may be.

    Only a minority of a block's lines may be beside: a block whose
    lines pair off left and right is `columnar_groups`' shape and is
    left whole. Beside lines that stack on each other form one block.
    """
    by_block: dict[str, list[dict]] = {}
    for line in lines:
        by_block.setdefault(line["block"], []).append(line)
    replaced: dict[str, tuple[list[dict], list[dict]]] = {}
    for block in blocks:
        owned = by_block.get(block["id"], [])
        if len(owned) < 3 or block.get("role") == "table":
            continue
        beside = [_stands_beside(line, [o for o in owned if o is not line])
                  for line in owned]
        count = sum(beside)
        if not count or count * 2 >= len(owned):
            continue
        rest = [line for line, aside in zip(owned, beside) if not aside]
        groups: list[list[dict]] = []
        for line in (line for line, aside in zip(owned, beside) if aside):
            if groups and not _stands_beside(line, groups[-1]):
                groups[-1].append(line)
            else:
                groups.append([line])
        new_blocks: list[dict] = []
        new_lines: list[dict] = []
        kept = dict(block)
        kept["bbox"] = _lines_bbox(rest)
        kept["text"] = "\n".join(_line_text(line) for line in rest)
        new_blocks.append(kept)
        new_lines.extend(rest)
        for part, group in enumerate(groups, start=1):
            part_id = f"{block['id']}__beside{part}"
            part_block = dict(block)
            part_block["id"] = part_id
            part_block["bbox"] = _lines_bbox(group)
            part_block["text"] = "\n".join(_line_text(line) for line in group)
            new_blocks.append(part_block)
            for line in group:
                part_line = dict(line)
                part_line["block"] = part_id
                new_lines.append(part_line)
        replaced[block["id"]] = (new_blocks, new_lines)
    if not replaced:
        return blocks, lines
    out_blocks: list[dict] = []
    for block in blocks:
        out_blocks.extend(replaced[block["id"]][0]
                          if block["id"] in replaced else [block])
    # Each new block's lines stay together, the kept block's first: the
    # IR cuts a block whose lines are not consecutive in the page's list
    # (`build_page_layout`'s `__partN`), and the beside line was between
    # the kept ones.
    out_lines: list[dict] = []
    emitted: set[str] = set()
    for line in lines:
        if line["block"] not in replaced:
            out_lines.append(line)
        elif line["block"] not in emitted:
            emitted.add(line["block"])
            out_lines.extend(replaced[line["block"]][1])
    return out_blocks, out_lines


def _stands_beside(line: dict, others: list[dict]) -> bool:
    """Does `line` share a band with at least one of `others`, and clear
    EVERY one of them in x? The second half is what tells the line at
    the side from the column it stands beside: the column's own lines
    overlap each other in x."""
    x0, top, x1, bottom = line["bbox"]
    shared = False
    for other in others:
        ox0, otop, ox1, obottom = other["bbox"]
        if x0 < ox1 and ox0 < x1:
            return False
        overlap = min(bottom, obottom) - max(top, otop)
        shorter = min(bottom - top, obottom - otop)
        if shorter > 0 and overlap >= shorter * BESIDE_LINE_OVERLAP:
            shared = True
    return shared


def _lines_bbox(lines: list[dict]) -> list[float]:
    return [min(l["bbox"][0] for l in lines), min(l["bbox"][1] for l in lines),
            max(l["bbox"][2] for l in lines), max(l["bbox"][3] for l in lines)]


def _line_text(line: dict) -> str:
    return " ".join(run["text"] for run in line.get("runs") or []).strip()


# Two stacks of lines in one block are abreast when their x-ranges are
# at least this far apart and at least one line of each shares a band.
STACK_GUTTER_MIN_PT = 12.0


def split_abreast_stacks(blocks: list[dict], lines: list[dict]
                         ) -> tuple[list[dict], list[dict]]:
    """`(blocks, lines)` with every block whose lines form TWO stacks
    printed abreast -- each at its own x, clear of the other, at least
    two lines each, and sharing at least one band -- cut into a
    `__stackN` block per stack; other blocks and lines are the same
    objects.

    `split_beside_lines` cuts out a MINORITY of lines that stand beside
    the rest; a block of two equal stacks is not that. gelombang3's
    example4 ends its page with "Kupang, 17 Juli 2024 / Direktur /
    Politeknik ..." at the right and "Jumlah SKS / IPK / Predikat" at
    the left, three lines each, in one block: stacked as one paragraph
    the summary followed the signature and the signatory's name spilled
    onto a page the source leaves blank.
    """
    by_block: dict[str, list[dict]] = {}
    for line in lines:
        by_block.setdefault(line["block"], []).append(line)
    replaced: dict[str, tuple[list[dict], list[dict]]] = {}
    for block in blocks:
        owned = by_block.get(block["id"], [])
        if len(owned) < 4 or block.get("role") == "table":
            continue
        stacks = _x_stacks_of_lines(owned)
        if len(stacks) != 2 or any(len(stack) < 2 for stack in stacks):
            continue
        left, right = sorted(stacks, key=lambda stack: min(l["bbox"][0] for l in stack))
        if (min(l["bbox"][0] for l in right) - max(l["bbox"][2] for l in left)
                < STACK_GUTTER_MIN_PT):
            continue
        if not any(_lines_share_band(a, b) for a in left for b in right):
            continue
        new_blocks, new_lines = [], []
        for part, stack in enumerate((left, right), start=1):
            part_id = f"{block['id']}__stack{part}"
            part_block = dict(block)
            part_block["id"] = part_id
            part_block["bbox"] = _lines_bbox(stack)
            part_block["text"] = "\n".join(_line_text(line) for line in stack)
            new_blocks.append(part_block)
            for line in stack:
                part_line = dict(line)
                part_line["block"] = part_id
                new_lines.append(part_line)
        replaced[block["id"]] = (new_blocks, new_lines)
    if not replaced:
        return blocks, lines
    out_blocks: list[dict] = []
    for block in blocks:
        out_blocks.extend(replaced[block["id"]][0]
                          if block["id"] in replaced else [block])
    out_lines: list[dict] = []
    emitted: set[str] = set()
    for line in lines:
        if line["block"] not in replaced:
            out_lines.append(line)
        elif line["block"] not in emitted:
            emitted.add(line["block"])
            out_lines.extend(replaced[line["block"]][1])
    return out_blocks, out_lines


def _x_stacks_of_lines(lines: list[dict]) -> list[list[dict]]:
    """`lines` grouped by x-overlap: two lines that overlap in x are one
    stack, transitively. Each stack keeps its lines in the given order."""
    stacks: list[list[dict]] = []
    for line in lines:
        x0, x1 = line["bbox"][0], line["bbox"][2]
        hits = [stack for stack in stacks
                if any(x0 < o["bbox"][2] and o["bbox"][0] < x1 for o in stack)]
        if not hits:
            stacks.append([line])
            continue
        merged = [line]
        for stack in hits:
            merged = stack + merged if stack is hits[0] else merged + stack
            stacks.remove(stack)
        merged.sort(key=lambda l: (l["bbox"][1], l["bbox"][0]))
        stacks.append(merged)
    return stacks


def _lines_share_band(a: dict, b: dict) -> bool:
    top, bottom = max(a["bbox"][1], b["bbox"][1]), min(a["bbox"][3], b["bbox"][3])
    shorter = min(a["bbox"][3] - a["bbox"][1], b["bbox"][3] - b["bbox"][1])
    return shorter > 0 and (bottom - top) / shorter >= BESIDE_LINE_OVERLAP


def split_wide_gap_blocks(blocks: list[dict], lines: list[dict]
                          ) -> tuple[list[dict], list[dict]]:
    """`(blocks, lines)` with every one-line block that holds two texts
    printed abreast cut into two `__partN` blocks, each with its own
    line; other blocks and lines are the same objects.

    Ingest joins words on one baseline into one line when nothing but
    space separates them, so `tes12` page 2's 'Dr. Pramita Iriana S.Kp.,
    M.Biomed' and 'Dr. Ali Hamzah S.Kp., MNS' -- 50.2pt apart on a line
    whose word gaps are 2.5pt -- arrived as one block. As one paragraph
    the second name stood where twenty spaces of the reader's face put
    it, and neither name could carry the rule the source draws under
    each (`classify_decorations` spans a rule against its BLOCK, and
    each rule was 46% of the joined one). Cut here, before the IR, the
    two reach it as items printed abreast (`_band_rows`) and reach
    `classify_decorations` as the blocks their rules span.

    The gate is `_wide_gap_cut`'s -- `WIDE_GAP_SPLIT_EM` with
    `WIDE_GAP_SPLIT_WORDS` a side, or `WIDE_GAP_LONE_EM` with any -- and
    no colon on the line: a `label : value` row with a wide gap is the
    key/value grid's, whatever its gap. In a block of several lines
    only ONE may be cut, and the block keeps the others; two columns of
    lines are `columnar_groups`' shape.
    """
    by_block: dict[str, list[dict]] = {}
    for line in lines:
        by_block.setdefault(line["block"], []).append(line)
    replaced: dict[str, tuple[list[dict], list[dict]]] = {}
    for block in blocks:
        owned = by_block.get(block["id"], [])
        if not owned or block.get("role") == "table":
            continue
        cuts = [(line, _wide_gap_cut(line)) for line in owned]
        cuts = [(line, cut) for line, cut in cuts
                if cut is not None
                and not _gutter_is_shared(cut, line, owned)]
        # One line of a taller block may be split -- example6's 'NIP.'
        # / 'NIP. 0001183' under a name -- but not more: a block whose
        # lines pair off left and right is `columnar_groups`' shape.
        if len(cuts) != 1 or (len(owned) > 1 and len(cuts) * 2 > len(owned)):
            continue
        line, cut = cuts[0]
        halves = _halve_line_at(line, cut)
        if halves is None:
            continue
        new_blocks: list[dict] = []
        new_lines: list[dict] = []
        # The lines above the cut line and the lines below it are two
        # blocks, not one: kept together they were placed as one unit
        # and the halves fell under BOTH -- gelombang3's example4 ends
        # with "Kupang, 17 Juli 2024 / Direktur / [Jumlah SKS = 112 |
        # Politeknik ...] / IPK / Predikat", and the summary line the
        # signature's dateline shares stood under "Predikat".
        at = owned.index(line)
        for label, rest in (("above", owned[:at]), ("below", owned[at + 1:])):
            if not rest:
                continue
            kept = dict(block)
            if label == "below" or owned[at + 1:]:
                kept["id"] = f"{block['id']}__{label}"
            kept["bbox"] = _lines_bbox(rest)
            kept["text"] = "\n".join(_line_text(other) for other in rest)
            new_blocks.append(kept)
            for other in rest:
                kept_line = dict(other)
                kept_line["block"] = kept["id"]
                new_lines.append(kept_line)
        for part, half in enumerate(halves, start=1):
            part_line = dict(half)
            part_line["block"] = f"{block['id']}__part{part}"
            part_block = dict(block)
            part_block["id"] = part_line["block"]
            part_block["bbox"] = list(part_line["bbox"])
            part_block["text"] = " ".join(
                run["text"] for run in part_line["runs"]).strip()
            new_blocks.append(part_block)
            new_lines.append(part_line)
        replaced[block["id"]] = (new_blocks, new_lines)
    if not replaced:
        return blocks, lines
    out_blocks: list[dict] = []
    for block in blocks:
        out_blocks.extend(replaced[block["id"]][0]
                          if block["id"] in replaced else [block])
    # A replaced block's lines are emitted together where its first line
    # was -- the kept lines first, then the halves -- so a block's lines
    # stay consecutive in the page's list (see `split_beside_lines`).
    out_lines: list[dict] = []
    emitted: set[str] = set()
    for line in lines:
        if line["block"] not in replaced:
            out_lines.append(line)
        elif line["block"] not in emitted:
            emitted.add(line["block"])
            out_lines.extend(replaced[line["block"]][1])
    return out_blocks, out_lines


def _gutter_is_shared(cut: float, line: dict, owned: list[dict]) -> bool:
    """Whether another line of the block has words on both sides of
    `cut` and none across it: then the gap is the block's own column
    gutter -- gelombang3's example2 sets "Jumlah Mutu        392.5" in
    a four-line summary whose values all stand at one x -- and the
    line is a row of a grid (`columnar_groups`), not two texts."""
    for other in owned:
        if other is line:
            continue
        tokens = [(x0, x1) for token, x0, x1, _font in _tokens_with_x(other)
                  if token]
        if not tokens:
            continue
        if any(x0 < cut < x1 for x0, x1 in tokens):
            continue
        if any(x1 <= cut for _x0, x1 in tokens) and any(x0 >= cut for x0, _x1 in tokens):
            return True
    return False


def _wide_gap_cut(line: dict) -> float | None:
    """The x to cut `line` at, or None: the midpoint of its widest gap
    when that gap is `WIDE_GAP_SPLIT_EM` of the type size with
    `WIDE_GAP_SPLIT_WORDS` words on each side, or `WIDE_GAP_LONE_EM`
    with any words at all on each side; never on a colon line."""
    if line_colon_x(line) is not None:
        return None
    tokens = [(token, x0, x1, font)
              for token, x0, x1, font in _tokens_with_x(line) if token]
    if len(tokens) < 2:
        return None
    size = max((float((run.get("font") or {}).get("size") or 0.0)
                for run in line.get("runs") or []), default=0.0)
    if size <= 0:
        return None
    gaps = [(tokens[i + 1][1] - tokens[i][2], i)
            for i in range(len(tokens) - 1)]
    gap, at = max(gaps)
    left, right = at + 1, len(tokens) - (at + 1)
    if gap >= WIDE_GAP_LONE_EM * size:
        pass
    elif gap < WIDE_GAP_SPLIT_EM * size:
        return None
    elif left < WIDE_GAP_SPLIT_WORDS or right < WIDE_GAP_SPLIT_WORDS:
        return None
    return (tokens[at][2] + tokens[at + 1][1]) / 2.0


def _halve_line_at(line: dict, x: float):
    """`(left, right)` copies of `line` holding the words left and right
    of `x`, each run kept with the words that are its own and each
    half's bbox the union of its words in x and the line's in y; None
    when either side would be empty. A run whose text and `words`
    disagree cannot be dealt (`_tokens_with_x`) and voids the split."""
    halves = ([], [])
    for run in line.get("runs") or []:
        tokens = (run.get("text") or "").split(" ")
        positions = run.get("words") or []
        if len(tokens) != len(positions):
            return None
        sides: tuple[list, list] = ([], [])
        for token, pair in zip(tokens, positions):
            sides[0 if float(pair[0]) < x else 1].append((token, pair))
        for side, taken in zip(halves, sides):
            taken = [(token, pair) for token, pair in taken if token]
            if taken:
                side.append({**run, "text": " ".join(t for t, _ in taken),
                             "words": [list(pair) for _, pair in taken]})
    if not halves[0] or not halves[1]:
        return None
    out = []
    for runs in halves:
        xs = [float(pair[i]) for run in runs for pair in run["words"]
              for i in (0, 1)]
        out.append({**line, "runs": runs,
                    "bbox": [min(xs), line["bbox"][1], max(xs), line["bbox"][3]]})
    return tuple(out)


def page_reference_pitches(blocks: list[dict],
                           lines_by_block: dict[str, list[dict]]
                           ) -> dict[float, float]:
    """Per font size, the median line pitch the page sets it at.

    The reference `paragraph_line_groups` falls back on for a block with
    only ONE pitch of its own: two lines have a single pitch, and a
    single pitch cannot look anomalous next to itself. `tes10` page 1's
    '3. Batal Ujian' / '4. Nilai : 100' is the case -- 22.9pt apart
    where every other 12pt block on that page steps 13.8, so the source
    plainly left a gap between them, and nothing inside the block says
    so.

    Keyed by font size rather than pooled over the page, because a page
    mixes sizes and a median across all of them is a pitch no block is
    actually set at. Pooled, `tes9` page 1 answers 8.91 -- dragged down
    by the side-by-side label/value items the IR has not joined into
    rows -- which is well UNDER the 12.8pt its body paragraphs are set
    at, and would have broken every one of them in half. Restricted to
    the block's own size, the same page answers 12.80 and nothing
    breaks.

    Only blocks with at least two lines can measure a pitch, so blocks
    with one contribute nothing and sizes nothing measures are absent.
    """
    pitches_by_size: dict[float, list[float]] = {}
    for block in blocks:
        size = (block.get("font") or {}).get("size")
        if not size:
            continue
        lines = lines_by_block.get(block["id"]) or []
        tops = [line["bbox"][1] for line in lines]
        pitches_by_size.setdefault(float(size), []).extend(
            tops[i] - tops[i - 1] for i in range(1, len(tops)))
    return {size: statistics.median(values)
            for size, values in pitches_by_size.items() if values}


def paragraph_line_groups(lines: list[dict], font_size: float | None,
                          reference_pitch: float | None = None
                          ) -> list[list[dict]]:
    """`lines` cut into the runs that share one line spacing.

    One group unless some gap between consecutive lines exceeds the
    reference pitch by `PARAGRAPH_BREAK_GAP_EM` of the font size; the
    caller emits each group as its own Word paragraph, so the break is
    carried by `space_before` -- which is measured -- instead of being
    averaged into a line spacing that then misplaces every line around
    it.

    The reference is the block's OWN tightest pitch whenever it has two
    to compare, and `reference_pitch` (the page's, for this font size --
    see `page_reference_pitches`) when it has one. One group, always,
    when the block has neither, and when it has no font size: that is
    the only scale there is to judge a gap against, and `infer_spacing`
    gives up on the same blocks for the same reason.

    Pure geometry on purpose, and no text is read: the question is where
    the source stopped setting lines and left space, and the answer is
    entirely in the tops.

    Splitting is idempotent for the block's-own-pitch case, which is the
    one that recurses: every group's pitches lie below the limit the
    whole block's tightest pitch set, and a group's own tightest pitch is
    at least that one, so re-running this on any group returns it whole.
    """
    if not font_size or font_size <= 0 or len(lines) < 2:
        return [list(lines)]
    tops = [line["bbox"][1] for line in lines]
    pitches = [tops[i] - tops[i - 1] for i in range(1, len(tops))]
    if len(pitches) >= 2:
        reference = min(pitches)
    elif reference_pitch is not None:
        reference = reference_pitch
    else:
        return [list(lines)]
    limit = reference + font_size * PARAGRAPH_BREAK_GAP_EM
    groups: list[list[dict]] = [[lines[0]]]
    for index, pitch in enumerate(pitches, start=1):
        if pitch > limit:
            groups.append([])
        groups[-1].append(lines[index])
    return groups


def line_spacing_value(ratio: float, font_size: float | None):
    """`infer_spacing`'s ratio, turned into what `paragraph_format
    .line_spacing` should actually be assigned.

    Assigning the bare ratio writes `w:lineRule="auto"`, under which Word
    and LibreOffice both scale against the FONT's own natural single-line
    metric (ascent + descent + internal leading), not against its nominal
    point size -- for most fonts that natural metric already runs 10-20%
    taller than the size alone. `ratio` is `measured_pitch / font_size`,
    so re-applying it as an "auto" multiple compounds that gap: every
    paragraph renders measurably taller than the pitch it was measured
    at. Confirmed on `tes4`/ijazah1 (`example_input/tes4.pdf`): rendering
    the generated .docx in LibreOffice pushed the signature line onto a
    second page, even though every block's own bbox already fits within
    one page's height at the source's own measured pitch. Switching every
    such paragraph to `Pt(ratio * font_size)` -- `w:lineRule="exact"`,
    which Word honours as literal points, no font-metric scaling -- was
    verified (by hand-patching the generated XML and re-rendering) to
    restore the one-page layout.

    Returns the bare ratio, unconverted, when there is no font size to
    multiply against (`infer_spacing` itself falls back to the same
    case): a raw multiple is still strictly better than not setting
    line spacing at all, and there is no point value to be exact ABOUT.
    """
    from docx.shared import Pt
    return Pt(ratio * font_size) if font_size else ratio


def exact_line_lead(spacing, line_bboxes: list[list[float]]) -> float:
    """How far a paragraph's BOX stands above its first line's ink, in pt.

    Under `w:lineRule="exact"` -- which `line_spacing_value` chooses for
    every paragraph that has a font size to be exact about -- Word gives
    each line a box of exactly `spacing` points and sets the text on the
    BASELINE, at the box's foot. A paragraph of n lines is therefore
    `n * spacing` tall while its ink measures `(n-1) * pitch + one line`,
    and the difference sits above the first line, inside the box.

    Nothing modelled that, so a paragraph's box top was placed where its
    first line's INK starts. Two consequences, both measured on `tes9`:

    - Every line of a multi-line paragraph rendered `spacing - line` too
      low. That is the residual the checkbox placement on `tes10` was
      left with, 1.6pt in a 9.75pt box.
    - The same amount was added to the document's height, per multi-line
      paragraph and without telescoping away, because the box's foot
      overran the ink's. `tes9` carries three such paragraphs at 2.30pt
      each: its flow declared 588.90pt of a 581.50pt text area, 7.40pt
      it did not have, and dropped its last block -- the 1pt 'Powered by
      TCPDF' line the generator prints in the bottom corner -- onto a
      second page that looked, at 1pt, entirely blank.

    Measured from the row bboxes rather than from the font size: a line's
    ink is not its nominal size, and the rows are what the box is built
    from. Never negative -- `tes9`'s 'di' beside 'Surabaya' is one ROW
    whose union bbox stands 4.52pt taller than the box it is set in, and
    a paragraph cannot begin above where the flow has reached.

    Zero when `spacing` is not an exact point value: without a font size
    `line_spacing_value` returns a bare multiple, `w:lineRule="auto"`,
    and there is no literal box height to measure the lead against.
    """
    if not line_bboxes or not hasattr(spacing, "pt"):
        return 0.0
    ink = max(b[3] for b in line_bboxes) - min(b[1] for b in line_bboxes)
    return round(max(0.0, len(line_bboxes) * spacing.pt - ink), 2)


# The most a key/value cell's line spacing may be, as a multiple of its
# font size, when the block's pitches are NOT uniform. A cell's exact
# line box puts its ink at the box's foot, so a cell set at the pitch
# between a key line and a continuation that stands 1.5 pitches under
# it -- `holdout23`'s dotted revision rows, 20.7pt on a 12pt face,
# then 26.7 to the next row -- lands the key line 8.7pt under the row's
# top and every row's first line with it. A block that sets every line
# at one pitch (a biodata grid at 1.6) keeps it: that pitch is its line
# spacing. Above this, in a block with a break inside it, the pitch is
# a gap between paragraphs, and `_emit_kv_table` carries it as
# `space_before`.
KV_CELL_MAX_SPACING = 1.3


def cell_line_spacing(block: dict, lines: list[dict]):
    """The exact line spacing a grid of `lines` sets on its cells: the
    block's median pitch when its lines are set evenly, else its
    tightest pitch capped at `KV_CELL_MAX_SPACING` of the font size.

    One function so the value that SIZES a table's rows and the value the
    gap above it is measured against cannot drift apart: `_emit_kv_table`
    sets its cells from this, and `table_lead` reads the same number back.
    """
    size = (block.get("font") or {}).get("size")
    boxes = [line["bbox"] for line in lines]
    ratio = infer_spacing(boxes, size)
    if size and len(boxes) >= 3:
        pitches = [boxes[i][1] - boxes[i - 1][1] for i in range(1, len(boxes))]
        if max(pitches) - min(pitches) > size * PARAGRAPH_BREAK_GAP_EM:
            ratio = min(min(pitches) / size, KV_CELL_MAX_SPACING)
            ratio = round(max(MIN_SPACING, ratio), 3)
    return line_spacing_value(ratio, size)


def table_lead(spacing, lines: list[dict]) -> float:
    """How far a table's first row's BOX stands above its first line's ink.

    The same debt `exact_line_lead` describes, owed by a table instead of a
    paragraph. A cell paragraph set at `w:lineRule="exact"` puts its ink at
    the box's foot, and the FIRST row's box top is the table's own top --
    so a table placed where the source's first line of ink starts renders
    that ink `spacing - ink` too low, and everything below it with it.

    `_emit_paragraph` gives this back through `space_before`. A table has
    no `space_before`, so the separator above it is where it comes off --
    which is the same place `infer_gaps` put the gap in the first place.

    The FIRST row only, and its first line. `exact_line_lead` takes a whole
    paragraph because a paragraph's lines share one box; a table's rows are
    separate paragraphs in separate rows, and the rows below the first are
    positioned by the rows above them, not by the table's top.
    """
    return exact_line_lead(spacing, [lines[0]["bbox"]]) if lines else 0.0


def infer_indent(block_bbox: list[float], line_bboxes: list[list[float]],
                 column: list[float] | None) -> tuple[float, float]:
    """``(left_indent, first_line_indent)`` in points, relative to the
    column and to the block respectively.

    `first_line_indent` may be NEGATIVE and is deliberately not clamped: a
    bullet or a numbered item outdents its first line, Word expresses that
    natively, and flattening it to zero would lose real structure.

    Both are zero without a column -- there is nothing to indent from.
    """
    if column is None or not line_bboxes:
        return (0.0, 0.0)
    left = round(max(0.0, block_bbox[0] - column[0]), 2)
    first = round(line_bboxes[0][0] - block_bbox[0], 2)
    return (left, first)


def native_column_widths(
        render_bounds: list[tuple[float, float]],
) -> tuple[tuple[float, float], float, float]:
    """``(widths, gutter, slack)`` for a native two-column Word section
    whose measured columns are `render_bounds`.

    The measured left column ends at its widest line's right edge, so a
    Word column exactly that wide has NO room: on `tes6` page 2 the
    label column is 2183 twips (109.15pt) and 'Praktek Kerja Lapangan
    di' is 106.8pt behind a 2.4pt left indent -- 0.05pt too wide once
    the column width is rounded to twips, and the line wrapped at 'di',
    dragging every label under it a row off its value. The right column
    never had this problem: its right edge is the page margin.

    Where the boundary between two columns lies is not observable from
    the text -- any x between the left column's last glyph and the right
    column's first is consistent -- so the left Word column is extended
    to the gutter's midpoint, the same split `columnar_groups` uses for
    a borderless grid, and the gutter shrinks by the same amount so the
    right column still starts where it did. The extra width is returned
    as `slack`: a paragraph anchored to the column's RIGHT edge (right,
    centred, justified) must give it back as a right indent, or it would
    be set against the wider box -- see `paragraph_indents`.
    """
    (left_x0, left_x1), (right_x0, right_x1) = render_bounds
    mid = (left_x1 + right_x0) / 2.0
    slack = round(max(0.0, mid - left_x1), 2)
    return ((max(1.0, mid - left_x0), max(1.0, right_x1 - right_x0)),
            max(0.0, right_x0 - mid), slack)


def paragraph_indents(alignment: str, block_bbox: list[float],
                      line_bboxes: list[list[float]],
                      column: list[float] | None,
                      *, slack: float = 0.0) -> tuple[float, float, float]:
    """``(left_indent, right_indent, first_line_indent)`` -- SAFE to write
    as ``w:ind`` regardless of `alignment`.

    `slack` is how much wider the Word column is than `column`, the
    measured one -- see `native_column_widths`. A LEFT-aligned paragraph
    never reaches its right edge in the source, so the right edge carries
    no layout information for it and it gets no right indent: that is
    what lets a line the exact width of the measured column stop
    wrapping. Right, centred and justified paragraphs ARE placed by that
    edge, so they take the slack back as a right indent and land where
    the measured column would have put them.

    Indent-vs-centring composition bug: `infer_indent`'s `left` is `block.x0 -
    column.x0`. That is a real left indent only for a block anchored to
    the column's left edge -- "left" and "justify". For a CENTRED block
    the same number is half of the centring gap, not a margin, and
    writing it as `w:ind w:left` on top of `w:jc="center"` makes Word
    centre the text inside a box that starts that far in -- measured on
    the reference document as the masthead landing 98-114pt right of
    where it belongs. `infer_alignment` and `infer_indent` are each
    individually correct and individually well tested; the defect lived
    only in their composition, which is why it gets its own function and
    its own tests rather than being inlined at the call site again.

    - `"left"` / `"justify"`: keep `infer_indent`'s left and first-line
      values, no right indent.
    - `"right"`: the block's real margin is on the OTHER side --
      `column.x1 - block.x1` -- as a right indent; no left indent, no
      first-line indent (there is no left edge to offset it from).
    - `"center"`: no LEFT-margin indent -- centring is already expressed
      by `w:jc="center"`, and the box `w:jc` centres must not be narrowed
      by a leftover left-margin number. It may still be trimmed
      SYMMETRICALLY, which moves the axis without reintroducing that bug;
      see below.

    Centring in the wrong box: `w:jc="center"` centres in the column, and
    `infer_alignment` does not always decide centring FROM the column.
    Its page test asks about the page; `centred_by_measurement` asks
    about nothing but the block. Where those agree with the column
    nothing shows, and for most of the corpus they do. Where they do not,
    the block lands off its source axis by the whole difference:

    | block                          | source axis | column axis | off by |
    |--------------------------------|-------------|-------------|--------|
    | `tes10` p1 masthead            | 304.17      | 345.81      | 41.64  |
    | `tes9` certificate title lines | 415.21      | 395.66      | 19.55  |
    | `tes4` p1 masthead and body    | 467.70      | 474.42      |  6.72  |
    | `tes5` p2 'Pekanbaru' / 'Dekan'| 462.04      | 454.96      |  7.08  |
    | `tes8` p1 address              | 340.27      | 335.86      |  4.41  |

    So a centred paragraph is centred where the SOURCE centred it. The
    Word box is trimmed on one side by twice the offset, which moves its
    centre onto the source's axis and costs the same width either way.
    `measured_center` supplies the axis, and answers None for a block
    whose lines share none -- then the column is all there is, and the
    old answer stands unchanged.

    The trim is CLAMPED so the widest line still fits. A narrowed box is
    a box text can wrap in, and a wrapped line does not land 41.64pt
    better placed, it lands on the next line. Where the axis cannot be
    reached without wrapping, the paragraph goes as far towards it as it
    can and no further: on `tes10`'s masthead that costs nothing (the
    83.28pt trim leaves 330.88pt against a 326.34pt widest line, 4.54pt
    to spare), but nothing here relies on that holding for every
    document.
    """
    if column is None:
        return (0.0, 0.0, 0.0)
    slack = round(max(0.0, slack), 2)
    if alignment == "center":
        left, right, first = _centre_indents(line_bboxes, column, slack)
    elif alignment in ("left", "justify"):
        left, first = infer_indent(block_bbox, line_bboxes, column)
        right = slack if alignment == "justify" else 0.0
    elif alignment == "right":
        left, first = 0.0, 0.0
        right = round(max(0.0, column[1] - block_bbox[2]) + slack, 2)
    else:
        left, right, first = 0.0, slack, 0.0
    right = fitting_right_indent(right, left, line_bboxes, column, slack)
    return (_absorbed_left_indent(left, right, line_bboxes, column, slack),
            right, first)


def page_edge_right_indent(alignment: str, block_bbox: list[float],
                           column: list[float], margin_room: float) -> float:
    """The NEGATIVE right indent a left-aligned paragraph takes when its
    ink reaches the column's right edge, or 0.

    A left-aligned paragraph takes no right indent (`paragraph_indents`:
    its right edge carries no layout information), so its box ends at
    the column's edge. When the page's right margin is that edge -- the
    margin is the ink's own extent, and this block is the ink that set
    it -- the box is exactly as wide as the line, and any face a point
    wider wraps it: `tes12`'s 'Hal 1 dari 2' (x 504.5-549.9 on a margin
    at 549.9) broke '2' onto a second line and once pushed the footer
    onto a page of its own. Past that edge lies the margin, where
    nothing stands, and the paragraph takes it: a negative `w:ind
    w:right`, which Word and LibreOffice both honour. The same room a
    key/value table's value column takes when the values end at the
    edge (`overhang`, `_emit_kv_table`).

    Only when the ink reaches the edge within `ALIGN_TOL`, and only for
    a left-aligned paragraph: a right-aligned or centred one is PLACED
    by that edge and keeps its box. `margin_room` is zero everywhere
    but the page's own flow and the last native column, whose edge is
    the page's -- a native left column's room is the half gutter its
    Word column already holds, and a cell's text stays in its cell --
    so nothing else moves.
    """
    if alignment != "left" or margin_room <= 0:
        return 0.0
    if block_bbox[2] < column[1] - ALIGN_TOL:
        return 0.0
    return round(-margin_room, 2)


# Points of room a paragraph's box keeps beyond its own widest line.
#
# Every width compared here was measured twice by two engines that do not
# agree: a docpack bbox is the INK the SOURCE's face left on the page, and
# a wrap is decided by the ADVANCE width of the substitute face Word or
# LibreOffice actually has. `tes11`'s 'Prof. PHILIPHI DE ROZARI, S.Si.,
# M.Si., M.Sc., Ph.D.' is a 318.10pt bbox that LibreOffice sets as 317.90pt
# of ink -- NARROWER -- and still wraps in a 318.10pt box; swept a twip at
# a time, it fits from 318.20 up. So the engine wanted between 0.00 and
# 0.10pt more than the bbox says, and a box sized to the bbox exactly is
# not a tight fit but no fit at all.
#
# 0.50 is five times the largest need measured and ten times the 0.05pt of
# twips quantization `native_column_widths` records for the same problem.
# It is spent out of a right indent, so a right-aligned block lands at most
# 0.50pt right of its source edge and a centred one at most 0.25pt off its
# axis -- an order of magnitude inside `ALIGN_TOL`, which is this file's
# own word for "the same edge".
#
# Applied through `min()`, never as a fixed reservation: a paragraph whose
# box already has this much room keeps every point of the indent its
# alignment asked for, and nothing in the corpus but the tight cases moves.
FIT_MARGIN_PT = 0.5


# ...and a long line needs more. The two engines' disagreement is per
# glyph, so it adds up along the line: an ijazah's 'has successfully
# completed ... Undergraduated education' (job fc3c8d6b) is a 808.23pt
# line in DejaVu Serif 15pt that LibreOffice wraps in a 808.75pt box
# (0.52pt of room) and sets on one line from 809.25pt up (1.02pt) --
# swept 10 twips at a time. Its last word fell to a line of its own and
# took the page's last line, a footer, onto a second page. 0.15% of the
# width is 1.21pt there; under 333pt it is less than `FIT_MARGIN_PT`,
# so every line `tes11` measured keeps the old margin exactly.
FIT_MARGIN_SHARE = 0.0015


def fit_margin(widest: float) -> float:
    """The room a box keeps beyond a widest line of `widest` points."""
    return max(FIT_MARGIN_PT, widest * FIT_MARGIN_SHARE)


def fitting_right_indent(right: float, left: float,
                         line_bboxes: list[list[float]],
                         column: list[float], slack: float) -> float:
    """`right`, reduced until the widest line still fits the box.

    The one clamp every right indent this file writes passes through.

    A right indent is always a claim about PLACEMENT -- where the source
    put an edge or an axis -- and it is paid for in WIDTH, because Word
    has only one box and it both places the text and wraps it. Where the
    two conflict, fitting wins, for the reason `_centre_indents` already
    gives about its own trim: a wrapped line does not land better placed,
    it lands on the next line.

    `_centre_indents` had that clamp and it could not fire, because it
    measured the room against the MEASURED column while the box Word lays
    out is `slack` wider -- and the slack, handed straight back as a right
    indent by every one of the branches above, was never clamped by
    anything. On `tes11` that is the whole of the defect twice over. The
    left signature block is the only block in its native column, so the
    column's right edge IS its widest line's right edge (`text_column`
    and `native_column_widths` both measure a column FROM the text in
    it); `native_column_widths` then extends the Word column half a
    gutter past that edge precisely so the line has somewhere to sit, and
    the give-back took all 55.31pt of it straight back. The box came out
    318.10pt against a 318.10pt line -- the source's own measurement,
    with nothing left for the difference between two engines' idea of how
    wide that text is -- and 'Ph.D.' wrapped.

    So the room is measured against the box Word really has, which is
    what `slack` means, and the margin the widest line keeps is
    `FIT_MARGIN_PT`.

    A `left` indent is passed in rather than clamped on the same terms:
    it is the block's real margin from the column edge, the one number
    here that is a direct measurement rather than a placement claim, and
    narrowing the box is what the right indent is for. It gives up ground
    only where the right indent has none left to give and the whole
    shortfall is inside `FIT_MARGIN_PT` -- see `_absorbed_left_indent`.
    """
    if right <= 0:
        return 0.0
    widest = max((b[2] - b[0] for b in line_bboxes), default=0.0)
    box = (column[1] - column[0]) + slack - max(0.0, left)
    return round(max(0.0, min(right, box - widest - fit_margin(widest))), 2)


def _absorbed_left_indent(left: float, right: float,
                          line_bboxes: list[list[float]],
                          column: list[float], slack: float) -> float:
    """`left`, less the last hair the widest line needs -- or `left`.

    The other end of `fitting_right_indent`, and deliberately not the
    same rule. A LEFT-aligned paragraph has no right indent to clamp: its
    box runs from the block's own left edge to the column's right edge,
    and a column is measured FROM the text in it, so a block that reaches
    the column's right edge is again sized to its own widest line with
    nothing to spare. `tes11`'s 'Nomor: 001014442012026100021' is that
    block -- it is the rightmost thing on the page, so the page's right
    margin was derived from ITS right edge -- and 'Nomor:' wrapped to a
    line of its own above the number.

    The give is capped at `FIT_MARGIN_PT` and the whole shortfall must
    fit inside it. That cap is the point, not a safety valve. A right
    indent spent here buys width out of a placement CLAIM; a left indent
    is where the text starts, measured, and moving it is moving the text.
    `FIT_MARGIN_PT` is this file's allowance for two engines disagreeing
    about how wide a string is, so absorbing that much is correcting for
    the disagreement -- and a shortfall wider than it is not disagreement
    at all, it is a line that genuinely does not fit its column, which no
    indent can fix. `tes4` has one: its box is 12.5pt short, and taking
    12.5pt off its left indent would trade a wrap for text starting
    12.5pt from where the source starts it. It keeps its wrap.

    It is INSURANCE, and it is priced as such. It fires on every box
    within `FIT_MARGIN_PT` of its own widest line, not only on the ones
    that happen to wrap in the one renderer this was measured in -- which
    is the point, because a box that close to its line wraps or does not
    wrap according to which face the reader substitutes. In the corpus it
    moves four blocks: `tes11`'s 'Nomor:' line, which stops wrapping, and
    three that were not wrapping in LibreOffice and now start 0.4pt left
    of their source x (`tes10` 72.10 -> 71.60 against 72.00, and two
    more on the same terms). 0.4pt is a fifteenth of `ALIGN_TOL`, which
    is this file's own word for "the same edge", and a wrap is a line
    landing in the wrong place entirely.
    """
    if left <= 0 or right > 0:
        return round(max(0.0, left), 2)
    widest = max((b[2] - b[0] for b in line_bboxes), default=0.0)
    margin = fit_margin(widest)
    short = widest + margin - ((column[1] - column[0]) + slack - left)
    if short <= 0 or short > margin:
        return round(left, 2)
    return round(max(0.0, left - short), 2)


def _centre_indents(line_bboxes: list[list[float]], column: list[float],
                    slack: float) -> tuple[float, float, float]:
    """The centred case of `paragraph_indents` -- see its docstring.

    Word's box before any indent runs from `column[0]` to
    `column[1] + slack`; giving the slack back as a right indent is what
    made it concentric with the measured column. Here the target is the
    SOURCE's axis instead, so the same box is trimmed until its centre
    lands there: from the right when the axis is left of the column's,
    from the left when it is right of it. Either trim costs twice the
    offset in width, which is why the clamp is one test and not two.
    """
    axis = measured_center(line_bboxes)
    if axis is None:
        return (0.0, slack, 0.0)
    offset = axis - (column[0] + column[1]) / 2.0
    # Within `ALIGN_TOL` the two axes are the SAME axis. That is the whole
    # meaning of the constant here -- `infer_alignment` calls a block
    # centred on the page when its centre is this close to the page's --
    # and a centred paragraph that needs no move keeps the property it has
    # always had: `w:jc="center"` and not one indent attribute. Only past
    # it are they two different axes, and only then does the box move.
    if abs(offset) <= ALIGN_TOL and not centred_by_measurement(line_bboxes):
        return (0.0, slack, 0.0)
    # Room the trim may take: what the box has beyond its widest line.
    # The box is the one WORD lays out, `slack` wider than the measured
    # column, and the line keeps `FIT_MARGIN_PT` of it -- the same terms
    # `fitting_right_indent` clamps the right indent on, so a trim spent
    # on the left and a trim spent on the right cost the same width.
    widest = max((b[2] - b[0] for b in line_bboxes), default=0.0)
    room = max(0.0, (column[1] - column[0]) + slack - widest - fit_margin(widest))
    trim = min(2.0 * abs(offset), room)
    if offset < 0:
        return (0.0, round(slack + trim, 2), 0.0)
    return (round(trim, 2), slack, 0.0)


def hanging_value_lines(alignment: str, block_bbox: list[float],
                        lines: list[dict],
                        column: list[float] | None,
                        tol: float = KV_COLON_TOL):
    """``(tab_pt, indices)`` for a colon-led block whose values wrap, or
    None.

    `tab_pt` is the value column measured from `column`'s left edge --
    where a tab stop puts the wrapped lines -- and `indices` are the
    lines that get one.

    Every line of such a block is emitted into ONE paragraph separated
    by `<w:br/>`, and each of those lines starts at the paragraph's left
    indent: the block's own edge, which for `tes6` page 2's biodata
    values is the colon column at 280.63. A line the source set at the
    VALUE column instead -- the thesis title's 'Terhadap ...' and
    'Teknologi ...' continuations, both at 286.30 -- has nowhere else to
    say so. Word's first-line indent reaches only line one (which is why
    '617/Faperta/AGI/Ad/2021', set out at 474.27, already lands right),
    and a hanging indent would move the colon lines too.

    A tab stop is the one paragraph property that places a line INSIDE
    a paragraph, and it is exact: the line starts at the left indent,
    which is left of the stop by construction, so the tab advances to
    the stop and to nothing else.

    Deliberately narrow. It fires only when:

    - the paragraph is left-aligned or justified, the two alignments
      that place text by the left edge the tab measures from;
    - `value_column_x` reads the block as colon-led at all -- at least
      half its lines are a leading colon and a value;
    - the value column lies strictly right of the block's left edge,
      so a tab can only ever move a line RIGHT (a stop left of the
      current position is skipped for the next one, which would throw
      the line across the page);
    - the line is not the first (that one has `first_line_indent`), does
      not lead with a colon of its own, and ALREADY sits at the value
      column within `tol`. That last test is what keeps a line the
      source put somewhere else where the source put it -- the
      document number at 474.27 is 188pt clear of the column and is
      never tabbed.
    """
    if column is None or alignment not in ("left", "justify"):
        return None
    value_x = value_column_x(lines)
    if value_x is None or value_x <= block_bbox[0] + 0.5:
        return None
    indices = [index for index, line in enumerate(lines)
               if index and not _leads_with_colon(line)
               and abs(line["bbox"][0] - value_x) <= tol]
    if not indices:
        return None
    return round(value_x - column[0], 2), set(indices)


def infer_gaps(prev_block: dict | None, block: dict) -> float:
    """Space before `block`, in points.

    Only space-BEFORE, never space-after, and the signature takes no
    following block on purpose. Spec §9 sketches a `(before, after)` pair;
    setting both double-counts every gap, because one block's `after` and
    the next block's `before` describe the same empty strip and Word adds
    them together. One owner per gap, and it is the block below it.

    Never negative: extracted bboxes overlap often enough that this is a
    real case, not a defensive one, and Word rejects a negative
    space-before.
    """
    if prev_block is None:
        return 0.0
    return round(max(0.0, block["bbox"][1] - prev_block["bbox"][3]), 2)


# A rule this close to a cell edge is that edge's border. Wider than
# ALIGN_TOL because a rule's recorded position is its stroke's centre
# while a cell's bbox edge is its inside face, so the two legitimately
# differ by half a stroke width plus extraction noise.
BORDER_TOL = 2.0

# A rule must cover at least this fraction of the cell's edge to be that
# edge's border. Without it, a short rule belonging to a neighbouring cell
# -- or a stray tick at the right coordinate -- would draw a full border.
MIN_SPAN_OVERLAP = 0.5


def box_edges(boxes: list[dict]) -> list[dict]:
    """The four sides of every stroked box, as rule dicts.

    Some generators draw a table's lattice as one stroked rectangle per
    cell rather than as lines. `pdfplumber` reports those under `rects`,
    ingest files them as `boxes`, and `match_borders` reads rules -- so
    without this, such a table converts with no borders at all. The
    reference document draws its lattice with lines and is unaffected;
    other documents are not.

    Unstroked boxes contribute nothing: a fill with no stroke is a shaded
    region, not a border.
    """
    edges: list[dict] = []
    for box in boxes:
        if not box.get("stroke"):
            continue
        x0, top, x1, bottom = box["bbox"]
        width = box.get("width") or 0.0
        edges.append({"bbox": [x0, top, x1, top], "width": width, "dir": "h"})
        edges.append({"bbox": [x0, bottom, x1, bottom], "width": width, "dir": "h"})
        edges.append({"bbox": [x0, top, x0, bottom], "width": width, "dir": "v"})
        edges.append({"bbox": [x1, top, x1, bottom], "width": width, "dir": "v"})
    return edges


def _covers(rule_lo: float, rule_hi: float, cell_lo: float,
            cell_hi: float) -> bool:
    extent = cell_hi - cell_lo
    if extent <= 0:
        return False
    overlap = min(rule_hi, cell_hi) - max(rule_lo, cell_lo)
    return overlap / extent >= MIN_SPAN_OVERLAP


def _matches_side(cell_bbox: list[float], rule: dict, side: str,
                  tol: float) -> bool:
    """Does one rule (or box-derived edge) lie along one cell side, within
    tolerance and spanning enough of it? The single geometric predicate
    `_best_rule_index` and `table_consumed_box_indices` both need -- the
    former picks the thickest MATCH, the latter cares only THAT something
    matched, ties and losers included (a box that ties or loses a width
    contest at a cell's border still drew that line, so it is still
    consumed, not a leftover)."""
    x0, top, x1, bottom = cell_bbox
    horizontal = side in ("top", "bottom")
    if (rule["dir"] == "h") != horizontal:
        return False
    target = {"top": top, "bottom": bottom, "start": x0, "end": x1}[side]
    rx0, rtop, rx1, rbottom = rule["bbox"]
    axis = (rtop + rbottom) / 2.0 if horizontal else (rx0 + rx1) / 2.0
    if abs(axis - target) > tol:
        return False
    if horizontal:
        return _covers(rx0, rx1, x0, x1)
    return _covers(rtop, rbottom, top, bottom)


def _best_rule_index(cell_bbox: list[float], rules: list[dict], side: str,
                     tol: float) -> int | None:
    """Index into `rules` of the thickest rule matching one cell side, or
    None. The shared search `_side_width` and `table_consumed_rule_indices`
    both need -- the former to report a width, the latter to report WHICH
    rule won, so a rule that answered some cell's border can be told apart
    from one that answered nothing (see `table_consumed_rule_indices`)."""
    best_index: int | None = None
    best_width: float | None = None
    for index, rule in enumerate(rules):
        if not _matches_side(cell_bbox, rule, side, tol):
            continue
        width = float(rule.get("width") or 0.0)
        if best_width is None or width > best_width:
            best_width = width
            best_index = index
    return best_index


def _side_width(cell_bbox: list[float], rules: list[dict], side: str,
                tol: float) -> float | None:
    index = _best_rule_index(cell_bbox, rules, side, tol)
    return None if index is None else float(rules[index].get("width") or 0.0)


def match_borders(cell_bbox: list[float], rules: list[dict],
                  tol: float = BORDER_TOL) -> dict:
    """Which of one cell's four sides the source actually draws.

    Returns ``{"top", "bottom", "start", "end"}``, each a stroke width or
    None. `start`/`end` rather than `left`/`right` because that is what
    OOXML calls them, and writing the logical names avoids a translation
    step at the emission edge.

    Every side is DERIVED from the source's vector data, never inferred
    from table structure. That is the whole point of this function -- see
    the design's §10 for the measured failure it exists to avoid.
    """
    return {side: _side_width(cell_bbox, rules, side, tol)
            for side in ("top", "bottom", "start", "end")}


def table_consumed_rule_indices(cell_bboxes: list[list[float]],
                                rules: list[dict],
                                tol: float = BORDER_TOL) -> set[int]:
    """Indices into `rules` that at least one table cell's border matched.

    `classify_decorations`'s docstring and spec §10 both promise it sees
    "rules that no table consumed", but the unfiltered `graphics["rules"]`
    was passed in regardless -- so a horizontal rule that WAS a cell's own
    top/bottom border also counted as an unmatched leftover. Measured on
    the reference document: "38 rule(s)
    ... not drawn" when all 38 were drawn, as the table's own 364 cell
    borders. Worse, a heading sitting close above a table's top rule could
    then have that same rule misread as its own underline -- a reachable
    double-draw. Callers pass the complement of this set to
    `classify_decorations`.
    """
    consumed: set[int] = set()
    for cell_bbox in cell_bboxes:
        for side in ("top", "bottom", "start", "end"):
            index = _best_rule_index(cell_bbox, rules, side, tol)
            if index is not None:
                consumed.add(index)
    return consumed


def table_consumed_box_indices(cell_bboxes: list[list[float]],
                               boxes: list[dict],
                               tol: float = BORDER_TOL) -> set[int]:
    """Indices into `boxes` whose derived edges (`box_edges`) satisfy at
    least one table cell's border -- i.e. the box IS one of the table's own
    drawn borders (a lattice drawn as stroked rects rather than lines), not
    a leftover decoration.

    Follow-up: `_emit_table` matches cells against `rules +
    box_edges(boxes)` combined, so a box supplying a cell's border is
    exactly as "consumed" as a plain rule is, and
    `classify_decorations` must not see it as an unmatched leftover either
    -- feeding it every box made a lattice-of-rects table report "N box(es)
    ... not drawn" for boxes that were every one of them drawn, as cell
    borders. Measured on `table_pdf` (this project's own stroked-rect
    lattice fixture): "0 rule(s) and 16 box(es) matched no block" for a
    table whose 16 cells were all correctly bordered.

    Unlike `table_consumed_rule_indices`, this checks every edge for a
    MATCH, not just the thickest per side: a box's edge that ties or loses
    a width contest against a plain rule at the same location still drew
    that line (redundantly), so it is still consumed, never a leftover.
    """
    consumed: set[int] = set()
    indexed_edges: list[tuple[int, dict]] = []
    for index, box in enumerate(boxes):
        for edge in box_edges([box]):
            indexed_edges.append((index, edge))
    for cell_bbox in cell_bboxes:
        for side in ("top", "bottom", "start", "end"):
            for box_index, edge in indexed_edges:
                if box_index in consumed:
                    continue
                if _matches_side(cell_bbox, edge, side, tol):
                    consumed.add(box_index)
    return consumed


# A rule further than this below a block's baseline belongs to something
# else on the page, not to that block.
UNDERLINE_MAX_GAP = 12.0

# How far ABOVE a block's bottom edge an underline may still sit. A
# block's bbox bottom is a text extent, so it carries descender space
# the glyphs may not use, and a rule drawn tight under the baseline can
# land marginally inside it: `tes2`'s masthead rule is 0.08pt above the
# bottom of "TRANSKRIP AKADEMIK". Requiring a non-negative gap dropped
# it, and the masthead rendered with no line at all. Small enough that
# a rule genuinely THROUGH a block's text still fails.
UNDERLINE_MAX_OVERLAP = 2.0

# An underline runs the width of the text column, near enough. A short rule
# at the same height is a table edge or a form field, not an underline.
SPAN_FRACTION = 0.8

# Two strokes separated by a gap in this band are one DOUBLE rule rather
# than two decorations competing for the same paragraph's bottom border.
# The reference transcript's letterhead is exactly this shape: two 0.57pt
# strokes 2.84pt apart across the full column.
#
# The band is bounded at BOTH ends, and the lower bound is the load-bearing
# one. Two strokes at the same y are not a double rule -- they are the same
# line drawn twice, which this codebase already handles by keeping the
# thicker and reporting the discard. Requiring a real gap keeps that case
# where it was. The upper bound stays well under UNDERLINE_MAX_GAP so a
# genuine second decoration further down still reads as its own rule.
DOUBLE_RULE_MIN_GAP = 1.0
DOUBLE_RULE_MAX_GAP = 4.0

# Points of slack when `_apply_decorations` asks whether an underline rule
# COVERS the block it sits under, i.e. whether the text can be trusted to
# fit inside a paragraph box narrowed to the rule's own extent.
#
# The rule is drawn as the paragraph's bottom border, and that border
# spans the paragraph's box. Narrowing the box to the rule is only safe
# when the text fits in it, and the render cannot know: the text is set
# in a substitute face whose widths are not the source's. What CAN be
# known is whether the source's own text fitted -- and `tes2`'s masthead
# is the case that fails it: "TRANSKRIP AKADEMIK" spans 192.71-416.75
# while its rule spans 195.59-416.69, 2.88pt SHORT on the left, and the
# substitute face there sets the same text 272pt wide over a 221pt rule.
# Indenting that paragraph to its rule wraps the heading onto a second
# line. `tes5`'s title, the case this exists for, sits at 245.4-349.9
# under a rule at exactly 245.4-349.9 (0.00pt short at either end) in a
# metric-compatible face, and comes out its own width.
#
# So the window is [0.00, 2.88): 0.5 admits every rule whose ends the
# ingest merely rounded differently from the text's, and refuses one
# genuinely shorter than its text.
UNDERLINE_COVER_TOL = 0.5

# Roles that can carry an underline. `table` is excluded deliberately: a
# table draws its borders from its own cell geometry, and the rules that
# belong to it are consumed before decorations are classified, so a rule
# still unclaimed at the table's edge is one the table did NOT want.
UNDERLINABLE_ROLES = ("heading", "body")


def _encloses(box_bbox: list[float], block_bbox: list[float]) -> bool:
    bx0, btop, bx1, bbottom = box_bbox
    x0, top, x1, bottom = block_bbox
    return bx0 <= x0 and btop <= top and bx1 >= x1 and bbottom >= bottom


def kv_box_for(block: dict, blocks: list[dict],
               boxes: list[dict]) -> tuple[int, dict] | None:
    """The stroked box drawn around key/value `block`, as ``(index,
    box)``, or None.

    A box qualifies only when `block` is the ONLY block it encloses --
    the rule `classify_decorations` already applies before drawing a box
    around a paragraph (a box around several blocks is a `box_group`,
    recorded and not drawn). "First stroked box enclosing the block" was
    the old test, and on `tes6` page 2 the only stroked box on the page
    is the page frame, 22.7..572.6 x 34.0..347.2, which encloses seven
    blocks; it became the 'Ditetapkan di / Tanggal' block's box and
    `_emit_kv_table` drew cell borders the source never had. The boxes
    that ARE a key/value block's own -- `tes` page 1's 'JUDUL SKRIPSI'
    and 'PREDIKAT' frames -- each enclose exactly that one block.
    """
    for index, box in enumerate(boxes):
        if not box.get("stroke") or not _encloses(box["bbox"], block["bbox"]):
            continue
        if all(other is block or other["id"] == block["id"]
               or not _encloses(box["bbox"], other["bbox"]) for other in blocks):
            return index, box
    return None


def classify_decorations(blocks: list[dict], rules: list[dict],
                         boxes: list[dict],
                         column: list[float] | None, *,
                         taken_rules: set[int] | None = None) -> tuple[dict, list[str]]:
    """Rules and boxes that no table consumed -> per-block decorations.

    Returns ``(decorations, warnings)``. `taken_rules`, when given, is
    filled with the indices into `rules` of every rule that was matched
    to a block -- drawn or discarded as a duplicate -- for a caller that
    classifies in two passes (the page's furniture first, then its
    body) and must hand the second pass only what the first left.
    `decorations` maps a block id to
    some of ``{"underline": width, "underline_bbox": [x0, top, x1,
    bottom], "box": width, "box_bbox": [x0, top, x1, bottom],
    "box_group": [ids]}``. `underline_bbox` is the rule's OWN geometry,
    kept for the same reason `box_bbox` is: a paragraph border spans the
    paragraph's box, and the rule the source drew usually does not -- see
    `_apply_decorations`.

    Deliberately conservative: anything that does not match one of the
    three shapes the design names is COUNTED and warned about rather than
    approximated onto the nearest block. A wrong rule drawn confidently is
    worse than a missing one the receipt told you about.
    """
    decorations: dict[str, dict] = {}
    used_rules: set[int] = set()
    used_boxes: set[int] = set()
    discarded_rules = 0
    discarded_boxes = 0
    box_group_count = 0

    # Where each block's recorded underline sits, so a second rule can be
    # told apart from a duplicate: close below means one double rule,
    # further down means a second decoration the paragraph cannot carry.
    underline_y: dict[str, float] = {}

    # NOT gated on `column`. Only the column-width test below needs one,
    # and a rule measured against the block ABOVE it needs none: `tes2`
    # page 1 has a single body block, so `text_column` correctly answers
    # None, and gating the whole pass on it meant no rule on that page
    # was ever considered -- its masthead rule was reported as "matched
    # no block" and the letterhead rendered with no line.
    span_min = (None if column is None
                else (column[1] - column[0]) * SPAN_FRACTION)
    for index, rule in enumerate(rules):
        if rule["dir"] != "h":
            continue
        rx0, rtop, rx1, _ = rule["bbox"]
        # The NEAREST block above the rule, not the first one in
        # document order. With `body` now underlinable there are many
        # more candidates than when only headings qualified, and two
        # blocks can easily both end within UNDERLINE_MAX_GAP of one
        # rule -- taking whichever came first in the list would then
        # hang the rule off the wrong paragraph.
        candidates = [b for b in blocks
                      if b.get("role") in UNDERLINABLE_ROLES
                      and -UNDERLINE_MAX_OVERLAP
                      <= rtop - b["bbox"][3] <= UNDERLINE_MAX_GAP]
        # Full column width, OR most of the width of the block it
        # sits under. A centred heading carries a rule its OWN
        # width, not the column's: `tes2`'s masthead is 224pt of
        # heading over a 221pt rule inside a 554pt column, so the
        # column test alone (443pt) discarded it and the masthead
        # rendered with no line at all. Containment is what keeps
        # the second test honest -- a rule of the right LENGTH drawn
        # off to one side is not this block's underline, it only
        # happens to be near it in y.
        #
        # The span is asked of every candidate, THEN the nearest is
        # taken: two blocks ending on one baseline are equally near,
        # and `tes12` page 2's two names each carry a rule their own
        # width -- asked of the first block alone, the second name's
        # rule was tested against the first name, failed, and drew
        # nothing.
        spans_column = span_min is not None and rx1 - rx0 >= span_min

        def spans_block(b) -> bool:
            bx0, _btop, bx1, _bbottom = b["bbox"]
            return (rx1 - rx0 >= (bx1 - bx0) * SPAN_FRACTION
                    and rx0 >= bx0 - UNDERLINE_MAX_GAP
                    and rx1 <= bx1 + UNDERLINE_MAX_GAP)

        candidates = [b for b in candidates if spans_column or spans_block(b)]
        if not candidates:
            continue
        block = min(candidates, key=lambda b: rtop - b["bbox"][3])
        block_id = block["id"]
        width = _rule_width(rule)
        if block_id in decorations and "underline" in decorations[block_id]:
            existing = decorations[block_id]["underline"]
            separation = abs(rtop - underline_y[block_id])
            if DOUBLE_RULE_MIN_GAP <= separation <= DOUBLE_RULE_MAX_GAP:
                # Two strokes this close are one double rule. Drawn,
                # so neither discarded nor left over -- the receipt
                # must stay silent about a rule that IS rendered. The
                # pair's outer span, stroke edge to stroke edge, is
                # what `_apply_decorations` sizes the border by.
                decorations[block_id]["underline_double"] = True
                decorations[block_id]["double_span"] = round(
                    separation + (existing + width) / 2.0, 3)
                if width > existing:
                    decorations[block_id]["underline"] = width
            else:
                # Genuinely separate decorations, and a paragraph has
                # only one bottom border: keep the thicker, and say so.
                if width > existing:
                    decorations[block_id]["underline"] = width
                    decorations[block_id]["underline_bbox"] = list(rule["bbox"])
                    underline_y[block_id] = rtop
                discarded_rules += 1
        else:
            decorations.setdefault(block_id, {})["underline"] = width
            decorations[block_id]["underline_bbox"] = list(rule["bbox"])
            underline_y[block_id] = rtop
        used_rules.add(index)

    # A second stroke of a double rule can sit further below the block
    # than UNDERLINE_MAX_GAP allows, and a thick upper stroke pushes the
    # lower one's TOP past DOUBLE_RULE_MAX_GAP even when the gap between
    # the two strokes is small: a letterhead's thick-and-thin pair
    # (2.3pt at y 96.6, 0.7pt at 102.5 under a block ending at 88 --
    # `custom-report-ai` a1d5fcd8) left the thin one "matched no block".
    # So a rule nobody took whose x-extent is a matched rule's, with a
    # small gap stroke edge to stroke edge, is that rule's other half.
    for index, rule in enumerate(rules):
        if index in used_rules or rule["dir"] != "h":
            continue
        rx0, rtop, rx1, rbottom = rule["bbox"]
        for block_id, deco in decorations.items():
            partner = deco.get("underline_bbox")
            if partner is None or deco.get("underline_double"):
                continue
            px0, ptop, px1, pbottom = partner
            if abs(px0 - rx0) > ALIGN_TOL or abs(px1 - rx1) > ALIGN_TOL:
                continue
            gap = rtop - pbottom if rtop >= pbottom else ptop - rbottom
            if not (0 <= gap <= DOUBLE_RULE_MAX_GAP):
                continue
            width = _rule_width(rule)
            deco["underline_double"] = True
            deco["double_span"] = round(max(rbottom, pbottom) - min(rtop, ptop), 3)
            deco["underline"] = max(deco["underline"], width)
            deco["underline_bbox"] = [min(px0, rx0), min(ptop, rtop), max(px1, rx1), max(pbottom, rbottom)]
            used_rules.add(index)
            break

    for index, box in enumerate(boxes):
        if not box.get("stroke"):
            continue
        inside = [b for b in blocks if _encloses(box["bbox"], b["bbox"])]
        if not inside:
            continue
        used_boxes.add(index)
        width = float(box.get("width") or 0.0)
        if len(inside) == 1:
            block_id = inside[0]["id"]
            # If this block already has a box, keep the thicker one
            if block_id in decorations and "box" in decorations[block_id]:
                existing = decorations[block_id]["box"]
                if width > existing:
                    decorations[block_id]["box"] = width
                    decorations[block_id]["box_bbox"] = list(box["bbox"])
                discarded_boxes += 1
            else:
                decorations.setdefault(block_id, {})["box"] = width
                # The box's OWN geometry, for `_emit_boxed_paragraph`: a
                # paragraph border spans the column, and a box rarely
                # does -- see that function for the measured shapes.
                decorations[block_id]["box_bbox"] = list(box["bbox"])
            continue
        group = [b["id"] for b in inside]
        box_group_count += 1
        for block in inside:
            decorations.setdefault(block["id"], {})["box_group"] = group

    if taken_rules is not None:
        taken_rules.update(used_rules)
    messages = []
    leftover_boxes = len([i for i in range(len(boxes)) if i not in used_boxes])
    leftover_rules = len([i for i in range(len(rules))
                          if i not in used_rules and rules[i]["dir"] == "h"])
    if (leftover_boxes or leftover_rules or discarded_boxes or discarded_rules
            or box_group_count):
        msg = (f"docx-layout: {leftover_rules} rule(s) and {leftover_boxes} "
               f"box(es) matched no block and were not drawn")
        if discarded_rules or discarded_boxes:
            msg += (f"; {discarded_rules} rule(s) and {discarded_boxes} "
                    f"box(es) discarded as duplicates")
        if box_group_count:
            # `used_boxes.add(index)` above runs
            # BEFORE this branch decides one-block-vs-many, so a box_group
            # box never reached `leftover_boxes` and this warning would
            # otherwise say nothing about it at all -- the plan's own
            # self-review claimed "the receipt warns"; it did not. Spec §10
            # wants a wrapping single-cell table for this shape; that is
            # deliberately NOT implemented (see `_apply_decorations`), so
            # the receipt must at least name what it dropped.
            msg += (f"; {box_group_count} box(es) enclose multiple blocks "
                    f"and were not drawn (wrapping table not implemented)")
        messages.append(msg)
    return decorations, messages


# Points of slack when asking whether a cell's edge lands on a column or row
# boundary. Boundaries are accumulated sums of measured widths, so the error
# grows across a wide table; 1.0pt absorbs that without being loose enough to
# swallow a real column (the narrowest on the reference table is 17.0pt).
SPAN_TOL = 1.0


def column_widths(cells: list[list[dict | None]]) -> list[float]:
    """Each column's true width: the NARROWEST cell in it.

    Minimum, not maximum. A cell spanning several columns is wider than any
    one of them by construction, so a maximum folds the span's width into a
    single column -- on the reference table that inflated the total from
    555.6pt to 881.6pt. Every real column has at least one unmerged cell
    whose width IS the column's width, and every other cell in it is at
    least that wide, so the minimum recovers the truth however many merges
    cross it.

    A column with no cell at all yields 0.0; the caller decides what that
    means.
    """
    n_cols = max((len(row) for row in cells), default=0)
    out = []
    for c in range(n_cols):
        widths = [row[c]["bbox"][2] - row[c]["bbox"][0]
                  for row in cells if c < len(row) and row[c] is not None]
        out.append(min(widths) if widths else 0.0)
    return out


def row_heights(cells: list[list[dict | None]]) -> list[float]:
    """Each row's true height: the SHORTEST cell in it, for the same reason
    `column_widths` takes the narrowest."""
    out = []
    for row in cells:
        heights = [cell["bbox"][3] - cell["bbox"][1]
                   for cell in row if cell is not None]
        out.append(min(heights) if heights else 0.0)
    return out


def row_rule_widths(cells: list[list[dict | None]],
                    rules: list[dict]) -> list[float]:
    """The stroke each row's own ruling takes, in points, row by row.

    A lattice cell's bbox runs from one ruling stroke to the next, so
    `row_heights` measures the pitch CENTRE to CENTRE -- and the stroke
    itself is inside that measurement, drawn half in this row and half in
    the one below. `w:trHeight` is not: a row occupies its declared height
    PLUS the rule between it and the next one, so a row asked for the full
    pitch renders one stroke taller than the source's, every row, all the
    way down.

    Measured on `tes6`, whose 49 body rows are pitched 10.49pt and ruled
    at 0.57pt: asked for 10.49 they render at 11.10, and re-rendering the
    same file with the stroke widened to 2.5pt moves them to 13.00 --
    trHeight plus the rule exactly, at four times the width. 0.61pt a row
    is 30pt by the table's foot, which is what put a third page under a
    two-page source.

    The widest of the row's own top and bottom, because adjacent cells'
    rules collapse into the one line that is actually drawn. Zero where
    the source rules nothing: an inferred body has no horizontal rules at
    all, and its rows keep the pitch they were given. The width is the
    one the border is WRITTEN at (`border_eighths`), not the measured
    stroke: a hairline the source draws at 0.1pt goes out at 0.25.
    """
    out = []
    for row in cells:
        widths = []
        for cell in row:
            if cell is None:
                continue
            sides = match_borders(cell["bbox"], rules)
            # `is not None`, not truth: a hairline the source draws at
            # width 0.0 is matched, written (at the 2-eighths floor) and
            # costs its row 0.25pt like any other -- `holdout01`.
            widths.extend(border_eighths(side) / 8.0
                          for side in (sides["top"], sides["bottom"])
                          if side is not None)
        out.append(max(widths) if widths else 0.0)
    return out


def _rule_width(rule: dict) -> float:
    """A rule's stroke width in points. The ingest reports a filled bar
    -- a rectangle the source painted rather than stroked -- with
    `width` 0 and its thickness in the bbox; a bar over 1pt tall is a
    thick rule (a letterhead's 2.3pt line), not a hairline, so its
    height is its width. Thinner ones keep the hairline the tables were
    calibrated on."""
    width = float(rule.get("width") or 0.0)
    height = float(rule["bbox"][3]) - float(rule["bbox"][1])
    if width == 0.0 and height > 1.0:
        return round(height, 2)
    return width


def border_eighths(width: float) -> int:
    """`w:sz` for a stroke `width` points wide: eighths of a point, and
    never under 2, the least Word draws. The one place the number is
    made, so what `row_rule_widths` gives a row back is what its border
    is written at -- `holdout01`'s 0.1pt rules are written at 0.25, and
    a row that gave back 0.1 rendered 0.15 tall, 26 rows to a page."""
    return max(2, round(width * 8))


def uniform_unruled_row_heights(
        cells: list[list[dict | None]]) -> list[float] | None:
    """Source row heights for a uniformly pitched, inferred body.

    In a column-ruled table the ingest splitter has no horizontal rules for
    the body.  Its classification bands deliberately lean down toward the
    next baseline so wrapped continuations stay with their logical row.
    Those bands are correct for assigning text, but they are not the visual
    row pitch: on ``tes3`` they measure 23.30pt for the first row and
    12.42pt for the last around a steady 23.81pt baseline pitch.

    When every body-row anchor agrees on one pitch, use that pitch for every
    body row.  A non-uniform source returns ``None`` and keeps the ordinary
    AT_LEAST path; uneven pitch can encode genuinely taller rows.
    """
    from statistics import median

    if len(cells) < 3:
        return None

    anchors: list[float] = []
    for row in cells[1:]:
        single_line_centres = []
        for cell in row:
            if cell is None:
                continue
            lines = cell.get("lines") or []
            if len(lines) == 1:
                single_line_centres.append(
                    (float(lines[0][1]) + float(lines[0][3])) / 2.0)
        if not single_line_centres:
            return None
        anchors.append(float(median(single_line_centres)))

    pitches = [b - a for a, b in zip(anchors, anchors[1:])]
    if not pitches or any(p <= 0 for p in pitches):
        return None
    pitch = float(median(pitches))
    tolerance = max(1.0, pitch * 0.05)
    if any(abs(p - pitch) > tolerance for p in pitches):
        return None

    # A row whose cell holds more lines than the pitch has room for is
    # as tall as those lines: example6's legend sets "AM : Angka Mutu"
    # over "M : Mutu" in the last row of a 9.5pt-pitched box, and the
    # row held EXACTLY at the pitch clipped the second line away. The
    # lines' own pitch, not the row's: a two-line course name inside a
    # 23.8pt row (`tes3`) still fits the row.
    heights = []
    for row in cells[1:]:
        needed = 0.0
        for cell in row:
            lines = (cell or {}).get("lines") or []
            if len(lines) < 2:
                continue
            tops = sorted(float(line[1]) for line in lines)
            within = (tops[-1] - tops[0]) / (len(tops) - 1)
            needed = max(needed, within * len(tops))
        heights.append(max(pitch, needed))
    return heights


def anchored_row_heights(cells: list[list[dict | None]],
                         measured: list[float]) -> list[float]:
    """`measured`, with each inferred body row of ONE-LINE cells that has
    an anchor and a next row with one set to the pitch between the two
    anchors instead of its classification band.

    `uniform_unruled_row_heights` answers only when EVERY pitch agrees;
    a transcript with sub-total rows never does, and on `holdout30` the
    band the splitter drew around a semester rule -- 11pt over an 8pt
    pitch, 5pt under it -- was asked for as the row's height, +3pt at
    every semester and a second page by the foot. A row's anchor is the
    median centre of its cells' lines that lie inside the row's own
    band (a merged semester label, one line over eight rows, is in some
    other row's), and the pitch between anchors is the row's height.
    Only a row whose cells are all one line: a row holding a two-line
    cell (`tes3` page 2, a course name beside one-line marks) is as
    tall as its band says, which is taller than the anchors' pitch. The
    header, the last row and a row with no anchor keep what was
    measured, and a pitch that is not positive is ignored.
    """
    from statistics import median

    def anchor(row):
        centres = []
        for cell in row or []:
            if cell is None:
                continue
            lines = cell.get("lines") or []
            if not lines:
                continue
            if len(lines) > 1:
                return None
            centre = (float(lines[0][1]) + float(lines[0][3])) / 2.0
            if cell["bbox"][1] <= centre <= cell["bbox"][3]:
                centres.append(centre)
        return float(median(centres)) if centres else None

    anchors = [anchor(row) for row in cells]
    out = list(measured)
    for index in range(1, min(len(cells), len(measured)) - 1):
        here, below = anchors[index], anchors[index + 1]
        if here is None or below is None:
            continue
        pitch = below - here
        if pitch > 0:
            out[index] = round(pitch, 2)
    return out


def table_row_heights(cells: list[list[dict | None]],
                      unruled: bool) -> tuple[list[float], bool]:
    """``(heights, inferred)``: the height each row is asked for, and
    whether the body rows came from a uniform baseline pitch.

    The selection `_emit_table` makes, and the HTML converter makes the
    same one by calling this: `row_heights` measured cell by cell, except
    that an inferred body (`unruled`) whose baselines agree on one pitch
    takes that pitch for every body row (`uniform_unruled_row_heights`),
    and one whose baselines do not is at least re-anchored row by row
    (`anchored_row_heights`). `inferred` is what tells the emitter to
    hold those rows EXACTLY and top-align them -- see `_emit_table`.
    """
    measured = row_heights(cells)
    if not unruled:
        return measured, False
    inferred = uniform_unruled_row_heights(cells)
    if inferred is not None:
        measured[1:] = inferred
        return measured, True
    return anchored_row_heights(cells, measured), False


def merge_regions(spans: list[list[tuple[int, int] | None]],
                  n_rows: int, n_cols: int
                  ) -> tuple[list[tuple[int, int, int, int]], bool]:
    """``(regions, collision)``: every genuine span of `spans` as
    ``(row, col, last_row, last_col)``, clipped to the grid, and whether
    two of them claim one grid position.

    `cell_spans`' own invariant is `covered ∩ holds_cell == ∅`; it does
    NOT forbid two DIFFERENT owners' covered sets from overlapping each
    other, and an emitter that merged such a pair would produce a
    non-rectangular region (see `_emit_table`, which found this on a
    hand-built 2x4 grid). On a collision the caller merges NOTHING for
    the table -- the same all-or-nothing rule an intruded span gets --
    and `regions` is returned empty so no caller can forget to.
    """
    regions: list[tuple[int, int, int, int]] = []
    claimed: set[tuple[int, int]] = set()
    collision = False
    for r in range(n_rows):
        for c in range(n_cols):
            span = spans[r][c] if c < len(spans[r]) else None
            if span is None or span == (1, 1):
                continue
            colspan, rowspan = span
            last_row = min(r + rowspan - 1, n_rows - 1)
            last_col = min(c + colspan - 1, n_cols - 1)
            regions.append((r, c, last_row, last_col))
            for rr in range(r, last_row + 1):
                for cc in range(c, last_col + 1):
                    if (rr, cc) in claimed:
                        collision = True
                    claimed.add((rr, cc))
    return ([], True) if collision else (regions, False)


def cell_spans(cells: list[list[dict | None]],
               tol: float = SPAN_TOL) -> tuple[list[list[tuple[int, int] | None]],
                                               list[str]]:
    """How many columns and rows each cell spans.

    Returns a grid parallel to `cells` -- `(colspan, rowspan)` wherever
    `cells` holds a record, `None` wherever it holds `None` -- plus any
    warnings.

    **The safety rule is one-directional.** Every position a span covers
    must be a `None` in `cells`; a `None` need not be covered by anything.
    Two independent signals say a cell spans: its own geometry, and
    pdfplumber reporting `None` for the positions it covers. Requiring
    geometry never to contradict `None` catches the destructive case -- a
    span swallowing a position that holds real content -- while tolerating
    the benign one.

    The benign one is not hypothetical. The reference document's 34x12 table
    holds 47 `None` positions against 41 covered ones; the six extra are its
    last row's right half, where the right-hand table ended while the left
    still had a course to show. A symmetric equality check would refuse to
    merge anything on every document of that shape.

    When the rule is violated, NOTHING in that table is merged and a warning
    names the count. A table that is merely un-merged looks untidy; a table
    that has silently eaten a row of grades is a wrong document that looks
    right.
    """
    n_rows = len(cells)
    n_cols = max((len(row) for row in cells), default=0)
    if not n_rows or not n_cols:
        return [], []

    origin_x = min((row[c]["bbox"][0] for row in cells
                    for c in range(len(row)) if row[c] is not None), default=0.0)
    origin_y = min((row[c]["bbox"][1] for row in cells
                    for c in range(len(row)) if row[c] is not None), default=0.0)
    widths = column_widths(cells)
    heights = row_heights(cells)
    x_bounds = [origin_x]
    for width in widths:
        x_bounds.append(x_bounds[-1] + width)
    y_bounds = [origin_y]
    for height in heights:
        y_bounds.append(y_bounds[-1] + height)

    def _plain() -> list[list[tuple[int, int] | None]]:
        return [[None if (c >= len(cells[r]) or cells[r][c] is None) else (1, 1)
                 for c in range(n_cols)] for r in range(n_rows)]

    spans = _plain()
    covered: set[tuple[int, int]] = set()
    holds_cell: set[tuple[int, int]] = set()
    for r in range(n_rows):
        for c in range(n_cols):
            record = cells[r][c] if c < len(cells[r]) else None
            if record is None:
                continue
            holds_cell.add((r, c))
            x0, top, x1, bottom = record["bbox"]
            # A column or row of zero measured extent (no cell anywhere
            # gave it a width/height) has a degenerate boundary interval
            # -- [x, x] -- which is trivially contained inside any nearby
            # cell's tolerance window. Excluding zero-extent intervals from
            # the count stops a neighbouring cell from appearing to span
            # into a column or row it never actually touches.
            colspan = max(1, sum(1 for i in range(n_cols)
                                 if widths[i] > 0
                                 and x_bounds[i] >= x0 - tol
                                 and x_bounds[i + 1] <= x1 + tol))
            rowspan = max(1, sum(1 for i in range(n_rows)
                                 if heights[i] > 0
                                 and y_bounds[i] >= top - tol
                                 and y_bounds[i + 1] <= bottom + tol))
            spans[r][c] = (colspan, rowspan)
            for dr in range(rowspan):
                for dc in range(colspan):
                    if dr or dc:
                        covered.add((r + dr, c + dc))

    intruded = covered & holds_cell
    if intruded:
        return _plain(), [
            f"docx-layout: table span detection would have merged over "
            f"{len(intruded)} cell(s) holding content; no cells merged"]
    return spans, []


def _emit_paragraph(document, block: dict, lines: list[dict],
                    column: list[float] | None, prev_block: dict | None,
                    *, page_center: float | None = None,
                    slack: float = 0.0,
                    paragraph_index: list | None = None,
                    margin_room: float = 0.0):
    """One block -> one real Word paragraph carrying inferred properties.

    `slack`: how much wider the Word column is than `column` -- see
    `native_column_widths` and `paragraph_indents`.

    `margin_room`: the page margin past the column's right edge, which a
    LEFT-aligned paragraph whose ink reaches that edge takes as a
    NEGATIVE right indent -- see `page_edge_right_indent`.

    A block the source left a gap inside becomes SEVERAL paragraphs --
    see `paragraph_line_groups`. The last one is returned, because the
    one thing a caller does with the return value is hang the block's
    decorations off it, and a block's underline is drawn under its
    bottom. Each part is measured over its own lines, the way
    `_render_ir_column` already measures the two halves of a block a
    key/value run splits: a part's alignment and indent come from the
    extent it really occupies, not from the whole block's.
    """
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    from .docx import _apply_font

    size = (block.get("font") or {}).get("size")
    # Two pieces of one printed row can arrive as two lines -- see
    # `side_by_side_rows`. Everything below measures the block by the
    # ROWS it occupies, not by its line records, because a row is what
    # the source actually set: `tes9`'s 'di' and 'Surabaya' are 5.02pt
    # apart vertically, which is no line pitch at all, and read as one
    # they are a single row 15.52pt tall.
    #
    # Every other document gets exactly one row per line, so the two are
    # the same list and nothing about them changes.
    rows = side_by_side_rows(lines, size)
    row_boxes = [{"bbox": _row_bbox(row)} for row in rows]
    groups = paragraph_line_groups(row_boxes, size,
                                   block.get("reference_pitch"))
    if len(groups) > 1:
        paragraph = None
        previous = prev_block
        cursor = 0
        for group in groups:
            part_lines = [line for row in rows[cursor:cursor + len(group)]
                          for line in row]
            cursor += len(group)
            # `reference_pitch` dropped from the parts: the split this
            # block needed has been made, and the page's pitch must not
            # then be second-guessed against a piece of it.
            part = _sub_block(block, part_lines)
            part.pop("reference_pitch", None)
            paragraph = _emit_paragraph(
                document, part, part_lines, column, previous,
                page_center=page_center, slack=slack,
                paragraph_index=paragraph_index,
            )
            previous = part
        return paragraph

    paragraph = document.add_paragraph()
    bboxes = [box["bbox"] for box in row_boxes]
    spacing = line_spacing_value(infer_spacing(bboxes, size), size)
    space_before = round(
        max(0.0, infer_gaps(prev_block, block) - exact_line_lead(spacing, bboxes)),
        2)
    if paragraph_index is not None:
        # The origin recorded is where the paragraph's BOX starts, which
        # is above its first line by its own `space_before` -- that is
        # what `wp:positionV relativeFrom="paragraph"` measures from, and
        # anchoring from the first line's top instead put `tes10`'s first
        # two checkboxes a further 10.31pt up the page.
        paragraph_index.append((
            list(block["bbox"]), paragraph,
            block["bbox"][1] - space_before))

    alignment = infer_alignment(bboxes, column, page_center=page_center,
                                axis=block.get("page_axis"))
    paragraph.alignment = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
        "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
    }[alignment]

    fmt = paragraph.paragraph_format
    fmt.line_spacing = spacing
    left, right, first = paragraph_indents(alignment, block["bbox"], bboxes,
                                           column, slack=slack)
    # A zero is left UNSET here, not written as `Pt(0)`. python-docx writes
    # a `w:ind` attribute for a literal zero exactly as it would a real
    # value, so a centred block -- which `paragraph_indents` always answers
    # (0.0, 0.0, 0.0) for -- must skip the assignment entirely to end up
    # with no `w:ind` element at all, not one whose every attribute is 0.
    if left:
        fmt.left_indent = Pt(left)
    if not right and column is not None:
        right = page_edge_right_indent(alignment, block["bbox"], column,
                                       margin_room)
    if right:
        fmt.right_indent = Pt(right)
    if first:
        fmt.first_line_indent = Pt(first)
    fmt.space_before = Pt(space_before)
    # Never space_after -- see infer_gaps. One owner per gap.
    fmt.space_after = Pt(0)

    # A wrapped value's continuation lines sit at the value column, not
    # at the block's left edge -- see `hanging_value_lines`.
    hanging = hanging_value_lines(alignment, block["bbox"], lines, column)
    hung: set[int] = set()
    if hanging is not None:
        tab_pt, hung = hanging
        fmt.tab_stops.add_tab_stop(Pt(tab_pt))

    if lines:
        index = 0
        for row_number, row in enumerate(rows):
            if row_number:
                paragraph.add_run().add_break()
            for position, line in enumerate(row):
                if position:
                    # A second piece of the same printed row. A tab stop
                    # at its own x puts it exactly where the source does,
                    # which spaces cannot: the gap is 15.5-32pt and the
                    # face that will set those spaces is a substitute
                    # whose width is not the source's. Same instrument,
                    # and the same measurement from the column's left
                    # edge, as `hanging_value_lines`.
                    stop = (None if column is None
                            else round(line["bbox"][0] - column[0], 2))
                    if stop is not None and stop > 0:
                        fmt.tab_stops.add_tab_stop(Pt(stop))
                        paragraph.add_run("\t")
                    else:
                        paragraph.add_run(" ")
                elif index in hung:
                    paragraph.add_run("\t")
                _emit_line_runs(paragraph, line)
                index += 1
        return paragraph

    # No line records: an OCR'd page, which this target does not target but
    # must not crash on. The block's own text and font are all there is.
    run = paragraph.add_run(block.get("text", ""))
    _apply_font(run, block.get("font"))
    return paragraph


def _set_cell_borders(cell, sides: dict, styles: dict | None = None) -> None:
    """Write `<w:tcBorders>` for the sides the source actually draws.

    python-docx exposes no border API, so the element is built directly --
    the same approach `docx._set_repeat_header` already takes for
    `w:tblHeader`. A side whose width is None is omitted entirely rather
    than written as `none`: absent means "the source drew nothing here",
    and letting Word's own default stand is the honest rendering.

    Width is in eighths of a point, which is what `w:sz` means.

    Children are written in `CT_TcBorders`' own schema order -- top, start,
    bottom, end -- never dict order: `match_borders`' dict happens to
    iterate top/bottom/start/end, which is valid Python but invalid OOXML
    (the schema puts `start` before `bottom`), and a lenient reader like
    Word hides that while LibreOffice and the Open XML SDK validator do
    not.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    drawn = {k: v for k, v in sides.items() if v is not None}
    if not drawn:
        return
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for side in ("top", "start", "bottom", "end"):
        if side not in drawn:
            continue
        width = drawn[side]
        element = OxmlElement(f"w:{side}")
        element.set(qn("w:val"), (styles or {}).get(side, "single"))
        element.set(qn("w:sz"), str(border_eighths(width)))
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), "auto")
        borders.append(element)
    tc_pr.append(borders)


def _zero_cell_margins(table) -> None:
    """Set every side of `tblCellMar` to zero.

    THE measured root cause of the grid converter's text loss: Word's
    `TableNormal` carries 108 dxa (5.4pt) of left and right cell margin,
    which took 40.1% of the usable width from the median cell on a real
    document and clipped text out of existence. Designed in here from the
    start rather than discovered again.

    Inserted ahead of `w:tblLook`, never blindly appended: by the time this
    runs, `document.add_table()` has already put `w:tblW`/`w:tblLook` into
    `tblPr` and `table.autofit = False` has added `w:tblLayout`, so a plain
    append lands `w:tblCellMar` last. `CT_TblPrBase`'s schema sequence is
    `... tblLayout, tblCellMar, tblLook ...`, so it must land before
    `tblLook` specifically. `insert_element_before` falls back to
    appending when no `w:tblLook` child exists yet.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tbl_pr = table._tbl.tblPr
    margins = OxmlElement("w:tblCellMar")
    for side in ("top", "start", "bottom", "end"):
        element = OxmlElement(f"w:{side}")
        element.set(qn("w:w"), "0")
        element.set(qn("w:type"), "dxa")
        margins.append(element)
    tbl_pr.insert_element_before(margins, "w:tblLook")


def _set_grid_widths(table, col_widths: list[float]) -> None:
    """Rewrite `<w:tblGrid>`'s `gridCol` widths from measured column widths.

    Grid-column default-width bug: `document.add_table(rows, cols)` writes a
    `tblGrid` of EQUAL default widths (roughly a 12th of the default table
    width each, ~46.3pt on this project's fixtures), and nothing before this
    function ever touched it -- only per-cell `tcW` was set. With
    `tblLayout` fixed (`table.autofit = False`), the grid wins over any
    per-cell width, so every column rendered at that uniform default
    regardless of the source: a 17pt `No` column came out 46.3pt, up to 9x
    off. `col_widths` must be the MIN non-None cell width per column index --
    a cell that spans several columns is wider than any one of them by
    construction, so the minimum is what recovers a real column's true width
    regardless of how many merges cross it; see `column_widths`.
    """
    from docx.oxml.ns import qn
    from docx.shared import Pt

    # Rounded as BOUNDARIES, not as widths. Rounding each width to its own
    # nearest twip lets the error accumulate: on the reference transcript
    # every one of `Huruf`, `Angka` and `Nilai x SKS` rounds up by 0.02pt,
    # so each half came out 277.85pt against a measured 277.80 and the
    # table totalled 555.70 against a 555.60pt text column. Being 0.10pt
    # too wide is not harmless -- Word cannot honour a grid wider than the
    # column it sits in, so it compresses, and it does not compress evenly:
    # the whole 0.10pt came out of the left half, which the user saw as the
    # left side going narrow while the right stayed correct.
    #
    # Accumulating the float positions first and rounding each boundary
    # once keeps every column within a twip of the source AND makes the
    # total exact, because the last boundary IS the measured total rather
    # than a sum of twelve independent roundings. It also makes the two
    # halves of a side-by-side table come out identical -- 5556 twips each
    # -- which is what the source draws and what the user asked for.
    #
    # Same class of error as the 555.6-vs-555.7 discrepancy recorded in
    # the cell-alignment spec: rounding order, not measurement.
    boundaries = [0.0]
    for width in col_widths:
        boundaries.append(boundaries[-1] + width)
    twips = [int(round(b * 20)) for b in boundaries]
    exact = [twips[i + 1] - twips[i] for i in range(len(col_widths))]

    grid_cols = table._tbl.tblGrid.gridCol_lst
    for col, width_twips in zip(grid_cols, exact):
        col.w = Pt(width_twips / 20.0)

    # And declare the table's OWN width to match the grid we just wrote.
    # `document.add_table()` leaves `<w:tblW w:type="auto" w:w="0"/>` --
    # "work the width out yourself" -- which contradicts an exact grid and
    # invites Word to recompute every column from content. The two hints
    # disagreeing is the defect; a table that knows its columns knows its
    # total.
    #
    # `dxa` (twentieths of a point) with the summed grid, so the declared
    # width is the grid's own sum rather than an independent measurement
    # that could drift from it.
    tbl_w = table._tbl.tblPr.find(qn("w:tblW"))
    if tbl_w is not None:
        tbl_w.set(qn("w:type"), "dxa")
        tbl_w.set(qn("w:w"), str(sum(int(col.w.twips) for col in grid_cols)))
    return exact


def align_cell_widths_to_grid(table, grid_twips: list[int]) -> None:
    """Give every `<w:tc>` a `tcW` equal to the grid columns it spans.

    Word does not take `tblGrid` as the last word. It reconciles the
    column boundaries every ROW declares, so one row disagreeing drags the
    whole table -- and on the reference transcript one did. The right half
    of its last row has no cells at all in the source (the left column
    carries one more course than the right), so the write loop's
    `if record is None: continue` never touched them and python-docx's own
    default `tcW` was left standing: the even split, 11112/12 = 926 twips
    each. Six cells declaring six equal columns, against a grid of
    340/3118/397/539/538/624, is what made the right half's columns come
    out unequal to the left's no matter how exact the grid was.

    Every `tcW` written from the bbox also carried the per-cell rounding
    the grid no longer does, so body rows totalled 11114 against the
    grid's 11112 -- a smaller disagreement in the same direction.

    Both are fixed by deriving every width from the grid itself rather
    than from a measurement taken again, and by sweeping ALL cells rather
    than the ones a record happens to exist for. Applied last, so nothing
    written earlier survives to contradict it.

    Walks `tr.tc_lst` directly rather than `_Row.cells`: the latter fans a
    spanned cell out once per grid position it covers, which would assign
    the same `tc` a width several times and count `gridSpan` wrongly.
    """
    from docx.oxml.ns import qn
    from docx.shared import Pt

    for row in table._tbl.tr_lst:
        index = 0
        for tc in row.tc_lst:
            tc_pr = tc.get_or_add_tcPr()
            span_el = tc_pr.find(qn("w:gridSpan"))
            span = int(span_el.get(qn("w:val"))) if span_el is not None else 1
            covered = grid_twips[index:index + span]
            if covered:
                tc.width = Pt(sum(covered) / 20.0)
            index += span


def _set_table_indent(table, indent_pt: float) -> None:
    """Write `<w:tblInd>` so the table starts `indent_pt` from the section's
    left margin, not flush with it.

    Without this a table renders at `section.left_margin` regardless of
    what its own grid was measured from -- final review finding M1. A
    key/value table's grid is measured from `left` (the source box's x0,
    or the block's own x0 when there is no box), and that `left` need not
    equal the page's left margin: the margin is a PAGE-wide minimum over
    every block and image on it, while `left` is specific to one block. On
    the reference document the two happen to differ by only 0.02pt for the
    boxed regions (coincidence, not construction), but the unboxed biodata
    table is measured from 53.86 while the page margin sits at 31.20 --
    without `tblInd` biodata renders 22.66pt left of the source, a
    regression against the paragraph it replaced (which carried its own
    `w:ind`). Two blocks that share a colon column but not a left edge
    (the branch's own fixture's "Semester" row against biodata) would
    likewise emit colons far apart despite agreeing on the grid.

    `indent_pt` is `left - section.left_margin` in points, clamped at
    zero: a negative value is not what "this table's own left edge sits
    inside the page margin" means, and Word does not treat a negative
    `tblInd` consistently, so zero (flush with the margin, the previous
    behaviour) is the honest fallback rather than a negative number that
    might pull the table further left than the margin itself.

    `CT_TblPrBase`'s schema sequence puts `tblInd` immediately after
    `tblCellSpacing` and before `tblBorders`, `shd`, `tblLayout`,
    `tblCellMar`, `tblLook`, `tblCaption`, `tblDescription` and
    `tblPrChange` -- see `docx/oxml/table.py`'s `CT_TblPr._tag_seq`. By the
    time this runs, `document.add_table()` has already added `tblW` and
    `tblLook`, `table.autofit = False` has added `tblLayout`, and (for a
    key/value table) `_zero_cell_margins` has added `tblCellMar` -- so a
    plain `append` would land `tblInd` last and ship an out-of-order
    child, exactly the class of defect this project has shipped twice
    before. `insert_element_before` (the same pattern `_zero_cell_margins`
    itself uses) is given the full list of possible successors in schema
    order, so it inserts immediately ahead of whichever of them actually
    exists.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    tbl_pr = table._tbl.tblPr
    ind = OxmlElement("w:tblInd")
    ind.set(qn("w:type"), "dxa")
    ind.set(qn("w:w"), str(Pt(max(0.0, indent_pt)).twips))
    tbl_pr.insert_element_before(
        ind, "w:tblBorders", "w:shd", "w:tblLayout", "w:tblCellMar",
        "w:tblLook", "w:tblCaption", "w:tblDescription", "w:tblPrChange")


# python-docx's own enums rather than hand-built `w:jc` / `w:vAlign`:
# this project has shipped OOXML children out of their schema-mandated
# order twice, and both times the library would have got it right.
_CELL_H_ALIGN = {"left": "LEFT", "center": "CENTER", "right": "RIGHT"}
_CELL_V_ALIGN = {"top": "TOP", "center": "CENTER", "bottom": "BOTTOM"}


def _emit_table_separator(document, gap_pt: float) -> None:
    """An empty paragraph between two tables, `gap_pt` tall.

    Not a workaround for a Word quirk -- a correctness requirement of the
    format. In OOXML, two `<w:tbl>` elements with no `<w:p>` between them
    are ONE table: Word fuses them on load and reconciles their separate
    `tblGrid`s into a single column structure. This converter emits up to
    four tables in a row on the reference document -- a 3-column biodata
    block, the 12-column transcript table, then two more 3-column blocks
    -- and every one of their grids was measured exactly right and then
    thrown away by that fusion. It is why the emitted XML could be
    verified column by column against the source's own ruling positions,
    to 0.00pt, while the rendered result still did not match: the file was
    correct, and Word merged it.

    The height is not arbitrary either. These regions are genuinely
    separated in the source -- 10.2pt between biodata and the transcript
    table, 11.3pt before each of the two boxed blocks -- and that
    separation was being dropped, because a table cannot carry
    `space_before` the way `_emit_paragraph` gives every ordinary
    paragraph. So the separator restores a real gap rather than inserting
    a synthetic one, and `infer_gaps` measures it the same way it does for
    paragraphs.

    Sized through the paragraph's own line height, with `space_before`
    and `space_after` zeroed. An empty paragraph is not free: it inherits
    Word's document default of 10pt after and 1.15x line spacing, which
    would add roughly 22pt of its own on top of the gap it is meant to
    express -- the same default that made the key/value rows too tall.
    """
    from docx.shared import Pt

    paragraph = document.add_paragraph()
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    # `exactly` rather than a multiple: there is no text to scale from,
    # and a zero gap must still leave a paragraph Word can see.
    fmt.line_spacing = Pt(max(1.0, gap_pt))
    run = paragraph.add_run()
    run.font.size = Pt(1)
    return paragraph


def _add_table(container, rows: int, cols: int, **kwargs):
    """`container.add_table(...)`, with a break-sized paragraph first when
    a table stands last in the container.

    In OOXML two `w:tbl` elements with nothing between them are ONE
    table (`_emit_table_separator`), and every emitter that writes a
    gap ahead of its table writes it only when the gap is positive --
    `holdout03`'s '7. Peserta | orang' row followed its key/value table
    at a gap of 0, LibreOffice fused the two into one five-column
    table, the value cells fell back to the document default face and
    size and every row doubled. The one place a table is opened, so the
    rule cannot be missed again; the paragraph costs 1pt (`_size_as_break`).
    """
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    element = getattr(container, "_tc", None)
    if element is None:
        element = getattr(container, "_element", None)
        if element is not None and element.tag == qn("w:document"):
            element = element.body
    if element is not None:
        children = [child for child in element
                    if child.tag in (qn("w:p"), qn("w:tbl"))]
        if children and children[-1].tag == qn("w:tbl"):
            _size_as_break(container.add_paragraph())
    return container.add_table(rows=rows, cols=cols, **kwargs)


def _size_as_break(paragraph) -> None:
    """Make an empty paragraph as small as Word allows: exact 1pt line,
    no space before or after. `exactly`, as for a separator: there is
    no text to scale from, and the paragraph must still be one Word can
    see. The sizing of a section break's paragraph (`_add_section`) and
    of an empty header/footer definition (`_emit_page_furniture`), which
    both hold nothing and must cost nothing."""
    from docx.shared import Pt

    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    fmt.line_spacing = Pt(1)


def _add_section(document, start_type):
    """`document.add_section`, with the break's own paragraph sized.

    A section break is carried by a paragraph:
    `<w:p><w:pPr><w:sectPr/></w:pPr></w:p>`, which `python-docx` appends
    for us. It holds no content and marks a boundary -- but Word lays it
    out like any other paragraph, and it arrives with no spacing of its
    own, so it takes the document default: 11pt of text at 1.15 lines
    plus 10pt after, ~22pt of blank paper per break that nothing in the
    source asked for. That is the same default `_emit_table_separator`
    exists to keep out, and it is sized the same way here.

    `tes9` is the document that shows it. Its page carries three
    continuous breaks, and its content reaches 594.29 of a 595.30pt
    page -- `bottom_margin` hands the remaining 1.01pt to the margin, so
    the text area is EXACTLY as tall as the source's content and the
    flow has nothing to spend. The breaks' unasked-for height was most
    of a 5.69pt drift down the page, and the last block -- the 1pt
    'Powered by TCPDF' line the generator prints in the bottom corner --
    was pushed onto a second page that looked, at 1pt, entirely blank.
    """
    from docx.oxml.ns import qn
    from docx.shared import Pt
    from docx.text.paragraph import Paragraph

    section = document.add_section(start_type)
    # The break's paragraph is the last `w:p` in the body: `add_p`
    # inserts before the sentinel `w:sectPr`, which stays body's last
    # child. Guarded rather than assumed -- if a future `python-docx`
    # carries the break differently, the section is still correct and
    # only the spacing is missed.
    paragraphs = document.element.body.findall(qn("w:p"))
    if paragraphs:
        last = paragraphs[-1]
        pPr = last.find(qn("w:pPr"))
        if pPr is not None and pPr.find(qn("w:sectPr")) is not None:
            _size_as_break(Paragraph(last, document))
    return section


def _emit_table(document, pack, block: dict, rules: list[dict]) -> None:
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_ROW_HEIGHT_RULE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt
    from docx.table import _Cell

    from .docx import _apply_font

    table_id = block.get("table_id")
    cells = pack.table_cells(table_id) if table_id else None
    rows = pack.table_rows(table_id) if table_id else []
    if not cells or not rows:
        # No per-cell geometry (a stream table, or a hand-built docpack).
        # Emitting nothing would silently drop content, so fall back to the
        # block's own stub text as an ordinary paragraph.
        paragraph = document.add_paragraph()
        _apply_font(paragraph.add_run(block.get("text", "")), block.get("font"))
        return

    n_rows = min(len(cells), len(rows))
    n_cols = max(len(r) for r in cells[:n_rows])
    table = _add_table(document, rows=n_rows, cols=n_cols)
    table.autofit = False
    _zero_cell_margins(table)

    # `tblGrid` is rewritten from the same per-cell bboxes `tcW` is about to
    # use below, BEFORE any cell is touched -- see `_set_grid_widths`'s
    # docstring for why the grid, not the per-cell width, is what Word
    # actually lays out to under a fixed layout.
    #
    # Same derivation `cell_spans` uses -- shared rather than written twice,
    # since a drift between them would put the grid and the spans on
    # different column boundaries.
    col_widths = column_widths(cells[:n_rows])
    grid_twips = _set_grid_widths(table, col_widths)

    spans, span_warnings = cell_spans(cells[:n_rows])
    for message in span_warnings:
        # `message` already carries `cell_spans`' own "docx-layout: "
        # prefix -- interpolating it again would double it into
        # "docx-layout: table 'x': docx-layout: ...". Strip the
        # known prefix before attaching the table identity, so the table
        # name is added exactly once and the composed message reads once,
        # not twice.
        detail = message.removeprefix("docx-layout: ")
        warnings.warn(f"docx-layout: table {table_id!r}: {detail}",
                      stacklevel=2)

    # `row_heights` has always measured these and nothing ever used the
    # answer, so a row's height came from its own content alone. On a
    # ruled table whose source rows are all one height, that renders
    # ragged: a row whose code fits one line comes out half the height
    # of the row above it, whose code wrapped to two (`tes2` rows
    # 4/7/9/11 against their neighbours).
    #
    # Ordinary ruled rows use `AT_LEAST`, never `EXACTLY`: a floor lifts a
    # short row to the source's own height without capping a tall one, and
    # capping is what silently clips overflow -- the failure
    # `test_row_heights_are_not_forced_exact` pins. The narrow exception is
    # a body reconstructed from text baselines whose pitch is uniform. Its
    # synthetic first/last bboxes are classification bands, not physical
    # row heights, so those body rows use the measured pitch exactly; a
    # non-uniform inferred table stays on the ordinary safe path.
    table_entry_fn = getattr(pack, "table_entry", None)
    table_entry = (table_entry_fn(table_id)
                   if table_id and table_entry_fn is not None else None)
    measured_heights, inferred = table_row_heights(
        cells[:n_rows], bool(table_entry and table_entry.get("unruled_rows")))
    inferred_heights = measured_heights[1:] if inferred else None
    # The rule between two rows is drawn OUTSIDE the height they declare --
    # see `row_rule_widths`, which measures what it costs.
    strokes = row_rule_widths(cells[:n_rows], rules)

    for index, (row, height) in enumerate(
            zip(table.rows, measured_heights)):
        if height > 0:
            row.height = Pt(max(1.0, height - strokes[index]))
            row.height_rule = (
                WD_ROW_HEIGHT_RULE.EXACTLY
                if inferred_heights is not None and index > 0
                else WD_ROW_HEIGHT_RULE.AT_LEAST)

    # Two spans claiming the same grid position: `cell_spans`' own
    # invariant is `covered ∩ holds_cell == ∅` -- it does NOT forbid two
    # DIFFERENT owners' covered sets from overlapping EACH OTHER. When two
    # derived spans claim the same grid position, `cell.merge()` resolves
    # the target through `_tc_above` and computes a larger, non-rectangular
    # region than either span intended: a real cell gets swallowed, two
    # cells' text gets concatenated with no separator, and a third cell's
    # `tc` is detached from the tree by one merge before a LATER merge (or
    # the write loop) ever touches it -- so its content silently vanishes.
    # Demonstrated on a hand-built 2x4 grid where `cell_spans` itself
    # reports no warning at all (see
    # `test_two_spans_claiming_the_same_position_merge_nothing_and_warn`).
    #
    # Same all-or-nothing fallback spec §5 already mandates for an intruded
    # span: on a collision, warn (naming the table) and merge NOTHING for
    # this table -- not "skip the offending span". Precedent for the SHAPE
    # of this check: `docx_exact.py:352-369`'s "grid cell claimed by more
    # than one region" guard. That one raises `AssertionError` because a
    # region-gathering collision there is an internal programming
    # invariant with no user-facing repair. Here the trigger is DERIVED
    # geometry off a real, if pathological, source table, and spec §5's
    # own answer for exactly this shape of problem is "warn and don't
    # merge" -- so this follows the warn-and-fall-back path, not the raise.
    #
    # Collect every genuine span (colspan/rowspan > 1) first, and detect
    # whether two of them claim the same grid position, before merging
    # anything.
    real_spans, collision = merge_regions(spans, n_rows, n_cols)
    if collision:
        warnings.warn(
            f"docx-layout: table {table_id!r}: two derived spans claim the "
            f"same grid position; no cells merged", stacklevel=2)
        real_spans = []

    # Merge BEFORE writing anything into a cell. `cell.merge()` combines two
    # cells into one, so borders or text written first would be lost.
    #
    # No `merged` dict here -- `rows_list[r].cells[c]` alone already
    # returns the merged `_Cell` for the owning position --
    # `_Row.cells` recomputes from the row's live `<w:tr>` element on every
    # access rather than caching a list captured at `list(table.rows)` time,
    # so it reads the CURRENT XML, post-merge, correctly (confirmed by
    # reading `_Row.cells`'s source and cross-checked against
    # `docx_exact.py`, which relies on the same fact across repeated merges
    # in one table). The dict's only observable effect was on the collision
    # path above -- where it turned visible corruption (a swallowed cell's
    # text landing, concatenated, on the wrong cell) into silent data loss
    # (a detached `tc` receiving text nobody would ever see) -- and that
    # path is now caught before any merge happens at all, so the dict has
    # no job left to do.
    rows_list = list(table.rows)
    for r, c, last_row, last_col in real_spans:
        rows_list[r].cells[c].merge(rows_list[last_row].cells[last_col])

    # Every written cell's own border sides, kept by grid position so the
    # continuation-cell loop below can reuse a rowspan owner's sides rather
    # than re-deriving `match_borders` for the same bbox a second time.
    border_by_position: dict[tuple[int, int], dict] = {}
    for r in range(n_rows):
        # An empty cell (no words at all, so `_font_of` reported no font
        # -- e.g. `tes5`'s blank 'Subject' column) has nothing of its own
        # to measure `size`/`lines` from below, and used to fall through
        # to Word's own document default: `w:lineRule="auto"` at 1.15x
        # whatever `docDefaults` names (Cambria/NotoSerif on this
        # renderer, not the table's own Calibri 7pt). Under `AT_LEAST`
        # that ONE paragraph then set the height of the WHOLE row, on
        # every row that had one -- 44 rows x ~1.9pt was a page's worth
        # on `tes5`'s transcript table, and the stray face is exactly
        # why `pdffonts` listed a `NotoSerif-Regular` nothing else in the
        # table used. Found here, from the row's own cell records (not
        # yet-written paragraphs, so it does not matter which column the
        # blank one is), and reused as-is below by every empty cell in
        # the row -- the same values a filled neighbour computes for
        # itself, not a second rule invented for the blank case.
        row_reference = next(
            (cells[r][rc] for rc in range(min(n_cols, len(cells[r])))
             if cells[r][rc] and cells[r][rc].get("font")), None)
        for c in range(n_cols):
            record = cells[r][c] if c < len(cells[r]) else None
            if record is None:
                continue
            cell = rows_list[r].cells[c]
            # `cell.width` stays meaningful even on a merged cell: for a
            # column span, `record["bbox"]` is the merged cell's own full
            # (already-widened) bbox -- the correct `tcW` for a span is the
            # SUM of the grid columns it covers, which is exactly what that
            # bbox width already is; for a row-only span the bbox width is
            # just that one column's width, unaffected by how many rows it
            # covers. Either way this is the same value a plain cell would
            # get, so no distortion, no special-casing needed -- and moot
            # in practice besides, since `_set_grid_widths` already fixed
            # the layout via `tblGrid` under `table.autofit = False`.
            cell.width = Pt(record["bbox"][2] - record["bbox"][0])
            sides = match_borders(record["bbox"], rules)
            border_by_position[(r, c)] = sides
            _set_cell_borders(cell, sides)
            text = rows[r][c] if c < len(rows[r]) else ""
            # The CSV writes one space per gap however wide the source
            # drew it, so a cell laid out by whitespace -- a full-width
            # summary row, a label/colon column -- arrives with its
            # columns collapsed. The cell's own line records carry the
            # word extents that say otherwise; `cell_text_from_lines`
            # keeps `text` whenever the two readings disagree about the
            # words, so this can only ever change a cell's spacing.
            # Absent on a docpack ingested before the field existed,
            # which is then simply the old behaviour.
            #
            # And the same records carry each run's own font: a header
            # cell of `tes5` sets 'Kode Matakuliah' bold over 'Code'
            # italic, and one run in the cell's one recorded font made
            # both bold. One run per piece, each in its own font; a
            # piece with no font of its own takes the cell's.
            pieces = cell_pieces_from_lines(
                text, record["bbox"], record.get("line_records") or [])
            if pieces is not None:
                text = " ".join("".join(piece for piece, _font in line)
                                for line in pieces)
            # Whether the source's own line breaks are kept as breaks:
            # they are when every line, measured in the face Word will
            # substitute, fits the cell -- see `cell_breaks_fit`.
            hard_breaks = pieces is not None and len(pieces) > 1 and \
                cell_breaks_fit(pieces, record)
            # A blank cell (`record.get("font")` is None -- there were no
            # words to measure a face or size from) borrows the row's
            # reference instead of leaving the run/paragraph unset: see
            # the note on `row_reference` above.
            font_source = record if (text.strip() or not row_reference) \
                else row_reference
            paragraph = cell.paragraphs[0]
            # A one-line cell whose text is wider than the cell in the
            # substitute face is shrunk to fit rather than wrapped: Word
            # cannot be told not to wrap a cell, and example3's bold
            # "147.00" fills its 19.85pt column to the last hundredth in
            # Helvetica-Bold and wraps to "147.0" / "0" in Liberation
            # Sans Bold. The same answer the PHP generators give
            # (`codegen.fit.fitted_size`), with the same floor.
            shrink = cell_shrink(pieces, text, record, font_source.get("font"))
            if shrink < 1.0:
                pieces = _scaled_pieces(pieces, shrink) if pieces is not None else None
                font_source = {**font_source,
                               "font": _scaled_font(font_source.get("font"), shrink)}
            if pieces is None:
                _apply_font(paragraph.add_run(text), font_source.get("font"))
            else:
                # Lines are joined by the CSV's one space, not a line
                # break, deliberately: a break where the source's line
                # ended re-wraps any cell whose substitute face is wider
                # than the source's (`tes3` page 1's 'KEPERAWATAN
                # PALIATIF' went from two lines to three), so the wrap
                # is left to Word as it always was. The cost is a short
                # bilingual header -- `tes5`'s 'Bobot' over 'Point' --
                # that fits its 45pt cell on one line.
                # ...unless every line fits the cell in the substitute
                # face too: then the break was the source's choice, not
                # its width's, and joining "Kode" to "Code" -- which fit
                # one line of their 62pt column -- printed a two-line
                # bilingual header as one line, on every table of the
                # gelombang2 corpus. A cell of four "label : value"
                # lines (example3's summary block) became one paragraph
                # wrapped wherever Word chose. With the breaks kept,
                # each line also keeps the indent the source gave it
                # (`cell_line_indents`): the continuation of a wrapped
                # value stands under the value, not the label.
                # A hard-broken cell is set left with each line at its
                # own indent unless its lines are all centred: example1's
                # judul band mixes a right-set label ("ILMIAH :") with
                # left-set title lines, and `cell_alignment`'s one answer
                # for the cell -- right -- put "JUDUL" 432pt over.
                forced_left = hard_breaks and not cell_lines_share_centre(record)
                indents = cell_line_indents(pieces, record, force=forced_left) \
                    if hard_breaks else [""] * len(pieces)
                # The blank lines the source left between its lines --
                # a course panel's groups (gelombang3's example5), the
                # 300pt of empty cell over a signature -- are breaks
                # too, or every line after a gap stands a line too high.
                blanks = cell_blank_lines(pieces, record) \
                    if hard_breaks else [0] * len(pieces)
                for line_index, line_pieces in enumerate(pieces):
                    if hard_breaks and line_index:
                        paragraph.add_run().add_break()
                    for _blank in range(blanks[line_index]):
                        paragraph.add_run().add_break()
                    for piece_index, (piece, piece_font) in enumerate(
                            line_pieces):
                        joiner = ""
                        if not piece_index:
                            joiner = indents[line_index] if hard_breaks \
                                else (" " if line_index else "")
                        _apply_font(paragraph.add_run(joiner + piece),
                                    piece_font or font_source.get("font"))
            fmt = paragraph.paragraph_format
            fmt.space_before = Pt(0)
            fmt.space_after = Pt(0)
            lines = record.get("lines") or []
            size = (record.get("font") or {}).get("size")
            # Left unset before this fix, which meant every cell in every
            # ordinary data table (unlike _emit_paragraph and
            # _emit_kv_table, which both already measured this) rendered
            # at Word's own document-default line spacing --
            # `w:lineRule="auto"` at 1.15x the FONT's own natural
            # single-line metric, not the source's measured pitch at all.
            # That is taller than either of the other two paths' pre-fix
            # bugs, and on `tes2` was enough to spill this table's last
            # two rows onto an otherwise-empty extra page. Same fix, same
            # reasoning as `line_spacing_value`'s docstring.
            spacing_lines = lines if font_source is record else \
                (font_source.get("lines") or [])
            spacing_size = size if font_source is record else \
                (font_source.get("font") or {}).get("size")
            fmt.line_spacing = line_spacing_value(
                infer_spacing(spacing_lines, spacing_size), spacing_size)
            if hard_breaks:
                # Kept lines must fit their cell: gelombang3's example1
                # sets a course name over its italic translation at a
                # 12pt pitch inside a 23pt row, and two exact 12pt lines
                # are 24 -- Word grew every row by the difference and
                # the table ran 16pt long by its foot. The pitch is
                # capped at the CELL's share per line -- the cell's own
                # extent, not the row it starts in, because a cell that
                # spans rows (example5's 35-line course panel over a
                # 12pt first row) is as tall as its span.
                extent = float(record["bbox"][3]) - float(record["bbox"][1])
                room = (extent - (strokes[r] if r < len(strokes) else 0.0)) \
                    / max(1, len(pieces) + sum(blanks))
                current = fmt.line_spacing
                if hasattr(current, "pt") and current.pt > room > 0:
                    fmt.line_spacing = Pt(round(room, 2))
            h_align = cell_alignment(lines, record["bbox"])
            if hard_breaks and h_align != "left" and \
                    (cell_lines_share_left(record) or forced_left):
                # A cell whose lines are kept as lines is aligned by the
                # edge most of them share, not by the one measurement a
                # multi-line cell gets: example3's summary block sets
                # four lines flush left and one continuation under the
                # value column, and `cell_alignment` called that centred.
                h_align = "left"
            paragraph.alignment = getattr(
                WD_ALIGN_PARAGRAPH, _CELL_H_ALIGN[h_align])
            # `_zero_cell_margins` took Word's own 5.4pt cell margin off
            # every table, so a left-aligned cell's text sat flush on its
            # rule -- on holdout19 the course names touched the column
            # line where the source insets them 5.5pt. The inset is the
            # source's own: the ink's distance from the cell edge it is
            # aligned to, on the paragraph's indent, the same instrument
            # `_emit_kv_table` already uses for its labels. Centred text
            # needs none. Clamped so the widest line keeps `FIT_MARGIN_PT`
            # of the cell, because an indent is paid for in width and a
            # substitute face is rarely narrower than the source's.
            left_inset, right_inset = _cell_insets(lines, record["bbox"],
                                                   h_align)
            if left_inset:
                fmt.left_indent = Pt(left_inset)
            if right_inset:
                fmt.right_indent = Pt(right_inset)
            cell.vertical_alignment = getattr(
                WD_ALIGN_VERTICAL,
                _CELL_V_ALIGN[cell_vertical(lines, record["bbox"], size)])
            if hard_breaks and blanks and blanks[0]:
                # Leading blank lines put the first line where the
                # source set it, measured from the cell's TOP.
                cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            if inferred_heights is not None and r > 0:
                # The splitter's first/last classification bands are
                # intentionally asymmetric, so deriving alignment from
                # those synthetic boxes makes the final baseline jump even
                # when every source baseline has one steady pitch. These
                # rows share the same top-anchored baseline pattern.
                cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP

    # A vertically merged region's continuation cells need their own
    # `tcBorders` and their own width -- their position in `cells` is
    # `None`, so the write loop above's `if record is None: continue` never
    # reaches them, and python-docx's own default `tcW` (~46.3pt) is left
    # standing on all of them, contradicting the real `tblGrid` columns
    # (340-3118 dxa on the reference document) it sits inside. Inert under
    # `<w:tblLayout w:type="fixed"/>`, but wrong -- the same stale-default
    # problem `_set_grid_widths` exists to eliminate for ordinary cells,
    # now reappearing on merged ones.
    #
    # Word resolves a vertically merged region's rules per edge, not only
    # from the `vMerge="restart"` owner: the BOTTOM rule comes from the
    # LAST `<w:tc>` in the chain, confirmed on the reference document
    # (before this existed: 32 continuation `tc`s, 0 with any `tcBorders`,
    # every merged region rendering with no bottom rule at all). Whether
    # the START/END rules are read the same way -- per row segment, from
    # each row's own `tc` -- was not settled against a real renderer (no
    # local Word/LibreOffice available), so both readings are made correct
    # at once: every continuation row gets the owner's `start` and `end`,
    # and only the LAST row also gets the owner's `bottom`. Under the
    # per-edge reading the vertical rules are then present where each row
    # actually looks for them; under the restart-cell reading these are
    # the SAME values the owner already carries on its own `tc`, so they
    # are inert there. Never `top` on a continuation -- that would draw a
    # rule through the middle of a merged entry, under either reading.
    #
    # `rows_list[last_row].cells[c]` (or any other continuation row's)
    # will NOT reach the continuation `tc` -- `_Row.cells` recurses through
    # `tc._tc_above` for a `vMerge="continue"` position and yields the
    # OWNING `_Cell` instead (the same live-property behaviour this module
    # relies on elsewhere, working against us here). Reached directly
    # through each row's own XML instead: `tc_at_grid_offset` walks
    # `tr.tc_lst` by grid position, exactly like `CT_Tc.merge()`'s own
    # internals do (`docx/oxml/table.py`, `CT_Tc.merge`), so it returns the
    # continuation `tc` itself, confirmed by inspection to carry
    # `<w:vMerge/>` (bare, "continue"), never `<w:vMerge w:val="restart"/>`.
    #
    # Reusing `_set_cell_borders` (never a hand-built element -- this
    # project has shipped out-of-order OOXML children twice) keeps
    # `CT_TcBorders`' schema order intact; wrapping the raw `tc` in a fresh
    # `_Cell` is enough for that helper and for `.width`, since both only
    # ever touch `cell._tc`. Exactly one call per continuation `tc` --
    # never call `_set_cell_borders` on the same `tc` twice, or it grows a
    # second `<w:tcBorders>` element.
    #
    # The horizontal case needs none of this: a `gridSpan` merge is a
    # single `tc`, so its own border and width already land correctly in
    # the write loop above.
    for r, c, last_row, last_col in real_spans:
        if last_row == r:
            continue  # colspan-only span: no continuation rows to fix up
        sides = border_by_position[(r, c)]
        owner_bbox = cells[r][c]["bbox"]
        owner_width = Pt(owner_bbox[2] - owner_bbox[0])
        for cont_row in range(r + 1, last_row + 1):
            cont_tc = rows_list[cont_row]._tr.tc_at_grid_offset(c)
            cont_cell = _Cell(cont_tc, table)
            cont_cell.width = owner_width
            cont_sides = {"start": sides["start"], "end": sides["end"]}
            if cont_row == last_row:
                cont_sides["bottom"] = sides["bottom"]
            _set_cell_borders(cont_cell, cont_sides)

    # Last write in this function, deliberately: every `tcW` above was
    # measured independently and some rows disagreed with the grid, which
    # Word resolves by reconciling boundaries across rows rather than by
    # trusting `tblGrid`. See `align_cell_widths_to_grid`.
    align_cell_widths_to_grid(table, grid_twips)


def _kv_rows(lines: list[dict],
             tol: float = KV_COLON_TOL) -> list[tuple[dict, list[tuple[str, dict]]]]:
    """`lines` grouped into ``(key_line, [(cell, continuation line)])``
    rows, `cell` being ``"label"`` or ``"value"``.

    A continuation carries no colon and belongs to the key line above it,
    so a wrapped value ends up in one cell with its own first line rather
    than in a row of its own. Any continuation before the first key line
    is dropped: `kv_run_of` starts every run ON a key line, so reaching it
    means the two disagree, and emitting the orphan as a headless row
    would be worse than omitting it.

    Which cell: a continuation that starts where its key line starts
    (within `tol`) is a second line of the LABEL cell -- a bilingual
    row's translation, which `_emit_kv_table` deals across the label and
    value cells at the value x. Any other continuation is a wrapped value
    and belongs whole to the value cell; `kv_run_of` admits nothing
    else, so there is no third case to name.
    """
    rows: list[tuple[dict, list[tuple[str, dict]]]] = []
    for line in lines:
        if line_colon_x(line) is not None:
            rows.append((line, []))
        elif rows:
            key_x = rows[-1][0]["bbox"][0]
            cell = "label" if abs(line["bbox"][0] - key_x) <= tol else "value"
            rows[-1][1].append((cell, line))
    return rows


def _emit_kv_table(document, block: dict, lines: list[dict], colon_x: float,
                   box: dict | None, column_origin_pt: float,
                   column_right_pt: float | None = None,
                   confined: bool = False, overhang: float = 0.0) -> None:
    """One key/value block -> one three-column table.

    No `prev_block` parameter, deliberately. `_emit_paragraph` takes one to
    feed `infer_gaps` into `space_before`, but a table has no
    `paragraph_format` to put that on, and `_emit_table` takes none either
    for the same reason. The gap above a key/value table is therefore
    Word's own table spacing, which is what the existing table path
    already accepts.

    Three columns, not two with the colon glued to the label: the user
    asked for space between label, colon and value, and for the colons of
    two separate blocks to line up. Giving the colon its own column makes
    both fall out of the grid instead of being computed.

    The table's left edge is the source BOX's x0 when there is one, not the
    label text's x0. `_zero_cell_margins` zeroes `tblCellMar` on every
    table this converter emits, so a table started at the text edge would
    put the labels flush against a border the source draws 2.84pt to their
    left. The inset rides on the label paragraph's indent instead, which
    also keeps it out of the narrow colon column's width.

    `column_origin_pt` is the current native Word column's absolute x0.
    Measuring the table indent from the page margin would apply the right
    column's page-relative offset twice.

    `box` is the one `kv_box_for` chose: a stroked box enclosing this
    block and nothing else. A frame around this block AND other content
    is not this table's border -- it stays with `classify_decorations`,
    which records it as a `box_group` and warns that it was not drawn.

    `overhang` is how far past `column_right_pt` an unboxed value column
    may run when the measured values leave it no room -- see the
    comment at the clamp.
    """
    from docx.shared import Pt

    from .docx import _apply_font

    rows = _kv_rows(lines)
    if not rows:
        return

    measured_right = max(l["bbox"][2] for l in lines)
    left = box["bbox"][0] if box else min(l["bbox"][0] for l in lines)
    right = box["bbox"][2] if box else measured_right
    # Without a box, the measured `right` is just where the LONGEST value
    # happens to end -- and a value column sized to exactly its own text
    # wraps the moment the text is one point wider than measured, which
    # is the normal case: a PDF's fonts are embedded subsets, so the
    # reader substitutes, and a substitute is rarely the same width. On
    # `tes2` that turned "Mr. Joel Denesik PhD, SP" into two lines and
    # "Eleanoraberg, 02 April 1993" into two more, growing the block
    # enough to push the table below it onto another page.
    #
    # The source imposes no such limit: a value there is free text with
    # the rest of the line available to it. Extending to the column's own
    # right edge says exactly that, and costs nothing visually -- the
    # table is borderless and the extra width is empty. A BOX is a real
    # limit the source draws, so that branch keeps its own edge.
    if box is None and column_right_pt is not None:
        right = max(right, column_right_pt)
    # Inside a hard container the table cannot be wider than the column.
    # Its `left` may come from the box, and a box can overhang the
    # column: `test_the_two_boxed_tables_take_their_boxes_widths` pins
    # that in a full-width column a box keeps its own width even then.
    # In a 224pt cell a 550pt grid at indent -325.6pt made LibreOffice
    # drop 'Ditetapkan di : Pekanbaru' and 'Tanggal : 7 Oktober 2021'
    # from the PDF entirely -- the table's borders drew, its text did
    # not (that was the page frame, claimed as the block's box before
    # `kv_box_for` refused a box enclosing other blocks). So the clamp
    # is applied only where the bounds are a real container, which is
    # what `confined` says.
    if confined:
        left = max(left, column_origin_pt)
        if column_right_pt is not None:
            right = min(right, column_right_pt)
    # The column's right edge is itself measured from text: the page's
    # right margin from the widest line on the page, a native left
    # column's edge from its widest line. A value that ends AT that edge
    # is the line that set it, and "the rest of the line" above is then
    # exactly nothing: the value column is its own text's width, with
    # the clamp making sure of it. On `tes7` page 1 the right column's
    # '${noskyudisium} / ${tglskyudisium}' ends at 767.79 and the page's
    # right margin starts at 767.8; set in Liberation Sans at 9pt it is
    # 138.1pt against the 127.7pt measured, and wrapped after '/ $',
    # pushing the four rows under it 10.7pt down. `overhang` is the room
    # that really exists past the edge -- the page's right margin, or
    # the left column's half of the gutter (`native_column_widths`) --
    # and a value at the edge takes it, the borderless table extending
    # over blank paper. A value that ends short of the edge keeps the
    # grid it had: the column already offers it that slack.
    if (box is None and column_right_pt is not None and overhang > 0
            and measured_right >= column_right_pt - ALIGN_TOL):
        right = max(right, column_right_pt + overhang)
    # `right`, not `colon_x`, when no row measures a value at all. The
    # colon's own column is `value_x - colon_x` wide, so defaulting to
    # `colon_x` makes it ZERO wide -- and a zero-wide cell does not
    # clip its text, it simply never shows it. `tes10` page 1's "Nama :"
    # and "NIM :" are a whole block of value-less rows, and every one of
    # their colons vanished from the render while the block's own
    # alignment looked perfect.
    #
    # A block with no value anywhere has no value column to align to
    # either: there is nothing to put in a third cell and nothing for it
    # to line up with. Giving the remaining width to the colon says
    # exactly that, and prints the colon at `colon_x` where the source
    # draws it.
    value_x = min((x for x in (line_value_x(k) for k, _ in rows)
                   if x is not None),
                  default=right if right > colon_x else colon_x)

    table = _add_table(document, rows=len(rows), cols=3)
    table.autofit = False
    _zero_cell_margins(table)
    _set_grid_widths(table, [max(0.0, colon_x - left),
                             max(0.0, value_x - colon_x),
                             max(0.0, right - value_x)])
    _set_table_indent(table, left - column_origin_pt)

    # `document.add_table()` writes its own default per-cell `<w:tcW>` on
    # every cell (python-docx's own even split of a default table width),
    # which `_set_grid_widths` never touches -- it only rewrites
    # `tblGrid`. Under `table.autofit = False` the grid wins regardless,
    # but a stale per-cell width left standing is not the honest "the grid
    # alone owns these columns" state this table is meant to have, and it
    # is exactly what a disagreeing `tcW` would be mistaken for. Removed
    # outright rather than corrected to a new value: no per-cell `tcW` is
    # the state every other line in this function assumes.
    for row in table.rows:
        for cell in row.cells:
            cell._tc.get_or_add_tcPr()._remove_tcW()

    if box:
        # The box is ONE frame around the whole block: the source draws
        # its four outer edges and nothing between label, colon and value.
        # A side is drawn only on the cells that lie on that edge of the
        # grid; every interior edge is left None so `_set_cell_borders`
        # writes nothing there. Drawing all four sides on every cell put
        # a rule between 'PREDIKAT' and its colon, and another between
        # the colon and 'SANGAT MEMUASKAN', on `tes` -- dividers the
        # source never drew.
        width = float(box.get("width") or 0.0)
        last_row = len(table.rows) - 1
        for r, row in enumerate(table.rows):
            for c, cell in enumerate(row.cells):
                _set_cell_borders(cell, {
                    "top": width if r == 0 else None,
                    "bottom": width if r == last_row else None,
                    "start": width if c == 0 else None,
                    "end": width if c == 2 else None,
                })

    # Word's own document default is `<w:spacing w:after="200"
    # w:line="276" w:lineRule="auto"/>` -- 10pt after EVERY paragraph and
    # 1.15x line spacing -- and a cell paragraph that emits no `pPr`
    # inherits both. That is what these cells did until now, and on the
    # reference document it rendered biodata's rows at roughly 23.8pt
    # against a source pitch of 14.15pt: about 68% too tall, which is
    # what the user reported as the rows being too far apart.
    #
    # `_emit_paragraph` has always zeroed `space_after` and set
    # `line_spacing` from the block's own measured pitch, so this table's
    # rows were the ones left at Word's default -- which is precisely why
    # only the key/value tables looked loose while the rest of the page
    # was right. Reusing `infer_spacing` rather than inventing a constant
    # keeps the two paths answering from the same measurement: biodata's
    # seven line tops are 14.15pt apart on a 12.0pt font, giving 1.179.
    #
    # `line_spacing_value` turns that ratio into `Pt(1.179 * 12.0)` ==
    # `Pt(14.15)`, `w:lineRule="exact"` -- literal points, so a row lands
    # at 14.15pt exactly. Applying the bare 1.179 as an "auto" multiple
    # (this comment's ORIGINAL claim) does not: Word/LibreOffice scale
    # "auto" against the font's own natural single-line metric, which
    # runs taller than the nominal size for most fonts, so the rendered
    # row comes out taller than 14.15pt regardless -- the very same gap
    # `line_spacing_value` documents finding on `tes4`/ijazah1's ordinary
    # paragraphs, just never checked here against a real renderer.
    #
    # Applied to every cell of every row, not just multi-line ones. A
    # biodata cell holds ONE line, so its line-spacing value is what
    # sets the row's height; leaving it at Word's 1.15 default would keep
    # each row 0.4pt tall in the wrong direction even with the 10pt gone.
    line_spacing = cell_line_spacing(block, lines)
    spacing_pt = (line_spacing.pt if hasattr(line_spacing, "pt")
                  else float(line_spacing) * float((block.get("font") or {}).get("size") or 0.0))
    size_pt = float((block.get("font") or {}).get("size") or 0.0)

    def _set_spacing(paragraph) -> None:
        fmt = paragraph.paragraph_format
        fmt.line_spacing = line_spacing
        fmt.space_before = Pt(0)
        fmt.space_after = Pt(0)

    for index, (key_line, continuations) in enumerate(rows):
        label_runs, value_runs, colon_font = split_at_colon(key_line)
        cells = table.rows[index].cells
        _size_kv_row(table.rows[index], key_line, continuations,
                     rows[index + 1][0] if index + 1 < len(rows) else None)

        label_para = cells[0].paragraphs[0]
        _set_spacing(label_para)
        inset = key_line["bbox"][0] - left
        if inset > 0:
            label_para.paragraph_format.left_indent = Pt(inset)
        for spec in label_runs:
            _emit_piece(label_para, spec)

        colon_para = cells[1].paragraphs[0]
        _set_spacing(colon_para)
        _apply_font(colon_para.add_run(":"), colon_font)

        value_para = cells[2].paragraphs[0]
        _set_spacing(value_para)
        for spec in value_runs:
            _emit_piece(value_para, spec)
        previous_top = key_line["bbox"][1]
        for cell, line in continuations:
            if cell == "label":
                # A translation line: its words under the label go on as
                # the label cell's next line, and any at the value x go
                # on as the value cell's next line, each keeping its own
                # runs' fonts so the italic stays italic. A row whose
                # value has no translation ('Nama : ... / Name') grows
                # the label cell alone and the value keeps its one line.
                label_more, value_more = split_at_x(line, value_x)
                label_para.add_run().add_break()
                for spec in label_more:
                    _emit_piece(label_para, spec)
                if value_more:
                    value_para.add_run().add_break()
                    for spec in value_more:
                        _emit_piece(value_para, spec)
                continue
            # A continuation that stands more than a line box under the
            # line above it is a paragraph of its own, the rest of its
            # pitch as `space_before` -- the same rule the body's
            # `paragraph_line_groups` applies -- else the next line of
            # the same paragraph.
            pitch = line["bbox"][1] - previous_top
            if pitch > spacing_pt + size_pt * PARAGRAPH_BREAK_GAP_EM:
                value_para = cells[2].add_paragraph()
                _set_spacing(value_para)
                value_para.paragraph_format.space_before = Pt(
                    round(pitch - spacing_pt, 2))
            else:
                value_para.add_run().add_break()
            previous_top = line["bbox"][1]
            # Same spacing rebuild the key line gets through
            # `split_at_colon`: a wrapped value crosses font changes too
            # -- `tes2`'s runs into "di SMP Lifeskill Teknologi" -- and
            # without it the italic welds to both neighbours.
            leads = run_lead_spaces(line)
            for lead, spec in zip(leads, line.get("runs") or []):
                _apply_font(value_para.add_run(lead + expand_wide_gaps(spec)),
                            spec.get("font"))


def _size_kv_row(row, key_line: dict, continuations: list, next_key: dict | None
                 ) -> None:
    """Make a key/value row at least as tall as the source's: the next
    key line's top less this one's, or, for the last row, its own
    extent. `atLeast`, so a reader's slightly taller line still grows
    the row and never clips it.

    `holdout23`'s revision sheet sets its dotted rows 47.4pt apart --
    the continuation 1.5 pitches under the key line, the next row 2
    pitches under that -- and at the block's one line pitch each row
    came out 12pt short, the sheet's foot 35pt high. The cells' own
    line spacing is the pitch within a row; the row's height is the
    pitch between rows, and the source has both.
    """
    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.shared import Pt

    top = key_line["bbox"][1]
    if next_key is not None:
        height = next_key["bbox"][1] - top
    else:
        height = max([key_line["bbox"][3]]
                     + [line["bbox"][3] for _cell, line in continuations]) - top
    if height <= 0:
        return
    row.height = Pt(round(height, 2))
    row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST


def _columnar_line_extents(lines: list[dict],
                           groups: list[tuple[float, float]]
                           ) -> list[list[list[float] | None]]:
    """Per line, per group: the bbox of that line's words in that group
    (x from the words, y from the line), or None when the line has no
    word there. The cells of the grid `columnar_groups` found, measured
    so each can be aligned within its column."""
    extents: list[list[list[float] | None]] = []
    for line in lines:
        top, bottom = line["bbox"][1], line["bbox"][3]
        row: list[list[float] | None] = [None] * len(groups)
        for token, x0, x1, _font in _tokens_with_x(line):
            if not token:
                continue
            placed = _columnar_place((x0, x1), groups, COLUMNAR_GUTTER_MIN_PT)
            if placed is None or placed[0] != "cell":
                continue  # a spanning header says nothing about a column's alignment
            index = placed[1]
            cell = row[index]
            row[index] = ([x0, top, x1, bottom] if cell is None
                          else [min(cell[0], x0), top, max(cell[2], x1), bottom])
        extents.append(row)
    return extents


def _emit_columnar_table(document, block: dict, lines: list[dict],
                         groups: list[tuple[float, float]],
                         column_origin_pt: float,
                         column_right_pt: float,
                         rules: list[dict] | None = None) -> None:
    """One columnar block -> one borderless N-column table, a row per line.

    The grid's boundaries are the midpoints of the gutters
    `columnar_groups` measured, and the outer columns run out to the
    render bounds -- `column_origin_pt` on the left, so the table is
    flush with the column and carries no `tblInd`, and
    `column_right_pt` on the right, for the reason `_emit_kv_table`
    extends its value column: a column sized to exactly its own widest
    word wraps the moment a substituted font is a point wider, and the
    table is borderless so the extra width is empty. The room matters
    here: a cell's paragraph is centred by INDENTING its box until the
    box is symmetric about the column's own centre, and that box can be
    no wider than twice the shorter distance from the centre to a cell
    edge. `tes5`'s 'Coba 2' is 22.3pt wide about a centre 9.8pt in from
    its group's right edge, so a last column ending at that edge would
    wrap the '2'.

    Every cell of a column takes the column's alignment, read once from
    all the column's lines through `cell_alignment` against the
    column's own extent -- its several-lines reading, which asks which
    edge the lines AGREE on. Asked cell by cell against that extent it
    calls `tes5`'s 'Level' right-aligned (margins 4.2 v 1.4 in a column
    whose extent 'Coba 2' sets), where the four lines' centres agree
    within 1.4pt and their left edges spread 4.3. Lines that agree on
    no single edge, or a column of one line, fall through to the
    extent's margins, which are zero on both sides: centred, which for
    the equal-width lines that produce it is the same position as any
    other answer. `columnar_groups` has already required a word from
    every line in at least two columns, so every column has at least
    one line.

    Each line's runs are dealt into the cells at the boundaries by
    `split_at_xs`, the same spacing rebuild every other cell in this
    module gets. Rows carry the block's measured pitch through
    `infer_spacing` exactly as `_emit_kv_table`'s do, on every cell so
    an empty one cannot fall back to Word's default and hold its row
    open taller than its neighbours.
    """
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    from .docx import _apply_font

    boundaries = [column_origin_pt]
    for (_left, right), (left, _right) in zip(groups, groups[1:]):
        boundaries.append((right + left) / 2.0)
    boundaries.append(max(column_right_pt, groups[-1][1]))
    widths = [max(0.0, hi - lo) for lo, hi in zip(boundaries, boundaries[1:])]

    table = _add_table(document, rows=len(lines), cols=len(groups))
    table.autofit = False
    _zero_cell_margins(table)
    _set_grid_widths(table, widths)
    _set_table_indent(table, 0.0)
    for row in table.rows:
        for cell in row.cells:
            cell._tc.get_or_add_tcPr()._remove_tcW()

    extents = _columnar_line_extents(lines, groups)
    alignments: list[str] = []
    insets: list[tuple[float, float]] = []
    for index, (left, right) in enumerate(groups):
        cell_lines = [row[index] for row in extents if row[index] is not None]
        alignment = cell_alignment(
            cell_lines, [left, lines[0]["bbox"][1], right, lines[-1]["bbox"][3]])
        alignments.append(alignment)
        lo, hi = boundaries[index], boundaries[index + 1]
        if alignment == "center":
            centre = (left + right) / 2.0
            half = min(centre - lo, hi - centre)
            box = (centre - half, centre + half)
        elif alignment == "right":
            box = (lo, right)
        else:
            box = (left, hi)
        insets.append((max(0.0, box[0] - lo), max(0.0, hi - box[1])))

    size = (block.get("font") or {}).get("size")
    # One median pitch for every row, not each row's own. `tes5`'s rows
    # are 11.4, 10.6 and 9.9pt apart top-to-top, and giving each row
    # its own exact height was tried: LibreOffice seats the glyphs
    # differently in an exact line as its height changes, so the tops
    # came out 10.8, 10.0 and 10.5 apart and up to 1.0pt off the
    # source, against 0.5pt with the median.
    line_spacing = line_spacing_value(
        infer_spacing([line["bbox"] for line in lines], size), size)
    xs = boundaries[1:-1]
    for row_index, line in enumerate(lines):
        pieces = split_at_xs(line, xs)
        for index, cell in enumerate(table.rows[row_index].cells):
            paragraph = cell.paragraphs[0]
            fmt = paragraph.paragraph_format
            fmt.line_spacing = line_spacing
            fmt.space_before = Pt(0)
            fmt.space_after = Pt(0)
            paragraph.alignment = getattr(WD_ALIGN_PARAGRAPH,
                                          _CELL_H_ALIGN[alignments[index]])
            left_inset, right_inset = insets[index]
            if left_inset:
                fmt.left_indent = Pt(left_inset)
            if right_inset:
                fmt.right_indent = Pt(right_inset)
            for spec in pieces[index]:
                _emit_piece(paragraph, spec)
        # A header centred over two columns ('SKS' over 'Beban'/'Lulus')
        # is one merged cell, centred, with no indent of either column.
        for token, x0, x1, _font in _tokens_with_x(line):
            placed = _columnar_place((x0, x1), groups, COLUMNAR_GUTTER_MIN_PT) if token else None
            if placed is None or placed[0] != "span":
                continue
            first, last = placed[1], placed[2]
            cells = table.rows[row_index].cells
            merged_cell = cells[first].merge(cells[last])
            paragraph = merged_cell.paragraphs[0]
            for extra in merged_cell.paragraphs[1:]:
                for run in extra.runs:
                    paragraph._p.append(run._r)
                extra._p.getparent().remove(extra._p)
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.left_indent = None
            paragraph.paragraph_format.right_indent = None
    # A rule the source drew inside the grid -- under its header row --
    # is that row's bottom border, when it runs most of the grid's width.
    grid_width = groups[-1][1] - groups[0][0]
    for rule in rules or []:
        if rule.get("dir") != "h":
            continue
        rx0, rtop, rx1, _rbottom = rule["bbox"]
        if rx1 - rx0 < grid_width * SPAN_FRACTION:
            continue
        above = [i for i, line in enumerate(lines) if line["bbox"][3] <= rtop + UNDERLINE_MAX_OVERLAP]
        if not above:
            continue
        for cell in table.rows[above[-1]].cells:
            _set_cell_borders(cell, {"bottom": _rule_width(rule)})


def _emit_boxed_paragraph(document, block: dict, lines: list[dict],
                          box_bbox: list[float], render_bounds,
                          box_width: float) -> dict:
    """One block inside its own stroked box -> a one-cell table drawn at
    the BOX's geometry, returning the bbox the flow continues from.

    A box that encloses exactly one block used to become `w:pBdr` on
    that block's paragraph (`_apply_decorations`). A paragraph border
    spans the column the paragraph sits in, whatever the box measured:
    on `tes5` page 2 the two boxed headings 'Prestasi Akademik /
    Academic Achievement' (box x 25.5-294.8) and 'Keterangan Nilai /
    Degree Information' (box x 297.6-578.3) came out as one wide frame
    with a stray divider, and the 73.7 x 96.4pt portrait frame around
    'Foto / 3x4' (box [257.9, 311.8, 331.6, 408.2]) came out as a
    column-wide strip two text lines tall.

    A table cell CAN take an exact width, an indent and a height, so the
    box is drawn the way `_emit_column_beside_box` already draws an
    EMPTY box and `_emit_kv_table` a box around a key/value grid: a
    nested one-cell table, `box.x1 - box.x0` wide, indented by
    `box.x0 - left` from the container it renders into, its one row at
    least `box.y1 - box.y0` tall with the paragraph centred vertically
    in it, and the box's stroke on the cell's four borders.

    "At least" rather than "exactly" for the row height: the two agree
    whenever the text fits, which is the source's own state, and when a
    substituted font wraps a line the source did not wrap, an exact row
    clips the extra line out of the PDF entirely while an at-least row
    grows to show it.

    Clamped to `render_bounds`: a frame cannot be wider than the cell or
    column it is nested in. The page margins are measured from text and
    images, not graphics, so a box drawn past them gives up that sliver
    rather than overhanging the column (`make_boxed_pair_pdf` sets a
    page number flush with its second box's right edge for exactly this
    reason; on `tes5` page 2 the transcript table already sets both
    margins level with the boxes, so nothing is lost there).

    The paragraph inside is aligned and indented against the BOX, not
    the column, which is what keeps a heading where the source set it in
    its frame: 'Prestasi Akademik' starts 87.9pt into its box, and
    `paragraph_indents` reads that off the box as the column. No
    `page_center` is passed for the same reason -- a block centred on
    the page but off-centre in its own box is off-centre in the frame.
    """
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_ROW_HEIGHT_RULE
    from docx.shared import Pt

    bx0, btop, bx1, bbottom = box_bbox
    left = max(bx0, render_bounds[0])
    right = min(bx1, render_bounds[1])
    if right - left < 1.0:
        left, right = bx0, bx1

    table = _add_table(document, rows=1, cols=1)
    table.autofit = False
    _zero_cell_margins(table)
    _set_grid_widths(table, [max(1.0, right - left)])
    _set_table_indent(table, left - render_bounds[0])
    row = table.rows[0]
    row.height = Pt(max(1.0, bbottom - btop))
    row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
    cell = row.cells[0]
    cell._tc.get_or_add_tcPr()._remove_tcW()
    _set_cell_borders(cell, {side: box_width
                             for side in ("top", "bottom", "start", "end")})
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    empty = cell.paragraphs[0]
    empty._element.getparent().remove(empty._element)
    _emit_paragraph(cell, block, lines, [left, right], None)
    return {"bbox": [left, btop, right, bbottom]}


def underline_indents(rule_bbox: list[float], block_bbox: list[float],
                      bounds: tuple[float, float] | list[float],
                      left_indent: float, right_indent: float,
                      alignment: str) -> tuple[float, float] | None:
    """``(left, right)`` indents that shrink a paragraph's box to its
    underline rule's own extent, or None to leave the indents alone.

    A paragraph's bottom border spans the paragraph's box, which for a
    centred heading is the whole column: `tes5`'s "TRANSKRIP AKADEMIK"
    is 104.5pt wide over a 104.5pt rule, and rendered with a line the
    full 552.7pt of the page. The rule's own x-extent is what the border
    must span, and indents are how a paragraph's box is narrowed.

    Two guards, both measured in the source:

    - The rule must be NARROWER than the box the paragraph has now
      (`bounds` less the indents it already carries, by more than
      `UNDERLINE_COVER_TOL`). A rule as wide as the box, or wider, is
      already drawn right by the border it has, and an indent computed
      from a rule that overhangs the box would be negative.
    - The rule must COVER the block (`UNDERLINE_COVER_TOL` of slack at
      either end), because the render cannot know whether the text fits
      a box narrowed to the rule -- see that constant for `tes2`'s
      masthead, whose rule is 2.88pt short of its text and whose
      substituted text would wrap.

    Only a centred paragraph takes BOTH indents: its text is placed by
    the box's centre, and the rule's centre is where the source put it.
    A left- or justified paragraph keeps the left indent that places its
    text and takes only the right; a right-aligned one the mirror --
    moving the text to make a border line up is the wrong trade, and
    with the covering guard the border then starts at most
    `UNDERLINE_COVER_TOL` from where the rule did.
    """
    rx0, _rtop, rx1, _rbottom = rule_bbox
    bx0, _btop, bx1, _bbottom = block_bbox
    box_x0 = bounds[0] + left_indent
    box_x1 = bounds[1] - right_indent
    if (rx1 - rx0) >= (box_x1 - box_x0) - UNDERLINE_COVER_TOL:
        return None
    if rx0 > bx0 + UNDERLINE_COVER_TOL or rx1 < bx1 - UNDERLINE_COVER_TOL:
        return None
    left = round(max(0.0, rx0 - bounds[0]), 2)
    right = round(max(0.0, bounds[1] - rx1), 2)
    if alignment == "center":
        return (left, right)
    if alignment == "right":
        return (left, right_indent)
    return (left_indent, right)


def _rule_is_the_texts_own(rule_bbox, block_bbox, paragraph) -> bool:
    """Whether an underline rule is exactly one line of text's own width:
    both ends within `ALIGN_TOL` of the block's ink, and the paragraph
    holds one line (its lines are hard `w:br`s -- see `_emit_paragraph`
    -- so a second line is a break in the runs)."""
    from docx.oxml.ns import qn

    if any(run._r.find(qn("w:br")) is not None for run in paragraph.runs):
        return False
    return (abs(float(rule_bbox[0]) - float(block_bbox[0])) <= ALIGN_TOL
            and abs(float(rule_bbox[2]) - float(block_bbox[2])) <= ALIGN_TOL)


def _apply_decorations(paragraph, deco: dict, *,
                       bounds: tuple[float, float] | list[float] | None = None,
                       block_bbox: list[float] | None = None) -> None:
    """Draw a heading's underline or a box around one paragraph.

    `bounds` is the paragraph's own box -- the render bounds the emitter
    laid it out in -- and `block_bbox` the source block's extent; given
    both, an underline whose rule (`underline_bbox`) is narrower than
    that box indents the paragraph to the rule's extent, see
    `underline_indents`. Without them the border spans the box as it
    always has.

    A `box` reaches this function only from `_emit_paired_grid`'s
    signature cells now: in the flow, `_render_ir_column` draws a boxed
    block through `_emit_boxed_paragraph` at the box's own geometry,
    because a paragraph border spans the whole column regardless of
    where the box was.

    `box_group` is deliberately NOT handled here: a rectangle enclosing
    several blocks needs a wrapping single-cell table, which cannot be
    added around paragraphs already written. It is recorded by
    `classify_decorations` for a later round rather than approximated
    into four separate paragraph borders, which would draw a line between
    every pair of blocks inside the box.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    sides = []
    style = "single"
    if deco.get("underline") is not None:
        sides = [("bottom", deco["underline"])]
        # Two strokes the source drew as one double rule. Word has a
        # border value for exactly this, so the pair survives as a pair
        # instead of collapsing to one line -- see DOUBLE_RULE_MIN_GAP.
        if deco.get("underline_double"):
            style = "double"
            # A reader draws a double border as three equal bands --
            # line, gap, line -- each `w:sz` wide, so the size that
            # reproduces the pair is a third of its outer span. At the
            # thicker stroke's own width `holdout24`'s 3.7pt pair came
            # out 6.75pt and grew the masthead cell past its logo.
            if deco.get("double_span"):
                sides = [("bottom", deco["double_span"] / 3.0)]
    if deco.get("box") is not None:
        sides = [(s, deco["box"]) for s in ("top", "left", "bottom", "right")]
        # A box replaces the underline outright, so it also drops the
        # doubling: `underline_double` describes the bottom rule of a
        # PAIR of stacked strokes, and says nothing about a rectangle's
        # four sides.
        style = "single"
    if not sides:
        return
    if (deco.get("box") is None and deco.get("underline_bbox") is not None
            and block_bbox is not None
            and _rule_is_the_texts_own(deco["underline_bbox"], block_bbox,
                                       paragraph)):
        # A rule that starts and ends where a one-line block's ink does
        # is the text's underline, and `w:u` follows the text at
        # whatever width the reader's face gives it. A `w:pBdr` would
        # span the paragraph's BOX, which `underline_indents` below
        # would then trim to the rule -- a box exactly as wide as the
        # line, which any wider face wraps: `tes12` page 2's 'Dr.
        # Pramita Iriana S.Kp., M.Biomed' broke at 'M.Biomed' under its
        # own 135.08pt rule. The masthead rule of `tes2` (221pt under a
        # 224pt heading) and every rule wider than its text stay borders.
        for run in paragraph.runs:
            if run.text:
                run.font.underline = True
        return
    if (deco.get("box") is None and deco.get("underline_bbox") is not None
            and bounds is not None and block_bbox is not None):
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt

        fmt = paragraph.paragraph_format
        current_left = (fmt.left_indent.pt if fmt.left_indent is not None
                        else 0.0)
        current_right = (fmt.right_indent.pt if fmt.right_indent is not None
                         else 0.0)
        alignment = {
            WD_ALIGN_PARAGRAPH.CENTER: "center",
            WD_ALIGN_PARAGRAPH.RIGHT: "right",
        }.get(paragraph.alignment, "left")
        indents = underline_indents(
            deco["underline_bbox"], block_bbox, bounds,
            current_left, current_right, alignment)
        if indents is not None:
            left, right = indents
            # A zero stays UNSET, as in `_emit_paragraph`: python-docx
            # writes `w:ind` for a literal zero too.
            if left != current_left:
                fmt.left_indent = Pt(left) if left else None
            if right != current_right:
                fmt.right_indent = Pt(right) if right else None
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    for side, width in sides:
        element = OxmlElement(f"w:{side}")
        element.set(qn("w:val"), style)
        element.set(qn("w:sz"), str(border_eighths(width)))
        element.set(qn("w:space"), "1")
        element.set(qn("w:color"), "auto")
        borders.append(element)
    # `python-docx`'s own property setters (alignment, spacing, indents)
    # already put `w:jc`/`w:spacing`/`w:ind` into this pPr before this
    # function ever runs, so a plain append would land `w:pBdr` after them
    # -- `CT_PPr`'s schema sequence puts it well before all three (right
    # after `w:suppressLineNumbers`). `insert_element_before` walks past
    # whichever of pBdr's schema successors are already present and lands
    # it just ahead of the first one that exists, falling back to append
    # when none do -- the same pattern `_zero_cell_margins` uses for
    # `w:tblCellMar` ahead of `w:tblLook`.
    p_pr.insert_element_before(
        borders, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku",
        "w:wordWrap", "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE",
        "w:autoSpaceDN", "w:bidi", "w:adjustRightInd", "w:snapToGrid",
        "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents",
        "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment",
        "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle",
        "w:rPr", "w:sectPr", "w:pPrChange")


def _emit_image(document, pack, record: dict, *,
                origin: float | None = None) -> None:
    """One image as its own centred paragraph, sized from its bbox.

    Almost every image is placed this way, in reading order -- not only a
    masthead logo above the first heading. `SKILL.md` used to claim the
    masthead was an exception "instead" of inline
    placement; this function has never treated it as one, so the docs were
    corrected to match the code rather than the other way round. The one
    real exception came later and is about geometry, not about being a
    masthead: an image the page printed BESIDE text goes into a row with
    it (`_image_rows`), and reaches this function with `origin` set.
    Sizing
    from the bbox rather than the file's pixel dimensions keeps it the size
    the page drew it, not the size it happens to be stored at.

    `origin` is the left edge of the container this is emitted into, and
    it is passed only by `_emit_image_row`. Inside a cell cut to a seal's
    own column there is no page to centre on -- centring there would
    slide the seal to the middle of its cell, which is not where the page
    drew it -- so the picture is left-aligned and indented to its own x0
    instead, the same way `_emit_signature_frame` places a placeholder in
    its cell.
    """
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    # `record["name"]` comes straight from a docpack JSON sidecar, which
    # this project's own docstrings argue a human may hand-edit --
    # `Path(...).name` strips any `../`-style component before it is
    # joined onto `pack.root`, so a doctored name cannot read a file
    # outside the images directory.
    path = pack.root / "images" / Path(record["name"]).name
    if not path.is_file():
        return
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()

    bbox = record.get("bbox")
    if bbox is None:
        # Ingest could not establish this image's position -- a
        # documented answer, not a failure (`ingest/images.py`). With no
        # bbox there is no drawn size either, so it falls back to the
        # file's own intrinsic dimensions: the wrong size honestly
        # derived beats a size invented from a page it may not fill.
        # Warned rather than silently approximated, and emitted rather
        # than dropped -- the receipt says what was uncertain.
        run.add_picture(str(path))
        warnings.warn(
            f"docx-layout: image {record.get('name')!r} has no position in "
            f"the docpack; placed at the end of its page at the file's own "
            f"size", stacklevel=2)
        return

    x0, top, x1, bottom = bbox
    if origin is not None:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        paragraph.paragraph_format.left_indent = Pt(max(0.0, x0 - origin))
    run.add_picture(str(path), width=Pt(x1 - x0), height=Pt(bottom - top))
    # Word's document default -- 10pt after every paragraph and a 1.15x
    # line -- is inherited by any paragraph that writes no spacing of its
    # own, and this was the last paragraph in the converter still taking
    # it (`_emit_paragraph`, `_emit_table_separator`, `_emit_kv_table` and
    # `_add_section` each keep it out for the same reason). An inline
    # picture's LINE is the picture, so the 1.15 scales the image's whole
    # height rather than a font's: `tes8`'s 69.46pt seal held its row open
    # at 1.15 * 69.46 + 10, and the letterhead rule, the title and all 13
    # transcript rows under it moved ~13.5pt down the page with it.
    #
    # `1.0` and not `Pt(bottom - top)`: an exact line clips anything
    # taller than the box, and the picture's own height IS the line, so a
    # single multiple asks for exactly it with nothing to round wrong.
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    fmt.line_spacing = 1.0
    if origin is not None:
        _zero_inline_padding(run)


def _layered_images(items, index: int) -> list[int]:
    """`index` and the images right after it in `items` that the page
    drew ON each other -- each overlapping the group in x AND y -- or
    `[index]` alone.

    An ijazah (job fc3c8d6b) prints its seal at x 390-468, y 445-572
    and the student's photo at 446-512, 470-559, partly in front of it.
    A flowing document cannot lay one picture over another, and setting
    them one under the other stacks 127 + 89pt where the page spent
    127: the signature row they stand in grew past the page's foot and
    moved, whole, to a second page. Side by side they take the taller
    one's height, and 78 + 66pt of width that the row's middle cell has.
    """
    def overlaps(a, b) -> bool:
        return (a[0] < b[2] and b[0] < a[2]
                and a[1] < b[3] and b[1] < a[3])

    group = [index]
    for following in range(index + 1, len(items)):
        item = items[following]
        if item.kind != "image" or not any(
                overlaps(item.bbox, items[member].bbox) for member in group):
            break
        group.append(following)
    return group


def _emit_images_abreast(document, pack, records: list[dict]) -> None:
    """Layered images (`_layered_images`) as ONE centred paragraph, in
    x order, each at its drawn size: the line is the tallest of them."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    placed = [record for record in records
              if record.get("bbox") is not None
              and (pack.root / "images" / Path(record["name"]).name).is_file()]
    for record in sorted(placed, key=lambda record: record["bbox"][0]):
        x0, top, x1, bottom = record["bbox"]
        run = paragraph.add_run()
        run.add_picture(str(pack.root / "images" / Path(record["name"]).name),
                        width=Pt(x1 - x0), height=Pt(bottom - top))
        _zero_inline_padding(run)
    # As `_emit_image`: no inherited spacing, and a single line so the
    # tallest picture IS the line.
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    fmt.line_spacing = 1.0


def _zero_inline_padding(run) -> None:
    """Write `distT/distB/distL/distR="0"` on the run's inline drawings.

    The schema's own default for all four is zero and python-docx omits
    them, but LibreOffice supplies 0.3cm (8.5pt) for an ABSENT attribute
    rather than the schema's zero -- measured: the same picture in a bare
    paragraph at a 14.6pt page margin renders its first ink column at
    x 23.0pt with the attributes missing and at x 15.1pt with them
    written, and doubling the picture's width moves neither, so it is a
    fixed inset and not the file's own white margin.

    It only matters where a picture is placed at a measured x. An image
    in the flow is CENTRED, and an equal inset either side of a centred
    thing cancels. `_emit_image_row`'s is left-aligned and indented to
    its own x0 inside a cell cut to its own column, so the phantom 8.5pt
    both moved it right of where the page drew it and pushed its right
    edge past the cell, which clipped 9.4pt off the seal on `tes8`.
    Written only on that path, so every image that was already correct
    stays byte-for-byte as it was.
    """
    from docx.oxml.ns import qn

    for inline in run._element.iter(qn("wp:inline")):
        for attribute in ("distT", "distB", "distL", "distR"):
            inline.set(attribute, "0")


def _apply_page_geometry(
    section,
    page_width: float,
    page_height: float,
    margins: tuple[float, float, float, float],
) -> None:
    """Repeat page dimensions and margins on a Word section."""
    from docx.shared import Pt

    left, right, top, bottom = margins
    section.page_width = Pt(page_width)
    section.page_height = Pt(page_height)
    section.left_margin = Pt(left)
    section.right_margin = Pt(right)
    section.top_margin = Pt(top)
    section.bottom_margin = Pt(bottom)


def _furniture_paragraph(container, block: dict, lines: list[dict], *,
                         column: list[float], margin_room: float,
                         gap_above: float, deco: dict | None = None):
    """One header/footer paragraph for a furniture block: its lines
    joined by hard breaks, its runs' fonts, its x as a left indent from
    the page margin, exact line spacing, and the gap down from the
    furniture above it as `space_before` less the exact-line lead --
    the same accounting `_emit_paragraph` keeps for the flow.

    `deco` is the block's record from `classify_decorations`, and it is
    drawn exactly as `_render_ir_column` draws a body paragraph's
    (`_apply_decorations`, with `column` as the box the border spans):
    a rule 2pt under a letterhead line is that line's bottom border
    whether the line flows in the body or stands in the section
    header. Word's own default running header is text over a bottom
    border, and a footer under a top rule is as common; both lost
    their rule the moment the text qualified as furniture.

    Its right edge is treated exactly as a body paragraph's too: the
    negative right indent a left-aligned line whose ink reaches the
    page's right margin takes (`page_edge_right_indent`; `column` is
    the page's text column and `margin_room` its right margin, as the
    page's own single-column flow hands them to `_emit_paragraph`), and
    the tier-three width fit (`_fit_run`). `tes12`'s 'Hal 1 dari 2' is
    the line both exist for, and it is furniture now. A page-number
    line's pieces share the ONE fit of the whole run -- the fit is a
    uniform scale, so the pieces set as the run would have.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    from .docx import _apply_font

    paragraphs = container.paragraphs
    paragraph = (paragraphs[0] if paragraphs and not paragraphs[0].text
                 and not paragraphs[0].runs else container.add_paragraph())
    size = (block.get("font") or {}).get("size")
    bboxes = [line["bbox"] for line in lines] or [block["bbox"]]
    spacing = line_spacing_value(infer_spacing(bboxes, size), size)
    fmt = paragraph.paragraph_format
    fmt.line_spacing = spacing
    fmt.space_before = Pt(round(max(0.0, gap_above - exact_line_lead(spacing, bboxes)), 2))
    fmt.space_after = Pt(0)
    indent = block["bbox"][0] - column[0]
    if indent > 0:
        fmt.left_indent = Pt(round(indent, 2))
    # Always "left": the paragraph is pinned at its x0 by its indent, as
    # the brief lays furniture out, so a right-aligned page number whose
    # substitute face grows takes the margin rightwards, not the column
    # leftwards.
    right = page_edge_right_indent("left", block["bbox"], column, margin_room)
    if right:
        fmt.right_indent = Pt(right)
    if not lines:
        # No line records: an OCR'd page. The block's own text and font
        # are all there is -- the same fallback `_emit_paragraph` keeps,
        # so a footer is never emitted empty.
        _apply_font(paragraph.add_run(block.get("text", "")), block.get("font"))
        _apply_decorations(paragraph, deco or {}, bounds=column, block_bbox=block["bbox"])
        return paragraph
    _furniture_runs(paragraph, block, lines)
    _apply_decorations(paragraph, deco or {}, bounds=column, block_bbox=block["bbox"])
    return paragraph


def _furniture_runs(paragraph, block: dict, lines: list[dict]) -> None:
    """The furniture paragraph's runs: one line's runs per source line,
    hard breaks between them, and a page-number line as its four pieces
    with the two numbers wrapped in `PAGE`/`NUMPAGES` fields."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    from .docx import _apply_font

    fields = _page_number_runs(block.get("text", "")) if len(lines) == 1 else None
    for index, line in enumerate(lines):
        if index:
            paragraph.add_run().add_break()
        runs = line.get("runs") or []
        if fields is not None:
            run_spec = runs[0] if runs else {}
            font = run_spec.get("font")
            whole = expand_wide_gaps(run_spec)
            ink, gaps = _run_ink(run_spec) if len(runs) == 1 else (None, [])
            for text, instr in fields:
                run = paragraph.add_run(text)
                _apply_font(run, font)
                _fit_run(run, whole, font, ink, gaps)
                if instr is None:
                    continue
                field = OxmlElement("w:fldSimple")
                field.set(qn("w:instr"), f" {instr} ")
                paragraph._p.remove(run._r)
                field.append(run._r)
                paragraph._p.append(field)
            continue
        _emit_line_runs(paragraph, line)


def _furniture_rows(blocks: list[dict]) -> list[list[dict]]:
    """A page's header (or footer) blocks, in top order, grouped into
    the rows the source printed: blocks that share a band -- the
    body's own test, `_band_rows`, so the answer is the one the flow
    would give the same blocks -- are one group, ordered by x; every
    other block is a group of its own.

    A report footer is the shape: 'Dicetak ...' at the left and 'Hal 1
    dari 2' at the right of ONE baseline, two blocks since
    `split_wide_gap_blocks`. As two paragraphs they stacked -- the
    footer two lines tall, the first block a line high, the margin
    floor short by the same -- where the body had set them abreast in
    one row since before this phase.
    """
    from .layout_ir import LayoutItem

    items = [LayoutItem(kind="paragraph", bbox=tuple(block["bbox"]), payload=block)
             for block in blocks]
    rows = _band_rows(items)
    taken = {i for row in rows.values() for i in row["indices"]}
    groups: list[list[dict]] = []
    for index in range(len(items)):
        if index in rows:
            groups.append([item.payload for col in rows[index]["columns"]
                           for item in col])
        elif index not in taken:
            groups.append([blocks[index]])
    return groups


def _furniture_lead(block: dict, lines_by_block: dict) -> float:
    """The exact-line lead of a furniture block's paragraph -- how far
    its box stands above its first line's ink, `exact_line_lead`."""
    bboxes = ([l["bbox"] for l in lines_by_block.get(block["id"], [])]
              or [block["bbox"]])
    size = (block.get("font") or {}).get("size")
    return exact_line_lead(line_spacing_value(infer_spacing(bboxes, size), size), bboxes)


def _emit_page_furniture(document, sections, header: list[dict],
                         footer: list[dict], lines_by_block: dict, *,
                         page_width: float, page_height: float,
                         left_margin: float, right_margin: float,
                         decorations: dict[str, dict] | None = None) -> None:
    """Write a page's header and footer blocks into EVERY Word section
    the page produced, unlinked, with the distances the blocks measure.
    `decorations` are the furniture blocks' own, from a
    `classify_decorations` pass over them (`_furniture_paragraph`).

    One page is several sections whenever it holds a two-column band or a
    band rule (continuous breaks), and Word and LibreOffice do not agree
    on which of a page's sections supplies its furniture -- so all of
    them carry the same content, and the question never arises. The
    distances are the blocks' own: `header_distance` is where the first
    header block's box starts, `footer_distance` how far the last footer
    block's bottom stands above the page's foot (LibreOffice was measured
    to honour that within 0.6pt -- the footer-distance spike -- so no
    compensation is applied).

    A page with NO header (or footer) still gets one -- empty -- when a
    page before it had one: a new section inherits the previous
    section's furniture (`add_section` strips the references, and Word
    reads absence as "linked to previous"), so without it `tes3`'s
    second page repeated the first's 'Nomor Ijazah Nasional' line and
    `tes7`'s its '${BLOCKCODE}'. Only the page's first section needs
    the empty definition; the sections after it inherit that.

    The empty definition must cost the page nothing. Its one paragraph
    arrives in the `Header`/`Footer` style -- 11pt at single spacing,
    ~13.4pt of paper -- and the section's distance is whatever the
    previous page's sentinel carried (`add_section` strips the
    references, not `w:pgMar`'s distances), so an empty footer stood
    `fd_prev + 13.4pt` up from the foot of a page whose bottom margin
    was measured from its own body only, and both readers grow the
    margin to clear it: a page of 61 nine-point lines to y 909 after a
    'Hal 1 dari 2' page rendered on two pages in LibreOffice. So the
    paragraph is sized as a section break's (`_size_as_break`) and the
    empty side's distance is 0 -- on EVERY section of the page, so a
    later furniture-less page cannot inherit a stale distance either.
    """
    from docx.shared import Pt

    # The page's text column and the room past its right edge, as the
    # page's own single-column flow computes them for `_emit_paragraph`.
    column = [left_margin, page_width - right_margin]
    decorations = decorations or {}
    earlier = list(document.sections)[:len(document.sections) - len(sections)]
    for section in sections:
        for name, blocks in (("header", header), ("footer", footer)):
            part = getattr(section, name)
            if not blocks:
                setattr(section, f"{name}_distance", Pt(0))
                if section is sections[0] and any(
                        not getattr(s, name).is_linked_to_previous
                        for s in earlier):
                    part.is_linked_to_previous = False
                    for paragraph in part.paragraphs:
                        _size_as_break(paragraph)
                continue
            part.is_linked_to_previous = False
            for paragraph in list(part.paragraphs)[1:]:
                paragraph._p.getparent().remove(paragraph._p)
            groups = _furniture_rows(blocks)
            if len(groups[0]) > 1:
                # The part opens with a row: its own empty paragraph
                # would stand a full line above the table.
                for paragraph in part.paragraphs:
                    paragraph._p.getparent().remove(paragraph._p)
            previous_bottom = None
            for group in groups:
                group_top = min(b["bbox"][1] for b in group)
                gap = (0.0 if previous_bottom is None
                       else max(0.0, group_top - previous_bottom))
                if len(group) == 1:
                    block = group[0]
                    _furniture_paragraph(part, block, lines_by_block.get(block["id"], []),
                                         column=column, margin_room=right_margin,
                                         gap_above=gap, deco=decorations.get(block["id"]))
                else:
                    # Abreast: one borderless 1xN row, the body's own
                    # container (`_emit_abreast_row`), boundaries at the
                    # gutter midpoints, run on into the page's right
                    # margin when the last partner's ink reaches the
                    # column's edge -- the room `page_edge_right_indent`
                    # gives a lone line. Each partner flows from the
                    # band's top in its cell and keeps its own offset
                    # below it as `space_before`.
                    boundaries = [(a["bbox"][2] + b["bbox"][0]) / 2.0
                                  for a, b in zip(group, group[1:])]
                    right = column[1]
                    if group[-1]["bbox"][2] >= right - ALIGN_TOL:
                        right += max(0.0, right_margin)
                    table_row, edges = _open_column_frame(part, boundaries, column[0], right)
                    for cell, block, cell_edges in zip(table_row.cells, group, edges):
                        _furniture_paragraph(
                            cell, block, lines_by_block.get(block["id"], []),
                            column=list(cell_edges), margin_room=0.0,
                            gap_above=gap + (block["bbox"][1] - group_top),
                            deco=decorations.get(block["id"]))
                previous_bottom = max(b["bbox"][3] for b in group)
            # A part that ends in a table takes a paragraph after it, as
            # Word writes one and `_Cell.add_table` adds one; sized as a
            # break, it is 1pt of the part's box.
            trailing = 1.0 if len(groups[-1]) > 1 else 0.0
            if trailing:
                _size_as_break(part.add_paragraph())
            if name == "header":
                # The box starts the tallest first lead above the first
                # group's band, as a short band's frame does
                # (`_short_band_lead`); the 1pt after a closing table
                # lies under the header, inside the `FURNITURE_GAP` the
                # body keeps from it.
                lead = max(_furniture_lead(b, lines_by_block) for b in groups[0])
                section.header_distance = Pt(round(max(
                    0.0, min(b["bbox"][1] for b in groups[0]) - lead), 2))
            else:
                # The foot of the part's LAST box is the last group's
                # ink bottom; a trailing paragraph is the 1pt under it.
                section.footer_distance = Pt(round(max(
                    0.0, page_height - previous_bottom - trailing), 2))


def _set_word_columns(section, widths, gutter: float) -> None:
    """Configure one or two native Word columns on ``section``."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    if len(widths) not in (1, 2):
        raise ValueError("docx-layout supports one or two Word columns")

    sect_pr = section._sectPr
    matches = sect_pr.xpath("./w:cols")
    if matches:
        cols = matches[0]
    else:
        cols = OxmlElement("w:cols")
        sect_pr.insert_element_before(
            cols,
            "w:formProt",
            "w:vAlign",
            "w:noEndnote",
            "w:titlePg",
            "w:textDirection",
            "w:bidi",
            "w:rtlGutter",
            "w:docGrid",
            "w:printerSettings",
            "w:sectPrChange",
        )

    for child in list(cols):
        if child.tag == qn("w:col"):
            cols.remove(child)
    for name in ("w:num", "w:equalWidth", "w:space"):
        cols.attrib.pop(qn(name), None)

    cols.set(qn("w:num"), str(len(widths)))
    if len(widths) == 1:
        cols.set(qn("w:equalWidth"), "1")
        return

    cols.set(qn("w:equalWidth"), "0")
    cols.set(qn("w:space"), str(round(gutter * 20)))
    for width in widths:
        column = OxmlElement("w:col")
        column.set(qn("w:w"), str(round(float(width) * 20)))
        column.set(qn("w:space"), str(round(gutter * 20)))
        cols.append(column)


def _add_column_break(document):
    """Add and return a paragraph containing a native Word column break.

    Zero-height, deliberately. A `w:br w:type="column"` splits the
    paragraph that carries it: what precedes it stays in the old column,
    and the REMAINDER -- here nothing at all -- opens the new one. At
    Word's document defaults (`w:after="200"`, `w:line="276"`) that empty
    remainder still claims a full 1.15x line plus 10pt at the TOP of the
    new column, so every right-hand column began about one row below its
    left-hand neighbour. On `tes2` the two side-by-side transcript tables
    share a top edge in the source (both y=327.9 in the IR) and rendered
    16.9pt apart.

    `Pt(1)` rather than `Pt(0)`: a zero line height is not a value Word
    honours, and the exact rule is what stops the line growing back with
    whatever font the reader substitutes.
    """
    from docx.enum.text import WD_BREAK
    from docx.shared import Pt

    paragraph = document.add_paragraph()
    paragraph.add_run().add_break(WD_BREAK.COLUMN)
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    fmt.line_spacing = Pt(1)
    return paragraph


def _stream_table_inputs(pack, page_number: int, table_index: list[dict]) -> list[dict]:
    """Load page-local stream candidates that have optional v4 geometry."""
    candidates = []
    for entry in table_index:
        if entry.get("strategy") != "stream" or entry.get("page") != page_number:
            continue
        table_id = entry.get("id")
        if not table_id or entry.get("bbox") is None:
            continue
        cells = pack.table_cells(table_id)
        if cells is None:
            continue
        try:
            rows = pack.table_rows(table_id)
        except DockitError:
            rows = []
        candidates.append({**entry, "rows": rows, "cells": cells})
    return candidates


def _sub_block(block: dict, lines: list[dict]) -> dict:
    """`block` with its bbox shrunk to the extent of `lines`.

    A block that is only partly a key/value grid is emitted in up to
    three pieces, and every downstream measurement -- indent, alignment,
    the gap to the next thing -- is taken from a bbox. Handing each piece
    the whole block's bbox would place it by the extent of text that is
    no longer with it: on `tes2` page 2 the trailing date, which occupies
    x 368..496, would be indented and centred as though it still spanned
    the block's full 36..561.
    """
    return {**block,
            "bbox": [min(line["bbox"][0] for line in lines),
                     min(line["bbox"][1] for line in lines),
                     max(line["bbox"][2] for line in lines),
                     max(line["bbox"][3] for line in lines)]}


def _leading_table_lead(item, kv_by_block: dict,
                        decorations: dict[str, dict]) -> float:
    """`table_lead` for the table `item` STARTS with, else 0.

    Only the first thing an item emits can owe the gap above the item,
    and only a table whose first row is sized by its own cell paragraph
    owes it at all. So this answers zero for an image; for a grid
    `_emit_table` writes, whose rows carry their own measured `trHeight`
    and place their ink inside it; for a boxed block, whose one row is
    the BOX's height with the text centred in it; and for a block whose
    key/value run has prose above it, because then the first thing
    emitted is a paragraph and a paragraph gives its own lead back
    through `space_before`.

    The two that do owe it are the key/value grid and the columnar one,
    which set their cells at `line_spacing_value`'s exact points for the
    reason that function documents.

    Read here rather than inside those emitters because the gap is spent
    before either is called -- and, on a page laid out in native columns,
    spent by `lead_gap_as_spacer` one branch earlier still. `tes8`'s two
    biodata grids are reached only that way, and subtracting the lead at
    the branch that usually carries it left them 4.06pt low with the fix
    apparently applied. `tes5`'s grade legend comes through the ordinary
    branch and was 2.60pt low for the plainer reason that the columnar
    grid had never been asked for its lead at all.

    The gates below are `_render_ir_column`'s own dispatch, in its order,
    and have to stay that way: what this answers for must be what that
    emits.
    """
    if item.kind != "paragraph":
        return 0.0
    block = item.payload.get("block") or {}
    source_id = item.payload.get("source_block_id", block.get("id"))
    is_split = block.get("id") != source_id
    lines = list(item.payload.get("lines", ()))
    if not lines:
        return 0.0
    if not is_split and source_id in kv_by_block:
        start, stop = kv_by_block[source_id]["span"]
        run = lines[start:stop]
        if start or not run:
            return 0.0
        return table_lead(cell_line_spacing(_sub_block(block, run), run), run)
    deco = decorations.get(source_id, {})
    if not is_split and deco.get("box_bbox") is not None:
        return 0.0
    if source_id in kv_by_block or deco.get("underline") is not None:
        return 0.0
    if columnar_groups(lines) is None:
        return 0.0
    return table_lead(cell_line_spacing(block, lines), lines)


def _leading_lead(item, kv_by_block: dict, decorations: dict[str, dict]) -> float:
    """How far above its first ink the box of the first thing `item`
    emits stands: `_leading_table_lead` for a grid, and for a plain
    paragraph `exact_line_lead` on the spacing `_emit_paragraph` will
    set -- the lead that function gives back through `space_before`,
    which it cannot when the paragraph is the first in a frame cell
    flowing from the band's own top: the gap is zero, the clamp holds,
    and the ink lands `lead` low. `tes12`'s two-line 'SKS ... Huruf / T
    P' header, 14.15pt exact lines over 23.1pt of ink, stood 5.2pt low
    in its frame and took the body under it down with it.
    """
    table_lead_pt = _leading_table_lead(item, kv_by_block, decorations)
    if table_lead_pt:
        return table_lead_pt
    if item.kind != "paragraph":
        return 0.0
    block = item.payload.get("block") or {}
    lines = list(item.payload.get("lines", ()))
    if not lines:
        return 0.0
    source_id = item.payload.get("source_block_id", block.get("id"))
    if source_id in kv_by_block:
        return 0.0
    if decorations.get(source_id, {}).get("box_bbox") is not None:
        return 0.0
    if (decorations.get(source_id, {}).get("underline") is None
            and columnar_groups(lines) is not None):
        return 0.0
    size = (block.get("font") or {}).get("size")
    rows = side_by_side_rows(lines, size)
    bboxes = [_row_bbox(row) for row in rows]
    groups = paragraph_line_groups([{"bbox": b} for b in bboxes], size,
                                   block.get("reference_pitch"))
    first = bboxes[:len(groups[0])] if groups else bboxes
    return exact_line_lead(line_spacing_value(infer_spacing(first, size), size),
                           first)


# How much of the SHORTER of an image and a text block must lie in the
# other's vertical band before the two count as printed side by side.
# The evidence is the letterhead on `tes8` page 1: the seal at y
# 57.7-127.2 with 'UNIVERSITAS PASUNDAN' at y 61.4-76.5 and the address
# block at y 87.9-121.2 -- each text block's band lies ENTIRELY inside
# the seal's, so both score 1.00. The counter-example is `tes3` page 1,
# where a logo at y 34.0-90.7 shares 5.5pt of band with an 8.0pt header
# line at y 31.5-39.5 that runs the full width of the page: 0.68, below
# the bar. Measured against the shorter of the two so a tall address
# column beside a small logo still reads as one row.
IMAGE_ROW_BAND_OVERLAP = 0.8


def _beside_image(image, item) -> bool:
    """Is `item` a text block printed BESIDE `image`, not above or below it?

    Two tests, and both must hold. Vertically the pair must share a band
    -- that is what makes them one row rather than two entries in a flow,
    and it is the test that keeps every stacked masthead logo
    (`tes.pdf`: image ending at y 75.8, title starting at y 99.9, no
    overlap at all) on the ordinary centred-paragraph path it has always
    taken. Horizontally the two must not overlap: a page-wide header line
    that crosses a logo's band runs THROUGH it in x and is not beside it.

    Disjointness is the whole horizontal test. It used to be the IR's
    `COLUMN_GUTTER_MIN_PT` (12pt), which answers a different question --
    how wide a blank strip must be before it divides a text flow into two
    columns -- and a logo with text beside it is not two text columns, it
    is one row. The borrowed bar cost `tes10` page 1 its university
    crest: the crest ends at x 138.72 and the address block begins at
    140.94, so they share 100% of the crest's band and clear each other
    by 2.22pt, and the crest was stacked ABOVE the masthead instead of
    printed beside it, pushing the whole page down by its full height.

    Every image/paragraph pair in the corpus that shares any band at all
    is one of four: `tes10`'s crest at +2.22pt, `tes8`'s seal at +154.85
    and +26.82 (both already drawn as a row), and `tes3`'s logo against a
    page-wide header line at -300.47, which overlaps it outright. The
    12pt bar separated none of them that the band test had not already
    settled -- only the crest, which it got wrong.

    Only a paragraph qualifies as the partner. A table beside a logo is
    imaginable but unattested, and a second image beside the first would
    need a frame with two picture cells; both are left on the existing
    path rather than guessed at. The ANCHOR may be an image or a table:
    `tes12` page 2's grade legend is a lattice table at x 28.4-238.1, y
    300.5-430.4 with the whole signature block standing to its right
    inside that band, and a 130pt table with text beside it is the
    seal-beside-a-title shape exactly -- `_image_rows` reads both.
    """
    if item.kind != "paragraph":
        return False
    ix0, itop, ix1, ibottom = image.bbox
    bx0, btop, bx1, bbottom = item.bbox
    overlap = min(ibottom, bbottom) - max(itop, btop)
    shorter = min(ibottom - itop, bbottom - btop)
    if shorter <= 0 or overlap < shorter * IMAGE_ROW_BAND_OVERLAP:
        return False
    return max(bx0 - ix1, ix0 - bx1) > 0


# What may anchor a row of text standing beside it: a picture, or a table
# -- see `_beside_image`. A paragraph anchors nothing here; two paragraphs
# abreast are `_band_rows`' shape.
ROW_ANCHOR_KINDS = frozenset({"image", "table"})


def _image_rows(items, extent=None) -> dict[int, dict]:
    """`{first item index: row}` for every image or table that text
    stands beside on ONE side: the `_band_rows` rows of exactly one
    anchor column (`ROW_ANCHOR_KINDS`, a single item) with every other
    column to its left or every other to its right.

    A row is `{"image", "partners", "image_first", "indices", "bbox"}`,
    keyed by the SMALLEST index it covers so the caller's loop meets it
    where the row starts, whichever of the anchor and the text sorts
    first. `"image"` is the anchor item whatever its kind -- a table
    anchors a row in exactly the picture's place. The shape has its own
    emitter (`_emit_image_row`) because its boundary belongs at the
    anchor's own edge, not at a gutter's midpoint: a seal's cell is the
    seal's own column.

    Any other band -- a picture between two texts, four logos with a
    motto between them (`holdout24`) -- is `_band_rows`' own row, and
    the anchor-and-partners reading once carved two rows out of the
    latter (the right-hand logo with the motto, the other three logos
    alone) and set the band twice over.
    """
    rows: dict[int, dict] = {}
    for first, row in _band_rows(items, extent=extent).items():
        anchors = [i for i, col in enumerate(row["columns"])
                   if len(col) == 1 and col[0].kind in ROW_ANCHOR_KINDS]
        if len(anchors) != 1 or len(row["columns"]) < 2:
            continue
        at = anchors[0]
        if at not in (0, len(row["columns"]) - 1):
            continue
        image = row["columns"][at][0]
        partners = [item for i, col in enumerate(row["columns"]) if i != at
                    for item in col]
        order = {id(item): index for index, item in enumerate(items)}
        rows[first] = {
            "image": image,
            "partners": tuple(sorted(partners, key=lambda item: order[id(item)])),
            "image_first": at == 0,
            "indices": row["indices"],
            "bbox": row["bbox"],
        }
    return rows


# What may partner in a row of items the source printed abreast: text,
# tables, and the images `_image_rows` (which runs first) left behind --
# a photo BETWEEN two signatures, which that function declines.
ROW_PARTNER_KINDS = frozenset({"paragraph", "table", "image"})


# Two row partners share a band when their overlap is at least this
# much -- a line's worth -- as well as when it is `IMAGE_ROW_BAND_OVERLAP`
# of the shorter. The ratio alone is the right test between two lines
# of text; between a photo frame 68pt tall and a table whose top 27pt
# stands beside it (`holdout30`) it says "no band", and the table goes
# under the frame's foot. A stacked pair never reaches it: text set one
# under the other overlaps by a point or two at most.
BAND_OVERLAP_MIN_PT = 12.0


def _share_band(first, second) -> bool:
    """Do two row partners' extents stand on one band -- overlapping by
    `IMAGE_ROW_BAND_OVERLAP` of the shorter, or by `BAND_OVERLAP_MIN_PT`?
    `first` and `second` are `(kind, bbox)` pairs."""
    (first_kind, first_box), (second_kind, second_box) = first, second
    if (first_kind not in ROW_PARTNER_KINDS
            or second_kind not in ROW_PARTNER_KINDS):
        return False
    overlap = min(first_box[3], second_box[3]) - max(first_box[1], second_box[1])
    shorter = min(first_box[3] - first_box[1], second_box[3] - second_box[1])
    return shorter > 0 and (overlap >= shorter * IMAGE_ROW_BAND_OVERLAP
                            or overlap >= BAND_OVERLAP_MIN_PT)


def _band_rows(items, skip=frozenset(), extent=None) -> dict[int, dict]:
    """`{first item index: row}` for every set of two or more items of
    one column the source printed abreast.

    A row is `{"columns", "indices", "bbox"}` (see the end of this note).
    Band-sharing is the whole test (`_share_band`, transitive): which
    items stand on one band, wherever reading order put them and however
    tall they are. The two things the earlier pair-and-run detectors
    demanded, and were wrong to, both cost the page a partner's full
    height when they failed: consecutiveness -- `holdout10` page 1's
    signature grid arrives as [right title, right name, left title, left
    name], so no two partners are neighbours -- and a band no taller
    than `SHORT_SECTION_MAX_HEIGHT_PT` -- `holdout13` page 2's two-line
    names (25.6pt) were set one under the other and spilled the page.
    That constant guards a different choice, native columns against a
    1x2 table for a SHORT section; a table row holds a tall cell as
    well as a short one.

    Members that overlap in x are one COLUMN of the row, stacked in y
    order in one cell: `holdout10`'s right-hand signature is one block
    104pt tall and its left-hand one two blocks ('Plt. Direktur,' and
    the name 64pt under it), each on a band with the right block but
    not with each other; the cell flows the pair, so the name keeps its
    gap. Columns that overlap in x -- a page-wide line crossing a pair
    -- are no row at all, and the band stays in the flow: a cell
    boundary cannot be drawn through an item. Indices in `skip` belong
    to an image row already and never join.

    `extent(item)` is the box an item is measured by, its own bbox when
    None: a boxed paragraph is as tall as its box (`holdout30`'s photo
    frame, 68pt around a 16pt caption), and that is the band it shares.

    A row is `{"columns", "indices", "bbox"}`: `columns` a tuple of
    item tuples, columns by x and each column's items by y; `bbox` the
    union of the members' extents.
    """
    if extent is None:
        def extent(item):
            return item.bbox
    boxes = {index: tuple(extent(item)) for index, item in enumerate(items)}
    candidates = [index for index, item in enumerate(items)
                  if index not in skip and item.kind in ROW_PARTNER_KINDS]

    def shares(first, second) -> bool:
        return _share_band((items[first].kind, boxes[first]),
                           (items[second].kind, boxes[second]))

    rows: dict[int, dict] = {}
    for members in _band_groups(candidates, shares):
        if len(members) < 2:
            continue
        row = _abreast(members, items, boxes)
        if row is None:
            # A row that fails may be a real one with a bridge on it:
            # see `_bridges`. What is left is grouped again; the
            # bridges themselves stay in the flow.
            bridges = _bridges(members, boxes, shares)
            if not bridges:
                continue
            for rest in _band_groups(
                    [index for index in members if index not in bridges],
                    shares):
                row = _abreast(rest, items, boxes) if len(rest) >= 2 else None
                if row is not None:
                    rows[min(rest)] = row
            continue
        rows[min(members)] = row
    return dict(sorted(rows.items()))


def _band_groups(candidates, shares) -> list[list[int]]:
    """`candidates` (indices) partitioned by band-sharing, transitively:
    every group in first-index order, each group's indices ascending."""
    parent = {index: index for index in candidates}

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for position, first in enumerate(candidates):
        for second in candidates[position + 1:]:
            if shares(first, second):
                parent[root(second)] = root(first)
    groups: dict[int, list[int]] = {}
    for index in candidates:
        groups.setdefault(root(index), []).append(index)
    return list(groups.values())


def _abreast(members, items, boxes) -> dict | None:
    """The `_band_rows` row `members` make, or None when they are not
    one: fewer than two x-columns, or columns that overlap."""
    columns = _x_columns(members, boxes)
    if len(columns) < 2:
        return None
    edges = [(min(boxes[i][0] for i in col), max(boxes[i][2] for i in col))
             for col in columns]
    # Strictly overlapping columns are no row; two lattice tables
    # that share their ruling at one x (`tes.pdf`'s two halves of a
    # transcript, 31-309 and 309-587) touch, and are.
    if any(a[1] > b[0] for a, b in zip(edges, edges[1:])):
        return None
    return {
        "columns": tuple(tuple(items[i] for i in col) for col in columns),
        "indices": tuple(sorted(members)),
        "bbox": (edges[0][0], min(boxes[i][1] for i in members),
                 edges[-1][1], max(boxes[i][3] for i in members)),
    }


def _bridges(members, boxes, shares) -> set[int]:
    """Members of a failed band group that only joined it by touching
    ONE other member, while standing across members they share no band
    with.

    An ijazah's signature row (job fc3c8d6b) is a real row: 'DEAN', its
    QR and its signer at x 70-312, a stamp and the photo over it at
    390-512, 'RECTOR', its QR and its signer at 573-786. But the stamp
    is a PDF annotation whose box carries transparent padding up to
    y 445, and that padding overlaps the paragraph above it ('with all
    rights ... / Awarded in Kolaka ...', x 226-710, y 426-459) by 14pt
    -- past `BAND_OVERLAP_MIN_PT`. The paragraph joins the group, spans
    every column, and the whole group reads as one column: no row, and
    the nine items were set one under another, onto a second page.

    That paragraph shares a band with the stamp alone, and lies across
    the photo, 'RECTOR' and its signer, which it shares none with: it
    is no member of the row, it is the line above it. A member that
    shares bands with two or more others is the row's own, however
    wide; so is one that crosses nothing it does not share a band with.
    """
    bridges: set[int] = set()
    for index in members:
        others = [other for other in members if other != index]
        partners = [other for other in others if shares(index, other)]
        if len(partners) != 1:
            continue
        crossed = [other for other in others
                   if other not in partners
                   and boxes[other][0] < boxes[index][2]
                   and boxes[index][0] < boxes[other][2]]
        if crossed:
            bridges.add(index)
    return bridges


def _item_extent(item, decorations: dict[str, dict]) -> tuple:
    """The box a row detector measures `item` by: its bbox, widened to
    the box `classify_decorations` drew around it when there is one --
    a boxed paragraph stands as tall as its frame."""
    if item.kind != "paragraph":
        return item.bbox
    deco = decorations.get(item.payload["block"].get("id"))
    box = deco.get("box_bbox") if deco else None
    if not box:
        return item.bbox
    return (min(item.bbox[0], box[0]), min(item.bbox[1], box[1]),
            max(item.bbox[2], box[2]), max(item.bbox[3], box[3]))


def _x_columns(members, boxes) -> tuple[tuple[int, ...], ...]:
    """`members` (indices) grouped into columns: items whose x-ranges
    overlap (transitively) share one, columns ordered by x and each
    column's items by top."""
    ordered = sorted(members, key=lambda i: boxes[i][0])
    columns: list[list[int]] = []
    reach = None
    for index in ordered:
        if columns and boxes[index][0] < reach:
            columns[-1].append(index)
            reach = max(reach, boxes[index][2])
        else:
            columns.append([index])
            reach = boxes[index][2]
    return tuple(tuple(sorted(col, key=lambda i: boxes[i][1]))
                 for col in columns)


def _emit_abreast_row(document, pack, row, border_rules, kv_by_block,
                      kv_box_by_block, decorations, *, left: float,
                      right: float, overhang: float = 0.0) -> None:
    """N paragraphs abreast as one borderless 1xN row.

    `_open_column_frame` with the boundaries at the gutter midpoints --
    partners carry their own `w:ind` from their cell, so the boundary is
    free to sit where it is honest -- and, when the last partner's ink
    reaches the column's edge, the frame runs on by `overhang` into the
    page margin, the room a key/value value column takes for the same
    reason. Every cell flows from the band's top less the tallest first
    lead (`_short_band_lead`), so the lower-starting partners keep their
    offset as `space_before`.
    """
    columns = _row_columns(row)
    boundaries = [(a.bbox[2] + b.bbox[0]) / 2.0 for a, b in zip(columns, columns[1:])]
    if _takes_overhang(columns[-1], right):
        right += max(0.0, overhang)
    table_row, edges = _open_column_frame(document, boundaries, left, right)
    band_top = row["bbox"][1] - _short_band_lead(columns, kv_by_block, decorations)
    for cell, column, cell_edges in zip(table_row.cells, columns, edges):
        _render_ir_column(
            cell, pack, column, border_rules, kv_by_block, kv_box_by_block,
            decorations, cell_edges, band_top, (left + right) / 2.0,
            confined=True,
        )


def _emit_paragraph_row(document, pack, row, border_rules, kv_by_block,
                        kv_box_by_block, decorations, *, left: float,
                        right: float, overhang: float = 0.0) -> None:
    """Two paragraphs abreast, as the short two-column band they are.

    `_emit_short_two_columns` is the container -- one borderless 1x2
    row, each cell flowing from the band's top so the lower-starting
    partner keeps its offset as `space_before` -- and each partner is a
    one-item column of it. Two things differ from a band that holds a
    nested table, and for `_emit_image_row`'s reason: the partners are
    paragraphs, which carry their own `w:ind` from the cell, so the
    boundary is free to sit where it is honest -- the gutter's midpoint
    -- and when the right partner's ink reaches the column's edge the
    frame runs on by `overhang`, into the page's right margin, exactly
    as a key/value table's value column does when the values end at
    the edge. Both are room, and room is what a centred paragraph's box
    is made of: `_centre_indents` trims it symmetrically about the
    source axis, so it is twice the SHORTER distance from the axis to a
    cell edge, and with the boundary at the partner's own x0 and the
    cell ending at the margin its ink defines that was the ink itself.
    `tes12` page 2's 'Ketua Jurusan Keperawatan' wrapped in every face
    but the source's.
    """
    first, second = columns = _row_columns(row)
    if _takes_overhang(second, right):
        right += max(0.0, overhang)
    _emit_short_two_columns(
        document, pack, columns, border_rules, kv_by_block, kv_box_by_block,
        decorations, left=left, right=right,
        boundary=(first.bbox[2] + second.bbox[0]) / 2.0)


def _takes_overhang(column, right: float) -> bool:
    """Does a row's last column take the room past `right`? Only text
    whose ink reaches the edge: a paragraph's box is what wraps it, and
    the margin is room. A table writes its own grid at the source's
    width and needs none -- and a frame widened into the margin for it
    is a grid wider than the text column (`tes.pdf`'s two transcript
    halves, the right one ruled to the margin)."""
    return (column.bbox[2] >= right - ALIGN_TOL
            and all(item.kind == "paragraph" for item in column.items))


def _row_columns(row) -> tuple:
    """A `_band_rows` row's columns as `LayoutColumn`s, each the union
    box of its stacked items."""
    from .layout_ir import LayoutColumn

    return tuple(
        LayoutColumn(bbox=(min(i.bbox[0] for i in col), min(i.bbox[1] for i in col),
                           max(i.bbox[2] for i in col), max(i.bbox[3] for i in col)),
                     items=tuple(col))
        for col in row["columns"])


def _emit_image_row(document, pack, row, border_rules, kv_by_block,
                    kv_box_by_block, decorations, *, left: float,
                    right: float, page_center: float,
                    overhang: float = 0.0) -> float:
    """One image and the text beside it, as a single borderless 1x2 row.

    Same container, and for the same reason, as `_emit_column_beside_box`
    and `_emit_signature_frame`: two things the source printed abreast
    cannot be two entries in a flow, because a flow is exactly the thing
    that puts one under the other. `_open_column_frame` supplies the
    frame, with the boundary at the IMAGE's own outer edge: its x1 when
    the picture is the left-hand cell, its x0 when it is the right-hand
    one. The image cell is the image's own column and nothing more, and
    the gutter belongs to the TEXT cell.

    That is the opposite of `_open_two_column_frame`'s rule, and
    deliberately. There the gutter goes to the left cell because the
    right cell holds a nested TABLE, which `_emit_table` writes no indent
    for -- the cell boundary IS where it starts, so the boundary has to
    be the table's own left edge. Here the right cell holds paragraphs,
    which carry their own `w:ind` measured from the cell, so the blank
    gutter is reproduced by the indent either way and the boundary is
    free to sit where it is honest. Taking the partner's left edge
    instead cost real width: on `tes8` the seal ends at x 90.8 and the
    nearest address line starts at x 117.62, so its 68.05pt column was
    declared 103.05pt -- 51% wider than the picture in it -- and the
    text column lost the same 26.8pt it had no use for.

    Each cell then carries its own drop from the row's top through the
    machinery that already exists: a separator ahead of the picture, and
    `_render_ir_column`'s `flow_top` for the text, so a title level with
    the middle of a seal stays level with it.
    """
    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.shared import Pt

    from .layout_ir import LayoutColumn

    image = row["image"]
    partners = row["partners"]
    text_bbox = (min(item.bbox[0] for item in partners),
                 min(item.bbox[1] for item in partners),
                 max(item.bbox[2] for item in partners),
                 max(item.bbox[3] for item in partners))
    row_top = row["bbox"][1]
    boundary = image.bbox[2] if row["image_first"] else image.bbox[0]

    table_row, edges = _open_column_frame(document, [boundary], left, right)
    table_row.height = Pt(max(1.0, row["bbox"][3] - row_top))
    table_row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST

    image_index = 0 if row["image_first"] else 1
    image_cell = table_row.cells[image_index]
    text_cell = table_row.cells[1 - image_index]

    # A rule under the text that runs on under the picture too -- the
    # line a letterhead draws across the page below both -- is not the
    # text paragraph's border (a cell wide, so it stopped at the picture's
    # edge) but the row's: every cell takes it as a bottom border at the
    # row's own bottom (the row is not grown: the gap to the next block is
    # already measured from the row's bbox), and the paragraph keeps no
    # underline of its own. Doubled when the source doubled it.
    decorations, row_rule = _lift_row_rule(decorations, partners, text_bbox, left, right)
    gap = round(image.bbox[1] - row_top, 2)
    if gap > 0:
        _emit_table_separator(image_cell, gap)
    if image.kind == "table":
        # The legend on `tes12` page 2. `_emit_table` writes no `tblInd`
        # -- in the page flow it stands at the section margin -- but
        # here the cell's left edge is known, and the table's own x0 is
        # 25.5pt inside it: the page's margin is set by the 1pt
        # 'Powered by TCPDF' line at x 2.8, not by the legend.
        _emit_table(image_cell, pack, image.payload["block"], border_rules)
        if image_cell.tables:
            _set_table_indent(image_cell.tables[-1],
                              image.bbox[0] - edges[image_index][0])
    else:
        _emit_image(image_cell, pack, image.payload["image"],
                    origin=edges[image_index][0])

    _render_ir_column(
        text_cell, pack, LayoutColumn(bbox=text_bbox, items=partners),
        border_rules, kv_by_block, kv_box_by_block, decorations,
        edges[1 - image_index], row_top, page_center, confined=True,
        # Past the text cell's right edge lies whatever lay past the
        # column's, when the text is the right-hand cell.
        overhang=overhang if image_index == 0 else 0.0,
    )
    # A cell must end in a paragraph, so `python-docx` appends an empty
    # one after any nested table the text cell ends with -- at Word's
    # defaults ~22pt of line and space-after holding the row open under
    # it. Sized like a separator instead, exactly as
    # `_emit_signature_frame` does for the same paragraph.
    trailing = text_cell.paragraphs[-1] if text_cell.paragraphs else None
    previous = None if trailing is None else trailing._element.getprevious()
    if (trailing is not None and not trailing.runs and previous is not None
            and previous.tag.endswith("}tbl")):
        fmt = trailing.paragraph_format
        fmt.space_before = Pt(0)
        fmt.space_after = Pt(0)
        fmt.line_spacing = Pt(1)
    if row_rule is None:
        return 0.0
    for cell in table_row.cells:
        _set_cell_borders(cell, {"bottom": row_rule["width"]},
                          {"bottom": row_rule["style"]})
    # A cell border is drawn below the row and adds its own thickness to
    # it (three bands for a double), which the source's gap to the next
    # block already contains: the caller takes it off that gap. `tes8`
    # drifted 2.3pt down the page before this was returned.
    bands = 3 if row_rule["style"] == "double" else 1
    return bands * border_eighths(row_rule["width"]) / 8.0


def _lift_row_rule(decorations: dict, partners, text_bbox, left: float,
                   right: float) -> tuple[dict, dict | None]:
    """The underline of a partner block that spans the whole image row,
    taken off that block: `(decorations without it, rule)` or
    `(decorations, None)`. The rule is the row's when it covers most of
    the row's width and reaches past the text's own extent by more than
    `ALIGN_TOL` -- a rule that ends where the text does is the text's.
    `width`/`style` are what `_set_cell_borders` needs: the double
    border's size is a third of the pair's outer span, as
    `_apply_decorations` sizes it."""
    for item in partners:
        payload = getattr(item, "payload", None)
        block = payload.get("block") if isinstance(payload, dict) else None
        block_id = block.get("id") if isinstance(block, dict) else None
        deco = decorations.get(block_id) if block_id else None
        if not deco or deco.get("underline") is None or deco.get("underline_bbox") is None:
            continue
        rx0, _rtop, rx1, _rbottom = deco["underline_bbox"]
        if rx1 - rx0 < (right - left) * SPAN_FRACTION:
            continue
        if rx0 > text_bbox[0] - ALIGN_TOL and rx1 < text_bbox[2] + ALIGN_TOL:
            continue
        rest = {k: v for k, v in deco.items()
                if k not in ("underline", "underline_bbox", "underline_double", "double_span")}
        lifted = {**decorations, block_id: rest}
        width = deco["underline"]
        style = "single"
        if deco.get("underline_double"):
            style = "double"
            if deco.get("double_span"):
                width = deco["double_span"] / 3.0
        return lifted, {"bbox": list(deco["underline_bbox"]), "width": width, "style": style}
    return decorations, None


def _render_ir_column(
    document,
    pack,
    column,
    border_rules: list[dict],
    kv_by_block: dict[str, dict],
    kv_box_by_block: dict[str, dict],
    decorations: dict[str, dict],
    render_bounds: tuple[float, float],
    flow_top: float,
    page_center: float,
    confined: bool = False,
    slack: float = 0.0,
    lead_gap_as_spacer: bool = False,
    overhang: float = 0.0,
    paragraph_index: list | None = None,
) -> None:
    """Render one IR column through the existing native Word emitters.

    `confined` says the bounds are a real container -- a table cell or a
    native Word column narrower than the page -- rather than the page's
    own text column. Only then may a key/value table be clamped to them;
    see `_emit_kv_table`.

    `slack` is how much wider the Word column really is than
    `render_bounds` -- see `native_column_widths`. Every inference here
    still runs against the measured bounds; only `_emit_paragraph` sees
    the slack, to hand it back as a right indent where the alignment
    needs the measured edge.

    `lead_gap_as_spacer`: the gap from `flow_top` down to the FIRST item
    is a spacer paragraph, not the item's own `space_before`. For the
    first column of a native two-column section that is the only way
    the gap survives: LibreOffice hoists the section's first paragraph's
    space-before onto the section itself, so it moves BOTH columns (a
    left column 20pt down and a right one 40pt down rendered 20 and 60,
    measured), and at the top of a new page it drops it outright -- on
    `tes6` page 2 'Nama Mahasiswa' lost its 11.3pt and sat a row above
    ': Mr. Joel Denesik PhD'. A spacer is an ordinary paragraph and is
    laid out where it stands: with one, the same two probes rendered 20
    and 40, and the `tes6` label its 11.3pt down. The right column's
    first paragraph is not the section's first, and its `space_before`
    is honoured as written, so it is left alone.

    `overhang` is the blank room past `render_bounds[1]` -- the page's
    right margin, or the slack -- that a key/value table's value column
    may take when the measured values end at the edge; see
    `_emit_kv_table`.

    `paragraph_index` collects ``(source bbox, paragraph)`` for every
    top-level paragraph this column emits, so a graphics box the source
    printed BESIDE the flow can be hung off the paragraph it belongs to
    instead of off the page -- see `_anchor_frame`. Only the page's own
    flow passes one; a column rendered inside a table cell does not,
    because an anchor inside a cell is a different positioning question
    in every reader (the same reason `_first_body_paragraph` is
    top-level only).
    """
    prev_block = {"bbox": [render_bounds[0], flow_top, render_bounds[1], flow_top]}
    prev_emitted_table = False
    column_bounds = list(render_bounds)
    # Images the source printed BESIDE text, not above it, leave the flow
    # as whole rows -- see `_image_rows`. Keyed by the first index each
    # row covers, so this loop meets a row where it starts; the rest of
    # its indexes are skipped, having been emitted with it.
    # Items the source printed abreast -- a pair, a run of three, a
    # signature grid whose partners are not even neighbours in reading
    # order, a seal with a masthead beside it -- are `_band_rows`' rows.
    # One anchor with text on one side is the image row's shape and
    # takes its emitter; a pair of columns the pair emitter
    # (`_emit_paragraph_row`, the short two-column band's container);
    # three or more `_emit_abreast_row`.
    def extent(item):
        return _item_extent(item, decorations)

    image_rows = _image_rows(column.items, extent=extent)
    band_rows = {index: row for index, row
                 in _band_rows(column.items, extent=extent).items()
                 if index not in image_rows}
    paragraph_rows = {index: row for index, row in band_rows.items()
                      if len(row["columns"]) == 2}
    abreast_rows = {index: row for index, row in band_rows.items()
                    if len(row["columns"]) > 2}
    consumed = {index for rows in (image_rows, band_rows)
                for row in rows.values() for index in row["indices"]
                if index != min(row["indices"])}
    for index, item in enumerate(column.items):
        if index in consumed:
            continue
        image_row = image_rows.get(index)
        paragraph_row = paragraph_rows.get(index)
        abreast_row = abreast_rows.get(index)
        row = image_row if image_row is not None else (
            paragraph_row if paragraph_row is not None else abreast_row)
        item_bbox = list(item.bbox if row is None else row["bbox"])
        if index == 0 and lead_gap_as_spacer:
            gap = round(max(0.0, infer_gaps(prev_block, {"bbox": item_bbox})
                            - _leading_table_lead(item, kv_by_block,
                                                  decorations)), 2)
            if gap > 0:
                _emit_table_separator(document, gap)
            # The spacer owns the gap now: measure the item from its
            # own top so nothing below adds it a second time.
            prev_block = {"bbox": [render_bounds[0], item_bbox[1],
                                   render_bounds[1], item_bbox[1]]}
        if image_row is not None:
            # A frame is a table, so the gap above it cannot ride on
            # `space_before` and is a separator, as for every other
            # table this function emits.
            gap = infer_gaps(prev_block, {"bbox": item_bbox})
            if prev_emitted_table or gap > 0:
                _emit_table_separator(document, gap)
            border_below = _emit_image_row(
                document, pack, image_row, border_rules, kv_by_block,
                kv_box_by_block, decorations, left=column_bounds[0],
                right=column_bounds[1], page_center=page_center,
                overhang=overhang,
            )
            # The row's bottom border took this much of the gap below.
            item_bbox[3] += border_below
            prev_block = {"bbox": item_bbox}
            prev_emitted_table = True
            continue
        if paragraph_row is not None:
            gap = round(max(0.0, infer_gaps(prev_block, {"bbox": item_bbox})
                            - _short_band_lead(_row_columns(paragraph_row),
                                               kv_by_block, decorations)), 2)
            if prev_emitted_table or gap > 0:
                _emit_table_separator(document, gap)
            _emit_paragraph_row(
                document, pack, paragraph_row, border_rules, kv_by_block,
                kv_box_by_block, decorations, left=column_bounds[0],
                right=column_bounds[1], overhang=overhang,
            )
            prev_block = {"bbox": item_bbox}
            prev_emitted_table = True
            continue
        if abreast_row is not None:
            gap = round(max(0.0, infer_gaps(prev_block, {"bbox": list(abreast_row["bbox"])})
                            - _short_band_lead(_row_columns(abreast_row),
                                               kv_by_block, decorations)), 2)
            if prev_emitted_table or gap > 0:
                _emit_table_separator(document, gap)
            _emit_abreast_row(
                document, pack, abreast_row, border_rules, kv_by_block,
                kv_box_by_block, decorations, left=column_bounds[0],
                right=column_bounds[1], overhang=overhang,
            )
            prev_block = {"bbox": list(abreast_row["bbox"])}
            prev_emitted_table = True
            continue
        if item.kind == "image":
            layered = _layered_images(column.items, index)
            if len(layered) > 1:
                group = [column.items[i] for i in layered]
                consumed.update(layered)
                top = min(image.bbox[1] for image in group)
                group_bbox = [min(image.bbox[0] for image in group), top,
                              max(image.bbox[2] for image in group),
                              top + max(image.bbox[3] - image.bbox[1]
                                        for image in group)]
                gap = infer_gaps(prev_block, {"bbox": group_bbox})
                if gap > 0:
                    _emit_table_separator(document, gap)
                _emit_images_abreast(
                    document, pack, [image.payload["image"] for image in group])
                prev_block = {"bbox": group_bbox}
                prev_emitted_table = False
                continue
            gap = infer_gaps(prev_block, {"bbox": list(item.bbox)})
            if gap > 0:
                _emit_table_separator(document, gap)
            # In a cell the page is not there to centre on: the picture
            # goes at its own x0, as in `_emit_image_row` (an ijazah's QR
            # under 'DEAN', not in the middle of the signer's cell).
            _emit_image(document, pack, item.payload["image"],
                        origin=column_bounds[0] if confined else None)
            prev_block = {"bbox": list(item.bbox)}
            prev_emitted_table = False
            continue

        block = item.payload["block"]
        source_id = item.payload.get("source_block_id", block.get("id"))
        is_split = block.get("id") != source_id
        emits_kv = not is_split and source_id in kv_by_block
        lines = list(item.payload.get("lines", ()))

        # Only the RUN of a key/value block is a grid. Lines before and
        # after it are prose that happens to share a block, and each side
        # is emitted as its own paragraph over its OWN extent -- handing
        # `_emit_paragraph` the whole block's bbox would indent and align
        # those lines by geometry they are not in.
        leading: list[dict] = []
        trailing: list[dict] = []
        if emits_kv:
            start, stop = kv_by_block[source_id]["span"]
            leading, lines, trailing = (lines[:start], lines[start:stop],
                                        lines[stop:])
            block = _sub_block(block, lines)

        # A leading paragraph carries the gap itself through `space_before`,
        # so the separator would double it: the gate is whether a TABLE is
        # the first thing this item emits.
        if (item.kind == "table" or emits_kv) and not leading:
            gap = round(max(0.0, infer_gaps(prev_block, block)
                            - _leading_table_lead(item, kv_by_block,
                                                  decorations)), 2)
            if prev_emitted_table or gap > 0:
                _emit_table_separator(document, gap)

        if item.kind == "table":
            before = len(document.tables)
            _emit_table(document, pack, block, border_rules)
            # `_emit_table` writes no `tblInd`, so the grid stood at the
            # section margin -- right only while the table was the
            # leftmost thing on the page. On holdout19 the masthead image
            # sets the margin at 2.85pt and the transcript's grid, measured
            # from 42.8, rendered 40pt left of the source, its first
            # column on the paper's edge. Same instrument, same origin,
            # as `_emit_kv_table` two branches down. Guarded on a table
            # actually having been added: without cell geometry
            # `_emit_table` falls back to a paragraph.
            if len(document.tables) > before:
                _set_table_indent(document.tables[-1],
                                  block["bbox"][0] - render_bounds[0])
            prev_block = block
            prev_emitted_table = True
            continue

        if emits_kv:
            if leading:
                head = _sub_block(block, leading)
                paragraph = _emit_paragraph(
                    document, head, leading, column_bounds, prev_block,
                    page_center=page_center, slack=slack,
                    paragraph_index=paragraph_index,
                )
                _apply_decorations(paragraph, decorations.get(source_id, {}),
                                   bounds=column_bounds,
                                   block_bbox=head["bbox"])
                # `_emit_paragraph` forces `space_after` to 0 -- one owner
                # per gap -- and a table cannot carry `space_before`, so
                # without this the gap between the prose and the run just
                # disappears.
                head_gap = round(max(0.0, infer_gaps(head, block) - table_lead(
                    cell_line_spacing(block, lines), lines)), 2)
                if head_gap > 0:
                    _emit_table_separator(document, head_gap)
                prev_block = head
            _emit_kv_table(
                document,
                block,
                lines,
                kv_by_block[source_id]["x"],
                kv_box_by_block.get(source_id),
                render_bounds[0],
                render_bounds[1],
                confined,
                overhang=overhang,
            )
            prev_block = block
            prev_emitted_table = True
            if trailing:
                tail = _sub_block(block, trailing)
                _emit_paragraph(
                    document, tail, trailing, column_bounds, prev_block,
                    page_center=page_center, slack=slack,
                    paragraph_index=paragraph_index,
                )
                prev_block = tail
                prev_emitted_table = False
            continue

        deco = decorations.get(source_id, {})
        if not is_split and deco.get("box_bbox") is not None:
            # A table cannot carry `space_before`, so the gap down to
            # the box's top edge is a separator ahead of it, as for
            # every other table this function emits.
            frame = {"bbox": list(deco["box_bbox"])}
            gap = infer_gaps(prev_block, frame)
            if prev_emitted_table or gap > 0:
                _emit_table_separator(document, gap)
            prev_block = _emit_boxed_paragraph(
                document, block, lines, deco["box_bbox"], render_bounds,
                deco["box"])
            prev_emitted_table = True
            continue

        # A borderless grid the source set as prose -- see
        # `columnar_groups`. After the key/value gate, which owns any
        # block with a colon column (a split block's source is checked
        # too: its lines are a piece of a grid, not a grid), and after
        # the box, which is drawn; an underlined block stays a paragraph
        # because the rule rides on `w:pBdr`, which a table cannot carry.
        groups = None
        if source_id not in kv_by_block and deco.get("underline") is None:
            groups = columnar_groups(lines)
        if groups is not None:
            gap = round(max(0.0, infer_gaps(prev_block, block)
                            - _leading_table_lead(item, kv_by_block,
                                                  decorations)), 2)
            if prev_emitted_table or gap > 0:
                _emit_table_separator(document, gap)
            # The right bound is the Word column's real edge, not the
            # measured one: in a native left column `render_bounds[1]`
            # IS the block's widest line, and a grid whose last cell ends
            # there is a box exactly as wide as its own ink -- `tes12`'s
            # 'PRAKTEK KLINIK KEPERAWATAN MEDIKAL BEDAH II' wrapped at
            # 'II' in the source's own face. The half gutter `slack`
            # measures is the column's; a borderless table's empty
            # extra width is exactly what the emitter's docstring asks
            # the room for.
            _emit_columnar_table(document, block, lines, groups,
                                 render_bounds[0], render_bounds[1] + slack,
                                 rules=[r for r in border_rules
                                        if block["bbox"][1] <= r["bbox"][1] <= block["bbox"][3]])
            prev_block = block
            prev_emitted_table = True
            continue

        paragraph = _emit_paragraph(
            document, block, lines, column_bounds, prev_block,
            page_center=page_center, slack=slack,
            paragraph_index=paragraph_index,
            # The page's right margin, past a page-wide or LAST native
            # column's edge (`holdout12`'s right-hand signature name,
            # ink to the page's edge, broke its last word in the
            # source's own face); a left native column's `overhang` is
            # its slack, already inside its Word column, and a cell's
            # text stays in its cell -- a cell is rendered with no
            # overhang at all.
            margin_room=(overhang if not slack else 0.0),
        )
        _apply_decorations(paragraph, deco, bounds=column_bounds,
                           block_bbox=block["bbox"])
        prev_block = block
        prev_emitted_table = False

    _tidy_paragraphs_after_nested_tables(document)


def _tidy_paragraphs_after_nested_tables(container) -> None:
    """Take back the paragraphs python-docx puts after a table in a CELL.

    `_Cell.add_table` appends a bare `<w:p/>` after every table it adds,
    because Word wants a cell to end in a paragraph. At the end of the
    cell that is right, and `_emit_image_row` already sizes that one
    like a separator. In the MIDDLE of a cell it is a paragraph in the
    document's default style -- `pPrDefault` here is 10pt after on a
    1.15 line, some 22pt -- standing between the nested table and
    whatever the column emitted next: on `tes12` page 2 the names
    stood 22pt further under the 'Direktur / Bandung' row than the
    source's 81.7pt, and the NIP row 22pt further again. A paragraph
    with no properties and no runs after a table is that one and only
    that one -- every paragraph this module writes carries its spacing
    -- so it is removed where something follows it, and sized to a
    point where it is the cell's last.

    A Document is not a cell and gets no such paragraph; nothing to do.
    """
    from docx.oxml.ns import qn
    from docx.shared import Pt
    from docx.table import _Cell
    from docx.text.paragraph import Paragraph

    if not isinstance(container, _Cell):
        return
    tc = container._tc
    for element in list(tc):
        if element.tag != qn("w:p") or len(element):
            continue
        previous = element.getprevious()
        if previous is None or previous.tag != qn("w:tbl"):
            continue
        if element.getnext() is not None:
            tc.remove(element)
            continue
        fmt = Paragraph(element, container).paragraph_format
        fmt.space_before = Pt(0)
        fmt.space_after = Pt(0)
        fmt.line_spacing = Pt(1)


def _split_section_at(section, y: float):
    """`(upper, lower)` halves of a two-column `section` at `y`, or None.

    None when a line of text crosses `y` (the rule runs THROUGH a row,
    it is not between two), or when either half would leave a column
    empty (a rule under the last row of one column only is that column's
    business). Both halves keep the section's gutter.
    """
    from .layout_ir import LayoutColumn, LayoutSection, _items_bbox

    upper_columns = []
    lower_columns = []
    for column in section.columns:
        upper = [item for item in column.items if item.bbox[3] <= y]
        lower = [item for item in column.items if item.bbox[1] >= y]
        if len(upper) + len(lower) != len(column.items):
            return None
        if not upper or not lower:
            return None
        upper_columns.append(upper)
        lower_columns.append(lower)

    def build(columns):
        items = [item for column in columns for item in column]
        return LayoutSection(
            bbox=_items_bbox(items),
            columns=tuple(LayoutColumn(bbox=_items_bbox(column),
                                       items=tuple(column))
                          for column in columns),
            gutter=section.gutter)

    return build(upper_columns), build(lower_columns)


def band_rules(sections, rules):
    """The horizontal rules that belong to a two-column BAND, not to a
    block in one of its columns. Returns `(sections, before, used)`:
    `sections` with every band split where a rule crosses it, `before`
    mapping an index into that tuple (`len(sections)` for "after the
    last") to the rules to draw ahead of it, in y order, and `used` the
    rules taken, for the caller to keep from `classify_decorations`.

    `tes12`'s course table is a two-column section -- 'Kode MK / Nama
    Mata Kuliah' over the course rows on the left, 'SKS ... Huruf / T P'
    over their numbers on the right -- ruled the width of the page above
    its header, under its header and (page 2) under its last row. Each
    rule crosses BOTH Word columns, and a paragraph border in one column
    cannot: `classify_decorations` hung the header rule off the right
    column's header and the row rule off the left column's rows, each
    drawn the width of its column only -- and an underlined block
    cannot be a grid, so the three course rows on page 2 stayed a
    paragraph while page 1's forty-two were a table.

    A rule is a band's when it spans the band's width (both ends at or
    beyond the section's, within `ALIGN_TOL`) and lies inside it between
    two rows (`_split_section_at`), or within `UNDERLINE_MAX_GAP` of its
    top or bottom edge AND nearer that edge than the neighbouring
    section's -- a rule 3pt under a one-column paragraph and 9pt above
    the band is that paragraph's underline. A one-column section claims
    nothing here: its own block carries such a rule as `w:pBdr`.
    """
    horizontals = [rule for rule in rules if rule.get("dir") == "h"]
    used: list[dict] = []
    before: dict[int, list[dict]] = {}
    out: list = []

    def y_of(rule) -> float:
        return (rule["bbox"][1] + rule["bbox"][3]) / 2.0

    def spans(rule, section) -> bool:
        rx0, _t, rx1, _b = rule["bbox"]
        return (rx0 <= section.bbox[0] + ALIGN_TOL
                and rx1 >= section.bbox[2] - ALIGN_TOL)

    for index, section in enumerate(sections):
        if len(section.columns) != 2:
            out.append(section)
            continue
        candidates = sorted(
            (rule for rule in horizontals
             if rule not in used and spans(rule, section)), key=y_of)
        top, bottom = section.bbox[1], section.bbox[3]
        previous = sections[index - 1] if index else None
        following = sections[index + 1] if index + 1 < len(sections) else None
        for rule in candidates:
            y = y_of(rule)
            if top - UNDERLINE_MAX_GAP <= y < top and (
                    previous is None
                    or y - previous.bbox[3] > top - y):
                before.setdefault(len(out), []).append(rule)
                used.append(rule)
        parts = [section]
        for rule in candidates:
            y = y_of(rule)
            if rule in used or not top < y < bottom:
                continue
            split = _split_section_at(parts[-1], y)
            if split is None:
                continue
            parts[-1], lower = split
            parts.append(lower)
            before.setdefault(len(out) + len(parts) - 1, []).append(rule)
            used.append(rule)
        out.extend(parts)
        for rule in candidates:
            y = y_of(rule)
            if rule not in used and bottom <= y <= bottom + UNDERLINE_MAX_GAP and (
                    following is None
                    or following.bbox[1] - y > y - bottom):
                before.setdefault(len(out), []).append(rule)
                used.append(rule)
    return tuple(out), before, used


def _emit_band_rule(document, rule: dict, flow_top: float, left: float,
                    right: float) -> float:
    """One band rule as a full-width paragraph whose bottom border IS the
    rule, and the y the flow continues from.

    A 1pt exact line whose foot lands half the stroke above the rule's
    y -- `space_before` covers the drop from `flow_top` -- so the
    border, which Word draws BELOW the paragraph's box, is centred on
    the rule the way the source's stroke is; indented to the rule's own
    extent, so it spans what the source drew and no more; and at the
    rule's own width (`w:sz` in eighths of a point, never under a
    hairline's 2). The flow continues from the stroke's foot, which is
    what the caller is handed. The same border `_apply_decorations`
    writes for a block's underline, on a paragraph of its own because
    no block in a two-column band spans both columns.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    rx0, rtop, rx1, rbottom = rule["bbox"]
    y = (rtop + rbottom) / 2.0
    width = float(rule.get("width") or 0.0)
    stroke = max(0.25, width)
    paragraph = document.add_paragraph()
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(max(0.0, round(y - stroke / 2.0 - flow_top - 1.0, 2)))
    fmt.space_after = Pt(0)
    fmt.line_spacing = Pt(1.0)
    if rx0 - left > 0:
        fmt.left_indent = Pt(round(rx0 - left, 2))
    if right - rx1 > 0:
        fmt.right_indent = Pt(round(right - rx1, 2))
    run = paragraph.add_run()
    run.font.size = Pt(1)
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(border_eighths(width)))
    bottom.set(qn("w:space"), "0")
    bottom.set(qn("w:color"), "auto")
    borders.append(bottom)
    p_pr.insert_element_before(
        borders, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:kinsoku",
        "w:wordWrap", "w:overflowPunct", "w:topLinePunct", "w:autoSpaceDE",
        "w:autoSpaceDN", "w:bidi", "w:adjustRightInd", "w:snapToGrid",
        "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents",
        "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment",
        "w:textboxTightWrap", "w:outlineLvl", "w:divId", "w:cnfStyle",
        "w:rPr", "w:sectPr", "w:pPrChange")
    return round(y + stroke / 2.0, 2)


def _paired_grid_columns(layout_section, page_height: float):
    """Return two label/detail columns for a footer-style paired grid.

    A short signature block is not prose in newspaper columns: its two
    vertically separated rows need to stay together so the labels and names
    share baselines.  Keep the gate geometric and conservative: exactly two
    paragraph items per column, aligned row pairs, a substantial blank signing
    area, and placement in the lower half of the page.
    """
    columns = layout_section.columns
    if len(columns) != 2 or any(len(column.items) != 2 for column in columns):
        return None
    if any(item.kind != "paragraph" for column in columns for item in column.items):
        return None

    ordered = [tuple(sorted(column.items, key=lambda item: item.bbox[1]))
               for column in columns]
    labels = [column[0] for column in ordered]
    details = [column[1] for column in ordered]
    if min(label.bbox[1] for label in labels) <= page_height / 2.0:
        return None
    if not _aligned_signature_rows(labels, details):
        return None
    return tuple(ordered)


def _aligned_signature_rows(labels, details) -> bool:
    """The row gates `_paired_grid_columns` and
    `_boxed_signature_sections` share: the labels start on one line
    band, the names start on one line band, and a signing area at least
    `PAIRED_GRID_GAP_MIN_PT` tall separates every label from its name.
    """
    # One side may carry a date above the signer title while both title
    # stacks finish on the same baseline.  Their tops then differ by one
    # line even though they are the same signature row (the academic
    # transcript shape).  Accept either aligned tops or aligned bottoms;
    # the detail/name row below must still align at its top.
    label_tops_aligned = (
        max(label.bbox[1] for label in labels)
        - min(label.bbox[1] for label in labels) <= ALIGN_TOL)
    label_bottoms_aligned = (
        max(label.bbox[3] for label in labels)
        - min(label.bbox[3] for label in labels) <= ALIGN_TOL)
    if not (label_tops_aligned or label_bottoms_aligned):
        return False
    if (max(detail.bbox[1] for detail in details)
            - min(detail.bbox[1] for detail in details) > ALIGN_TOL):
        return False
    gaps = [detail.bbox[1] - label.bbox[3]
            for label, detail in zip(labels, details)]
    return min(gaps) >= PAIRED_GRID_GAP_MIN_PT


def _boxed_item_deco(item, decorations: dict[str, dict]) -> dict | None:
    """The decoration record carrying a `box_bbox` for `item`, or None.

    Only a whole block owns its box: a `__partN` split of a block is a
    piece of it, and `_render_ir_column` likewise draws a box only on an
    unsplit block.
    """
    if item.kind != "paragraph":
        return None
    block = item.payload["block"]
    source_id = item.payload.get("source_block_id", block.get("id"))
    if block.get("id") != source_id:
        return None
    deco = decorations.get(source_id, {})
    return deco if deco.get("box_bbox") is not None else None


def _boxed_signature_sections(sections, index: int,
                              decorations: dict[str, dict]):
    """A signature block with a photo frame standing between its two
    columns, spread over THREE consecutive IR sections, or None.

    `tes5` page 2 signs off the way `_paired_grid_columns` expects --
    two centred labels on one line band ('Mengetahui / Approved by /
    Rektor / Rector' at x 66.0-152.9, 'Pekanbaru, October 07, 2021 /
    Dekan / Dean' at x 414.7-509.4, both y 328.8-346.7) and two names
    51.5pt below them (y 398.2-406.2) -- but with a 73.7 x 96.4pt
    stroked box around 'Foto / 3x4' at [257.9, 311.8, 331.6, 408.2]
    between the columns. The IR cannot put the boxed block in either
    column, so it reads three sections: a two-column band, the boxed
    block alone, a two-column band. Rendered one after another the
    frame stands BETWEEN the label row and the name row instead of
    beside both, and the names land the frame's full height too low
    (measured: 'Brayan' y 398.2 in the source, 496.7 rendered).

    The gate is the paired grid's, with the box standing in for the
    lower-half-of-page rule -- this block ends at y 408 on an 842pt
    page, and what says "signature block" here is the frame straddling
    both rows, not where on the page it sits:

    - `sections[index]` and `sections[index + 2]` are each two columns
      of exactly one paragraph, and the section between them is one
      unsplit paragraph carrying a `box_bbox` (`classify_decorations`);
    - the box overlaps both bands vertically, or starts within alignment
      tolerance directly below the label band (a frame may deliberately
      clear the signer title by a few points), and its bottom lies below
      the name band's top;
    - the box stands between the columns horizontally: at or right of
      both left-hand items' right edges, at or left of both right-hand
      items' left edges;
    - `_aligned_signature_rows`: the two labels start on one line band,
      the two names on one, and the signing gap is at least
      `PAIRED_GRID_GAP_MIN_PT`.

    Returns `(columns, boxed, deco)`: `columns` in the shape
    `_paired_grid_columns` returns -- `((label, name), (label, name))`
    -- plus the boxed item and its decoration record. `tes2` page 2's
    'Dekan, / Rektor,' pair has no box and stays on its old path.
    """
    if index + 2 >= len(sections):
        return None
    top, middle, bottom = sections[index:index + 3]
    if len(top.columns) != 2 or len(bottom.columns) != 2:
        return None
    if len(middle.columns) != 1 or len(middle.columns[0].items) != 1:
        return None
    if any(len(column.items) != 1
           for band in (top, bottom) for column in band.columns):
        return None
    labels = [column.items[0] for column in top.columns]
    details = [column.items[0] for column in bottom.columns]
    if any(item.kind != "paragraph" for item in labels + details):
        return None
    boxed = middle.columns[0].items[0]
    deco = _boxed_item_deco(boxed, decorations)
    if deco is None:
        return None
    bx0, btop, bx1, bbottom = deco["box_bbox"]
    if btop > top.bbox[3] + ALIGN_TOL or bbottom <= bottom.bbox[1]:
        return None
    if bx0 < max(labels[0].bbox[2], details[0].bbox[2]):
        return None
    if bx1 > min(labels[1].bbox[0], details[1].bbox[0]):
        return None
    if not _aligned_signature_rows(labels, details):
        return None
    return (((labels[0], details[0]), (labels[1], details[1])), boxed, deco)


def _one_paragraph_pair(layout_section) -> bool:
    """Two columns of exactly one paragraph each."""
    return (len(layout_section.columns) == 2
            and all(len(column.items) == 1
                    and column.items[0].kind == "paragraph"
                    for column in layout_section.columns))


def _unboxed_signature_sections(sections, index: int,
                                decorations: dict[str, dict],
                                page_height: float):
    """A signature block with an UNBOXED placeholder standing between
    its two columns, or None. Returns `(columns, middle, last)`:
    `columns` as `((left items...), (right items...))` in reading order,
    each side its labels then its name; `middle` the placeholder item;
    `last` the index of the name section, the last one consumed.

    `tes7` page 1 signs off like `tes5` page 2 but with the photo frame
    drawn by the template engine, not the page: '${fotomhs}' at x
    294.6-352.0, y 458.5-470.5 is one short line with no box, between
    'Rektor' (x 141.9-177.3) and 'Wakil Rektor' (x 611.2-678.8) on the
    same band, y 463.1-475.1; the right column starts a line earlier
    with '${university_city}, ${tglijasah}' (x 570.9-719.7, y
    449.4-461.4). The IR cannot read that row as columns:
    `_classify_row` finds three groups and `_is_column` would refuse
    the right one anyway (the date line and 'Wakil Rektor' start 40.3pt
    apart), so it comes back as ONE column of four items; the second
    label lines 'Rector' / 'Vice Rector' (y 476.6) and the names (y
    552.9) are two-column sections of their own. Rendered in sequence,
    'Rektor' and 'Rector' were 34pt apart and both names fell to page
    2 (source: names y 552.9 on page 1).

    Why the gate reads the raw items of the one-column section rather
    than teaching `_classify_row` to return three groups: a
    three-column row has no consumer. `_detect_sections` merges rows
    into sections by their column boxes, `_builder_section` collapses
    anything but two columns to one, and every writer path takes one
    or two columns; a third shape would touch all of them for one
    pattern, and every other page's IR would have to be shown
    unchanged. This gate, like `_boxed_signature_sections`, reads the
    sections the IR already produces and fires only on the full shape,
    so every other document's IR is the same object as before.

    The shape, on `split_side_by_side` items of `sections[index]` (the
    date line and the placeholder arrive as one block, 'p0001_b26',
    their bands overlapping by 2.9pt):

    - `sections[index]` is one column of paragraphs, none boxed, among
      which exactly ONE item of at most two lines stands clear of every
      other horizontally with items on both sides of it -- the
      placeholder; the boxed gate has already declined this index;
    - the following sections are two columns of one paragraph each:
      zero or more label rows that start within `PAIRED_GRID_GAP_MIN_PT`
      of the band above ('Rector' starts 1.5pt under 'Rektor'), then
      the name band, which does not (66.2pt);
    - every outer item lies wholly left or wholly right of the
      placeholder, and the placeholder's own band lies within the label
      band (458.5-470.5 inside 449.4-486.7);
    - the band starts in the lower half of the page, the rule
      `_paired_grid_columns` applies -- nothing here draws a frame that
      says "signature" on its own;
    - `_aligned_signature_rows` on each side's LAST label line and its
      name: 'Rector' and 'Vice Rector' start on one band (476.6), the
      names on one (552.9), and the signing gap is 66.2pt. The first
      label lines are not asked to align: the right column's date line
      starts 13.7pt above 'Rektor', and that is the shape.
    """
    if index >= len(sections):
        return None
    top = sections[index]
    if len(top.columns) != 1:
        return None
    items = [part for item in top.columns[0].items
             for part in split_side_by_side(item)]
    if len(items) < 3 or any(item.kind != "paragraph" for item in items):
        return None
    if any(_boxed_item_deco(item, decorations) is not None for item in items):
        return None

    label_rows = []
    last = index + 1
    band_bottom = top.bbox[3]
    while last < len(sections) and _one_paragraph_pair(sections[last]):
        if sections[last].bbox[1] - band_bottom >= PAIRED_GRID_GAP_MIN_PT:
            break
        label_rows.append(sections[last])
        band_bottom = max(band_bottom, sections[last].bbox[3])
        last += 1
    else:
        return None
    names = sections[last]

    def clear_of(item, others) -> bool:
        return all(other.bbox[2] <= item.bbox[0]
                   or other.bbox[0] >= item.bbox[2] for other in others)

    middles = [
        item for item in items
        if len(item.payload.get("lines", ())) <= 2
        and clear_of(item, [other for other in items if other is not item])
        and any(other.bbox[2] <= item.bbox[0] for other in items)
        and any(other.bbox[0] >= item.bbox[2] for other in items)
    ]
    if len(middles) != 1:
        return None
    middle = middles[0]
    pairs = [(row.columns[0].items[0], row.columns[1].items[0])
             for row in label_rows + [names]]
    left = [item for item in items if item.bbox[2] <= middle.bbox[0]]
    right = [item for item in items if item.bbox[0] >= middle.bbox[2]]
    if not clear_of(middle, [item for pair in pairs for item in pair]):
        return None
    if any(item.bbox[2] > middle.bbox[0] for item, _ in pairs):
        return None
    if any(item.bbox[0] < middle.bbox[2] for _, item in pairs):
        return None
    left.extend(item for item, _ in pairs[:-1])
    right.extend(item for _, item in pairs[:-1])
    left.sort(key=lambda item: (item.bbox[1], item.bbox[0]))
    right.sort(key=lambda item: (item.bbox[1], item.bbox[0]))

    labels = left + right
    band_top = min(item.bbox[1] for item in labels)
    band_bottom = max(item.bbox[3] for item in labels)
    if middle.bbox[1] < band_top - ALIGN_TOL:
        return None
    if middle.bbox[3] > band_bottom + ALIGN_TOL:
        return None
    if band_top <= page_height / 2.0:
        return None
    name_left, name_right = pairs[-1]
    if not _aligned_signature_rows([left[-1], right[-1]],
                                   [name_left, name_right]):
        return None
    return ((tuple(left + [name_left]), tuple(right + [name_right])),
            middle, last)


def _box_beside_section(boxes, layout_section):
    """`(index, box)` for a stroked box standing beside this section.

    A box that encloses no block never reaches `classify_decorations`'
    output -- decorations attach to blocks, and this one has none. The
    photo placeholder on `tes2` is exactly that: a rectangle at
    `[476.22, 192.76, 561.26, 306.14]` with nothing inside it, dropped
    with "matched no block".

    It cannot be drawn anywhere in the flow either. It sits clear of the
    text column, so emitting it in sequence would put it BELOW the text
    it belongs beside rather than next to it.

    Qualifying is deliberately strict: the box must start to the RIGHT
    of everything in the section and overlap it vertically, which is
    what makes "beside" true rather than merely "elsewhere on the page".
    """
    for index, box in enumerate(boxes):
        if not box.get("stroke"):
            continue
        bx0, btop, _bx1, bbottom = box["bbox"]
        sx0, stop, sx1, sbottom = layout_section.bbox
        if bx0 < sx1:
            continue
        if bbottom <= stop or btop >= sbottom:
            continue
        return index, box
    return None


# How much of a block's own height must lie inside a candidate page frame
# before the frame counts as containing it. `tes6` page 2's document number
# ('617/Faperta/AGI/Ad/2021', top 24.0) starts 10.0pt above the frame's top
# edge at 34.02 and ends 102.5pt inside it: 91% of its 112.5pt height. A
# frame is drawn on the page, not fitted to the text, so a block the printer
# let overhang it by a line is still a block the frame is around.
FRAME_BLOCK_OVERLAP = 0.8


def _mostly_inside(box_bbox: list[float], block_bbox: list[float]) -> bool:
    """`block_bbox` lies within `box_bbox` horizontally and overlaps it
    vertically by at least `FRAME_BLOCK_OVERLAP` of its own height."""
    bx0, btop, bx1, bbottom = box_bbox
    x0, top, x1, bottom = block_bbox
    if x0 < bx0 or x1 > bx1:
        return False
    overlap = min(bottom, bbottom) - max(top, btop)
    height = bottom - top
    return overlap >= max(0.0, height) * FRAME_BLOCK_OVERLAP


def page_frame_box(boxes, blocks, sections):
    """`(index, box)` for a stroked box that frames a whole run of IR
    sections, or None.

    This is the shape spec §10 calls a wrapping table and
    `classify_decorations` still records as a `box_group` and declines to
    draw. `tes6` page 2 has one: `[22.68, 34.02, 572.6, 347.25]`, which
    encloses seven of the page's nine blocks -- everything in IR sections
    0..3 (the biodata pair, the IPK table, and the two signature bands) --
    missing only the page footer, which is outside it, and the document
    number, which overhangs its top edge by 10pt (`_mostly_inside`).

    The gate is that the box's content is WHOLE SECTIONS: every section
    holding a block of the box holds nothing else, and those sections are
    consecutive. That is what separates a frame from a box around a
    couple of paragraphs in the middle of a flow -- `make_key_value_pdf`'s
    third rectangle, `[30, 418, 560, 538]`, holds its 'Semester' row and
    one stray paragraph, which are items 5 and 6 of a SIX-item section
    whose other four (the masthead, biodata, JUDUL SKRIPSI, PREDIKAT) sit
    outside it entirely. That one is refused and stays what it is today:
    a `box_group`, warned about and not drawn.

    Refused too: a box enclosing fewer than two blocks (one block is the
    `box_bbox` decoration `_emit_boxed_paragraph` already draws), an
    unstroked or filled box, and any box whose sections are not
    consecutive.
    """
    by_section: list[set[str]] = [
        {item.payload["block"]["id"]
         for column in section.columns for item in column.items
         if item.kind != "image" and item.payload.get("block")}
        for section in sections
    ]
    for index, box in enumerate(boxes):
        if not box.get("stroke") or box.get("fill"):
            continue
        inside = [b for b in blocks if _encloses(box["bbox"], b["bbox"])]
        if len(inside) < 2:
            continue
        held = {b["id"] for b in inside}
        by_id = {b["id"]: b for b in blocks}
        touched = [i for i, ids in enumerate(by_section) if ids & held]
        if not touched or touched != list(range(touched[0], touched[-1] + 1)):
            continue
        others = {block_id for i in touched for block_id in by_section[i]} - held
        if any(block_id not in by_id
               or not _mostly_inside(box["bbox"], by_id[block_id]["bbox"])
               for block_id in others):
            continue
        return index, box
    return None


# Points per EMU, and the unit every anchored-drawing measurement is
# written in.
EMU_PER_PT = 12700

# Where anchored-frame `wp:docPr` ids start. High enough to stand clear of
# the ids python-docx assigns to inline images, which count up from 1.
FRAME_SHAPE_ID_BASE = 9000

_FRAME_NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/'
    'wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/'
    'wordprocessingShape"'
)


def flow_anchor_for(box: dict, paragraph_index: list):
    """``(paragraph, source top)`` of the flow paragraph `box` stands
    beside, or None.

    A page-positioned rectangle and a reflowed document do not agree for
    long. Word sets the text from the block geometry up, and the small
    per-block differences that leaves -- a fraction of a point at each
    table separator and each exact line box -- accumulate down the page,
    where a rectangle nailed to an absolute page coordinate does not move
    at all. `tes10` page 1's three evaluation checkboxes are the measured
    case: the boxes are drawn exactly where the source draws them
    (314.98, 328.83, 342.63) and the list items they belong to render
    7.0-7.4pt lower, so every box sits most of a line above its own item.

    Hanging the box off the paragraph instead makes the two drift
    together, because they are then the same object as far as the layout
    is concerned.

    The partner is the paragraph whose own source band the box's band
    overlaps most, and there must BE an overlap: a box level with no
    paragraph at all is a page decoration, and `_anchor_frame` keeps it
    on the page where it was. Overlap rather than nearest-edge because a
    box beside a two-line item legitimately covers only part of it, and
    the nearest EDGE of the paragraph above can easily be closer than
    that.
    """
    _bx0, btop, _bx1, bbottom = box["bbox"]
    best = None
    for bbox, paragraph, origin_top in paragraph_index:
        overlap = min(bbottom, bbox[3]) - max(btop, bbox[1])
        if overlap <= 0:
            continue
        if best is None or overlap > best[0]:
            best = (overlap, paragraph, origin_top)
    return None if best is None else (best[1], best[2])


def _anchor_frame(paragraph, box: dict, shape_id: int,
                  origin_top: float | None = None) -> None:
    """Draw `box` as an empty bordered rectangle, anchored to `paragraph`.

    Positioned from the PAGE, at the box's own page coordinates, unless
    `origin_top` is given -- the source top of `paragraph` itself, from
    `flow_anchor_for` -- in which case the VERTICAL position is measured
    from that paragraph instead, by the distance the source leaves
    between the two. Horizontally it is always the page: a column does
    not move sideways, and the box's x IS a page coordinate.

    The two boxes that reach here -- a frame around a run of sections
    (`page_frame_box`) and an empty placeholder no section stands beside
    (`_box_beside_section` declined it) -- have one thing in common: no
    single thing in the flow can carry them.

    A frame around a run of sections cannot be a wrapping single-cell
    table, and the obstacle is the FORMAT, not the design. `tes6` page
    2's frame is around, among other things, IR section 0, which is a
    native two-column Word section -- and a section is a property of the
    body, written as `w:cols` on a `w:sectPr`; OOXML has no way to put
    one inside a table cell. Wrapping that run in a cell would mean
    giving up native columns for the biodata band and re-rendering it as
    a nested 1x2 frame table, which is the mechanism the last three
    commits measured it OUT of. So the frame is drawn the way the source
    draws it: as a rectangle at fixed page coordinates, `behindDoc` and
    `wrapNone` so it takes no part in the flow and moves nothing.

    An empty placeholder is drawn the same way for the same reason once
    `_box_beside_section` has declined it: `tes6` page 2's photo frame
    at `[255.12, 243.78, 306.14, 311.81]` stands BETWEEN the two columns
    of a signature band, not beside a single-column section, so there is
    no cell in the flow to hang it in either.

    Written as a DrawingML `wps` shape rather than VML: both render (a
    probe of each through `soffice` put its rectangle within 0.05pt of
    the requested page position), and this is the one Word writes today.
    The stroke is the box's own, floored at 0.25pt -- a hairline in the
    source arrives as width 0.0, and a zero-width `a:ln` draws nothing.
    """
    from docx.oxml import parse_xml

    x0, top, x1, bottom = box["bbox"]
    width = max(1.0, x1 - x0)
    height = max(1.0, bottom - top)
    stroke = max(0.25, float(box.get("width") or 0.0))
    cx, cy = int(width * EMU_PER_PT), int(height * EMU_PER_PT)
    v_from = "page" if origin_top is None else "paragraph"
    v_offset = top if origin_top is None else top - origin_top
    paragraph._p.append(parse_xml(
        f'<w:r {_FRAME_NS}><w:drawing>'
        f'<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0"'
        f' relativeHeight="2" behindDoc="1" locked="0" layoutInCell="0"'
        f' allowOverlap="1">'
        f'<wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="page"><wp:posOffset>'
        f'{int(x0 * EMU_PER_PT)}</wp:posOffset></wp:positionH>'
        f'<wp:positionV relativeFrom="{v_from}"><wp:posOffset>'
        f'{int(v_offset * EMU_PER_PT)}</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{cx}" cy="{cy}"/>'
        f'<wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:wrapNone/>'
        f'<wp:docPr id="{shape_id}" name="frame{shape_id}"/>'
        f'<a:graphic><a:graphicData uri="http://schemas.microsoft.com/'
        f'office/word/2010/wordprocessingShape">'
        f'<wps:wsp><wps:cNvSpPr/><wps:spPr>'
        f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        f'<a:noFill/>'
        f'<a:ln w="{int(stroke * EMU_PER_PT)}"><a:solidFill>'
        f'<a:srgbClr val="000000"/></a:solidFill></a:ln>'
        f'</wps:spPr><wps:bodyPr/></wps:wsp>'
        f'</a:graphicData></a:graphic>'
        f'</wp:anchor></w:drawing></w:r>'))


def background_images(records: list[dict], blocks: list[dict],
                      page_width: float, page_height: float) -> list[dict]:
    """The image records the page printed TEXT OVER, or that run past
    the page's edge: backgrounds, not figures in the flow.

    `holdout24` page 1 carries a 960x540 watermark at x -175..785, y
    127-667 on a 595pt-wide page, with the biodata and the marks table
    printed over it. Set inline, as every other image is, it stood
    540pt tall in the flow and pushed everything under it onto a page
    the source does not have. A block lying wholly inside an image is
    the evidence text was printed over it; a bbox past the page's edge
    is the evidence it was never meant to be seen whole. A logo beside
    a masthead and a photo beside a signature contain no block and lie
    on the page, and stay in the flow.
    """
    out: list[dict] = []
    for record in records:
        bbox = record.get("bbox")
        if bbox is None:
            continue
        x0, top, x1, bottom = bbox
        past_edge = (x0 < -1.0 or top < -1.0
                     or x1 > page_width + 1.0 or bottom > page_height + 1.0)
        covered = any(_encloses(bbox, block["bbox"]) for block in blocks)
        # An image INSIDE a table's box is drawn at its place on the page
        # too: the table is emitted as one grid, and an image set inline
        # after it lands under the grid -- gelombang3's example6 frames
        # its whole page in one box, so its logo came out on a page of
        # its own, and example5's photo sits in a panel of a page-wide
        # grid. Anchored, it stays where the source put it.
        in_table = any(block.get("role") == "table"
                       and _encloses(block["bbox"], bbox) for block in blocks)
        if past_edge or covered or in_table:
            out.append(record)
    return out


def _anchor_background_image(paragraph, pack, record: dict, shape_id: int
                             ) -> bool:
    """Draw `record` as a picture anchored to `paragraph` at its own
    page position, `behindDoc` and `wrapNone`: it takes no part in the
    flow and moves nothing, exactly as `_anchor_frame` draws a box no
    single thing in the flow can carry. A watermark behind a template's
    text is what Word itself offers for the shape, and typing into the
    body never moves it.

    `python-docx` writes only inline pictures, so the picture is added
    inline for its image part and relationship, then re-hung: the
    inline's graphic moves into an anchor built the way `_anchor_frame`
    builds its own, and the inline goes. Returns False when the image
    file is missing.
    """
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    from docx.shared import Pt

    path = pack.root / "images" / Path(record["name"]).name
    if not path.is_file():
        return False
    x0, top, x1, bottom = record["bbox"]
    width, height = max(1.0, x1 - x0), max(1.0, bottom - top)
    run = paragraph.add_run()
    run.add_picture(str(path), width=Pt(width), height=Pt(height))
    inline = run._r.find(qn("w:drawing") + "/" + qn("wp:inline"))
    graphic = inline.find(qn("a:graphic"))
    cx, cy = int(width * EMU_PER_PT), int(height * EMU_PER_PT)
    anchor = parse_xml(
        f'<wp:anchor {_FRAME_NS} distT="0" distB="0" distL="0" distR="0"'
        f' simplePos="0" relativeHeight="1" behindDoc="1" locked="0"'
        f' layoutInCell="0" allowOverlap="1">'
        f'<wp:simplePos x="0" y="0"/>'
        f'<wp:positionH relativeFrom="page"><wp:posOffset>'
        f'{int(x0 * EMU_PER_PT)}</wp:posOffset></wp:positionH>'
        f'<wp:positionV relativeFrom="page"><wp:posOffset>'
        f'{int(top * EMU_PER_PT)}</wp:posOffset></wp:positionV>'
        f'<wp:extent cx="{cx}" cy="{cy}"/>'
        f'<wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:wrapNone/>'
        f'<wp:docPr id="{shape_id}" name="background{shape_id}"/>'
        f'<wp:cNvGraphicFramePr/>'
        f'</wp:anchor>')
    anchor.append(graphic)
    drawing = inline.getparent()
    drawing.replace(inline, anchor)
    return True


def _insert_host_paragraph(document, start: int):
    """An empty, 1pt paragraph inserted as the body's child `start`, or
    None when the body has no child there to stand before. Sized by
    `_size_as_break`, so it costs the page one point of height."""
    from docx.oxml import OxmlElement
    from docx.text.paragraph import Paragraph

    body = document.element.body
    children = list(body)
    if start >= len(children):
        return None
    element = OxmlElement("w:p")
    children[start].addprevious(element)
    paragraph = Paragraph(element, document)
    _size_as_break(paragraph)
    return paragraph


def _first_body_paragraph(document, start: int):
    """The first top-level `w:p` of the body at or after child `start`,
    or None.

    Where a page's anchored frames hang. Any paragraph laid out on the
    same page will do -- the anchor is positioned from the PAGE, not from
    the paragraph -- and the first one the page emits is the one certain
    to be on it. Top-level rather than the first paragraph anywhere: a
    paragraph inside a table cell would make the frame a cell's floating
    child, which is a different positioning question in every reader.
    """
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph

    body = document.element.body
    for child in list(body)[start:]:
        if child.tag == qn("w:p"):
            return Paragraph(child, document)
    return None


def _emit_column_beside_box(document, pack, layout_column, border_rules,
                            kv_by_block, kv_box_by_block, decorations, box, *,
                            left: float, right: float, flow_top: float,
                            page_center: float) -> None:
    """One column of flow and one empty frame, side by side in one row.

    Same container as `_emit_parallel_tables`, for the same reason: two
    things that must stay beside each other cannot be two entries in a
    flow. The frame is a nested one-cell table carrying the source box's
    own stroke, pushed down inside its cell by the gap the source leaves
    above it.
    """
    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.oxml import OxmlElement
    from docx.shared import Pt

    bx0, btop, bx1, bbottom = box["bbox"]
    table = _add_table(document, rows=1, cols=2)
    table.autofit = False
    _zero_cell_margins(table)
    first = max(1.0, bx0 - left)
    # The cells' own widths as well as the grid: Word lays a fixed
    # table out by `tcW` and reconciles it against the grid, and with
    # python-docx's even split left standing `tes2`'s biodata cell was
    # 277pt of a 456pt column in Word -- the title wrapped to four lines
    # and the values were cut at the cell's edge -- while LibreOffice,
    # which takes the grid, rendered it right.
    align_cell_widths_to_grid(
        table, _set_grid_widths(table, [first, max(1.0, right - left - first)]))
    _set_table_indent(table, 0.0)
    row = table.rows[0]
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))

    flow_cell, frame_cell = row.cells
    for cell in (flow_cell, frame_cell):
        empty = cell.paragraphs[0]
        empty._element.getparent().remove(empty._element)

    _render_ir_column(
        flow_cell, pack, layout_column, border_rules, kv_by_block,
        kv_box_by_block, decorations, (left, bx0), flow_top, page_center,
        confined=True,
    )

    gap = max(0.0, btop - flow_top)
    if gap > 0:
        _emit_table_separator(frame_cell, gap)
    frame = _add_table(frame_cell, rows=1, cols=1)
    frame.autofit = False
    _zero_cell_margins(frame)
    align_cell_widths_to_grid(frame, _set_grid_widths(frame, [max(1.0, bx1 - bx0)]))
    width = float(box.get("width") or 0.0)
    _set_cell_borders(frame.rows[0].cells[0],
                      {side: width for side in ("top", "bottom",
                                                 "start", "end")})
    frame.rows[0].height = Pt(max(1.0, bbottom - btop))
    frame.rows[0].height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST


def _parallel_table_columns(layout_section):
    """The two columns of a side-by-side TABLE section, or None.

    Two tables printed beside each other are PARALLEL content: neither
    continues the other, and the reader must never reflow one into the
    other. Native Word columns model the opposite thing -- prose running
    down one column and up the next -- and using them here is what let
    the pair drift: each column's height is negotiated independently, so
    on `tes2` two tables sharing a top edge in the source (both y=327.9
    in the IR) rendered 16.9pt apart.

    Deliberately narrow, in the same spirit as `_paired_grid_columns`:
    exactly two columns, every item in both of them a table. Prose in
    two columns is left on the native-column path, where flowing between
    columns is the correct behaviour and is what its own tests pin.
    """
    columns = layout_section.columns
    if len(columns) != 2:
        return None
    if not all(column.items for column in columns):
        return None
    if any(item.kind != "table" for column in columns for item in column.items):
        return None
    return columns


def _column_left_edge(column, decorations: dict[str, dict]) -> float:
    """Where a column's content starts, counting a boxed item's BOX.

    `_open_two_column_frame` puts the cell boundary at the second
    column's own left edge, and for text that is the text's x0. A box
    drawn around one of the column's blocks starts further left, and a
    frame drawn inside a cell cannot reach past the cell: on `tes5` page
    2 'Keterangan Nilai / Degree Information' starts at x 405.35 inside
    a box starting at x 297.64, so a boundary at the text would have
    clamped its 280.6pt frame to the 172.9pt right of the text.
    """
    edges = [item.bbox[0] for item in column.items]
    for item in column.items:
        deco = _boxed_item_deco(item, decorations)
        if deco is not None:
            edges.append(float(deco["box_bbox"][0]))
    return min(edges)


def _open_column_frame(document, boundaries: list[float], left: float,
                       right: float):
    """Build a borderless 1xN parent table and return (row, cell edges).

    The parent is a positioning frame, not content: no style (so Word
    draws no borders), zeroed cell margins, fixed grid. Its cells cannot
    move relative to each other, which is the whole point -- whatever
    the reader substitutes for the font, the right-hand column still
    starts level with the left-hand one.

    `boundaries` are the interior cell boundaries in page x, left to
    right; N is one more than their count. Each is clamped so no cell is
    narrower than 1pt, and the clamped edges are what is returned: a
    nested table indents from its own CELL's left edge, so the bounds
    handed down must be the cell's, not the source column's, and the
    source column's own inset from it is what `_set_table_indent` then
    recovers.

    Rendering INTO a `_Cell` rather than the document is not new: it is
    what `_emit_paired_grid` has always done for signature blocks. A
    `_Cell` offers the same `add_paragraph`/`add_table` the emitters
    use, so they need no change; the one thing a fresh cell needs is its
    own empty paragraph removed first, or the nested table arrives
    behind a blank line.

    Every cell is given a `tcW` equal to the grid column it covers, for
    the reason `align_cell_widths_to_grid` records: `document.add_table`
    leaves each `tc` at python-docx's default EVEN split, and a row that
    declares boundaries the grid does not is a contradiction readers
    settle differently. LibreOffice takes the grid, which is why every
    frame this function built has always rendered correctly through
    `soffice`; Word reconciles the row, which is why a seal beside
    'UNIVERSITAS PASUNDAN' came out of real Word as a 50/50 split -- a
    logo column three times the logo's own width and a text column too
    narrow to hold one address line. Writing both hints the same is the
    fix; it is the same defect, and the same remedy, as the grid
    converter's.
    """
    from docx.oxml import OxmlElement
    from docx.section import _BaseHeaderFooter
    from docx.shared import Pt

    widths: list[float] = []
    cursor = left
    for boundary in boundaries:
        width = max(1.0, boundary - cursor)
        widths.append(width)
        cursor += width
    widths.append(max(1.0, right - cursor))

    if isinstance(document, _BaseHeaderFooter):
        # A header or footer part -- the furniture emitter's row
        # (`_emit_page_furniture`) -- asks for a width up front, which
        # the grid below then overwrites as it does everywhere else.
        table = _add_table(document, rows=1, cols=len(widths), width=Pt(sum(widths)))
    else:
        table = _add_table(document, rows=1, cols=len(widths))
    table.autofit = False
    _zero_cell_margins(table)
    grid_twips = _set_grid_widths(table, widths)
    _set_table_indent(table, 0.0)
    align_cell_widths_to_grid(table, grid_twips)
    row = table.rows[0]
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))

    edges: list[tuple[float, float]] = []
    cursor = left
    for width in widths:
        edges.append((cursor, cursor + width))
        cursor += width
    for cell in row.cells:
        empty = cell.paragraphs[0]
        empty._element.getparent().remove(empty._element)
    return row, edges


def _open_two_column_frame(document, columns, left: float, right: float,
                           boundary: float | None = None):
    """Build the borderless 1x2 parent table and return (row, cell edges).

    The boundary goes at the SECOND column's own left edge, not the
    first's right edge: the gutter between them belongs to cell one.
    Put it at the first column's edge instead and the right-hand cell
    starts one gutter early, which on `tes2` placed that whole table
    14.8pt left of source against a measured 15.6pt gutter.
    `_emit_table` writes no table indent of its own, so the cell
    boundary IS where its nested table starts.
    """
    if boundary is None:
        boundary = columns[1].bbox[0]
    return _open_column_frame(document, [boundary], left, right)


def _short_two_column_columns(layout_section):
    """The two columns of a SHORT two-column section, or None.

    Height is the whole test, and it is a test about the CONTAINER, not
    about what the band means. Tall two-column prose belongs in native
    Word columns -- flowing from the foot of one into the head of the
    next is the correct reading order there, and
    `test_raw_mixed_columns_pdf_becomes_three_native_word_sections` and
    `test_two_column_prose_with_two_paragraphs_each_stays_native_columns`
    pin it. A band only a line or two high has no such flow to model,
    and asking Word for one invites the balancer to move it.
    """
    columns = layout_section.columns
    if len(columns) != 2 or not all(column.items for column in columns):
        return None
    height = layout_section.bbox[3] - layout_section.bbox[1]
    if height >= SHORT_SECTION_MAX_HEIGHT_PT:
        return None
    return columns


def _emit_parallel_tables(document, pack, columns, border_rules, *,
                          left: float, right: float, gutter: float) -> None:
    """Render two parallel TABLE columns into one 1x2 parent table."""
    row, edges = _open_two_column_frame(document, columns, left, right)
    for index, layout_column in enumerate(columns):
        _render_ir_column(
            row.cells[index], pack, layout_column, border_rules, {}, {}, {},
            edges[index], layout_column.bbox[1], (left + right) / 2.0,
        )


def _emit_short_two_columns(document, pack, columns, border_rules,
                            kv_by_block, kv_box_by_block, decorations, *,
                            left: float, right: float,
                            boundary: float | None = None) -> None:
    """Render a SHORT two-column band into one 1x2 parent table.

    Native Word columns are right for tall prose -- the reader is meant
    to run down one column and up the next -- but a short CONTINUOUS
    two-column section is BALANCED by Word/LibreOffice, which moves the
    content: see `layout_ir._builder_section` for the measured drift.
    The same frame `_emit_parallel_tables` uses cannot balance, because
    a table cell is not a column.

    Unlike the parallel-table case this band is ordinary flow, so it
    gets the real key/value, box and decoration maps: a short band is
    exactly where the label/value grids and the boxed headings live.
    Each cell hands its OWN edges down as the render bounds, for the
    same reason as there -- what a cell contains indents from the cell.

    Both cells flow from the BAND's top, not each from its own column's
    top: the row is one shape, and a column that starts lower than the
    other in the source keeps that offset as its first paragraph's
    `space_before` (honoured inside a table cell, unlike the first
    paragraph of a native column -- see `_render_ir_column`).
    """
    row, edges = _open_two_column_frame(
        document, columns, left, right,
        boundary=(_column_left_edge(columns[1], decorations)
                  if boundary is None else boundary))
    band_top = min(layout_column.bbox[1] for layout_column in columns)
    # The frame stands the tallest first lead above the band, so the
    # cell whose first paragraph owes the most lead flows from exactly
    # where its box must start, and every other cell's `space_before`
    # carries the rest -- see `_leading_lead` and `_short_band_lead`.
    band_top -= _short_band_lead(columns, kv_by_block, decorations)
    for index, layout_column in enumerate(columns):
        _render_ir_column(
            row.cells[index], pack, layout_column, border_rules,
            kv_by_block, kv_box_by_block, decorations,
            edges[index], band_top, (left + right) / 2.0,
            confined=True,
        )


def _short_band_lead(columns, kv_by_block: dict,
                     decorations: dict[str, dict]) -> float:
    """The lead a short two-column band's frame stands above the band:
    the largest `_leading_lead` among the columns' first items. The
    caller spends it out of the gap above the frame; `_emit_short_two_columns`
    flows the cells from that height."""
    leads = [_leading_lead(min(column.items, key=lambda item: item.bbox[1]),
                           kv_by_block, decorations)
             for column in columns if column.items]
    return round(max(leads, default=0.0), 2)


def _emit_paired_grid(document, columns, *, left: float, right: float,
                      flow_top: float, page_center: float,
                      decorations: dict[str, dict]) -> None:
    """Render two label/detail columns as one borderless, fixed Word row."""
    from docx.oxml import OxmlElement
    from docx.shared import Pt

    table = _add_table(document, rows=1, cols=2)
    table.autofit = False
    half = max(1.0, (right - left) / 2.0)
    _set_grid_widths(table, [half, half])
    _set_table_indent(table, 0.0)

    row = table.rows[0]
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    common_label_top = min(column[0].bbox[1] for column in columns)
    label_gap = max(0.0, common_label_top - flow_top)

    for index, (label, detail) in enumerate(columns):
        cell = row.cells[index]
        # A new cell owns one empty paragraph.  Remove it before adding the
        # two source paragraphs or ``cell.text`` gains a leading newline.
        empty = cell.paragraphs[0]
        empty._element.getparent().remove(empty._element)

        cell_left = left + index * half
        bounds = [cell_left + PAIRED_CELL_INSET_PT,
                  cell_left + half - PAIRED_CELL_INSET_PT]
        label_block = label.payload["block"]
        label_lines = list(label.payload.get("lines", ()))
        label_paragraph = _emit_paragraph(
            cell, label_block, label_lines, bounds,
            {"bbox": [bounds[0], label_block["bbox"][1],
                      bounds[1], label_block["bbox"][1]]},
            page_center=page_center,
        )
        label_paragraph.paragraph_format.space_before = Pt(label_gap)
        _apply_decorations(
            label_paragraph,
            decorations.get(label.payload.get("source_block_id",
                                               label_block.get("id")), {}),
            bounds=bounds, block_bbox=label_block["bbox"],
        )

        detail_block = detail.payload["block"]
        detail_paragraph = _emit_paragraph(
            cell, detail_block, list(detail.payload.get("lines", ())),
            bounds, label_block, page_center=page_center,
        )
        _apply_decorations(
            detail_paragraph,
            decorations.get(detail.payload.get("source_block_id",
                                                detail_block.get("id")), {}),
            bounds=bounds, block_bbox=detail_block["bbox"],
        )


def _signature_cell_boundaries(columns, middle, left: float,
                               right: float) -> list[float]:
    """The two interior cell edges of an unboxed signature row.

    A box gives the row its boundaries: the frame's own x0 and x1. A
    placeholder does not -- any edge between it and the outer columns
    is consistent with the text -- so each outer cell is made
    SYMMETRIC about its own column's centre, from the render bound to
    the mirror of that bound, and the middle cell takes what is left.
    That is the edge under which `infer_alignment` reads the source's
    centring as centring: on `tes7` the left column's items share a
    centre within 0.2pt ('Rektor' 159.6, 'Rector' 159.7, the names
    159.8), the right column's within 0.3pt (645.0-645.3), and against
    a cell whose centre is the column's each label and name is centred
    by the same rule the source set it with, rather than left-aligned
    behind an indent that happens to land it there. A cell that would
    reach the placeholder stops at the placeholder's edge instead: the
    placeholder must keep its own width.
    """
    (left_items, right_items) = columns
    left_centre = (min(item.bbox[0] for item in left_items)
                   + max(item.bbox[2] for item in left_items)) / 2.0
    right_centre = (min(item.bbox[0] for item in right_items)
                    + max(item.bbox[2] for item in right_items)) / 2.0
    return [min(2.0 * left_centre - left, middle.bbox[0]),
            max(2.0 * right_centre - right, middle.bbox[2])]


def _emit_signature_frame(document, pack, columns, middle, deco,
                          border_rules, kv_by_block, kv_box_by_block,
                          decorations, *, left: float, right: float,
                          flow_top: float, page_center: float) -> dict:
    """Render a signature block as one borderless 1x3 row:
    labels-and-name | photo frame or placeholder | labels-and-name.
    Returns the bbox the flow continues from.

    The IR sections `_boxed_signature_sections` and
    `_unboxed_signature_sections` match cannot be entries in a flow --
    that is what put the frame between the rows -- so they go in one
    row of the same parent table `_emit_short_two_columns` uses. Each
    outer cell renders its labels and name through `_render_ir_column`,
    so the name's distance below its label is the source's own gap by
    `infer_gaps` (51.5pt on `tes5`, 66.2pt on `tes7`).

    With a box (`deco` carries its `box_bbox`) the cell boundaries are
    the box's own x0 and x1: the left cell runs from the render bound
    to the box, the middle cell IS the box's width, the right cell runs
    from the box to the other bound; the middle cell draws the box
    through `_emit_boxed_paragraph` at width `box.x1 - box.x0` against
    its own cell edges, so it is neither clamped nor indented.

    Without one the boundaries come from `_signature_cell_boundaries`,
    and the middle cell renders the placeholder as a paragraph through
    `_render_ir_column`, indented from the cell's edge to its own x0
    and dropped from the row top to its own top the way the outer
    cells' first paragraphs are.

    Vertical: the row's top is the box's top (or the band's, unboxed),
    or the flow's bottom when that starts above it (on `tes5` the box
    top, 311.8, is 15pt above the date line the previous block ends
    with at 326.8, and a table cannot climb back over a paragraph). The
    outer cells' first paragraph then carries `space_before =
    label.top - row_top` through `_render_ir_column`'s `flow_top`, and
    a boxed middle cell a separator of `box.top - row_top` when the box
    starts below the row; the row is at least the box's height, so the
    names sit on their own baselines beside the frame rather than under
    it.
    """
    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.shared import Pt

    from .layout_ir import LayoutColumn

    if deco is not None:
        bx0, btop, bx1, bbottom = deco["box_bbox"]
        boundaries = [bx0, bx1]
    else:
        band = [middle] + [item for items in columns for item in items]
        btop = min(item.bbox[1] for item in band)
        bbottom = max(item.bbox[3] for item in band)
        boundaries = _signature_cell_boundaries(columns, middle, left, right)
    row_top = max(flow_top, btop)
    gap = round(row_top - flow_top, 2)
    if gap > 0:
        _emit_table_separator(document, gap)

    row, edges = _open_column_frame(document, boundaries, left, right)
    row.height = Pt(max(1.0, bbottom - row_top))
    row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST

    def render(cell, items, bounds) -> None:
        column = LayoutColumn(
            bbox=(min(item.bbox[0] for item in items),
                  min(item.bbox[1] for item in items),
                  max(item.bbox[2] for item in items),
                  max(item.bbox[3] for item in items)),
            items=tuple(items),
        )
        _render_ir_column(
            cell, pack, column, border_rules, kv_by_block,
            kv_box_by_block, decorations, bounds, row_top,
            page_center, confined=True,
        )

    for index, items in zip((0, 2), columns):
        render(row.cells[index], items, edges[index])

    frame_cell = row.cells[1]
    if deco is None:
        render(frame_cell, (middle,), edges[1])
    else:
        frame_gap = round(btop - row_top, 2)
        if frame_gap > 0:
            _emit_table_separator(frame_cell, frame_gap)
        _emit_boxed_paragraph(
            frame_cell, middle.payload["block"],
            list(middle.payload.get("lines", ())), deco["box_bbox"],
            edges[1], deco["box"])
        # A cell must end in a paragraph, so python-docx appends an
        # empty one after the nested frame -- at Word's defaults, ~22pt
        # of line and space-after that would hold the row open under
        # the box and push whatever follows the signature down by that
        # much. Sized like a separator instead: 1pt, exactly.
        trailing = frame_cell.paragraphs[-1]
        fmt = trailing.paragraph_format
        fmt.space_before = Pt(0)
        fmt.space_after = Pt(0)
        fmt.line_spacing = Pt(1)
    bottom = max(bbottom + (row_top - btop),
                 max(item.bbox[3] for items in columns for item in items))
    return {"bbox": [left, row_top, right, bottom]}


def to_docx_layout(pack, out) -> Path:
    """docpack -> ``.docx`` at `out`, using native Word flow.

    Warnings routed through stdlib `warnings.warn`: this used to take a
    bespoke `warnings: list | None = None` sink that `convert.run`
    forwarded but `cli._cmd_convert` never passed -- so the sink was
    always a throwaway list and the
    decoration warning never reached the JSON receipt. Every sibling
    converter (`convert/docx.py`) discloses structural surprises through
    stdlib `warnings.warn` instead, which `cli._cmd_convert` already
    captures with `warnings.catch_warnings(record=True)` and forwards into
    the receipt's `warnings` array for EVERY target, this one included with
    no further wiring. Routing through the same mechanism fixes the leak
    and deletes a parameter, rather than adding a second path next to it.
    """
    backends.require("docx")
    from docx import Document

    pack.require_version(
        4, reason="the per-line, graphics, image placement, per-cell "
                  "text extent and per-word position data")
    manifest = pack.manifest()
    document = Document()
    plans = _plan_fonts(pack)
    _WIDTH_FIT.clear()
    _WIDTH_FIT.update({family: (plan.tier, plan.files)
                       for family, plan in plans.items()})
    try:
        return _write_docx_layout(pack, out, manifest, document, plans)
    finally:
        _WIDTH_FIT.clear()


def _write_docx_layout(pack, out, manifest: dict, document, plans) -> Path:
    """The body of `to_docx_layout`, split out so `_WIDTH_FIT` is
    emptied on every exit."""
    from docx.enum.section import WD_SECTION

    from .docx import declare_fonts, embed_fonts

    # `wp:docPr` ids must be unique across the document.
    shape_id = FRAME_SHAPE_ID_BASE

    for index, page in enumerate(manifest["pages_index"]):
        width, height = page.get("width"), page.get("height")
        if width is None or height is None:
            raise DockitError(
                "BAD_INPUT",
                "docpack is missing page dimensions needed for docx-layout",
                hint="re-ingest the source PDF")

        # `_add_section`, not `document.add_section`: a page break is
        # carried by a paragraph too, and an unsized one takes Word's
        # default 22.65pt off the END of the page it breaks -- see
        # `_add_section`. The continuous breaks inside a page have been
        # sized since `49b3a10`; this one was reached by a second call
        # and was not.
        page_section = (document.sections[0] if index == 0
                        else _add_section(document, WD_SECTION.NEW_PAGE))
        # The page's first Word section; the page's furniture goes into
        # this one and every section the page adds after it -- see
        # `_emit_page_furniture`.
        page_first_section = len(document.sections) - 1
        # Where this page's own content starts in the body. python-docx
        # keeps a sentinel `w:sectPr` as the body's LAST child and inserts
        # every new paragraph and table in front of it, so the sentinel's
        # index is exactly the first slot this page will fill -- and a
        # section break adds its paragraph to the page BEFORE it, which is
        # why this is read after `add_section`, not before.
        body_start = len(document.element.body) - 1

        page_no = page["n"]
        blocks = pack.page_blocks(page_no)
        page_lines = pack.page_lines(page_no)
        # Two texts ingest joined on one baseline become two blocks
        # before anything reads them -- see `split_wide_gap_blocks`.
        blocks, page_lines = split_wide_gap_blocks(blocks, page_lines)
        # ... and a line printed beside a block's other lines, not under
        # them, becomes a block of its own -- see `split_beside_lines`.
        blocks, page_lines = split_beside_lines(blocks, page_lines)
        # ... and a block of two stacks printed abreast becomes one block
        # per stack -- see `split_abreast_stacks`.
        blocks, page_lines = split_abreast_stacks(blocks, page_lines)
        # The page's furniture -- what sits wholly in its top or bottom
        # edge zone -- leaves the flow here and becomes the section's
        # header and footer at the end of the page. `lines_by_block` is
        # built from ALL the page's lines -- the furniture emitter reads
        # it too -- while the IR, which checks that every line it is
        # given is owned by a block it is given, sees the body's only.
        page_images = pack.page_images(page_no)
        # An image the page printed text over, or that runs past its
        # edge, is a background: out of the flow, the margins and the
        # furniture test, drawn behind the text at the end of the page
        # -- see `background_images`.
        backgrounds = background_images(page_images, blocks, width, height)
        page_images = [r for r in page_images if r not in backgrounds]
        blocks, header_blocks, footer_blocks = edge_zone_blocks(
            blocks, height,
            [r["bbox"] for r in page_images if r.get("bbox") is not None])
        furniture_ids = {b["id"] for b in header_blocks + footer_blocks}
        body_lines = [line for line in page_lines
                      if line.get("block") not in furniture_ids]
        lines_by_block: dict[str, list[dict]] = {}
        for line in page_lines:
            lines_by_block.setdefault(line["block"], []).append(line)

        # A two-line block has one line pitch, and one pitch cannot look
        # anomalous next to itself, so `paragraph_line_groups` needs the
        # PAGE to tell it whether that pitch is this block's line spacing
        # or a gap the source left. Carried on the block rather than
        # threaded through `_render_ir_column` and the five frame
        # emitters between here and `_emit_paragraph`: `_sub_block`
        # already copies a block wholesale, so every piece of a block
        # keeps the answer its page gave.
        reference_pitches = page_reference_pitches(blocks, lines_by_block)
        blocks = [
            block if (block.get("font") or {}).get("size") is None
            else {**block, "reference_pitch": reference_pitches.get(
                float(block["font"]["size"]))}
            for block in blocks
        ]

        graphics = pack.page_graphics(page_no)
        border_rules = graphics["rules"] + box_edges(graphics["boxes"])

        column = text_column(blocks)
        # Carried on the block, like `reference_pitch` above, so every
        # piece `_sub_block` cuts from it keeps the page's answer.
        axis = page_axis([line["bbox"] for line in body_lines], column)
        if axis is not None:
            blocks = [{**block, "page_axis": axis} for block in blocks]
        # Margins from the content, never zero: flow needs somewhere to
        # lay out inside. docx_exact zeroes them because its grid owns
        # absolute position; this target does not.
        #
        # Margins measured including IMAGE bboxes, not just blocks. An
        # annotation-sourced masthead logo carries no text and gets no
        # block record at all, so a union of block bboxes alone missed it
        # entirely -- on the reference page the logo sits at top 23.84
        # while the first BLOCK sits at top 99.85, so the top
        # margin came out 99.85 and the masthead paragraph then added its
        # own ~52pt height on top of that, pushing the whole page down by
        # the logo's full extent.
        # An image whose position ingest could not establish carries
        # `bbox: None` -- see `ingest/images.py`, where that is a
        # deliberate, documented answer rather than a failure. It cannot
        # contribute to a margin, and subscripting it here raised
        # `TypeError: 'NoneType' object is not subscriptable` on the
        # second page of a real user document, taking the whole
        # conversion down. Filtered, not defaulted: an unplaceable image
        # tells us nothing about where the margins are, so it must not
        # pull them anywhere.
        placed_images = [r for r in page_images if r.get("bbox") is not None]
        body_content = ([b["bbox"] for b in blocks]
                        + [r["bbox"] for r in placed_images])
        # Left and right are measured from ALL the page's ink, furniture
        # included: a footer at x 2.8 defines the page's left edge, and
        # the header/footer paragraphs are indented from that edge. Top
        # and bottom come from the body and images only -- the furniture
        # stands outside the text area, and its own zone is what sets
        # the text area's floor and ceiling below. A page with nothing
        # at all falls back to the sheet.
        ink = (body_content + [b["bbox"] for b in header_blocks + footer_blocks]
               or [[0.0, 0.0, width, height]])
        content = body_content or ink
        left_margin = max(0.0, min(b[0] for b in ink))
        right_margin = max(0.0, width - max(b[2] for b in ink))
        top_margin = max(0.0, min(b[1] for b in content))
        # The BOTTOM margin is the one this target does not measure --
        # see `bottom_margin` for why the asymmetry is deliberate.
        page_bottom_margin = bottom_margin(height, max(b[3] for b in content))
        # The text area may not reach into the furniture: the top margin
        # is at least the last header block's bottom, and the bottom
        # margin at least the sheet below the first footer block's top,
        # so the flow can never run into a footer that stands in the
        # page's own bottom margin. Kept as the floors they are and
        # re-applied wherever the bottom margin is set again.
        furniture_top = (max(b["bbox"][3] for b in header_blocks)
                         if header_blocks else 0.0)
        furniture_bottom = (height - min(b["bbox"][1] for b in footer_blocks)
                            if footer_blocks else 0.0)
        top_margin = max(top_margin, furniture_top)
        page_bottom_margin = max(page_bottom_margin, furniture_bottom)
        margins = (left_margin, right_margin, top_margin, page_bottom_margin)

        # `classify_decorations` must see only the rules and boxes NO TABLE
        # consumed -- see `table_consumed_rule_indices` and
        # `table_consumed_box_indices`'s docstrings for the measured false
        # warnings this avoids on both dimensions. A lattice drawn as
        # stroked rects (`table_pdf`'s own fixture shape) reports its
        # boxes, not rules, to `graphics["boxes"]`, and `box_edges` feeds
        # those into the same cell-border matching `_emit_table` uses --
        # so a box that supplied a cell's border needed the same
        # complement-only treatment a consumed rule already got, or the
        # false "N rule(s) ... not drawn" warning just moved dimensions
        # from rules to boxes instead of disappearing.
        table_cell_bboxes: list[list[float]] = []
        for tblock in blocks:
            if tblock.get("role") != "table":
                continue
            table_id = tblock.get("table_id")
            cells = pack.table_cells(table_id) if table_id else None
            if not cells:
                continue
            table_cell_bboxes.extend(
                cell["bbox"] for row in cells for cell in row if cell is not None)
        consumed_rules = table_consumed_rule_indices(table_cell_bboxes,
                                                      graphics["rules"])
        unconsumed_rules = [r for i, r in enumerate(graphics["rules"])
                            if i not in consumed_rules]
        consumed_boxes = table_consumed_box_indices(table_cell_bboxes,
                                                     graphics["boxes"])

        # Key/value blocks and the boxes they will draw themselves. Computed
        # BEFORE `classify_decorations` so a box that becomes a table border
        # never reaches the paragraph-decoration path: otherwise the block
        # gets both a table border and a `w:pBdr`, and the receipt warns
        # that a box it did draw "matched no block".
        columns = colon_columns(lines_by_block)
        kv_by_block: dict[str, dict] = {}
        kv_box_by_block: dict[str, dict] = {}
        kv_box_indices: set[int] = set()
        for kblock in blocks:
            if kblock.get("role") == "table":
                continue
            match = kv_run_of(lines_by_block.get(kblock["id"], []), columns)
            if match is None:
                continue
            kv_column, start, stop = match
            kv_by_block[kblock["id"]] = {**kv_column, "span": (start, stop)}
            found = kv_box_for(kblock, blocks, graphics["boxes"])
            if found is not None:
                index, candidate = found
                kv_box_by_block[kblock["id"]] = candidate
                kv_box_indices.add(index)
        unconsumed_boxes = [b for i, b in enumerate(graphics["boxes"])
                           if i not in consumed_boxes
                           and i not in kv_box_indices]

        is_ocr_page = page.get("ocr_conf") is not None
        if is_ocr_page:
            warnings.warn(
                f"docx-layout: page {page_no} uses single-column OCR fallback; "
                "layout and stream-table inference skipped",
                stacklevel=2,
            )
        stream_tables = (
            [] if is_ocr_page
            else _stream_table_inputs(pack, page_no, manifest.get("tables", []))
        )
        # Built BEFORE the decoration wiring below, which now asks the IR
        # a question: whether a box that encloses several blocks encloses
        # whole SECTIONS of them -- see `page_frame_box`. Nothing in the
        # layout depends on the decorations, so the two only ever had
        # this order by accident.
        layout, layout_warnings = build_page_layout(
            page=page_no,
            width=width,
            height=height,
            blocks=blocks,
            lines=body_lines,
            images=placed_images,
            stream_tables=stream_tables,
            infer_layout=not is_ocr_page,
        )
        for message in layout_warnings:
            warnings.warn(message, stacklevel=2)

        # The furniture's own rules FIRST: a rule 2pt under a header
        # line is that line's border, and it is asked before the band
        # pass because the header is no IR section any more -- with
        # nothing above the page's first band, `band_rules` would claim
        # a rule within `UNDERLINE_MAX_GAP` of the band's top that the
        # header 2pt above it owns, and draw it in the body at the top
        # margin. The rules it takes are out of every later pass, so a
        # rule on furniture is never also a band rule or a body
        # paragraph's. Its warnings are dropped: every rule the
        # furniture does not own is "unmatched" to it, and the body's
        # pass below is the one that reports what nothing drew. The
        # column a rule is measured against is the page's ink column,
        # the box `_emit_page_furniture` lays the furniture out in --
        # the body's `text_column` is None on a page of one body block,
        # and a letterhead rule is wider than the line it underlines,
        # so neither span test would fire. Boxes stay on the body's
        # paths (a boxed zone candidate is a table row continued from
        # the previous page more often than a boxed header, and
        # `_box_beside_section` already reads them).
        furniture_decorations: dict[str, dict] = {}
        if header_blocks or footer_blocks:
            taken: set[int] = set()
            furniture_decorations, _furniture_messages = classify_decorations(
                header_blocks + footer_blocks, unconsumed_rules, [],
                [left_margin, width - right_margin], taken_rules=taken)
            unconsumed_rules = [r for i, r in enumerate(unconsumed_rules)
                                if i not in taken]

        # Rules that belong to a two-column band rather than to a block
        # in one of its columns: drawn full-width between the sections
        # (`_emit_band_rule`), and held back from `classify_decorations`
        # so no block is underlined by a rule that is not its own.
        import dataclasses
        band_sections, rules_before, band_used = band_rules(
            layout.sections, unconsumed_rules)
        layout = dataclasses.replace(layout, sections=band_sections)
        unconsumed_rules = [r for r in unconsumed_rules if r not in band_used]

        # The page frame is looked for among ALL the page's boxes, not
        # just the unconsumed ones: `tes6` page 2's frame stands 2.83pt
        # outside its IPK table's left column, inside `BORDER_TOL`, so
        # `table_consumed_box_indices` claims its left edge as that
        # table's own border and it never reached `unconsumed_boxes` at
        # all -- which is why the receipt reported no `box_group` there
        # despite the frame enclosing seven blocks. It stays in
        # `border_rules` through `box_edges`, so the table keeps whatever
        # border it was matching; it is only held back from
        # `classify_decorations`, which must not also record it as a
        # `box_group` the converter declined to draw.
        frame_found = page_frame_box(graphics["boxes"], blocks, layout.sections)
        frame_box = (None if frame_found is None
                     or frame_found[0] in kv_box_indices
                     else frame_found[1])
        if frame_box is not None:
            unconsumed_boxes = [b for b in unconsumed_boxes
                                if b is not frame_box]

        # A stroked box standing BESIDE the flow is drawn by
        # `_emit_column_beside_box`, not attached to a block, so it must
        # not also be reported as unattached. Held back from
        # `classify_decorations` rather than filtered out of its warning
        # afterwards: the count it reports should be of boxes nothing
        # draws at all.
        leftover_boxes = [b for b in unconsumed_boxes
                          if b.get("stroke")
                          and not any(_encloses(b["bbox"], k["bbox"])
                                      for k in blocks)]
        decorations, deco_warnings = classify_decorations(
            blocks, unconsumed_rules,
            [b for b in unconsumed_boxes if b not in leftover_boxes], column)
        for message in deco_warnings:
            warnings.warn(message, stacklevel=2)

        # A signature block with something between its columns spans
        # THREE or more IR sections, so it is matched before anything
        # that looks at sections one at a time, and the sections it
        # swallows are skipped by the loop. Each match is `(columns,
        # middle, deco, last)`: `deco` is the box's decoration record,
        # or None for an unboxed placeholder; `last` the index of the
        # last section consumed.
        signatures: dict[int, tuple] = {}
        consumed_sections: set[int] = set()
        for section_index in range(len(layout.sections)):
            if section_index in consumed_sections:
                continue
            boxed = _boxed_signature_sections(
                layout.sections, section_index, decorations)
            if boxed is not None:
                columns, middle, deco = boxed
                signatures[section_index] = (
                    columns, middle, deco, section_index + 2)
            else:
                unboxed = _unboxed_signature_sections(
                    layout.sections, section_index, decorations, height)
                if unboxed is not None:
                    columns, middle, last = unboxed
                    signatures[section_index] = (columns, middle, None, last)
            if section_index in signatures:
                consumed_sections.update(
                    range(section_index + 1,
                          signatures[section_index][3] + 1))
        # Where the flow continues after a frame that reaches below the
        # last IR section it drew (a photo box's bottom edge lies under
        # the names beside it), keyed by that last section's index.
        frame_bottoms: dict[int, float] = {}

        paired_columns = {
            section_index: (
                None if (section_index in signatures
                         or section_index in consumed_sections)
                else _paired_grid_columns(layout_section, height))
            for section_index, layout_section in enumerate(layout.sections)
        }
        paired_bottoms = [
            max(item.bbox[3] for column_items in columns for item in column_items)
            for columns in paired_columns.values() if columns is not None
        ]
        # A signature frame is a paired grid with something between its
        # columns, and the same rule holds for it: its row is at least
        # as tall as the source band, so a bottom margin measured from
        # the names would be a wall under a row that already ends where
        # they do. `tes7` page 1's names end at 578.5 on a 595.2pt page,
        # 16.7pt clear; behind a 16.65pt margin the 129.1pt row, set
        # 0.8pt low by the key/value band above it, missed the page by
        # that much and moved whole to page 2 (measured with the rule
        # off: 3 pages, 'Rektor' at y 13.0 of page 2).
        paired_bottoms.extend(
            max(item.bbox[3] for column_items in columns for item in column_items)
            for columns, _middle, _deco, _last in signatures.values()
        )
        if paired_bottoms and height - max(paired_bottoms) < PAIRED_GRID_GAP_MIN_PT:
            page_bottom_margin = furniture_bottom
            margins = (left_margin, right_margin, top_margin, page_bottom_margin)

        # A section that goes in a table -- paired, parallel or short --
        # sits in a ONE-column Word section, so the Word section before
        # it can be reused whenever that one was single-column too. A
        # short two-column band now counts as single-column for that
        # test: it used to be collapsed in the IR and so counted
        # already, and adding a continuous section break between two
        # tables is what would push a page over.
        framed = {
            index: (index in signatures
                    or index in consumed_sections
                    or paired_columns[index] is not None
                    or _parallel_table_columns(section) is not None
                    or _short_two_column_columns(section) is not None)
            for index, section in enumerate(layout.sections)
        }
        one_word_column = [
            framed[index] or len(section.columns) == 1
            for index, section in enumerate(layout.sections)
        ]

        drawn_beside: set[int] = set()
        # `(source bbox, paragraph)` for every top-level paragraph this
        # page's own flow emits, so a leftover box can be hung off the
        # paragraph it stands beside -- see `flow_anchor_for`.
        paragraph_index: list = []
        # A band rule stands in a one-column Word section of its own
        # between two layout sections. When one has just been emitted,
        # the next layout section sees a one-column Word section behind
        # it -- reusable exactly as after any other one-column section --
        # and flows from the rule's y (`frame_bottoms`, the same hook a
        # frame reaching below its section uses).
        band_rule_open = False
        for section_index, layout_section in enumerate(layout.sections):
            if section_index in consumed_sections:
                continue
            for rule in rules_before.get(section_index, []):
                if band_rule_open or (
                        section_index > 0 and one_word_column[section_index - 1]):
                    rule_section = document.sections[-1]
                elif section_index == 0:
                    rule_section = page_section
                    _apply_page_geometry(rule_section, width, height, margins)
                    _set_word_columns(
                        rule_section,
                        (max(1.0, width - right_margin - left_margin),), 0.0)
                else:
                    rule_section = _add_section(document, WD_SECTION.CONTINUOUS)
                    _apply_page_geometry(rule_section, width, height, margins)
                    _set_word_columns(
                        rule_section,
                        (max(1.0, width - right_margin - left_margin),), 0.0)
                rule_flow_top = (
                    frame_bottoms.get(section_index - 1, top_margin)
                    if section_index == 0
                    else frame_bottoms.get(
                        section_index - 1,
                        layout.sections[section_index - 1].bbox[3]))
                frame_bottoms[section_index - 1] = _emit_band_rule(
                    document, rule, rule_flow_top, left_margin,
                    width - right_margin)
                band_rule_open = True
            signature = signatures.get(section_index)
            paired = paired_columns[section_index]
            parallel = (None if signature is not None or paired is not None
                        else _parallel_table_columns(layout_section))
            short = (None if signature is not None or paired is not None
                     or parallel is not None
                     else _short_two_column_columns(layout_section))
            beside = (None if signature is not None or paired is not None
                      or parallel is not None or short is not None
                      or len(layout_section.columns) != 1
                      else _box_beside_section(leftover_boxes, layout_section))
            reuse_previous_one_column = (
                framed[section_index]
                and (band_rule_open
                     or (section_index > 0
                         and one_word_column[section_index - 1]))
            )
            if section_index == 0 and not band_rule_open:
                word_section = page_section
            elif reuse_previous_one_column:
                word_section = document.sections[-1]
            elif band_rule_open and len(layout_section.columns) == 1:
                word_section = document.sections[-1]
            else:
                word_section = _add_section(document, WD_SECTION.CONTINUOUS)
            band_rule_open = False
            _apply_page_geometry(word_section, width, height, margins)
            available_right = width - right_margin
            column_slack = 0.0
            if signature is not None or paired is not None:
                _set_word_columns(
                    word_section,
                    (max(1.0, available_right - left_margin),),
                    0.0,
                )
                render_bounds = [(left_margin, available_right)]
            elif parallel is not None or short is not None:
                # A parallel pair, and a short band, go in ONE parent-table
                # cell each, so the section itself stays single-column --
                # see `_parallel_table_columns`,
                # `_short_two_column_columns`.
                _set_word_columns(
                    word_section,
                    (max(1.0, available_right - left_margin),),
                    0.0,
                )
                render_bounds = [(left_margin, available_right)]
            elif len(layout_section.columns) == 2:
                # Word starts at the page margin. Extend the outer columns
                # to those margins; the LEFT column also takes half the
                # gutter as slack (see `native_column_widths`), while the
                # bounds every inference runs against stay as measured.
                render_bounds = [
                    (left_margin, layout_section.columns[0].bbox[2]),
                    (layout_section.columns[1].bbox[0], width - right_margin),
                ]
                widths, gutter, column_slack = native_column_widths(
                    render_bounds)
                _set_word_columns(word_section, widths, gutter)
            else:
                _set_word_columns(
                    word_section,
                    (max(1.0, available_right - left_margin),),
                    0.0,
                )
                render_bounds = [(left_margin, available_right)]

            flow_top = (
                frame_bottoms.get(-1, top_margin)
                if section_index == 0
                else frame_bottoms.get(
                    section_index - 1,
                    layout.sections[section_index - 1].bbox[3])
            )

            if signature is not None:
                columns, middle, deco, last = signature
                continued = _emit_signature_frame(
                    document, pack, columns, middle, deco, border_rules,
                    kv_by_block, kv_box_by_block, decorations,
                    left=left_margin, right=available_right,
                    flow_top=flow_top, page_center=width / 2.0,
                )
                frame_bottoms[last] = continued["bbox"][3]
                continue

            if paired is not None:
                paired_top = min(column_items[0].bbox[1]
                                 for column_items in paired)
                paired_gap = max(0.0, paired_top - flow_top)
                paired_flow_top = flow_top
                if paired_gap >= PAIRED_GRID_GAP_MIN_PT:
                    _emit_table_separator(document, paired_gap)
                    paired_flow_top = paired_top
                _emit_paired_grid(
                    document,
                    paired,
                    left=left_margin,
                    right=available_right,
                    flow_top=paired_flow_top,
                    page_center=width / 2.0,
                    decorations=decorations,
                )
                continue

            if beside is not None:
                beside_index, box = beside
                drawn_beside.add(beside_index)
                _emit_column_beside_box(
                    document, pack, layout_section.columns[0], border_rules,
                    kv_by_block, kv_box_by_block, decorations, box,
                    left=left_margin, right=available_right,
                    flow_top=flow_top, page_center=width / 2.0,
                )
                continue

            if parallel is not None:
                gap = max(0.0, layout_section.bbox[1] - flow_top)
                if gap > 0:
                    _emit_table_separator(document, gap)
                _emit_parallel_tables(
                    document, pack, parallel, border_rules,
                    left=left_margin, right=available_right,
                    gutter=layout_section.gutter,
                )
                continue

            if short is not None:
                # The frame is a table, and a table cannot carry the
                # `space_before` a paragraph would: the gap down from the
                # previous section has to be a separator ahead of it, the
                # same way `_emit_parallel_tables` is fed -- less the
                # lead the frame stands above the band (`_short_band_lead`).
                gap = max(0.0, layout_section.bbox[1] - flow_top
                          - _short_band_lead(short, kv_by_block, decorations))
                if gap > 0:
                    _emit_table_separator(document, gap)
                _emit_short_two_columns(
                    document, pack, short, border_rules,
                    kv_by_block, kv_box_by_block, decorations,
                    left=left_margin, right=available_right,
                )
                continue

            for column_index, layout_column in enumerate(layout_section.columns):
                if column_index:
                    _add_column_break(document)
                _render_ir_column(
                    document,
                    pack,
                    layout_column,
                    border_rules,
                    kv_by_block,
                    kv_box_by_block,
                    decorations,
                    render_bounds[column_index],
                    flow_top,
                    width / 2.0,
                    confined=len(render_bounds) > 1,
                    slack=column_slack if column_index == 0 else 0.0,
                    lead_gap_as_spacer=(len(render_bounds) > 1
                                        and column_index == 0),
                    # Past a native left column's edge lies its half of
                    # the gutter; past the last column's, the page's
                    # right margin.
                    overhang=(column_slack
                              if len(render_bounds) > 1 and column_index == 0
                              else width - render_bounds[column_index][1]),
                    # Only a single-column section. `positionH` is always
                    # the page, so anchoring `positionV` to a paragraph
                    # inside a NATIVE Word column would pin one axis to
                    # the page and the other to a column, which agree
                    # only by accident. A single-column section's column
                    # is the page's own text flow, so there the two are
                    # the same frame. `tes6` page 2's photo placeholder
                    # is the case held back: it stands between the two
                    # columns of a signature band, and page coordinates
                    # already put it where the source does.
                    paragraph_index=(paragraph_index
                                     if len(render_bounds) == 1 else None),
                )

        trailing = rules_before.get(len(layout.sections), [])
        if trailing:
            last = len(layout.sections) - 1
            if not one_word_column[last]:
                rule_section = _add_section(document, WD_SECTION.CONTINUOUS)
                _apply_page_geometry(rule_section, width, height, margins)
                _set_word_columns(
                    rule_section,
                    (max(1.0, width - right_margin - left_margin),), 0.0)
            rule_flow_top = frame_bottoms.get(last, layout.sections[last].bbox[3])
            for rule in trailing:
                rule_flow_top = _emit_band_rule(
                    document, rule, rule_flow_top, left_margin,
                    width - right_margin)

        # Boxes the flow could not hold: the page frame, and any empty
        # placeholder no single-column section stands beside. Drawn last,
        # at their own page coordinates, hung off this page's first
        # paragraph -- see `_anchor_frame`. What is left after that is a
        # box genuinely nothing draws, and the receipt says so.
        undrawn = [box for i, box in enumerate(leftover_boxes)
                   if i not in drawn_beside]
        # A box standing beside the flow hangs off the paragraph it
        # stands beside, so the two drift together; the page frame never
        # does, because it is around whole sections and belongs to no one
        # of them. See `flow_anchor_for`.
        anchored = (([] if frame_box is None else [(frame_box, None)])
                    + [(box, flow_anchor_for(box, paragraph_index))
                       for box in undrawn])
        if anchored:
            host = _first_body_paragraph(document, body_start)
            if host is None:
                # See the background images below: a table-only page
                # gets an empty paragraph to hang its frames on.
                host = _insert_host_paragraph(document, body_start)
            if host is None:
                warnings.warn(
                    f"docx-layout: page {page_no}: {len(anchored)} frame(s) "
                    "could not be drawn -- the page emitted no paragraph to "
                    "anchor them to", stacklevel=2)
            else:
                for box, anchor in anchored:
                    shape_id += 1
                    if anchor is None:
                        _anchor_frame(host, box, shape_id)
                    else:
                        _anchor_frame(anchor[0], box, shape_id, anchor[1])

        for record in page_images:
            if record.get("bbox") is None:
                _emit_image(document, pack, record)
        if backgrounds:
            host = _first_body_paragraph(document, body_start)
            if host is None:
                # A page that is one table from edge to edge (gelombang3's
                # example6 frames its whole page in a box) emits no
                # top-level paragraph at all. One is made for the anchor:
                # empty, 1pt, before the page's first element, costing
                # the flow nothing a reader can see.
                host = _insert_host_paragraph(document, body_start)
            if host is None:
                warnings.warn(
                    f"docx-layout: page {page_no}: {len(backgrounds)} "
                    "background image(s) could not be drawn -- the page "
                    "emitted no paragraph to anchor them to", stacklevel=2)
            else:
                for record in backgrounds:
                    shape_id += 1
                    _anchor_background_image(host, pack, record, shape_id)

        # Every page, furniture or not: a page without any must still
        # break the link to the page before it -- see the emitter.
        _emit_page_furniture(
            document, list(document.sections)[page_first_section:],
            header_blocks, footer_blocks, lines_by_block,
            page_width=width, page_height=height,
            left_margin=left_margin, right_margin=right_margin,
            decorations=furniture_decorations)

    out = Path(out)
    # `declare_fonts` first: it writes the `w:altName`/`w:family` a
    # reader substitutes by, and `embed_fonts` then adds the `w:embed*`
    # children to the same entry -- alone it would create a bare one.
    declare_fonts(document)
    embed_fonts(document, plans)
    document.save(str(out))
    return out
