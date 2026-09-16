---
name: doc-convert
description: Converts a docpack into Word (.docx), semantic HTML, JSON, or a searchable PDF with an invisible OCR text layer. Use when the user wants a document in a different format.
license: MIT
compatibility: Requires Python 3.14, the dockit venv (run ./setup.sh), python-docx, and (for pdf-searchable) tesseract-ocr and poppler-utils. No network access needed.
---

# doc-convert

Requires a docpack. If you don't have one yet, run the `doc-ingest` skill
first.

## The command

    dockit convert <docpack> --to <target> -o <out>

Targets, chosen with `--to`:

| Target | Output | Notes |
| --- | --- | --- |
| `docx` | Word document | Block roles map to Word styles (`heading` → Heading 2); detected tables become real Word tables via `python-docx`, never tab-aligned text. The only target that honors the manifest's `continues` and `adjacent` links — see below. |
| `docx-exact` | Word document, positionally replicated | Every block placed at its own absolute coordinates in a zero-margin grid, so the page reads exactly as it did in the source. Right choice when position matters more than editing. |
| `docx-layout` | Word document, editable flow | See below. |
| `html` | One semantic HTML file | Small embedded stylesheet, dark/light aware. `--embed-images` inlines every image as a base64 data URI so the whole document is one self-contained file; without it, images are written alongside as relative `images/...` links. |
| `json` | The canonical document tree, or resolved fields | See below. |
| `pdf-searchable` | The original PDF with an invisible OCR text layer | **Requires `--source <original.pdf>`** — the original file the docpack was ingested from, not the docpack itself. |

## `--to docx-layout` — editable flow, not positional replication

Where `docx-exact` places every block at its own absolute coordinates so the
page looks right, `docx-layout` rebuilds the page as native Word flow: real
paragraphs whose alignment, line spacing, and indent are *inferred* from the
source's own line geometry rather than copied as coordinates, real tables
whose cell borders come from the source's own vector rules (`match_borders`),
and each image becomes its own centred paragraph, in reading order — unless
the page printed it *beside* text rather than above it (a seal to the left of
an institution's name), in which case the image and the blocks that share its
vertical band, in their own column clear of it, become the two cells of one
borderless row so they stay abreast. Section
margins come from the content's own bounding box — including any image on
the page, not just text blocks — not zero, because flow needs somewhere to
lay out inside.

A table's merged cells are reproduced the same way: colspan and rowspan are
derived from the source's own cell geometry, not from any merged-cell marker
ingest would otherwise have to invent, and written as real Word merges
(`w:gridSpan`, `w:vMerge`) — so a header spanning two columns stays one cell
you can edit, not two cells that only look joined. When that geometry can't
be trusted to describe a safe merge, the table is emitted completely
unmerged instead, with a warning naming it, rather than guessed at — a table
that has silently swallowed a cell is a wrong document that looks right,
which is worse than one that is merely untidy.

A cell's text is placed where the source places it, not always at the top
left: horizontal alignment and vertical alignment are both inferred from
where the cell's own characters sit inside its own lattice rectangle,
measured cell by cell rather than assumed from the cell's row, column, or
role in the table. A cell that holds a record but no text writes an
explicit left/top rather than guessing further — the same values Word
would default to, stated rather than left implicit. Only a grid position
with no record at all (a `vMerge` continuation, or a position the source
never covered) is left to Word's own default, since there is nothing
there to state an alignment for.

A block whose text lines share a colon column becomes a three-column table
instead of a flowed paragraph — `label | : | value`, one row per line — so a
biodata-style block with several `Label : Value` lines comes out as a real,
editable table with its colons in their own column rather than as text with
a colon buried in the middle of each line. Two blocks whose colons agree to
within a small tolerance are read as sharing one column and are given the
same colon x in both of their tables, even where the source itself drew them
a point or two apart. A value that wraps stays inside its own cell — Word
wraps it there, it does not spill into a second row — and a source box drawn
tightly around such a block becomes that table's own border at the box's own
measured width, not a paragraph border (which cannot express a width wider
than the text column it surrounds). The same holds for a stroked box drawn
around any single block: it is emitted as a one-cell table at the box's own
geometry — the box's width, indented to the box's left edge, at least the
box's height with the text vertically centred inside — so two boxed
headings side by side stay two frames, and a portrait photo frame around a
short placeholder keeps its proportions instead of becoming a column-wide
strip. Cell text keeps its own font and colour;
unlike an ordinary detected table's cells (above), a key/value cell's
alignment is not inferred — there is no per-cell geometry record to infer it
from — so it sits at Word's own left/top default with no `w:jc` or
`w:vAlign` written for it. On the one reference document this behaves, this
is correct: every key/value block on it is left-set. A right-aligned value
would still come out left.

Not every `label : value` shape converts this way. A single such line on its
own is left as flowed text — one line cannot establish that a layout is
columnar, so a lone `NIM : 202531116` with nothing else nearby stays a
paragraph. A block that mixes columnar and non-columnar lines is left alone
entirely rather than partly converted — partial conversion would be worse
than none. And a page with no word-position geometry recognises no key/value
blocks at all, which today means every scanned page: OCR recovers text, not
position, so there is nothing to measure a colon column from.

Choose `docx-exact` when absolute position matters more than editability —
a form, a certificate, anything that must look identical to the source.
Choose `docx-layout` when someone will open the file in Word and edit it —
headings that reflow, tables whose columns can be resized, none of it
pinned to a coordinate. A source line break is preserved as its own line
break (`<w:br/>`), not joined into rewrappable prose — a multi-line
paragraph will not reflow if you edit one of its lines, only the
line-by-line structure is kept faithfully.

`docx-layout` needs a **docpack v4**: a v1, v2, or v3 docpack raises a
repairable `BAD_INPUT` naming re-ingestion. v1 lacks the per-line, graphics,
and image placement data entirely; v2 has all of that but not the per-cell
text extent that lets a cell's own alignment be read; v3 has that but not
the per-word `x` extents that let a colon column be recognised (the
key/value tables described above). Neither gap can be closed after the
fact — ingest is the only stage that ever opens the source PDF.

`docx-layout` is **digital-only**. A scanned page has no per-line records —
OCR recovers text, not geometry — so its blocks fall back to a single run
carrying the block's own text and font, with no inferred alignment or
spacing. OCR input is explicitly out of scope for this target; `docx` and
`docx-exact` remain the ones to use there.

## `--to docx` — the only target that merges linked tables

`--to docx` is the only target that acts on the manifest's two table-link
fields (see the `doc-ingest` skill for both):

- `continues` (VERTICAL, across pages) — a table and everything that carries
  on from it become ONE Word table with the combined rows and a single header,
  marked to repeat that header on every page it spans.
- `adjacent` (HORIZONTAL, within one page) — a side-by-side ("sejajar") group
  becomes ONE wider Word table: each member's columns and header concatenated
  left-to-right, rows paired by index, a shorter member padded with empty
  cells rather than dropping the taller member's rows.

Every other target — `--to html`, `--to json`, and also `dockit table` and
field retrieval — renders each table entry separately, exactly as its own
`tables/<id>.csv`. So a docpack whose manifest says `p0001_t02` is `adjacent`
to `p0001_t01` yields one 8-column table in Word and two 4-column tables
everywhere else. `--to json` reports `continues` per table but does not
report `adjacent` at all; read it from `manifest.json` if you need it.

## `--to docx` applies the source document's fonts

`--to docx` sets each run's font family, size, weight, slant, and colour
from the docpack's own measurements — paragraph and heading runs from the
block's `font`, table cells from the table entry's `font` (body rows) and
`header_font` (the header row). A merged side-by-side group (see above)
renders as one Word table, so it takes both fonts from its leftmost
(head) member only — the other members' fonts are not consulted.

Unknown values are left alone rather than guessed: an OCR'd page cannot
measure its own font, so `family`/`bold`/`italic` come back `None` on
those blocks, and the corresponding Word run property is simply never
set, leaving Word's own default face to stand. The size is skipped there
too: an OCR'd block's `size` is a glyph bounding-box height, not a point
size (it measured 8.4 against the same document's digital 11.0), so
writing it would fabricate a measurement. `--to docx-exact` applies the
identical rule, so the two converters agree on scanned input.
A subset-prefixed PDF
font name (e.g. `BAAAAA+LiberationSerif`) is never written to a run —
only the parsed `family` is, since the raw name matches no installed
font and would make Word substitute silently.

## `--to json` — two different shapes depending on `--schema`

    dockit convert <docpack> --to json -o out.json
    dockit convert <docpack> --to json -o out.json --schema schemas/invoice.json

Without `--schema`, the output is the full document tree: `source`, `kind`,
`toc`, and per page a `blocks` array plus a `tables` array (each with `id`,
`rows`, `row_count`, `continues`, `suspect`). **With** `--schema`, the shape
changes entirely — it emits exactly the resolved/unresolved/slices/stats
structure that `dockit fields` produces (see the `doc-extract` skill), not
the document tree. Don't pass `--schema` expecting a schema-filtered document
tree; you get the field-resolution result instead.

## `--to pdf-searchable`

    dockit convert <docpack> --to pdf-searchable -o out.pdf --source original.pdf --lang eng+ind

Pages that already carry a usable text layer are copied through byte for
byte — nothing is re-rendered or re-OCRed for them, so a mixed digital/scanned
document doesn't lose any quality on its digital pages. Only pages the
manifest recorded as OCRed (`ocr_conf` not null) get rasterized at 300 dpi,
re-OCRed with `--lang` (default `eng`; pass the same value you ingested
with), and merged in as a tesseract-produced single-page PDF with an
invisible text layer over the original page image. The result opens like any
other PDF but its text is selectable and searchable.

## `--embed-images` for HTML

Without it, `--to html` writes an `images/` directory next to the output file
and references it with relative paths — convenient if you're keeping the
whole docpack around, but the HTML file alone won't render images if moved.
With it, every image becomes a `data:` URI inline in the single HTML file —
larger file, but genuinely portable.

## When it goes wrong

| Receipt code | What to do |
| --- | --- |
| `BAD_INPUT` on `pdf-searchable` with no `--source` | Pass `--source <original.pdf>` — it cannot be inferred from the docpack alone |
| `MISSING_BACKEND` (`docx`) | Run `dockit doctor`; `python-docx` should already be present via `uv sync` |
| `MISSING_BACKEND` (`tesseract`/`pdftoppm`) | Needed only for `pdf-searchable`; install per the hint `dockit doctor` prints |
| `UNSUPPORTED` from tesseract during `pdf-searchable` | tesseract itself failed on a page; check `tesseract --list-langs` covers your `--lang` |

Details: [backends](references/backends.md) — the full dependency table with
licenses, and why PyMuPDF and the system PDF/PostScript interpreter (`gs`)
are avoided by design, not merely absent.

## Next

- Need PHP code that reconstructs the layout instead of a static file? →
  the `pdf-codegen` skill.
- Need to cut, combine, or shrink the PDF itself first? → the `pdf-ops`
  skill.
