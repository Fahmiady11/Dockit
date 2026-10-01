# Dockit

Dockit is a local, command-line toolkit for reading, extracting, converting,
reconstructing, and manipulating PDF or scanned documents. It is designed for
AI agents and automation workflows that need useful document content without
loading an entire large document into the model context.

Dockit turns a source document into a **docpack**: a small indexed directory
containing a manifest plus page-level text, layout, image, and table data. An
agent can inspect the manifest first, search for relevant content, and retrieve
only the required pages or tables. After the dependencies are installed,
document processing stays on the local machine.

## Why Dockit Exists

PDFs are difficult for coding agents to use efficiently. A PDF may contain a
digital text layer, scanned pages, complex tables, images, or a mixture of all
four. Reading the whole file also wastes context tokens when only one field or
a few pages are needed.

Dockit provides one consistent workflow for:

- indexing digital PDFs and scans;
- applying OCR only when it is needed;
- searching and retrieving bounded document content;
- extracting structured fields with reusable schemas;
- converting documents to Word, HTML, JSON, or searchable PDF;
- generating editable TCPDF or FPDF PHP source; and
- splitting, merging, inserting, compressing, rasterizing, or comparing PDFs.

## What Dockit Works Well With

Dockit can be used directly by a person, from a shell script, or by an AI
coding agent.

- **AI agents with Agent Skills:** the included skills describe safe,
  token-efficient workflows for ingesting, extracting, converting, generating
  code, and operating on PDFs. The installer uses the `.claude/skills` and
  `.agents/skills` conventions used by tools such as Claude Code, Cursor,
  Codex, GitHub Copilot, and Gemini CLI.
- **CLI automation and CI jobs:** every command returns a single-line JSON
  receipt on stdout, making results easy to parse from scripts.
- **Tesseract:** supplies OCR for scanned pages and supports language packs
  such as English (`eng`) and Indonesian (`ind`).
- **Poppler:** supplies page rasterization through `pdftoppm` and optional text
  selectability checks through `pdftotext`.
- **TCPDF and FPDF projects:** Dockit can generate PHP source that reconstructs
  selected document pages. A local library path can be supplied for execution
  and verification.

Dockit intentionally avoids AGPL dependencies. It does not use PyMuPDF or
Ghostscript.

## Requirements

Required:

- Python 3.14 or newer
- [`uv`](https://docs.astral.sh/uv/)

Installed by `uv`:

- `pypdf`, `pdfplumber`, `pikepdf`, Pillow, `pytesseract`, `python-docx`,
  `fpdf2`, and `python-dateutil`

Optional system programs enable specific features:

| Program | Used for |
| --- | --- |
| Tesseract | OCR and automatic deskewing |
| Poppler `pdftoppm` | PDF page rasterization, visual comparison, and OCR input |
| Poppler `pdftotext` | Checking whether text remains selectable after compression |
| PHP CLI | Executing and verifying generated TCPDF or FPDF source |
| TCPDF or FPDF | Runtime library for generated PHP source |

Run `./bin/dockit doctor` after setup to see which backends are available and
how to install anything missing.

## Installation

From the repository root:

```bash
./setup.sh
```

`setup.sh` has no command-line options. It installs `uv` if necessary, creates
or updates `.venv`, installs the Python dependencies and development extras,
then runs `dockit doctor`. The first setup may require internet access.

After setup, use the repository wrapper:

```bash
./bin/dockit --help
```

The wrapper always runs Dockit with the repository's `.venv`. The package also
defines a `dockit` console entry point when installed as a Python package.

### Install the Agent Skills

To expose the five bundled skills to compatible agents:

```bash
./install.sh
```

By default, this creates symlinks under both `~/.claude/skills` and
`~/.agents/skills`. Restart the agent afterward so it can discover them.

```text
usage: install.sh [--project] [--target DIR] [--home DIR]
                  [--dry-run] [--force] [--uninstall]
```

| Option | Meaning |
| --- | --- |
| `--project` | Install into the current project instead of the user home directory. |
| `--target DIR` | Use `DIR` as the project base. This is used together with `--project`. |
| `--home DIR` | Use `DIR` instead of the current home directory for a user-level installation. |
| `--dry-run` | Print the links that would be created or removed without changing files. |
| `--force` | Replace an existing non-symlink skill directory. Use carefully because the existing directory is removed. |
| `--uninstall` | Remove Dockit skill symlinks. Non-symlink directories are left untouched. |
| `-h`, `--help` | Print the installer usage. |

Examples:

```bash
# Preview a normal user-level installation.
./install.sh --dry-run

# Install skills inside another project.
./install.sh --project --target /path/to/project

# Remove the user-level Dockit skill links.
./install.sh --uninstall
```

## Quick Start

Create a docpack once:

```bash
./bin/dockit ingest report.pdf -o report.docpack
```

Read the small manifest and retrieve only what you need:

```bash
./bin/dockit outline report.docpack
./bin/dockit grep report.docpack "revenue" --context 2
./bin/dockit --max-tokens 1500 slice report.docpack --pages 3-5
./bin/dockit table report.docpack p0003_t01 --format md
```

Convert the indexed document to an editable Word file:

```bash
./bin/dockit convert report.docpack --to docx-layout -o report.docx
```

The normal flow is:

```text
PDF or image -> ingest -> docpack -> retrieve / extract / convert / codegen
```

Commands under PDF Operations work directly on PDF files and do not require a
docpack.

## Understanding a Docpack

A docpack is a directory, not a single file. Its important contents include:

```text
report.docpack/
├── manifest.json       # document summary and index
├── text.txt            # complete search source; do not read directly
├── pages/              # bounded page text and layout records
├── tables/             # detected tables and metadata
└── images/             # extracted or rendered images when available
```

Always start with `manifest.json`. It reports the source, page count, document
kind, OCR status, table locations, token estimates, and warnings without
loading the document body.

Do **not** read `text.txt` directly. It contains the entire document and exists
as the on-disk search source for `dockit grep`. Use `outline`, `grep`, `slice`,
and `table` to keep returned content bounded.

## Common Argument Formats

### Page selections

Options named `--pages` accept one-based page numbers, inclusive ranges, or a
comma-separated mixture:

```text
1
1-5
1-5,9,12-14
```

If `--pages` is omitted, every page is processed. Duplicate page numbers are
removed and the final selection is sorted. Numbers outside the document are
ignored; the command fails if the selection matches no page.

### Global token limit

```text
dockit [--max-tokens N] <command> ...
```

`--max-tokens` limits content returned by `outline`, `grep`, `slice`, and
`table`. The default is `1500`. Because it is a global option, it must appear
**before** the subcommand:

```bash
./bin/dockit --max-tokens 800 grep report.docpack "revenue"
```

The option limits returned content, not the size of files written to disk.

## Command Overview

| Command | Input | Result |
| --- | --- | --- |
| `doctor` | Local environment | Backend availability report |
| `ingest` | PDF or image | Docpack |
| `outline` | Docpack | Detected headings |
| `grep` | Docpack and pattern | Matching text snippets |
| `slice` | Docpack | Selected page content |
| `table` | Docpack and table ID | One table as Markdown or CSV |
| `schema-new` | Representative docpack | Draft extraction schema |
| `fields` | Docpack and schema | Resolved fields JSON |
| `fields-learn` | Schema and confirmed strategy | Updated schema |
| `convert` | Docpack | DOCX, HTML, JSON, or searchable PDF |
| `codegen` | Docpack | TCPDF or FPDF PHP source |
| `rasterize` | PDF | PNG or JPEG page images |
| `compress` | PDF | Smaller PDF |
| `split` | PDF | Multiple PDF parts |
| `insert` | Two PDFs | PDF with inserted pages |
| `merge` | One or more PDFs | Concatenated PDF |
| `compare` | Two PDFs | JSON diff report and optional comparison images |

## Complete Command Reference

### `doctor`

Checks installed Python packages and optional system programs.

```text
dockit doctor
```

It has no command-specific parameters.

```bash
./bin/dockit doctor
```

Missing optional backends are returned as warnings with installation hints.

### `ingest`

Creates a docpack from a PDF or image. OCR is automatically used for pages
without a usable text layer.

```text
dockit ingest SRC -o OUT [--ocr {auto,force,never}] [--lang LANG]
              [--pages PAGES] [--preprocess STEPS] [--render]
              [--password PASSWORD]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `SRC` | Yes | — | Source PDF or image path. |
| `-o`, `--out OUT` | Yes | — | Output docpack directory. |
| `--ocr auto` | No | `auto` | OCR only pages detected as scanned. |
| `--ocr force` | No | — | OCR every selected page, including pages with a text layer. |
| `--ocr never` | No | — | Disable OCR; fails if a selected page has no text layer. |
| `--lang LANG` | No | `eng` | Tesseract language code or combination, such as `ind` or `eng+ind`. Required language data must be installed. |
| `--pages PAGES` | No | All pages | One-based page selection such as `1-5,9`. |
| `--preprocess STEPS` | No | Automatic `deskew` during OCR | Comma-separated OCR preprocessing steps: `deskew`, `denoise`, `contrast`, `grayscale`. Steps run in the supplied order. |
| `--render` | No | Off | Store rendered page images in the docpack. |
| `--password PASSWORD` | No | None | Password for an encrypted input PDF. |

Examples:

```bash
# A normal digital or mixed PDF.
./bin/dockit ingest report.pdf -o report.docpack

# An Indonesian and English scan with cleanup.
./bin/dockit ingest scan.pdf -o scan.docpack \
  --ocr force \
  --lang eng+ind \
  --preprocess deskew,denoise,contrast \
  --render

# Only index selected pages from a protected PDF.
./bin/dockit ingest protected.pdf -o selected.docpack \
  --pages 1-4,9 \
  --password "your-password"
```

### `outline`

Returns detected headings and their page numbers without returning full page
text.

```text
dockit outline DOCPACK
```

| Parameter | Required | Meaning |
| --- | --- | --- |
| `DOCPACK` | Yes | Path to an existing docpack. |

```bash
./bin/dockit outline report.docpack
```

Use the global `--max-tokens` option before `outline` when a document has a
large outline.

### `grep`

Searches docpack text and returns short matching snippets.

```text
dockit grep DOCPACK PATTERN [--context N]
            [--ignore-case | --no-ignore-case]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `DOCPACK` | Yes | — | Path to an existing docpack. |
| `PATTERN` | Yes | — | Text pattern to find. Quote patterns containing spaces. |
| `--context N` | No | `1` | Number of surrounding context lines returned for each match. |
| `--ignore-case` | No | On | Match without letter-case sensitivity. |
| `--no-ignore-case` | No | — | Make matching case-sensitive. |

Examples:

```bash
./bin/dockit grep report.docpack "total revenue" --context 2
./bin/dockit grep report.docpack "ACME Ltd" --no-ignore-case
./bin/dockit --max-tokens 800 grep report.docpack "risk"
```

If the receipt reports `truncated: true`, narrow the pattern or raise the
global token limit.

### `slice`

Returns text from selected docpack pages.

```text
dockit slice DOCPACK --pages PAGES
```

| Parameter | Required | Meaning |
| --- | --- | --- |
| `DOCPACK` | Yes | Path to an existing docpack. |
| `--pages PAGES` | Yes | One-based page selection such as `3-5,9`. |

```bash
./bin/dockit --max-tokens 2000 slice report.docpack --pages 3-5
```

### `table`

Returns one detected table. Find table IDs in `manifest.json` or in relevant
page metadata.

```text
dockit table DOCPACK TABLE_ID [--format {md,csv}]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `DOCPACK` | Yes | — | Path to an existing docpack. |
| `TABLE_ID` | Yes | — | Table identifier such as `p0003_t01`. |
| `--format md` | No | `md` | Return a Markdown table. |
| `--format csv` | No | — | Return CSV text. |

```bash
./bin/dockit table report.docpack p0003_t01 --format md
./bin/dockit --max-tokens 3000 table report.docpack p0003_t01 --format csv
```

The receipt warns when a table is suspected to be malformed, continues from
another page, or forms one printed table with an adjacent table.

### `schema-new`

Creates a draft field-extraction schema from a representative docpack. Review
and tighten the generated patterns before relying on it.

```text
dockit schema-new FROM_DOCPACK -o OUT [--name NAME]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `FROM_DOCPACK` | Yes | — | Representative docpack used to scaffold the schema. |
| `-o`, `--out OUT` | Yes | — | Output schema JSON path. |
| `--name NAME` | No | `draft` | Human-readable schema name. |

```bash
./bin/dockit schema-new invoice.docpack \
  -o schemas/acme-invoice.json \
  --name acme-invoice
```

Bundled starting schemas are available under `schemas/` for generic
documents, invoices, receipts, and ID cards.

### `fields`

Resolves a schema against a docpack and writes resolved values, confidence,
source evidence, and unresolved field information as JSON.

```text
dockit fields DOCPACK --schema SCHEMA [-o OUT] [--threshold NUMBER]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `DOCPACK` | Yes | — | Docpack to extract from. |
| `--schema SCHEMA` | Yes | — | Extraction schema JSON path. |
| `-o`, `--out OUT` | No | `DOCPACK/fields.json` | Output result path. |
| `--threshold NUMBER` | No | `0.6` | Minimum strategy confidence accepted as resolved. Higher values are stricter. |

```bash
./bin/dockit fields invoice.docpack \
  --schema schemas/invoice.json \
  --threshold 0.7 \
  -o invoice-fields.json
```

For unresolved fields, Dockit writes bounded evidence slices so an agent can
inspect only the relevant source content.

### `fields-learn`

Appends a confirmed extraction strategy to an existing schema.

```text
dockit fields-learn --schema SCHEMA --field FIELD
                    --strategy JSON_OBJECT --sample SAMPLE
```

| Parameter | Required | Meaning |
| --- | --- | --- |
| `--schema SCHEMA` | Yes | Schema JSON file to update in place. |
| `--field FIELD` | Yes | Field name that receives the strategy. |
| `--strategy JSON_OBJECT` | Yes | Strategy encoded as a JSON object. Shell quoting is required. |
| `--sample SAMPLE` | Yes | Confirmed sample value associated with the strategy. |

```bash
./bin/dockit fields-learn \
  --schema schemas/acme-invoice.json \
  --field tax_id \
  --strategy '{"anchor":"Tax ID","dir":"right"}' \
  --sample "12.345.678.9-012.345"

./bin/dockit fields invoice.docpack \
  --schema schemas/acme-invoice.json
```

### `convert`

Converts a docpack to another document format.

```text
dockit convert DOCPACK --to TARGET -o OUT [--embed-images]
               [--schema SCHEMA] [--source SOURCE] [--lang LANG]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `DOCPACK` | Yes | — | Source docpack. |
| `--to TARGET` | Yes | — | One of `docx`, `docx-exact`, `docx-layout`, `html`, `json`, `pdf-searchable`. |
| `-o`, `--out OUT` | Yes | — | Output file path. |
| `--embed-images` | No | Off | Embed images in HTML instead of writing linked assets. Relevant to the `html` target. |
| `--schema SCHEMA` | No | None | Resolve this field schema when producing `json`; the result becomes structured field output. |
| `--source SOURCE` | Conditional | None | Original PDF. Required for `pdf-searchable`. |
| `--lang LANG` | No | `eng` | Tesseract language for `pdf-searchable`, such as `ind` or `eng+ind`. |

Conversion targets:

| Target | Best suited for |
| --- | --- |
| `docx` | Semantic Word output with headings and detected tables. Linked continuation and side-by-side tables can be merged. |
| `docx-layout` | Editable Word output that reconstructs paragraphs, alignment, columns, borders, and spacing using native Word layout. Best for digital PDFs that will be edited. |
| `docx-exact` | Position-oriented Word output built on a page grid. Best when visual placement matters more than easy reflow. |
| `html` | Semantic HTML. Use `--embed-images` for a self-contained file. |
| `json` | Canonical document structure, or resolved fields when `--schema` is supplied. |
| `pdf-searchable` | Original scanned PDF plus a searchable OCR text layer. Requires `--source`. |

Examples:

```bash
./bin/dockit convert report.docpack --to docx -o report.docx
./bin/dockit convert report.docpack --to docx-layout -o editable-report.docx
./bin/dockit convert report.docpack --to html --embed-images -o report.html
./bin/dockit convert invoice.docpack --to json \
  --schema schemas/invoice.json \
  -o invoice.json
./bin/dockit convert scan.docpack --to pdf-searchable \
  --source scan.pdf \
  --lang eng+ind \
  -o scan-searchable.pdf
```

`docx-layout` works best with current docpacks made from digital PDFs. Scanned
pages use a controlled single-column fallback because OCR does not provide the
same line geometry.

### `codegen`

Generates runnable TCPDF or FPDF PHP source from selected docpack pages.

```text
dockit codegen DOCPACK --target {tcpdf,fpdf,spec}
               [--mode {flow,absolute,template}] [--fields SCHEMA]
               [-o OUT] [--pages PAGES] [--lib-path PATH]
               [--verify] [--source SOURCE] [--sample-data DATA]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `DOCPACK` | Yes | — | Source docpack. |
| `--target tcpdf` | One target required | — | Generate PHP for TCPDF. |
| `--target fpdf` | One target required | — | Generate PHP for FPDF. |
| `--target spec` | One target required | — | Write a SIAKAD recipe v1 JSON instead of PHP (see below). |
| `--mode flow` | No | `flow` | Simpler top-to-bottom output that is easier to modify. |
| `--mode absolute` | No | — | Coordinate-oriented output that prioritizes visual fidelity. |
| `--mode template` | No | — | Flowing PHP with resolved field placeholders for reusable document templates. |
| `--fields SCHEMA` | No | None | Field schema JSON used to bind placeholders. Valid only with `--mode template`. |
| `-o`, `--out OUT` | Yes for tcpdf/fpdf | `resep.json` for spec | Generated `.php` file, or the recipe. |
| `--sample-data DATA` | No | None | `spec` only: the source's table rows as recipe data, keyed by the column slugs. |
| `--jenis JENIS` | No | None | `spec` only: report type code (`transkrip`, `khs`, `krs`); turns on its vocabulary (`codegen/spec/kosakata/<jenis>.json`) for the course table and legends. A code with no vocabulary file behaves as without `--jenis`; a malformed code is `BAD_INPUT`. |
| `--pages PAGES` | No | All pages | One-based page selection such as `1-3,7`. |
| `--lib-path PATH` | No | Auto-discovery | Local TCPDF or FPDF installation used by generated code and verification. |
| `--verify` | No | Off | Execute the generated PHP and compare its render with the source PDF. Requires PHP and the matching PHP PDF library. |
| `--source SOURCE` | No | Source recorded in manifest | Source PDF used by `--verify`. |

Examples:

```bash
# High-fidelity TCPDF output for selected pages.
./bin/dockit codegen report.docpack \
  --target tcpdf \
  --mode absolute \
  --pages 1-2 \
  -o report.php

# A reusable FPDF template with resolved fields.
./bin/dockit codegen invoice.docpack \
  --target fpdf \
  --mode template \
  --fields schemas/invoice.json \
  -o invoice-template.php

# Generate and compare the result with an explicit source.
./bin/dockit codegen report.docpack \
  --target tcpdf \
  --mode absolute \
  --lib-path /path/to/tcpdf \
  --verify \
  --source report.pdf \
  -o report.php
```

If generated PHP references images, Dockit copies the docpack image directory
next to the PHP file. The Python `fpdf2` package is used internally; generated
FPDF source requires the PHP FPDF library.

#### `--target spec`: a SIAKAD recipe instead of PHP

`--target spec` writes a recipe v1 (`"versi": 1`) for SIAKAD's
`PdfSpecEngine` — data, not code. The contract is
`includes/customreport/pdfspec/SKEMA-v1.md` in the SIAKAD repo, and the
recipe is checked by `php devtools/rep-harness/spec-validate.php` (the
receipt's `next`), against the SIAKAD validator baseline `3b291403f7`. It
reuses codegen's own measurements — the template IR's runs, font map and
row alignment, `graphic_ops`, table rule ownership — and only chooses
recipe elements:

| Source shape | Recipe element |
| --- | --- |
| a run, or runs of one face on a line | `teks` (`id` `p{page}_l{line}_r{run}`) |
| several faces on one line | `teks_ganda` |
| rule / stroked box | `garis` / `kotak` |
| the main table (+ its `continues` pages) | `tabel_mk@1`; `duplicate_header` → two `blok` |
| `Label : value` columns with EN lines | `biodata@1` |
| a box whose label ends in `:` | `judul_ta@1` |
| a 2-column `Label / EN` table | `rekap@1` |
| a small ID/EN legend with grouped rows | `tabel_keterangan@1` |
| jabatan / nama / NIK on `ttd@1` offsets | `ttd@1` |

`-o` defaults to `resep.json` when omitted; it is still required for
`tcpdf`/`fpdf`. `--fields`, `--verify`, `--lib-path` and `--source` do not
apply to `--target spec` and are refused with `BAD_INPUT`; conversely
`--sample-data` only applies to `--target spec` and is refused for
`tcpdf`/`fpdf`. Passing `--mode` other than the default `flow` is accepted
but ignored, with a warning, because `--target spec` always reads the
template IR regardless of mode. `--pages` restricts which pages are
*drawn*, not which pages the main table is detected on — the table is
always found across the whole docpack first, and any of its own pages
left outside the `--pages` selection are reported as left out; if the
table's last page is not selected there is no `penutup` at all, with a
warning naming how many trailing elements were dropped.

```bash
dockit codegen transcript.docpack --target spec -o resep.json --sample-data data.json
php devtools/rep-harness/spec-validate.php resep.json          # in the SIAKAD checkout
php devtools/rep-harness/spec-render.php resep.json data.json > out.pdf
```

#### `--jenis`: course tables without rules, ignored pages, limits (F4b)

With `--jenis transkrip`, `--target spec` reads the report kind's vocabulary
(`src/dockit/codegen/spec/kosakata/transkrip.json`: column roles such as
`kode`, `nama`, `sks`, `nilai`, `bobot` with their Indonesian/English
synonyms, and cell patterns). Without `--jenis` the vocabulary-driven parts
below are off (course-table scoring by header words, legends as
`tabel_daftar`, run tables, `TABEL_MK_GANDA`), but the geometry rules
(B1–B6, `tabel_mk@2`, C1/C2, C5) do not depend on it: such a recipe can
still be `"versi": 2`.

- **Choosing the course table.** Every ruled table is scored by how many of
  its header columns map to a vocabulary role and how many cells match that
  role's pattern. A table under 3 columns or 3 body rows, one whose header
  is a legend (grade scale, predicates) or one with neither a code nor a
  numeric column is never `tabel_mk`; the reason is a warning
  (`table p0001_t01: header legenda (skala/predikat), bukan tabel_mk`).
  Scores within 0.05 of the best are a tie, won by the earliest page, then
  the most rows.
- **Tables without rules.** When no ruled table qualifies, the course table
  is read from the text runs: a header row with at least two roles, column
  regions from the header and the white rivers between columns, one row per
  course (continuation lines join the course above), two side-by-side blocks
  as two `tabel_mk` blocks, and the table continuing on the next pages. The
  runs it takes are not repeated as `teks`. Warning:
  `tabel_mk (run teks, halaman N): tabel tanpa garis dibaca dari run teks, X halaman, Y baris`.
  Every header that reads, on every page, is scored; the best wins as for
  ruled tables. The heuristics and their thresholds
  (`codegen/spec/tabel_runs.py`, named constants) differ from the spec's
  first sketch (§3.2 step 2: x-start/x-end clusters repeated in 3 rows at
  1.0 mm; ">= 70 % of rows within 1 mm" for alignment):
  - rows: runs within `ROW_TOL` (0.5) x the smaller size of one baseline;
    a header is 1–`MAX_HEADER_ROWS` (3) rows at most `HEADER_GAP_LINES`
    (1.8) line heights apart naming >= `MIN_HEADER_ROLES` (3) roles;
  - columns: the x ranges the most common full rows' chunks cover
    (`SEED_ROWS` 40), merged where they come within `RIVER_SLACK_MM`
    (0.3 mm) — white "rivers", not start/end clusters; a chunk wholly more
    than `OUTER_SLACK_MM` (3 mm) outside the header's x extent is page
    content, not a cell;
  - course rows: >= `ROW_MATCH` (60 %) of a row's cells match their
    column's `pola_isi`; up to `MAX_UNREAD` (2) unreadable rows right
    under the header are dropped (warned); a name-only line within
    `CONT_GAP_LINES` (1.6) line heights continues the course above — or
    opens the course just below it when that row has no name of its own
    (vertically centred cells); up to `MAX_SKIP` (2) other lines inside
    the table (a "Semester II" sub-heading) are skipped, with a warning,
    when course rows resume within `END_GAP_PITCH` (2.5) row pitches; a
    new header or a larger gap ends the table;
  - alignment: a column whose value starts (ends, centres) spread at most
    `ALIGN_TOL_MM` (0.4 mm) is L (R, C); values all of one width are C
    when centred under their heading within `HEAD_CENTRE_MM` (1.0 mm), R
    when they end where it ends;
  - pages: a later page continues the chain when its header has the same
    roles and relative x within `SIGNATURE_TOL_MM` (2 mm); its columns
    move with its header (duplex margins).
- **Pages left out.** A page with no graphics and under 20 characters of
  text is `kosong`; a page after the table that repeats its head page's
  header row and signature at the same place is `salinan`. Each is a warning
  (`page 3: diabaikan (salinan; tidak masuk resep)`) and a row of the
  receipt's `stats.halaman_diabaikan` (`[{"halaman": 3, "alasan": "salinan"}]`).
  If every page reads blank, none is ignored.
- **The penutup.** A running footer (the same text at the same y, bottom
  15% of the page, on two or more pages) and a page number in the page's top
  or bottom band are dropped, never penutup. Content beside the table on its
  last page (inside its rows' band, outside its x range) opens the penutup,
  its order and x kept, with a `(di_samping_tabel)` warning; what sits
  under the table at the same x moves down under it (warned), so nothing
  overlaps, and a signature that starts beside the table and goes on
  under it is kept the same way. When a table read from the runs is
  ruled after all, its column edges are moved onto the source's own
  verticals (within `mk2.SNAP_GAP_MM`, 2.5 mm, in the gap between the
  columns' text; an outer edge up to `SNAP_OUTER_MM`, 6 mm, outside it)
  so `tabel_mk@2` draws them on every row of every page, as long as that
  student's rows run. Only a table line that the recipe's `tabel_mk`
  still does not draw (a source that rules just some columns) stays a
  whole static `garis` where the source drew it (warned), never cut at
  the rows. Such a table's penutup `jarak` is measured from its last row
  box (or from the source's own bottom rule, when one spans the table
  within a row box of its text), so a bottom line meets the verticals.
- **Limits.** A recipe list over the validator's 200 elements is an error,
  never a cut: exit code 1, receipt `{"ok": false, "error": {"code":
  "TOO_MANY_ELEMENTS", ...}}`, no recipe written. When no course table was
  found the hint says so (`tabel mata kuliah tidak terdeteksi — elemen
  halaman 1 melebihi batas resep 200`).

- **Legends of SIAKAD data (recipe v2).** With `--jenis transkrip`, a ruled
  legend whose every column header maps to one vocabulary `daftar` source
  (`skala_nilai`: huruf, angka, rentang/batas, keterangan;
  `predikat_kelulusan`: IPK range, predikat) becomes a `tabel_daftar@1`
  element (`SKEMA-v2.md` in the SIAKAD repo): `isi` is the column's
  placeholder (`{nhuruf}`, `{batasbawah} - {batasatas}` with the source's
  own separator), the rows it printed go to the sample under the source
  name (`--sample-data` → `{"content": [...], "skala_nilai": [...]}`), a
  `duplicate_header` grid or side-by-side halves of one source become
  `bagi` 2–3. The recipe is `"versi": 2` with `"jenis"` **only** when it
  uses a v2 feature (`versi.fitur_v2`, the twin of SIAKAD's
  `PdfSpecValidator::fiturV2()`); otherwise it stays `"versi": 1`. A legend
  with a column that maps to nothing keeps the old path (`tabel_keterangan`
  or primitives). A `tabel_daftar` in the penutup may sit in a `grup` of
  `penutup.elemen` (SKEMA-v2 since SIAKAD `9062e922f2`, G-D6), so that
  penutup keeps its `bagian_atas` like any other.

- **Source fidelity (F4b amendment of 2026-09-27, spec §14).** What the
  source shows and recipe v1 cannot, the recipe now carries (recipe v2):
  - *Table lines and cells (A)*: the course table becomes `tabel_mk@2`
    (`codegen/spec/mk2.py`) when the source needs a field `@1` cannot show
    — `garis` (a `garis_tabel` object: header and body rule sides, read
    from the first block's own rules and stroked boxes, mapped to the
    nearest enum value that draws less when the source has no exact
    match), `align_header` (a header-cell alignment that is not centred)
    and `valign_isi` (one vote for the whole body's vertical placement);
    body column `align` is a v1 field too, so an alignment-only difference
    is written in without forcing `@2` (§14.2 item 6). Also: `header_induk`
    (a parent heading spanning >= 2 columns — one spanning fewer,
    overlapping another, or beyond the validator's `MAKS_INDUK` (6) entries is
    dropped, with a warning, rather than sent to a validator that would
    reject it), the header's source line breaks, `h_baris` as the
    wrapped-line pitch, `header_lanjutan: false` when a continuation page
    draws no header, `sejajar` for level side-by-side blocks or
    `geser_y` on whichever block's header sits lower (dropped, with a
    warning, when the shift would push that header past `batas_y`), and
    `warna_kolom` for a coloured value column; otherwise it stays
    `tabel_mk@1`. Font sizes are fitted by codegen so 90% of the source's
    own lines keep their own width (never enlarged); the engine never
    shrinks a font.
  - *Pages (B)*: page numbers in the top/bottom band become
    `{halaman}` / `{jumlah_halaman}` (an identifier, a count or prose never
    does); the page after the table's last page is the penutup's spilled
    part, drawn as a `grup` the engine moves to a new page (`bagian_atas`),
    a `tabel_daftar` in it included (G-D6). Nothing is dropped: a spilled
    part taller than one fresh page is an
    error (`PENUTUP_TIDAK_LENGKAP`), never truncated. Every later page,
    and every page of a document without a course table, is a
    `halaman.tambahan` (at most 10, else `TOO_MANY_ELEMENTS`); every
    content page before the table's first page (owner decision 2026-09-27;
    it used to be `sebelum_tabel`, left out) is a `halaman.awal` (at most
    10, else `TOO_MANY_ELEMENTS`), drawn before `halaman.pertama` and
    counted in `{jumlah_halaman}`; two tables
    side by side on one page are one table of two blocks; a later chain
    repeating the table page by page is a copy (`halaman_diabaikan`,
    `salinan`). `stats.urutan_halaman` lists the source page each rendered
    page stands for, in render order, for a consumer that compares the
    render with the source page by page (custom-report-ai's gate does); a
    page after the table holding nothing but a running footer or a page
    number spills nothing, so it is not a rendered page but `kosong` in
    `halaman_diabaikan`. Two skips stay warnings only, on purpose, and are
    in neither list (a consumer that pairs pages sees them as missing):
    a page between the table's pages that holds no part of it, and, for a
    KHS whose course header has no course rows, every page after the
    first.
  - *Text style (C) and legends (D)*: biodata `gaya_label` and `warna_isi`
    (per row when one row differs), a label never glued to its value,
    a legend's own lines as a `garis_tabel` object (`garis`) on
    `tabel_daftar`.
  - *Vocabularies (E)*: `ijazah`, `krs`, `khs`, `kartu_ujian` (alias
    `kartuujian`) — dockit-only, no `daftar` for them. A KHS whose course
    header has no course rows stays one page (no `halaman.tambahan`).

#### F4b-G (2026-09-28): table refinements from the owner's visual review

A fix wave on top of the 2026-09-27 amendment, from the owner's visual checklist
(diagnosis in the SIAKAD repo's
`.superpowers/sdd/2026-09-26-resep-pdf-F4b/task-G0-diagnosis.md`). Commits
`f28bc18`/`b37ebcf` (D1/D2), `27ce0e4`/`28a67f9`/`30aaa19` (D3/D4),
`a42e3c3`/`671b827`/`fb395d0`/`82b247f` (D5/D6/D7), `32764d6` (D8), `ebdf2dc`
(D9) on `feat/f4b-spec-tables`. It writes v2 schema extensions the SIAKAD
side added in the same wave (ledger ruling 149): `tabel_mk@2.h_baris_min`,
`susunan.bawah`, `baris_biodata[].en_offset_label`, and a `tabel_daftar`
inside a penutup `grup`; `-k spec` (391 passed) plus the full
suite (baseline-identical failures) are green after every step.

- **Per-block body rows (TP-3).** A two-block table with a footer row no
  longer assumes both blocks' bodies end on the same source row: `body_of()`
  reads each block's own body length from its own key column (the column
  that carries a short value on every body row — the same test
  `rows_are_courses` uses; the first column when there is none), stopping at
  the first row that column can't account for. Every per-column reader
  (name/wrap column, segments, alignment, body font, `course_rows`,
  `_facts`) reads that block's own rows, not the table's shared row count;
  `footer_cells`/`footer_rules` drop what became body and re-clip from the
  shared bottom.
- **Chaining by a repeated header (TP-4).** A table on page *n+1* whose
  header text and column edges (within `COPY_TOL_MM`) match a table ending
  on page *n* is read as one table's continuation — unless page *n*'s member
  has a footer row already (nothing to continue), or it reads as a copy
  (page *n+1*'s numbering doesn't pick up where *n* left off, or its `kode`
  column overlaps *n*'s), or page *n* is closed under its own tail (a
  non-footer run, or another table, sits below its last row — the `ttd`
  veto: a signature block closes the page, so nothing after it chains). The
  continuation keeps its own header, so `y_lanjutan` is that header's top;
  numbering is read left to right and must also carry across blocks
  (left block 1..29, right block 30..58) for the numbering veto to count.
- **`sejajar` only when every level truly pairs one course per side
  (TP-7/G3).** `Facts.exact_rows` collects, per member × block, whether that
  block's rows are `rows_are_courses`-exact; two blocks are read `sejajar`
  only when every level both blocks are exact at is a real one-course-per-
  side pairing, otherwise `mandiri` (the old shift-`geser_y` path). A
  `sejajar` row's line count is the tallest line count among every MK level
  with it (`SEJAJAR_TOL_MM`), not just its own, because the engine sizes a
  paired row to its taller side.
- **`h_baris_min`, read per block (TP-6, revised once more in D9).** A block
  shows a floor when its rows split by line count still share one height:
  the row(s) with the fewest lines must be as tall (`LINE_TOL_MM`) as the
  rows with more. `h_baris_min` is written only when every block with
  evidence agrees on that floor within `LINE_TOL_MM` — one field sizes both
  blocks, so two blocks whose *fixed* row heights genuinely differ (e.g.
  8.4mm vs 9.13mm) get no field at all rather than a blended value that
  would distort one of them. The value written is the median floor (and
  `h_pad`) across blocks with evidence. A full page whose last row is cut by
  the page edge still counts capacity correctly (`_cut_breaks`/`content_below`
  raise `batas_y` to the floor height, never past real content below the
  table).
- **`susunan.bawah` from every uneven page in the chain, not just the last
  (TP-R1, fixed in D8).** A two-block table writes `bawah: rata` when *every*
  page where the two blocks' course counts differ also closes level (within
  `EDGE_TOL_PT`) — reading only the chain's last page (the original D3/D4
  behaviour) missed a `rata` case whose last page happened to be even.
  Applies to `mandiri` and `sejajar` alike, since the engine applies `rata`
  the same way to both.
- **`en_offset_label` (TP-1).** A biodata row whose EN label sits more than
  `LABEL_EN_TOL_MM` (0.5mm) from the default 4.2mm gets its own
  `en_offset_label`; `versi.py`'s `BARIS_BIODATA_V2` recognises it as a v2
  feature.
- **`tabel_daftar` inside a penutup `grup`, and NIM kept (TP-8).** The old
  flat-list branches for a spilled legend, and for a legend left over under
  `judul_ta`/`rekap`, are gone; a spill is now a `grup` (`penutup_lanjut`)
  with `bagian_atas`, same as any other spilled penutup part, and a legend
  left under the closing text is `grup` `penutup_bawah` + `bagian_atas`.
  Separately, a purely numeric string in the penutup band (a NIM, a total)
  is dropped as a stray page number only when it *also* reads as
  page-number-shaped (`_page_like`) — a bare run of digits is kept as text
  either way, so a NIM sitting next to a legend on a spilled page survives.
- **Rule table wide-gap centring, extended (AA-5, fixed once in review).** A
  column whose values are always narrower than its own header, whose values'
  median centre sits within `HEAD_CENTRE_MM` of the header's centre, reads
  `align`/`align_header` `C` even when the usual left/right-edge spread test
  would call it `L`/`R` — but only when the values' median x0 is also more
  than `HEAD_CENTRE_MM` from the header's own x0 (so a column whose values
  genuinely start under the header's left edge stays `L`). Column edges then
  split the gap down its middle, so a neighbouring header inherits the same
  `C`. The SIAKAD engine wraps header words whole
  (`PdfSpecTabelMk2::bungkus()`: a word that fits the column width is never
  split); dockit's only header-wrap decision, `mk2._joined` (keep a source
  line break when the joined line fits `w − 2`), is the same under that
  rule, so dockit keeps no header-height predictor of its own.

**Final fix wave (FW-D).**

- **One course table per recipe.** With a vocabulary, a second chain that
  passes the course-table score, and that is neither the side-by-side
  partner (B3) nor a copy (B6), fails codegen with `TABEL_MK_GANDA` (the page
  and what to do) when it lies on a page the recipe draws. Its rows are the
  source student's own, so they are never printed as static text. On a
  `halaman.tambahan` page it stays primitives with B5's
  `tabel_di_halaman_tambahan` warning.
  - F5e: when that second table's first page repeats page 1's head, the PDF
    holds more than one document and codegen fails with `DOKUMEN_GANDA`
    instead; upload a sample of one student. A page-size, fill-only backdrop
    rect is no longer read as a table frame (ingest lattice edges).
- **Bottom margin.** Spec B2: a two-page chain's `batas_y.lanjutan` equals
  `batas_y.pertama`. Every `batas_y` is also capped 1 mm above the highest
  text of its `halaman.*` part under the table header (page number, running
  footer), so rows never run into it.
- **Page numbers in the penutup band.**
  - A bare number beside other text on its line ("Jumlah Lampiran : 1") is
    a value, never the page number.
  - A worded number keeps its leading zero as print format ("Hal. 02" is a
    page number).
- **Legends.** A `tabel_daftar` with fixed-`y` siblings under it in its x
  range gets a warning stating the room left, in rows.
- **Fitur v2.** `versi.fitur_v2` names a `teks_ganda` with no newline in any
  piece (SIAKAD FW-S).

#### F5h (2026-10-02): KHS and KRS as recipe kinds

- **khs.** `--jenis khs` reads SIAKAD's own KHS headings: NM is the grade
  point, KN / Nilai SKS the weight x credits, Ket a new `keterangan` role.
  The grade-scale legend is a `tabel_daftar` `skala_nilai` (SIAKAD's
  validator allows it for khs); before, it read as a second course table and
  the KHS was refused.
- **krs.** "Dosen Pembina" is the `dosen` role; a KRS is one `tabel_mk` with
  class and lecturer columns and no daftar.
- **Advisor signature.** A signature scan in a Dosen Wali / Pembimbing
  Akademik block of a khs or krs is the asset key `ttd:dosenwali`; every
  other kind reads as before.
- Column `isi` stays the heading slug; custom-report-ai maps it to the
  SIAKAD DataProvider keys. Footer slots no rule recognises stay as the
  source literal for the admin to map.

#### F5g (2026-10-02): graphics, images and text layout of the spec target

- **Closed paths.** A curve that is one closed axis-aligned rectangle of
  straight segments -- pdfminer reports `m l l l l l h`, or a path starting
  half way along a side, as a curve -- is a box in `graphics.json`
  (`ingest.graphics.closed_box`), for every converter.
- **Backgrounds and heavy rules.** A box filled with a colour is a `kotak`
  with `isi_warna` (`tepi: false` when unstroked), drawn first in its list; a
  rule heavier than 1.2pt carries `garis.tebal` (recipe v2).
- **Images are asset keys.** Every image is a `gambar` slot naming a SIAKAD
  asset by its role -- `logo_institusi` (top 8% of the page), `foto_mahasiswa`
  (square or 3:4), `ttd:<jabatan>` (inside a signature block) -- or is left
  out with a warning. The recipe never holds an image, a path or a URL;
  `stats["gambar"]` names the docpack image each slot came from, for a
  sandboxed preview only. SIAKAD resolves the key when it prints.
- **Letter spacing.** Ingest writes an optional run `spasi` (pt) when the
  glyphs of a run stand apart (median >= 0.3pt); the spec target joins the
  one-glyph words back and writes `teks.spasi_huruf`. Other targets read
  neither.
- **Numbered legends.** Items justified to one right edge with a hanging
  indent become one `teks_multi` (`align: "J"`, `inden_gantung`) when the
  engine's line breaker gives back the source lines (at up to 1.25x the
  size); never in the penutup.

#### F5d (2026-09-30): layout accuracy of the spec target

- **Production glibc.** `codegen/spec/penutup.py`'s PURE/TRANSLIT tables come
  from `cp1252_tag.json`, SIAKAD's `includes/customreport/pdfspec/cp1252-tag.json`
  verbatim (made in the `siakadv1-ai` container, glibc 2.31): what the
  engine's own `cp1252()` turns into `<`, `>` or `/`. The judul_ta round trip
  validates there (`tests/spec_helpers.validate_production`).
- **Prose columns.** `mk2.upgrade` widens an L column whose widest source line
  plus the engine's margins (it wraps at `kolom - 2`) does not fit, up to the
  next column's text less `CMARGIN` -- never across a source rule; alignment is
  then read on the new edge.
- **Faces per column.** `tabel_mk@2.font_kolom` (a column the source set in its
  own face), `tabel_daftar` `kolom[].font`, `kolom[].align` and
  `kolom[].align_header`. A one-face table writes none of them.
- **Block footer.** Footer rows of the last block (two or more one-line cells
  on its column edges) are `tabel_mk@2.footer`, drawn by the engine inside the
  block and counted in `bagi_rata`; other footer cells stay penutup, including
  a row whose text cell cannot be measured as L/C/R (e.g. a label indented
  inside a merged cell).
- **A word's own baseline.** Ingest keeps `LINE_TOLERANCE` but writes an
  optional `baselines` list, parallel to `words`, on a run whose words stand
  more than 1pt off the line's baseline (the run is otherwise unchanged, so
  DOCX/HTML are byte-identical; the docpack stays version 4). `ops` cuts such a
  run where its baselines part and stands each piece on its own.

`tests/test_codegen_spec_f4c_unchanged.py` allowlists what F5d changes on
purpose (`F5D_CHANGED`), each entry proven to differ only where it says.

#### F4c (2026-09-29): a word's own colour

A label and its value set in one face on one line are one run in
`pages/NNNN.lines.json`, and a run has one colour — the dominant one — so
a minority colour inside it was lost: a grey letterhead line whose e-mail
and telephone values are blue came out all grey, and a black label with a
red value came out all black or all red, whichever had more glyphs.

- **Ingest.** A run whose words carry more than one measured colour gets
  an optional `colors` list, parallel to `words`: each word's dominant
  fill colour (`fonts.color_in` over the word's own box), `null` where
  nothing is measurable. A run of one colour gets no such key, so a
  document none of whose runs changes colour writes the same sidecars as
  before, byte for byte. `font.color` (run and block) is unchanged, and
  the docpack stays version 4: a reader that does not know `colors`
  ignores it. OCR pages have no characters and never get it.
- **Codegen.** `ops._run_pieces` deals a run exactly as before; each
  piece of a run with `colors` carries `piece_color`, the piece's text as
  `[text, colour]` stretches. Only `--target spec` reads it: the
  TCPDF/FPDF emitters and the DOCX/HTML converters see the same ops and
  write the same bytes.
- **Recipe.** A `teks` takes its piece's colour; a run whose words change
  colour becomes a `teks_ganda` with one `potongan` per stretch.
  `biodata.warna_isi` (and per row) comes from the value pieces'
  colours, and `biodata.warna_label` (one per element, SKEMA-v2) from the
  labels'; `rekap.warna_isi` (and per row where a row differs) comes from
  the value cells' words. Black is written only as a row override inside
  an element of another colour, and for `warna_en` (the engine's default
  is blue). All of these are recipe
  v2 fields (`versi.fitur_v2`, the twin of SIAKAD's `fiturV2`).

Byte-identity, precisely: a document whose runs are each one colour AND
that colour is black (`mk2.is_black`) writes the same sidecars and a
byte-identical recipe. A one-colour document in a non-black colour writes
the same sidecars but now gains `biodata.warna_label` / `rekap.warna_isi`
(source-faithful; owner ruling), which can make its recipe v2.

`tests/test_codegen_spec_f4c_unchanged.py` checks that every black
one-colour fixture writes the same page/table sidecars and recipe as the pre-F4c
revision (`78297f6`; set `DOCKIT_F4C_BASE` to compare against another).

`tests/test_codegen_targets_unchanged.py` checks that every other target
(`fpdf`/`tcpdf --mode template`, `convert --to docx-layout`/`html`) still
writes what the base revision wrote, over all synthetic fixtures; set
`DOCKIT_TARGETS_BASE` to compare against another commit.

Fidelity gate (`tests/test_codegen_spec_fidelity.py`, threshold 0.93 per
page): a real transcript (untracked, not in this repo) at 0.9550/0.9511
(pages 1-2), and a real KHS transcript (likewise untracked) at 0.9840
(page 1). Both tests skip when their source is absent.

What the recipe does **not** know, and the next step (custom-report-ai F3)
must fill in: every `isi` is the source's literal text, and each
`tabel_mk.isi` entry is the slug of its column heading (`KODE` → `kode`,
`MATA KULIAH` → `{"id": "mata_kuliah", "en": "mata_kuliah_en"}`), not a
catalog key. F3 maps slugs to keys and literals to placeholders, addressing
elements by their `id`.

Known limitations of recipe v1, beyond the missing images/shading below:
row height (`h_baris`) is one global value derived from codegen's own
measurement of the source, not re-measured against the SIAKAD PHP engine's
own text re-wrap, so a cell's actual line count at render time can differ;
non-ASCII letter transliteration is not fully reproduced, so the
`judul_ta` HTML-safety check conservatively treats `<` before an
unrecognised character as a tag opener and substitutes `[`; `tabel_mk`
always writes `garis_baris: false` (row rules are never drawn); `biodata`
places `label_en` at a fixed 4.2mm offset regardless of the source's own
offset; there is no page-number placeholder in v1, so anything
shaped like a page number ("Halaman 2", "2 dari 10", …) is dropped from
`halaman.lanjutan` instead of being emitted, with a warning; and `ttd`/
`biodata` values stay literal source text, for F3 to map to placeholders.

| Warning | Meaning |
| --- | --- |
| `<family> -> helvetica (core-font fallback)` | the face was substituted upstream, in codegen's own font map; the recipe then silently writes the SIAKAD face as `Arial`/`Times`/`Courier` |
| `font symbol -> Arial (recipe v1 has Arial\|Times\|Courier only)` | a Symbol/ZapfDingbats font, which the core-font map does not turn into helvetica/times/courier, falls back to `Arial` in the recipe itself, with its own warning |
| `page N: … image(s) skipped (gambar belum ada di v1; F4)` | images are not in recipe v1 |
| `filled box … skipped (recipe v1 kotak is stroke-only)` | shading is lost |
| `table …: rows are ruled; recipe v1 tabel_mk draws no row rules (garis_baris false only)` | row rules are lost |
| `table …: two-level header 'A' over 'B' kept as 'B'` | the parent heading is lost |
| `penutup: <tipe> recognised …` | a component is a heuristic guess — review it |
| `… does not match ttd@1 geometry; kept as teks` | a signature block stays literal |
| `page N: skipped -- without a table, recipe v1 draws one page only` | multi-page documents need a table |
| `… inside the table band; dropped` | text beside the main table is lost |
| `--pages leaves out table page(s) […]` | `--pages` excluded some of the table's own pages |
| `penutup: the table's last page (N) is not selected; no penutup (…)` | `--pages` excluded the table's last page, so nothing after the table is emitted |
| `halaman.lanjutan: nomor halaman '…' dibuang (SKEMA v1 tanpa placeholder halaman)` | page-number-shaped text is never kept as repeating content |
| `… off the paper, clamped …` / `… entirely off the paper …; dropped` | a coordinate outside the page was held to it, or the element was dropped |
| `penutup: halaman N+ tidak muat, dibuang` | pages after the table no longer fit one fresh page under the penutup; page N and later are lost |

## PDF Operations

The following commands work directly with PDFs. A docpack is not required.

### `rasterize`

Renders selected PDF pages as images.

```text
dockit rasterize SRC -o OUT [--dpi DPI] [--pages PAGES]
                 [--format {png,jpeg}]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `SRC` | Yes | — | Input PDF. |
| `-o`, `--out OUT` | Yes | — | Output directory. |
| `--dpi DPI` | No | `200` | Positive render resolution. Use a higher value for OCR or fine details. |
| `--pages PAGES` | No | All pages | One-based page selection. |
| `--format png` | No | `png` | Write PNG images. |
| `--format jpeg` | No | — | Write JPEG images. |

```bash
./bin/dockit rasterize report.pdf -o rendered-pages \
  --dpi 300 \
  --pages 1-3 \
  --format png
```

### `compress`

Compresses PDF streams and downsamples oversized images while preserving the
PDF text layer when possible.

```text
dockit compress SRC -o OUT [--target {screen,ebook,prepress}]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `SRC` | Yes | — | Input PDF. |
| `-o`, `--out OUT` | Yes | — | Output PDF. |
| `--target screen` | No | `screen` | Downsample oversized images toward 72 DPI; smallest and most aggressive. |
| `--target ebook` | No | — | Downsample toward 150 DPI; balanced size and quality. |
| `--target prepress` | No | — | Downsample toward 300 DPI; highest image quality. |

```bash
./bin/dockit compress report.pdf -o report-small.pdf --target ebook
```

When `pdftotext` is available, the receipt reports whether text selectability
appears to have been preserved.

### `split`

Splits one PDF using exactly one of four modes.

```text
dockit split SRC -o OUT_DIR
             (--ranges RANGES | --every N | --at-bookmarks | --at-blank)
```

| Parameter | Required | Meaning |
| --- | --- | --- |
| `SRC` | Yes | Input PDF. |
| `-o`, `--out OUT_DIR` | Yes | Directory for `part-001.pdf`, `part-002.pdf`, and so on. |
| `--ranges RANGES` | One split mode | Make one output for each comma-separated range or page, such as `1-3,4-6,9`. |
| `--every N` | One split mode | Make a new output after every `N` pages. |
| `--at-bookmarks` | One split mode | Start parts at top-level PDF bookmark destinations. Fails if the PDF has no bookmarks. |
| `--at-blank` | One split mode | Treat text-empty pages as boundaries and exclude those blank pages from outputs. |

Examples:

```bash
./bin/dockit split report.pdf -o chapters --ranges 1-3,4-8,9
./bin/dockit split report.pdf -o batches --every 10
./bin/dockit split manual.pdf -o chapters --at-bookmarks
./bin/dockit split scanned-batches.pdf -o batches --at-blank
```

`--at-blank` detects blank pages from extractable text. For image-only scans,
use explicit ranges if blank-page boundaries are not represented by the text
layer.

### `insert`

Inserts every page from one PDF into another PDF.

```text
dockit insert BASE --file FILE --at PAGE -o OUT
```

| Parameter | Required | Meaning |
| --- | --- | --- |
| `BASE` | Yes | PDF that receives the inserted pages. |
| `--file FILE` | Yes | PDF whose pages will be inserted. |
| `--at PAGE` | Yes | One-based output position for the first inserted page. Use `1` to prepend or `BASE_PAGE_COUNT + 1` to append. |
| `-o`, `--out OUT` | Yes | Output PDF. |

```bash
./bin/dockit insert report.pdf \
  --file appendix.pdf \
  --at 4 \
  -o report-with-appendix.pdf
```

### `merge`

Concatenates one or more PDFs in the supplied order.

```text
dockit merge SOURCE [SOURCE ...] -o OUT
```

| Parameter | Required | Meaning |
| --- | --- | --- |
| `SOURCE [SOURCE ...]` | Yes | One or more input PDFs, in output order. |
| `-o`, `--out OUT` | Yes | Combined PDF. |

```bash
./bin/dockit merge cover.pdf report.pdf appendix.pdf -o complete-report.pdf
```

### `compare`

Compares two PDFs page by page and writes `report.json`. Visual modes also
write side-by-side images for changed pages when rasterization is available.

```text
dockit compare A B -o OUT_DIR [--mode {text,visual,text+visual}]
```

| Parameter | Required | Default | Meaning |
| --- | --- | --- | --- |
| `A` | Yes | — | First PDF. |
| `B` | Yes | — | Second PDF. |
| `-o`, `--out OUT_DIR` | Yes | — | Directory for `report.json` and comparison images. |
| `--mode text` | No | — | Compare extracted page text. |
| `--mode visual` | No | — | Compare rendered page images. |
| `--mode text+visual` | No | `text+visual` | Perform both comparisons. |

```bash
./bin/dockit compare expected.pdf actual.pdf \
  -o comparison \
  --mode text+visual
```

The JSON report contains the complete changed-page list and per-page details.
The stdout receipt contains summary metadata and may sample the changed-page
list for very large files.

## JSON Receipts and Errors

Every command prints exactly one JSON object on stdout. This makes Dockit safe
to call from an agent or automation script without parsing prose.

A successful receipt follows this general shape:

```json
{"ok":true,"cmd":"ingest","out":["report.docpack"],"stats":{"pages":12},"next":"read report.docpack/manifest.json"}
```

Depending on the command, a receipt can contain:

| Key | Meaning |
| --- | --- |
| `ok` | Whether the command succeeded. |
| `cmd` | Command that produced the receipt. |
| `out` | Files or directories written. |
| `stats` | Command-specific counts and metadata. |
| `warnings` | Non-fatal issues that require attention. |
| `content` | Bounded retrieval content. |
| `next` | Suggested next action. |
| `error` | Error code and message on failure. |
| `hint` | Suggested repair for an error. |

Example failure:

```json
{"ok":false,"cmd":"slice","error":{"code":"BAD_INPUT","message":"page selection '99' matches no page"},"hint":"document has 12 pages"}
```

Treat warnings as part of the public result. A command can return `ok: true`
and still report OCR confidence, table quality, font fallback, or backend
limitations that affect the output.

## Bundled Agent Skills

| Skill | Purpose |
| --- | --- |
| `doc-ingest` | Convert a PDF, scan, or image into a docpack. |
| `doc-extract` | Resolve named fields using deterministic schemas and bounded evidence. |
| `doc-convert` | Produce Word, HTML, JSON, or searchable PDF output. |
| `pdf-codegen` | Generate TCPDF or FPDF PHP source. |
| `pdf-ops` | Split, merge, insert, compare, compress, or rasterize PDFs. |

Each skill's `SKILL.md` documents its workflow, receipt contract, and failure
handling. The CLI remains fully usable when an agent does not support Agent
Skills.

## End-to-End Workflow Examples

Generate the sample inputs used by the runbooks:

```bash
uv run python examples/build_samples.py
```

Then follow:

- [`01-read-a-report.md`](examples/01-read-a-report.md): ingest and bounded
  retrieval
- [`02-extract-invoice-fields.md`](examples/02-extract-invoice-fields.md):
  schema-based extraction and learning
- [`03-convert-and-codegen.md`](examples/03-convert-and-codegen.md): document
  conversion and PHP generation
- [`04-pdf-operations.md`](examples/04-pdf-operations.md): direct PDF
  operations

Fixtures are generated rather than committed. Tests and examples use the same
fixture generator so documented workflows stay aligned with tested behavior.

## Development

```bash
uv run pytest -q
```

If a feature reports `MISSING_BACKEND`, run:

```bash
./bin/dockit doctor
```

## License

Dockit is MIT-licensed. See [`LICENSE`](LICENSE) for the full license text.
