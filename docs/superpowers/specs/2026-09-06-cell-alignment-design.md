# Design: per-cell text alignment for `docx-layout`

Status: proposed
Date: 2026-09-06

## 1. Purpose

Teach `--to docx-layout` to place a table cell's text where the source
places it — centred, left, right, and top/middle/bottom — instead of
dropping every cell's text at the top left of its box.

### The gap this closes

`docx-layout` now reproduces the reference transcript's rulings, fonts,
column widths, logo, letterhead rule and merged cells. Every cell's text
still lands top-left. The user, comparing against the source in Word,
reported it three times over:

- *"alignnya header masih kiri semua, padahal harusnya center kalau dari
  pdf"*
- *"vertical align nya masih gak kebaca, dan masih top"*
- *"alignnya body masih kiri semua, padahal harusnya center kalau dari
  pdf kecuali mata kuliah"*

### The data says the same thing, and says it cleanly

Measured on `file_input/tes.pdf`'s 34×12 table by comparing each cell's
character extent against its own lattice rectangle:

| region | horizontal | left margin vs right |
|---|---|---|
| every header cell | **centre** | equal to within 0.1 pt |
| body, every column but one | **centre** | equal to within 0.1 pt |
| body, `Mata Kuliah` | **left** | 2.8 pt against 103.0 pt |

So the user's "centre except Mata Kuliah" is not a preference. It is
what the document contains, and the separation between the two cases is
0.1 pt against 100 pt — three orders of magnitude of headroom.

Vertical is not that clean, and §6 treats it separately.

### The data is not in the docpack

Unlike merged cells, this cannot be derived from what the docpack
already stores. `table_cells` holds each cell's `bbox` and `font` and
nothing about where the glyphs sit inside it, and a table block carries
zero `lines.json` records because ingest excludes table words from block
building. The converter cannot reopen the PDF — that is the docpack
invariant. So ingest must capture it.

A reviewer on the previous branch reached the same conclusion from the
other direction, and the note is still in the code: the idea needs a
text bbox narrower than the cell to compare against the cell's own
edges, while `record["bbox"]` **is** the cell's lattice rectangle. This
spec supplies the missing box.

### Success criteria

1. On the reference document, 301 of the 361 cell records emit centred
   text, 59 left and 1 right. The 59 are the two `Mata Kuliah` columns
   (31 and 26 rows of course names) plus the two summary labels
   `Jumlah SKS` and `Indeks Prestasi Kumulatif (IPK)`, which genuinely
   sit left inside their wide merged spans. The 1 is `516.5`. Stated as
   counts rather than as "every header cell is centred", because that
   shorter phrasing is false — and was, in the first draft of this spec.
2. Each cell record carries a `w:vAlign` that matches where its text
   sits. This is false of the 38 of 399 `tc` elements that carry no
   record at all — 32 `vMerge` continuations and 6 uncovered grid
   positions — which is correct: there is nothing there to align.
3. `docx`, `docx-exact`, `html`, `json`, `pdf-searchable` and both
   `codegen` targets are unchanged, and their tests stay green with no
   edits.
4. A cell whose alignment cannot be established renders as it does today
   — left and top — rather than guessed at.

### Non-goals

- **Column widths** (the user's 4a, 4b). The widths this converter emits
  already sum to **555.7 pt** — 11114 whole twips, which is what OOXML
  stores — against a source table width of 555.59 pt measured from the
  ruling positions. The 0.11 pt difference is twip quantisation, the same
  effect that made an earlier branch's page-size assertion mathematically
  unsatisfiable with `==`. So the widths are already as right as the
  format permits, the complaint's root cause is not established, and it
  does not belong in a spec that is otherwise settled. Separate
  investigation.

  **A measurement trap, recorded because it has now cost two round
  trips.** Rounding each column to one decimal and then summing gives
  555.6; summing the raw twips and converting once gives 555.7. Neither
  is a defect and both are the same grid. Any acceptance figure for this
  quantity must say which order it used, and the raw-twip sum is the one
  to state, because it is what the file actually contains.
- **Two-column key/value inference** (the user's 3, 6, 7, 8) — the
  biodata colons, `JUDUL SKRIPSI` and `PREDIKAT`. Separate spec.
- **Splitting `JUDUL SKRIPSI` / `PREDIKAT` into their own tables** (5).
- **Paragraph-level alignment**, which `infer_alignment` already does
  for blocks and which this spec does not touch.

## 2. What this does not disturb

- Only ingest's per-cell capture and `docx-layout` change. No other
  target reads the new field.
- No new dependency. The AGPL prohibition in `AGENTS.md` holds:
  PyMuPDF and Ghostscript are never used.
- `column_widths`, `row_heights`, `cell_spans` and the merge machinery
  are untouched. Alignment describes where text sits inside a cell; it
  says nothing about which cells exist or how wide they are.
- `infer_alignment` itself is untouched. §5 explains why the cell rule is
  a separate function rather than a widened version of it.

## 3. What ingest stores

Each record in the `table_cells` sidecar gains one key:

```
{"bbox": [x0, top, x1, bottom],
 "font": {...},
 "lines": [[x0, top, x1, bottom], ...]}
```

`lines` is the bounding box of each line of text inside that cell, in
reading order. An empty cell gets `[]`.

No consumer distinguishes this decomposition today: both `cell_alignment`
and `cell_vertical` (§5) reduce `lines` with `min`/`max` across every
line, which is exactly the union box — `lines = [a, b]` and `lines =
[union(a, b)]` emit byte-identical output. The band constant below, the
reading-order sort and the first-member anchor therefore affect no
current output. The per-line sidecar is stored anyway because it is the
right shape for a future consumer (a right-aligned last line, a hanging
indent, per-line runs), not because today's alignment rule needs it.

Three decisions inside that:

**Derived from characters, not words.** Using words would reproduce the
bug fixed in `f58f2bd`: pdfplumber merges two adjacent cell texts into
one word wherever the source draws them with no gap, and the reference
transcript's `Huruf`/`Angka` header pair arrives as a single
`HurufAngka` whose centre lands 0.32 pt inside the wrong cell. A cell
that loses its word would then report no text extent at all and fall
back to left — silently, and precisely on the cells the user is looking
at. Characters are also what `extract_table` assigns to cells, so text,
font and extent all end up on one basis.

**Whitespace characters are excluded.** A trailing space inside a cell
would push the measured right edge outward and turn a centred cell into
a left-aligned one. This is the single most likely way for the feature
to fail quietly, so it is stated here rather than left to the
implementation.

**Lines are grouped by vertical band.** Two characters belong to the
same line when their vertical centres differ by less than **half the
cell's font size** — 4.5 pt in this table's 9 pt header and 3.5 pt in
its 7 pt body. Measured against real geometry, the margin is wide in
both: within-line centre spread is 0.000, and the smallest gap between
two genuine lines is 2.43× the band. The band scales
with the font rather than being a fixed number of points, because a 9 pt
table and a 14 pt one do not share a line pitch. Where a cell has no
measurable font size, its whole character set is one line: a single
union box is the conservative answer, and §8 records why it stays
correct for the alignment question being asked.

`DOCPACK_VERSION` goes 2 → 3.

## 4. Version handling

A v2 docpack has no `lines` and cannot get one without re-ingesting —
ingest is the only stage that ever opens the source PDF. `docx-layout`
therefore raises a repairable `BAD_INPUT` naming re-ingestion, exactly
as it already does for a v1 docpack.

This is the user's explicit choice, made against the alternative of
rendering v2 silently without alignment. The reasoning: a document that
is quietly less correct than it could be is the failure mode this whole
project keeps hitting, and an error that names its own repair costs one
command.

## 5. Detection

```
cell_alignment(lines, bbox, tol) -> "left" | "center" | "right"
cell_vertical(lines, bbox, font_size) -> "top" | "center" | "bottom"
```

Both are pure functions over one cell's `lines` and its `bbox`, unit
tested with no `python-docx` involved, as the rest of this module's pure
layer is.

Horizontal: take the union of the line boxes, measure the left margin
(`text_x0 - cell_x0`) and the right margin (`cell_x1 - text_x1`). Equal
within `tol` → centre. Otherwise the smaller margin names the side.

### Why this is not `infer_alignment` widened

`infer_alignment` deliberately refuses to call a single line
right-aligned, and returns "left" when it has no column. That is correct
for a block: the column is the page's text column, and a short line
sitting anywhere in it is genuinely ambiguous.

A cell is the opposite situation. Its box is tight around its content by
construction, so both margins are small, measured, and meaningful — a
single line is enough to tell centre from left from right. Widening
`infer_alignment` to accept this would mean giving it a flag that
reverses one of its stated rules, and its docstring's reasoning would
then be true only half the time. A separate function with its own
reasoning is the honest shape.

The reference document settles that this is not a hypothetical. Its
`516.5` summary cell holds a single line with margins of 40.8 pt left
against 2.8 pt right — unambiguously right-aligned, and the one cell in
the whole table that reads right. `infer_alignment`'s rule would return
"left" for it, correctly by its own lights and wrongly for this cell.

### Empty and unmeasurable cells

`lines == []` yields "left" and "top" — the same rendering as today. A
cell with no glyphs has no alignment to recover, and inventing one would
be a guess.

## 6. Tolerances, and why vertical is the harder half

Horizontal takes a fixed **1.0 pt**. The measurement justifies it
directly: centred cells on the reference table show margins equal to
within 0.1 pt, and the one left-aligned column shows 2.8 against 103.0.
No plausible tolerance in that gap behaves differently.

Vertical cannot use the same number, but **not** for the reason first
written here. The original argument was that a cell's extent runs from
its tallest ascender to its deepest descender, so two cells holding `A`
and `g` would report different margins for text sitting identically.
That is false, and measurement settled it: pdfplumber derives a
character's `top` and `bottom` from font metrics rather than from the
glyph's own ink, so every character on one line reports the same pair.
The measured spread of within-line centres on the reference table is
exactly 0.000.

The real reason is twofold, and both halves are measured.

A lattice cell's box comes from the ruling positions, which do not
centre the text exactly. The `Nilai` header reads 2.45 pt above against
1.31 pt below — a 1.14 pt asymmetry on text that is plainly centred, and
a 1.0 pt tolerance would call it bottom-aligned.

And the tolerance must scale with the font because **this one table
contains two font sizes**: a 9 pt header over a 7 pt body, 14 cells
against 347. A fixed number of points is a different fraction of the
line in each band, so it would be tuned for one and wrong for the other.
A quarter of the font size is 2.25 pt in the header and 1.75 pt in the
body, which is the same judgment applied twice rather than one
compromise applied everywhere.

Vertical tolerance is therefore **a quarter of the cell's font size**,
not a fixed number of points. Where the font size is unknown, the cell
falls back to "top" rather than to some default number of points — an
unmeasurable cell is not an argument for guessing. A font size of zero
counts as unknown, not as a measurable zero.

The ambiguous answer is **"top"**, not the nearer edge. Getting vertical
alignment wrong is more visible than leaving it alone, because a
mis-set `w:vAlign` moves one cell's text against its neighbours in the
same row, and top is both today's behaviour and the commonest truth.

**Most vertical "center" verdicts are forced, not measured.** Since
`above + below = cell_height − text_height`, a row whose height exceeds
its text by less than the tolerance cannot produce any answer but
"center" — there is no other value the arithmetic can reach. On the
reference document this covers 315 of the 341 centre verdicts; the
informative vertical verdicts number 46 (26 measured centres + 20 tops).
This is correct behaviour — an 8.5 pt row holding 7 pt text genuinely
has no distinguishable vertical position, and "center" is the right
thing to write — but the raw count of 341-against-20 overstates how much
of it was actually measured, and a later reader reasoning about the
vertical rule should know that.

## 7. Emission

- Horizontal becomes the cell paragraph's alignment, through
  python-docx's own `paragraph.alignment`, never hand-built `w:jc`.
- Vertical becomes `w:vAlign` inside the cell's `tcPr`. python-docx
  exposes this as `cell.vertical_alignment`, so it is set through the
  library rather than by building the element — the same discipline
  `cell.merge()` earned in the merged-cells spec, and for the same
  reason: this project has shipped OOXML children out of their
  schema-mandated order twice.
- A merged cell takes the alignment of the record that owns it. Its
  `bbox` is already the union of what it covers, so the margins compare
  against the right box with no special case.

## 8. Risks and accepted limitations

| Risk | Mitigation |
|---|---|
| A trailing space turns a centred cell left | Whitespace characters are excluded from the extent, stated in §3 as a requirement rather than left to implementation |
| Vertical alignment is noisier than horizontal | Font-size-relative tolerance, and "top" as the ambiguous default (§6) |
| A wrapped multi-line cell reads as centred because its union box is wide | The union of several left-aligned lines has a small left margin and a large right one, so it still reads left. A wrapped cell whose longest line fills the box reads centre either way, and at that width the distinction is invisible |
| The docpack grows | `lines` is a handful of numbers per non-empty cell, in a sidecar that is already per-table and never loaded by the manifest path |
| A v3 docpack read by an older dockit | Out of scope, and the same for every version bump this project has made |

## 9. Verification

The pure functions are unit tested on hand-built cells with no
`python-docx`. Three cases carry the design:

1. A cell whose margins agree returns centre; one whose left margin is
   much smaller returns left.
2. A **single-line** cell returns right when its right margin is the
   smaller — the case `infer_alignment` deliberately refuses, and the
   reason this is a separate function.
3. A cell with a trailing space returns the same answer as the same cell
   without one.

At the emission level, the reference document must match §1 criterion
1's counts — 301 of 361 cell records centred, 59 left, 1 right — and the
span counts, border counts, column widths, image and margins unchanged
from today.

Automated visual regression remains a non-goal, for the reason the
parent design gives: rendering a `.docx` needs Word or LibreOffice, and
neither is a dependency.

## 10. What this leaves for later

In the order their value suggests:

1. **Column widths** (4a, 4b) — root cause not yet established.
2. **Two-column key/value inference** (3, 6, 7, 8).
3. **Splitting a side-by-side table into two** — deferred since the
   parent design; spans reduced its urgency, alignment reduces it
   further, neither removes it.
4. **The latent `cells`/`rows` gap** parked by the merged-cells final
   review: both safety guards reason over `cells` while the text lives
   in the parallel `rows` structure neither inspects. Unreachable
   through pdfplumber today; it belongs to whichever spec next changes
   how cell content is carried.
