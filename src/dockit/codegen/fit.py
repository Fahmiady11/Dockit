"""Measuring a string against the box the generated PHP draws it in.

`Cell` does not wrap. Handed a string wider than its width it prints the
whole thing anyway, straight over whatever the next column draws, which is
why the header cell "Nilai x SKS" used to overprint the "No" beside it and
a 55-character course name used to run through the SKS and Nilai columns.
Nothing in FPDF or TCPDF reports that, so the widths have to be known
BEFORE the PHP is written -- at IR-build time, here.

`fpdf2` carries the same Adobe core-font metrics FPDF 1.9 and TCPDF do, so
`get_string_width` measured in-process is the width PHP will lay down;
`tests/fidelity/metrics.py` already relies on that (verified across times
and helvetica to 0.01pt) and this module measures through the same call so
the fix and the gate that scores it cannot disagree about a width.

Every length here is POINTS. A font size is points in both libraries
whatever unit the document was constructed with, and `template.mm()`
converts on the way out.
"""

import math

from fpdf import FPDF

# Both libraries set a 28.35pt page margin in their constructor and take
# their cell padding as a tenth of it: 2.835pt, one millimetre. `Cell`
# draws text at `x + cMargin` and `MultiCell` wraps at `w - 2*cMargin`, so
# the room a cell really has for text is its width less twice this -- not
# its width. Measuring against the full width is what let "KOMUNIKASI,
# INFORMASI DAN EDUKASI OBAT" sit one line deep here while the source
# printed it over two.
#
# Absolute mode now turns that padding OFF for the document and back on
# only around a table grid (`emit.cell_padding`), because a run's box is
# the extent of its own ink and the inset drew every left-aligned line a
# millimetre to the right of the source. This constant is unchanged by
# that and is still the number both sides of it need: it is what the
# table emitter switches the padding back ON to, and so it is still the
# room a table cell really has -- the only place anything here measures
# against. A run is measured against its full `w` and always was; see
# `ops._run_size`.
PAD = 2.835

# Two independent measurements of one edge agree to about a point, and
# `Cell` overprints silently rather than by a visible amount, so a hair
# over is not a defect worth touching the type for. The same tolerance
# `tests/fidelity/metrics.py` scores an overflow against and the same
# `ops.BORDER_TOL` recognises a cell edge with, for the same reason --
# narrowing every line that measures a quarter-point wide would re-size
# most of a document to fix nothing visible.
TOLERANCE = 0.5

# A line that will not fit is shrunk rather than wrapped when there is no
# second line's worth of room for it. 0.9 held while the worst measured
# case was `dp_tes` at 4.4%, but `dp_tes4`'s diploma-style heading needs
# 15.4%: a script face (Pristina) substituted for a sans-serif core font
# (helvetica, no script core font exists) measures far wider per
# character than the source glyphs did, well past what a 10% trim can
# absorb. 0.84 covered `dp_tes4`, but `dp_tes5`'s own title run
# ("TRANSKRIP AKADEMIK", bold helvetica at 11pt) needs 17.4%: 0.84 floors
# it at 9.24pt, which still measures 106.25pt in a 104.46pt box. 0.83 is
# the new floor -- exactly what that line needs (confirmed against
# `tests/fidelity`), checked against every other corpus document to make
# sure none of them relies on landing exactly on the old floor, and it
# only ever shrinks a line MORE than 0.84 did, so it cannot make any
# document's overflow worse. A line that still does not fit at the floor
# keeps the floor, because a partly narrowed line overlaps its neighbour
# by less than an un-narrowed one.
MIN_SCALE = 0.83

_pdf = None


def _measurer() -> FPDF:
    """One document to measure against, built once.

    `get_string_width` needs a document with a page for `set_font` to
    resolve a core font, but the page's size is irrelevant to a string
    width, so the same instance serves every call.
    """
    global _pdf
    if _pdf is None:
        pdf = FPDF(orientation="P", unit="pt", format=(612, 792))
        pdf.add_page()
        _pdf = pdf
    return _pdf


def measurable(text: str) -> bool:
    """Whether a core font can carry `text` at all.

    Outside Latin-1 `get_string_width` raises, so this is tried by
    encoding rather than guessed at by character class -- the same test
    `tests/fidelity/metrics.py` makes, for the same reason. An unmeasurable
    string is left exactly as it is: it is already counted as the separate
    defect it is (`unencodable_chars`), and guessing at its width would
    wrap or shrink it on a number nobody measured.
    """
    try:
        text.encode("latin-1")
    except UnicodeEncodeError:
        return False
    return True


def width(text: str, family: str, style: str, size: float) -> float:
    """`text`'s width in points, as FPDF and TCPDF will lay it down."""
    pdf = _measurer()
    pdf.set_font(family, style, size)
    return pdf.get_string_width(text)


def wrap(text: str, family: str, style: str, size: float,
         room: float) -> list[str]:
    """`text` broken on spaces into lines of at most `room` points.

    The greedy fill FPDF's own `MultiCell` does, so a cell wrapped here
    breaks where the library would have broken it. A single word wider
    than `room` is NOT split mid-word: FPDF would, but a hyphenless break
    inside a course name reads as a typo, and the caller has a better
    answer for a line that cannot fit -- shrink it.
    """
    words = text.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}" if current else word
        if current and width(candidate, family, style, size) > room:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current or not lines:
        lines.append(current)
    return lines


def fitted_size(text: str, family: str, style: str, size: float,
                room: float) -> float:
    """The largest size at most `size` that draws `text` inside `room`.

    Widths scale linearly with the size -- a core font's advance widths
    are per-mille of the size -- so the ratio is exact and no search is
    needed. Floored at `MIN_SCALE` of the recorded size and rounded DOWN
    to 2dp, because the emitted PHP carries 2dp and a size rounded up
    would not fit after all.
    """
    if not text or not measurable(text) or size <= 0:
        return size
    measured = width(text, family, style, size)
    if measured <= room + TOLERANCE:
        return size
    scaled = size * room / measured
    floor = size * MIN_SCALE
    return round(math.floor(max(scaled, floor) * 100) / 100, 2)
