# Design: DOCX core fidelity

Status: implemented
Date: 2026-09-07
Branch: `feature/docx-core-fidelity`

## 1. Purpose

Improve `dockit convert --to docx-layout` for digital PDFs by applying the
layout-reconstruction principles used by `pdf2docx`, without importing
`pdf2docx`, PyMuPDF, or any AGPL dependency.

The first delivery is deliberately limited to the highest-value core:

- vertical page sections that can change between one and two columns;
- native Microsoft Word columns rather than a page-sized positioning grid;
- conservative stream-table reconstruction when geometry and text agree;
- a controlled, searchable single-column fallback for OCR pages;
- no silent text loss and no duplicated table text.

Microsoft Word is the visual reference renderer. LibreOffice-specific layout
differences are outside the acceptance criteria.

## 2. Context and constraints

`docx-layout` already reconstructs real Word paragraphs and tables. It
calculates page margins, paragraph alignment, indentation, line spacing,
inter-block gaps, per-run fonts, per-cell alignment, table borders, merged
cells, table widths, image ordering, key/value regions, and a subset of page
decorations. Existing table continuation and side-by-side table behavior is
specialized for the project's academic-document corpus and must be preserved.

The remaining architectural gap is that the converter iterates a mostly flat
page block list. `textlayer._columns()` can split a page at only one global
gutter, so it cannot express a full-width heading followed by two columns and
then a full-width footer. Stream tables are detected during ingest, but their
cell geometry is not persisted and their text remains in prose blocks. The
renderer consequently cannot turn them into Word tables safely.

The local references inspected for this design are:

- `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/pdf2docx`, tag
  `v0.5.13`, MIT licensed;
- `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/pymupdf`, which is
  AGPLv3 unless commercially licensed.

The project rule prohibiting AGPL dependencies is absolute. The implementation
will reimplement the layout concepts against existing `pdfplumber`, `pikepdf`,
and `python-docx` data. It will not import, link, vendor, or copy PyMuPDF code.
No new runtime dependency is introduced.

## 3. Selected architecture

Use an additive hybrid architecture:

1. Ingest persists the minimum additional source geometry needed for a stream
   table and conservatively separates mixed full-width/two-column word groups.
2. Conversion constructs a transient, pure `LayoutIR` from docpack sidecars.
3. `docx-layout` renders the IR as native Word sections, columns, paragraphs,
   tables, and inline images.

The transient IR is preferred over a fully persisted layout model because
section and column assignments are derived interpretations, not source facts.
Keeping them in conversion code allows heuristics to improve without forcing
every existing docpack to be re-ingested.

The public CLI remains unchanged:

```text
dockit convert <docpack> --to docx-layout -o <output.docx>
```

## 4. Compatibility contract

`DOCPACK_VERSION` remains 4. The new data is additive and optional:

- each new table manifest entry includes `bbox`;
- stream tables may now have the same `tables/<id>.cells.json` sidecar shape
  already used by lattice tables;
- an old v4 docpack without either field remains valid;
- a stream table lacking geometry remains prose and emits no table item;
- all conversion targets other than `docx-layout` retain their behavior.

The manifest stays small: one four-number bbox is added per table, while
per-cell records remain in sidecars and are loaded only when needed.

`DocPack.table_cells()` is updated to describe geometry as optional for any
table strategy rather than lattice-only. It continues returning `None` for a
table without a sidecar.

## 5. Transient layout model

Add `src/dockit/convert/layout_ir.py`. It contains no PDF or Word imports and
accepts and returns plain dataclasses or dictionaries.

Conceptually:

```text
PageLayout
  page number, width, height, margins, fallback reason
  sections[]
    bbox, before-space, column gap
    columns[]
      bbox
      items[]: paragraph | table | image
```

Every item carries source identity:

- paragraph: source block id and the exact line records it owns;
- table: table id and the source lines it consumes, if it is a stream table;
- image: image name and bbox.

This ownership is the core no-loss invariant. A digital page line belongs to
exactly one paragraph or one accepted stream table. Lattice table content is
already excluded from prose during ingest and continues to use its existing
stub block. Positioned images occur exactly once. The IR builder validates
these invariants before returning a page.

If an invariant cannot be established, the affected stream candidate is
rejected and its text remains paragraph-owned. Ambiguous layout never consumes
content.

## 6. Section and column detection

Section detection works on the page's ordered layout items after accepted
stream-table lines have been removed from paragraph ownership.

Before those items are built, ingest handles the representation gap created by
its page-wide gutter detector. When no global gutter survives a spanning
heading or ending, repeated visual-line gaps in the central third of the page
may establish one mixed-layout gutter. At least two lines must support a common
gutter band. Colon-delimited key/value gaps neither support a gutter nor split
against one established by other lines. Lines separated by the band become
left/right word groups, including one-sided lines that remain wholly outside
the gutter; lines that cross it remain in a spanning group. Blocks between
successive spanning boundaries are persisted column-major, left then right.
If this evidence is incomplete, ingest retains its original single-column
behavior.

1. Group overlapping items into horizontal rows, top to bottom.
2. Within each row, group items separated by a clear vertical gutter.
3. Classify the row as one or two columns. More than two groups becomes one
   column for this delivery.
4. A two-column row is accepted only when both sides occupy meaningful width,
   their derived column widths differ by no more than a factor of two, and the
   gutter is wider than the configured geometric tolerance.
5. Consecutive rows with compatible column boundaries form one section.
6. A short apparent two-column band below the minimum section height folds
   back into one column.
7. While in a two-column section, a row wholly contained in one existing
   column may remain in that section with the opposite column empty.
8. A row spanning the gutter closes the two-column section and begins a
   one-column section.

The algorithm is deterministic and pure. Tolerances are named module
constants and covered at their boundary values. It supports the important
shape:

```text
full-width masthead
two-column body
full-width table or footer
```

Arbitrary three-or-more-column layouts are a non-goal. They fall back to a
single column rather than being guessed.

## 7. Stream-table acceptance and text ownership

Ingest captures `table.rows[*].cells` for both lattice and stream strategies
when pdfplumber supplies them. Each non-empty cell is converted with the
existing `_cell_record()` function, so bbox, font, and line geometry use the
same representation as lattice cells. Stream detections still do not drive
word exclusion during ingest; the current protection against false positives
is preserved.

At conversion time, a stream table is accepted only if all these checks pass:

- a positive-area table bbox exists;
- at least two non-empty rows and two columns exist;
- row and cell sidecars agree with the CSV dimensions;
- cell boxes form at least two distinct horizontal and vertical bands;
- cells stay inside the table bbox within tolerance;
- normalized tokens from page lines whose centers lie inside the bbox cover
  the table's normalized CSV tokens, and the table tokens cover those page
  tokens, at the configured high threshold;
- after that classification threshold passes, the two normalized token
  multisets are identical before prose ownership can be transferred;
- consuming those lines leaves every page line with exactly one owner.

Token comparison uses normalized token multisets, not sets, so repeated values
such as grades, dates, or numeric table entries are not accidentally ignored.
Whitespace and line-break differences are normalized; textual values are not
fuzzily corrected.

When accepted, the IR inserts a synthetic table item at the table bbox and
removes only its validated source lines from paragraph ownership. If a source
block contains lines before, inside, and after the table, the remaining
consecutive line groups become separate paragraph items with recomputed bboxes
and unchanged run content.

When rejected, the converter emits a bounded warning naming the page and table
id, then leaves all text as paragraphs. It never emits both the Word table and
its prose copy.

## 8. Microsoft Word rendering

`docx_layout.py` remains responsible for OOXML. `layout_ir.py` knows nothing
about Word.

For each PDF page, the renderer creates or reuses the page's `NEW_PAGE`
section, applies page dimensions and the page margins computed by the existing
logic, then renders each IR section:

- one-column sections use normal document flow;
- a two-column section writes a `w:cols` element with
  `w:equalWidth="0"`, explicit column widths, and the detected gutter;
- transitions inside one PDF page use continuous section breaks;
- moving from the first to the second column uses a native Word column break;
- every internal section repeats the page size and margins so inherited Word
  section properties cannot drift;
- the next PDF page begins with a page section, not an accumulation of manual
  line breaks.

Existing emitters are reused rather than forked:

- `_emit_paragraph()` for line/run-aware paragraphs;
- `_emit_table()` for lattice and accepted stream tables;
- `_emit_image()` for positioned or explicitly unplaced images;
- `_emit_kv_table()` and decoration helpers for existing special cases.

The current lattice-table border, merge, continuation, adjacency, width, and
alignment behavior is not reimplemented in the IR layer.

## 9. Controlled OCR fallback

`pages_index[].ocr_conf != null` is the authoritative page-level fallback
gate. Such a page does not run section, column, or stream-table inference,
because OCR bboxes and estimated font sizes are not precise enough to justify
those decisions.

The page is rendered with the current single-column paragraph flow:

- OCR text remains searchable and editable;
- block order and estimated font properties are preserved;
- no page-image replacement is attempted;
- a warning states that layout inference was skipped and names the page;
- later digital pages still use the enhanced path.

A digital page with no prose lines but with a real lattice table or positioned
image is not mislabeled as OCR; the manifest's OCR field, not line count,
controls the fallback.

## 10. Error handling

Document-shaped uncertainty degrades locally:

- ambiguous column geometry becomes a one-column section;
- an invalid stream table remains prose;
- missing optional v4 data disables only the feature that needs it;
- an unplaced image follows the existing end-of-page warning path;
- an OCR page uses the controlled fallback;
- a failure to establish exclusive text ownership rejects the candidate
  before any content is removed.

Programming invariants inside the pure IR builder raise assertions in tests.
At the conversion boundary, source-data problems become `warnings.warn()` so
the CLI's existing warning capture includes them in its JSON receipt.

Fatal errors remain limited to existing hard failures such as missing page
dimensions, unreadable docpacks, or unavailable `python-docx`.

## 11. Testing strategy

Development follows red-green-refactor. PDF fixtures are generated during
tests and are not committed.

Add `tests/test_layout_ir.py` for pure unit tests:

- one-column page;
- one -> two -> one column transitions;
- compatible two-column rows merge into one section;
- incompatible gutters split sections;
- full-width rows close a two-column section;
- apparent three-column content falls back to one column;
- threshold boundary tests for width ratio, gutter, and minimum height;
- accepted stream table owns each relevant line once;
- rejected stream table owns no lines;
- a mixed block is split around an accepted table without changing run text;
- repeated table tokens are counted correctly;
- IR ownership validation catches loss and duplication.

Extend `tests/test_ingest_tables.py`:

- stream-table bbox is present in the manifest;
- stream cell records are written when pdfplumber supplies geometry;
- lattice behavior is unchanged;
- unavailable stream geometry remains a valid `None` sidecar case;
- stream tables still do not exclude prose during ingest.

Extend `tests/test_ingest_digital.py` with a generated full-width/two-column/
full-width page and assert that its spanning and unequal-length column blocks
stay separate and column-major. Add a mixed key/value/real-column page to prove
aligned fields neither establish nor get divided by a genuine gutter.

Extend `tests/test_convert_docx_layout.py`:

- generated OOXML contains continuous one/two/one-column sections;
- unequal Word columns contain explicit widths and gutter;
- the renderer emits a native column break;
- accepted stream content appears once and inside a real Word table;
- rejected stream content remains paragraphs and emits a warning;
- old v4 docpacks without new optional fields still convert;
- an OCR page is single-column, retains all text, and emits the fallback
  warning;
- a mixed document enhances digital pages while falling back only its OCR
  page;
- existing key/value, lattice, image, decoration, and margin tests remain
  green.

Verification commands:

```bash
uv run pytest -q tests/test_layout_ir.py
uv run pytest -q tests/test_ingest_tables.py tests/test_convert_docx_layout.py
uv run pytest -q
```

Microsoft Word visual acceptance uses generated sample outputs outside the
repository. The review checks page count, full-width/two-column transitions,
stream-table placement, reading order, and absence of duplicated text. Binary
DOCX snapshots are not committed because Word's generated package metadata is
not stable enough for useful source control diffs.

## 12. Success criteria

The implementation is complete when:

1. No PyMuPDF, `pdf2docx`, AGPL component, or new runtime dependency is added.
2. The existing `docx-layout` CLI contract remains unchanged.
3. A generated digital fixture with a full-width heading, two-column body,
   and full-width ending becomes three native Word layout sections.
4. A validated stream table becomes a real Word table and its text occurs
   exactly once.
5. An ambiguous stream candidate stays prose and loses no text.
6. OCR pages use the controlled single-column fallback and report it.
7. Old docpack v4 inputs remain supported through feature detection.
8. All targeted tests and the full project suite pass.
9. A generated representative output opens in Microsoft Word for manual
   visual inspection.

## 13. Files in scope

Expected production changes:

- `src/dockit/convert/layout_ir.py` - pure layout model and algorithms;
- `src/dockit/convert/docx_layout.py` - IR integration and Word section
  rendering;
- `src/dockit/ingest/tables.py` - optional stream cell geometry;
- `src/dockit/ingest/__init__.py` - additive table bbox manifest field;
- `src/dockit/ingest/textlayer.py` - conservative mixed-page word grouping;
- `src/dockit/docpack.py` - strategy-neutral cell-sidecar contract.

Expected test changes:

- `tests/test_layout_ir.py`;
- `tests/test_ingest_tables.py`;
- `tests/test_ingest_digital.py`;
- `tests/test_convert_docx_layout.py`;
- generated fixture helpers in `tests/fixtures.py` when integration tests need
  them.

## 14. Non-goals

- pixel-perfect equivalence for arbitrary PDFs;
- more than two native columns;
- nested-table reconstruction;
- floating or behind-text images;
- hyperlinks, highlights, strike-through, or new shading behavior;
- header/footer promotion;
- list-style inference;
- font embedding;
- changing `docx`, `docx-exact`, HTML, JSON, searchable-PDF, or codegen output;
- adding a direct PDF-to-DOCX path that bypasses docpack.

These remain independent follow-up projects after core fidelity is measured in
Microsoft Word.
