# Design: PHP codegen template mode

Status: approved, not implemented
Date: 2026-09-08
Branch: `dockit-implementation`

## 1. Purpose

Add `dockit codegen --mode template`: a third emit mode producing PHP in the
idiom of the `example_report/fpdf` corpus — millimetre units, a named layout
block, `Cell` chains per visual row, inferred alignment, and optional data
placeholders — so the generated file is a starting point someone edits and
reuses, not a frozen replica.

This is phase 2 of the codegen work. Phase 1
(`docs/superpowers/specs/2026-09-08-codegen-fidelity-design.md`) made
`--mode absolute` faithful. Its non-goals named this mode explicitly and
built the op stream this one consumes.

The problem it solves is recorded in the skill's own documentation:
`skills/pdf-codegen/references/templating.md` currently instructs the user to
generate flow output, grep for string literals by hand, and substitute
variables themselves. That manual procedure is the feature this mode
automates.

## 2. Context and constraints

Phase 1 shipped `codegen/{geometry,ops,fonts,emit,common,fpdf,tcpdf}.py`.
`build_ir(pack, mode="absolute")` already yields, per page, ordered ops:
`run` (per text run, with `x, y, w, h, text, family, style, size, color,
align`), `rule`, `box`, `image`, and `table` (with `tops`, `widths`,
`heights`, `fonts`, `borders`). Template mode consumes that same stream.

Constraints carried in:

- **`flow` and `absolute` output must not change.** `flow` is byte-identical
  to the pre-fidelity generator by contract (phase 1 success criterion 5) and
  `absolute` is the verified replica path. This mode is additive.
- Five PDF core fonts only. No `AddFont`. An unmapped family is reported.
- Only `BAD_INPUT` and `NOT_FOUND` raise. Everything else is a receipt
  warning, and codegen always leaves a runnable `.php` behind.
- pdfplumber's top-down point space (`bbox = [x0, top, x1, bottom]`) remains
  the internal convention. Millimetres appear only at emit time.
- Neither TCPDF nor FPDF is vendored. `php -l` plus string assertions are the
  default verification; a real render is possible only when the caller
  supplies `--lib-path`.
- **The Word converters' output must be unchanged, part for part.** See §2.1 —
  a hard gate, not an aspiration. Note it is measured on zip member content,
  not archive bytes, for the reason recorded there.

### 2.1 The Word guarantee

Template mode imports `infer_alignment` and `text_column` from
`convert/docx_layout.py`, so the Word path is the one existing subsystem this
work can plausibly disturb. It must not.

Three properties, all checked mechanically:

1. **No file under `src/dockit/convert/` may be modified by this work.**
   `git diff --stat <base>..HEAD -- src/dockit/convert/` must print nothing.
   Importing from those modules is allowed; editing them is not. The
   single-line right-alignment gap `infer_alignment` has is therefore closed
   in `codegen/rows.py`, never at its source (§5.4).
2. **Identical output, hashed by zip MEMBER CONTENT — not by archive bytes.**

   A first draft of this spec asserted the `.docx` files were byte-identical
   and gave archive hashes. That was wrong, and the first run of the gate
   caught it: a `.docx` is a zip, each entry carries an mtime with two-second
   granularity, so two conversions in the same two-second window match and
   two a minute apart do not. The original "verified deterministic" check ran
   both conversions back to back and landed inside one window — it proved
   nothing.

   The content of every part IS deterministic. So the hash is taken over the
   members, sorted by name, each name followed by its bytes:

   ```python
   def content_hash(path):
       z = zipfile.ZipFile(path)
       h = hashlib.sha256()
       for name in sorted(z.namelist()):
           h.update(name.encode())
           h.update(z.read(name))
       return h.hexdigest()[:16]
   ```

   Verified stable across a three-second gap for all nine combinations, while
   the archive bytes differ over the same gap. Baseline captured from the tree
   this work starts on:

   | docpack | `to_docx` | `to_docx_exact` | `to_docx_layout` |
   | --- | --- | --- | --- |
   | `ijazah1` | `1b8efa8e7f917072` | `86bc244901815485` | `463744793c5a80df` |
   | `tes` | `7132e86e6a60d104` | `c6f6b21c19edecb7` | `eae41420186bc648` |
   | `tes3` | `8fb552f7a3e3ce1d` | `307f1a0cdc8cc8d1` | `9306b0a5e8edd083` |

   (`ijazah1` is the docpack of `file_input/tes4.pdf`; `tes` and `tes3` are
   ingested from `file_input/tes.pdf` and `file_input/tes3.pdf`.)

3. **The Word test suites keep their exact pass counts.** At baseline,
   `tests/test_convert_docx_layout.py`, `test_convert_docx_exact.py`,
   `test_convert_docx_advanced.py`, `test_convert_docx_html.py` and
   `test_layout_ir.py` together report **297 passed**. Not "no failures" —
   the same number, so a silently skipped or deleted test is caught too.

A baseline note: `src/dockit/convert/docx_layout.py`, `layout_ir.py` and their
two test files carry uncommitted changes that predate this work. The hashes
above were taken from that working tree, which is the correct reference for
"unaffected by template mode". Those files stay untouched; if they are
committed or reverted mid-flight the baseline must be recaptured before the
comparison means anything.

Measured on the reference docpack `ijazah1/` (v4, 2 pages), which this design
is calibrated against:

| Property | Value |
| --- | --- |
| Page | 935.52 x 609.60 pt = **330.03 x 215.05 mm** (F4 landscape) |
| Lines on page 1 | 23 |
| Line height | min 13.92, median 15.12, max 29.41 pt |
| Intra-row y jitter | <= 1.5 pt (`DEKAN` 455.2 vs `REKTOR` 456.6) |
| Smallest inter-row gap | 15.6 pt |
| Alignment inference | 9 of 13 blocks centre, 4 left, all correct |

## 3. Selected architecture

Fully flowing output: no `SetXY` anywhere. Vertical position comes from line
heights plus `Ln()` gaps, horizontal from alignment. This was chosen over a
hybrid (absolute Y, aligned X) with its risk stated and accepted — see §9.

### 3.1 Modules

| File | Status | Responsibility |
| --- | --- | --- |
| `codegen/rows.py` | new | group run ops into visual rows; compute inter-row gaps; classify each row single-cell or multi-cell |
| `codegen/template.py` | new | rows -> PHP: the config block, the `Cell` chains, the `Ln` rhythm |
| `codegen/placeholders.py` | new | bind resolved field values to run texts; produce the variable table |
| `codegen/common.py` | changed | `MODES` gains `"template"`; `build_ir` routes it to the absolute op builders (the op stream is identical; only emission differs) |
| `codegen/cli.py` (`src/dockit/cli.py`) | changed | `--mode template`, `--fields <schema.json>` |
| `codegen/fpdf.py`, `tcpdf.py` | changed | delegate to `template.py` when `mode == "template"` |

`geometry.py`, `ops.py`, `fonts.py` and `emit.py` are reused unchanged.
`emit.page_ops` and `emit.flow_page_ops` are not touched.

### 3.2 Why `build_ir` treats template as absolute

Template mode needs measured geometry for every run — that is exactly the
absolute op stream. Rather than a third IR shape, `build_ir` builds absolute
ops and records `mode: "template"`; the emitters branch on it. This keeps one
geometry path under test instead of two.

## 4. Row grouping

`rows.group(run_ops, *, tol)` returns a list of rows, each
`{"top", "bottom", "cells": [run_op, ...], "gap_before"}`.

- Runs are sorted by `(top, x)` and accumulated into a row while
  `abs(run.top - row.top) <= tol`.
- `tol = 0.4 * median(line height)` over the page's runs, floored at 2.0 pt
  and capped at 8.0 pt. On `ijazah1` that is `0.4 * 15.12 = 6.05` pt, which
  sits cleanly between the 1.5 pt intra-row jitter and the 15.6 pt smallest
  inter-row gap. The floor and cap keep a pathological page (one line, or a
  page of 40 pt display type) inside a sane band.
- `gap_before = row.top - previous_row.bottom`, or `row.top - top_margin` for
  the first row. A gap below 1.0 pt is treated as zero and emits no `Ln` —
  measurement jitter must not become a visible instruction.

A row with one cell is a **text row**. A row with two or more cells is a
**chain row**. `DEKAN` / `REKTOR` is the reference chain row.

## 5. Emission

### 5.1 Units and the config block

Every coordinate is converted at emit time: `mm = round(pt * 25.4 / 72, 2)`.
Points never appear in template output.

The file opens with the layout block the corpus uses
(`example_report/fpdf/default/rep_ijazah.php:44-56` is the model):

```php
$mar_side  = 25.06;   // mm
$mar_top   = 18.90;   // mm
$p_width   = 330.03;  // mm
$p_height  = 215.05;  // mm
$r_width   = $p_width - ($mar_side * 2);
$linesize  = 5.33;    // mm
$border    = 0;
$d_font    = 'times';
$d_size    = 15.12;   // POINTS -- see below
```

`$mar_side` and `$mar_top` come from the page's minimum content x and y.
`$d_font` and `$d_size` are the modal family and size across the page's runs —
the values that recur most, so the majority of `SetFont` calls can be written
against them.

**Font size stays in points.** `SetFont`'s third argument is in points in both
libraries regardless of the unit the document was constructed with, so
`$d_size` is the only value in this block that is not millimetres. The
generated comment says so, because a reader who assumes the block is uniformly
mm will scale it and get 15 mm type. Every other emitted number — widths,
heights, `Ln` gaps, margins — is millimetres.

### 5.2 Text rows

```php
$pdf->SetFont($d_font, '', $d_size);
$pdf->Cell($r_width, 5.16, 'Terakreditasi Baik Sekali, ...', $border, 1, 'C');
$pdf->Ln(3.79);
```

Width is `$r_width` so alignment has the full column to work against — that is
what makes a longer value re-centre. `SetFont` is emitted only when family,
style or size differs from the last one emitted, and is written as
`$d_font`/`$d_size` when it matches the modal values.

### 5.3 Chain rows

Cells are emitted left to right with `ln=0`, the last with `ln=1`, padding
cells filling the gaps — the corpus idiom at `rep_ijazah.php:74-80`:

```php
$pdf->Cell(19.47, 5.16, 'DEKAN', $border, 0, 'L');
$pdf->Cell(194.17, 5.16, '', $border, 0, 'L');
$pdf->Cell(22.58, 5.16, 'REKTOR', $border, 1, 'L');
```

Each content cell's width is its measured run width; each padding cell's width
is the measured gap to the next run. A trailing padding cell is emitted only
when the last run ends before the column's right edge, so the `ln=1` always
lands on a real cell.

### 5.4 Alignment

`convert.docx_layout.infer_alignment` is called per block with the page's
`text_column` and page centre, and the result applied to that block's rows.
It is imported, not reimplemented — one alignment rule for the whole project.

One gap is closed locally in `rows.py` rather than in `docx_layout.py`:
`infer_alignment` needs two or more lines to report `"right"`, so a
single-line right-aligned run (`Nomor: 001055542112025100011`, x 603.1-785.0
against a column ending at 877.81) comes back `"left"`. `rows.py` overrides a
single-cell row to `"right"` when its right edge is within `tol` of the
column's right edge and its left edge is more than `tol` inside it. The docx
path keeps its current behaviour untouched; changing shared inference would
put a well-tested converter at risk for a codegen-only need.

### 5.5 Tables

A `table` op emits in the flow: `SetX` to the table's left edge, then a `Cell`
chain per row with the measured widths and per-cell borders, then
`Ln(row_height)`. The phase-1 anti-duplication rule still applies — a table
whose text is already in the page's text stream is skipped with its warning.

## 6. Placeholders

`--fields <schema.json>` is optional. Without it, template output carries
literals and this section is inert.

With it, `fields.resolve(pack, schema)` supplies `{name: {"value", ...}}`.
`placeholders.bind(run_ops, resolved)` matches a field to a run by **exact
text equality** after stripping surrounding whitespace.

- One matching run: that run's text becomes `$name`, and the config block
  declares `$name = '<original value>';` so the generated file runs unchanged
  out of the box.
- More than one matching run: **no substitution**, and a warning
  `field <name>: value matches N runs; left as a literal`. Guessing which
  occurrence is meant is worse than leaving the literal in place.
- No matching run: warning `field <name>: value not found in page text;
  no placeholder emitted`. The field resolved from a table cell or a slice,
  not from a text run.

Exact equality, not substring, is deliberate. A substring match on a short
value — a year, a two-digit number — would rewrite fragments of unrelated
sentences, and a wrong placeholder in a template is harder to notice than a
missing one.

Field position is not used because it is not reliably available:
`fields.resolve` populates `source.bbox` only from `strategy.get("bbox")`, so
regex, anchor and table-cell strategies return `None` there.

## 7. CLI and receipt

```
dockit codegen <docpack> --target {tcpdf,fpdf} --mode template -o out.php \
    [--fields schema.json] [--pages 1,3-5] [--lib-path ...] [--verify ...]
```

`--fields` is accepted only with `--mode template`; combining it with `flow`
or `absolute` raises `BAD_INPUT` naming the conflict. The receipt carries the
warnings of §6 alongside the existing font-fallback and degradation warnings.

## 8. Error handling

Unchanged from phase 1. `BAD_INPUT` for an unknown `--mode`/`--target` and for
`--fields` outside template mode; `NOT_FOUND` from `DocPack` and from a
missing schema file. Everything else warns. A page with no runs emits its
config block and `AddPage()` and nothing else, rather than failing.

## 9. Accepted risk: anchored content drifts

In a fully flowing document every row's position depends on the total height
of everything above it. Content that is semantically anchored — the signature
block at y=539.4, the serial number at y=53.6 — moves when earlier text
changes length. This was raised before the decision and accepted.

Two mitigations, both cheap:

1. Where a row's `gap_before` exceeds 40 pt, the emitter writes
   `// anchored in source at y=<mm>mm` above it. The 67.68 pt gap before the
   signature block on `ijazah1` is exactly such a seam, so the fragile points
   are visible and a hand-edit to `SetY` is a one-line change. (67.68 pt is
   the measured bottom-to-top gap; the 82.8 pt figure quoted while this was
   being designed was a top-to-top distance and double-counted the preceding
   row's own height.)
2. The generated header comment states that the file flows, and that a block
   needing a fixed position should use `SetY`.

No automatic anchoring is emitted. Deciding which content is semantically
fixed is not something geometry can answer, and a wrong guess would silently
reintroduce the absolute mode the user chose against.

## 10. Testing strategy

TDD, mirroring phase 1, under a strict-assertion policy.

### 10.1 Strict assertions

Phase 1 shipped two crashes past 766 green tests. Both escaped the same way:
tests asserted that something was *present* rather than that it was *exactly
right*, and no test drove the real command end to end. This phase's tests are
written against that failure mode.

Binding rules for every test in this phase:

- **Assert equality, not membership.** `assert php == expected` or
  `assert ops == [...]`, never `assert "Cell(" in php` where the full line can
  be written out. Where a whole file is impractical, assert the exact line:
  `assert "$pdf->Cell($r_width, 5.16, 'DEKAN', $border, 0, 'L');" in php` —
  the complete statement, not a fragment of it.
- **Assert exact counts.** `assert php.count("SetXY(") == 0`, not "few".
  Any test that admits a range admits a regression inside that range.
- **No test may pass against a stub.** For each new test, state in one comment
  what wrong implementation it would catch. A test whose answer is "none" is
  deleted, not kept for coverage.
- **Every numeric expectation is computed by hand in the test's docstring**,
  showing the point value, the conversion, and the millimetre result — e.g.
  `71.04pt * 25.4/72 = 25.06mm`. A magic number nobody can re-derive is how a
  wrong constant survives review.
- **Negative assertions accompany positive ones** wherever a mode boundary
  exists: a template test asserts template output contains no `SetXY` AND that
  absolute output still does.
- **No `pytest.approx` on emitted strings**, and no float tolerance in an
  assertion about generated PHP. Emission is deterministic; a tolerance there
  hides a rounding change.

### 10.2 End-to-end, not only unit

At least one test per emitted construct must run the real pipeline —
`ingest` (or the reference docpack) → `build_ir` → generate → `php -l` — not
a hand-built op list. The null-font crash and the 160pt table drift both lived
in the gap between hand-built fixtures and real documents, and neither would
have survived one real end-to-end run.

### 10.3 Files

New:

- `tests/test_codegen_rows.py` — grouping at the tolerance boundary (1.5 pt
  together, 15.6 pt apart), the floor and cap, `gap_before` including the
  sub-1 pt suppression, single vs chain classification, and the single-line
  right-alignment override.
- `tests/test_codegen_template.py` — the config block's derived values, mm
  conversion, text rows, chain rows with padding, `SetFont` suppression
  against the modal font, table emission, and placeholder binding in all
  three cases (one match, many matches, no match).

Extended:

- `tests/test_codegen_fpdf.py` / `test_codegen_tcpdf.py` — `php -l` over
  template output for both targets, and an assertion that `flow` and
  `absolute` output are unchanged by this work.
- `tests/test_cli.py` — `--mode template`, the `--fields` conflict raising
  `BAD_INPUT`, and the placeholder warnings on the receipt.

One end-to-end test renders template output through a real FPDF when
`--lib-path` is available and asserts a similarity score against the source
page; it skips with a reported reason when the library is absent, exactly as
`--verify` already does.

## 11. Success criteria

1. `--mode template` on `ijazah1` emits no `SetXY` and no point values.
2. `DEKAN` and `REKTOR` emit as one `Cell` chain, not two stacked rows.
3. `Terakreditasi Baik Sekali, ...` emits with `'C'` against `$r_width`.
4. `Nomor: 001055542112025100011` emits with `'R'`.
5. The config block declares `$r_width` from the measured margins, and the
   page opens `array(330.03, 215.05)` in `mm`.
6. `php -l` passes for both targets.
7. With a schema resolving the student name, that run emits as `$nama` and the
   config block declares it; a value matching two runs stays literal and warns.
8. `flow` and `absolute` output for the same docpack are unchanged.
9. **Word is untouched**: `git diff --stat <base>..HEAD -- src/dockit/convert/`
   prints nothing; all nine baseline hashes in §2.1 match; and the five Word
   test files report exactly 297 passed.
10. Full suite green, with a pass count equal to the baseline plus exactly the
    number of tests this work adds — no test silently skipped or removed.

## 12. Files in scope

```
src/dockit/codegen/rows.py           (new)
src/dockit/codegen/template.py       (new)
src/dockit/codegen/placeholders.py   (new)
src/dockit/codegen/common.py
src/dockit/codegen/fpdf.py
src/dockit/codegen/tcpdf.py
src/dockit/cli.py
tests/test_codegen_rows.py           (new)
tests/test_codegen_template.py       (new)
tests/test_codegen_fpdf.py
tests/test_codegen_tcpdf.py
tests/test_cli.py
skills/pdf-codegen/SKILL.md
skills/pdf-codegen/references/templating.md
```

`references/templating.md` currently documents the manual substitution
procedure this mode replaces. It is rewritten to describe the mode and to keep
the manual route only as the fallback for a document with no field schema.

## 13. Non-goals

- **Multi-record loops.** No `foreach ($a_data as $row)`. Single record,
  variables declared once at the top.
- **A `tcetak2`-style subclass.** Plain `FPDF`/`TCPDF`.
- **`AddFont`** and non-core fonts, unchanged from phase 1.
- **Database or query scaffolding.** The config block holds literal example
  values, nothing more.
- **Changing `flow` or `absolute`**, or changing
  `convert/docx_layout.infer_alignment`.
- **Automatic anchoring** of semantically fixed blocks — see §9.
