# dockit

Local, offline PDF and scanned-document toolkit for coding agents.

If your agent supports Agent Skills, the five skills under `skills/` are
discovered automatically after `./install.sh`. If it does not, use the CLI.

## Setup

    ./setup.sh          # bootstraps uv, the venv, and dependencies
    ./bin/dockit doctor # reports which backends are present

## The one rule

`dockit ingest` turns any PDF or image into a `docpack/`. Read
`docpack/manifest.json` — never `docpack/text.txt`, which holds the whole
document and exists only for `dockit grep` to scan.

    ./bin/dockit ingest report.pdf -o docpack/
    ./bin/dockit outline docpack/
    ./bin/dockit grep docpack/ "revenue" --context 2
    ./bin/dockit --max-tokens 1500 slice docpack/ --pages 3-5

Every command prints one JSON receipt and no document text. The four retrieval
commands above are the exception, and they are bounded by `--max-tokens`.

    ./bin/dockit --help    # the full command list

## Conventions

- Python 3.14 via `uv`. No `pip`; there is none on this machine.
- No AGPL dependencies: PyMuPDF and Ghostscript are never used.
- Tests: `uv run pytest -q`. Fixtures are generated, never committed.
