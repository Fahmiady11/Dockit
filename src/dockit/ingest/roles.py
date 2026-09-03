"""Shared block-role classification constants.

Both textlayer.py (digital PDFs) and ocr.py (scanned pages via tesseract)
independently score a block's height against a page baseline to decide
"heading" vs "body". Round 1 tried to make ocr.py safe by mirroring
textlayer.py's scoring; a reviewer showed that scoring alone can never be
made safe for OCR, because tesseract's block grouping (`block_num`,
`par_num`) has no font-size-drift re-split the way textlayer's blocks do --
a block can be geometrically tall in one spot (an ascender/descender word,
a stray large glyph) without being a heading anywhere else in it.

The fix that actually holds is structural, not a better score: a block
spanning more than HEADING_MAX_LINES lines is never a heading, full stop,
regardless of what its measured size reads. Real headings run one to three
lines; anything longer is prose no matter how it measures. This rule is
identical in both extraction paths, so it is defined once here and imported
by both rather than kept as the same magic number in two files that could
drift out of sync -- which is exactly the class of bug this whole task
round is about.
"""

# Real headings are 1-3 lines. 3 explicitly covers a heading that wraps
# across two or three lines -- e.g. a long title set narrow in a two-column
# layout -- while still excluding a multi-line paragraph that a noisy size
# score might otherwise misread as a heading (the reviewer's repro: a body
# block whose first line is a single tall word).
HEADING_MAX_LINES = 3

# A block scores "heading" when its size is at least this many times the
# page's body-size baseline. Was a duplicated literal in both textlayer.py
# and ocr.py; fix 3 (the block-segmentation gap-threshold round) moved it
# here for the same reason HEADING_MAX_LINES lives here -- two fix rounds
# in a row proved these files must change together whenever heading
# classification is adjusted, and a constant split across two files is an
# invitation for someone to tune only one of them later, silently.
HEADING_SIZE_RATIO = 1.15


# --- table/prose de-duplication (shared by textlayer.py and ocr.py) --------
#
# tables.extract_tables and the block extractors used to read the same
# words on a page with zero coordination: every table's cell text ended up
# duplicated inside a giant, badly-ordered "body" block on top of already
# being correctly extracted into tables/*.csv. The fix is to exclude any
# word that falls inside a detected table's bbox from prose-block building,
# and instead synthesize one short "table" role stub block in its place, so
# the page's markdown/blocks.json references the table once instead of
# repeating its cell data. This logic is identical for a digital page's
# real font words and a scanned page's OCR words, so it lives here once
# rather than as the same code in both files that could drift out of sync.


def word_in_any_table(x0: float, top: float, x1: float, bottom: float,
                      table_bboxes: list[dict] | None) -> bool:
    """True when a word's bounding box center falls inside any of
    `table_bboxes` (each ``{"id": ..., "bbox": [x0, top, x1, bottom]}``,
    pdfplumber's top-down point convention -- the same convention used
    everywhere else in this codebase).

    Callers must pass coordinates already in that same point space. OCR
    words are rasterized-image pixel coordinates at whatever dpi the page
    was rendered at; ocr.py already scales every word to point space
    (``scale = 72.0 / dpi``) before this is called, so no further
    conversion happens here -- a wrong scale upstream would silently
    misplace the exclusion region, which is exactly why ocr.py's own
    tests pin a non-1:1 dpi case.
    """
    if not table_bboxes:
        return False
    cx, cy = (x0 + x1) / 2.0, (top + bottom) / 2.0
    for entry in table_bboxes:
        bx0, btop, bx1, bbottom = entry["bbox"]
        if bx0 <= cx <= bx1 and btop <= cy <= bbottom:
            return True
    return False


def table_stub_text(table_id: str) -> str:
    """The short reference text a table's placeholder block carries in
    place of its (already extracted, in tables/<id>.csv) cell data."""
    return f"[table {table_id} -- see tables/{table_id}.csv]"


def make_table_stub_block(entry: dict, page_no: int) -> dict:
    """Build the one placeholder block that stands in for a detected
    table in a page's prose/block stream. `entry` is a table_bboxes item
    (``{"id": ..., "bbox": [...]}``); its bbox becomes the stub's bbox so
    it sorts into its true reading position by finalize_block_order,
    rather than just being appended at the end of the page.

    `font` carries the same six keys every other block's `font` does, so
    a page's blocks.json never mixes shapes by role. `name`/`size` keep
    their existing "" / 0.0 placeholder values -- other code may compare
    against them. `family`/`bold`/`italic`/`color` are `None`: a stub
    stands in for a region whose font was never measured (its text lives
    in tables/<id>.csv, extracted separately), so `None` is the honest
    "unknown" value -- the same convention used for OCR blocks, and for
    the same reason: `bold: False` would be a fabricated measurement, not
    an absence of one. `color` may still be overwritten by
    textlayer._assign_colors, which runs after this stub is appended to
    the block list on a digital page and fills in the region's actual
    dominant colour where it can.
    """
    table_id = entry["id"]
    return {
        "page": page_no,
        "bbox": [round(float(v), 2) for v in entry["bbox"]],
        "role": "table",
        "text": table_stub_text(table_id),
        "font": {"name": "", "size": 0.0,
                 "family": None, "bold": None, "italic": None, "color": None},
        "table_id": table_id,
    }


def finalize_block_order(blocks: list[dict], page_no: int) -> list[dict]:
    """Sort blocks by reading position (top, then x0) and (re)assign the
    sequential order/id fields.

    Only needed once table stub blocks have been merged into the ordinary
    prose/OCR blocks: a stub's position in the raw per-column (textlayer)
    or per-(block_num, par_num) (ocr) build order does not reflect where
    it visually sits on the page, so appending it and numbering in
    insertion order would break reading order for a page with a table
    followed by more prose.
    """
    blocks = sorted(blocks, key=lambda b: (b["bbox"][1], b["bbox"][0]))
    for order, block in enumerate(blocks):
        block["order"] = order
        block["id"] = f"p{page_no:04d}_b{order + 1:02d}"
    return blocks
