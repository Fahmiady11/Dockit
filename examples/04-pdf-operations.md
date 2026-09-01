# Example 4: cut, combine, diff, shrink, and screenshot a PDF

`pdf-ops` works directly on PDFs — no `dockit ingest` step, no docpack.

## Setup

```
uv run python examples/build_samples.py
export PATH="$PWD/.venv/bin:$PATH"   # after ./setup.sh, puts `dockit` on PATH
mkdir -p /tmp/dockit-examples
```

## `split`: by range, and by a fixed page count

```
dockit split examples/samples/tables.pdf -o /tmp/dockit-examples/split-range --ranges "1"
dockit split examples/samples/report.pdf -o /tmp/dockit-examples/split-every --every 1
```

```json
{"ok":true,"cmd":"split","out":["/tmp/dockit-examples/split-range/part-001.pdf"],
 "stats":{"parts":1}}
{"ok":true,"cmd":"split",
 "out":["/tmp/dockit-examples/split-every/part-001.pdf",
        "/tmp/dockit-examples/split-every/part-002.pdf"],
 "stats":{"parts":2}}
```

`--every 1` on the 2-page report yields one PDF per page. `--at-blank`
(not shown here) splits only on pages with **no extractable text at all**;
a page with a little text (even a lone page number) is kept, and any page
it does treat as a boundary is named in a warning rather than silently
dropped.

## `merge` and `insert`

```
dockit merge examples/samples/report.pdf examples/samples/tables.pdf \
  -o /tmp/dockit-examples/merged.pdf
dockit insert examples/samples/report.pdf --file examples/samples/invoice.pdf \
  --at 1 -o /tmp/dockit-examples/inserted.pdf
```

```json
{"ok":true,"cmd":"merge","out":["/tmp/dockit-examples/merged.pdf"],
 "stats":{"inputs":2}}
{"ok":true,"cmd":"insert","out":["/tmp/dockit-examples/inserted.pdf"],
 "stats":{"at":1}}
```

`insert --at 1` places `invoice.pdf` after page 1 of `report.pdf` (so it
becomes the new page 2).

## `compare`: only the changed page is reported

Build an edited copy of `report.pdf` with page 2's heading and body changed
(same layout code as `tests/fixtures.make_text_pdf`, just a different
Appendix):

```
uv run python -c "
from fpdf import FPDF
pdf = FPDF(orientation='P', unit='pt', format='A4')
pdf.set_auto_page_break(auto=True, margin=40)
pdf.add_page()
pdf.set_font('helvetica', 'B', 18)
pdf.cell(0, 24, 'Quarterly Operations Review', new_x='LMARGIN', new_y='NEXT')
pdf.set_font('helvetica', '', 11)
pdf.multi_cell(0, 14, 'This document summarises operational performance for the period under review, covering throughput, error rates and staffing across all regional units.')
pdf.add_page()
pdf.set_font('helvetica', 'B', 18)
pdf.cell(0, 24, 'Appendix A - Revised', new_x='LMARGIN', new_y='NEXT')
pdf.set_font('helvetica', '', 11)
pdf.multi_cell(0, 14, 'Supporting detail and methodology notes, updated after the Q3 review.')
pdf.output('/tmp/dockit-examples/report-edited.pdf')
"
dockit compare examples/samples/report.pdf /tmp/dockit-examples/report-edited.pdf \
  -o /tmp/dockit-examples/diff
```

```json
{"ok":true,"cmd":"compare","out":["/tmp/dockit-examples/diff"],
 "stats":{"pages":2,"changed_count":1,"unchanged":1,
          "changed":[2],"changed_truncated":false},
 "next":"read /tmp/dockit-examples/diff/report.json"}
```

Note what's absent: no `content` field. Changed-page numbers are numeric
metadata about the diff, not document text, so they live in `stats` — capped
at a fixed sample size (`changed_truncated` says whether that cap bit), not
`--max-tokens`. The full detail, including the actual text diff, lives on
disk at `diff/report.json`. The file's top level holds `a`, `b`, `mode`,
`pages`, `changed`, and `details`; each entry in the `details` array looks
like this:

```json
{"page": 2,
 "text_diff": ["--- report.pdf:p2", "+++ report-edited.pdf:p2",
               "@@ -1,2 +1,2 @@",
               "-Appendix A", "-Supporting detail and methodology notes.",
               "+Appendix A - Revised",
               "+Supporting detail and methodology notes, updated after the Q3 review."],
 "similarity": 0.9985,
 "image": "/tmp/dockit-examples/diff/p0002_side.png"}
```

Only page 2 (the one that actually changed) gets a `_side.png` comparison
image; page 1 is untouched on disk.

## `compress`: before/after in one receipt

```
dockit compress examples/samples/report.pdf -o /tmp/dockit-examples/compressed.pdf --target screen
```

```json
{"ok":true,"cmd":"compress","out":["/tmp/dockit-examples/compressed.pdf"],
 "stats":{"before":1921,"after":1307,"ratio":0.6804,
          "target":"screen","images_resampled":0,"text_selectable":true}}
```

`before`/`after` are byte sizes; `ratio` is `after/before`. This sample has
no images, so `images_resampled: 0` — `compress` only shrinks the tables and
metadata overhead here. `text_selectable: true` means the output still has
a text layer (compression never rasterizes text-bearing pages to images).

## `rasterize`: pages to PNG

```
dockit rasterize examples/samples/report.pdf -o /tmp/dockit-examples/rasterized --dpi 150
```

```json
{"ok":true,"cmd":"rasterize","out":["/tmp/dockit-examples/rasterized"],
 "stats":{"images":2,"dpi":150,"format":"png"}}
```

One PNG per page, in `/tmp/dockit-examples/rasterized/`. Use `--pages` to
rasterize a subset, and `--format jpeg` for a smaller file at the cost of
lossy compression.
