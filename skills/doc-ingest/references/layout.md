# Layout: blocks, roles, columns, reading order

Every page — digital or OCRed — is reduced to the same block shape, so
downstream code (markdown rendering, `doc-extract`'s anchor strategy,
`pdf-codegen`'s IR builder) never needs to know which path produced it.

## Block shape

Read via `pack.page_blocks(n)`, stored at `pages/NNNN.blocks.json`:

```json
{
  "id": "p0001_b03",
  "page": 1,
  "bbox": [72.0, 140.5, 320.0, 168.2],
  "role": "heading",
  "text": "Executive Summary",
  "font": {"name": "Helvetica-Bold", "size": 14.0,
           "family": "Helvetica", "bold": true, "italic": false,
           "color": "#000000"},
  "order": 2
}
```

`bbox` is `[x0, top, x1, bottom]` in points, measured from the page top — the
same coordinate space `pdfplumber` uses and the one `pdf-codegen` consumes
directly with no conversion. `order` is the reading-order index within the
page (0-based), already accounting for column splits.

`font` always carries six keys. `name` and `size` are the raw values read
off the document (a PDF font name and its point size, or `"ocr"` and an
estimated size on an OCRed page, or `""`/`0.0` for a table stub). `family`,
`bold`, `italic` and `color` are derived facts, added so a converter never
has to parse a font name itself: `family` is `name` with any PDF subset
prefix (e.g. `BAAAAA+`) and style suffix stripped, `bold`/`italic` are
booleans, and `color` is a `"#rrggbb"` string or `null`. On a digital page,
a text-role block (`heading`/`body`) has all four populated, with `color`
falling back to `null` when either the underlying colour space isn't
grayscale/RGB/CMYK, or no character's midpoint falls inside the block's
bbox (an invisible-text render mode, for instance). A `table`-role stub
never carries a measured `family`/`bold`/`italic` — table extraction
doesn't parse per-glyph font metadata, so those three are always `null`,
on a digital page or an OCRed one alike — but its `color` is the one
exception: on a digital page it is still filled in from the characters
inside the stub's own bbox, the same as for a text block, and only falls
back to `null` there for the same two reasons as above (most commonly
because the table's cells simply have no visible text to sample). On an
OCRed page every text-role block reports all four of `family`/`bold`/
`italic`/`color` as `null` — not because they are absent, but because OCR
sees pixels: family, weight, slant and colour are genuinely unknown, and
reporting `false` instead of `null` would fabricate a measurement a
consumer could not tell apart from a real one. Its `size` is the one key
that still carries a number, and that number is an ESTIMATE — the glyph
bounding-box height, which varies with ascenders and descenders and on a
real scan measured 8.4 where the same document's digital source says 11.0.
Treat it as a rough relative signal (heading vs body), never as a point
size: both Word converters deliberately leave the size unset for an OCRed
block rather than write the estimate into the document as if measured.

## `role` values

Only two roles are actually produced today: `"heading"` and `"body"`. Nothing
downstream assumes these are the only two roles that will ever exist — a
future block role (e.g. `"figure"`) would still get handled as generic text
rather than crash — but as shipped, every block you'll see is one of these
two.

A block becomes `"heading"` only when **both**:
- it spans at most 3 lines (`HEADING_MAX_LINES`), and
- its font size is at least 1.15x the page's body-size baseline
  (`HEADING_SIZE_RATIO`), or — on a digital page only — it's bold and larger
  than the baseline at all.

The 3-line cap is a hard structural rule, not a score: a block that "reads"
tall by size alone but runs to 4+ lines is always body text. This exists
because OCR block geometry is noisy (a single tall glyph or ascender-heavy
word can make a short slice of a paragraph measure "big") and a length gate is
the only thing that reliably keeps a long paragraph from being misread as a
heading.

## Column detection (the gutter heuristic)

Digital pages run a column split before line-grouping: every x-coordinate on
the page is marked "occupied" wherever a word's bounding box covers it. Any
contiguous *unoccupied* vertical band at least 18pt wide (`GUTTER_MIN_WIDTH`),
sitting strictly between 20% and 80% of the page width, is a candidate
gutter. If more than one qualifies, the widest one wins, and the page splits
into a left column and a right column at that point. A page with no
qualifying gutter is treated as single-column. OCR pages do not run this
column split — tesseract's own `block_num`/`par_num` grouping stands in for
it.

## Reading order and block segmentation

Within a column, words are grouped into lines by vertical position (3pt
tolerance), then lines are grouped into blocks. A new block starts when
**either**:
- the vertical gap to the previous line exceeds a page-self-calibrated
  threshold (the page's own median line-to-line gap, plus 4x the gaps'
  median absolute deviation, with a floor so a perfectly uniform page — e.g.
  a densely-set table — doesn't split on every line); or
- the line's font size differs from the previous line's by more than 0.5pt.

The size-change rule exists specifically so a heading sitting one line above
its body text (a small gap, well under the block-break threshold) still
starts a new block — otherwise the heading's size gets averaged away into
the body block's median and the heading is silently lost.

`order` is assigned left column first, then right column, each internally
top-to-bottom — i.e. read column 1 fully, then column 2, exactly as a human
reader of a two-column layout would.
