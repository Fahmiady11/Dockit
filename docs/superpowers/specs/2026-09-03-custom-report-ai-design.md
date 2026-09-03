# Design: Report Anatomy & Template Generation

Status: proposed, not implemented. Supersedes nothing; extends
`2026-08-31-pdf-document-skills-design.md`, which remains authoritative for
everything it covers.

## 1. Purpose

The product this feeds is a **custom report generator driven by AI**. A user
supplies:

- a source document (PDF or image) — an existing institutional report,
- a prompt describing what they want,
- the **required input fields** the finished report must accept.

The product returns a reusable **report template** — Word, HTML, TCPDF, FPDF,
or JSON — that reproduces the source document's structure with the user's
fields as placeholders.

`dockit` is not the product. `dockit`'s job is to hand the AI a starting point
strong enough that it never begins from a blank page, and specific enough that
a model with weak file-reading ability (the user reports this of ChatGPT in
particular) can work from a compact JSON handoff instead of the original file.

### The gap this design closes

Today `dockit convert --to docx` produces a structurally flat document:
paragraphs in reading order, then tables. It carries no notion of what a region
*is*. Measured on a real source (`example_dokumen/79d7470c-…pdf`, verified
2026-09-03):

```
role     font name                      size   bbox(x0,top)   text
body     CAAAAA+LiberationSerif-Bold    10.0   (149.2, 99.1)  INSTITUT AGAMA HINDU NEGERI GDE…
body     BAAAAA+LiberationSerif         10.0   ( 36.6,145.3)  Nama Mahasiswa : NI NENGAH DESI…
```

The first block is a letterhead; the second is a biodata line. Both classify as
`body`, because the only signal the current role classifier uses is font size —
and both are 10pt. No amount of threshold tuning fixes this: the information
that separates them is *position*, *text shape*, and *page symmetry*, none of
which the classifier consults.

### Success criteria

Each is stated against a measurable quantity, because "99% accurate" is not one
claim but four with very different feasibility (see §11).

1. Every text run in a converted Word document carries the source document's
   real font family, size, and weight — not Word's defaults — for digital PDFs.
2. A converted document's regions (§4) are correctly typed for at least the
   report families present in `example_dokumen/` after one calibration pass per
   family.
3. Given the user's required input values, the generated template contains a
   placeholder at every location where those values appear in the source.
4. The pipeline reports a numeric fidelity score against the source, so
   iteration has a target instead of an opinion.

### Non-goals

- Pixel-identical reproduction of arbitrary PDFs in Word. Word and PDF use
  different layout engines. `--to docx-exact` already attempts positional
  fidelity and demonstrates the cost: on a two-page transcript it produces a
  52×30 merged-cell grid that is correct on screen and impractical to edit.
  This design deliberately optimises for *editability*, which is in direct
  tension with positional fidelity.
- Font recovery from scanned input. Font identity exists only in a PDF's text
  layer. For a raster scan it is absent from the file, and no permissively
  licensed library recovers it reliably from pixels. Approximation
  (serif/sans, weight, size from glyph height) is the honest ceiling.
- Replacing the existing table extraction, segmentation, or retrieval layers.
- Making `dockit` decide document structure. Deciding that a bordered empty
  box is a "notes field", or that two symmetric columns are signature blocks,
  is judgement work. `dockit` supplies the facts that judgement needs.

## 2. What this does not disturb

Stated explicitly because the scope reads larger than it is. The following are
untouched:

| Component | Status |
|---|---|
| `ingest/` pipeline: `detect`, `textlayer`, `ocr`, `raster`, `preprocess` | unchanged |
| Block segmentation (`_gap_threshold` and its calibration) | unchanged |
| Table extraction, continuation chains, side-by-side detection | unchanged |
| The receipt contract (§4.2 of the base spec) | unchanged |
| `outline` / `grep` / `slice` / `table` | unchanged |
| `ops/`: split, merge, insert, compare, compress, rasterize | unchanged; `compare` is reused by §10 |
| `codegen/`: TCPDF, FPDF | unchanged |
| The five skills | documentation additions only |
| The test suite (348 passing, 0 warnings as of 2026-09-03) | remains the regression net |

One existing module is rewritten internally: `convert/docx.py` (~180 lines)
becomes a dispatcher over region writers (§9). Its CLI surface, its receipt,
and its existing tests do not change.

`--to docx-exact` is retained as an option but ceases to be the recommended
path. This is a deliberate demotion of recently completed work, recorded here
so the decision is visible rather than implicit.

## 3. Contract changes

All additive. Every existing key keeps its name, type, and meaning; consumers
read by key, so none breaks. This follows the precedent already set three times
by `suspect`, `continues`, and `adjacent`.

**Block shape** (`pages/NNNN.blocks.json`) gains:

```json
{
  "font": {
    "name": "CAAAAA+LiberationSerif-Bold",   // unchanged, raw, for traceability
    "size": 10.0,                             // unchanged
    "family": "LiberationSerif",              // new: subset prefix stripped
    "bold": true, "italic": false,            // new: normalised, not string-parsed
    "color": "#000000"                        // new
  },
  "label": "paragraph_title",                 // new: external layout label, if any
  "label_confidence": 0.78,                   // new
  "region": "kop"                             // new: see §4
}
```

`role` keeps its four values (`heading`/`body`/`table`/`figure`). It is not
extended and not replaced; `label` and `region` carry the richer taxonomies.
Five consumers read `role` today and none require changes.

**Table font** must not follow `cell_bbox`'s mistake. Per-cell font on a
65×7 table is 455 values; `cell_bbox` at that size was 92% of the manifest
before being moved to a sidecar (`3385b08`). Table font is therefore stored as
**two values per table** — the dominant body font and the header-row font —
which is sufficient because real tables use one or two faces. It lives on the
table entry, not in a per-cell structure.

**Manifest**: gains the two table-font scalars named above on each table entry,
and nothing else. Two values per table do not scale with cell count, which is
the property that matters — `cell_bbox` was removed not for being font-adjacent
but for growing with the grid. Nothing per block and nothing per cell is added
to the manifest; the manifest stays an index.

## 4. Document anatomy

The leverage in this problem is that institutional reports are not arbitrary
documents. They are assembled from a small, recurring set of regions. Naming
those regions converts the AI's task from "invent a structure" into "fill a
known skeleton".

Region taxonomy, with the signals that identify each and the Word construct
each maps to:

| Region | Identifying signals | Word construct |
|---|---|---|
| `kop` | image block plus 3–5 centred lines; font size decreasing downward; within the top ~15% of the page | centred paragraphs, or a borderless 2-column table (logo \| text) |
| `judul` | 1–2 centred lines; largest font size on the page; bold | centred bold paragraph |
| `biodata` | repeated `Label : Value` lines; the `:` column aligned vertically across lines | borderless 3-column table (label \| : \| value) |
| `body_text` | full-width paragraphs | plain paragraphs |
| `body_table` | ruled grid | Word table (existing extraction) |
| `evaluasi` | checkbox glyph or empty square plus a numbered list | paragraphs with glyphs, or a 2-column table |
| `catatan` | large bordered box containing no text | 1×1 bordered table |
| `ttd` | ≥2 block groups whose `x0` values are symmetric about the page centre; a line matching `^NIP\.` or `^NIM\.`; within the bottom ~25% | borderless N-column table |
| `footer` | page number, or a legend such as `SKS : Satuan Kredit`; smallest font on the page | section footer, or small paragraphs |

Two design rules govern this layer:

1. **No region is decided by one signal.** The failure that motivated this
   design (a 10pt bold letterhead indistinguishable from 10pt body text)
   is exactly what single-signal classification produces. Detection combines
   relative position, text pattern, font rank within the page, and column
   symmetry. This mirrors the convention already established by
   `tables.is_continuation` and `tables.is_adjacent`, both of which require
   multiple independent signals and document why one is insufficient.
2. **Region typing is reported, never silently corrected.** An ambiguous
   region is emitted with its candidates and a warning, following the project's
   existing practice of telling the agent when to distrust a result rather than
   guessing quietly.

The reference target for a well-formed output is
`example_dokumen/berita_acara/Berita_Acara_Ujian_Seminar_Proposal (1).docx`
(produced by the user from PaddleOCR output plus an AI pass, inspected
2026-09-03; the directory is gitignored, so the file is not in the repository
— the description below is the authoritative record of what it contained):
a single A4 portrait
section, ordinary paragraph flow, two small purposeful tables (a 1×1 notes box
and a 2×2 signature block), and font sizes that vary meaningfully — 12pt bold
ministry lines, 13pt bold university, 11pt bold faculty, 9pt address, 14pt bold
title, 11pt body. Its `w:rFonts` is unset throughout: the sizes and weights
were inferred visually and are plausible; the family could not be, and is
absent. That absence is precisely what §5 supplies.

## 5. Font enrichment

For digital PDFs the data already exists and is accurate. Verified on
`example_dokumen/79d7470c-…pdf` (2026-09-03):

```
BAAAAA+LiberationSerif          9.0pt   336 words
BAAAAA+LiberationSerif         10.0pt   103 words
CAAAAA+LiberationSerif-Bold    10.0pt     9 words
```

`pdfplumber` also exposes `non_stroking_color`, which is not currently
captured.

Three gaps to close:

1. The six-character subset prefix (`BAAAAA+`) is not stripped. Passed to Word
   verbatim it names a font no system has, and Word substitutes silently.
2. Weight and slant are inferred ad hoc (`"bold" in name.lower()`) at two call
   sites rather than normalised once at ingest.
3. `convert/docx.py` does not read font information at all — verified by grep,
   zero occurrences — so every converted document renders in Word's default
   face. `convert/docx_exact.py` passes font for text blocks but hard-codes
   `font_name: ""`, `font_size: None` for every table cell.

Item 3 is the whole of the user-visible symptom. Items 1–2 are what make the
data usable without string parsing on the consumer side.

Where a family name is opaque even after prefix stripping, the embedded font
program can be read with `fontTools` (MIT) for its true family and weight.
This is optional and low priority; the subset prefix carries the family in the
common case.

## 6. External layout input

The user's existing workflow already produces a strong layout analysis from
PaddleOCR. Rather than reimplement layout detection, `dockit` accepts it.

```
dockit layout-merge <docpack> --layout-json <paddle.json>
```

The command reads an external layout analysis, aligns it to the docpack's own
blocks, and writes the enriched blocks — with `label`, `label_confidence`, and
(once §4 lands) `region` populated.

Output goes to a **new file** per page, `pages/NNNN.blocks.merged.json`, not
in place over `pages/NNNN.blocks.json`. Three reasons: the ingest output stays
reproducible from the source alone; re-running with a corrected or different
analysis is idempotent rather than destructive; and a consumer can tell
whether it is reading `dockit`'s own extraction or an externally enriched
view. Consumers that want enrichment read the merged file and fall back to the
plain one, the same precedent the table `cell_bbox` sidecar set in `3385b08`.

**Division of authority.** For a digital PDF the external analysis contributes
structure only; text and font come from the docpack, because the PDF's own text
layer has no recognition error and carries font metadata that a vision model
cannot produce. For a scan the external analysis may also supply text.

| From the external analysis | From the docpack |
|---|---|
| semantic label (~20 categories) | font family, size, weight, colour |
| reading order | exact text (digital PDFs) |
| polygon geometry | tables, continuation chains, side-by-side groups |

**Coordinate alignment.** External analyses are expressed in pixels at the
resolution the page was rasterised. The sample analysis reports
`width: 1191, height: 1684` for an A4 page (595.3 × 841.9 pt), i.e. 144 dpi;
the scale factor is therefore `72/144 = 0.5`. The dpi is *derived* from the
ratio of reported pixel width to the true page width in points, never assumed.
Both coordinate systems place the origin at the top-left, so no axis inversion
is required.

Alignment reuses `roles.word_in_any_table` — the existing, tested
"is this word's centre inside this box" predicate — rather than a new
implementation. The `72/dpi` conversion likewise already exists and is
pinned by a test at a non-unity dpi in `ocr.py`.

This command is why the alignment belongs in `dockit` rather than in the
agent: coordinate arithmetic is the defect class this project has hit most
often (OCR dpi scaling, gap thresholds, the 18pt-vs-14.5pt gutter
mis-calibration, `cell_bbox` row alignment), and every instance was caught by
a test rather than by inspection. A wrong dpi shifts every box while leaving
the output looking plausible.

It also addresses the weak-file-reading constraint: the merged output is one
compact labelled structure, small enough to paste into any model's context,
where the raw external analysis for a single page runs to ~30 blocks plus ~34
detection boxes with full polygons.

## 7. Placeholder anchoring

The largest fidelity gain available, and nearly deterministic.

The product already receives the user's required input **values**. The template
step therefore does not need to infer which text is variable. It needs to find
known strings and replace them:

```
input:     nama = "NI NENGAH DESI…", nim = "1674201165", ipk = "3.71"
source:    "Nama Mahasiswa : NI NENGAH DESI…"
template:  "Nama Mahasiswa : ${nama}"
```

Text that matches no supplied value is static template text. This reduces a
generative task to a search-and-replace guided by ground truth, and it matches
the placeholder convention the user's own templates already use
(`${nim}`, `${nama_prodi}`, `${ips}`, `${tgl_cetak}` in
`example_dokumen/khs/KHS Template (2 tabel, sejajar).docx`).

Locating reuses `grep`, `slice`, and the `fields` machinery. Matching must be
normalised (case, whitespace, and the money/date coercions `fields` already
implements) and must report values it could not locate rather than silently
producing a template with a hard-coded value in it.

## 8. Region writers

`convert/docx.py` becomes a dispatcher: each region type from §4 has a writer
that emits the Word construct named in that table. The same dispatch shape
serves HTML and the TCPDF/FPDF generators, so a region taxonomy defined once
drives every output format.

This is the one internal rewrite in this design. The CLI surface, the receipt,
and the existing tests are unchanged; the ~30 existing `to_docx` tests are the
guard rail for the rewrite.

## 9. Output formats

Unchanged in name, improved in fidelity: `docx`, `html`, `json`, plus the
existing `docx-exact` and `pdf-searchable` targets and the `codegen`
generators. `docx-exact` gains nothing here beyond §5's font work and stays
available for the positional-fidelity case it was built for. `json` becomes the
canonical AI handoff — the compact, fully labelled structure described in §6 —
and is the format the product should prefer when the consuming model reads
files poorly.

## 10. Verification loop

99% is not reached by better heuristics. It is reached by measuring the gap and
iterating. The machinery exists:

```
generate  →  render output back to PDF  →  dockit compare <out.pdf> <source.pdf>
          →  feed the per-page similarity and diff back to the AI  →  repeat
```

`ops/compare.py` already reports per-page similarity, and `codegen --verify`
already renders and checks generated output. What is missing is the closed
loop and a single reported number. Without it, "99%" is a feeling; with it, it
is a target.

## 11. What 99% can and cannot mean

| Metric | Achievable | Basis |
|---|---|---|
| Text captured from the source | yes, ≥99% | digital PDFs are exact today; scans depend on the external OCR |
| Regions typed correctly | yes, ~99% | after one calibration pass per report family (§13) |
| Placeholders located correctly | ~100% | the values are supplied by the user (§7) |
| Pixel similarity for an arbitrary PDF | **no** | different layout engines; do not promise this |
| Word output remains easy to edit | yes | and it is in tension with pixel fidelity — `docx-exact`'s 52×30 grid is the counter-example |
| Font on scanned input | **no** | absent from the file; approximation only |

## 12. Optional external layout backend

If a local PaddleOCR install is wanted rather than a user-supplied JSON, it
fits the existing optional-backend pattern (`backends.py` already probes
`tesseract`, `pdftoppm`, `pdftotext`, `php` and degrades gracefully).

Verified 2026-09-03:

- Licence: Apache-2.0 — compatible with this project's permissive-only
  constraint.
- Runs fully locally; the documentation names offline and privacy-sensitive use
  as a supported mode.
- Python 3.8–3.12. PaddlePaddle has **no** Python 3.14 wheels, and this
  project's venv is 3.14. It therefore cannot be a direct dependency; it is
  invoked as an external CLI in its own 3.12 environment, exactly as
  `tesseract` and `php` are.
- CLI: `paddleocr pp_structurev3 -i <input> --save_path <out> --device cpu`.
- Models cache to `~/.paddleocr/`; layout models range ~5 MB to ~126 MB.
- Module toggles exist (`use_table_recognition`, `use_formula_recognition`,
  `use_seal_recognition`, `use_chart_recognition`). Table recognition stays
  **off**: table extraction here is heavily tested (a 66-row continuation
  verified byte-identical against source CSVs) and re-litigating it against a
  model is not warranted.

Two consequences that are not code changes and require explicit agreement:

1. **The offline promise must be amended.** `README.md` states "no upload, no
   API calls, no network access at any point"; the base spec makes the same
   claim. A one-time model download contradicts it. The accurate statement is:
   *runtime is fully offline; first-time setup downloads models.*
2. **A privacy note belongs in the docs.** The analysis that motivated this
   design was produced by PaddleOCR's hosted demo — the sample JSON references
   `pplines-online.bj.bcebos.com` with authorisation tokens and stores the
   input and preprocessed images there. Real student records went to a third
   party. The local install is the only mode consistent with this project's
   stated posture, and the documentation should say so plainly.

## 13. Layout fingerprint and reuse

`example_dokumen/` contains 1360 report templates. The operative economy is
that layout repeats: every KHS shares a layout, every berita acara shares
another. A **fingerprint** — region count, region order, and coarse positions
of `kop` and `ttd` — keys a cache of already-calibrated templates. A document
whose fingerprint is known skips analysis entirely and renders through a
template that is by construction 100% consistent with its family.

Precedent exists: `schema-new` and `fields-learn` were built for exactly this
"learn a recurring shape, record the rules, reuse them" job.

## 14. Risks and accepted limitations

| Risk | Mitigation |
|---|---|
| Region misclassification produces confidently wrong structure | multi-signal detection (§4 rule 1); ambiguous regions warn rather than guess |
| Model output is not byte-stable, so the project's fixture-determinism discipline cannot cover the external-analysis path | tests consume recorded analysis JSON, never live inference |
| External layout adds a heavy optional dependency | opt-in flag, separate environment, graceful degradation, `doctor` reports presence |
| Per-page model inference is orders slower than the current ~0.5 s whole-document ingest | opt-in only; warn on large documents |
| `convert/docx.py` rewrite regresses working behaviour | existing ~30 tests are the guard; the CLI contract does not change |
| Scanned input has no font data | documented product-level limitation, not hidden |

## 15. Decomposition

This is too large for one implementation plan. It decomposes into sub-projects,
each of which should get its own plan and its own review cycle. Ordered by
dependency and by value delivered per unit of risk:

1. **Font enrichment** (§5) — additive, no new dependency, closes the
   user-visible symptom. Foundation for everything after it.
2. **`layout-merge`** (§6) — one new command, owns the coordinate arithmetic,
   produces the compact AI handoff.
3. **Region typing** (§4) — the anatomy layer, plus the region writers (§8).
4. **Placeholder anchoring** (§7) — highest fidelity gain; depends on 1–3.
5. **Verification loop** (§10) — useful only once 1–4 exist.
6. **Fingerprint and reuse** (§13) — scale optimisation, last.

Items 1, 3, 4, 5, and 6 require no external OCR at all: region typing can run
on position, text pattern, and font rank from `dockit`'s own extraction.
The external analysis improves accuracy and is the answer for scanned input,
where `dockit` is weakest and a vision model is strongest. It can be added at
step 2 or deferred without blocking the rest.
