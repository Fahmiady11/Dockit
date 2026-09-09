# Design: rules, boxes and images in codegen template mode

Status: approved, not implemented
Date: 2026-09-09
Branch: `dockit-implementation`

## 1. Purpose

Template mode emits text and tables and silently discards everything else.
On the reference document `tes` page 1 that is an image, 52 rules and 2
boxes; `build_ir` warns per kind (`common.DROPPED_KINDS`,
`_dropped_op_warnings`) but the generated PHP has no masthead logo, no
double rule under it and no footer outlines.

This emits them. It also fixes a defect the previous phase's final review
recorded and left standing (finding F5): in **absolute** mode a table's
lattice is drawn twice — once as 50 `Line` calls and again as the same
edges in the table's own per-cell `'LTRB'` borders. Both halves are
addressed together because they are one question — who owns a rule that a
table already draws — and answering it for template mode without answering
it for absolute would leave the two modes disagreeing about the same op.

## 2. Context: what is measured, not assumed

Every number below was taken from the real docpacks and the test fixtures
before the design was written.

### 2.1 Almost every rule already belongs to a table

Counting a rule as "owned" when `ops._cell_border` actually consumed it for
some cell's border — the same `_rule_covers` predicate, not a bbox
containment test:

| pack / page | rules | consumed as cell borders | left over |
| --- | --- | --- | --- |
| `dp_tes` p1 | 52 | **50** | 2 |
| `dp_tes3` p1 | 14 | **14** | 0 |
| `dp_tes3` p2 | 16 | 0 (page has no table) | 16 |
| `dp_tes4` p1-p2 | 0 | — | — |

So the great majority of "lost" graphics were never lost: they are drawn as
`Cell` borders. Emitting them as `Line` calls as well is double-drawing.
The genuinely missing content is small and specific:

- `dp_tes` p1: 1 image (`p0001_i01.png`, x=281.12 y=23.84 w=56.0 h=52.0 —
  a masthead logo), 2 stroked boxes (x=31.18 y=649.14 w=555.59 h=36.85;
  x=31.18 y=697.33 w=208.99 h=14.17 — footer outlines), and the 2 rules of
  the masthead double rule (y=175.75 and y=178.59, both x=31.18 w=555.59).
- `dp_tes3` p1: 1 image (x=274.96 y=34.02 w=56.69 h=56.69).
- `dp_tes3` p2: 1 box and 16 rules forming a grid ingest never detected as
  a table — they are nobody's borders, so they must be drawn.

### 2.2 Ownership must be consumption, never containment

A containment test ("the rule falls inside the table's bbox") returns the
same counts as consumption on these three pages — 50, 14, 0 — so it looks
equivalent. It is not, and the fixtures prove why.

`fpdf2`'s `cell(border=1)` draws each cell edge as a **rect**, so ingest
records the fixture tables' lattices as `box` ops, not `rule` ops:

| fixture | graphics recorded | table op's `borders` |
| --- | --- | --- |
| `table_pdf` | 16 boxes | all `''` (16 empty strings) |
| `small_table_pdf` | 4 boxes | all `''` |

`_cell_border` only inspects rules, so a rect-per-cell lattice consumes
nothing and the table op comes out with every border empty. Those 16 boxes
are the **only** thing drawing that fixture's grid. A containment rule
would delete them and produce a table with no lines at all — turning a fix
into a regression, in exactly the corpus the tests run against.

Hence: **only rules are suppressed, and only the rules `_cell_border`
actually consumed.** A box is never suppressed. A rule belonging to a table
that was skipped (no stub, or `low_token_reality`) is not consumed by
anything and stays.

### 2.3 Absolute placement does not break flow

Template mode's defining rule is that it emits no `SetXY` and no `SetX`.
That rule is about **text**: those calls move the cursor, and a moved
cursor is what defeats flowing.

`Line`, `Rect` and `Image` are different in kind — they take their own
coordinates and leave the cursor untouched. Verified in FPDF 1.86's own
source: `Image()` has a "Flowing mode" branch guarded by `if($y===null)`
which is the only place it assigns `$this->y`, and `if($x===null)` is the
only place it reads `$this->x`. Called with all four coordinates, as this
design calls it, it advances nothing. `Line` and `Rect` write no cursor
state at all.

## 3. Selected architecture

### 3.1 Suppress table-owned rules, in absolute and template

`ops.table_ops` already computes, per cell, which rules cover its edges. It
gains a second return value: the set of rules it consumed. `_absolute_ops`
collects those across the page's emitted tables and drops them from the op
stream before `geometry.order_ops`.

Suppression is keyed on **object identity** of the rule dicts, which is
sound because `graphic_ops` builds each rule dict once per page and the
same objects are passed into `table_ops`. Not on value equality: two rules
on a page can be geometrically identical.

Applies in both modes. `flow` is unaffected — `_flow_ops` never emitted a
rule, so its byte-identity contract is untouched.

One warning per table that consumed anything, naming the count, so the
receipt explains why the `Line` count fell.

### 3.2 A graphics layer at the top of each template page

`template.generate` emits, immediately after `AddPage()` and before the
first row, every `rule`, `box` and `image` op in the page's `ops` list —
already ordered by `geometry.order_ops`, which puts graphics before content
so a filled box cannot paint over the text it contains.

Emitted in mm, like everything else in this mode, via the existing
`template.mm`. The masthead image of `dp_tes` p1 becomes
`Image(__DIR__ . '/images/p0001_i01.png', 99.17, 8.41, 19.76, 18.34)`; the
double rule becomes two `Line` calls at y=62.00 and y=63.00 spanning
x=11.00 to x=207.00; line width 0.57pt becomes `SetLineWidth(0.20)`.

Preceded by a comment stating plainly that this layer is **anchored, not
flowing**: swap the bound values and the text below re-flows, while these
coordinates do not move. For a masthead logo and a footer outline that is
the correct behaviour, and a reader editing the template needs to know it
is a deliberate choice rather than an oversight.

The op-to-PHP shapes — the `dir`-dependent `Line`, the `'D'`/`'F'`/`'DF'`
`Rect` style, the `__DIR__`-relative `Image` — are the same decisions
`emit.page_ops` already made. They are re-expressed in mm here rather than
extracted into a shared helper: `emit.page_ops` threads a `_State` object
that suppresses repeated `SetFont`/`SetLineWidth`/colour calls, and
template mode's `_Font` is a different, mm-flavoured state machine. A
shared helper would have to take both, which is more coupling than three
short branches are worth.

### 3.3 The images directory

`cli.py:338` currently reads:

```python
emits_images = args.mode != "template" and any(...)
```

The mode test goes; the `any(op["op"] == "image")` test stays. The comment
explaining the condition is rewritten, since its stated reason ("template
mode keeps image ops in the IR but emits none of them") stops being true.

### 3.4 What replaces the dropped-op warnings

`DROPPED_KINDS` and `_dropped_op_warnings` are deleted — there is nothing
left to drop. The two tests asserting those messages
(`test_dropped_non_text_ops_are_reported_per_kind_with_a_count`,
`test_a_dropped_image_is_reported_and_absolute_mode_is_silent`) invert:
same fixtures, same counts, now asserting the ops are **emitted**.

## 4. What changes in existing output

- **`absolute` mode output changes.** `dp_tes` p1 loses 50 `Line` calls,
  `dp_tes3` p1 loses 14. This is the point of the change, but it means the
  absolute baseline guarded across the previous two phases must be
  recaptured, and any test counting `Line` calls moves. `--verify`
  similarity must be re-measured and must not fall.
- **`template` mode output grows** a graphics block per page.
- **`flow` mode output is byte-identical.** Its contract is unchanged and
  must be re-verified, not assumed.
- **The Word converters are untouched.** `git diff --stat -- src/dockit/convert/`
  must print nothing across every commit, and the docx content hashes
  (zip MEMBER content, per the previous phase — a `.docx`'s entry mtimes
  have two-second granularity so archive bytes differ between runs) must
  match.

## 5. Error handling

No new error codes. A rule with no recorded width, a box with neither
stroke nor fill (already skipped by `graphic_ops`), an image with no
placement (already warned by `image_ops`) — all keep their current
behaviour. `BAD_INPUT` on an unknown mode remains the only exception
`codegen` raises.

## 6. Testing strategy

TDD under the strict-assertion policy: equality over membership, exact
counts, every number hand-derived, and each docstring naming a wrong
implementation the assertion actually catches.

Measured cases, with the numbers from §2:

1. `ruled_page_pdf` (4 rules, 1 box, no table) — template mode emits 4
   `Line` and 1 `Rect`; assert the exact mm coordinates of the double rule.
2. `masthead_image_pdf` (1 image) — template mode emits one `Image` with
   all four coordinates in mm; the `images/` directory is copied.
3. `table_pdf` (16 boxes, table borders all `''`) — **all 16 boxes survive**
   in both modes. This is the containment-regression guard of §2.2.
4. A **new** fixture whose lattice is drawn as real strokes, because no
   existing one is (only two `pdf.line()` calls exist in `fixtures.py`,
   neither forming a table). A 3x3 grid of `pdf.line()` strokes — 4
   horizontal at y=60,80,100,120 and 4 vertical at x=30,150,270,390 — with
   cell text placed inside. Prototyped before this spec was written and
   measured: ingest detects it as `strategy: "lattice"`, records **8**
   rules, all **8** are consumed, and all **9** cells come out `'LTRB'`.
   The assertion is that the 8 rules are suppressed in both modes while the
   9 `'LTRB'` borders remain — the lattice drawn exactly once.
5. A table skipped for `low_token_reality` — its rules are **not**
   suppressed.
6. `dp_tes4` (no graphics at all) — no graphics block, no stray comment.
7. Graphics precede the first row in the generated PHP, and no `SetXY` or
   `SetX` appears anywhere in template output.
8. `flow` output byte-identical; `php -l` clean on every generated file.

## 7. Success criteria

1. Template mode emits `Line`, `Rect` and `Image` in mm, before the first
   row of each page, under an "anchored, not flowing" comment.
2. Rules consumed as table cell borders are emitted zero times in absolute
   and template mode; the table's `borders` still name those edges.
3. Boxes are never suppressed; `table_pdf`'s 16 keep rendering.
4. Rules of a skipped table are still emitted.
5. `images/` is copied for template mode when an image op is emitted.
6. `DROPPED_KINDS` and `_dropped_op_warnings` are gone; no receipt claims
   an op was dropped.
7. `flow` output byte-identical to the current build.
8. `--verify` similarity on the absolute path does not fall.
9. `git diff --stat -- src/dockit/convert/` prints nothing; docx member
   hashes unchanged.
10. Full suite green (the pre-existing html failures excepted, per standing
    instruction).

## 8. Files in scope

```
src/dockit/codegen/ops.py         (table_ops returns consumed rules)
src/dockit/codegen/common.py      (suppress; delete the dropped-op warnings)
src/dockit/codegen/template.py    (the graphics layer)
src/dockit/cli.py                 (images/ for template mode)
tests/fixtures.py                  (the stroked-lattice fixture of §6.4)
tests/conftest.py                 (its fixture wrapper)
tests/test_codegen_ops.py
tests/test_codegen_template.py
tests/test_cli.py
```

## 9. Non-goals

- **Making graphics flow.** A rule that reflows with the text below it has
  no measured meaning; these stay anchored, and say so.
- **Teaching `_cell_border` to consume boxes.** It would let a rect-per-cell
  lattice (§2.2) be drawn as borders instead of boxes, which is a fidelity
  improvement — and a separate change, with its own blast radius, that this
  design deliberately does not make. Today's behaviour is correct, just
  redundant-looking.
- **Changing `flow` mode.** Frozen.
- **Touching anything under `src/dockit/convert/`.**
- **Changing how ingest detects rules, boxes or images.**
