---
name: pdf-ops
description: Splits, merges, inserts, compares, compresses, and rasterizes PDFs directly, with no ingest step. Use when the user asks to cut up, combine, diff, shrink, or screenshot a PDF.
license: MIT
compatibility: Requires Python 3.14, the dockit venv (run ./setup.sh), pikepdf, Pillow, and poppler-utils (pdftoppm) for rasterize/compare's visual mode. No network access needed.
---

# pdf-ops

No docpack, no `doc-ingest` step — every command here reads and writes PDFs
(or PNG/JPEG rasters) directly.

## The six commands

    dockit split     in.pdf -o parts/ --ranges 1-5,6-10   # also --every N, --at-bookmarks, --at-blank
    dockit insert     base.pdf --file cover.pdf --at 1 -o out.pdf
    dockit merge      a.pdf b.pdf -o out.pdf
    dockit compare    v1.pdf v2.pdf -o diff/ --mode {text,visual,text+visual}
    dockit compress   in.pdf -o small.pdf --target {screen,ebook,prepress}
    dockit rasterize  in.pdf -o png/ --dpi 200 --pages 1-3 --format {png,jpeg}

## `split`

Exactly one mode flag is required per call — passing two, or none, is
`BAD_INPUT`:

- `--ranges 1-5,9` — explicit page groups, comma-separated, each becoming one
  output part.
- `--every N` — fixed-size chunks of `N` pages.
- `--at-bookmarks` — splits at every top-level PDF outline entry. **This
  genuinely works, but only against a PDF with real bookmarks** (an actual
  PDF outline/table-of-contents structure) — it raises `BAD_INPUT` if the
  source has none. This project's own test suite has no synthetic-fixture
  happy-path coverage for this mode, because `fpdf2` (used to build test
  fixtures) cannot produce bookmarks; treat it as implemented and reasonable,
  not as something exercised end-to-end against a real bookmarked PDF in
  this codebase's own tests. Verify the result against a real bookmarked
  file before relying on it for something important.
- `--at-blank` — splits wherever a page's extracted text is completely empty
  (`.strip() == ""` on `pypdf`'s `extract_text()`) — a genuinely blank page,
  not merely a short one. Every blank page becomes a split boundary and is
  itself excluded from every output part; the split receipt's `warnings`
  names exactly which page numbers were treated as blank, so you can confirm
  the split landed where you expected rather than guessing.

## `insert`

`--at N` means the inserted file's first page becomes page `N` (1-based) of
the output — pages before it stay put, pages from `N` onward in the base
document shift after the inserted content. Valid range is `1` to
`(base page count) + 1`; the latter appends at the end.

## `merge`

Concatenates every source in the order given, no options. At least one
source is required.

## `compare`

The token-sensitive operation. It writes `<out>/report.json` with every
changed page in full, plus a side-by-side PNG per changed page — and no
image for any unchanged page, which is what keeps reading the result cheap.
**Open only the pages `compare` names as changed.**

The CLI receipt reports a *sample*, not the full list, when a diff is large:

```json
{"ok":true,"cmd":"compare","out":["diff/"],
 "stats":{"pages":12,"changed_count":2,"unchanged":10,
          "changed":[3,9],"changed_truncated":false},
 "next":"read diff/report.json"}
```

`stats.changed` is capped at 300 entries; if the true count exceeds that,
`stats.changed_truncated` is `true` and `stats.changed_count` still gives you
the real total — `diff/report.json` on disk always holds every changed page
regardless of what the receipt sampled. There is no `content` field here:
`compare` is not one of the four retrieval commands, so changed-page numbers
live in `stats`, not `content`.

- `--mode text` — page text differs (via `difflib.unified_diff`, capped at 40
  lines per page in the receipt's own detail, full diff always in
  `report.json`).
- `--mode visual` — per-page render similarity (grayscale pixel agreement)
  below 0.995 counts as changed.
- `--mode text+visual` (default) — either signal marks a page changed.

A page present in only one of the two files is always reported changed, with
`only_in` naming which file has it.

## `compress`

Two independent levers, neither of them the system `gs` interpreter:
`pikepdf` recompresses object streams, and `Pillow` downsamples any embedded image
whose effective resolution exceeds the target DPI (`screen`=72, `ebook`=150,
`prepress`=300) by more than 10%, re-encoding it as JPEG quality 75. Text is
never rasterized.

```json
{"ok":true,"cmd":"compress","out":["small.pdf"],
 "stats":{"before":346648,"after":277842,"ratio":0.8015,
          "target":"screen","images_resampled":1,"text_selectable":true},
 "warnings":[]}
```

`text_selectable` compares extracted character counts before and after
(`pdftotext`) — `false` (with a warning) means the compression pass degraded
or destroyed the text layer, which distinguishes a real win from a
destructive one. Compression uses `pikepdf` rather than the common `gs`
PDF/PostScript interpreter specifically for licensing reasons: `gs` has been
AGPL-3.0 since version 9.56, and this project avoids AGPL components by
design, not merely because they happen to be absent from this machine.

## `rasterize`

Writes one image per selected page (`--pages`, default: every page) at
`--dpi` (default `200`; zero or negative is rejected as `BAD_INPUT`), as
`png` (default) or `jpeg`.

## When it goes wrong

| Receipt code | What to do |
| --- | --- |
| `BAD_INPUT` (split, no/multiple mode flags) | Pass exactly one of `--ranges`/`--every`/`--at-bookmarks`/`--at-blank` |
| `BAD_INPUT` (`--at-bookmarks`, no bookmarks) | Use `--ranges` or `--every` instead |
| `BAD_INPUT` (`--at-blank`, every page blank) | Use `--ranges` or `--every` instead |
| `NOT_FOUND` | Check the path |
| `DAMAGED` | The file is corrupt; do not retry silently |
| `ENCRYPTED` (`compress`) | Decrypt the file before compressing it |
| `BAD_INPUT` (`rasterize`, `--dpi <= 0`) | Use a positive value like 150 or 300 |

## Next

- Need to read or search a PDF's contents rather than operate on the file
  itself? → the `doc-ingest` skill.
