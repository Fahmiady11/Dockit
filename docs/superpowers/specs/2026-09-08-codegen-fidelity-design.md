# Design: PHP codegen fidelity

Status: approved, not implemented
Date: 2026-09-08
Branch: `dockit-implementation`

## 1. Purpose

Make `dockit codegen --mode absolute` produce PHP whose render actually
matches the source page. The generator exists and emits syntactically valid
TCPDF and FPDF source today, but it reads a small fraction of what ingest
captured, and two of its defaults make the output geometrically wrong for
any document that is not portrait A4.

Scope is fidelity only: the `absolute` mode and the IR both emitters share.
`flow` mode is the seed for hand-edited templates and is not touched.

## 2. Context and constraints

`src/dockit/codegen/` is 325 lines across five modules, wired to the CLI at
`src/dockit/cli.py:272`. `build_ir` (`codegen/common.py`) reads exactly two
things from a docpack: `page_blocks(n)` and `table_rows(id)`.

A v4 docpack carries considerably more. Verified against `ijazah1/`
(v4, 2 pages, 935.52 x 609.6pt landscape):

| Source | Shape | Read by codegen |
| --- | --- | --- |
| `manifest.pages_index[].width/height` | per-page point dimensions | no |
| `pages/NNNN.blocks.json` | `font.family/bold/italic/color` | name string only |
| `pages/NNNN.lines.json` | per-line bbox, `runs[].words`, per-run font | no |
| `pages/NNNN.graphics.json` | `rules[{bbox,width,dir}]`, `boxes[{bbox,width,stroke,fill}]` | no |
| `pages/NNNN.images.json` | `{name,bbox,src}` placements | no |
| `tables/<id>.bbox.json` | per-cell bbox + font (`table_cells`) | no |

Constraints carried in from the existing codebase:

- pdfplumber's top-down coordinate space (`bbox = [x0, top, x1, bottom]`)
  is the convention everywhere in this repo, and points-on-page transfer
  into `SetXY`/`Cell` with no conversion. That stays.
- Neither TCPDF nor FPDF is installed on this machine. Generated code is
  verifiable by `php -l` and string assertions only; `--verify` continues
  to report `{"ran": false}` with an actionable warning unless `--lib-path`
  is supplied.
- Font handling stays inside the five PDF core fonts. `AddFont` and the
  font files it needs are out of scope; an unmapped family is reported,
  not worked around.
- A docpack older than v4, and an OCR'd page inside a v4 docpack, have no
  line geometry. Both must still produce runnable PHP.

## 3. Confirmed defects

Each is a defect this design fixes, with the evidence that established it.

1. **Page geometry hardcoded.** Both emitters open with
   `new TCPDF('P','pt','A4',...)` / `new FPDF('P','pt','A4')`
   (`codegen/tcpdf.py:28`, `codegen/fpdf.py:22`). `ijazah1` is
   935.52 x 609.6pt landscape; every absolute coordinate lands on a page
   of the wrong size and orientation.

2. **Margins and auto-page-break fight absolute coordinates.** Both
   emitters set `SetMargins(40,40,40)` and `SetAutoPageBreak(true, 40)`
   unconditionally, including in `absolute` mode where every coordinate is
   already page-absolute.

3. **Multi-line blocks collapse.** `build_ir` emits one `text` op per
   block with `h = min(bottom - top, size * 1.4)` (`codegen/common.py:56`).
   5 of 13 blocks on `ijazah1` page 1 carry embedded newlines; `b07` is
   7 lines with a bbox 118.8pt tall, emitted as a single
   `Cell(554.5, 21.17, ...)`. Neither library honours `\n` inside `Cell`,
   so the seven lines overprint on one baseline. `php_string`
   (`codegen/tcpdf.py:15`) also passes `\n` through unescaped, leaving raw
   newlines inside single-quoted PHP literals.

4. **Structured font fields ignored.** `map_font` re-derives bold and
   italic by substring-matching the embedded font name
   (`codegen/fonts.py:22-27`) while `font.bold`, `font.italic` and
   `font.family` sit unread beside it.

5. **Text colour dropped.** `font.color` (e.g. `#000000`) is never
   emitted; no `SetTextColor` appears in generated source.

6. **Vector rules and boxes dropped.** `page_graphics` has no caller in
   `codegen/`. Table borders and underlines — the dominant visual
   structure in this document family — are absent.

7. **Image placements dropped.** `page_images` has no caller in
   `codegen/`; the bytes written by `write_image` are never referenced.

8. **Table geometry ignored.** Column width is `515.0 / len(rows[0])`,
   row height a literal `18`, and cell font a literal `helvetica` at 10pt
   (`codegen/common.py:64-70`), while `table_cells(id)` offers per-cell
   bbox and font.

9. **Document order lost.** All text ops for a page are appended, then all
   table ops (`codegen/common.py:63`), so a table between two paragraphs
   emits after both.

10. **Alignment always left.** Every emitted `Cell` and `MultiCell` passes
    `'L'`. `convert/layout_ir.py` already infers alignment for the docx
    path and is not reused here.

11. **Unmapped fonts are silent.** The `pdf-codegen` skill documents this
    as the single most common cause of a low similarity score, and no
    warning is raised at generation time. `ijazah1` is Garamond and
    Christina-Regular throughout — every glyph falls back.

12. **`--verify` mis-pairs pages.** `verify_generated` renders replica page
    `n` for source page `n` (`codegen/verify.py:80`). With `--pages 3,5`
    the replica has two pages, so source page 3 is compared against
    replica page 3, which does not exist.

## 4. Selected architecture

Run-level `SetXY` + `Cell` placement, chosen over exact-baseline `Text()`
and over a block-level ops-only patch.

`Text()` places a baseline exactly and would win perhaps 0.5-1pt of
vertical accuracy, but it forfeits `Cell`'s `border` argument. The
`example_report` corpus draws its underlines as cell borders
(`example_report/fpdf/default/rep_ijazah.php:78` — `Cell(31, 5.5, ..., "B", 0, 'R')`),
so keeping `Cell` leaves the door open to collapsing a graphics rule into
the border of the run it underlines. `Cell` chains are also the corpus's
native idiom, which matters because the follow-on house-style template mode
should consume this same op stream rather than needing a third one.

Block-level with new op types was rejected: it leaves defect 3 — the
largest measured fidelity loss — unfixed.

### 4.1 IR shape

Additive. The `text` op is unchanged and remains what `flow` mode emits;
`absolute` mode emits the new ops instead.

```
{
  "unit": "pt",
  "mode": "flow" | "absolute",
  "source": "<path>",
  "warnings": ["..."],
  "pages": [
    {
      "n": 1,
      "width": 935.52,
      "height": 609.6,
      "orient": "L",
      "ops": [
        {"op": "run",   "x","y","w","h", "text",
                        "family","style","size","color", "align"},
        {"op": "rule",  "x","y","w","h", "width", "dir"},
        {"op": "box",   "x","y","w","h", "width", "stroke", "fill"},
        {"op": "image", "name", "x","y","w","h"},
        {"op": "table", "x","y", "rows", "widths", "heights", "fonts"},
        {"op": "text",  ...}
      ]
    }
  ]
}
```

`format` is dropped from the top level: page size is per-page, because a
PDF may mix them. `warnings` is new and carries font fallbacks and
degradation notices up to the receipt.

### 4.2 Module layout

Additive, following the preference for new focused modules over growing
`common.py`.

| File | Status | Responsibility |
| --- | --- | --- |
| `codegen/geometry.py` | new | page size and orientation from `pages_index`; `bbox -> (x, y, w, h)`; op ordering |
| `codegen/ops.py` | new | one builder per op kind, each reading its own sidecar |
| `codegen/common.py` | changed | `build_ir` stays the entry point, delegates, aggregates warnings |
| `codegen/fonts.py` | changed | structured-field mapping, returns a warning |
| `codegen/fpdf.py` | changed | emit the new ops |
| `codegen/tcpdf.py` | changed | emit the new ops; `php_string` escapes newlines |
| `codegen/verify.py` | changed | source-page to replica-index pairing |
| `codegen/__init__.py` | changed | re-export unchanged (`build_ir`) |

## 5. Geometry and page setup

`geometry.page_setup(page_entry)` returns `(orient, width, height)`.
`orient` is `'L'` when `width > height`, else `'P'`. A page entry missing
`width`/`height` — possible in a hand-built pack — falls back to A4
portrait (595.28 x 841.89) with a warning naming the page.

Emitters open a page-size array rather than the `'A4'` literal:

```php
$pdf = new FPDF('L', 'pt', array(935.52, 609.6));
```

TCPDF takes the same array in its third argument. Because a document may
mix page sizes, `AddPage` is emitted with its own size when a page differs
from the constructor's: `$pdf->AddPage('L', array(...))`.

In `absolute` mode only:

```php
$pdf->SetMargins(0, 0, 0);
$pdf->SetAutoPageBreak(false);
```

Both are what makes an absolute coordinate mean what it says. `flow` mode
keeps `SetMargins(40, 40, 40)` and `SetAutoPageBreak(true, 40)` exactly as
today.

`geometry.to_rect(bbox)` returns `(x0, top, x1 - x0, bottom - top)`
rounded to 2dp — the single conversion every op builder uses, so the
top-down convention is asserted in one place.

`geometry.order_ops(ops)` emits two layers, because a filled `box` drawn
in `y` order would paint over any run above it:

1. **Graphics layer** — `box` then `rule` ops, in their own `(y, x)`
   order. Boxes before rules so a lattice's strokes survive a filled
   background.
2. **Content layer** — `run`, `table` and `image` ops sorted by
   `(round(y, 1), x)`. Rounding the key keeps a row of side-by-side cells
   in left-to-right order despite sub-point vertical jitter. Sorting
   `table` in the same pass as `run` is what fixes defect 9.

## 6. Text ops

`ops.run_ops(pack, n)` returns `(ops, warnings)`.

Preferred path — `pack.page_lines(n)` is non-empty:

- For each line, for each run: `x0 = run["words"][0][0]`,
  `x1 = run["words"][-1][1]`, and `top`/`bottom` from the line's own bbox.
  A run whose `words` list is empty is skipped with a warning; its text
  has no recoverable position.
- `h = bottom - top`. `Cell` centres text vertically inside `h`, and the
  line bbox is already the line's measured extent, so this is the correct
  box rather than a multiple of the font size.
- `family, style, warning = fonts.map_font(run["font"])`;
  `color = run["font"].get("color")`.
- `align` is `'L'`. Alignment inference is deliberately not applied in
  absolute mode: a run placed at its measured `x` with its measured `w`
  needs no alignment, and passing anything but `'L'` would move it.
  Defect 10 is therefore fixed for `absolute` by construction; `flow`
  mode's alignment is left for the template phase.

On `ijazah1` page 1 this yields 23 run ops where today's build yields 13
collapsed block ops.

Degraded path — `pack.page_lines(n)` is empty (OCR'd page, or a pack older
than v4):

- Fall back to `pack.page_blocks(n)`, but split each block's text on `\n`
  and emit one op per segment, distributing the block's bbox height evenly
  across segments. This fixes the overprint of defect 3 on the degraded
  path too, rather than only on the preferred one.
- Append `page {n}: no line geometry; emitted block-level` to warnings.

A document may mix the two paths page by page. That is intended and is why
the warning names the page. `require_version` is deliberately not called:
a v1 pack should still generate runnable PHP, and version alone does not
predict whether the data is populated.

Blocks with `role == "table"` continue to be skipped — their text is the
ingest-internal `[table ... -- see tables/....csv]` reference, and the real
rows arrive as a `table` op. On the preferred path the equivalent filter is
by the line's owning `block` id, looked up in `page_blocks(n)`.

Emitted form, per run, with `SetFont` and `SetTextColor` suppressed when
unchanged from the previous op on that page:

```php
$pdf->SetFont('times', 'B', 13.92);
$pdf->SetTextColor(0, 0, 0);
$pdf->SetXY(603.12, 53.58);
$pdf->Cell(46.63, 13.92, 'Nomor: 0010', 0, 0, 'L');
```

`php_string` gains `\n -> \\n` handling. Because a PHP single-quoted
literal does not interpret `\n` as a newline, the escape is applied by
switching the affected literal to a double-quoted string with `\\`, `"`,
`$` and newline escaped. Keeping single quotes for the common case
preserves today's output byte-for-byte where no newline is present, so
existing string assertions in `tests/test_codegen_tcpdf.py` continue to
hold.

## 7. Rules, boxes and images

`ops.graphic_ops(pack, n)` reads `pack.page_graphics(n)`:

- Each `rules` entry (`{bbox, width, dir}`) becomes a `rule` op. `dir`
  `"h"` emits `Line(x0, top, x1, top)`, `"v"` emits
  `Line(x0, top, x0, bottom)`, each preceded by `SetLineWidth(width)`
  when the width differs from the previous rule. A `width` of 0 — the
  recorded value when pdfplumber reports none — is emitted as
  `SetLineWidth(0.567)`, the 0.2mm hairline both libraries default to.
- Each `boxes` entry (`{bbox, width, stroke, fill}`) becomes a `box` op.
  `fill` is a `#rrggbb` string or null, `stroke` a bool. The `Rect` style
  argument follows: `'DF'` when both, `'F'` when fill only, `'D'` when
  stroke only, and the op is dropped when neither — a rect that is
  neither stroked nor filled draws nothing. `SetFillColor(r, g, b)` is
  emitted before a filled rect, and only on change.

`ops.image_ops(pack, n)` reads `pack.page_images(n)`. Each record
(`{name, bbox, src}`) becomes an `image` op. A record with a null `bbox`
is skipped with a warning naming the image — ingest records placement as
optional, and an image without a rectangle has no position to draw at.
Emitted as:

```php
$pdf->Image(__DIR__ . '/images/p0001_i01.png', 71.0, 53.6, 120.0, 60.0);
```

`_cmd_codegen` copies the docpack's `images/` directory next to the
generated `.php` when any `image` op was emitted, and the receipt lists it
under `out`. Without the copy the generated file references paths that do
not exist beside it.

Both sidecars are empty on `ijazah1`, so these paths are covered by
synthetic docpacks built in tests, following the fixture approach already
used in `tests/test_codegen_fpdf.py`.

## 8. Tables

`ops.table_ops(pack, manifest_entry)` prefers `pack.table_cells(id)`:

- Column widths come from the per-column maximum of cell `bbox` widths;
  row heights from the per-row maximum of cell `bbox` heights. Using the
  maximum rather than the first cell's value keeps a lattice aligned when
  one cell's measured box is short.
- The op's `x`/`y` come from the first cell's bbox, so the grid starts
  where the source table starts rather than at a literal margin.
- `fonts` is a per-cell `(family, style, size)` grid derived from each
  cell's own font, replacing the hardcoded `helvetica`/10 and the
  header-row bold heuristic. A `None` cell inherits its row's first
  non-null font.
- Borders: `1` when the page's `rules` include a segment coincident with
  the cell edge within 1pt, else `0`. This is what connects defect 6's
  data to the table it belongs to, and it is why `rule` ops are built
  before `table` ops for a page.

Fallback — `table_cells(id)` returns `None` (a v1 pack, or geometry not
captured):

- Keep today's behaviour exactly: uniform `515.0 / ncols` widths, row
  height 18, `helvetica` 10 with a bold header row, `x = 40`.
- Append `table {id}: no cell geometry; emitted with uniform widths`.

Table ops enter the page's op list before `geometry.order_ops` runs, so a
table sorts into document position by its `y`.

## 9. Fonts and warnings

`fonts.map_font` changes signature from `(name: str)` to
`(font: dict) -> tuple[str, str, str | None]`.

- `style` is `("B" if font.get("bold") else "") + ("I" if font.get("italic") else "")`.
  The name-substring heuristic is retained only as a fallback for a font
  dict carrying neither key, so hand-built v1 packs keep working.
- Family matching tries `font.get("family")` first, then the
  `+`-stripped `font.get("name")`, against the existing `CORE` alias
  table. Trying `family` first matters because `AAAAAV+Garamond-Bold`
  normalises to `garamondbold`, which matches no alias, while
  `family` is the clean `Garamond`.
- On no match: return `(FALLBACK, style, "<family> -> helvetica (core-font fallback)")`.

`build_ir` collects warnings, dedupes them preserving first-seen order,
and puts them in `ir["warnings"]`. `_cmd_codegen` passes them into
`receipt.emit(..., warnings=...)` so a fallback is visible at generation
time rather than inferred later from a low similarity score. This is the
whole of defect 11's fix: the mapping does not improve, its silence ends.

`color` is a `#rrggbb` string. `geometry.rgb(color)` returns an
`(r, g, b)` int triple, defaulting to `(0, 0, 0)` on a malformed or absent
value. Emitters track the last-emitted colour per page and emit
`SetTextColor` only on change, keeping generated files readable.

## 10. Verify

`_cmd_codegen` already resolves `--pages` via `parse_pages` and already
passes that same list to `verify_generated` as `pages=`
(`src/dockit/cli.py:283,293`). The defect is entirely inside `verify.py`,
which then uses `n` as both the source page number and the replica page
number. The fix is one line of pairing —
`for index, n in enumerate(pages or [...], start=1)`, rendering source
page `n` against replica page `index` — and needs no CLI change.

Everything else in `verify.py` is unchanged, including the `__DIR__`
require-path probe and the honest `{"ran": false}` reports for a missing
`php`, a missing library, a non-zero exit, and a missing `output.pdf`.

The 0.85 similarity threshold stays. It is a warning threshold, not a
gate, and no acceptance criterion in this design depends on a real
library being installed.

## 11. Error handling

No new error codes. The existing contract holds:

- `BAD_INPUT` for an unknown `--mode` or `--target`, raised in `build_ir`
  as today.
- `NOT_FOUND` for a missing docpack or a missing table CSV, raised by
  `DocPack`.
- Every other shortfall is a warning on the receipt, never an exception.
  This is the established ingest convention — warn on document-shaped
  surprises, raise only on caller error — and it is why a missing sidecar,
  an unmapped font, a null image bbox and an empty `words` list all
  degrade rather than fail. `codegen` must always leave a runnable `.php`
  behind.

## 12. Testing strategy

TDD: a failing test per defect first, then the fix.

New files:

- `tests/test_codegen_geometry.py` — `page_setup` for portrait, landscape,
  missing dimensions, and a mixed-size document; `to_rect` rounding;
  `order_ops` interleaving a table between two runs and keeping a jittered
  row left-to-right; `rgb` on valid, malformed and absent colours.
- `tests/test_codegen_ops.py` — `run_ops` on a lines-bearing page, on an
  empty-lines page (asserting the block fallback and its warning), and on
  a block containing 7 newline-separated lines (asserting 7 ops, not 1);
  `graphic_ops` for `h`/`v` rules, zero width, and boxes in each of the
  four stroke/fill combinations including the dropped neither-case;
  `order_ops` putting a filled box before a run that overlaps it;
  `image_ops` for
  a placed image and a null-bbox skip; `table_ops` with per-cell geometry
  and with `table_cells` returning `None`.

Extended:

- `tests/test_codegen_fpdf.py`, `tests/test_codegen_tcpdf.py` — assert the
  page-size array, `SetMargins(0, 0, 0)` and `SetAutoPageBreak(false)` in
  absolute mode; `SetTextColor` emitted once and only on change; `Line`,
  `Rect`, `Image` emission; and that `flow` mode output is unchanged from
  the current expected strings.
- A `php -l` check over every generated fixture, gated on `php` being on
  `PATH` via `backends.probe()` — present here per `dockit doctor`, and
  skipped rather than failed where it is not.
- `tests/test_cli.py` — `codegen` receipt carries `warnings`, and the
  `images/` copy appears under `out` when an image op was emitted.

`--verify` continues to be exercised only through its skip paths, since
neither library is installed. One test asserts the new page pairing by
calling `verify_generated` with a stub that records which replica index it
was asked to render.

## 13. Success criteria

1. `dockit codegen ijazah1 --target fpdf --mode absolute -o out.php`
   emits `array(935.52, 609.6)` with orientation `'L'`.
2. That output contains 23 `Cell` calls for page 1's text, and no `Cell`
   whose string argument contains a newline.
3. Its receipt lists a Garamond core-font fallback warning.
4. `php -l out.php` passes.
5. `flow` mode output for the same docpack is byte-identical to the
   current implementation's.
6. A v1 docpack and an OCR-only page both still produce runnable PHP, each
   with a warning naming the degraded page.
7. `--pages 3,5 --verify` compares source page 3 against replica page 1.
8. Full suite green.

## 14. Files in scope

```
src/dockit/codegen/geometry.py   (new)
src/dockit/codegen/ops.py        (new)
src/dockit/codegen/common.py
src/dockit/codegen/fonts.py
src/dockit/codegen/fpdf.py
src/dockit/codegen/tcpdf.py
src/dockit/codegen/verify.py
src/dockit/cli.py                (_cmd_codegen: warnings on the receipt, images/ copy)
tests/test_codegen_geometry.py   (new)
tests/test_codegen_ops.py        (new)
tests/test_codegen_fpdf.py
tests/test_codegen_tcpdf.py
tests/test_cli.py
~/.claude/skills/pdf-codegen/SKILL.md
~/.claude/skills/pdf-codegen/references/fonts.md
```

The skill documents today's behaviour accurately, including the silent
font fallback; both statements change and must be updated with the code.

## 15. Non-goals

- **House-style template mode.** Emitting `example_report`-idiomatic PHP —
  millimetre units, named layout variables, row-grouped `Cell` chains,
  padding-cell centring, a `tcetak2`-style subclass, and `foreach ($a_data
  as $row)` data placeholders — is the follow-on phase. This design
  deliberately builds the op stream that phase will consume.
- **`AddFont`.** Real font fidelity needs `.php` font definition files
  this project does not ship. Reported, not solved.
- **`flow` mode changes**, including alignment inference.
- **Non-axis-aligned paths.** `graphics.orientation` returns `None` for a
  path thin in neither axis, and a genuinely curved path is dropped at
  ingest. Nothing downstream can recover them.
- **Bundling TCPDF or FPDF** to make `--verify` unconditional.
