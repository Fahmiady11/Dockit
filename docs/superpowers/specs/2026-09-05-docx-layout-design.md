# Design: `docx-layout` — semantic reconstruction to native Word

Status: proposed
Date: 2026-09-05

## 1. Purpose

Add a conversion target that rebuilds a digital PDF as **native Word
constructs** — real paragraphs with real alignment, real tables with real
borders, real placed images — instead of replicating coordinates.

### The gap this design closes

Measured on `file_input/tes.pdf` (a one-page academic transcript: dense
lattice table, two-column body, vector logo) rendered through Word 16.112
and compared against the source at 110 dpi:

| Output | Pages | Ink vs source | Table borders | Alignment | Logo |
|---|---|---|---|---|---|
| source PDF | 1 | 100% | yes | yes | yes |
| `--to docx-exact` | 2 | **47.6%** | none | none | missing |
| `pdf2docx` (reference only) | 1 | 87.6% | partial | yes | missing |

`docx-exact` renders less than half the document's ink. Three root causes
were measured, not guessed:

1. **Word's default table cell margins.** `TableNormal` carries
   `tblCellMar` left/right `108` dxa = 5.4 pt a side. `build_grid` sizes
   every grid cell to exactly its text's bbox, so each cell is 10.8 pt too
   narrow. Across the 372 text regions on this page the median bbox width
   is 26.9 pt — **40.1% of usable width is lost in the median cell**. Text
   wraps, and `WD_ROW_HEIGHT_RULE.EXACTLY` then clips the overflow. Observed
   results: `No. 482012024000385` → `No.`; `Fak. Sains dan Teknologi` →
   `Fak. Sains dan`; the right-hand `No` column's `32, 33, 34…` → `3, 3, 3…`.
   Zeroing `tblCellMar` on the generated file restored every one of them.
2. **No vector graphics are captured at all.** The page carries 2960 stroke
   operators — the table lattice, the rule under the masthead, the boxes
   around `JUDUL SKRIPSI` and `PREDIKAT`. `ingest/` has no concept of a line
   or a rectangle, so all of it is lost. The data is already available:
   `pdfplumber` reports `page.lines` 2960, `page.rects` 4, `page.edges` 2979.
3. **Images inside annotation appearance streams are invisible.** The logo is
   a 2048×1833 JPEG plus SMask at
   `/Annots[0]/AP/N/Resources/XObject/IMG/Resources/XObject/Img`.
   `pikepdf`'s `Page.get_images()` recurses form XObjects reachable from page
   *content*, never from annotations, so it reports zero images.
   `pdfimages -list` finds it; so does walking the appearance stream directly.

The architectural point is larger than the three bugs. The invisible grid
fights Word's layout engine: it can be positionally accurate but never
tidy, never editable, and every cell is in a losing argument with Word's
own cell metrics. Native flow *uses* the engine — which is why the
reference conversion above reaches 87.6% while remaining editable.

### Success criteria

Verified with `dockit compare --mode text+visual` against the source, run
manually (see §12):

1. No text loss. Every character present in `pages/*.md` appears in the
   `.docx`, with no clipping.
2. Table rulings reproduced from the source's own vector data — for the
   transcript fixture, all 13 vertical and 45 horizontal rules present as
   cell borders. (The reference conversion drew only 60 vertical border
   sides against ~791 horizontal ones; this design must not repeat that.)
3. Images placed, including annotation-sourced ones.
4. Output is genuinely editable: real `<w:p>` paragraphs with `w:jc`, real
   `<w:tbl>` with `<w:tcBorders>`, no text boxes, no positioning grid.
5. Single page in, single page out.

### Non-goals

- **Pixel-exact output.** Adopted verbatim from the report-anatomy design
  §11: *pixel similarity for an arbitrary PDF — no; different layout
  engines; do not promise this.* This design supplies layout *intent*; Word
  performs layout. Ruling positions will drift a few points (the reference
  conversion measured median 0.00 pt, maximum 3.96 pt).
- **Font embedding.** The source embeds Garamond as a TrueType subset
  (`FontFile2`, ~51 KB) and this machine has no Garamond installed, so Word
  substitutes and text metrics shift. Embedding a subset font into OOXML is
  a separate, self-contained piece of work; it is named in §14, not solved
  here.
- **Scanned/OCR pages.** Bboxes are imprecise and font sizes are glyph-height
  estimates. `fonts.size_is_estimated` already exists for exactly this and is
  honoured, but OCR input is out of scope.
- **Stream tables, multi-column reading order, list detection, header/footer
  promotion.** All deferred to a second spec — see §14.
- **Automated visual regression.** Not achievable offline (§12).

## 2. What this does not disturb

- `manifest.json` gains **no** new fields. Everything here is a per-page or
  per-table sidecar, for the reason `write_table_cell_bbox` documents: the
  manifest is the cheap index read first on every operation, and this data
  scales with line and segment count.
- `docx`, `docx-exact`, `html`, `json`, `pdf-searchable` and both `codegen`
  generators keep their current behaviour. `docx-layout` is additive.
- No new dependency. `pdfplumber` (MIT) and `pikepdf` (MPL-2.0) are already
  in `pyproject.toml` and already carry everything required.
- The AGPL prohibition in `AGENTS.md` holds. **PyMuPDF and `pdf2docx` are
  not used.** `pdf2docx` appears in this document only as a measured
  reference point; its architectural approach is adopted, none of its code
  or dependencies are.

## 3. Relationship to the report-anatomy design

`2026-09-03-custom-report-ai-design.md` covers adjacent ground and this
design deliberately aligns with it, with one recorded deviation.

Aligned:

- Its §11 fidelity table is adopted as this design's non-goals.
- Its §10 verification loop is the mechanism used in §12 here; `dockit
  compare` and `codegen.verify.page_similarity` already exist.
- Its §5 font enrichment is complete (`ingest/fonts.py`), and this design
  consumes it rather than re-deriving faces.

Deviation, recorded deliberately: that design's §9 keeps output formats
"unchanged in name, improved in fidelity", implying `docx` should absorb
the improvement. This design adds a third target instead. Reason: `docx`
and `docx-exact` are covered by 57 existing tests across
`test_convert_docx_exact.py` (32) and `test_convert_docx_advanced.py` (25),
68 KB of them, and the two approaches answer genuinely different questions —
positional replication versus editable reconstruction. Adding a target
keeps both answers available and risks no regression. Revisit once
`docx-layout` has proven itself on real documents; collapsing three targets
into two is a cheap later change, un-shipping a regression is not.

## 4. Contract changes: docpack v2

`DOCPACK_VERSION` 1 → 2. A v1 docpack has no sidecars, so `docx-layout`
raises `DockitError("BAD_INPUT", …, hint="re-ingest the source PDF")` —
the pattern `docx_exact.to_docx_exact` already uses for missing page
dimensions. Every other target continues to read a v1 docpack unchanged.

Three new per-page sidecars, plus one shape change to an existing
per-table sidecar.

## 5. Line and run geometry — `pages/NNNN.lines.json`

```json
[{"block": "p0001_b03",
  "bbox": [70.87, 134.09, 541.56, 145.09],
  "runs": [{"text": "Peraturan Presiden Republik Indonesia Nomor 22 …",
            "font": {"name": "Garamond", "size": 11.0, "family": "Garamond",
                     "bold": false, "italic": false, "color": "#000000"}}]}]
```

Why it is needed: `blocks.json` stores one bbox for a whole block and one
font for a whole block, with the block's lines flattened into `text` joined
by `\n`. Alignment, line spacing and first-line indent are all properties of
*line* geometry, and a line that mixes faces — `JUDUL SKRIPSI :` bold
followed by a regular value — cannot be expressed by one font.

`textlayer._lines()` already groups words into lines and then discards the
grouping; this persists it. Runs are new: consecutive words on a line are
grouped while `(fontname, size)` is unchanged. `fonts.describe`
supplies `family`/`bold`/`italic` exactly as `_make_block` does today, so
faces cannot drift between the two files.

Runs split on `(fontname, size)`, not on colour. Colour is measured per
finished run rather than participating in the split: grouping by colour would
require char-level rather than word-level grouping, and the word/char
boundary is exactly what `_assign_colors` documents as unsafe to disturb —
asking `extract_words` for `non_stroking_color` re-splits words and silently
changes block segmentation. The consequence is bounded and deliberate: a line
whose colour changes mid-line while its face does not reports one run in its
dominant colour. A face change, which is what this sidecar exists to
preserve, is unaffected. Sub-project 2 should read a run's `color` as that
run's dominant colour, not as a guarantee of uniformity.

`block` keys each line to its parent so `blocks.json` remains the single
source of reading order and role. Ordering within the file is top-down,
matching `roles.finalize_block_order`.

## 6. Vector graphics — `pages/NNNN.graphics.json`

```json
{"rules": [{"bbox": [31.18, 178.59, 586.77, 180.01], "width": 0.57, "dir": "h"}],
 "boxes": [{"bbox": [48.0, 1012.4, 566.9, 1049.6], "width": 0.57,
            "stroke": true, "fill": null}]}
```

Populated from `page.lines`, `page.rects` and `page.curves`, normalised to
this codebase's top-down point convention on write — `pdfplumber` mixes
bottom-up (`y0`/`y1`) and top-down (`top`/`bottom`) across fields on the
same object, and every existing consumer here assumes top-down.

**Segment merging is the highest-risk logic in this design.** The page's
2960 line segments describe roughly 13 vertical and 45 horizontal rules;
each long rule is drawn as many short strokes. Written raw, the converter
would face 2960 independent border decisions. So:

```
merge_collinear(segments, tol) -> rules
```

Groups segments sharing an axis coordinate within `tol`, then merges those
whose extents touch or overlap, keeping the maximum stroke width in the
group. Pure — plain dicts in, plain dicts out, no `pdfplumber` and no
`python-docx` — and given the isolated-unit-test discipline that
`docx_exact.build_grid` and `textlayer._gap_threshold` already carry, for
the same reason: it is novel, it is geometric, and it is where a silent
error would be most expensive.

A cap on input segment count guards a pathological page. Over the cap,
graphics capture is skipped and a manifest warning is emitted; the
converter then degrades to no borders rather than failing. This follows the
existing ingest convention of warning rather than raising on
document-shaped surprises.

## 7. Image placement — `pages/NNNN.images.json`

```json
[{"name": "p0001_i01.png", "bbox": [281.12, 23.84, 337.12, 75.84],
  "src": "annot"}]
```

Today `write_image` records bytes under a name, and `pages_index[].images`
is a count — there is no position anywhere, so an image cannot be placed.
This sidecar adds the page rectangle.

`src` distinguishes provenance because the two paths derive position
differently: a content-stream image's rectangle comes from the CTM in force
at its `Do` operator, an annotation's from the annotation `/Rect`.

`ingest/images.py` gains an annotation walk: for each page annotation,
recurse `/AP/N` resources for image XObjects, honouring nested form
XObjects. On the sample document this recovers the logo — verified during
design, extracted cleanly at 118×110 with its alpha channel intact.

The existing `extract_images` behaviour and its warning shape are kept as
they are; this is an added source, not a rewrite.

## 8. Table cell fonts — `tables/<id>.bbox.json`

Per-cell entries change from a bare bbox to `{"bbox": […], "font": {…}}`.

`ingest/tables.py._font_of` currently measures two scalars per table — a
header face and a body face — and `docx_exact` applies row 0's to the
header and the body face to everything else. That is why the bold
`Jumlah SKS` and `Indeks Prestasi Kumulatif (IPK)` rows render regular.
Per-cell measurement fixes it, and reuses `_font_of` unchanged by calling it
per cell bbox rather than per table.

This changes the shape of a file that already exists, which is what makes
the version bump necessary rather than merely tidy. `DocPack.table_cell_bbox`
keeps its documented "absent is a legitimate state, return `None`" contract
and its v1 manifest `cell_bbox` fallback, so `docx_exact` continues to work
against old and new docpacks alike.

## 9. Converter: paragraph property inference

`convert/docx_layout.py`. Pure inference first, `python-docx` only at the
edges — the structure `docx_exact` uses, for the same testability reason.

```
infer_alignment(line_bboxes, column_bbox) -> "left"|"center"|"right"|"justify"
infer_spacing(line_bboxes, font_size)     -> line-spacing multiple
infer_indent(block_bbox, line_bboxes, column_bbox) -> (left, first_line)
infer_gaps(prev_block, block, next_block) -> (space_before, space_after)
```

`infer_alignment` rules, in order: left when `x0` is near-constant across
lines and `x1` varies; right when the converse; centre when
`x0 − column.x0` and `column.x1 − x1` agree within tolerance on every line;
justified when every line but the last spans the full column.

The subtle case is a **single-line block**, where centre and left are
indistinguishable from the block alone — a centred title and a
left-aligned one have identical line geometry. It is resolved against the
page's text column, computed as the union of body-block bboxes on that
page, so `TRANSKRIP AKADEMIK` is recognised as centred. When the column
itself is not confidently established, the answer is **left**: this design
does not guess centre from one line, on the same principle as the
report-anatomy design's "ambiguous regions warn rather than guess".

Page margins come from the content bbox union, **not** zero. `docx_exact`
sets all four margins to zero because its grid owns absolute position;
flow needs real margins, and a zero-margin section would push Word's own
paragraph layout against the paper edge.

## 10. Converter: graphics to borders

```
match_borders(cell_bbox, rules, tol) -> {"top":…, "bottom":…, "start":…, "end":…}
```

For one cell rectangle, decide which of its four sides has a merged rule
lying along it within tolerance, and at what stroke width. Each side is
either a width or absent.

This is the function that answers the reference conversion's worst defect.
Measured on the reference output: 396 `top` and 395 `bottom` border sides
drawn, against **29 `start` and 31 `end`** — vertical column separators
simply absent below the header, its best vertical rule reaching only 42.8%
continuity where the source's are solid full-height. The rulings were never
missing from the PDF; they were lost in that tool's own border heuristic.
Deriving each side from `rules` — the source's actual vector data — is
strictly more faithful than inferring it, and is the one place this design
should beat its reference rather than match it.

Rules not consumed by any table cell are classified once:

- a horizontal rule spanning the text column directly under a heading →
  that paragraph's bottom border
- a box enclosing exactly one block → that paragraph's four borders
- a box enclosing several blocks → a single-cell table wrapping them, which
  is how `JUDUL SKRIPSI` and `PREDIKAT` are reproduced
- anything remaining → dropped, with a warning naming the count

## 11. Converter: emission

Per page, in `blocks.json` reading order: a paragraph, a table, or an image.

- **Paragraphs** carry the inferred alignment, spacing, indent and gaps;
  runs come from `lines.json`, so a mixed-face line survives.
- **Tables** are real Word tables: `tblLayout` fixed, column widths from
  cell bboxes, per-cell borders from `match_borders`, per-cell fonts from
  §8, and cell text alignment inferred from where the text sits inside its
  own cell.
- **`tblCellMar` is set to zero on every emitted table.** This is the
  measured root cause from §1.1, designed in from the start rather than
  discovered again later.
- **Row heights are not forced to `EXACTLY`.** That rule is what converts
  an overflow into silent clipping. Flow rows size to content.
- **Images** are placed inline in reading order at the size their bbox
  gives; a standalone image above the first heading — the logo — becomes its
  own centred paragraph.

## 12. Verification

The machinery already exists and is reused rather than rebuilt:
`dockit compare --mode text+visual` reports per-page similarity through
`codegen.verify.page_similarity`, and `ops/compare.py` writes a
side-by-side.

Rendering a `.docx` back to PDF requires Word or LibreOffice, neither of
which is a dependency of this project and neither of which can be assumed
present. Therefore:

- **Automated visual regression is an explicit non-goal.** The test suite
  asserts structure, never appearance.
- Fidelity is confirmed by a human running `dockit compare` on a rendered
  output, at review time, on real documents.

Three test layers, in decreasing order of how much they protect:

1. **Pure-function unit tests** — `merge_collinear`, `infer_alignment`,
   `match_borders`, `infer_spacing`, `infer_indent`. Hand-built dicts, no
   `pdfplumber`, no `python-docx`. This is the real safety net, and it is
   the discipline `build_grid` and `_gap_threshold` already established.
2. **Synthetic docpack tests** — hand-built docpack directories through the
   converter, asserting on the generated `document.xml`: border sides per
   cell, `w:jc` values, `tblCellMar` zeroed, run counts and bold flags.
   `test_convert_docx_exact.py` is the template.
3. **Ingest tests** — generated PDF fixtures asserting sidecar contents.
   Fixtures are generated and never committed, per `AGENTS.md`.

A note on determinism: fixtures must include a document whose rules are
drawn as many short segments, since `merge_collinear` is the piece most
likely to regress and the transcript's 2960→~58 reduction is its only
real-world evidence so far.

## 13. Risks and accepted limitations

| Risk | Mitigation |
|---|---|
| `merge_collinear` tolerance mis-tuned — over-merges distinct rules, or leaves rules fragmented | pure function, isolated tests, fixture with deliberately fragmented rulings; fragmentation is the visible failure and is preferable to over-merge |
| Single-line alignment inference guesses wrong | resolved against the page text column; defaults to left rather than guessing centre |
| Word's own minimum row height still forces vertical drift | accepted and documented; flow, not position, is what this target promises |
| Font substitution keeps text metrics off | out of scope by §1; named as follow-on work in §14 |
| Sidecars grow the docpack | sidecars only, manifest untouched; loaded on demand by the one consumer, exactly as `tables/<id>.bbox.json` is |
| Bump to docpack v2 forces re-ingest | `DOCPACK_VERSION` exists for this; other targets keep reading v1; error names the fix |
| Three docx targets to maintain | recorded deviation in §3, with an explicit revisit condition |

## 14. Decomposition

Too large for one implementation plan. Ordered by dependency, and by value
delivered per unit of risk:

1. **Geometry capture** (§5–§8) — the docpack v2 sidecars and the ingest
   work behind them. Additive, no converter yet, and independently useful:
   `html` and both `codegen` targets can consume rulings too.
2. **`docx-layout` paragraphs** (§9, §11) — flow emission with inferred
   alignment, spacing and indent. Delivers a visible improvement on
   prose-shaped documents on its own.
3. **`docx-layout` tables and borders** (§10) — the part that beats the
   reference conversion, and the part the transcript class depends on.
4. **Image placement** (§7 consumer side) — smallest piece, recovers the
   logo.

Deferred to a second spec, as agreed during design: stream tables,
multi-column reading order, list detection, header/footer promotion. Those
are heuristic inference; items 1–4 above are deterministic transport of
geometry the PDF already contains. The two carry different risk profiles
and should not share a plan.

Font embedding is a third, self-contained piece, and the only route to
closing the metric gap left by substitution.
