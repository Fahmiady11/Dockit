# dockit

A local, offline CLI plus five Agent Skills for token-efficient PDF and
scanned-document work. Everything runs on your machine: no upload, no API
calls, no network access at any point.

`dockit` turns a PDF, scan, or photo into a **docpack** — a small directory
of per-page text, tables, and layout metadata — and gives an agent (or you)
a set of narrow commands to query it, instead of ever loading the whole
document into context.

## Setup

```
./setup.sh
./install.sh
```

`setup.sh` bootstraps `uv`, creates the venv, and installs dependencies, then
runs `dockit doctor` so you can see which optional backends (OCR, rasterize,
etc.) are present. `install.sh` symlinks the five skills into the places
coding agents look for them — see [Installing the skills](#installing-the-skills)
below.

## The docpack idea

Ingest once, read cheaply forever after. `dockit ingest` writes a manifest
that describes the document — page count, headings, table locations, OCR
confidence — without embedding the document's own text. An agent reads
`manifest.json` (a few hundred tokens) to decide what it actually needs, then
pulls only those pages or tables through `outline`, `grep`, `slice`, or
`table` — the four commands that return document content, each bounded by
`--max-tokens`.

The payoff scales with document size. A 42-page report might cost
**41,200 tokens** to read in full, against **900 tokens** for its manifest —
roughly a 45x reduction before a single page of content has even been
requested:

```json
{"stats": {"pages": 42, "tables": 7,
           "est_tokens_full": 41200, "est_tokens_manifest": 900}}
```

Never read `docpack/text.txt` directly — it holds the entire document and
exists only so `dockit grep` has something to scan on disk.

## Installing the skills

```
./install.sh              # symlinks into ~/.claude/skills and ~/.agents/skills
./install.sh --dry-run     # show what would happen, touch nothing
./install.sh --project --target <dir>   # symlink into <dir>/.claude/skills
                                          # and <dir>/.agents/skills instead
./install.sh --force       # replace a non-symlink entry at the destination
./install.sh --uninstall   # remove only the symlinks this tool created
```

`~/.claude/skills/` and `~/.agents/skills/` together cover Claude Code,
Cursor, Codex, GitHub Copilot, and Gemini CLI — Cursor reads `.claude/skills/`
(both home- and project-rooted) for compatibility as well as its own
`.agents/` paths. Restart your agent after installing so it rediscovers
skills. If your agent doesn't support Agent Skills, use the CLI directly
(`./bin/dockit --help`); `AGENTS.md` is written for that case.

## The five skills

| Skill | What it does |
| --- | --- |
| `doc-ingest` | PDF/scan/image -> docpack. Handles digital text layers and OCR automatically. Every other skill starts here. |
| `doc-extract` | Pulls named fields (invoice number, dates, totals, line items) out of a docpack against a JSON schema, escalating only what it can't resolve. |
| `doc-convert` | docpack -> Word (`.docx`), semantic HTML, JSON, or a searchable PDF with an invisible OCR text layer. |
| `pdf-codegen` | docpack -> runnable TCPDF or FPDF PHP source that reconstructs the document, as a template or a position-faithful replica. |
| `pdf-ops` | Split, merge, insert, compare, compress, and rasterize PDFs directly — no ingest step needed. |

Each skill's `SKILL.md` documents its own commands, receipt shapes, and
failure modes in full; this table is only an index.

## Command list

```
dockit doctor                                   # report backend availability
dockit ingest <src> -o <docpack> [--ocr auto|force|never] [--lang eng|ind|eng+ind]
                                 [--pages RANGE] [--preprocess LIST] [--render]
                                 [--password PW]
dockit outline <docpack>
dockit grep <docpack> <pattern> [--context N] [--ignore-case / --no-ignore-case]
dockit slice <docpack> --pages RANGE
dockit table <docpack> <table_id> [--format md|csv]
dockit fields <docpack> --schema <schema.json> [-o out.json] [--threshold N]
dockit schema-new <docpack> -o <schema.json> [--name NAME]
dockit fields-learn --schema <schema.json> --field NAME --strategy JSON --sample FILE
dockit convert <docpack> --to docx|docx-exact|docx-layout|html|json|pdf-searchable -o <out>
                         [--embed-images] [--schema FILE] [--source PDF] [--lang eng|ind|eng+ind]
dockit codegen <docpack> --target tcpdf|fpdf [--mode flow|absolute] -o <out.php>
                         [--pages RANGE] [--lib-path DIR] [--verify] [--source PDF]
dockit rasterize <src> -o <dir> [--dpi N] [--pages RANGE] [--format png|jpeg]
dockit compress <src> -o <out.pdf> [--target screen|ebook|prepress]
dockit split <src> -o <dir> [--ranges RANGE] [--every N] [--at-bookmarks] [--at-blank]
dockit insert <base> --file <pdf> --at N -o <out.pdf>
dockit merge <src>... -o <out.pdf>
dockit compare <a> <b> -o <dir> [--mode text|visual|text+visual]
```

Every command prints exactly one JSON receipt on stdout — `{"ok": bool,
"cmd": ..., "stats": {...}, ...}` — and nothing else. `outline`, `grep`,
`slice`, and `table` are the only commands whose receipts carry document
content, and that content is always capped by `--max-tokens` (default 1500,
settable globally as `dockit --max-tokens N <cmd> ...`).

Run `dockit --help` or `dockit <cmd> --help` for the authoritative,
in-tool version of this list.

## Licensing stance

MIT-licensed, no AGPL dependencies anywhere in the stack. Rasterizing and
compressing use `poppler-utils` and `pikepdf`, not Ghostscript; rendering
uses `pypdf`/`pdfplumber`/`Pillow`, not PyMuPDF. This is a deliberate,
by-design constraint, not an oversight — it's why `dockit doctor`'s backend
list never mentions either.

## Tests and examples

```
uv run pytest -q                                   # the full suite
uv run python -m dockit.tools.validate_skills skills  # lint the five SKILL.md files
uv run python examples/build_samples.py              # generate sample PDFs
```

`examples/` contains four copy-pasteable runbooks that walk the CLI against
those generated samples, each showing real commands and real receipts:

1. [`01-read-a-report.md`](examples/01-read-a-report.md) — ingest, read the
   manifest, `outline`, `grep`, `slice`.
2. [`02-extract-invoice-fields.md`](examples/02-extract-invoice-fields.md) —
   `fields` against the bundled invoice schema, then the unresolved-field
   path: read the slice, `fields-learn` a working strategy.
3. [`03-convert-and-codegen.md`](examples/03-convert-and-codegen.md) — all
   four `convert` targets, `codegen` in both modes for both targets, and what
   `--verify` reports without a local TCPDF/FPDF install.
4. [`04-pdf-operations.md`](examples/04-pdf-operations.md) — `split`,
   `merge`, `insert`, `compare`, `compress`, `rasterize`.

Fixtures are generated, never committed — `tests/fixtures.py` and
`examples/build_samples.py` share one generator so nothing drifts between
what the tests exercise and what the examples show.
