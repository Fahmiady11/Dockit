"""tesseract invocation. Produces the same block shape as the text layer,
so every downstream stage is indifferent to how a page was read."""

import statistics
import subprocess

from .. import backends
from ..errors import DockitError
from .roles import (HEADING_MAX_LINES, HEADING_SIZE_RATIO,
                    finalize_block_order, make_table_stub_block,
                    word_in_any_table)

LOW_CONFIDENCE = 0.80


def available_languages() -> list[str]:
    backends.require("tesseract")
    done = subprocess.run(["tesseract", "--list-langs"], capture_output=True,
                          text=True)
    return [line.strip() for line in done.stdout.splitlines()[1:] if line.strip()]


def check_language(lang: str) -> None:
    have = available_languages()
    missing = [part for part in lang.split("+") if part not in have]
    if missing:
        raise DockitError(
            "BAD_INPUT", f"tesseract has no data for: {', '.join(missing)}",
            hint=f"installed languages are {', '.join(have)}; "
                 f"add more with `sudo apt install tesseract-ocr-<lang>`")


def ocr_page(image, page_no: int, dpi: int, lang: str = "eng", psm: int = 3,
            table_bboxes: list[dict] | None = None):
    """Return (blocks, mean_confidence). Confidence is 0.0-1.0.

    `dpi` must be the resolution `image` was rendered at -- the caller
    (ingest/__init__.py) passes the exact value it used to rasterize the
    page, so the render and the OCR pass can never drift apart. image.info's
    "dpi" metadata is deliberately not consulted as a source of scale:
    pdftoppm's PNGs happen to carry it today and PIL preserves it through
    preprocessing, but nothing enforces that for a hypothetical future
    caller, and a wrong scale here would silently corrupt every block's
    bbox -- coordinates that Task 14's PHP codegen consumes directly.

    `table_bboxes`, when given, is a list of ``{"id": ..., "bbox": [x0,
    top, x1, bottom]}`` entries (pdfplumber's 72-dpi point convention) for
    tables already detected on this page by tables.extract_tables -- see
    textlayer.extract_blocks for the digital-page half of this same fix.
    Every OCR word is already scaled to that same point space below
    (``scale = 72.0 / dpi``) before it is compared against these bboxes,
    so no further conversion happens at the comparison site; the scale
    step above is the one place a wrong dpi could silently misplace the
    exclusion region. A word whose center falls inside one of these
    bboxes belongs to a table, not to prose, and is dropped before
    grouping into blocks; one short "table" role stub block is
    synthesized per entry instead, positioned by the table's own bbox.
    Word-level OCR confidence is still counted for every recognized word
    regardless of table membership -- it is an engine-health signal for
    the whole page, independent of which blocks the text lands in.

    Role heuristic
    --------------
    Round 1 mirrored textlayer._make_block/_line_size: a block-wide max()
    word height compared against a page-wide median of individual word
    heights was replaced with a per-line median (cancels per-word
    ascender/descender noise), with a BLOCK represented by its FIRST
    line's median, same as textlayer._make_block's `_line_size(group[0])`.

    Role heuristic
    --------------
    Round 1 mirrored textlayer._make_block/_line_size: a block-wide max()
    word height compared against a page-wide median of individual word
    heights was replaced with a per-line median (cancels per-word
    ascender/descender noise), with a BLOCK represented by its FIRST
    line's median, same as textlayer._make_block's `_line_size(group[0])`.

    That mirroring was itself wrong, and a reviewer showed why: textlayer's
    "first line speaks for the block" is only safe because of two
    properties OCR does not share. First, textlayer's per-word `size` is
    PDF font metadata, invariant to glyph shape -- an OCR word's `h` is a
    bounding-box measurement that genuinely varies with ascenders and
    descenders line to line. Second, textlayer splits a block wherever
    font size drifts (see textlayer._starts_new_block), so by construction
    every line in a textlayer block is style-homogeneous with its first
    line. Tesseract's blocks come from `(block_num, par_num)` alone, with
    no such re-split, so a block's first line can be a geometric outlier
    (e.g. a body paragraph that happens to start with a single tall word
    like "Throughput,") while the rest of the block is ordinary body text
    -- and "first line speaks for the block" then misreads the whole
    paragraph as a heading, exactly the original bug, now triggered by
    outlier position instead of outlier presence.

    The fix that holds for noisy OCR geometry:
      - a LINE's height is the median of its words' heights (unchanged
        from round 1; cancels per-word ascender/descender noise)
      - a BLOCK's height is the MEDIAN OF ITS PER-LINE MEDIANS, never the
        first line alone and never a block-wide max -- an outlier line
        then averages out no matter where in the block it sits
      - the PAGE baseline is the median of the per-line medians across the
        page (unchanged from round 1)
      - independent of any of the above scoring, a block spanning more
        than HEADING_MAX_LINES lines (see roles.py) is never a heading --
        scoring on noisy geometry can't be made airtight, so a structural
        length gate backstops it in both this module and textlayer.py
    """
    backends.require("pytesseract", "tesseract")
    import pytesseract

    data = pytesseract.image_to_data(
        image, lang=lang, config=f"--psm {psm}",
        output_type=pytesseract.Output.DICT)

    scale = 72.0 / dpi
    grouped: dict[tuple, list[dict]] = {}
    confidences: list[float] = []

    for index, text in enumerate(data["text"]):
        text = (text or "").strip()
        conf = float(data["conf"][index])
        if not text or conf < 0:
            continue
        confidences.append(conf / 100.0)
        x0 = data["left"][index] * scale
        top = data["top"][index] * scale
        x1 = (data["left"][index] + data["width"][index]) * scale
        bottom = (data["top"][index] + data["height"][index]) * scale
        if table_bboxes and word_in_any_table(x0, top, x1, bottom, table_bboxes):
            continue
        key = (data["block_num"][index], data["par_num"][index])
        grouped.setdefault(key, []).append({
            "text": text,
            "line": data["line_num"][index],
            "x0": x0,
            "top": top,
            "x1": x1,
            "bottom": bottom,
            "h": data["height"][index] * scale,
        })

    # Split every block into its lines (same line_num key the text join
    # below uses) up front, so we can take each line's median height. The
    # page baseline is the median of ALL lines' medians on the page; a
    # block's own size is the MEDIAN OF ITS PER-LINE MEDIANS -- never the
    # first line alone and never a block-wide max, either of which lets a
    # single geometric outlier (wherever it sits) misread a body block as
    # a heading.
    block_lines: dict[tuple, list[list[dict]]] = {}
    block_line_medians: dict[tuple, list[float]] = {}
    all_line_medians: list[float] = []
    for key, words in grouped.items():
        lines: dict[int, list[dict]] = {}
        for word in words:
            lines.setdefault(word["line"], []).append(word)
        ordered = [group for _, group in sorted(lines.items())]
        block_lines[key] = ordered
        medians = [statistics.median([w["h"] for w in group]) for group in ordered]
        block_line_medians[key] = medians
        all_line_medians.extend(medians)

    body = statistics.median(all_line_medians) if all_line_medians else 1.0

    blocks = []
    for key, words in sorted(grouped.items()):
        ordered_lines = block_lines[key]
        text = "\n".join(
            " ".join(w["text"] for w in sorted(group, key=lambda w: w["x0"]))
            for group in ordered_lines)
        size = statistics.median(block_line_medians[key])
        # A block spanning more than HEADING_MAX_LINES lines is never a
        # heading, regardless of its measured size -- see roles.py. This
        # backstops the scoring above: OCR geometry is noisy enough that no
        # size-based rule alone can be made airtight.
        is_heading = (len(ordered_lines) <= HEADING_MAX_LINES
                      and size >= body * HEADING_SIZE_RATIO)
        blocks.append({
            "page": page_no,
            "bbox": [round(min(w["x0"] for w in words), 2),
                     round(min(w["top"] for w in words), 2),
                     round(max(w["x1"] for w in words), 2),
                     round(max(w["bottom"] for w in words), 2)],
            "role": "heading" if is_heading else "body",
            "text": text,
            # OCR sees pixels. family/bold/italic/colour are UNKNOWN, and
            # None says so; False would be a fabricated measurement a
            # consumer could not distinguish from a real one.
            "font": {"name": "ocr", "size": round(size, 2),
                     "family": None, "bold": None, "italic": None,
                     "color": None},
        })

    if not table_bboxes:
        # Original, unaffected behavior: order/id follow tesseract's own
        # (block_num, par_num) ordering (sorted(grouped.items()) above).
        for order, block in enumerate(blocks):
            block["order"] = order
            block["id"] = f"p{page_no:04d}_b{order + 1:02d}"
    else:
        for entry in table_bboxes:
            blocks.append(make_table_stub_block(entry, page_no))
        blocks = finalize_block_order(blocks, page_no)

    mean = sum(confidences) / len(confidences) if confidences else 0.0
    return blocks, mean
