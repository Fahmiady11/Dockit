"""docpack -> one semantic, self-contained HTML file."""

import base64
import html
import shutil
import warnings
from pathlib import Path

from ..docpack import table_with_header
from ..errors import DockitError
from ..ingest import fonts as ingest_fonts
from . import webfonts
# The geometry rules this converter needs were all derived once, for the
# Word path, and are imported rather than restated -- the precedent
# `codegen/common.py` and `codegen/ops.py` already set (they import
# `infer_alignment`, `cell_alignment`, `colon_columns`, `line_colon_x`
# from here for exactly the same reason). A second spelling of "where is
# this line's colon" or "is this cell centred" is a second thing to keep
# true.
from .docx_layout import (CELL_LINE_AGREE_TOL, KV_COLON_TOL,
                          RUN_GAP_FRACTION, WIDE_GAP_FACTOR, cell_alignment,
                          cell_spans, cell_vertical, colon_columns,
                          line_colon_x, merge_regions, row_heights,
                          run_lead_spaces, split_at_xs)

_CSS = """
:root { color-scheme: light; background: #e9e5dc; }
body { margin: 0; padding: 2rem 1rem; overflow-x: auto; color: #111;
       font: 11pt/1.15 Georgia, serif; }
.page { box-sizing: border-box; width: var(--page-width);
        height: var(--page-height); margin: 0 auto 2rem; padding: 0;
        position: relative; overflow: hidden; background: #fff;
        box-shadow: 0 1rem 3rem #302b221f; }
.page-content.native-layout { position: absolute; inset: 0; }
.block { margin: 0; }
/* A block's line breaks are already in its text: ingest stores one line
   per source line and _text_html turns each newline into a <br>. So an
   AUTOMATIC break can only ever contradict the source, and in this
   absolute layout it is the expensive kind of wrong -- a block is a
   fixed-width box at its own bbox with no effect on its siblings, so a
   line that re-wraps grows the block downward and overprints whatever is
   positioned below it instead of pushing it down. The bbox is the ink
   extent with no slack at all, so this fires on an error of a fraction of
   a percent: `UNIVERSITAS SEMBILANBELAS NOVEMBER KOLAKA` (tes.pdf, one
   line in the source) is 498.1pt wide and needs 505.7pt in the nearest
   substitute for Garamond that exists -- 1.5% over, one extra line, and
   `KOLAKA` lands on the address line below it. Nowrap turns that 1.5%
   into 1.5% of horizontal overhang, which `.page`'s overflow:hidden
   bounds and which no longer moves anything vertically. <br> still
   breaks, so multi-line blocks keep every line the source gave them. */
.block h2, .block p { margin: 0; font: inherit; white-space: nowrap; }
.align-center { text-align: center; }
/* A PLACED block is one whose lines the browser must not be allowed to
   lay out for itself: a key/value list whose colons share a column, a
   line laid out as columns by whitespace, or a block whose lines share
   no edge at all (one flush left and one flush right, say). Each piece
   carries the x and y the source measured for it, so nothing about it
   depends on the substituted font's advance widths. The <br>s between
   the lines are what a text-only reading of the page still gets; they
   move nothing, because every visible piece is out of flow. */
.block.placed .at { position: absolute; }
/* A piece anchored by its baseline: see _placed_spans. */
.at.bl { display: flex; align-items: baseline; line-height: 1; }
.at.bl > i { display: block; height: 100%; width: 0; }
/* A cell drawn the same way: its box is the containing block, its
   padding gone so a piece's x is measured from the cell's own edge, and
   its line-height zero so the <br>s between the pieces -- which keep a
   text-only reading of the cell in order -- add no height to the row,
   whose height is the source's. */
th.placed, td.placed { position: relative; padding: 0; line-height: 0; }
th.placed .at, td.placed .at { position: absolute; white-space: nowrap;
                               line-height: 1; }
.table-wrap { margin: 0; overflow: hidden; }
table { border-collapse: collapse; table-layout: fixed; width: 100%; height: 100%; }
th, td { border: 1px solid #222; padding: 0 2pt; line-height: 1;
         text-align: left;
         vertical-align: top; }
/* The header's weight is the measured header font's, never the
   browser's own bold for <th>: `tes9`'s labels are Montserrat Medium
   in the source and came out bold. */
th { font-weight: inherit; }
th.center, td.center { text-align: center; }
/* A table on a page that was measured and draws no line. */
table.unruled th, table.unruled td { border: none; }
/* A continuation table's column names, which its page did not print. */
thead.continued { display: none; }
th.right, td.right { text-align: right; }
figure { margin: 0; text-align: center; }
img { display: block; max-width: 100%; height: auto; }
.graphic { position: absolute; display: block; box-sizing: border-box;
           pointer-events: none; }
.graphic.rule { background: #111; }
.graphic.box { border-style: solid; border-color: #111; }
/* A scanned page: the scan is the page, and everything laid over it --
   the OCR text, the grid a scanned table is given -- is invisible but
   still there to select and search. */
.page.ocr .page-content > :not(.scan) { opacity: 0; }
.page.ocr figure.scan img { width: 100%; height: 100%; max-width: none; }
@media (max-width: 640px) {
  body { padding: 0; background: #e9e5dc; }
  .page { margin: 0 0 1rem; box-shadow: none; }
}
@media print {
  :root, body { background: #fff; }
  body { padding: 0; }
  .page { width: var(--page-width); height: var(--page-height); margin: 0;
          box-shadow: none; break-after: page; }
  .page:last-child { break-after: auto; }
}
"""


def _text_html(value) -> str:
    return html.escape(str(value)).replace("\n", "<br>")


def _number(value: float) -> str:
    return f"{float(value):g}"


def _safe_family(value) -> str | None:
    family = str(value or "").strip()
    if not family or any(not (char.isalnum() or char in " _-")
                         for char in family):
        return None
    return family


def _family_of(font: dict) -> str | None:
    """The family name to render `font` in, cleaned of PDF spellings.

    A v2 pack's `family` is already `ingest/fonts.py:describe`'s output and
    is used as-is. Only a v1 record, which carries the raw embedded `name`
    and nothing else, is put through `describe` here -- and it has to be:
    `_safe_family` rejects "AAAAAN+Garamond" outright (the '+' is not in
    its allowed set), so such a record used to render with no font-family
    at all, and the subset prefix would name a face no system has even if
    it were let through. `describe` strips the prefix, the style suffix and
    any Monotype "MT"/"PS" tail, which is the same normalisation every
    other converter already reads a font record through.
    """
    family = font.get("family")
    if not family:
        family = ingest_fonts.describe(str(font.get("name") or ""))["family"]
    return _safe_family(family)


def _safe_color(value) -> str | None:
    color = str(value or "")
    if (len(color) == 7 and color.startswith("#")
            and all(char in "0123456789abcdefABCDEF" for char in color[1:])):
        return color.lower()
    return None


def _safe_asset(pack, path: Path) -> Path | None:
    if not path.exists() and not path.is_symlink():
        return None
    root = pack.root.resolve()
    resolved = path.resolve()
    if path.is_symlink() or not resolved.is_relative_to(root):
        raise DockitError(
            "DAMAGED",
            f"unsafe asset path in docpack: {path}",
            "re-ingest the source into a clean docpack",
        )
    if not resolved.is_file():
        return None
    return resolved


def _asset_src(pack, path: Path, folder: str, embed: bool) -> str | None:
    path = _safe_asset(pack, path)
    if path is None:
        return None
    if not embed:
        return f"{folder}/{html.escape(path.name, quote=True)}"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    mime = ("image/jpeg"
            if path.suffix.lower() in {".jpg", ".jpeg"}
            else "image/png")
    return f"data:{mime};base64,{data}"


def _copy_asset(pack, out: Path, source: Path) -> None:
    source_dir = pack.root / "images"
    destination_dir = out.parent / "images"
    if source_dir.is_symlink():
        raise DockitError(
            "DAMAGED",
            f"unsafe asset directory in docpack: {source_dir}",
            "re-ingest the source into a clean docpack",
        )
    if destination_dir.is_symlink():
        raise DockitError(
            "BAD_INPUT",
            f"unsafe asset destination: {destination_dir}",
            "remove the symlink or choose another output directory",
        )
    safe_source = _safe_asset(pack, source)
    if safe_source is None:
        return
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / source.name
    if destination.is_symlink():
        raise DockitError(
            "BAD_INPUT",
            f"unsafe asset destination: {destination}",
            "remove the symlink or choose another output directory",
        )
    if safe_source != destination.resolve():
        shutil.copyfile(safe_source, destination)


def _font_style(font: dict | None, explicit: bool = False) -> str:
    """CSS for `font`. `explicit` also writes the declarations a font
    does NOT set -- `font-weight:400`, `font-style:normal` -- for a piece
    drawn inside a block whose own font sets them: `tes`'s 'NIP ...' is
    regular under a bold name, and a regular piece that says nothing
    about weight inherits the block's bold."""
    font = font or {}
    styles = []
    # A bare `font-family:"Garamond"` is not a font the browser has -- see
    # webfonts.py for the measured width error that substituting silently
    # for it costs, and why it lands as overlapping text in this
    # converter's absolute layout specifically.
    stack = webfonts.stack_for(_family_of(font))
    if stack:
        styles.append(f"font-family:{stack}")
    size = font.get("size")
    if isinstance(size, (int, float)) and size > 0:
        styles.append(f"font-size:{_number(size)}pt")
    if font.get("bold") is True:
        styles.append("font-weight:700")
    elif explicit and font.get("bold") is False:
        styles.append("font-weight:400")
    if font.get("italic") is True:
        styles.append("font-style:italic")
    elif explicit and font.get("italic") is False:
        styles.append("font-style:normal")
    color = _safe_color(font.get("color"))
    if color:
        styles.append(f"color:{color}")
    return ";".join(styles)


def _layout_style(bbox) -> str:
    if not bbox:
        return ""
    left, top, right, bottom = map(float, bbox)
    width = max(0.0, right - left)
    height = max(0.0, bottom - top)
    return (f"position:absolute;left:{_number(left)}pt;top:{_number(top)}pt;"
            f"width:{_number(width)}pt;min-height:{_number(height)}pt")


def _block_presentation(
    block: dict,
    page_width: float,
    layout_style: str,
) -> tuple[str, str]:
    styles = [style for style in (
        _font_style(block.get("font")), layout_style) if style]

    classes = ["block"]
    bbox = block.get("bbox")
    if bbox and page_width > 0:
        center = (float(bbox[0]) + float(bbox[2])) / 2.0
        tolerance = max(4.0, page_width * 0.01)
        if abs(center - page_width / 2.0) <= tolerance:
            classes.append("align-center")
    return " ".join(classes), ";".join(styles)


# One space of the face the page will really be drawn in, as a fraction
# of its size.
#
# `codegen/ops.py:_space_width` can ask fpdf for the exact advance width
# of the face it is about to emit. This converter cannot: the face is
# whichever member of `webfonts.stack_for`'s stack the reader's machine
# happens to own, and its metrics are not knowable here. 0.25em is the
# space of a typical text face (Helvetica's is 0.278, Times' 0.25,
# Calibri's 0.226), and the number only ever feeds a 2.5x threshold, so
# what it has to separate is a word gap from a column gutter -- on
# tes5's grade legend, 1.80pt word gaps against 35-66pt gutters at an
# 8pt size, and on tes2's summary line 2.22pt against 12.29pt. An
# estimate an eighth out either way does not move that verdict.
SPACE_EM = 0.25

# Points of slack when asking whether a block's lines share an edge.
# `CELL_LINE_AGREE_TOL`, which `cell_alignment` already applies to the
# same question about a table cell's lines, rather than a second
# constant that could drift away from it.
LINE_AGREE_TOL = CELL_LINE_AGREE_TOL


def _line_words(line: dict) -> list[tuple[str, float, float]] | None:
    """``(token, x0, x1)`` for every word of `line`, or None.

    None -- never a partial reading -- when any run's `text` and `words`
    disagree, the same refusal `codegen/ops.py:_colon_token` makes and
    for its reason: this list is indexed to decide where a line is cut,
    and a token paired with another token's box cuts in the wrong place.
    """
    out: list[tuple[str, float, float]] = []
    for run in line.get("runs") or []:
        tokens = (run.get("text") or "").split(" ")
        words = run.get("words") or []
        if len(tokens) != len(words):
            return None
        for token, pair in zip(tokens, words):
            out.append((token, float(pair[0]), float(pair[1])))
    return out


def _line_space(line: dict, block: dict) -> float:
    """An estimate of one space on `line`, in points (see `SPACE_EM`).

    The LARGEST size on the line, because the threshold it feeds decides
    whether a gap is a gutter: taking the smallest would call a gap wide
    on the evidence of the line's smallest face. The block's own size
    stands in for a line whose runs record none, and a size of zero
    counts as unrecorded rather than as a zero-width space.
    """
    sizes = [float(size) for size in
             ((run.get("font") or {}).get("size")
              for run in line.get("runs") or [])
             if isinstance(size, (int, float)) and size > 0]
    if not sizes:
        size = (block.get("font") or {}).get("size")
        sizes = [float(size)] if isinstance(size, (int, float)) and size > 0 \
            else []
    return max(sizes) * SPACE_EM if sizes else 0.0


def _gap_cuts(words, space: float) -> list[float]:
    """The x of every token a deliberately wide gap starts.

    `codegen/ops.py:_gap_cuts`' rule, which is
    `convert.docx_layout.WIDE_GAP_FACTOR` measured against a space rather
    than against the line's own median gap: a line laid out as columns is
    half gutters, so its median IS a gutter and no gap in it ever looks
    wide. Extraction wrote one " " for every gap however far apart the
    two words were, and one " " is all the separation HTML would give
    back however many are written -- so the gutter has to become a cut,
    with the piece after it placed at the x the source measured.

    Never at an empty token: `text.split(" ")` yields one for every double
    space and its recorded box measures nothing.
    """
    if space <= 0:
        return []
    wide = space * WIDE_GAP_FACTOR
    return [x0 for index, (token, x0, _x1) in enumerate(words)
            if index and token and x0 - words[index - 1][2] >= wide]


def _colon_cut(line: dict, words, columns, space: float):
    """``[(x, render_x), ...]`` pinning `line`'s colon to its column.

    `codegen/ops.py:_colon_shift` and `_value_cut` in one, for a target
    that positions a piece rather than sizing a `Cell`. Empty for every
    line that is not part of a real column: no colon, a colon that is the
    line's first token (no label, so no key/value row), a colon too far
    from every column, or a page with no column at all -- `colon_columns`
    has already dropped a cluster of one, so an ordinary sentence
    containing a colon is never touched.

    The VALUE is cut away from the colon as well, and placed at its own
    measured x rather than after the moved colon: the colon is the only
    thing pinned to the column, and a value left glued to it would start
    wherever the reader's own ":" happens to end -- which is not where
    the source's continuation line, a line of its own and so a piece of
    its own, is placed. Declined when the record cannot say where the
    value starts (a colon fused to it carries one x, the colon's) or when
    the two would be less than a space apart.
    """
    if not columns:
        return []
    x = line_colon_x(line)
    if x is None:
        return []
    column = min(columns, key=lambda c: abs(c["x"] - x))
    if abs(column["x"] - x) > KV_COLON_TOL:
        return []
    label_x1 = None
    for index, (token, x0, x1) in enumerate(words):
        if token.startswith(":"):
            if label_x1 is None or abs(x0 - x) > 0.01 \
                    or column["x"] <= label_x1:
                return []
            cuts = [(x0, column["x"])]
            for value_x0 in (w[1] for w in words[index + 1:] if w[0]):
                if value_x0 - column["x"] >= space:
                    cuts.append((value_x0, value_x0))
                break
            return cuts
        if token:
            label_x1 = x1
    return []


def _unwelded(line: dict, groups, space: float):
    """`groups` with the space a font change hid put back.

    `run_lead_spaces` measures the separator between two runs against the
    LINE's own median word gap, and declines outright on a line of fewer
    than four words -- where a median is not a measurement of anything.
    tes5's 'Rektor / Rector' is three: two runs, a real 1.81pt gap
    between them, and no lead at all, so the two runs reached the page
    welded. The block's own `text` had the space, which is why this only
    became visible once a line was rendered from its runs.

    The fallback measurement is this converter's own space estimate,
    against `RUN_GAP_FRACTION` -- the same fraction, for the same reading
    of what a sub-space gap means (letter spacing inside a word, not a
    separator). Only for a line the line-level rule could not measure at
    all, and only while the groups are still one piece per run, so a
    piece can be told which run it came from.
    """
    runs = line.get("runs") or []
    if (space <= 0 or len(runs) < 2 or len(groups) != 1
            or len(groups[0]) != len(runs) or any(run_lead_spaces(line))):
        return groups
    previous = None
    pieces = []
    for run, piece in zip(runs, groups[0]):
        words = run.get("words") or []
        lead = ""
        if words and previous is not None and \
                float(words[0][0]) - previous >= space * RUN_GAP_FRACTION:
            lead = " "
        if words:
            previous = float(words[-1][1])
        pieces.append({**piece, "text": lead + piece["text"]})
    return [pieces]


def _line_pieces(line: dict, block: dict, columns) -> list[tuple[float, list]]:
    """``(x, [{"text", "font"}, ...])`` for each piece `line` is drawn as.

    The HTML counterpart of `codegen/ops.py:_run_pieces`, and the same
    idea: a line is one box until something the source measured cannot
    survive being inside it, and then it is dealt at that x into pieces
    that each carry their own. Only the colon is moved, onto its column;
    every other piece is placed where the source put it.

    The dealing itself is `convert.docx_layout.split_at_xs`, unchanged --
    it already rebuilds the word spacing around a cut and keeps each
    piece's own run font, and the Word path's columnar tables are dealt
    by the same call.
    """
    start = float(line["bbox"][0])
    words = _line_words(line)
    space = _line_space(line, block)
    cuts: dict[float, float] = {}
    if words is not None:
        cuts = {x: x for x in _gap_cuts(words, space)}
        # The colon's own cut wins a shared x: it is the one piece that
        # is drawn somewhere other than where it was measured.
        cuts.update(_colon_cut(line, words, columns, space))
    boundaries = sorted(cuts)
    # `split_at_xs` even with no boundary at all, never a plain join of
    # the run texts: the space that separated the two words either side
    # of a font change is stored in neither run, and only
    # `run_lead_spaces` -- which that call already applies -- puts it
    # back. Joining the runs instead prints `tes5`'s "Mengetahui /
    # Approved by" as "Mengetahui /Approved by".
    groups = _unwelded(line, split_at_xs(line, boundaries, 0.01), space)
    xs = [start] + [cuts[x] for x in boundaries]
    return [(x, group) for x, group in zip(xs, groups) if group]


def _lines_agree(bboxes) -> bool:
    """Whether `bboxes` share a left edge, a centre or a right edge.

    `cell_alignment`'s several-lines branch asked of a block instead of
    a table cell, and for the same reason: lines of different widths can
    only share one of those three, so sharing one is what a uniformly
    aligned block looks like and sharing none is a block whose lines were
    each placed on their own. tes6 page 2 stacks a document number flush
    with the right margin on top of nine value lines flush at x=280.63,
    and one box around all ten says nothing about where any of them go.

    A single line agrees with itself trivially and is not asked.
    """
    if len(bboxes) < 2:
        return True
    lefts = [box[0] for box in bboxes]
    rights = [box[2] for box in bboxes]
    centres = [(box[0] + box[2]) / 2.0 for box in bboxes]
    return any(max(values) - min(values) <= LINE_AGREE_TOL
               for values in (lefts, rights, centres))


def _placed_lines(block: dict, lines: list[dict], columns):
    """``[(x, y, pieces, baseline), ...]`` for a block drawn line by line,
    or None.

    Every line the source measured is drawn where it was measured. This
    used to be reserved for the blocks the browser would otherwise get
    wrong -- a colon column, a gutter, lines sharing no edge -- and the
    rest were one text node with `<br>`s, flowed at one line-height.
    The audit of the twelve core documents found the flowed blocks wrong
    too, in three ways the placed ones never are:

    * a block's lines are not evenly pitched. `tes10`'s signature column
      is one block of five lines at gaps of 13.8, 21.0, 48.4 and 13.8pt
      ('Anggota Penguji II,' stands 48pt above the name it labels), and
      the flow packed all five at 13.8;
    * a block's lines are centred on an axis that is not the page's.
      `tes11`'s two NIP blocks and `tes8`'s address centre on a column,
      and `_block_presentation`'s page-centre rule left every short line
      flush left inside its box;
    * a line's runs are not the block's font. `tes`'s 'NIP ...' is
      regular under a bold name, and the flow set the block's bold.

    Each piece carries the x and y the source measured for it, so none
    of those is a question any more. The colon is still the one piece
    moved -- onto its column (`_colon_cut`) -- and a wide gap is still a
    cut (`_gap_cuts`), both as before.

    None when the line records cannot stand in for the block's text --
    the same guard, and the same reasoning, as
    `docx_layout.cell_pieces_from_lines`: two independent readings of one
    page can disagree, and where they do this must change nothing rather
    than drop a word. Whitespace is ignored on both sides, because
    rebuilding a line's spacing is half of what this does. The block
    then renders as it always did, one flowed text node.
    """
    if not lines:
        return None
    placed = [(x, float(line["bbox"][1]), pieces, _baseline_of(line))
              for line in lines
              for x, pieces in _line_pieces(line, block, columns)]
    if not placed:
        return None
    rebuilt = "".join(piece["text"] for _x, _y, pieces, _b in placed
                      for piece in pieces)
    if "".join(rebuilt.split()) != "".join(str(block["text"]).split()):
        return None
    return placed


def _baseline_of(line: dict) -> float | None:
    """The line's recorded baseline (`ingest/fonts.baseline_in`), or None
    on a docpack written before it was recorded."""
    baseline = line.get("baseline")
    if isinstance(baseline, (int, float)) and line.get("bbox") \
            and float(line["bbox"][1]) <= baseline <= float(line["bbox"][3]):
        return float(baseline)
    return None


def _placed_spans(origin, placed, base_font: str) -> str:
    """Every piece of `placed` as an `.at` span at its own source
    position, relative to `origin` -- the block's or the cell's box.

    A line whose record carries a `baseline` is anchored BY it: the
    span is a baseline-aligned flex row, `top` and `height` chosen so
    its bottom edge is the source baseline, holding an empty block that
    is as tall as the row -- whose baseline, having no text, is its
    bottom edge -- beside the text. The browser then puts the text's
    baseline on the block's, which is to say on the source's, in
    whatever face it has and whatever that face's ascent is. Without
    this the text hung from the bbox top by the SUBSTITUTE's ascent
    plus half its leading, 0.91em down, where the source's baseline is
    `bbox_bottom - Descent` -- 0.56em down on `tes11`, 0.74 on `tes`:
    every line 2-5pt low, and `tes10`'s underlines struck through their
    words. The row is two ems tall, so a face whose ascent exceeds one
    em (Noto Serif's is 1.069) still fits above its baseline and the
    text, not the block, is what sets the row's cross-start.
    """
    left, top = float(origin[0]), float(origin[1])
    spans = []
    for index, (x, y, pieces, baseline) in enumerate(placed):
        if index:
            spans.append("<br>")
        inner = []
        for piece in pieces:
            text = _text_html(piece["text"])
            style = _font_style(piece.get("font"))
            if style and style != base_font:
                # Explicit, so a regular piece under a bold block name
                # writes `font-weight:400` rather than inheriting bold.
                style = _font_style(piece.get("font"), explicit=True)
                inner.append(
                    f'<span style="{html.escape(style, quote=True)}">'
                    f"{text}</span>")
            else:
                inner.append(text)
        if baseline is not None:
            size = max((float((piece.get("font") or {}).get("size") or 0)
                        for piece in pieces), default=0.0) or (baseline - y)
            height = 2.0 * max(size, 1.0)
            spans.append(
                f'<span class="at bl" style="left:{_number(x - left)}pt;'
                f'top:{_number(baseline - height - top)}pt;'
                f'height:{_number(height)}pt"><i></i>'
                f'<span>{"".join(inner)}</span></span>')
        else:
            spans.append(
                f'<span class="at" style="left:{_number(x - left)}pt;'
                f'top:{_number(y - top)}pt">{"".join(inner)}</span>')
    return "".join(spans)


def _placed_html(block: dict, placed, base_style: str) -> str:
    """One block's markup with every piece at its own source position."""
    spans = _placed_spans(block["bbox"], placed, _font_style(block.get("font")))
    tag = "h2" if block["role"] == "heading" else "p"
    return (f'<div class="block placed"'
            f' style="{html.escape(base_style, quote=True)}">'
            f"<{tag}>{spans}</{tag}></div>")


def _column_widths(cells, column_count: int) -> list[float]:
    edges = sorted({float(x)
                    for row in (cells or [])
                    for cell in row if cell and cell.get("bbox")
                    for x in (cell["bbox"][0], cell["bbox"][2])})
    if len(edges) != column_count + 1:
        return []
    total = edges[-1] - edges[0]
    if total <= 0:
        return []
    return [(right - left) / total * 100.0
            for left, right in zip(edges, edges[1:])]


def _lattice_edges(cells, column_count: int) -> list[float] | None:
    """The table's vertical grid lines, or None when it has none.

    `codegen/ops.py:_lattice_edges`, halved: only the x edges are needed
    here, because the browser flows the rows itself and a y edge would
    describe a boundary that has already moved.

    Two cells meeting at one printed rule measure it independently and
    agree to about a point, so boundaries within `BORDER_TOL` are one
    edge -- the same tolerance `_segments_cover` matches a rule to a cell
    edge with. The declared shape is the check: a stream table's bboxes
    are text extents that stop wherever the text does, so they do not
    come back out as `column_count` columns, and None is the answer that
    keeps `_cell_aligns` from measuring a margin against a box the cell
    is not drawn in.
    """
    values = sorted(float(value)
                    for row in (cells or []) for cell in row
                    if cell and cell.get("bbox")
                    for value in (cell["bbox"][0], cell["bbox"][2]))
    edges: list[float] = []
    for value in values:
        if not edges or value - edges[-1] > BORDER_TOL:
            edges.append(value)
    return edges if len(edges) == column_count + 1 else None


def _in_column(cell, edges: list[float], column: int) -> bool:
    """Whether this cell occupies exactly column `column` and no other.

    A cell that spans columns is drawn across their combined width, so
    its text sits at a different centre from the single-column cells
    below it and belongs to no column's consensus -- `tes`'s "Nilai"
    heading, spanning "Huruf" and "Angka", is one.
    """
    return (column + 1 < len(edges)
            and abs(float(cell["bbox"][0]) - edges[column]) <= BORDER_TOL
            and abs(float(cell["bbox"][2]) - edges[column + 1]) <= BORDER_TOL)


def _column_aligns(cells, edges: list[float]) -> dict[int, str]:
    """The columns whose cells AGREE on an edge, and which edge it is.

    `codegen/ops.py:_column_aligns` unchanged in substance: the
    column-level counterpart of `cell_alignment`'s several-lines branch.
    Cells of different widths stacked in one column can share their left
    edge, their centre or their right edge but not two of them, so
    whichever they do share is the alignment -- evidence a single cell's
    own margins cannot provide, and the reason `tes6`'s "Nomor Pokok
    Mahasiswa" does not read right-aligned just because its text nearly
    fills its box.

    Sharing all three (equal widths) or none (a centred heading over
    ranged-left prose, which is most of this corpus's course-name
    columns) settles nothing, and those columns are read cell by cell. A
    column of one cell is no agreement either.
    """
    extents: dict[int, list[tuple[float, float]]] = {}
    for row in cells:
        for column, cell in enumerate(row):
            lines = (cell or {}).get("lines") or []
            if not lines or not _in_column(cell, edges, column):
                continue
            extents.setdefault(column, []).append(
                (min(line[0] for line in lines),
                 max(line[2] for line in lines)))

    answers: dict[int, str] = {}
    for column, spans in extents.items():
        if len(spans) < 2:
            continue
        spreads = {
            "left": max(lo for lo, _ in spans) - min(lo for lo, _ in spans),
            "center": (max((lo + hi) / 2.0 for lo, hi in spans)
                       - min((lo + hi) / 2.0 for lo, hi in spans)),
            "right": max(hi for _, hi in spans) - min(hi for _, hi in spans),
        }
        agreeing = [edge for edge, spread in spreads.items()
                    if spread <= CELL_LINE_AGREE_TOL]
        if len(agreeing) == 1:
            answers[column] = agreeing[0]
    return answers


def _table_aligns(cells, column_count: int):
    """``(per-cell alignments, per-column consensus)``, read from the
    source's own ink.

    `th, td { text-align: left }` was every cell of every table, but the
    source documents centre nearly all of theirs: the column headings
    ("No", "SKS", "Nilai", "Huruf"...) and every short body value,
    leaving only the course-name column ranged left because it is prose.
    That is not a rule to hardcode -- "the widest column stays left" is a
    guess that misfires the first time a document puts a long column
    somewhere else -- so it is MEASURED per cell from the text lines the
    ingest recorded inside the cell's own box, by `cell_alignment`, the
    same reader `codegen/ops.py:_cell_aligns` uses for this question.

    ONLY for a lattice table, and only for a cell whose own box is a
    column of it. A stream table's cell bbox is a text extent rather than
    the box the cell is drawn in, so a margin measured against it says
    nothing about where the text will sit in the rendered column: those
    keep "left", which is where they render today.

    The column consensus comes back too, because a CONTINUATION table's
    header has no cell row of its own to be read from: ingest copies the
    column names onto the manifest entry and the CSV holds data rows only
    (`table_with_header`), so the column its cells agree on is the only
    measurement of that header there is.
    """
    edges = _lattice_edges(cells, column_count)
    if edges is None:
        return [["left" for _ in row] for row in (cells or [])], {}
    by_column = _column_aligns(cells, edges)
    out = []
    for row in cells:
        row_out = []
        for column, cell in enumerate(row):
            if not cell or not cell.get("bbox"):
                row_out.append("left")
            elif column in by_column and _in_column(cell, edges, column):
                row_out.append(by_column[column])
            else:
                row_out.append(
                    cell_alignment(cell.get("lines") or [], cell["bbox"]))
        out.append(row_out)
    return out, by_column


def _cell_html(tag: str, text, align: str, style: str = "",
               span: tuple[int, int] | None = None,
               content: str | None = None) -> str:
    """One cell. `content` is its text already placed line by line
    (`_cell_content`); the cell is then `placed` and its text is drawn
    at the source's positions rather than flowed."""
    classes = [align] if align in {"center", "right"} else []
    if content is not None:
        classes.append("placed")
    class_attr = f' class="{" ".join(classes)}"' if classes else ""
    styled = f' style="{html.escape(style, quote=True)}"' if style else ""
    attrs = ""
    if span:
        colspan, rowspan = span
        if colspan > 1:
            attrs += f' colspan="{colspan}"'
        if rowspan > 1:
            attrs += f' rowspan="{rowspan}"'
    inner = content if content is not None else _text_html(text)
    return f"<{tag}{class_attr}{attrs}{styled}>{inner}</{tag}>"


def _cell_content(record: dict | None, text, columns, base_font: str
                  ) -> str | None:
    """A cell's text placed from its own line records, or None.

    The cell is the block: `_placed_lines` reads its `line_records` --
    the same shape as a page line, written by the same ingest code --
    against the cell's bbox and text, under the same guard (records
    that do not spell the text place nothing). What that buys a table
    is what it bought the page: `tes3` page 2's panel rows put three
    colons at x=201.26 and 'Yudisium :' 158pt after '525.3', and the
    CSV spells each as one space; `tes12` page 2's grade legend is
    twenty-eight lines laid out as three columns inside two cells; a
    two-line course name keeps the leading the source gave its lines
    rather than the stylesheet's `line-height: 1`; and a cell whose
    runs differ in face ('Kode Matakuliah' bold over 'Code' italic,
    `tes5`) keeps each. The row's measured height holds the cell's box,
    so nothing below the table moves however wide the substitute face.
    """
    if not record or not record.get("line_records"):
        return None
    cell = {"bbox": record["bbox"], "text": text,
            "font": record.get("font")}
    placed = _placed_lines(cell, record["line_records"], columns)
    if placed is None:
        return None
    return _placed_spans(record["bbox"], placed, base_font)


# A source hairline is recorded at width 0 and still prints; the thinnest
# border a browser strokes cleanly at any zoom.
MIN_BORDER_PT = 0.5


def _cell_border_style(bbox, border_rules) -> str:
    """The four `border-*` declarations for one cell, read off the page.

    `th, td { border: 1px solid }` drew every edge of every cell, and
    the source draws what it draws: `tes12` page 2's grade legend is
    two stroked boxes side by side -- an outer frame and one vertical
    between them, no rule between its rows -- and came out under a full
    grid, thirteen lines the page never printed. Each side is answered
    by `docx_layout.match_borders` against the same rules and box edges
    the docx converter reads, so a line exists in both targets or in
    neither. A side no rule lies along is `none`, not inherited. A page
    with no graphics at all (a scan, a hand-built pack) has nothing to
    read a border off and keeps the stylesheet's grid -- see `border`
    in `_table_html`.
    """
    from .docx_layout import match_borders

    sides = match_borders([float(v) for v in bbox], border_rules)
    parts = []
    for side, css in (("top", "top"), ("bottom", "bottom"),
                      ("start", "left"), ("end", "right")):
        width = sides[side]
        if width is None:
            parts.append(f"border-{css}:none")
        else:
            parts.append(f"border-{css}:{_number(max(MIN_BORDER_PT, width))}"
                         "pt solid #222")
    return ";".join(parts)


def page_border_rules(graphics: dict) -> list[dict]:
    """The page's rules plus the four edges of each stroked box, the
    rule list `match_borders` reads -- `docx_layout.box_edges`' shape,
    so a lattice drawn as rectangles borders its cells here too."""
    from .docx_layout import box_edges

    return [*graphics.get("rules", []), *box_edges(graphics.get("boxes", []))]


def _aligns_for(aligns, index: int, width: int) -> list[str]:
    row = aligns[index] if 0 <= index < len(aligns) else []
    return [row[column] if column < len(row) else "left"
            for column in range(width)]


def _table_geometry(cells, entry: dict) -> dict | None:
    """The grid a lattice table is drawn on, or None without cell records.

    Everything here is `docx_layout`'s own reading of the same records,
    imported rather than restated, so a span, a row height or a vertical
    alignment exists in the Word output and here or in neither:

    * `spans` -- `cell_spans`, kept only when `merge_regions` finds no
      two of them claiming one grid position (its all-or-nothing rule);
      `covered` is every position a kept span swallows, which is emitted
      as nothing at all -- a `<td>` there would push the row's real cells
      one column right;
    * `heights` -- `row_heights`, the measured height of every row's
      cells. Asked for on the `<tr>`, because a row left to its content
      collapses to one line's height wherever its neighbour wrapped to
      two (`tes2` rows 4/7/9/11) and the whole table comes out a third
      shorter than the source, with the footer below it standing where
      the source's last rows are. The MEASURED heights and not
      `table_row_heights`' re-pitched ones for an inferred body: Word
      re-pitches because its cell text flows and the classification
      bands are not where its baselines fall, but a cell here is placed
      at its source y (`_cell_content`), so what the row stack has to
      do is tile the source -- which the bands do to the hundredth
      (`holdout30`: 62 bands sum to 532.38pt under a 532.38pt table,
      the re-pitched rows to 536.64, and the drift put every semester's
      last course on the rule below it).
    """
    if not cells:
        return None
    n_rows = len(cells)
    n_cols = max((len(row) for row in cells), default=0)
    if not n_rows or not n_cols:
        return None
    spans, _warnings = cell_spans(cells)
    regions, collision = merge_regions(spans, n_rows, n_cols)
    if collision:
        warnings.warn(
            f"html: table {entry.get('id')!r}: two derived spans claim the "
            "same grid position; no cells merged")
    span_of: dict[tuple[int, int], tuple[int, int]] = {}
    covered: set[tuple[int, int]] = set()
    for r, c, last_row, last_col in regions:
        span_of[(r, c)] = (last_col - c + 1, last_row - r + 1)
        for rr in range(r, last_row + 1):
            for cc in range(c, last_col + 1):
                if (rr, cc) != (r, c):
                    covered.add((rr, cc))
    return {"spans": span_of, "covered": covered,
            "heights": row_heights(cells), "columns": n_cols}


def _header_depth(geometry: dict | None) -> int:
    """How many rows of the grid the header occupies: every row a span
    starting in row 0 reaches down into. `tes`'s 'No', 'Mata Kuliah',
    'SKS' and 'Nilai x SKS' each stand two rows tall beside 'Nilai' over
    'Huruf' and 'Angka', so the header is two rows -- and drawn as one,
    the second row is a body row of empty cells under the wrong names."""
    if not geometry:
        return 1
    return max([1, *(rowspan for (r, _c), (_cs, rowspan)
                     in geometry["spans"].items() if r == 0)])


def _table_html(entry, rows, cells=None, layout_style: str = "",
                header_cells=None, border_rules=None,
                ruled: bool = True) -> str:
    """One table. `border_rules` are the page's rules and box edges,
    read per cell edge; `ruled` False says the page was measured and
    draws no line at all, so the table has no border anywhere --
    `tes9`'s biodata is a lattice pdfplumber read off white FILLED
    rectangles, and nothing on the page is stroked, yet it came out
    under the stylesheet's full grid. That grid remains only where
    there is nothing to measure: a scan, or a pack without graphics."""
    # The header comes from the manifest entry, never blindly from rows[0]:
    # a continuation table's CSV is entirely data rows.
    header, body = table_with_header(entry, rows)
    if not header and not body:
        return ""
    column_count = max([len(header), *(len(row) for row in body)])
    # `cells` is parallel to the CSV's own rows, header row included --
    # so a continuation table, whose CSV is entirely data rows and whose
    # header comes off the manifest entry (`table_with_header`), has no
    # cell row for that header and reads its alignment off the body
    # instead. `synthetic` is that header: one row rendered ahead of the
    # CSV's, with no geometry of its own.
    synthetic = 0 if len(rows) - len(body) else 1
    grid = cells if cells and len(cells) == len(rows) else None
    geometry = _table_geometry(grid, entry) if grid else None
    widths = _column_widths(cells, column_count)
    colgroup = ""
    if widths:
        columns = "".join(
            f'<col style="width:{_number(width)}%">' for width in widths)
        colgroup = f"<colgroup>{columns}</colgroup>"
    aligns, by_column = _table_aligns(cells or [], column_count)
    if synthetic:
        # The header of a continuation table was printed on the page its
        # parent starts on, and that is where its alignment was measured:
        # `header_cells` is the parent's own cell grid, whose first row
        # holds these same column names. Failing that, the column its own
        # cells agree on -- and failing that, today's "left".
        parent = _table_aligns(header_cells or [], column_count)[0]
        head_aligns = [align if align != "left"
                       else by_column.get(column, "left")
                       for column, align in
                       enumerate(_aligns_for(parent, 0, len(header)))]
    # Per-cell borders only where there is geometry to read them off:
    # `cells` is parallel to the CSV rows (header included unless this is
    # a continuation), and a position with no bbox keeps the stylesheet's
    # default edge.
    def record_at(row_index: int, column: int) -> dict | None:
        if not cells or row_index >= len(cells):
            return None
        row = cells[row_index]
        cell = row[column] if column < len(row) else None
        return cell if isinstance(cell, dict) and cell.get("bbox") else None

    table_font = _font_style(entry.get("font"))
    head_font = _font_style(entry.get("header_font"))
    # The table's own colon columns, from its cells' line records: a
    # colon inside a cell never voted on the page's columns
    # (`to_html`), and the page's never reach a cell. `tes3` page 2's
    # three panel-row colons share one x and are a column of the table.
    table_columns = colon_columns({
        entry.get("id") or "table": [
            line for row in (cells or []) for cell in row
            if isinstance(cell, dict)
            for line in (cell.get("line_records") or [])
            if line.get("bbox")]})

    def cell_style(record: dict | None, row_index: int, column: int,
                   row_font: str) -> str:
        parts = []
        if record is None:
            return ""
        # The cell's own face, where the record measured one: `tes6`
        # page 2's IPK legend sets its ranges bold and its predicates
        # regular in one table, and one font for the table made both
        # bold. Only the declarations that differ from the row's, so a
        # cell in the table's face carries nothing.
        if record.get("font") and \
                _font_style(record.get("font")) != row_font:
            parts.append(_font_style(record.get("font"), explicit=True))
        if border_rules and ruled:
            parts.append(_cell_border_style(record["bbox"], border_rules))
        if geometry:
            lines = record.get("lines") or []
            size = (record.get("font") or {}).get("size")
            vertical = cell_vertical(lines, record["bbox"], size)
            if vertical != "top":
                parts.append("vertical-align:"
                             + ("middle" if vertical == "center" else vertical))
        return ";".join(part for part in parts if part)

    def row_html(tag: str, row_index: int, values, row_aligns,
                 row_font: str) -> str:
        cells_html = []
        width = max(len(values), geometry["columns"] if geometry else 0)
        for column in range(width):
            if geometry and (row_index, column) in geometry["covered"]:
                continue
            value = values[column] if column < len(values) else ""
            align = row_aligns[column] if column < len(row_aligns) else "left"
            record = record_at(row_index, column)
            span = geometry["spans"].get((row_index, column)) \
                if geometry else None
            style = cell_style(record, row_index, column, row_font)
            content = _cell_content(record, value, table_columns,
                                    _font_style((record or {}).get("font"))
                                    if record and record.get("font")
                                    else row_font)
            cells_html.append(_cell_html(tag, value, align, style, span,
                                         content))
        height = ""
        if geometry and row_index < len(geometry["heights"]) \
                and geometry["heights"][row_index] > 0:
            height = (f' style="height:'
                      f'{_number(geometry["heights"][row_index])}pt"')
        return f"<tr{height}>{''.join(cells_html)}</tr>"

    depth = 1 if synthetic else min(_header_depth(geometry), len(rows))
    head_rows = []
    body_rows = []
    if synthetic:
        # The page never printed this row -- the names are the parent's,
        # copied onto the entry (`table_with_header`) -- so it is kept
        # for a reader of the markup and shown to nobody: drawn, it takes
        # the first data row's place and every row below it stands one
        # row lower than the source (`tes5` page 2).
        head_rows.append(
            "<tr>" + "".join(_cell_html("th", c, align)
                             for c, align in zip(header, head_aligns))
            + "</tr>")
    for index, row in enumerate(rows):
        is_head = not synthetic and index < depth
        markup = row_html("th" if is_head else "td", index, row,
                          _aligns_for(aligns, index, len(row)),
                          head_font if is_head else table_font)
        (head_rows if is_head else body_rows).append(markup)
    styles = [style for style in (table_font, layout_style) if style]
    table_style = html.escape(";".join(styles), quote=True)
    head_style = html.escape(head_font, quote=True)
    head_class = ' class="continued"' if synthetic else ""
    table_class = "" if ruled else ' class="unruled"'
    return (f'<div class="table-wrap" style="{table_style}">'
            f"<table{table_class}>{colgroup}"
            f'<thead{head_class} style="{head_style}">'
            f'{"".join(head_rows)}</thead>'
            f"<tbody>{''.join(body_rows)}</tbody></table></div>")


def _parent_cells(pack, tables_by_id: dict, entry: dict):
    """The cell grid of the table `entry` continues, or None.

    Only a continuation table has one, and it is read for one thing: the
    header row that its own CSV does not carry (`table_with_header`).
    """
    parent = tables_by_id.get(entry.get("continues"))
    return None if parent is None else pack.table_cells(parent["id"])


def _image_html(
    pack,
    record: dict,
    embed_images: bool,
    layout_style: str = "",
    out: Path | None = None,
) -> str:
    name = Path(record["name"]).name
    image_path = pack.root / "images" / name
    if not image_path.is_file():
        return ""
    if embed_images:
        src = _asset_src(pack, image_path, "images", True)
    else:
        if out is not None:
            _copy_asset(pack, out, image_path)
        src = _asset_src(pack, image_path, "images", False)
    if src is None:
        return ""
    bbox = record.get("bbox")
    size = ""
    if bbox:
        width = max(0.0, float(bbox[2]) - float(bbox[0]))
        height = max(0.0, float(bbox[3]) - float(bbox[1]))
        size = f' style="width:{_number(width)}pt;height:{_number(height)}pt"'
    alt = html.escape(image_path.stem, quote=True)
    figure_style = (f' style="{html.escape(layout_style, quote=True)}"'
                    if layout_style else "")
    return (f'<figure class="image"{figure_style}><img src="{src}" alt="{alt}"'
            f"{size}></figure>")


def _is_full_page_image(record: dict, page_width: float, page_height: float) -> bool:
    bbox = record.get("bbox")
    if not bbox or page_width <= 0 or page_height <= 0:
        return False
    left, top, right, bottom = map(float, bbox)
    covered_width = max(0.0, min(right, page_width) - max(left, 0.0))
    covered_height = max(0.0, min(bottom, page_height) - max(top, 0.0))
    return (covered_width / page_width >= 0.9
            and covered_height / page_height >= 0.9)


def _unique_image_records(records: list[dict]) -> list[dict]:
    unique = []
    seen = set()
    for record in records:
        key = (Path(record["name"]).name, tuple(record.get("bbox") or ()))
        if key in seen:
            continue
        seen.add(key)
        unique.append(record)
    return unique


# The window, in points, in which a source rule counts as lying on a table
# cell edge. `codegen/ops.py:BORDER_TOL` matches rules to cell edges with
# the same 1pt; `convert/docx_layout.py` uses 2pt. 1pt is enough here
# because `_inside_table` catches the near-miss case this converter
# actually hits (see `_table_owned`).
BORDER_TOL = 1.0


def _rule_axis(rule: dict) -> tuple[str, float, float, float] | None:
    """`(dir, axis, start, end)` for a rule, or None without a bbox.

    `axis` is the co-ordinate the rule is constant in -- y for an "h"
    rule, x for a "v" one -- and `start`/`end` its extent along the other.
    This is `codegen/ops.py`'s `x`/`y`/`w`/`h` rule shape rewritten for the
    `bbox` shape `pack.page_graphics` stores, so the same coverage test can
    be applied to it.
    """
    bbox = rule.get("bbox")
    if not bbox:
        return None
    left, top, right, bottom = map(float, bbox)
    direction = rule.get("dir")
    if direction not in {"h", "v"}:
        direction = "h" if abs(right - left) >= abs(bottom - top) else "v"
    if direction == "h":
        return "h", (top + bottom) / 2.0, min(left, right), max(left, right)
    return "v", (left + right) / 2.0, min(top, bottom), max(top, bottom)


def _cell_edge_segments(
    cell_bboxes: list,
) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    """The border segments a rendered table's own CSS will stroke.

    `th, td { border: 1px solid }` draws all four edges of every cell, so
    each cell bbox contributes two horizontal segments -- its top and its
    bottom, keyed by y -- and two vertical ones, keyed by x. Both lists
    hold `(axis, start, end)`, the form `_segments_cover` consumes.
    """
    horizontal: list[tuple[float, float, float]] = []
    vertical: list[tuple[float, float, float]] = []
    for bbox in cell_bboxes:
        left, top, right, bottom = map(float, bbox)
        horizontal.append((top, left, right))
        horizontal.append((bottom, left, right))
        vertical.append((left, top, bottom))
        vertical.append((right, top, bottom))
    return horizontal, vertical


def _segments_cover(segments, axis: float, start: float, end: float) -> bool:
    """Whether co-linear `segments` cover `[start, end]` without a gap.

    The same evidence `codegen/ops.py:_segments_cover_rule` demands before
    it suppresses a rule, and for the same reason: a border that merely
    lands somewhere on a long rule has not replaced it, and dropping it
    then deletes a line nothing redraws. Only the union of the segments on
    this rule's own axis, reaching from its start to its end, proves the
    table draws the whole thing itself.
    """
    intervals = sorted((low, high) for value, low, high in segments
                       if abs(value - axis) <= BORDER_TOL)
    reach = start
    for low, high in intervals:
        if low > reach + BORDER_TOL:
            break
        reach = max(reach, high)
        if reach >= end - BORDER_TOL:
            return True
    return False


def _inside_table(bbox, table_bboxes) -> bool:
    """Whether `bbox` lies wholly within some rendered table's bbox."""
    left, top, right, bottom = map(float, bbox)
    left, right = min(left, right), max(left, right)
    top, bottom = min(top, bottom), max(top, bottom)
    return any(
        left >= min(tl, tr) - BORDER_TOL and right <= max(tl, tr) + BORDER_TOL
        and top >= min(tt, tb) - BORDER_TOL
        and bottom <= max(tt, tb) + BORDER_TOL
        for tl, tt, tr, tb in (map(float, table) for table in table_bboxes))


def _table_owned(graphics: dict, tables: list[dict]) -> dict:
    """`graphics` with everything a rendered table draws itself removed.

    A table reaches the page twice over: `_table_html` emits a real
    `<table>`, whose rows the BROWSER flows to its own font metrics and
    whose grid the browser then strokes at those flowed boundaries, while
    every rule the source PDF drew -- the table's own lattice included --
    was also being emitted here as an absolutely positioned `.graphic` at
    its SOURCE y. The two never agree, because no substitute font
    reproduces the original's row pitch exactly, so each lattice rule
    landed a few points off its row boundary: a line struck through the
    middle of every row's text, in every table of every document. tes2
    draws its lattice as 505 stroked rects rather than lines, so `boxes`
    needs the identical treatment or the same defect simply arrives as
    boxes.

    Two things make a rule the table's own, and both are required to be
    conservative about decorations that merely live near a table:

    * the table's cell edges COVER it end-to-end (`_segments_cover`) --
      `codegen/ops.py:consumed_rules`' test, ported to the `bbox` rule
      shape. It is what spares tes6 page 2's frame verticals, which run
      from y=114.8 to y=347.24 while the biodata table only covers
      148.82..194.17 of that; and
    * it lies wholly INSIDE a rendered table's bbox. This part is specific
      to a reflowed target: a line inside the table's area cannot be drawn
      correctly at source co-ordinates no matter what, since the grid it
      belonged to has moved. It is what catches tes6 page 2's IPK/Predikat
      table, whose source left border sits 2.4pt inside the measured cell
      edge -- too far for any sane tolerance, and reported as "bordernya
      tumpang tindih".

    `tables` holds `{"bbox", "cells"}` for the tables this page actually
    renders; a suspect (skipped) or empty table must not be in it, or its
    rules would vanish with nothing drawing them.
    """
    if not tables:
        return graphics
    table_bboxes = [table["bbox"] for table in tables if table.get("bbox")]
    horizontal, vertical = _cell_edge_segments(
        [bbox for table in tables for bbox in table["cells"]])

    def owned(bbox, spans) -> bool:
        return all(
            _segments_cover(horizontal if direction == "h" else vertical,
                            axis, start, end)
            for direction, axis, start, end in spans
        ) or _inside_table(bbox, table_bboxes)

    rules = []
    for rule in graphics.get("rules", []):
        span = _rule_axis(rule)
        if span is not None and owned(rule["bbox"], [span]):
            continue
        rules.append(rule)

    boxes = []
    for box in graphics.get("boxes", []):
        bbox = box.get("bbox")
        # A filled box paints something no table border reproduces, so it
        # is never "already drawn" however well its outline matches.
        if bbox and not _safe_color(box.get("fill")):
            left, top, right, bottom = map(float, bbox)
            edges = [("h", top, left, right), ("h", bottom, left, right),
                     ("v", left, top, bottom), ("v", right, top, bottom)]
            if owned(bbox, edges):
                continue
        boxes.append(box)

    return {**graphics, "rules": rules, "boxes": boxes}


def _graphics_html(graphics: dict,
                   tables: list[dict] | None = None) -> list[str]:
    graphics = _table_owned(graphics, tables or [])
    markup = []
    rules_markup = []
    for rule in graphics.get("rules", []):
        bbox = rule.get("bbox")
        if not bbox:
            continue
        left, top, right, bottom = map(float, bbox)
        direction = rule.get("dir")
        if direction not in {"h", "v"}:
            direction = "h" if abs(right - left) >= abs(bottom - top) else "v"
        measured = (abs(bottom - top) if direction == "h"
                    else abs(right - left))
        recorded = float(rule.get("width") or 0.0)
        # The wider of the stroke the PDF set and the extent the rule's
        # bbox measures: ingest merges parallel strokes within
        # `AXIS_TOL` into one rule whose bbox is their union, so a band
        # drawn as three 0.57pt strokes -- `tes`'s masthead rule, 1.42pt
        # of ink -- carries the stroke of one and the extent of all.
        thickness = max(0.1, recorded, measured) if (recorded or measured) \
            else 0.5
        if direction == "h":
            left_pos = min(left, right)
            top_pos = (top + bottom) / 2.0 - thickness / 2.0
            width = abs(right - left)
            height = thickness
            css_class = "horizontal"
        else:
            left_pos = (left + right) / 2.0 - thickness / 2.0
            top_pos = min(top, bottom)
            width = thickness
            height = abs(bottom - top)
            css_class = "vertical"
        style = (f"left:{_number(left_pos)}pt;top:{_number(top_pos)}pt;"
                 f"width:{_number(width)}pt;height:{_number(height)}pt")
        rules_markup.append(
            f'<span class="graphic rule {css_class}" aria-hidden="true" '
            f'style="{style}"></span>')

    for box in graphics.get("boxes", []):
        bbox = box.get("bbox")
        stroke = bool(box.get("stroke"))
        fill = _safe_color(box.get("fill"))
        if not bbox or (not stroke and not fill):
            continue
        left, top, right, bottom = map(float, bbox)
        border_width = max(0.1, float(box.get("width") or 0.5))
        style = (
            f"left:{_number(min(left, right))}pt;top:{_number(min(top, bottom))}pt;"
            f"width:{_number(abs(right - left))}pt;"
            f"height:{_number(abs(bottom - top))}pt;"
        )
        style += (f"border-width:{_number(border_width)}pt"
                  if stroke else "border:none")
        if fill:
            style += f";background:{fill}"
        markup.append(
            f'<span class="graphic box" aria-hidden="true" '
            f'style="{style}"></span>')
    return markup + rules_markup


def _drawn_tables(pack, entries: list[dict]) -> list[dict]:
    """`{"bbox", "cells"}` for each table on a page that reaches the HTML.

    Only a table that is actually emitted draws borders, so only its
    geometry may suppress a rule. A `low_token_reality` table is skipped
    (see `to_html`) and a table whose manifest entry and CSV hold no
    header and no body renders as nothing at all -- crediting either with
    the source's lattice would delete lines and draw nothing in their
    place.
    """
    drawn = []
    for entry in entries:
        if entry.get("suspect") == "low_token_reality":
            continue
        header, body = table_with_header(entry, pack.table_rows(entry["id"]))
        if not header and not body:
            continue
        cells = pack.table_cells(entry["id"])
        drawn.append({
            "bbox": entry.get("bbox"),
            "cells": [cell["bbox"] for row in (cells or []) for cell in row
                      if cell and cell.get("bbox")],
        })
    return drawn


def _page_css(pages_index) -> str:
    """`@page` rules that make a print of this HTML page-for-page.

    The screen layout is a fixed-size `.page` box per source page. A
    browser printing that box on its DEFAULT sheet -- Letter with 1.27cm
    margins in Chrome -- fits an A4 page into a smaller printable area
    and spills its tail onto a blank sheet of its own: a two-page A4
    document printed as four. `@page { size; margin: 0 }` makes the sheet
    the page. Pages of a second size get a named page each, so a mixed
    document (a landscape appendix after portrait pages) still prints
    every page on a sheet of its own size.
    """
    sizes: list[tuple[float, float]] = []
    per_page: list[tuple[int, int]] = []
    for page in pages_index:
        size = (float(page.get("width") or 612.0),
                float(page.get("height") or 792.0))
        if size not in sizes:
            sizes.append(size)
        per_page.append((int(page["n"]), sizes.index(size)))
    if not sizes:
        return ""
    rules = [f"@page {{ size: {_number(sizes[0][0])}pt "
             f"{_number(sizes[0][1])}pt; margin: 0; }}"]
    for index, (width, height) in enumerate(sizes[1:], start=1):
        rules.append(f"@page size{index} {{ size: {_number(width)}pt "
                     f"{_number(height)}pt; margin: 0; }}")
    for n, index in per_page:
        if index:
            rules.append(f"#page-{n} {{ page: size{index}; }}")
    return "\n" + "\n".join(rules) + "\n"


def to_html(pack, out, *, embed_images: bool = False) -> Path:
    manifest = pack.manifest()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tables_by_page: dict[int, list[dict]] = {}
    tables_by_id: dict[str, dict] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry)
        tables_by_id[entry["id"]] = entry

    parts = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             f"<title>{html.escape(str(manifest['source']))}</title>",
             f"<style>{_CSS}{_page_css(manifest['pages_index'])}</style>"
             "</head><body>"]

    for page in manifest["pages_index"]:
        page_width = float(page.get("width") or 612.0)
        page_height = float(page.get("height") or 792.0)
        image_records = _unique_image_records(
            list(pack.page_images(page["n"])))
        scanned = (page.get("ocr_conf") is not None
                   or manifest.get("kind") == "scanned")
        scan = None
        if scanned:
            # The scan itself is the page. It is drawn first, under
            # everything, and the OCR layer over it is made invisible
            # (`.page.ocr`): a substitute face printed over a scan
            # doubled every line of gelombang3's example3, while a
            # transparent layer keeps the text selectable and searchable
            # -- the searchable-PDF convention.
            full = [record for record in image_records
                    if _is_full_page_image(record, page_width, page_height)]
            image_records = [record for record in image_records
                             if record not in full]
            if full:
                scan = full[0]
        page_style = (f"--page-width:{_number(page_width)}pt;"
                      f"--page-height:{_number(page_height)}pt")
        page_class = "page ocr" if scanned else "page"
        parts.append(
            f'<section class="{page_class}" id="page-{page["n"]}" '
            f'style="{page_style}">')
        parts.append('<div class="page-content native-layout">')
        border_rules = page_border_rules(pack.page_graphics(page["n"]))
        # See `_table_html`'s `ruled`: an empty rule list is a
        # measurement only where graphics were captured off a digital
        # page.
        ruled = bool(border_rules) or scanned \
            or not pack.has_page_graphics(page["n"])
        if scan is not None:
            markup = _image_html(pack, dict(scan, bbox=[0, 0, page_width, page_height]),
                                 embed_images,
                                 _layout_style([0, 0, page_width, page_height]) + ";z-index:0",
                                 out)
            if markup:
                parts.append(markup.replace('<figure class="image"',
                                            '<figure class="image scan"', 1))
        parts.extend(_graphics_html(pack.page_graphics(page["n"]),
                                    _drawn_tables(pack,
                                                  tables_by_page.get(page["n"],
                                                                     []))))
        emitted_tables: set[str] = set()
        blocks = pack.page_blocks(page["n"])
        # A colon column is a property of the PAGE, not of one block:
        # `tes`'s biodata and `tes5`'s two boxed regions each stack their
        # colons at one x, and it takes two lines to prove that a layout
        # is columnar at all. Table lines are excluded for the reason
        # `codegen/ops.py:_colon_columns` gives -- a colon inside a cell
        # is placed by its grid and has no business voting on where a
        # prose block's column sits.
        roles = {block["id"]: block["role"] for block in blocks}
        lines_by_block: dict[str, list[dict]] = {}
        for line in pack.page_lines(page["n"]):
            if roles.get(line.get("block")) == "table" or not line.get("bbox"):
                continue
            lines_by_block.setdefault(line.get("block"), []).append(line)
        colon_cols = colon_columns(lines_by_block)
        recorded_names = {Path(record["name"]).name for record in image_records}
        image_records.extend(
            {"name": image.name, "bbox": None}
            for image in sorted(
                (pack.root / "images").glob(f"p{page['n']:04d}_*"))
            if image.name not in recorded_names
        )
        elements = [
            (float((block.get("bbox") or [0, float("inf")])[1]),
             order, "block", block)
            for order, block in enumerate(blocks)
        ]
        elements.extend(
            (float(record["bbox"][1]) if record.get("bbox") else float("inf"),
             len(blocks) + order, "image", record)
            for order, record in enumerate(image_records)
        )
        for top, _, kind, payload in sorted(elements):
            bbox = payload.get("bbox")
            layout_style = _layout_style(bbox)
            if kind == "image":
                markup = _image_html(
                    pack, payload, embed_images, layout_style, out)
                if markup:
                    parts.append(markup)
                continue
            block = payload
            if block["role"] == "table":
                # Ingest-internal placeholder text (see
                # ingest/roles.py:make_table_stub_block) -- the real table
                # is rendered here from the manifest/CSV data so following
                # content stays after it in source order.
                table_id = block.get("table_id")
                entry = tables_by_id.get(table_id)
                if entry is not None:
                    emitted_tables.add(entry["id"])
                    if entry.get("suspect") == "low_token_reality":
                        warnings.warn(
                            f"html: table {entry['id']}: flagged suspect "
                            "(low_token_reality); table skipped to avoid "
                            "drawing a garbage grid over prose")
                    else:
                        parts.append(_table_html(
                            entry,
                            pack.table_rows(entry["id"]),
                            pack.table_cells(entry["id"]),
                            layout_style,
                            _parent_cells(pack, tables_by_id, entry),
                            border_rules,
                            ruled,
                        ))
                continue
            text = _text_html(block["text"])
            classes, style = _block_presentation(
                block, page_width, layout_style)
            placed = (_placed_lines(block, lines_by_block.get(block["id"], []),
                                    colon_cols)
                      if bbox and block["text"].strip() else None)
            if placed is not None:
                parts.append(_placed_html(block, placed, style))
                continue
            open_block = (f'<div class="{classes}"'
                          f' style="{html.escape(style, quote=True)}">')
            if block["role"] == "heading":
                parts.append(f"{open_block}<h2>{text}</h2></div>")
            elif block["text"].strip():
                parts.append(f"{open_block}<p>{text}</p></div>")
        for entry in tables_by_page.get(page["n"], []):
            if entry["id"] in emitted_tables:
                continue
            if entry.get("suspect") == "low_token_reality":
                warnings.warn(
                    f"html: table {entry['id']}: flagged suspect "
                    "(low_token_reality); table skipped to avoid drawing "
                    "a garbage grid over prose")
                continue
            # A table with no stub block never entered the loop above, so
            # its position has to come from the manifest entry rather than
            # from an owning block's bbox. Without it the absolute layout
            # drops the table at the container origin, on top of the prose
            # that still holds its words -- a stream table's text is not
            # excluded from the page (see ingest/__init__.py), which is
            # exactly why it has no stub.
            parts.append(_table_html(
                entry,
                pack.table_rows(entry["id"]),
                pack.table_cells(entry["id"]),
                _layout_style(entry.get("bbox")),
                _parent_cells(pack, tables_by_id, entry),
                border_rules,
                ruled,
            ))
        parts.append("</div>")
        parts.append("</section>")

    parts.append("</body></html>")
    out.write_text("\n".join(parts), encoding="utf-8")
    return out
