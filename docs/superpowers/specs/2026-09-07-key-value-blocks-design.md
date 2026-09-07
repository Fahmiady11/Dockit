# Key/value blocks in docx-layout

Date: 2026-09-07. Target: `--to docx-layout`.

Closes items 3, 5, 6, 7 and 8 of the user's hands-on Word feedback.

## 1. The problem, and how we will know it is fixed

Three regions of the reference transcript are `label : value` layouts in the
source and arrive in Word as flowed paragraphs: the seven-row biodata block,
`JUDUL SKRIPSI`, and `PREDIKAT`. Four separate complaints follow from that one
cause:

- **3** — biodata is not a table, and its colons do not line up.
- **6** — a long thesis title is placed *below* its label instead of beside it.
- **7** — `PREDIKAT`'s label, colon and value have no space between them.
- **8** — the `JUDUL SKRIPSI` and `PREDIKAT` colons are not vertically aligned.

**5** is a fifth complaint about the same three regions: the boxes the source
draws around `JUDUL SKRIPSI` and `PREDIKAT` come out as paragraph borders,
which cannot take the widths the source uses.

### Success criteria

Stated as measurements against `file_input/tes.pdf`, not as prose, because the
predecessor branch shipped a criterion whose short phrasing was unsatisfiable by
its own correct code:

1. The seven biodata lines emit as **one table, seven rows, three columns**, and
   the emitted colon column has a single x for all seven rows.
2. `JUDUL SKRIPSI` and `PREDIKAT` emit as **two tables**, each three columns,
   sharing **one** colon-column x between them.
3. The `JUDUL SKRIPSI` title occupies its own value cell, so its second line
   begins at the value column's left edge and not at the label margin.
4. The `JUDUL SKRIPSI` table is **555.59 pt** wide with a full border; the
   `PREDIKAT` table is **208.99 pt** wide with a full border; the biodata table
   carries no border.
5. No `<w:pBdr>` remains on any paragraph of these three regions.
6. The MK table, the letterhead, the letterhead rule and the signature block are
   byte-identical to their current emission.

## 2. What the source actually contains

Every number below was measured from `file_input/tes.pdf` with pdfplumber, and
each is quoted here so a later reader need not re-measure to check a decision.

### 2a. Biodata — seven rows, exactly regular

| row | label x0 | label x1 | colon x0 | value x0 |
|---|---|---|---|---|
| Diberikan Kepada | 53.86 | 139.10 | 205.62 | 212.60 |
| Tempat/Tanggal Lahir | 53.86 | 160.35 | 205.62 | 212.60 |
| NIM | 53.86 | 77.36 | 205.62 | 212.60 |
| Program Pendidikan | 53.86 | 149.22 | 205.62 | 212.60 |
| Program Studi | 53.86 | 121.11 | 205.62 | 212.60 |
| Fakultas | 53.86 | 92.50 | 205.62 | 212.60 |
| Tanggal Yudisium | 53.86 | 138.36 | 205.62 | 212.60 |

The colon x is **identical to the stored precision on all seven rows**, as is
the label start and the value start. This is not an approximate column; the
source draws three real columns. Colon x1 is 208.25, so the colon glyph is
2.63 pt wide.

### 2b. JUDUL SKRIPSI and PREDIKAT

| | label x0 | label x1 | colon x0 | colon x1 | value x0 |
|---|---|---|---|---|---|
| JUDUL SKRIPSI | 34.02 | 107.65 | 112.74 | 115.34 | 126.80 |
| PREDIKAT | 34.02 | 86.21 | 114.92 | 117.52 | 128.98 |

The labels share a margin exactly. The colon and the value are each offset by
**2.18 pt** — the same offset on both, so it is a consistent shift of the whole
right-hand side, not measurement noise. At 10 pt that is roughly a quarter of a
character; to a reader they are aligned, which is why the feedback describes
them as aligned.

The title wraps, and its second line begins at **x0 = 126.80** — the value
column, not the label margin. The source already treats this as a two-column
layout with the continuation hanging in the value column. Item 6 is therefore
not a new behaviour to invent but an existing one to stop destroying.

### 2c. The two boxes

Ingest already captures both, in `pages/0001.graphics.json` under `boxes`:

| box | bbox | width |
|---|---|---|
| JUDUL SKRIPSI | `[31.18, 649.14, 586.77, 685.99]` | **555.59** |
| PREDIKAT | `[31.18, 697.33, 240.17, 711.50]` | **208.99** |

555.59 pt is the same width as the MK table measured from its ruling positions,
which is what the feedback means by "bordernya full seperti punya mk". The
information for item 5 has been in the docpack all along; only the emission is
wrong.

## 3. Why the capture must be word-level

Two cheaper captures were considered and both are refuted by measurement. They
are recorded here because each looks obviously sufficient until measured.

### 3a. Rejected: the run bbox

`_runs_of_line` in `src/dockit/ingest/textlayer.py` already computes a bbox per
run and discards it after using it for colour. Storing it looks like a one-line
change. It does not work, because runs break on `(fontname, size)` and in two of
the three regions the label and the value share a font:

| block | runs |
|---|---|
| biodata, all 7 lines | **one** run each — `'Diberikan Kepada : ADELIA WULANDARI'`, Garamond 12.0 |
| JUDUL SKRIPSI | two — `'JUDUL SKRIPSI :'` Garamond-Bold 10.0, then the title Garamond 10.0 |
| PREDIKAT | **one** run — `'PREDIKAT : SANGAT MEMUASKAN'`, Garamond-Bold 10.0 |

Only `JUDUL SKRIPSI` splits at the colon, and only by the accident that its
label is bold and its title is not. A run bbox tells us nothing about the colon
in the other two.

### 3b. Rejected: splitting runs on a large intra-line gap

Measured inter-word gaps:

```
y=231.5  Diberikan [3.0] Kepada [66.5] : [4.4] ADELIA [3.0] WULANDARI
y=259.8  NIM [128.3] : [4.4] 202531116
y=302.3  Fakultas [113.1] : [4.4] Sains [3.0] dan [3.0] Teknologi
y=650.4  JUDUL [2.5] SKRIPSI [5.1] :
y=700.0  PREDIKAT [28.7] : [11.5] SANGAT [2.5] MEMUASKAN
```

No single threshold segments the three regions the same way. Biodata's
label-to-colon gaps are 45.3–128.3 against a 3.0 word gap, but its colon-to-value
gap is only 4.4 — so a threshold that splits the label off leaves `: value`
joined, giving two segments. `PREDIKAT`'s gaps are 28.7 and 11.5 against a 2.5
word gap, giving three segments. `JUDUL SKRIPSI`'s label-to-colon gap is 5.1
against a 2.5 word gap — barely separable, and on the wrong side of any
threshold chosen to keep biodata's 4.4 joined.

A capture that yields two segments here, three there, and an ambiguous result in
the third place pushes that inconsistency into the converter as special cases.
Rejected on that ground, not on cost.

### 3c. Chosen: word x-extents per run

Each run gains `words`: a list of `[x0, x1]` pairs, one per whitespace-separated
token of that run's `text`, in reading order. Positional alignment is what makes
it safe to omit the text, and the alignment is verified rather than assumed:
**no word on the reference page contains a space** (pdfplumber's `extract_words`
does not emit spaces with `keep_blank_chars` off), and
`" ".join(texts).split(" ")` round-trips to the same token count. `_runs_of_line`
already joins with exactly `" "`.

Cost on the reference page: 589 words, **10,322 bytes** of x-pairs, taking
`pages/0001.lines.json` from 4.9 KB to roughly 15 KB. Storing the text again
would have cost 22,329 bytes for no gain, since the text is already in the run.

Ingest stores geometry and infers nothing. It does not look for a colon, does
not label anything a key or a value, and does not know these regions differ from
any other paragraph. All inference lives in the converter, which is the
separation the project already holds.

## 4. Docpack version

`DOCPACK_VERSION` goes **3 → 4**. `words` is purely additive.

A v3 docpack is **rejected with `BAD_INPUT` and a message asking for re-ingest**,
matching the ruling made for v2 on the predecessor branch. Graceful degradation
is not offered: a v3 pack cannot express a colon column, so a converter that
tolerated it would silently emit the very output this spec exists to replace.

As with `lines` in v3, a v4 docpack does not guarantee *populated* `words` — an
OCR'd page has no word geometry — and `require_version`'s docstring must say so.

## 5. Recognising a key/value group

In the converter. A **key/value line** is a text line whose word list contains a
token equal to `":"`. Only the **first** such token per line is considered.

A **colon column** is a cluster of key/value lines whose colon `x0` values agree
within `KV_COLON_TOL`, holding **at least two lines**. A single `label : value`
line is not a column and is left as flowed text — one line cannot establish that
the layout is columnar.

A block becomes a key/value block when **every** one of its text lines is either
a key/value line belonging to the same colon column, or a continuation line
(a line with no colon, whose x0 sits at or right of the column's value x). A
block with a mix of columnar and non-columnar lines is left alone; partial
conversion would be worse than none.

### `KV_COLON_TOL = 3.0` pt

The constant is bounded from **both** sides, and the two bounds are nothing like
equally comfortable. Stating only the generous one, as an earlier draft of this
section did, misrepresents how much room the constant actually has.

**Floor — the false-split bound: 2.18 pt.** The tolerance must swallow the
measured 2.18 pt between `JUDUL SKRIPSI`'s colon and `PREDIKAT`'s, because
merging those two into one column is the whole of item 8. At 3.0 pt the margin
above that floor is **0.82 pt**, and crossing it does not degrade gracefully:
each block's colon then forms a cluster of one, `colon_columns` drops clusters
of one by design, and **both boxed regions stop being recognised entirely** --
reverting to flowed paragraphs with paragraph borders, which is the behaviour
this whole spec exists to replace. The failure is silent; nothing warns.

**Ceiling — the false-merge bound: 92.88 pt.** The next colon column on the page
is biodata's at 205.62, and 205.62 - 112.74 = 92.88, roughly 31x the tolerance.
Note this figure is **anchor-relative**, measured from the cluster's first
member, which is the quantity that governs membership: `colon_columns` tests
every candidate against the cluster's first member rather than its previous one,
precisely so a run of small steps cannot drift a cluster wide. The
nearest-*neighbour* distance is smaller -- 205.62 - 114.92 = 90.70 -- and is the
right figure for a different question (how close two adjacent colons are), but
it is not the one this constant is checked against.

So the honest summary is 0.82 pt of headroom below and ~90 pt above. The
constant sits close to its floor and nowhere near its ceiling, and any future
change to it should be reasoned about from the floor.

Biodata's seven colons are exactly equal, so the tolerance is inert there and
only ever decides the skripsi/predikat pair.

### The emitted colon x is the cluster **median**

For biodata the median is 205.62 and every row is displaced by 0. For the
skripsi/predikat pair the median is 113.83, displacing each by 1.09 pt. Choosing
either endpoint instead would leave one of them exactly where the source draws
it and displace the other by the full 2.18. The median is chosen because it
minimises the largest displacement from the source, which is the property that
matters when the goal is to look like the source.

## 6. What is emitted

A **three-column table** per key/value block: `label | : | value`. Two columns
with the colon glued to the label would satisfy item 3 but not item 7, which
names three things and asks for space between them, nor item 8, which is a
statement about where the colon sits. Giving the colon its own column makes both
fall out of the geometry instead of being computed.

Column boundaries come from the measured source, not from proportions. They are
measured from the **table's left edge**, which is the box's x0 for a boxed block
and the block's own x0 otherwise — not from where the label text starts:

| | table left | label column | colon column | value column | width |
|---|---|---|---|---|---|
| biodata | 53.86 | 53.86 → 205.62 | 205.62 → 212.60 | 212.60 → 356.35 | 302.49 |
| JUDUL SKRIPSI | 31.18 | 31.18 → 113.83 | 113.83 → 126.80 | 126.80 → 586.77 | 555.59 |
| PREDIKAT | 31.18 | 31.18 → 113.83 | 113.83 → 128.98 | 128.98 → 240.17 | 208.99 |

(Correction: this row's right edge and width previously read 356.40 / 302.54
— an over-round. The block's own measured right edge is 356.348, which rounds
to 356.35 at two decimal places, giving a width of 356.348 − 53.86 = 302.488
≈ 302.49, not 302.54. Caught by the final review's independent pdfplumber
re-measurement.)

Measured on the actual emission, these widths come out 302.50, 555.55 and
209.00 — +0.01, −0.04 and +0.01 pt off the table above. Not a regression: a
`w:gridCol`'s `w:w` is an integer number of twips (1 twip = 0.05 pt), the
smallest unit a `tblGrid` column can express, and `_set_grid_widths` converts
each column's float point width to a twip independently (`col.w = Pt(width)`,
rounded on the way to XML). Three columns each independently rounded to the
nearest twip can drift up to ±0.5 twip (±0.025 pt) apiece from the continuous
value this table lists to two decimal places — which is itself a pdfplumber
measurement already rounded for display — so a table total differing from the
sum of its own listed boundaries by a twip or two is the arithmetic of
rounding three numbers separately, not a defect. Two implementers on the
predecessor branch each reported this exact class of 0.1 pt discrepancy as a
regression; it was not one either time.

The two boxed tables therefore begin at 31.18 while their label text begins at
34.02. That 2.84 pt inset is carried by the label paragraph's left indent, via
the `infer_indent` path the converter already uses, **not** by cell margins —
`_zero_cell_margins` has zeroed those, and re-introducing a margin for this
would also widen the colon column. Biodata needs no inset: its block x0 and its
label x0 are the same 53.86.

Biodata has no box, so its right edge has no source authority; 356.35 is its
block's own right edge (measured 356.348), which is the extent of its longest
value. The colon
column's x is what items 3 and 8 are about, and that is measured; the table's
outer width here is a presentation choice and is recorded as such.

The colon column runs from the colon's x to the value's x rather than being the
2.6 pt glyph width, so the space the source leaves after the colon is carried by
the column rather than by padding. The two colon columns are different widths
(12.97 and 15.15) because their values start at different x; what item 8 requires
is that they **begin** at the same x, and both begin at 113.83.

A 2.6 pt column would in any case be blown out by Word's default `tblCellMar` of
108 twips per side. It is not, because `_zero_cell_margins` already zeroes
`tblCellMar` on every table this converter emits, under the `CT_TblPrBase`
schema-order constraint its docstring documents. No new machinery is needed for
the narrow column; the existing helper covers it.

`table.autofit = False` and an explicit `tblGrid` are likewise already the
converter's pattern, and the grid must win over content, since a long thesis
title would otherwise widen its column and break the shared colon x.

Item 6 then needs no rule of its own. The title sits in one cell and Word wraps
it inside that cell, so continuation lines begin at the value column's left
edge — 126.80, which is where the source puts them.

Cell text keeps its font and colour. Alignment does not go through the
predecessor branch's per-cell inference at all: `cell_alignment` and
`cell_vertical` run inside `_emit_table`, driven by `pack.table_cells(table_id)`
— per-cell geometry records that exist only for a detected table. A key/value
block has no `table_id` and no cell records, so `_emit_kv_table` never calls
either function and writes no `w:jc` and no `w:vAlign` on any of its three
cells. They inherit Word's own default — left, top — the same values the
predecessor branch's inference would have written for these three regions,
since all three are left-set in the source, but reached by omission, not by
computation.

The real limitation this papers over: a right-aligned value inside a
key/value block would render left, wrongly, because nothing measures it. Not
reachable on `file_input/tes.pdf` — biodata, `JUDUL SKRIPSI`, and `PREDIKAT`
are all left-set — so it is recorded here rather than fixed; engineering for
a case this document cannot exercise would be speculative.

## 7. Borders (item 5)

For a block that sits inside a captured box, the box becomes the **table's own
border** at the box's measured width, and the paragraph-border path is not taken:

- `JUDUL SKRIPSI` — table width 555.59 pt, full border.
- `PREDIKAT` — table width 208.99 pt, full border.
- biodata — no box in the source, so no border.

This is what makes item 5 a consequence of the same change rather than a second
pass: a paragraph border spans the text column, so it can express neither
208.99 nor 555.59, while a table border is exactly as wide as its grid.

The box must also be marked consumed, the way `table_consumed_box_indices`
already marks boxes that a table's cell borders satisfy — otherwise convert
warns that a box "matched no block and was not drawn" for a box that was drawn.
The converter today emits exactly that class of false warning for the letterhead
rule's second stroke; this spec must not add a second instance of it.

## 8. Non-goals

- **Item 4a / 4a1** (MK column widths, and the right half not matching the left)
  are not in scope. The root cause is not established.
- **Item 10** (signature should stay on page 1) is not in scope.
- No change to the MK table, the letterhead, the letterhead rule, or the
  signature block. Success criterion 6 pins this.
- No new dependency. python-docx and pdfplumber only. **No AGPL dependencies:
  PyMuPDF and Ghostscript are never used.**
- Ingest gains no semantic inference. It records where words sit.
- The docpack invariant holds: the source PDF is opened only in ingest, and every
  later stage reads a docpack and nothing else.
- No other convert target may change. `docx`, `docx-exact`, `html`, `json`,
  `pdf-searchable` and both codegen targets read text through paths that do not
  enumerate run keys, so `words` is additive to them; this must be verified, not
  assumed.

## 9. Risks

**The colon test is textual inside a geometric pipeline.** Matching `":"` is a
semantic hook, and it is the one place this design departs from measuring. A
document whose *values* contain colons — a time, a ratio, a scripture reference —
could produce a spurious column. Three things bound it: only the first colon
token per line is considered, a column needs at least two lines, and every line
of the block must belong to the same column. A test must cover a value that
itself contains a colon.

**A value that is a bare colon, or a label that is empty.** `NIM : 202531116`
has a one-token label; nothing requires a label to have more than one token, but
a line whose first token *is* the colon has no label at all. Such a line should
not join a column. A test must cover it.

**The 2.18 pt offset is a sample of one document, and it is the tight bound.**
The tolerance has 0.82 pt of headroom below it and ~90 pt above (§5), so the
risk is lopsided. Two ways it can go wrong on an unseen document, in order of
likelihood:

- A document whose two key/value regions are offset by **more** than 3 pt gets
  neither recognised — each colon becomes a cluster of one, and clusters of one
  are dropped. Both regions silently revert to flowed paragraphs. This is the
  near miss, 0.82 pt away.
- A document with two genuinely different colon columns **within** 3 pt of each
  other merges them, emitting one shared colon x where the source draws two.
  This needs a coincidence ~90 pt away from anything measured here.

Recorded rather than mitigated: no second document has been measured, and
choosing a different constant from a sample of one would be substituting one
arbitrary number for another. What a second document should trigger is a
re-measurement of the floor, not a nudge to the tolerance.

**Word geometry is absent on OCR'd pages.** `words` will be empty there, so no
key/value block is ever recognised on a scan, and such a page emits exactly what
it emits today. Correct, but it means this feature is silently unavailable for
scans, and the docstring must say so rather than leaving a reader to discover it.

## 10. Verification

On `file_input/tes.pdf`, after ingest and `--to docx-layout`:

- Three tables added: 7×3, 1×3, 1×3. The MK table's own `tc` count is unchanged.
- The biodata table's colon column has one x across all seven rows.
- The `JUDUL SKRIPSI` and `PREDIKAT` tables report the same colon-column x as
  each other.
- `tblGrid` sums: 555.59 pt for `JUDUL SKRIPSI`, 208.99 pt for `PREDIKAT`, each
  compared as **raw twips summed once**, not as per-column values rounded and
  then added. The predecessor branch had two implementers independently report a
  0.1 pt discrepancy that was purely this order-of-operations artifact.
- **Twips and EMU are both "correct" here, for different things — name which
  one an acceptance figure read.** The `w:w` attribute in the XML genuinely
  is twips (`ST_TwipsMeasure`'s wire format). But python-docx's own `.w`
  property on a `CT_TblGridCol` returns a `Length`, and every `Length`
  subclass — `Emu`, `Pt`, `Twips` included — is an `int` counted in **EMU**;
  `Twips` is a *constructor* that converts twips to EMU on the way in, not a
  unit `Length` is stored in. So `int(gridCol.w)` is EMU (12700 per point),
  not twips, and dividing it by 20 misreads it by a factor of 635. Read the
  XML attribute directly (`gridCol.get(qn("w:w"))`) for twips (`/ 20` for
  points); read python-docx's `.w` for EMU (`/ 12700` for points). The
  plan's acceptance instructions and one of its own tests made exactly this
  mistake — computing `int(c.w)`, naming the result `twips`, and dividing it
  by 20, which reads a table's own width as 635× too large. This is the same
  family of error as the twips-summed-once note above, and both belong to
  the same run of independent false regression reports on the predecessor
  branch: implementers who trusted the plan's own unit label over the
  numbers they measured.
- `<w:pBdr>` count in the document drops **3 → 1**, not to 0. The survivor is
  the letterhead's own double rule on the `Jl. Pemuda…` address line —
  `<w:bottom w:val="double" .../>` — which is the fix for the user's feedback
  item 9, shipped two branches ago and confirmed by them as working; it is
  not one of the three regions this spec touches and must not be removed by
  an implementation of it. A measured count of **0** does not mean this spec
  is more thoroughly done than expected — it means the letterhead rule has
  been destroyed, and that is a regression to fix, not a result to report.
  (Success criterion 5, in §1, is the one worded correctly: "No `<w:pBdr>`
  remains on any paragraph of **these three regions**" — scoped, not a
  document-wide count. This bullet is the one that must agree with it.)
- Every `pPr`, `tcPr` and `tblPr` checked against its `CT_*` schema sequence:
  0 ordering violations. This project has shipped out-of-order OOXML children
  twice.
- convert emits no new "matched no block" warning.
- The suite's accepted baseline is 582 passed, 1 skipped, and one environmental
  failure (`test_ingest_ocr.py::test_unavailable_language_is_reported_clearly`).

Read the emitted XML by walking `<w:tbl>` → `<w:tr>` → `<w:tc>` in document
order. Do not assert by searching the whole document for a value: the
predecessor branch found seven tests that asserted nothing, the most instructive
being a `'w:val="center"' in xml` check satisfied by a `<w:vAlign>` while never
testing horizontal centring at all. **Assert on the element, not the value.**
