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
"""

import statistics
from pathlib import Path

from .. import backends
from ..errors import DockitError

# Points of slack when deciding whether two edges "agree". Sized for the
# sub-point wobble in extracted line bboxes, not for design tolerance: a
# real centred title's two margins on the reference document agree to
# within 2pt, while a left-aligned block's disagree by hundreds.
ALIGN_TOL = 6.0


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
                    tol: float = ALIGN_TOL) -> str:
    """"left" | "center" | "right" | "justify" for one block's lines.

    Order matters, and it is not the obvious one. A SINGLE line satisfies
    "left edges are constant" and "right edges are constant" both,
    trivially -- so testing constancy first would call every centred title
    left-aligned. Centre is therefore tested before either edge rule, and
    it is the only test that consults the column: a centred line's two
    margins agree, and nothing about the line alone can tell you that.

    Without a column, the answer is "left". This design does not guess
    centre from one line -- the same principle as the report-anatomy
    design's "ambiguous regions warn rather than guess".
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
        # happen to agree (both are ~zero).
        if len(line_bboxes) >= 2:
            body = line_bboxes[:-1]
            if all(abs(b[0] - col_x0) <= tol and abs(b[2] - col_x1) <= tol
                   for b in body):
                return "justify"
        if all(abs((b[0] - col_x0) - (col_x1 - b[2])) <= tol
               for b in line_bboxes):
            return "center"

    if len(line_bboxes) >= 2 and right_const and not left_const:
        return "right"
    return "left"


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


def _side_width(cell_bbox: list[float], rules: list[dict], side: str,
                tol: float) -> float | None:
    x0, top, x1, bottom = cell_bbox
    horizontal = side in ("top", "bottom")
    target = {"top": top, "bottom": bottom, "start": x0, "end": x1}[side]
    best: float | None = None
    for rule in rules:
        if (rule["dir"] == "h") != horizontal:
            continue
        rx0, rtop, rx1, rbottom = rule["bbox"]
        axis = (rtop + rbottom) / 2.0 if horizontal else (rx0 + rx1) / 2.0
        if abs(axis - target) > tol:
            continue
        if horizontal:
            if not _covers(rx0, rx1, x0, x1):
                continue
        elif not _covers(rtop, rbottom, top, bottom):
            continue
        width = float(rule.get("width") or 0.0)
        if best is None or width > best:
            best = width
    return best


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


# A rule further than this below a heading's baseline belongs to something
# else on the page, not to that heading.
UNDERLINE_MAX_GAP = 12.0

# A heading's underline runs the width of the text column, near enough. A
# short rule at the same height is a table edge or a form field, not an
# underline.
SPAN_FRACTION = 0.8


def _encloses(box_bbox: list[float], block_bbox: list[float]) -> bool:
    bx0, btop, bx1, bbottom = box_bbox
    x0, top, x1, bottom = block_bbox
    return bx0 <= x0 and btop <= top and bx1 >= x1 and bbottom >= bottom


def classify_decorations(blocks: list[dict], rules: list[dict],
                         boxes: list[dict],
                         column: list[float] | None) -> tuple[dict, list[str]]:
    """Rules and boxes that no table consumed -> per-block decorations.

    Returns ``(decorations, warnings)``. `decorations` maps a block id to
    some of ``{"underline": width, "box": width, "box_group": [ids]}``.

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

    if column is not None:
        span_min = (column[1] - column[0]) * SPAN_FRACTION
        for index, rule in enumerate(rules):
            if rule["dir"] != "h":
                continue
            rx0, rtop, rx1, _ = rule["bbox"]
            if rx1 - rx0 < span_min:
                continue
            for block in blocks:
                if block.get("role") != "heading":
                    continue
                gap = rtop - block["bbox"][3]
                if 0 <= gap <= UNDERLINE_MAX_GAP:
                    block_id = block["id"]
                    width = float(rule.get("width") or 0.0)
                    # If this block already has an underline, keep the thicker one
                    if block_id in decorations and "underline" in decorations[block_id]:
                        existing = decorations[block_id]["underline"]
                        if width > existing:
                            decorations[block_id]["underline"] = width
                        discarded_rules += 1
                    else:
                        decorations.setdefault(block_id, {})["underline"] = width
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
                discarded_boxes += 1
            else:
                decorations.setdefault(block_id, {})["box"] = width
            continue
        group = [b["id"] for b in inside]
        for block in inside:
            decorations.setdefault(block["id"], {})["box_group"] = group

    warnings = []
    leftover_boxes = len([i for i in range(len(boxes)) if i not in used_boxes])
    leftover_rules = len([i for i in range(len(rules))
                          if i not in used_rules and rules[i]["dir"] == "h"])
    if leftover_boxes or leftover_rules or discarded_boxes or discarded_rules:
        msg = (f"docx-layout: {leftover_rules} rule(s) and {leftover_boxes} "
               f"box(es) matched no block and were not drawn")
        if discarded_rules or discarded_boxes:
            msg += (f"; {discarded_rules} rule(s) and {discarded_boxes} "
                    f"box(es) discarded as duplicates")
        warnings.append(msg)
    return decorations, warnings


def _emit_paragraph(document, block: dict, lines: list[dict],
                    column: list[float] | None, prev_block: dict | None):
    """One block -> one real Word paragraph carrying inferred properties."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    from .docx import _apply_font

    paragraph = document.add_paragraph()
    bboxes = [line["bbox"] for line in lines]

    alignment = infer_alignment(bboxes, column)
    paragraph.alignment = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
        "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
    }[alignment]

    size = (block.get("font") or {}).get("size")
    fmt = paragraph.paragraph_format
    fmt.line_spacing = infer_spacing(bboxes, size)
    left, first = infer_indent(block["bbox"], bboxes, column)
    fmt.left_indent = Pt(left)
    fmt.first_line_indent = Pt(first)
    fmt.space_before = Pt(infer_gaps(prev_block, block))
    # Never space_after -- see infer_gaps. One owner per gap.
    fmt.space_after = Pt(0)

    if lines:
        for index, line in enumerate(lines):
            if index:
                paragraph.add_run().add_break()
            for run_spec in line["runs"]:
                run = paragraph.add_run(run_spec["text"])
                _apply_font(run, run_spec.get("font"))
        return paragraph

    # No line records: an OCR'd page, which this target does not target but
    # must not crash on. The block's own text and font are all there is.
    run = paragraph.add_run(block.get("text", ""))
    _apply_font(run, block.get("font"))
    return paragraph


def _set_cell_borders(cell, sides: dict) -> None:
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
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), str(max(2, round(width * 8))))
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


def _emit_table(document, pack, block: dict, rules: list[dict]) -> None:
    from docx.shared import Pt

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
    table = document.add_table(rows=n_rows, cols=n_cols)
    table.autofit = False
    _zero_cell_margins(table)

    rows_list = list(table.rows)
    for r in range(n_rows):
        for c in range(n_cols):
            record = cells[r][c] if c < len(cells[r]) else None
            if record is None:
                continue
            cell = rows_list[r].cells[c]
            cell.width = Pt(record["bbox"][2] - record["bbox"][0])
            _set_cell_borders(cell, match_borders(record["bbox"], rules))
            text = rows[r][c] if c < len(rows[r]) else ""
            paragraph = cell.paragraphs[0]
            _apply_font(paragraph.add_run(text), record.get("font"))
            fmt = paragraph.paragraph_format
            fmt.space_before = Pt(0)
            fmt.space_after = Pt(0)


def _apply_decorations(paragraph, deco: dict) -> None:
    """Draw a heading's underline or a box around one paragraph.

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
    if deco.get("underline") is not None:
        sides = [("bottom", deco["underline"])]
    if deco.get("box") is not None:
        sides = [(s, deco["box"]) for s in ("top", "left", "bottom", "right")]
    if not sides:
        return
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    for side, width in sides:
        element = OxmlElement(f"w:{side}")
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), str(max(2, round(width * 8))))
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


def _emit_image(document, pack, record: dict) -> None:
    """One image as its own centred paragraph, sized from its bbox.

    A standalone image above the first heading -- a masthead logo -- is
    what this path exists for. Sizing from the bbox rather than the
    file's pixel dimensions keeps it the size the page drew it, not the
    size it happens to be stored at.
    """
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    path = pack.root / "images" / record["name"]
    if not path.is_file():
        return
    x0, top, x1, bottom = record["bbox"]
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(path), width=Pt(x1 - x0),
                                    height=Pt(bottom - top))


def to_docx_layout(pack, out, warnings: list | None = None) -> Path:
    backends.require("docx")
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.shared import Pt

    sink = warnings if warnings is not None else []
    pack.require_version(2)
    manifest = pack.manifest()
    document = Document()

    for index, page in enumerate(manifest["pages_index"]):
        width, height = page.get("width"), page.get("height")
        if width is None or height is None:
            raise DockitError(
                "BAD_INPUT",
                "docpack is missing page dimensions needed for docx-layout",
                hint="re-ingest the source PDF")

        section = (document.sections[0] if index == 0
                   else document.add_section(WD_SECTION.NEW_PAGE))
        section.page_width = Pt(width)
        section.page_height = Pt(height)

        page_no = page["n"]
        blocks = pack.page_blocks(page_no)
        lines_by_block: dict[str, list[dict]] = {}
        for line in pack.page_lines(page_no):
            lines_by_block.setdefault(line["block"], []).append(line)

        graphics = pack.page_graphics(page_no)
        border_rules = graphics["rules"] + box_edges(graphics["boxes"])

        column = text_column(blocks)
        # Margins from the content, never zero: flow needs somewhere to
        # lay out inside. docx_exact zeroes them because its grid owns
        # absolute position; this target does not.
        content = [b["bbox"] for b in blocks] or [[0.0, 0.0, width, height]]
        section.left_margin = Pt(max(0.0, min(b[0] for b in content)))
        section.right_margin = Pt(max(0.0, width - max(b[2] for b in content)))
        section.top_margin = Pt(max(0.0, min(b[1] for b in content)))
        section.bottom_margin = Pt(max(0.0, height - max(b[3] for b in content)))

        decorations, deco_warnings = classify_decorations(
            blocks, graphics["rules"], graphics["boxes"], column)
        sink.extend(deco_warnings)

        # The masthead gate is "above the first HEADING" (the case
        # _emit_image's docstring describes). Without a heading, fall back
        # to the page's first block of ANY role: a heading-less page is
        # the ordinary shape of page 2+ of a multi-page section, and
        # falling back to the page height there would pull every image on
        # it to the very top regardless of where it actually sits. Only a
        # genuinely empty page (no blocks at all) falls back to the page
        # height, where an image is unambiguously the only thing on it.
        headings = [b for b in blocks if b.get("role") == "heading"]
        if headings:
            first_top = min(b["bbox"][1] for b in headings)
        else:
            first_top = min((b["bbox"][1] for b in blocks), default=height)

        # Spec §11: images are placed inline in reading order; a
        # standalone image above the first heading is the sole exception,
        # becoming its own centred paragraph ahead of everything else.
        # Every record in `page_images` lands in exactly one of these two
        # lists -- never both, never neither -- so every image ends up
        # somewhere in the document once.
        masthead_images = []
        inline_images = []
        for record in pack.page_images(page_no):
            if record["bbox"][3] <= first_top:
                masthead_images.append(record)
            else:
                inline_images.append(record)
        for record in masthead_images:
            _emit_image(document, pack, record)
        inline_images.sort(key=lambda r: r["bbox"][1])

        prev_block = None
        img_index = 0
        for block in blocks:
            # Flush any inline image that sits above this block before
            # emitting it, so images interleave with blocks in reading
            # order instead of all trailing the text.
            while (img_index < len(inline_images)
                   and inline_images[img_index]["bbox"][1] < block["bbox"][1]):
                _emit_image(document, pack, inline_images[img_index])
                img_index += 1
            if block["role"] == "table":
                _emit_table(document, pack, block, border_rules)
                prev_block = block
                continue
            paragraph = _emit_paragraph(document, block,
                                        lines_by_block.get(block["id"], []),
                                        column, prev_block)
            _apply_decorations(paragraph, decorations.get(block["id"], {}))
            prev_block = block
        # Any inline image below every block on the page still has to land
        # somewhere -- at the end of it, in reading order.
        while img_index < len(inline_images):
            _emit_image(document, pack, inline_images[img_index])
            img_index += 1

    out = Path(out)
    document.save(str(out))
    return out
