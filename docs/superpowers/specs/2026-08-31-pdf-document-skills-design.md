# Design: Agent Skills for PDF & Scanned Document Processing

Date: 2026-08-31
Status: Approved (design), pending implementation plan
Repo: `/var/www/project-ai`

## 1. Purpose

Give AI coding agents a reliable, token-cheap way to work with PDFs and scanned
documents: pull out text, tables and key fields; convert to Word, HTML, JSON,
TCPDF, FPDF and searchable PDF; and perform routine PDF operations (split,
insert, merge, compare, compress, rasterize).

The governing constraint is token economy. A 42-page report holds roughly 41,000
tokens of text. An agent should be able to answer a question about it after
reading around 900. Every design decision below serves that ratio.

### Success criteria

1. An agent handed an arbitrary PDF or scan reaches a correct answer about its
   contents without loading the full document text into context.
2. All six conversion targets produce output that opens correctly in its native
   consumer (Word, a browser, `json.load`, `php`, a PDF reader with working text
   selection).
3. Field extraction resolves common document types with zero model calls after
   the first document of that type.
4. The same skill files work unmodified in Claude Code, Cursor, Codex, GitHub
   Copilot and Gemini CLI.
5. No AGPL-licensed component in the default install path.

### Non-goals

- Cloud OCR or document-AI services. Everything runs locally, offline, no API keys.
- A running server or MCP process.
- General-purpose document editing. Output is generated, not round-tripped.
- Languages beyond those tesseract has traineddata for (`eng`, `ind` present).

## 2. Decisions

| Decision | Choice | Reason |
| --- | --- | --- |
| Runtime | Python 3.14 | Strongest PDF and OCR ecosystem |
| Packaging | Portable repo, skills as source of truth, symlink install | One place to edit, works in every skills-compatible agent |
| Granularity | Five focused skills over one shared CLI | Trigger precision; a split job must not load extraction doctrine |
| Dependencies | Local only, venv, graceful degradation | No network, no keys, predictable |
| Field extraction | Deterministic first, model only for the remainder | Reproducible, and cheap after the first document |
| Licensing | Permissive only by default | Toolkit may be embedded in commercial work |
| Bootstrap | `uv` | No `pip3` or `ensurepip` on target box; no sudo needed |

## 3. Environment (verified 2026-08-31)

Present: `python3` 3.14.4, `php` 8.5.4 (gd, mbstring, zlib), `node` v22.22.3,
`pdftotext` 26.01.0, `pdftoppm`, `gs` 10.06.0, `tesseract` 5.5.0
(langs: `eng`, `ind`, `osd`), Pillow.

Absent: `pip3`, `ensurepip`, `qpdf`, `mutool`, `ocrmypdf`, `libreoffice`,
`pandoc`, PyMuPDF, pdfplumber, pypdf, python-docx.

Consequences: `python3 -m venv` cannot provision pip unaided, so `setup.sh`
bootstraps `uv`. Ghostscript is present but AGPL, so it is not used. Indonesian
OCR works out of the box, which matters for the expected document mix.

## 4. Architecture

```
PDF / PNG / JPG / TIFF
        |
        v
   dockit ingest  ---------> docpack/   (canonical intermediate)
        |                       |
        |                       +--> dockit grep | slice | table | outline
        |                       |        (retrieval: agent reads only these)
        |                       |
        |                       +--> dockit fields   -> fields.json
        |                       +--> dockit convert  -> docx | html | json | searchable pdf
        |                       +--> dockit codegen  -> TCPDF php | FPDF php
        v
   dockit split | insert | merge | compare | compress | rasterize
        (operates on PDFs directly, no docpack required)
```

`docpack` is the seam. Ingest is the only stage that touches raw input; every
other stage consumes `docpack`. Adding an output format means adding one
consumer, never touching ingest.

### 4.1 The docpack format

```
docpack/
  manifest.json            small, deterministic index; the agent's entry point
  pages/0001.md            per-page markdown, one file per page
  pages/0001.blocks.json   blocks with bbox, font, role (heading|body|table|figure)
  tables/p0003_t01.csv     one CSV per detected table
  tables/p0003_t01.bbox.json  per-cell bboxes, lattice tables only; the
                           sidecar `convert --to docx-exact` positions
                           cells from. Kept OUT of manifest.json because it
                           scales with cell count and would swamp the index
  images/p0002_i01.png     embedded images, extracted
  render/0002.png          page rasters, only when --render is passed
  slices/<field>.md        minimal excerpts written by `dockit fields`
  text.txt                 full plain text, for grep; never read directly
```

`manifest.json` is produced without any model call:

```json
{
  "source": "report.pdf",
  "sha256": "...",
  "pages": 42,
  "kind": "digital|scanned|mixed",
  "ocr": {"engine": "tesseract", "lang": "eng+ind", "mean_conf": 0.91,
          "low_conf_pages": [7, 22]},
  "toc": [{"page": 1, "level": 1, "text": "Executive Summary"}],
  "pages_index": [
    {"n": 1, "chars": 2140, "est_tokens": 535, "tables": 0, "images": 1,
     "heading": "Executive Summary", "ocr_conf": null}
  ],
  "tables": [{"id": "p0003_t01", "page": 3, "row_count": 14, "cols": 5,
              "header": ["Region", "Q1", "Q2", "Q3", "YoY"]}],
  "totals": {"est_tokens_full": 41200, "est_tokens_manifest": 900}
}
```

`kind` is decided per page and aggregated. A page counts as digital when it
carries a text layer whose character density and glyph coverage are plausible
for its area; otherwise it is scanned and goes to OCR. Blanket OCR is never
applied to a document that has a usable text layer, since it is both slower and
less accurate.

### 4.2 The receipt contract

No command prints unbounded document text to stdout. The four retrieval
commands (`outline`, `grep`, `slice`, `table`) return content in a `content`
field bounded by `--max-tokens`, default 1500; every other command is
text-free. Every command prints one JSON receipt, capped at 4 KB by default
and tunable with `--max-tokens`.

```json
{"ok": true, "cmd": "ingest", "out": ["docpack/"],
 "stats": {"pages": 42, "kind": "mixed", "ocr_pages": 9, "tables": 7,
           "elapsed_s": 11.3},
 "warnings": ["pages 7,22 OCR confidence <0.80"],
 "next": "read docpack/manifest.json"}
```

Failures use the same envelope, so an agent never parses a traceback:

```json
{"ok": false, "cmd": "ingest",
 "error": {"code": "ENCRYPTED", "message": "PDF is password protected"},
 "hint": "retry with --password, or run `dockit doctor` to check backends"}
```

Receipt shapes are golden-file tested. They are the agent-facing API and must
not drift silently.

### 4.3 Retrieval commands

```bash
dockit outline docpack/                              # TOC only
dockit grep    docpack/ "invoice total" --context 2  # page hits plus snippets
dockit slice   docpack/ --pages 3-5 --max-tokens 1500
dockit table   docpack/ p0003_t01 --format md
```

These exist so an agent can narrow before it reads. `text.txt` is present for
`grep` to scan on disk, and the skills instruct agents never to open it.

## 5. The five skills

Each `SKILL.md` stays under 500 lines and follows one shape: when to use it, the
single command, how to read the receipt, a decision table, and escape hatches.
Detail lives in `references/`, loaded only on demand.

### 5.1 `doc-ingest`

Triggers: reading a PDF, understanding a scan, extracting text from an image.
The only skill that touches raw files.

```bash
dockit ingest input.pdf -o docpack/
dockit ingest scan.pdf  -o docpack/ --ocr force --lang eng+ind
dockit ingest photo.jpg -o docpack/ --preprocess deskew,denoise,contrast
dockit ingest big.pdf   -o docpack/ --pages 1-20 --render
```

`--ocr` accepts `auto` (default), `force`, `never`. Preprocessing steps are
composable and off unless requested, except deskew which runs automatically when
tesseract OSD reports a rotation above threshold.

References: `ocr-tuning.md` (low-confidence recovery, `--psm` modes, multi-language),
`layout.md` (block roles, reading order, column detection), `troubleshooting.md`
(encrypted files, damaged xref, CJK, zero-text-layer scans).

The skill body ends with a hard rule: after ingest, read `manifest.json`, never
`text.txt`.

### 5.2 `doc-extract`

Triggers: pulling named fields, getting a specific table.

A schema declares fields and ordered strategies. The CLI tries each strategy in
order and stops at the first that resolves with sufficient confidence.

```json
{
  "name": "invoice",
  "fields": {
    "invoice_no": {
      "type": "string",
      "strategies": [
        {"regex": "(?:Invoice|Faktur)\\s*(?:No\\.?|#)\\s*[:\\-]?\\s*([A-Z0-9\\-/]+)"},
        {"anchor": "Invoice No", "dir": "right"}
      ]
    },
    "total": {
      "type": "money",
      "strategies": [
        {"anchor": "Total", "dir": "right", "page": "last"},
        {"table_cell": {"row_contains": "Total", "col": -1}}
      ]
    },
    "line_items": {
      "type": "table",
      "strategies": [{"table_with_header": ["Description", "Qty"]}]
    }
  }
}
```

Strategy kinds: `regex`, `anchor` (with `dir` of right/below/left/above and an
optional `page` hint), `table_cell`, `table_with_header`, `bbox`, `page_label`.

```bash
dockit fields docpack/ --schema schemas/invoice.json -o fields.json
```

Output carries provenance and an escalation set:

```json
{"resolved": {"invoice_no": {"value": "INV-2026-0412", "confidence": 0.97,
                             "source": {"page": 1, "bbox": [412, 88, 560, 104],
                                        "strategy": "regex"}}},
 "unresolved": ["vendor_tax_id"],
 "slices": {"vendor_tax_id": "docpack/slices/vendor_tax_id.md"},
 "stats": {"resolved": 8, "unresolved": 1, "est_tokens_to_finish": 210}}
```

The model sees the slices, not the document. When it resolves a field,
`dockit fields --learn` writes the working strategy back into the schema, so the
next document of that type costs no model calls at all. Learned strategies are
recorded with the sample they came from, so a bad generalization can be traced.

`dockit schema new --from docpack/` scaffolds a schema from a sample document.
Shipped schemas: `invoice.json`, `receipt.json`, `id-card.json`, `generic.json`.

References: `schema-authoring.md`, `strategies.md`, `tables.md`.

### 5.3 `doc-convert`

```bash
dockit convert docpack/ --to docx           -o out.docx
dockit convert docpack/ --to html           -o out.html --embed-images
dockit convert docpack/ --to json           -o out.json --schema schemas/invoice.json
dockit convert docpack/ --to pdf-searchable -o out.pdf
```

- `docx` maps block roles to Word styles via `python-docx`; tables become real
  Word tables, not text.
- `html` emits semantic markup with a small embedded stylesheet; `--embed-images`
  inlines images as data URIs for a single self-contained file.
- `json` without a schema emits the canonical document tree; with a schema it
  emits the field shape from `doc-extract`.
- `pdf-searchable` overlays an invisible text layer on the original page rasters.
  The original page imagery is preserved rather than re-rendered, so nothing is
  degraded.

### 5.4 `pdf-codegen`

Emits runnable PHP that reconstructs the document with TCPDF or FPDF.

| Mode | Output | Use when |
| --- | --- | --- |
| `--mode flow` | Semantic `Cell` / `MultiCell` / `writeHTML`, variables for dynamic fields | Building a template to fill with new data |
| `--mode absolute` | `SetXY` per block, position-faithful | Reproducing an exact existing layout |

```bash
dockit codegen docpack/ --target tcpdf --mode flow     -o invoice_tpl.php
dockit codegen docpack/ --target fpdf  --mode absolute -o replica.php --page 1
```

Font mapping from embedded PDF fonts to TCPDF or FPDF core fonts is where these
conversions usually fail, so it gets its own reference file and an explicit
fallback table.

When `php` is on PATH, codegen executes the generated file, rasterizes the
result and reports a per-page similarity score against the source page. This
verification step is what separates generated code from working code, and its
result appears in the receipt.

References: `tcpdf.md`, `fpdf.md`, `fonts.md`, `templating.md`.

### 5.5 `pdf-ops`

Operates on PDFs directly; no docpack required.

```bash
dockit split  in.pdf -o parts/ --ranges 1-5,6-10   # also --every N, --at-bookmarks, --at-blank
dockit insert base.pdf --file cover.pdf --at 1 -o out.pdf
dockit merge  a.pdf b.pdf -o out.pdf
dockit compare v1.pdf v2.pdf -o diff/ --mode text+visual
dockit compress in.pdf -o small.pdf --target screen   # screen|ebook|prepress
dockit rasterize in.pdf -o png/ --dpi 200 --pages 1-3
```

`compare` is the token-sensitive operation. It writes `diff/report.json` naming
only the changed pages and the changed regions within them, plus a side-by-side
PNG per changed page. A twelve-page comparison with two changes yields two
images for the agent to look at, not twenty-four.

`compress` reports before and after byte counts, the ratio, and whether text
remained selectable, so the agent can distinguish a real win from a destructive
one. It works by recompressing streams with `pikepdf` and downsampling images
with `Pillow`. Ghostscript is deliberately not used.

## 6. Dependency stack

| Job | Library | License |
| --- | --- | --- |
| split, merge, insert, rotate, metadata | `pypdf` | BSD-3 |
| text, bbox, layout, tables | `pdfplumber` / `pdfminer.six` | MIT |
| repair, linearize, stream recompression | `pikepdf` (qpdf) | MPL-2.0 / Apache-2.0 |
| images, deskew, downsample | `Pillow` | MIT-CMU |
| OCR | `pytesseract` to tesseract 5.5 | Apache-2.0 |
| Word output | `python-docx` | MIT |
| searchable-PDF text layer, test fixtures | `fpdf2` | LGPL-3.0 |
| rasterize (subprocess) | `pdftoppm` | GPL-2, not linked |

No AGPL component is installed or invoked. PyMuPDF is documented in
`references/backends.md` as an opt-in `--backend mupdf` that `setup.sh` does not
install; the documentation states the AGPL obligation plainly. Ghostscript,
though present on the machine, is not called.

### Graceful degradation

Every command declares its required backends. When one is missing the command
either falls back or fails with a receipt naming the missing piece and the exact
command that installs it. `dockit doctor` reports every backend, its version,
and what capability its absence costs.

## 7. Repository layout

```
/var/www/project-ai/
  README.md                     human quickstart
  AGENTS.md                     pointer for agents without skill discovery
  setup.sh                      bootstrap uv, venv, deps, then run doctor
  install.sh                    symlink skills into agent skill directories
  bin/dockit                    venv shim; the only entrypoint skills invoke
  .claude-plugin/plugin.json    Claude Code plugin manifest
  skills/
    doc-ingest/{SKILL.md,references/}
    doc-extract/{SKILL.md,references/}
    doc-convert/{SKILL.md,references/}
    pdf-codegen/{SKILL.md,references/}
    pdf-ops/{SKILL.md,references/}
  src/dockit/
    cli.py receipt.py docpack.py
    ingest/{detect,ocr,layout,tables}.py
    fields/{schema,strategies,slices}.py
    convert/{docx,html,json,searchable}.py
    codegen/{tcpdf,fpdf,fonts}.py
    ops/{split,insert,compare,compress,raster}.py
  schemas/{invoice,receipt,id-card,generic}.json
  examples/                     runnable end-to-end recipes
  tests/
```

## 8. Installation and portability

`setup.sh` installs `uv` (a single static binary, no sudo and no system pip),
creates the venv, resolves dependencies into `uv.lock`, and runs `dockit doctor`.

`install.sh` symlinks each directory under `skills/` into `~/.claude/skills/`
and `~/.agents/skills/`. Those two paths together cover Claude Code, Cursor,
Codex, GitHub Copilot and Gemini CLI, all of which discover the same `SKILL.md`
format and read one or both locations. `install.sh --project` symlinks into
`.claude/skills/` and `.agents/skills/` for a per-repository install instead.

`AGENTS.md` is a short pointer, not a duplicate of the skills. It tells any
agent lacking skill discovery that `bin/dockit --help` exists and that
`docpack/manifest.json` is the entry point.

Frontmatter follows the Agent Skills specification: `name` (lowercase, hyphens,
matching the directory name), `description` (what it does and when to use it,
carrying trigger keywords), `license`, and `compatibility` naming the required
system packages.

## 9. Testing

Test-driven, `pytest`.

Fixtures are generated rather than committed. `fpdf2` builds deterministic PDFs
covering plain text, two-column layout, table-heavy pages and embedded images.
Scanned fixtures are those same PDFs rasterized with the text layer stripped,
which gives every OCR assertion exact known ground truth. The repository holds
no binary blobs and the suite is hermetic.

Coverage:

- Ingest: digital, scanned and mixed detection; OCR confidence reporting; page
  ranges; encrypted and damaged inputs.
- Docpack: manifest correctness, token estimates, retrieval commands.
- Fields: every strategy kind; confidence thresholds; the unresolved and slice
  path; `--learn` round-trip.
- Convert: each target opens in its consumer; DOCX tables are real tables;
  searchable PDF yields selectable text matching ground truth.
- Codegen: generated PHP executes under `php` 8.5 and its render similarity to
  the source page clears threshold, for both targets and both modes.
- Ops: split and merge round-trip page counts; insert position; compare finds
  known changes and only those; compress reduces size while text stays selectable.
- Receipts: golden-file shape tests across every command, success and failure.

## 10. Risks

| Risk | Mitigation |
| --- | --- |
| Table extraction is unreliable on borderless tables | pdfplumber configured with both lattice and stream strategies; the receipt reports which fired and its confidence, so the agent can fall back to reading the page |
| The permissive stack is slower on large documents | Page-range flags throughout; `--backend mupdf` documented as an opt-in escape |
| Generated TCPDF and FPDF drift from the source layout | Render-and-compare verification, with the similarity score surfaced in the receipt |
| Schema `--learn` overfits to one document | Learned strategies record their originating sample and are additive, never replacing a hand-written strategy |
| Python 3.14 wheel availability | `uv` can fetch its own interpreter if a wheel is missing |
