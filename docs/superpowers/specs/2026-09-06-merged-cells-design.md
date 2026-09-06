# Design: merged cells for `docx-layout`

Status: proposed
Date: 2026-09-06

## 1. Purpose

Teach `--to docx-layout` to emit a table's **merged cells** — a header spanning
two columns, a summary label spanning several, a wrapped entry spanning two
rows — instead of flattening every cell into its own grid position.

### The gap this closes

`docx-layout` reproduces the reference transcript's rulings, fonts, column
widths and logo, but renders every cell as a 1×1 box. The user, comparing the
output against `pdf2docx` in Word, reported it directly:

- *"harusnya header 'Nilai' itu colspan dari Huruf dan Angka"*
- *"bagian 'jumlah sks' dan 'Indeks Prestasi Kumulatif (IPK)' masih rusak, yang
  harusnya labelnya colspan dari nomor sampai matakuliah"*
- *"kalau ada row mk kiri misal ada yang lebih dari 1 row, yang kanan masih
  berantakan, harusnya … yang kanan 2 mk sejajar dengan 1 mk di kiri"*

Those are the same defect in three shapes: horizontal spans, and vertical ones.

### The data is already there

Measured on `file_input/tes.pdf`'s 34×12 table, from the docpack alone:

**Seven cells span columns**

| row | col | span | text |
|---|---|---|---|
| 0 | 3 | 2 | `Nilai` |
| 0 | 9 | 2 | `Nilai` |
| 31 | 6 | 2 | `Jumlah SKS` |
| 31 | 8 | 2 | `148` |
| 31 | 10 | 2 | `516.5` |
| 32 | 6 | 2 | `Indeks Prestasi Kumulatif (IPK)` |
| 32 | 8 | 4 | `3,49` |

**Thirty-two cells span rows**, in five groups: the eight two-row header cells
(`No`, `Mata Kuliah`, `SKS`, `Nilai x SKS` on both halves, which sit beside the
`Nilai` header that splits into `Huruf`/`Angka` below), and four wrapped
entries — rows 3, 13 and 20 on the right half, row 26 on the left.

Every one of those is exactly what the user asked for, and **none of it needs
an ingest change.** No new dependency, no docpack version bump, no re-ingest.

### Success criteria

1. The reference document's seven column spans and five row-span groups are
   emitted as real `w:gridSpan` and `w:vMerge`.
2. No cell containing text is ever swallowed by another cell's span.
3. `docx`, `docx-exact`, `html`, `json`, `pdf-searchable` and both `codegen`
   targets are unchanged, and their tests stay green with no edits.
4. A table whose span structure cannot be established with confidence renders
   exactly as it does today — no merges, and a warning naming the table.

### Non-goals

- **Per-cell text alignment and vertical alignment** (the user's 4e, 4f, 4g).
  The docpack records a cell's lattice rectangle and its font, and nothing
  about where the text sits inside it — verified: `table_cells` stores only
  `bbox` and `font`, and a table block carries zero `lines.json` records
  because ingest excludes table words from block building. That needs an
  ingest change and is a separate spec.
- **Two-column key/value inference** (the user's 3, 4k, 4l) — making the
  biodata block's colons line up, and giving `JUDUL SKRIPSI` a label column.
  Separate spec.
- **Splitting `JUDUL SKRIPSI` / `PREDIKAT` into their own tables** (4j). They
  are paragraph borders today; the spec they belong to is the one above.
- **Ingest changes of any kind.** This spec is deliberately converter-only.

## 2. What this does not disturb

- **No ingest change, no docpack version bump, no re-ingest.** Everything is
  derived at conversion time from geometry the docpack already stores.
- No new dependency. The AGPL prohibition in `AGENTS.md` holds.
- Only `docx-layout` changes. `docx_exact`'s own `cell.merge()` usage
  (`docx_exact.py:373`) is untouched.
- `_set_grid_widths` is untouched: spans do not change the grid, only which
  cells claim which parts of it.

## 3. Where the derivation lives, and why not in ingest

Spans are derived in the converter, as a pure function over the cell records.

The alternative — computing them during ingest and storing them in the
docpack — would let `html` and both `codegen` targets use them too, which is a
real benefit. It is rejected for now on two grounds. It forces a docpack
version bump and a re-ingest of every existing docpack, for one consumer. And
a span is **derived** from geometry the docpack already holds; this project
consistently separates "sidecars store measurements, consumers infer meaning",
and storing a derivation inverts that.

If a second consumer ever needs spans, moving a pure function into ingest is a
cheap change. The reverse is not.

## 4. Detection

```
cell_spans(cells) -> tuple[list[list[tuple[int, int] | None]], list[str]]
```

Returns a grid parallel to `cells`, holding `(colspan, rowspan)` for each cell
that owns a position and `None` for a position some other cell covers, plus any
warnings.

- **Column boundaries** are the cumulative sum of each column's **minimum**
  cell width. Minimum, not maximum: a merged cell is wider than its column by
  construction, so a maximum picks up the span and inflates the column. This is
  the same derivation `_set_grid_widths` already uses, and it is reused rather
  than computed twice — on the reference table the minima sum to 555.6 pt
  against a true table width of 555.6 pt, while the maxima sum to 881.6.
- **Row boundaries** are the same construction over each row's minimum cell
  height.
- A cell's **colspan** is the number of column intervals its bbox covers, and
  its **rowspan** the number of row intervals. Both are at least 1.

## 5. The safety invariant

This is the part the design rests on, and it is deliberately one-directional.

There are two independent signals for a span. The **geometry** says how far a
cell's bbox reaches. Separately, `pdfplumber` reports `None` for a cell
position that some other cell covers, and ingest stores that `None` verbatim.

The rule:

> **Every position a span covers must be `None`.** A `None` position need not be
> covered by any span.

Violating the first half is dangerous: it means a span would swallow a position
that holds a real cell, silently destroying its content. When that happens,
**emit no merges at all for that table** and warn, naming the table. A table
that is merely un-merged is visibly less tidy; a table that has silently eaten
a row of grades is a wrong document that looks right.

The second half must stay permissive, and the reference document is why. Its
34×12 grid holds **47** `None` positions but only **41** covered ones. The six
that remain are row 33, columns 6-11 — the last row's right half, where the
right-hand table simply ended while the left-hand one still had
`31 FARMASI SOSIAL` to show. Those positions are not covered by anything; there
is no cell there at all.

So `None` carries two meanings — "covered by a span" and "no cell here" — and a
symmetric equality check would fail on every two-column document of this shape,
falling back to no merges and fixing nothing. The subset check distinguishes
them: it catches the destructive case and tolerates the benign one. Verified on
the reference document: the covered set is a strict subset of the `None` set,
with an empty difference in the dangerous direction.

## 6. Emission

Merges are applied with **python-docx's own `cell.merge()`**, never hand-built
`gridSpan`/`vMerge` elements.

Two reasons, and the second is the stronger. `docx_exact.py:373` already uses
`cell.merge()`, so this follows an established house pattern rather than
inventing one. And this project has twice shipped OOXML with children out of
their schema-mandated sequence — `tblCellMar` after `tblLook`, and `bottom`
before `start` inside `tcBorders` — both caught only in review. `cell.merge()`
puts that responsibility in python-docx, which gets it right: it emits
`<w:gridSpan w:val="2"/>` for a horizontal merge and
`<w:vMerge w:val="restart"/>` plus `<w:vMerge/>` for a vertical one. Verified
directly.

In `_emit_table`, after the table is created and `_set_grid_widths` has run:

1. Compute `cell_spans`. If it warns, skip merging entirely for this table.
2. For each cell owning a span greater than 1×1, merge it with the cell at the
   opposite corner of its span.
3. Write text, font and borders to the **merged** cell.
4. Skip positions another cell covers, as the code already skips `None`.

Order matters: **merge before writing borders**, because merging combines
cells and a border written first would be lost.

## 7. Interaction with what exists

- `_set_grid_widths` is unchanged, and its per-column minimum is now shared
  with `cell_spans` rather than duplicated.
- `match_borders` is unchanged. A merged cell's bbox is the union of what it
  covers, so matching against its outer edges is already correct.
- The existing `None` skip in `_emit_table` stays; spans give the same
  positions a second, corroborating reason to be skipped.

## 8. Verification

The pure core — `cell_spans` — is unit-tested on hand-built cell grids with no
`python-docx` involved, the discipline the rest of this module keeps.

Three cases must be pinned, because each is a way the feature goes wrong:

1. A grid with a known colspan and a known rowspan returns exactly those.
2. A grid where a span would cover a position holding a real cell returns **no
   spans and a warning** — the safety invariant, tested from the dangerous side.
3. A grid with a `None` that no span covers still returns its other spans — the
   reference document's row-33 shape, tested so a future tightening of the
   invariant to equality fails loudly instead of silently doing nothing.

At the emission level, the reference document must show `w:gridSpan` seven
times and `w:vMerge w:val="restart"` five groups' worth, with the border
counts, image, margins and column widths unchanged from today.

Automated visual regression remains a non-goal, for the reason the parent
design gives: rendering a `.docx` needs Word or LibreOffice, and neither is a
dependency.

## 9. Risks and accepted limitations

| Risk | Mitigation |
|---|---|
| A merge swallows a real cell | The subset invariant refuses to merge that table at all, and warns |
| The minimum-width derivation is wrong for a table with no unmerged cell in some column | That column has no unspanned instance to measure; the width falls back as it does today, and the parked zero-width-column finding covers it |
| `cell.merge()` behaves unexpectedly on an already-merged cell | Merge each span exactly once, from its owning position; never merge into a position another span covers |
| Row-boundary derivation is noisier than column | Row heights vary by content (8.5-13.5 pt on the reference table) where column widths do not; the minimum-per-row rule handles it, and case 3 above pins the shape |
| The two-half table is really two tables | Out of scope and unchanged. Spans make its rows line up visually, which is what the user asked for; genuinely splitting it stays deferred. Concretely: `x_bounds`/`y_bounds` are cumulative sums of per-column/per-row minima from a single origin, so a gap between two genuinely separate side-by-side tables shifts every boundary right of it, silently suppressing any span detection there -- in the safe direction (fewer merges, no warning), never the unsafe one. Measured on the reference document (itself a side-by-side pair): 0.00 pt of drift on all 12 columns, because its two halves abut exactly (column 5 ends at 308.98, column 6 starts at 308.98) |

## 10. What this leaves for later

In the order their value suggests:

1. **Ingest v3: per-cell text extent.** Unlocks the user's 4e, 4f, 4g and 4d in
   one change — cell text alignment and vertical alignment.
2. **Two-column key/value inference.** The biodata block's colons, and
   `JUDUL SKRIPSI` / `PREDIKAT` as label-and-value (3, 4k, 4l, 4j).
3. **Splitting a side-by-side table into two.** Deferred since the parent
   design; spans reduce its urgency but do not remove it.
