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
same page, or `null`), `suspect` (e.g. `"duplicate_header"`, or absent), and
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
table's per-cell bboxes go to a sidecar, `tables/<id>.bbox.json`, beside its
CSV; stream tables get none. They are consumed by exactly one command,
`dockit convert --to docx-exact`, which needs them to position each cell.
They are kept out of the manifest because they scale with CELL count (a 65×7
table is 455 bboxes) and would swamp the small index you read first — inlined,
they once made `manifest.json` cost 20× the document's own text. Never read
them yourself; they are geometry, not content. `font` and `header_font` stay
in the manifest precisely because they don't have this problem: they are two
values per table regardless of row or column count.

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
`duplicate_header` means that table is probably two tables merged side by
side — read the page directly rather than trusting its rows and columns.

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
