# Dockit

`dockit` is a local toolkit for reading, extracting, converting, and
manipulating PDFs and scanned documents. It provides a command-line interface
and five Agent Skills designed to keep large documents out of an agent's
context until specific pages, tables, or fields are needed.

The central artifact is a **docpack**: an indexed directory containing a small
manifest plus page-level text, layout, image, and table data. Processing runs
locally after dependencies are installed.

## Requirements

- Python 3.14
- [`uv`](https://docs.astral.sh/uv/)
- Optional system tools for OCR, rasterization, and PHP verification:
  Tesseract, Poppler (`pdftoppm` and `pdftotext`), and PHP

## Setup

```bash
./setup.sh
./bin/dockit doctor
```

`setup.sh` installs `uv` when necessary, creates the virtual environment,
and syncs Python dependencies. Initial setup may require network access.
`doctor` reports missing optional backends and prints installation guidance
for each one.

To expose the bundled Agent Skills to compatible coding agents:

```bash
./install.sh
```

Use `./install.sh --dry-run` to inspect the target paths first. Run
`./install.sh --help` for project-local installation, replacement, and
uninstallation options. Restart the agent after installation so it can
rediscover the skills.

## Quick Start

Create a docpack once:

```bash
./bin/dockit ingest report.pdf -o report.docpack
```

Inspect the manifest, then retrieve only the content you need:

```bash
./bin/dockit outline report.docpack
./bin/dockit grep report.docpack "revenue" --context 2
./bin/dockit --max-tokens 1500 slice report.docpack --pages 3-5
./bin/dockit table report.docpack p0003_t01 --format md
```

Convert the indexed document:

```bash
./bin/dockit convert report.docpack --to docx-layout -o report.docx
```

Every command emits one JSON receipt on stdout. Retrieval output is bounded by
`--max-tokens`, which defaults to 1500.

## Working With Docpacks

Read `docpack/manifest.json` first. It describes page count, document type,
table locations, estimated token usage, OCR status, and warnings without
loading the document body.

Do not read `docpack/text.txt` directly. It contains the complete document
and exists only as the on-disk search source for `dockit grep`. Use these
bounded commands instead:

| Command | Purpose |
| --- | --- |
| `outline` | Show detected headings and document structure. |
| `grep` | Find text and return short contextual snippets. |
| `slice` | Return selected pages. |
| `table` | Return one detected table as Markdown or CSV. |

For scans, `ingest` uses OCR automatically when no usable text layer exists:

```bash
./bin/dockit ingest scan.pdf -o scan.docpack --ocr auto --lang eng+ind
```

Use `--ocr force` to OCR every selected page or `--ocr never` to disable
OCR.

## Conversion Targets

```bash
./bin/dockit convert <docpack> --to <target> -o <output>
```

| Target | Best suited for |
| --- | --- |
| `docx` | Semantic Word output with headings and detected tables. It can merge linked continuation and side-by-side tables. |
| `docx-layout` | Editable Microsoft Word output that reconstructs paragraphs, alignment, columns, borders, and spacing as native Word layout. Best for digital PDFs that will be edited. |
| `docx-exact` | Position-oriented Word output built on a page grid. Best when visual placement matters more than easy reflow. |
| `html` | Semantic HTML. Add `--embed-images` for a self-contained file. |
| `json` | Canonical document structure, or resolved fields when `--schema` is supplied. |
| `pdf-searchable` | Source PDF with a searchable OCR text layer. Requires `--source <original.pdf>`. |

`docx-layout` requires geometry from a current docpack and works best with
digital PDFs. Scanned pages use a controlled single-column fallback because
OCR does not provide the same per-line geometry.

Example searchable-PDF conversion:

```bash
./bin/dockit convert scan.docpack \
  --to pdf-searchable \
  --source scan.pdf \
  --lang eng+ind \
  -o scan-searchable.pdf
```

## Structured Field Extraction

Create a schema from a representative docpack, refine its strategies, and
resolve fields without parsing the entire document manually:

```bash
./bin/dockit schema-new invoice.docpack -o invoice.schema.json
./bin/dockit fields invoice.docpack \
  --schema invoice.schema.json \
  -o invoice.fields.json
```

Unresolved fields include bounded source slices so an agent can investigate
only the relevant evidence. `fields-learn` can append a confirmed strategy
to the schema for subsequent documents.

## TCPDF And FPDF Code Generation

Generate runnable PHP that reconstructs selected docpack pages:

```bash
./bin/dockit codegen report.docpack \
  --target tcpdf \
  --mode absolute \
  -o report.php
```

Supported targets are `tcpdf` and `fpdf`:

- `absolute` prioritizes source coordinates and visual fidelity.
- `flow` produces simpler top-to-bottom PHP that is easier to modify.
- `--verify` executes the generated PHP and compares its render with the
  source.
- `--lib-path` points to a local TCPDF or FPDF installation when verification
  cannot discover one automatically.

The generated source is PHP for the TCPDF or FPDF libraries. The Python
`fpdf2` dependency is used internally for fixtures and PDF assembly; it is
not the runtime for generated PHP.

## PDF Operations

Operations that work directly on PDFs do not require a docpack:

```bash
./bin/dockit rasterize input.pdf -o pages --dpi 150
./bin/dockit compare expected.pdf actual.pdf -o comparison --mode text+visual
./bin/dockit compress input.pdf -o compressed.pdf --target ebook
./bin/dockit split input.pdf -o parts --every 10
./bin/dockit merge part-1.pdf part-2.pdf -o combined.pdf
./bin/dockit insert base.pdf --file appendix.pdf --at 3 -o final.pdf
```

Use `./bin/dockit <command> --help` for complete options and accepted page
range syntax.

## Agent Skills

| Skill | Purpose |
| --- | --- |
| `doc-ingest` | Convert a PDF, scan, or image into a docpack. |
| `doc-extract` | Resolve named fields from a docpack using deterministic schemas. |
| `doc-convert` | Produce Word, HTML, JSON, or searchable PDF output. |
| `pdf-codegen` | Generate TCPDF or FPDF PHP source. |
| `pdf-ops` | Split, merge, insert, compare, compress, or rasterize PDFs. |

Each skill's `SKILL.md` contains its detailed workflow, receipt contract,
and failure handling. The CLI remains available when an agent does not support
Agent Skills.

## Examples

Generate the sample documents before following the runbooks:

```bash
uv run python examples/build_samples.py
```

- [`01-read-a-report.md`](examples/01-read-a-report.md): ingest and bounded
  retrieval
- [`02-extract-invoice-fields.md`](examples/02-extract-invoice-fields.md):
  schema-based extraction and learning
- [`03-convert-and-codegen.md`](examples/03-convert-and-codegen.md): document
  conversion and PHP generation
- [`04-pdf-operations.md`](examples/04-pdf-operations.md): direct PDF
  operations

Fixtures are generated rather than committed. Tests and examples share the
same fixture generator to prevent documented workflows from drifting away
from tested behavior.

## Development

```bash
uv run pytest -q
uv run python -m dockit.tools.validate_skills skills
```

Run `./bin/dockit doctor` when a feature reports `MISSING_BACKEND`. CLI
errors are returned as JSON receipts with an error code, message, and repair
hint.

## License And Dependency Policy

`dockit` is MIT-licensed and intentionally avoids AGPL dependencies. It does
not use PyMuPDF or Ghostscript. PDF parsing, rasterization, and compression use
libraries and tools such as `pypdf`, `pdfplumber`, `pikepdf`, Pillow,
Tesseract, and Poppler.
