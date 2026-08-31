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
