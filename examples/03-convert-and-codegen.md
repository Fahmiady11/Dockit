# Example 3: convert to other formats, and generate PHP that redraws it

`doc-convert` turns a docpack into a format someone else's tooling can open.
`pdf-codegen` goes further: it emits runnable PHP that reconstructs the
document using TCPDF or FPDF, two widely-used (non-AGPL) PHP PDF libraries.

## Setup

```
uv run python examples/build_samples.py
export PATH="$PWD/.venv/bin:$PATH"   # after ./setup.sh, puts `dockit` on PATH
```

Ingest both a digital sample and a scanned one (`scan.pdf` is `report.pdf`
rasterized to images, so it has no text layer and must be OCRed):

```
dockit ingest examples/samples/report.pdf -o /tmp/dockit-examples/report
dockit ingest examples/samples/scan.pdf -o /tmp/dockit-examples/scan --lang eng+ind
```

```json
{"ok":true,"cmd":"ingest","out":["/tmp/dockit-examples/report"],
 "stats":{"pages":2,"kind":"digital","tables":0,
          "est_tokens_full":60,"est_tokens_manifest":142},
 "next":"read /tmp/dockit-examples/report/manifest.json"}
{"ok":true,"cmd":"ingest","out":["/tmp/dockit-examples/scan"],
 "stats":{"pages":2,"kind":"scanned","tables":0,
          "est_tokens_full":60,"est_tokens_manifest":162},
 "next":"read /tmp/dockit-examples/scan/manifest.json"}
```

`kind: "scanned"` confirms OCR actually ran on `scan.pdf`; its text came out
identical to the digital original because the sample rasterizes cleanly at
200 dpi.

## The four `convert` targets

```
dockit convert /tmp/dockit-examples/report --to docx -o /tmp/dockit-examples/report.docx
dockit convert /tmp/dockit-examples/report --to html -o /tmp/dockit-examples/report.html
dockit convert /tmp/dockit-examples/report --to json -o /tmp/dockit-examples/report.json
dockit convert /tmp/dockit-examples/scan --to pdf-searchable \
  -o /tmp/dockit-examples/scan-searchable.pdf --source examples/samples/scan.pdf
```

```json
{"ok":true,"cmd":"convert","out":["/tmp/dockit-examples/report.docx"],
 "stats":{"target":"docx","bytes":36771,"pages":2}}
{"ok":true,"cmd":"convert","out":["/tmp/dockit-examples/report.html"],
 "stats":{"target":"html","bytes":1100,"pages":2}}
{"ok":true,"cmd":"convert","out":["/tmp/dockit-examples/report.json"],
 "stats":{"target":"json","bytes":1591,"pages":2}}
{"ok":true,"cmd":"convert","out":["/tmp/dockit-examples/scan-searchable.pdf"],
 "stats":{"target":"pdf-searchable","bytes":223869,"pages":2}}
```

Byte counts reflect this machine's installed library versions (python-docx, lxml, etc.);
only the receipt shape is guaranteed to match across machines — treat these numbers as illustrative, not exact.

`pdf-searchable` needs `--source`, the original PDF, because it stamps an
invisible OCR text layer onto the source's own pages rather than redrawing
them — that's also why its output is much larger than the others (it embeds
page images).

## `codegen`: both targets, both modes

"fpdf" here means the PHP FPDF library, not the Python `fpdf2` package used
to build these samples — both targets emit `.php`. `flow` reproduces text
top-to-bottom the way the source lays out; `absolute` pins every block to
its recorded x/y, more faithful to unusual layouts but harder to hand-edit
afterward.

```
dockit codegen /tmp/dockit-examples/report --target fpdf --mode flow \
  -o /tmp/dockit-examples/report_fpdf_flow.php
dockit codegen /tmp/dockit-examples/report --target fpdf --mode absolute \
  -o /tmp/dockit-examples/report_fpdf_abs.php
dockit codegen /tmp/dockit-examples/report --target tcpdf --mode flow \
  -o /tmp/dockit-examples/report_tcpdf_flow.php
dockit codegen /tmp/dockit-examples/report --target tcpdf --mode absolute \
  -o /tmp/dockit-examples/report_tcpdf_abs.php
```

```json
{"ok":true,"cmd":"codegen","out":["/tmp/dockit-examples/report_fpdf_flow.php"],
 "stats":{"target":"fpdf","mode":"flow","pages":2},
 "next":"php -l /tmp/dockit-examples/report_fpdf_flow.php"}
{"ok":true,"cmd":"codegen","out":["/tmp/dockit-examples/report_fpdf_abs.php"],
 "stats":{"target":"fpdf","mode":"absolute","pages":2},
 "next":"php -l /tmp/dockit-examples/report_fpdf_abs.php"}
{"ok":true,"cmd":"codegen","out":["/tmp/dockit-examples/report_tcpdf_flow.php"],
 "stats":{"target":"tcpdf","mode":"flow","pages":2},
 "next":"php -l /tmp/dockit-examples/report_tcpdf_flow.php"}
{"ok":true,"cmd":"codegen","out":["/tmp/dockit-examples/report_tcpdf_abs.php"],
 "stats":{"target":"tcpdf","mode":"absolute","pages":2},
 "next":"php -l /tmp/dockit-examples/report_tcpdf_abs.php"}
```

`next` always suggests `php -l <out>` — running it against every file above
reports "No syntax errors detected", on both targets and both modes.

## `--verify` without a local TCPDF/FPDF install

`--verify` executes the generated PHP and compares its rendered output
against the source page. Neither TCPDF nor FPDF ships with dockit (avoiding
that dependency is deliberate), so without `--lib-path` pointing at a real
copy of one, verification reports a clean skip, not a crash:

```
dockit codegen /tmp/dockit-examples/report --target fpdf --mode flow \
  -o /tmp/dockit-examples/report_verify.php --verify
```

```json
{"ok":true,"cmd":"codegen","out":["/tmp/dockit-examples/report_verify.php"],
 "stats":{"target":"fpdf","mode":"flow","pages":2,
          "verify":{"ran":false,"similarity":null,
                    "warnings":["TCPDF/FPDF not found; pass --lib-path <path to the library> to run verification"]}},
 "next":"php -l /tmp/dockit-examples/report_verify.php"}
```

`verify.ran: false` and `similarity: null` — the code is still generated and
still lint-clean, dockit just couldn't render and compare it. Pass
`--lib-path <dir containing fpdf.php or TCPDF's autoload>` to get a real
`similarity` score against the source page image (requires `--render` at
ingest time, or `--source` pointing at the original PDF).
