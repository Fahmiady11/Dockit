"""Ops -> the PHP call lines TCPDF and FPDF share.

The two libraries differ in their constructor, their header/footer
switches and their `Output` argument order, so each generator keeps its
own preamble. Everything between `AddPage` and `Output` -- `SetFont`,
`SetTextColor`, `SetFillColor`, `SetLineWidth`, `SetXY`, `Cell`, `Line`,
`Rect`, `Image` -- is the same call in both, and lives here so five op
kinds are not written twice.
"""

from . import fit, geometry
from .ops import HAIRLINE

# The subclass the FPDF generators instantiate instead of FPDF itself.
# See `fpdf_subclass_lines` for why one is needed at all.
FPDF_SUBCLASS = "DockitFPDF"

# `resolve_align`/`infer_alignment`/`cell_alignment` speak the full word;
# TCPDF/FPDF's `Cell` takes the one-letter code. Kept as a mapping, not a
# `[0].upper()` slice, so an unrecognised word still falls back to 'L'
# instead of raising. Lives here rather than in `template.py`, which used
# to own it, because both emitters need it and `template.py` already
# imports from this module.
ALIGN_CODE = {"left": "L", "center": "C", "right": "R"}


def php_string(value: str) -> str:
    """Single-quoted PHP literal: only backslash and quote need escaping.

    Deliberately NOT switched to double quotes for a value containing a
    newline. A single-quoted PHP literal may span lines, and a raw newline
    inside one IS a newline character, so the two forms are equivalent --
    but flow-mode output is contractually byte-identical to the
    pre-fidelity generator (spec success criterion 5), and flow's `text`
    ops carry multi-line block text straight into MultiCell. Escaping here
    changed every multi-line block in that frozen output. Nothing reaching
    a `Cell` can contain a newline anyway: `ops.run_ops` splits on it on
    both its paths.
    """
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


# Characters a Latin-1 core font cannot encode, mapped to a Latin-1-safe
# substitute. FPDF writes core-font text straight through with no
# transliteration path of its own -- give it UTF-8 bytes for U+2019 and it
# renders `Rectorâ€™s` (each UTF-8 byte reinterpreted as a separate cp1252
# glyph). TCPDF, by contrast, is constructed with an explicit 'UTF-8' input
# encoding (see tcpdf.py/template.py) and converts these correctly on its
# own -- it already renders this document right, so this map must reach
# ONLY the FPDF code path (`page_ops`/`_table_lines` below with
# `transliterate=True`, and `template.py`'s `not is_tcpdf`).
#
# The map holds one entry per character the corpus has actually been
# measured to carry -- `tests/fidelity/metrics.py`'s `unencodable_chars`
# over `example_input/` -- and is deliberately not a general
# Unicode-to-ASCII transliterator: a character nobody has seen fail is a
# guess ahead of the data. U+2019 was the only one across the first seven
# documents. tes10 added the other two: its `Judul Penelitian` line quotes
# a placeholder as `“xxxxxxxx”`, which came out `â€œxxxxxxxxâ€` -- the same
# failure, each UTF-8 byte read back as its own cp1252 glyph (0x9D, the
# last byte of U+201D, is not even assigned there). TCPDF renders that
# line correctly today and must keep doing so untouched.
FPDF_TRANSLITERATIONS = {
    "’": "'",  # right single quotation mark -> apostrophe
    "“": '"',  # left double quotation mark -> straight quote
    "”": '"',  # right double quotation mark -> straight quote
}


def fpdf_safe(text: str) -> str:
    """Replace characters an FPDF Latin-1 core font cannot encode.

    Call this ONLY when generating for FPDF. Passing TCPDF-bound text
    through here would be an unrequested behaviour change to output that
    is already correct.
    """
    for char, replacement in FPDF_TRANSLITERATIONS.items():
        if char in text:
            text = text.replace(char, replacement)
    return text


def steps_cursor(width) -> bool:
    """Whether an empty stepper `Cell` this wide may be emitted at all.

    `w == 0` does NOT mean "zero wide" to either library. FPDF's `Cell`
    reads it as "stretch to the right margin" --
    `if($w==0) $w=$this->w-$this->rMargin-$this->x;` (fpdf.php) -- and
    TCPDF's `getCellCode` does the same. So a filler whose measured width
    rounded away to nothing does not step the cursor by nothing: it jumps
    the cursor to the right margin, and every cell chained after it in
    that row is drawn off the page, where it is neither visible to a
    reader nor extractable by `pdftotext`. The text is emitted and never
    seen -- the failure mode no IR-level metric can observe, because at
    the IR the string is present and inside its own box.

    The reference document's page-number footer is one: a 0.01pt gap
    between `Halaman/` and `Page` rounds to 0.00mm, and the `: 1/2` two
    cells further along the chain was drawn at x=593.32pt on a 595.28pt
    page.

    A filler that measures zero has nothing to step over, so the fix is to
    emit no `Cell` for it at all. Only the EMPTY stepper cells go through
    here; a cell carrying text is never dropped.
    """
    return f"{float(width):.2f}" != "0.00"


def cell_align(aligns, index: int, column: int) -> str:
    """One table cell's `Cell` align code, from the measured matrix.

    Shared by both emitters so absolute and template mode cannot end up
    aligning the same grid differently. Every step out is 'L', the code
    both emitted unconditionally before alignment was measured: a `None`
    matrix (an op from before `ops._cell_aligns`), a row or column the
    matrix does not reach (`table_rows` and `table_cells` are two
    independent readings of one table and a malformed pack can disagree
    about the shape -- the same reason `_fit_cells` checks every index),
    and a word `ALIGN_CODE` does not know.
    """
    if not aligns or index >= len(aligns) or column >= len(aligns[index]):
        return "L"
    return ALIGN_CODE.get(aligns[index][column], "L")


def cell_color(colors, index: int, column: int):
    """One table cell's recorded text colour, or `None` for black.

    The colour twin of `cell_align`, shared by both emitters for the same
    reason -- one grid must not be coloured two ways by the two modes --
    and it degrades the same way: a `None` matrix (an op from before
    `ops` measured colours), and a row or column the matrix does not
    reach, both answer `None`, which `geometry.rgb` reads as black. That
    is what an absent colour has always meant here, and it is a better
    answer than the IndexError a direct read gives a malformed pack --
    the same reasoning `_fit_cells` checks every index for.
    """
    if not colors or index >= len(colors) or column >= len(colors[index]):
        return None
    return colors[index][column]


def cell_padding(value: float) -> str:
    """`setCellPaddings` with only the horizontal pair set.

    Both libraries inset a `Cell`'s text from the box they are handed:
    FPDF by `$cMargin`, TCPDF by `cell_padding['L']`/`['R']`, each a tenth
    of the 1cm page margin their constructors set -- `fit.PAD`, 2.835pt,
    one millimetre.

    That inset is RIGHT for a table cell, whose box is the ruled grid the
    source drew and whose text really does sit a millimetre inside it
    (measured against the source's own `pdftotext -bbox` on tes, tes2 and
    tes5: 0.000, 0.002 and 0.010pt out). It is WRONG for a run, whose box
    is the extent of the ink itself -- `ops._line_runs` gives a run the x
    its first glyph starts at -- so the inset drew every left-aligned run
    2.835pt right of where the source put it. On `tes` that is what pushed
    the final "N" of "SANGAT MEMUASKAN" 1.34pt through the right edge of
    its own box. So absolute mode turns the inset off for the document and
    back on around each table.

    Top and bottom stay 0, exactly the shape TCPDF's own constructor uses
    (`setCellPaddings($cpadding, 0, $cpadding, 0)`): a vertical padding
    would move a cell's text off the centre line, and FPDF has no vertical
    cell padding to match it with anyway.
    """
    return f"$pdf->setCellPaddings({value}, 0, {value}, 0);"


def fpdf_subclass_lines(base: str) -> list[str]:
    """The padding-zeroable FPDF subclass, as PHP source lines.

    FPDF's `$cMargin` is `protected` and the library ships no setter for
    it, so `$pdf->cMargin = 0` from generated code is a fatal error. A
    subclass is the only way to reach it -- the vendored library is
    composer-managed and pinned, and must not be edited.

    The method takes TCPDF's `setCellPaddings` name and signature so
    `cell_padding` above emits ONE call that both generators can use.
    FPDF's cell margin is horizontal only and is ONE value for both sides,
    so `$top` and `$bottom` are accepted and ignored, and `$right` is too
    -- `cell_padding` only ever emits it equal to `$left`.
    """
    return [
        "// FPDF insets a left-aligned `Cell`'s text by `$cMargin` -- one",
        "// millimetre, fixed in its constructor -- and has no setter for it.",
        "// Absolute mode places every run at the x its own ink starts at, so",
        "// that inset would draw the whole page 2.835pt to the right.",
        f"class {FPDF_SUBCLASS} extends {base}",
        "{",
        "    public function setCellPaddings($left = 0, $top = 0, "
        "$right = 0, $bottom = 0)",
        "    {",
        "        $this->cMargin = $left;",
        "    }",
        "    // Text render mode, as TCPDF names it: `$fill` false is mode 3,",
        "    // invisible -- how OCR text is laid over a scanned page.",
        "    public function setTextRenderingMode($stroke = 0, $fill = true, "
        "$clip = false)",
        "    {",
        "        $this->_out($fill ? '0 Tr' : '3 Tr');",
        "    }",
        "}",
    ]


def constructor_args(page: dict, mode: str) -> str:
    """The orientation and size arguments for one document's constructor.

    `flow` mode keeps the frozen `'P', 'pt', 'A4'` triple. `absolute`
    opens the page's real recorded size, because a coordinate measured on
    a 935.52 x 609.6pt page means nothing on A4.
    """
    if mode == "flow":
        return "'P', 'pt', 'A4'"
    return (f"{php_string(page['orient'])}, 'pt', "
            f"array({page['width']}, {page['height']})")


def page_break(page: dict, first: dict, mode: str) -> str:
    """`AddPage(...)`, sized only when this page differs from the first.

    A document may mix page sizes; re-stating the constructor's own size
    on every page would be noise.
    """
    if mode == "flow" or (page["orient"], page["width"], page["height"]) == (
            first["orient"], first["width"], first["height"]):
        return "$pdf->AddPage();"
    return (f"$pdf->AddPage({php_string(page['orient'])}, "
            f"array({page['width']}, {page['height']}));")


class _State:
    """The last font, text colour, fill colour and line width emitted.

    Suppressing an unchanged setter is not an optimisation: generated
    source is meant to be read, and re-stating SetFont before every Cell
    triples its length.
    """

    def __init__(self):
        self.font = None
        self.text_color = None
        self.fill_color = None
        self.line_width = None
        self.visible = True

    def render_line(self, visible: bool) -> list[str]:
        """`setTextRenderingMode` when the visibility changes: fill on
        for ordinary text, off (mode 3, invisible) for OCR text over a
        scan. TCPDF's own method; `DockitFPDF` gets one of the same
        name and signature (`fpdf_subclass_lines`)."""
        if visible == self.visible:
            return []
        self.visible = visible
        return [f"$pdf->setTextRenderingMode(0, {'true' if visible else 'false'}, false);"]

    def font_line(self, family, style, size):
        key = (family, style, size)
        if key == self.font:
            return []
        self.font = key
        return [f"$pdf->SetFont({php_string(family)}, "
                f"{php_string(style)}, {size});"]

    def text_color_line(self, color):
        key = geometry.rgb(color)
        if key == self.text_color:
            return []
        self.text_color = key
        return [f"$pdf->SetTextColor({key[0]}, {key[1]}, {key[2]});"]

    def fill_color_line(self, color):
        key = geometry.rgb(color)
        if key == self.fill_color:
            return []
        self.fill_color = key
        return [f"$pdf->SetFillColor({key[0]}, {key[1]}, {key[2]});"]

    def line_width_line(self, width):
        value = round(width or HAIRLINE, 3)
        if value == self.line_width:
            return []
        self.line_width = value
        return [f"$pdf->SetLineWidth({value});"]


def page_ops(ops: list[dict], *, transliterate: bool = False,
             library: str = "tcpdf") -> list[str]:
    """One page's ABSOLUTE-mode ops as PHP lines.

    Flow mode does not come through here -- see `flow_page_ops`, which is a
    transcription of the frozen pre-change loop.

    `transliterate` runs run/cell text through `fpdf_safe` before it is
    quoted. It must be `True` only from `fpdf.py` -- `tcpdf.py` calls this
    with the default `False` so TCPDF's already-correct UTF-8 rendering is
    untouched. `library` names the one the PHP is for, which `run_lines`
    needs because the two place a `Cell`'s text differently.
    """
    state = _State()
    lines: list[str] = []
    for op in ops:
        kind = op["op"]
        if kind == "run":
            lines += state.font_line(op["family"], op["style"], op["size"])
            lines += state.text_color_line(op["color"])
            lines += state.render_line(not op.get("invisible"))
            lines += run_lines(op, transliterate=transliterate,
                               library=library)
        elif kind == "rule":
            lines += state.line_width_line(op["width"])
            if op["dir"] == "h":
                lines.append(f"$pdf->Line({op['x']}, {op['y']}, "
                             f"{round(op['x'] + op['w'], 2)}, {op['y']});")
            else:
                lines.append(f"$pdf->Line({op['x']}, {op['y']}, {op['x']}, "
                             f"{round(op['y'] + op['h'], 2)});")
        elif kind == "box":
            style = ("DF" if op["stroke"] and op["fill"]
                     else "F" if op["fill"] else "D")
            if op["fill"]:
                lines += state.fill_color_line(op["fill"])
            if op["stroke"]:
                lines += state.line_width_line(op["width"])
            lines.append(f"$pdf->Rect({op['x']}, {op['y']}, {op['w']}, "
                         f"{op['h']}, {php_string(style)});")
        elif kind == "image":
            lines.append(f"$pdf->Image(__DIR__ . "
                         f"{php_string('/images/' + op['name'])}, "
                         f"{op['x']}, {op['y']}, {op['w']}, {op['h']});")
        elif kind == "table":
            lines += _table_lines(op, state, transliterate=transliterate,
                                  library=library)
    return lines


# FPDF's `Cell` sets its text at `y + .5*h + .3*FontSize` (fpdf.php, the
# `Td` in `Cell`), and the source documents this codegen replays were
# nearly all made by FPDF or TCPDF with `h == size`, so the box-top
# emission landed a line's baseline within a tenth of a point of the
# source's. TCPDF's `Cell` does not: it raises `h` to its own minimum
# (`cell_height_ratio` 1.25 x size) and centres on its OWN ascent/descent
# (931/225 per mille for helvetica against pdfminer's 718/207), which set
# every run 0.19 x size below the source -- 1.9pt at 10.5pt, enough for
# example7's underlined headings to print with the rule through the
# letters, since the rule was placed right and the type was not.
FPDF_BASELINE_FACTOR = 0.3


def run_lines(op: dict, *, transliterate: bool = False,
              library: str = "tcpdf") -> list[str]:
    """`SetXY` + `Cell` for one run op, standing on the source baseline.

    With a recorded baseline the type is placed by it, not by the box:
    for TCPDF the `Cell` is told the y IS the baseline (`$calign='L'`,
    `$valign='M'`, minimum height ignored), which is exact for any face;
    for FPDF, whose `Cell` has no such switch but a fixed formula, `y`
    is solved from it. A run without a baseline -- a block-level op on a
    pack with no line sidecar -- keeps the box-top placement it had.
    """
    text = fpdf_safe(op["text"]) if transliterate else op["text"]
    baseline = op.get("baseline")
    if baseline is None:
        return [f"$pdf->SetXY({op['x']}, {op['y']});",
                f"$pdf->Cell({op['w']}, {op['h']}, {php_string(text)}, 0, 0, "
                f"{php_string(op['align'])});"]
    if library == "fpdf":
        y = round(baseline - 0.5 * op["h"] - FPDF_BASELINE_FACTOR * op["size"], 2)
        return [f"$pdf->SetXY({op['x']}, {y});",
                f"$pdf->Cell({op['w']}, {op['h']}, {php_string(text)}, 0, 0, "
                f"{php_string(op['align'])});"]
    return [f"$pdf->SetXY({op['x']}, {baseline});",
            f"$pdf->Cell({op['w']}, {op['h']}, {php_string(text)}, 0, 0, "
            f"{php_string(op['align'])}, false, '', 0, true, 'L', 'M');"]


def _table_lines(op, state, *, transliterate: bool = False,
                 library: str = "tcpdf") -> list[str]:
    """An absolute-mode table grid at its measured geometry.

    Each row is positioned with its own `SetXY(x, tops[index])` rather
    than by accumulating `heights` through `Ln()`: a cell bbox is a text
    extent, not a row pitch, so the gap between rows is not in `heights`
    and accumulating it drifts cumulatively over a tall table. Nothing
    after a row depends on the cursor -- every op positions itself -- so
    there is no trailing `Ln()`.

    A cell's alignment is the one `ops._cell_aligns` measured from where
    the source put the text inside the cell. `aligns` is read with a
    default rather than indexed outright: an op built before it existed
    (a pickled IR, a hand-written test op) still emits the 'L' it always
    did instead of raising.

    The grid is the ONE place in absolute mode that wants the libraries'
    cell padding: a cell's box here is the ruled rectangle the source
    drew, and the text inside it sat a millimetre in from that rule. Every
    other box on the page is an ink extent, which is why the preamble
    turns the padding off -- see `cell_padding`. So it is switched back on
    for the table and off again after it, rather than left on and
    subtracted from every run.
    """
    lines = [cell_padding(fit.PAD), f"$pdf->SetXY({op['x']}, {op['y']});"]
    faces = op["fonts"]
    borders = op["borders"]
    heights = op["heights"]
    widths = op["widths"]
    tops = op["tops"]
    colors = op["colors"]
    spans = op.get("spans")
    aligns = op.get("aligns")
    for index, row in enumerate(op["rows"]):
        height = heights[index]
        lines.append(f"$pdf->SetXY({op['x']}, {tops[index]});")
        covered_until = 0
        for column, cell in enumerate(row):
            if column < covered_until:
                # Covered by a colspan earlier in THIS row: that cell's
                # own width already accounted for this column, so nothing
                # steps the cursor over it a second time.
                continue
            colspan, rowspan = (spans[index][column] if spans else (1, 1))
            if not colspan:
                # A position a rowspan from an EARLIER row covers. The
                # page has no text and no border here, but `Cell` is what
                # advances the cursor, so the column still has to be
                # stepped over or every cell after it in this row lands a
                # column too far left -- unless it measures nothing, where
                # a `Cell` would stretch to the right margin instead of
                # stepping nothing. See `steps_cursor`.
                if not steps_cursor(widths[column]):
                    continue
                lines.append(f"$pdf->Cell({widths[column]}, {height}, "
                             "'', 0, 0, 'L');")
                continue
            covered_until = column + colspan
            width = round(sum(widths[column:column + colspan]), 2)
            last = min(index + rowspan - 1, len(tops) - 1)
            cell_height = round(tops[last] + heights[last] - tops[index], 2)
            family, style, size = faces[index][column]
            border = borders[index][column]
            color = cell_color(colors, index, column)
            lines += state.font_line(family, style, size)
            lines += state.text_color_line(color)
            text = fpdf_safe(cell) if transliterate else cell
            align = cell_align(aligns, index, column)
            # TCPDF raises a `Cell` shorter than the face's em to the em
            # (1.25 x size by default) and centres the text in THAT, so
            # a 5.8pt sub-row of 7.3pt type -- example5's two-line course
            # entries -- drew its text over the row below. The measured
            # height is held; FPDF has no minimum to switch off.
            tail = ", false, '', 0, true" if library == "tcpdf" else ""
            lines.append(f"$pdf->Cell({width}, {cell_height}, "
                         f"{php_string(text)}, "
                         f"{php_string(border) if border else '0'}, 0, "
                         f"{php_string(align)}{tail});")
    lines.append(cell_padding(0))
    return lines


def flow_page_ops(ops: list[dict], *, table_preamble: bool) -> list[str]:
    """The FROZEN pre-change flow loop, transcribed.

    This is a compatibility surface, not a design: `flow` mode seeds
    hand-edited templates and its output must stay byte-identical (success
    criterion 5). Three details are load-bearing and must not be
    "improved":

    * `SetFont` is emitted before EVERY `MultiCell`, never suppressed --
      the change-tracking `_State` deliberately does not apply here.
    * A table's cells are `Cell(width, 18, text, 1, 0, 'L')` with an
      integer 18 and an integer border 1, and the header row is bold at
      size 10. The flow table op carries no measured geometry to use
      instead.
    * `table_preamble` emits the extra `SetFont('helvetica', '', 10);`
      that the TCPDF generator has always written before a flow table and
      the FPDF generator has not.

    MultiCell, unlike Cell, does honour a newline, which is why flow mode
    can keep passing a whole block's text in one call.
    """
    lines: list[str] = []
    for op in ops:
        if op["op"] == "text":
            lines.append(f"$pdf->SetFont({php_string(op['family'])}, "
                         f"{php_string(op['style'])}, {op['size']});")
            lines.append(f"$pdf->MultiCell(0, {op['h']}, "
                         f"{php_string(op['text'])}, 0, 'L');")
            if op["role"] == "heading":
                lines.append("$pdf->Ln(6);")
        elif op["op"] == "table":
            if table_preamble:
                lines.append("$pdf->SetFont('helvetica', '', 10);")
            for index, row in enumerate(op["rows"]):
                lines.append(f"$pdf->SetFont('helvetica', "
                             f"{php_string('B' if index == 0 else '')}, 10);")
                for width, cell in zip(op["widths"], row):
                    lines.append(f"$pdf->Cell({width}, 18, "
                                 f"{php_string(cell)}, 1, 0, 'L');")
                lines.append("$pdf->Ln(18);")
    return lines
