# Tables: lattice vs. stream

`dockit ingest` (via `dockit.ingest.tables`) tries two detection strategies
per page, in order, and uses whichever fires first — **it never mixes
results from both on the same page**:

1. **`lattice`** (confidence 0.9) — looks for actual ruled lines
   (`vertical_strategy`/`horizontal_strategy: "lines"`). This is the
   trustworthy path: if a table has visible borders in the source PDF, the
   row and column boundaries it reports are exact.
2. **`stream`** (confidence 0.6) — falls back to whitespace/text alignment
   (`vertical_strategy`/`horizontal_strategy: "text"`) when no ruled table
   was found. This is a *guess* based on how text lines up, and it is
   markedly less trustworthy: aligned prose (e.g. a list of label/value
   pairs, or justified paragraph text) can false-trigger as a "table" just
   as easily as a genuine borderless table can be found correctly.

The manifest's `tables[].strategy` field tells you which one fired for a
given `id`, and `tables[].confidence` gives you the number (0.9 or 0.6)
directly — check it before trusting a table's row/column structure for
anything load-bearing (a total, a line-item count). A `stream` result is a
reasonable starting point for a human or model to look at, not a value to
extract blind.

## Why a `stream` result carries confidence 0.6

There is no ground truth for a borderless table's boundaries — pdfplumber's
`stream` heuristic is inferring column edges from where text happens to
align, and ordinary body prose lines up in columns constantly by coincidence
(justified text, indented lists). 0.6 is deliberately the same number as
`doc-extract`'s default `--threshold`: a `table_with_header` or `table_cell`
strategy resolving *through* a stream-detected table sits right at the
resolution floor, which is the honest signal that it should be checked
rather than trusted outright.

## Rejected candidates and what they mean

A candidate that has a plausible row/column shape (>= 2 rows, >= 2 columns)
but where fewer than half its cells are filled is rejected and reported as a
warning (`... candidate table rejected (fill ratio ... below threshold ...)`)
rather than silently dropped. This usually means: the region really is a
table but it's sparse (many optional fields), or it's not a table at all and
the heuristic over-fired on aligned prose. Either way, no `tables[]` entry is
written for it — read the page directly.

A candidate whose header row contains a **repeated non-empty column name** is
still written, but flagged `"suspect": "duplicate_header"` with a warning.
This is the signature of two side-by-side tables (e.g. two semesters of a
transcript set next to each other) that got merged into one detected table.
Treat its rows as unreliable and read the page directly rather than indexing
into columns by position.

A `stream`-detected table where fewer than 90% of its cell tokens are actual
words on the page is still written, but flagged `"suspect": "low_token_reality"`
with a warning. This is the signature of a whitespace-aligned grid laid over
body prose: the heuristic found aligned text but cut through words to infer
columns, so the rows are fragments rather than data. The measurement applies to
`stream` tables only—a `lattice` table's text is removed from the page during
ruled-line extraction, so the same measurement would read near zero for a
perfectly good ruled table and flag every one of them. Treat a flagged `stream`
table as unreliable and read the page directly.

## What to do when a borderless table is missed entirely

If a table you can see in the rendered page doesn't appear in `tables[]` at
all:

1. Check the ingest warnings for a rejected-candidate message on that page —
   it may have been found and discarded for sparseness.
2. If nothing was found or rejected, the table has no ruled lines and its
   text doesn't align consistently enough for the `stream` heuristic to
   notice it at all (common with heavily merged/spanned cells). There is no
   CLI flag to force a re-detection with different settings — the fallback
   is to read the page's blocks directly (`dockit slice <docpack> --pages
   <n>`) and parse the values yourself, or write a `bbox` or `anchor`
   strategy against the specific cell(s) you need instead of a
   `table_with_header`/`table_cell` strategy.
