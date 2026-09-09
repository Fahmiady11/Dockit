"""Numbers a person cannot eyeball, computed from a built codegen IR.

No I/O: hand a built IR in, get a dict of metrics out. That is what lets
these be tested against hand-built ops, and it is why the pytest gate needs
no PHP -- `fpdf2` carries the same core-font metrics FPDF 1.86 does
(verified across times and helvetica, agreeing to 0.01pt), so string widths
can be measured in-process.
"""

from fpdf import FPDF

# `Cell` overflows silently, and two independent measurements of the same
# edge agree to about a point, so a hair over is not a defect. The same
# tolerance `ops.BORDER_TOL` uses, for the same reason.
TOLERANCE = 0.5

def _encodable(text: str) -> bool:
    """Whether a core font can carry `text` at all.

    fpdf2's core fonts -- and FPDF/TCPDF's, which is what the generated PHP
    uses -- are Latin-1. Asking `get_string_width` for a string outside
    that raises, so this is tried by encoding rather than by guessing at a
    character class: `latin-1` is exactly the range fpdf2 itself checks,
    and it needs no font table.
    """
    try:
        text.encode("latin-1")
    except UnicodeEncodeError:
        return False
    return True


def _measured(ir):
    """Yield `(text, family, style, size, box_width)` for every drawn item.

    A run carries its own measured width. A table cell is drawn at the
    summed width of the columns it spans, and a covered position -- span
    `[0, 0]` -- is drawn by nobody and yields nothing.
    """
    for page in ir["pages"]:
        for op in page["ops"]:
            if op["op"] == "run":
                yield (op["text"], op["family"], op["style"], op["size"],
                       op["w"])
            elif op["op"] == "table":
                spans = op.get("spans")
                for index, row in enumerate(op["rows"]):
                    for column, text in enumerate(row):
                        colspan = (spans[index][column][0] if spans else 1)
                        if not colspan:
                            continue
                        width = sum(op["widths"][column:column + colspan])
                        family, style, size = op["fonts"][index][column]
                        yield text, family, style, size, width


def overflow(ir) -> tuple[int, float]:
    """`(count, total excess in points)` over every item wider than its box.

    An item the core font cannot encode is left out: its width is genuinely
    unmeasurable, so counting it here would be a guess. It is not lost --
    `unencodable_chars` counts it as the separate defect it is.
    """
    pdf = FPDF(orientation="P", unit="pt", format=(612.28, 943.94))
    pdf.add_page()
    count, total = 0, 0.0
    for text, family, style, size, box in _measured(ir):
        if not text or not _encodable(text):
            continue
        pdf.set_font(family, style, size)
        width = pdf.get_string_width(text)
        if width > box + TOLERANCE:
            count += 1
            total += width - box
    return count, round(total, 2)


def row_overruns(ir) -> int:
    """Table rows whose bottom passes the top of the row below.

    The final row is skipped: it has no successor to overprint.
    """
    count = 0
    for page in ir["pages"]:
        for op in page["ops"]:
            if op["op"] != "table":
                continue
            tops, heights = op["tops"], op["heights"]
            for index in range(len(tops) - 1):
                if tops[index] + heights[index] > tops[index + 1] + 0.01:
                    count += 1
    return count


def tables_past_page(ir) -> int:
    """Tables whose right edge falls outside the sheet."""
    count = 0
    for page in ir["pages"]:
        for op in page["ops"]:
            if op["op"] != "table":
                continue
            if op["x"] + sum(op["widths"]) > page["width"] + TOLERANCE:
                count += 1
    return count


def unencodable_chars(ir) -> int:
    """Drawn items holding a character the core font cannot encode.

    A defect in its own right: the generated PHP emits that text and
    FPDF/TCPDF render mojibake or refuse it. Items are counted, not
    characters, to match how `overflow_cells` counts -- one damaged item is
    one defect however many curly quotes it holds.
    """
    return sum(1 for text, *_ in _measured(ir)
               if text and not _encodable(text))

def collect(ir) -> dict:
    """Every metric, in the shape a baseline file stores."""
    cells, points = overflow(ir)
    return {"overflow_cells": cells, "overflow_pt": points,
            "row_overruns": row_overruns(ir),
            "tables_past_page": tables_past_page(ir),
            "unencodable_chars": unencodable_chars(ir)}
