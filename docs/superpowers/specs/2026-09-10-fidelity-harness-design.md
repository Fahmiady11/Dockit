# Design: an end-to-end fidelity harness

Status: approved, not implemented
Date: 2026-09-10
Branch: `dockit-implementation`

## 1. Purpose

Fidelity work in this project is currently judged by a person looking at a
rendered page. That has caught real defects, but it does not scale to a
growing corpus, it cannot rank one defect against another, and it cannot
tell a regression from a thing that was always broken.

This builds the instrument: a harness that takes every document in the
example corpus through the whole pipeline -- ingest, then every converter
and every code-generation mode -- and reduces the result to numbers that
can be compared against a committed baseline.

It measures. It does not fix. Every defect it reports is someone else's
work item, including the two named in §7.

## 2. Why a computable metric changes the argument

The metric that motivated this design is **text wider than the box it is
drawn in**. FPDF's `Cell` does not clip, so an overflowing cell silently
overprints its neighbour. Prototyped against the current build:

| document | overflowing cells | total overflow |
| --- | --- | --- |
| `tes4` | 19 | 270.11pt |
| `tes3` | 11 | **6803.24pt** |
| `tes` | 16 | 236.38pt |

(Measured after the Garamond -> times mapping landed. Before it the totals
were 759.86, 6803.24 and 380.90pt: fixing one font mapping removed 64% of
`tes4`'s overflow and 38% of `tes`'s, and moved `tes3` not at all, because
`tes3` is Metropolis and helvetica is already the right class for it. That
is a second argument for the harness -- a single mapping change swung two
documents hard and left the third untouched, which is not something a
render comparison would have quantified.)

That table is the argument for the harness. Reading the three rendered
pages, `tes` looks the worst -- it is the busiest, and its header visibly
crowds. The measurement says `tes3` is worse by an order of magnitude,
because its table collapses into two rows and one cell holds sixty course
names. A person comparing renders would have ranked these wrong, and did.

## 3. Two layers, because "regression" and "visual" are different jobs

**The regression layer** is pytest. It runs the pipeline, computes the
metrics, and compares them against a committed baseline. It is a gate: it
belongs in CI and it fails a build.

**The visual layer** is a script. It renders input beside output, crops the
regions the metrics flagged, and writes PNGs for a person to look at. There
is no assertion for "looks right", so this must not pretend to be a test.

Keeping them apart is the whole point. A visual check dressed up as a test
either asserts nothing or asserts pixels, and this project has already
learned what a test that asserts nothing costs.

## 4. Input discovery

The harness scans `example_input/` for `*.pdf`, falling back to
`file_input/` while that directory does not exist. Order is
`tes4`, `tes3`, `tes` first -- the user's stated order, simplest to
hardest -- then anything else alphabetically. A name not in the explicit
list still runs; adding a PDF requires no code change.

Ordering matters for reading the output, not for correctness: each
document is independent, and a failure in one must not stop the rest.

## 5. The matrix

Per document: `ingest`, then

- `convert --to docx`, `docx-exact`, `docx-layout`, `html`, `json`
- `codegen --mode flow|absolute|template` x `--target fpdf|tcpdf`

Both targets are executed, not just linted, and the resulting PDFs
rasterised. **TCPDF is the primary target**: the system this generator
feeds is PHP-based and uses TCPDF, so its output is the one that has to be
right. FPDF stays in the matrix because it is the stricter of the two --
it has no `writeHTML`, no real `MultiCell` control, no font embedding --
so code that renders correctly under FPDF renders correctly under TCPDF,
and a divergence between the two is itself a finding.

**Pin TCPDF to `^6.6`.** Version 7.x is not the same library: it is a
rewrite over `tc-lib-pdf`, and the generated code fails inside the
constructor before reaching a single emitted line
(`Com\Tecnick\Pdf\Font\Exception: unable to read file: helvetica.json`).
Verified against 6.11.4, where all three modes run and produce PDFs.

## 6. What is measured

Per document, all of it derived rather than eyeballed:

| metric | today, on `tes` |
| --- | --- |
| overflowing cells, and total overflow in points | 16, 236.38pt |
| rows whose `top + height` passes the next row's `top` | 0 |
| tables whose right edge passes the page width | 0 |
| `--verify` raster similarity, per page | 0.9519 |
| `php -l` clean on every generated file | yes |
| every `.docx` opens as a valid zip with a readable `document.xml` | yes |
| `flow` output byte-identical to the committed baseline | yes |

`flow`'s baseline was refreshed once, deliberately, when the Garamond
mapping changed: 22 lines per affected file, every one a `SetFont`. A
font-mapping fix cannot be confined to two of three modes, so freezing
`flow` against it would have left that mode alone with the wrong face.

The first three are new. The rest already exist as ad-hoc checks that have
been run by hand repeatedly during this branch; the harness is where they
stop being ad-hoc.

## 7. Known defects this will record, not fix

Both were measured while designing this, and both are out of scope:

- **Core fonts are not the document's fonts.** The corpus is Garamond,
  Metropolis and Pristina. Mapping Garamond to times took most of the
  width error out, but times is not Garamond and Pristina is a script face
  with no core equivalent at all. The real fix is embedding the actual
  faces with `AddFont`, which the user has raised as future work
  (auto-download and convert to the FPDF/TCPDF format).
- **Table cells do not wrap.** `FORMULASI & TEKNOLOGI SEDIAAN FARMASI CAIR
  & SEMI PADAT` is two lines in the source and one 225.61pt line in a
  155.91pt cell here, because `Cell` does not wrap and `MultiCell` would
  break the `SetXY`-per-row model absolute mode depends on.

`tes3`'s 6803.24pt is a third, larger defect: ingest detects two rows for a
600pt table. Also out of scope, also recorded.

A fourth, measured while adding TCPDF: **the generator emits FPDF-shaped
code**. At 150dpi against the same source, FPDF absolute scores 0.9491 and
TCPDF absolute 0.9311 -- the richer library scores WORSE, because
`SetXY` + `Cell` uses none of what makes it richer. TCPDF's `writeHTML`,
its `MultiCell` padding control and its `addTTFfont` are exactly what
would close the wrapping and font-substitution defects above, and FPDF
cannot do any of them. The gap is a measure of unused capability, not of
TCPDF being worse.

## 8. Baselines

One JSON file per document under `tests/baselines/`, committed.

The comparison is **one-sided**: a metric that improves is not a failure,
and the harness prints what improved so the baseline can be refreshed
deliberately. A metric that worsens fails.

This is what keeps the suite green today with 46 overflowing cells across
the corpus while still making the 47th a build failure. The alternative --
failing on any overflow at all -- would put the suite in the red until the
font and wrapping work lands, which turns a gate into a to-do list.

A baseline is refreshed by a person, in a commit, with the improvement
visible in the diff. The harness never rewrites one on its own.

## 9. Error handling

A document that fails to ingest records the failure and the harness
continues to the next one; one bad input must not blind the whole corpus.
A missing external tool (`php`, `pdftoppm`) skips the checks that need it
with an explicit skip reason rather than a silent pass -- the distinction
this project already draws everywhere else between "verified" and "not
checked".

## 10. Success criteria

1. `pytest tests/test_fidelity_harness.py` passes against committed
   baselines on the current build.
2. Worsening any metric on any document fails that test, with a message
   naming the document, the metric, the baseline and the new value.
3. Improving a metric does not fail, and is reported.
4. Adding a PDF to `example_input/` brings it into the run with no code
   change; its first run writes a baseline for a person to review.
5. The visual script emits, per document, an input-vs-absolute-vs-template
   sheet plus a zoom crop of each flagged region.
6. A missing `php` or `pdftoppm` skips with a reason, never silently.
7. The full suite stays green, `flow` stays byte-identical, and nothing
   under `src/dockit/convert/` is touched.

## 11. Files in scope

```
tests/test_fidelity_harness.py     the regression layer
tests/fidelity/__init__.py         metric computation, shared by both layers
tests/fidelity/metrics.py          overflow, row overrun, page overrun
tests/fidelity/pipeline.py         run ingest + converters + codegen
tests/baselines/<doc>.json         one committed baseline per document
bin/fidelity-report                the visual layer (script, not a test)
```

## 12. Non-goals

- Fixing the font fallback, the missing cell wrapping, or `tes3`'s row
  collapse. The harness exists to measure them.
- Touching `src/dockit/convert/`, or `flow` mode's frozen output.
- Rewriting the generator to use TCPDF's richer API. That is the work the
  measurements below argue for, not part of building the instrument.
- Pixel-diffing renders as a test assertion. The visual layer is for a
  person; the numbers are the gate.
