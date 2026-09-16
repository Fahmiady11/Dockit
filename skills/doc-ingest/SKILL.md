---
name: doc-ingest
description: Turns a PDF, scan, or image into a docpack — a small indexed directory of per-page text, tables, and layout that an agent can query without loading the whole document. Handles digital text layers and OCR for scans automatically. Use when the user provides a PDF, scanned document, or photo of a document and you need to read, search, or understand its contents.
license: MIT
compatibility: Requires Python 3.14, the dockit venv (run ./setup.sh), tesseract-ocr (eng+ind), and poppler-utils. No network access needed.
---

# doc-ingest

Every other document skill starts here. This is the only step that touches
the original file.

## The command

    dockit ingest <input> -o <docpack-dir>

`<input>` may be a PDF, PNG, JPG, or TIFF.

## Then read the manifest, and only the manifest

    Read <docpack-dir>/manifest.json

**Never open `text.txt`.** It holds the entire document and exists only so
`dockit grep` has something to scan on disk. Opening it defeats the point of
this skill.

The manifest's `pages_index` gives you, per page: `chars`, `est_tokens`,
`tables`, `images`, `heading`, and `ocr_conf` (`null` on a digital page).
`toc` lists first-heading-per-page. `tables` lists every detected table with
`id`, `page`, `row_count`, `cols`, `header`, `strategy` (`lattice` or
`stream`), `confidence`, `continues` (the `id` of a table it carries on from,
or `null`), `adjacent` (the `id` of the table immediately to its LEFT on the
same page, or `null`), `suspect` (e.g. `"duplicate_header"`, `"low_token_reality"`, or absent), and
`font` / `header_font` — one font dict each for the table's body and its
header row, in the same six-key shape as a block's `font` (`name`, `size`,
`family`, `bold`, `italic`, `color`). These are two SCALAR values per table,
not per cell, and either can be `null` when no words could be measured inside
that region. `font` is measured on the table box MINUS its header band, so
the header never speaks for the body — which is why a two-row table (bold
header, one data row) reports a plain `font` and a bold `header_font`, and
why a table with a header but no body text reports `font: null`.
`header_font` is the one routinely worth checking on its own: it is what a
Word table's repeated header row should render in, and it commonly differs
from the body (e.g. bold where the body is not).
Use the manifest to decide which pages matter, then pull only those.

Per-cell table geometry is deliberately **not** in the manifest. A lattice
table's per-cell records go to a sidecar, `tables/<id>.bbox.json`, beside its
CSV; stream tables get none. Each entry is `{"bbox": [x0, top, x1, bottom],
"font": {...}, "lines": [[x0, top, x1, bottom], ...]}` or `null` for a cell
with nothing in it — a bbox, a font in the same six-key shape as a block's,
and `lines`, the bounding box of each line of text inside that cell (`[]`
for an empty one). `lines` is what lets a converter place a cell's text
where the source places it — centred, left, right — instead of always at
the cell's top left; it needs a v3 docpack (see below). They are kept out of
the manifest because they scale with CELL count (a 65×7 table is 455 records)
and would swamp the small index you read first — inlined, they once made
`manifest.json` cost 20× the document's own text. Never read them yourself;
they are geometry, not content. `font` and `header_font` stay in the manifest
precisely because they don't have this problem: they are two values per table
regardless of row or column count, and they remain the values the converters
actually render from.

`continues` and `adjacent` are the two "this is really part of another table"
links, and they are different axes: `continues` is VERTICAL and crosses pages
(a grade table carrying on with no repeated header), while `adjacent` is
HORIZONTAL and within one page (a "sejajar" layout — two half-width tables
that a human reads as one wider table, e.g. course numbers 1–32 on the left
and 33–63 on the right). Both are set from geometry, and both change how the
table's structure should be read — but they are disclosed differently, and
you have to read the manifest for one of them:

- `adjacent` is **always** named in the ingest receipt's `warnings`, because
  it changes STRUCTURE: `--to docx` will merge those tables into one. It is
  also named in `dockit table`'s `warnings` (and its `stats`) for either
  half of the pair.
- `continues` is **not** warned about. It is ordinary and expected on any
  multi-page table — a real two-page transcript sets
  `continues: p0001_t01` and reports `warnings: []` — so warning on it every
  time would be noise, not signal. Read it off the manifest entry (or off
  `dockit table`'s `stats`/`warnings` for that specific table).

**`adjacent` is honored only by `dockit convert --to docx`**, which merges a
side-by-side group into one wider Word table (headers and columns
concatenated left-to-right, rows paired by index). Everything else —
`--to html`, `--to json`, `dockit table`, and field retrieval — still treats
each member as its own separate table with its own `id` and its own
`tables/<id>.csv`. So a value in the right-hand member is at
`p0001_t02`-relative column indices there, not at the merged table's
offsets.

## Layout sidecars (docpack v4)

`manifest.json` now carries `"version": 4`. Since v2, a docpack writes three
more per-page sidecars beside `pages/NNNN.md` and `pages/NNNN.blocks.json`,
recording layout geometry that ingest previously measured and threw away.
They exist so a document can later be rebuilt as native Word output without
reopening the source PDF — nothing after ingest ever does. Like
`tables/<id>.bbox.json`, they scale with a page's own content rather than
with page count, which is why they are files and not manifest fields. v3
added one more piece of the same kind: each table's per-cell record (see
above) gained `lines`, the cell's own text extent, so a converter can place
a cell's text where the source places it instead of always at its top left.
v4 adds a second: each line's own runs (see the table below) gained `words`.

| File | Holds |
| --- | --- |
| `pages/NNNN.lines.json` | one record per text LINE: `{"block": "<block id>", "bbox": [...], "runs": [{"text": ..., "font": {...}, "words": [[x0, x1], ...]}]}`. `blocks.json` keeps one bbox and one font per whole block, so alignment, line spacing, and a line that mixes faces (`JUDUL :` bold, then a regular value) can only be read here. Empty on an OCRed page — scan geometry is too imprecise to infer layout from. |
| `pages/NNNN.graphics.json` | `{"rules": [...], "boxes": [...]}` — the page's vector strokes, merged back from the thousands of two-point segments a lattice is really drawn as into the rules a reader sees. A rule is `{"bbox", "width", "dir"}`, `dir` being `"h"` or `"v"`; a box adds `stroke` and `fill`. |
| `pages/NNNN.images.json` | `{"name", "bbox", "src"}` per image — where each file in `images/` actually sits on the page. `src` is `"content"`, `"annot"` (an image reachable only through an annotation's appearance stream, e.g. a seal) or `"pattern"` (a logo painted as a rect whose fill is a tiling pattern, the raster living in the pattern's own resources; its bbox is that rect). `bbox` is `null` when the position could not be established; it is never guessed. |

A run's `words` is a list of `[x0, x1]` pairs, one per whitespace-separated
token of that run's own `text`, in reading order — x only; a word's vertical
extent is font-metric-derived and identical for every word on a line, so it
carries nothing a consumer can use. The list is positionally aligned to
`text.split(" ")`, which is what lets the text be stored once rather than
twice: word 0's extent belongs to `text.split(" ")[0]`, and so on. Ingest
does not interpret them — it does not look for a colon, does not decide
anything is a label or a value, and does not know a run of words forms a
column with another line's. It only records where each word sits; a
converter is what may later look for meaning in the positions. Empty on an
OCRed page, for the same reason the whole `lines.json` sidecar is: OCR
recovers text, not geometry.

All of these, and the table sidecar, use this codebase's top-down point
convention — `[x0, top, x1, bottom]`, the same as every other bbox in a
docpack.

Nothing you would normally run reads them: they are for a converter, not for
an agent, and they cost far more to read than the page's own text. A docpack
ingested by an older dockit reports `"version": 1` — no line, graphics or
image sidecars, and bare bboxes with no fonts in `tables/<id>.bbox.json` —
`"version": 2`, which has all of that but no `lines` on a cell record — or
`"version": 3`, which has `lines` on a cell record but no `words` on a run.
A command that needs a later version says so and asks for a re-ingest rather
than guessing or rendering silently un-aligned.

## Getting content, cheaply

| You want | Command |
| --- | --- |
| The structure | `dockit outline <docpack>` |
| Where something is said | `dockit grep <docpack> "<pattern>" --context 2` |
| Specific pages | `dockit slice <docpack> --pages 3-5` |
| One table | `dockit table <docpack> p0003_t01 --format md` |

These four are the only commands that return document text, and every one of
them is bounded by `--max-tokens` (default 1500, set globally as
`dockit --max-tokens N <cmd> ...`). If a result says `"truncated": true`,
narrow the query rather than raising the budget. `grep` is
case-**insensitive** by default (`--ignore-case` defaults on); pass
`--no-ignore-case` for an exact-case match.

## Options that matter

    dockit ingest scan.pdf -o dp --ocr force --lang eng+ind
    dockit ingest photo.jpg -o dp --preprocess deskew,denoise,contrast
    dockit ingest big.pdf -o dp --pages 1-20 --render

- `--ocr auto` (default) OCRs only pages with no usable text layer. `force`
  OCRs every page; `never` fails loudly on a scan instead of guessing.
- `--lang` accepts `eng`, `ind`, or `eng+ind` — the only languages tesseract
  has trained data for here. Anything else fails with the installed list.
- `--pages` limits the work on a long document (e.g. `1-20,45`). Start here
  when a PDF is large.
- `--preprocess` takes a comma-separated subset of `deskew,denoise,contrast,
  grayscale`, applied only to pages that get OCRed. `deskew` also runs on its
  own whenever no `--preprocess` is given, because tesseract's own
  orientation check is cheap and rotation otherwise wrecks every bbox.
- `--render` writes page images to `render/`. Only pass it if you (or
  `pdf-codegen`'s `--verify`) will look at them.
- `--password <pw>` unlocks an encrypted PDF.

There is no `--dpi` flag for ingest: OCR always rasterizes at 300 dpi
internally, and tesseract's page-segmentation mode is fixed at automatic
(`--psm 3`) — neither is exposed on this CLI today. If OCR confidence is low,
the real levers are `--lang` (make sure it matches the document), `--preprocess
contrast` (helps low-contrast scans), and `--ocr force` (in case a bad
existing text layer is being trusted instead of being re-read). See
[OCR tuning](references/ocr-tuning.md) for what each buys you.

## Reading the receipt

    {"ok":true,"cmd":"ingest","out":["dp/"],
     "stats":{"pages":42,"kind":"mixed","tables":7,
              "est_tokens_full":41200,"est_tokens_manifest":900},
     "warnings":["low OCR confidence (< 80%) on page(s) 7, 22"],
     "next":"read dp/manifest.json"}

`kind` is `digital`, `scanned`, or `mixed`. When warnings name low-confidence
pages, treat text from those pages as unreliable and check the page image (if
rendered) before quoting it. A warning naming a table as having a
`duplicate_header` or `low_token_reality` flag means that table's structure is
unreliable — read the page directly rather than trusting its rows and columns.
`dockit codegen` skips a table flagged `low_token_reality` in absolute and
template mode, to avoid drawing a grid over prose -- flow mode does not check
`suspect` at all and still draws it. `dockit convert --to json` passes the
`suspect` field through unchanged; `--to docx` does not read it -- docx
decides whether to draw a table using its own, independent coverage test,
which can agree or disagree with `suspect`. A `duplicate_header` table is
still drawn everywhere (its content may still be useful).

## When it goes wrong

| Receipt code | What to do |
| --- | --- |
| `ENCRYPTED` | Ask the user for the password, then retry with `--password <pw>` |
| `NO_TEXT_LAYER` | You passed `--ocr never` on a scan. Drop that flag or use `auto`/`force`. |
| `BAD_INPUT` on `--lang` | Use `eng`, `ind`, or `eng+ind` |
| `MISSING_BACKEND` | Run `dockit doctor`, then follow the install hint it prints |
| `DAMAGED` | The file is corrupt. Say so; do not retry silently. |

Details: [OCR tuning](references/ocr-tuning.md) ·
[layout and reading order](references/layout.md) ·
[troubleshooting](references/troubleshooting.md)

## Next

- Named fields → the `doc-extract` skill
- Word, HTML, JSON, searchable PDF → the `doc-convert` skill
- Split, merge, compare, compress, rasterize → the `pdf-ops` skill (no
  docpack needed — it works on the original PDF directly)
