# Troubleshooting ingest

## Encrypted files

`pdfplumber.open` raises on a password-protected PDF; ingest catches this and
raises `ENCRYPTED` before writing any docpack output. Ask the user for the
password and retry with `--password <pw>`. There is no way to detect or
brute-force a password from inside this skill — don't try.

## Damaged / unrecoverable xref tables

Any other failure to open the PDF (corrupt cross-reference table, truncated
file, non-PDF content with a `.pdf` extension) raises `DAMAGED`. This is a
structural failure, not a retry-able one: re-running ingest with different
flags will not fix a broken file. Tell the user the file is corrupt. If a
sibling copy or the original source is available, try that instead.

## Zero-text-layer scans

A page with `page.chars` empty (no glyphs at all) is always classified
`"scanned"` and goes to OCR under `--ocr auto` or `--ocr force`. Under
`--ocr never` it raises `NO_TEXT_LAYER` instead of silently producing an
empty page — this is deliberate: `--ocr never` is a promise that OCR won't
run, and a scan under that promise is a contradiction the caller needs to
know about, not a page that quietly comes back empty.

## "Sandwich" scans with a stale text layer

A page is classified `"digital"` — and OCR is skipped entirely — whenever its
character count is at or above the low-text floor (20 characters), **no
matter how much of the page is covered by a raster image**. This means a
scanned page that some other tool already OCRed and stamped a (possibly bad)
invisible text layer onto will be read via that existing layer, not
re-OCRed. This is intentional (existing text, however it got there, beats
discarding it and re-guessing), but if that existing layer is wrong, `--ocr
auto` will never fix it for you. Use `--ocr force` to make ingest ignore any
existing text layer and OCR every page fresh.

Below the 20-character floor, a page is only called `"scanned"` if a raster
image also covers at least half its area — a mostly-blank divider page with a
short heading and no image stays `"digital"` even though it has very little
text, because there's no image to justify sending it to OCR.

## Pages that render blank

If `--render` produces a blank-looking PNG for a page that should have
content, check the ingest receipt's warnings first — a table-detection or
image-extraction failure on that page is reported there, not silently
swallowed. If the manifest shows non-zero `chars` for that page but the
render looks blank, the render step itself failed (a `pdftoppm` problem, e.g.
a corrupt embedded image); run `dockit doctor` to confirm `pdftoppm` is
present and working, and try `dockit rasterize <the original file> -o out/
--pages <n>` directly to isolate whether it's an ingest-specific or a
rasterization-wide problem.

## Table warnings worth acting on

Two warning shapes specifically mean "don't trust this table's row/column
structure without checking the page":

- `table pXXXX_tNN header contains duplicate column name(s) (...)` — the
  table is probably two side-by-side tables that got merged into one during
  detection (common on wide pages with two same-shaped tables, e.g. a
  transcript listing two semesters per page). Read the page directly rather
  than iterating the table's rows.
- `stream candidate table rejected (fill ratio ... below threshold ...)` — a
  borderless-table detection attempt found a plausible grid shape but too
  many empty cells to trust; nothing was written for it. See
  `doc-extract/references/tables.md` for what to do next.
