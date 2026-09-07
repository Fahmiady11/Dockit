# DOCX Core Fidelity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve `docx-layout` fidelity for digital PDFs by reconstructing vertical one/two/one-column sections and validated stream tables as native Microsoft Word structures, while preserving every source line exactly once and using a controlled single-column fallback for OCR pages.

**Architecture:** Ingest adds only optional source facts (stream-table bbox and cell geometry) to docpack v4. A new pure `layout_ir.py` layer validates stream tables, owns/splits source lines, and detects vertical sections; `docx_layout.py` remains the only Word-aware layer and renders the IR through the existing paragraph, table, image, key/value, and decoration emitters.

**Tech Stack:** Python 3.14, pdfplumber, python-docx, pytest, fpdf2 fixtures, OOXML.

**Spec:** `docs/superpowers/specs/2026-09-07-docx-core-fidelity-design.md`

## Global Constraints

- No PyMuPDF, `pdf2docx`, Ghostscript, AGPL component, or new runtime dependency. Do not modify `pyproject.toml` or `uv.lock`.
- The source PDF is opened only during ingest. Conversion reads only docpack v4.
- `DOCPACK_VERSION` remains 4. All new persisted fields are optional and old v4 docpacks must continue to convert.
- Stream detections never exclude words during ingest. Only the converter may consume lines, and only after geometry and token validation succeeds.
- Every digital source line has exactly one owner: a paragraph item or an accepted stream-table item. Rejection leaves all candidate lines in prose.
- OCR fallback is controlled exclusively by `pages_index[].ocr_conf is not None`, never by an absence of text.
- Microsoft Word is the acceptance renderer. LibreOffice-specific behavior is outside scope.
- Preserve current lattice table, table continuation, adjacent-table, key/value, image, decoration, margin, and non-`docx-layout` behavior.
- Use the existing warning pipeline (`warnings.warn`) for local degradation. Invalid source geometry is not fatal.
- Tests follow red-green-refactor. Record the expected failure before implementation and do not weaken an assertion merely to make it pass.
- Never inspect binary DOCX output by searching the entire package for a value. Inspect the specific paragraph, table, section property, or break that owns it.

---

## File Structure

**Create:**

- `src/dockit/convert/layout_ir.py` - pure layout types, stream validation, ownership, block splitting, and section detection.
- `tests/test_layout_ir.py` - focused unit tests for deterministic layout inference.

**Modify:**

- `src/dockit/ingest/tables.py` - capture optional cell geometry for stream detections.
- `src/dockit/ingest/__init__.py` - persist table bbox in the manifest.
- `src/dockit/docpack.py` - make the table-cell sidecar contract strategy-neutral.
- `src/dockit/convert/docx_layout.py` - load inputs, build IR, emit Word section/column OOXML, and apply OCR fallback.
- `tests/test_ingest_tables.py` - additive stream geometry and no-ingest-exclusion coverage.
- `tests/test_convert_docx_exact.py` - update the stream-sidecar expectation while pinning unchanged exact-renderer behavior.
- `tests/test_convert_docx_layout.py` - native section, stream-table, compatibility, and fallback integration tests.
- `tests/fixtures.py` and `tests/conftest.py` - generated mixed-layout fixtures only if the existing fixture helpers cannot express them.

---

### Task 1: Persist optional stream-table geometry without changing ownership

**Files:**
- Modify: `src/dockit/ingest/tables.py:616-720` (`extract_tables`)
- Modify: `src/dockit/ingest/__init__.py:55-160` (`ingest` table index construction)
- Modify: `src/dockit/docpack.py:278-295` (`table_cells` contract)
- Test: `tests/test_ingest_tables.py:39-85`
- Test: `tests/test_convert_docx_exact.py:141-180,291-330`

**Interfaces:**
- Produces an optional `bbox: [x0, top, x1, bottom]` on each manifest table record.
- Produces `tables/<id>.cells.json` for either `lattice` or `stream` when `pdfplumber` provides `table.rows[*].cells`.
- `DocPack.table_cells(table_id)` stays `list[list[dict | None]] | None`; no schema or version change.

- [ ] **Step 1: Change the existing stream test to demand geometry, not conversion behavior**

In `tests/test_ingest_tables.py`, extend `test_borderless_table_is_found_by_stream`:

```python
table = pack.manifest()["tables"][0]
assert table["strategy"] == "stream"
assert len(table["bbox"]) == 4
assert table["bbox"][0] < table["bbox"][2]
assert table["bbox"][1] < table["bbox"][3]

cells = pack.table_cells(table["id"])
assert cells is not None
assert len(cells) >= 2
assert all(len(row) >= 2 for row in cells)
assert all(cell is None or "bbox" in cell for row in cells for cell in row)
```

Keep the existing assertion that stream-table text remains in page prose. It pins that ingest has not started consuming content.

- [ ] **Step 2: Replace the obsolete exact-converter sidecar assertion**

Rename `test_stream_table_writes_no_cell_bbox_sidecar` in `tests/test_convert_docx_exact.py` to `test_stream_table_sidecar_does_not_change_exact_conversion`. Assert that the sidecar exists, run `docx-exact`, and retain its existing expected grid/text behavior. Keep the separate manual-old-docpack test whose stream table has no sidecar; it proves the optional compatibility path.

- [ ] **Step 3: Run the focused tests and verify red**

```bash
uv run pytest -q tests/test_ingest_tables.py -k borderless
uv run pytest -q tests/test_convert_docx_exact.py -k stream_table
```

Expected: the ingest test fails because stream geometry is absent; the renamed exact test fails on the sidecar expectation before production code changes.

- [ ] **Step 4: Capture rows for both strategies**

In `extract_tables`, remove the strategy guard around the existing row/cell conversion. The relevant implementation should have this shape:

```python
cell_bbox = None
table_rows = getattr(table, "rows", None)
if table_rows is not None:
    bbox_rows = [list(row.cells) for row in table_rows]
    cell_bbox = [row for row, keep in zip(bbox_rows, keep_mask) if keep]
```

Continue using `_cell_record()` for every non-empty cell. Do not pass stream boxes into text-layer exclusion; the existing `strategy == "lattice"` exclusion boundary remains unchanged.

- [ ] **Step 5: Persist bbox and update the contract wording**

Add `"bbox": entry["bbox"]` to the manifest table record in `ingest/__init__.py`. Update only the `DocPack.table_cells()` docstring from lattice-specific language to optional table geometry; do not change its behavior.

- [ ] **Step 6: Run tests and commit**

```bash
uv run pytest -q tests/test_ingest_tables.py tests/test_convert_docx_exact.py
git diff --check
git add src/dockit/ingest/tables.py src/dockit/ingest/__init__.py src/dockit/docpack.py tests/test_ingest_tables.py tests/test_convert_docx_exact.py
git commit -m "feat: persist stream table geometry"
```

---

### Task 2: Add a pure one-column LayoutIR with exclusive line ownership

**Files:**
- Create: `src/dockit/convert/layout_ir.py`
- Create: `tests/test_layout_ir.py`

**Interfaces:**

```python
@dataclass(frozen=True)
class LayoutItem:
    kind: Literal["paragraph", "table", "image"]
    bbox: tuple[float, float, float, float]
    payload: dict[str, Any]
    line_indices: tuple[int, ...] = ()

@dataclass(frozen=True)
class LayoutColumn:
    bbox: tuple[float, float, float, float]
    items: tuple[LayoutItem, ...]

@dataclass(frozen=True)
class LayoutSection:
    bbox: tuple[float, float, float, float]
    columns: tuple[LayoutColumn, ...]
    gutter: float = 0.0

@dataclass(frozen=True)
class PageLayout:
    page: int
    width: float
    height: float
    sections: tuple[LayoutSection, ...]
    fallback_reason: str | None = None

def build_page_layout(
    *, page: int, width: float, height: float,
    blocks: Sequence[dict[str, Any]],
    lines: Sequence[dict[str, Any]],
    images: Sequence[dict[str, Any]] = (),
    stream_tables: Sequence[dict[str, Any]] = (),
    infer_layout: bool = True,
) -> tuple[PageLayout, tuple[str, ...]]:
    """Build and validate one page's transient layout."""

def validate_line_ownership(layout: PageLayout, line_count: int) -> None:
    """Assert that each source line is owned exactly once."""
```

`payload` carries the unchanged source record (`block`, `table`, or `image`) plus `source_block_id` where a paragraph is split. `line_indices` refer to the page's original line-array indexes and are the only ownership authority.

- [ ] **Step 1: Write one-column and ownership tests**

Add helpers in `tests/test_layout_ir.py` that construct minimal block/line records without a PDF. Cover:

- `test_one_column_layout_preserves_order_and_owns_every_line_once`
- `test_positioned_images_are_items_but_do_not_own_text_lines`
- `test_validate_line_ownership_rejects_a_missing_line`
- `test_validate_line_ownership_rejects_a_duplicate_line`

The first test must assert the exact sequence of `line_indices`, not just extracted text. For the two invariant failures, instantiate malformed `PageLayout` values directly and match `AssertionError` messages containing `missing` or `duplicate`.

- [ ] **Step 2: Run the new file and verify import failure**

```bash
uv run pytest -q tests/test_layout_ir.py
```

Expected: collection fails with `ModuleNotFoundError: dockit.convert.layout_ir`.

- [ ] **Step 3: Implement base dataclasses and builders**

Use only standard-library imports: `collections`, `dataclasses`, `re`, and `typing`. Build a mapping from block id to `(line_index, line)` pairs, create paragraph items in block order, append positioned images, sort by `(top, left, kind)`, wrap them in one page-wide section, and call `validate_line_ownership()` before returning.

The validator must use a `Counter` and report both classes independently:

```python
owned = Counter(
    index
    for section in layout.sections
    for column in section.columns
    for item in column.items
    for index in item.line_indices
)
missing = [index for index in range(line_count) if owned[index] == 0]
duplicate = [index for index, count in owned.items() if count > 1]
assert not missing, f"missing source line ownership: {missing}"
assert not duplicate, f"duplicate source line ownership: {duplicate}"
```

For `infer_layout=False`, set `fallback_reason="layout inference disabled"` and return this same one-column structure. Do not add OCR logic here; the caller supplies the policy flag.

- [ ] **Step 4: Run and commit**

```bash
uv run pytest -q tests/test_layout_ir.py
git diff --check
git add src/dockit/convert/layout_ir.py tests/test_layout_ir.py
git commit -m "feat: add page layout intermediate model"
```

---

### Task 3: Validate stream tables and transfer ownership atomically

**Files:**
- Modify: `src/dockit/convert/layout_ir.py`
- Modify: `tests/test_layout_ir.py`

**Constants and helpers:**

```python
STREAM_TOKEN_COVERAGE = 0.90
GEOMETRY_TOLERANCE_PT = 1.0

def normalize_tokens(text: str) -> Counter[str]:
    """Return case-folded Unicode word-token multiplicities."""

def accept_stream_table(
    table: dict[str, Any], lines: Sequence[dict[str, Any]]
) -> tuple[tuple[int, ...] | None, str | None]:
    """Return consumed line indexes, or a bounded rejection reason."""
```

Each `stream_tables` entry passed to `build_page_layout` contains the manifest table record plus loaded `rows` and optional `cells`. A success returns exact page line indexes; failure returns `(None, bounded reason)`.

- [ ] **Step 1: Write acceptance and rejection tests**

Cover these cases with direct dictionaries:

- `test_valid_stream_table_consumes_matching_lines_once`
- `test_repeated_tokens_are_compared_as_a_multiset`
- `test_stream_table_rejects_missing_bbox`
- `test_stream_table_rejects_one_row_or_one_column`
- `test_stream_table_rejects_dimension_mismatch`
- `test_stream_table_rejects_cells_outside_bbox`
- `test_stream_table_rejects_text_below_threshold`
- `test_rejected_stream_table_leaves_all_lines_in_paragraphs`
- `test_mixed_block_splits_before_and_after_accepted_table`

The mixed-block test must compare the original run dictionaries to the two output paragraph fragments and assert their recomputed bboxes. The repeated-token test must fail if `Counter` is replaced with `set`.

- [ ] **Step 2: Verify red**

```bash
uv run pytest -q tests/test_layout_ir.py -k stream
```

Expected: missing helpers or stream candidates being ignored.

- [ ] **Step 3: Implement strict geometry checks**

Reject unless bbox has positive area, CSV `rows` is rectangular with at least `2 x 2`, `cells` has matching dimensions, at least two non-empty horizontal and vertical bbox bands exist, and every cell lies within the table bbox plus `GEOMETRY_TOLERANCE_PT`.

Select page lines by bbox-center containment. Compare both directions using multiset intersection:

```python
matched = table_tokens & page_tokens
table_coverage = sum(matched.values()) / sum(table_tokens.values())
page_coverage = sum(matched.values()) / sum(page_tokens.values())
if min(table_coverage, page_coverage) < STREAM_TOKEN_COVERAGE:
    return None, "table/page token coverage below threshold"
```

Use `casefold()` and `re.findall(r"\w+", text, flags=re.UNICODE)`. Do not fuzzy-correct values.

- [ ] **Step 4: Implement atomic line transfer and splitting**

Evaluate candidates in `(top, left, id)` order. A candidate that overlaps already-consumed line indexes is rejected. Only after all its checks pass should indexes enter `consumed`.

For each prose block, divide unconsumed indexes into consecutive groups. Each group becomes a paragraph item with:

```python
payload={
    "block": recomputed_block,
    "source_block_id": original_block["id"],
    "lines": tuple(original_lines[index] for index in group),
}
```

The recomputed bbox is the union of the remaining line bboxes; run records are never rebuilt. Insert one table item with its consumed indexes. Rejected candidates add one warning string containing page and table id.

The table item carries the manifest record and a synthetic block compatible with the existing `_emit_table()` contract:

```python
payload={
    "table": table,
    "block": {
        "id": f"stream-{table['id']}",
        "role": "table",
        "table_id": table["id"],
        "bbox": list(table["bbox"]),
    },
}
```

- [ ] **Step 5: Mutation-check the ownership safeguards**

Temporarily change the threshold from `0.90` to `0.0`; confirm the below-threshold test fails, then restore it. Temporarily stop removing consumed lines from paragraph items; confirm the duplicate-ownership assertion fails, then restore it.

- [ ] **Step 6: Run and commit**

```bash
uv run pytest -q tests/test_layout_ir.py
git diff --check
git add src/dockit/convert/layout_ir.py tests/test_layout_ir.py
git commit -m "feat: validate and own stream table text"
```

---

### Task 4: Detect deterministic one/two-column vertical sections

**Files:**
- Modify: `src/dockit/convert/layout_ir.py`
- Modify: `tests/test_layout_ir.py`

**Constants:**

```python
COLUMN_GUTTER_MIN_PT = 12.0
COLUMN_WIDTH_RATIO_MAX = 2.0
MIN_TWO_COLUMN_HEIGHT_PT = 24.0
COLUMN_BOUNDARY_TOLERANCE_PT = 6.0
```

These values are initial policy, not persisted schema. Tests must pin equality at each accepted boundary and one value immediately outside it.

- [ ] **Step 1: Write section-shape tests**

Add exact assertions for:

- `test_full_width_then_two_columns_then_full_width_makes_three_sections`
- `test_compatible_two_column_rows_merge`
- `test_a_row_inside_one_existing_column_keeps_the_two_column_section`
- `test_incompatible_column_boundaries_split_sections`
- `test_a_gutter_spanning_row_closes_two_columns`
- `test_three_apparent_columns_fall_back_to_one`
- `test_short_two_column_band_folds_to_one`
- `test_gutter_threshold_is_inclusive`
- `test_width_ratio_threshold_is_inclusive`
- `test_minimum_section_height_is_inclusive`

Tests assert section count, column count, item assignment, explicit column bboxes, and gutter. A single flat text-order assertion is insufficient.

- [ ] **Step 2: Verify red**

```bash
uv run pytest -q tests/test_layout_ir.py -k "column or section or gutter"
```

Expected: every case still returns the Task 2 one-column section.

- [ ] **Step 3: Implement row grouping and row classification**

Create private pure helpers `_group_rows(items)`, `_classify_row(row)`, and `_compatible_columns(left, right)`. Rows are top-to-bottom groups whose vertical spans overlap. Within a row, horizontally disjoint item groups define candidates. Exactly two groups may become two columns; zero, one, or more than two groups is one column.

Accept two columns only when gutter `>= COLUMN_GUTTER_MIN_PT`, width ratio `<= COLUMN_WIDTH_RATIO_MAX`, and both widths are positive. Keep comparisons inclusive as pinned by tests.

- [ ] **Step 4: Merge compatible rows and fold short bands**

Consecutive two-column rows merge when both left/right boundaries differ by no more than `COLUMN_BOUNDARY_TOLERANCE_PT`. A row wholly inside either current column may join it with the opposite column empty. A gutter-spanning row closes the band.

After grouping, fold a two-column section with height `< MIN_TWO_COLUMN_HEIGHT_PT` to a single column and restore reading order. Never guess a three-column section.

- [ ] **Step 5: Mutation-check all three policy boundaries**

For each named constant, temporarily change the implementation comparator from inclusive to exclusive and confirm its boundary test fails. Restore before continuing.

- [ ] **Step 6: Run and commit**

```bash
uv run pytest -q tests/test_layout_ir.py
git diff --check
git add src/dockit/convert/layout_ir.py tests/test_layout_ir.py
git commit -m "feat: detect vertical Word column sections"
```

---

### Task 5: Add Microsoft Word section and native-column emission helpers

**Files:**
- Modify: `src/dockit/convert/docx_layout.py`
- Modify: `tests/test_convert_docx_layout.py`

**Helpers:**

- `_apply_page_geometry(section, page_width, page_height, margins) -> None`
- `_set_word_columns(section, widths: Sequence[float], gutter: float) -> None`
- `_add_column_break(document) -> Paragraph`

- [ ] **Step 1: Write narrow OOXML tests**

Construct a `Document()` and call each helper directly. Assert on the owning `w:sectPr/w:cols` element:

```python
cols = section._sectPr.xpath("./w:cols")[0]
assert cols.get(qn("w:num")) == "2"
assert cols.get(qn("w:equalWidth")) == "0"
assert cols.get(qn("w:space")) == str(round(gutter * 20))
assert [int(col.get(qn("w:w"))) for col in cols.xpath("./w:col")] == [
    round(width * 20) for width in widths
]
```

Also assert that switching the same section back to one column removes stale `w:col` children, and that `_add_column_break` creates a `w:br` with `w:type="column"` in the returned paragraph.

- [ ] **Step 2: Verify red**

```bash
uv run pytest -q tests/test_convert_docx_layout.py -k "word_columns or native_column_break or page_geometry"
```

Expected: helper imports fail.

- [ ] **Step 3: Implement ordered OOXML mutation**

Reuse the existing page-size/margin assignment for `_apply_page_geometry`. For columns, obtain or create the single `w:cols` child, clear only its `w:col` children and relevant attributes, then set `w:num`, `w:equalWidth`, and `w:space`. Use `OxmlElement("w:col")` and `qn()`; all dimensions are rounded once from points to twips.

For one column set `w:num="1"`, `w:equalWidth="1"`, and no child columns. Use `paragraph.add_run().add_break(WD_BREAK.COLUMN)` for the break; do not handcraft the break XML.

- [ ] **Step 4: Run and commit**

```bash
uv run pytest -q tests/test_convert_docx_layout.py -k "word_columns or native_column_break or page_geometry"
git diff --check
git add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
git commit -m "feat: emit native Word column sections"
```

---

### Task 6: Integrate LayoutIR, stream tables, and controlled OCR fallback

**Files:**
- Modify: `src/dockit/convert/docx_layout.py:1845-2083` (`to_docx_layout`)
- Modify: `tests/test_convert_docx_layout.py`
- Modify if required: `tests/fixtures.py`, `tests/conftest.py`

**Boundary contract:**
- `docx_layout.py` loads `pack.table_rows(id)` and `pack.table_cells(id)` only for page-local stream records that have a bbox.
- It calls `build_page_layout` with `infer_layout=page_index.get("ocr_conf") is None`.
- It converts returned warning strings to `warnings.warn(message, stacklevel=2)`.
- Existing emitters receive the same block/line/table/image records they receive today.

- [ ] **Step 1: Add integration tests for the enhanced digital path**

Use generated fixtures or a manually assembled docpack to cover:

- `test_one_two_one_layout_uses_continuous_sections_and_native_columns`
- `test_each_internal_section_repeats_page_size_and_margins`
- `test_accepted_stream_table_is_real_word_table_and_text_occurs_once`
- `test_rejected_stream_table_stays_in_paragraphs_and_warns`
- `test_old_v4_stream_table_without_optional_geometry_stays_prose`

For the text-once test, inspect table-cell paragraphs and body paragraphs separately: table values must occur in the expected cells and must be absent from non-table body paragraphs. For sections, assert `WD_SECTION.CONTINUOUS` transitions inside a page and a native column break between the two column flows.

- [ ] **Step 2: Add OCR and mixed-page tests**

- `test_ocr_page_uses_single_column_and_retains_all_text`
- `test_ocr_page_warning_names_the_page`
- `test_lattice_only_page_is_not_mislabeled_as_ocr`
- `test_mixed_document_enhances_digital_page_only`
- `test_next_pdf_page_starts_with_new_page_section`

Set `pages_index[].ocr_conf` explicitly in manual manifests. The no-text lattice test must keep `ocr_conf=None`; it proves line count is not the gate.

- [ ] **Step 3: Run integration tests and verify red**

```bash
uv run pytest -q tests/test_convert_docx_layout.py -k "one_two_one or stream_table or old_v4 or ocr_page or mixed_document or next_pdf_page"
```

Expected: current flat renderer has no continuous one/two/one sections, emits no validated stream table, and emits no OCR fallback warning.

- [ ] **Step 4: Load page-local IR inputs**

Add a private `_stream_table_inputs(pack, page_number, table_index)` helper. Skip any table whose strategy is not `stream`, whose page differs, or whose bbox/cell sidecar is absent. Return dictionaries with `id`, `bbox`, `rows`, `cells`, `strategy`, and `confidence`; do not mutate manifest records.

Use `source_block_id` when looking up existing key/value and decoration classifications. A split paragraph must not silently inherit a key/value transformation whose complete source block it no longer contains; fall back to `_emit_paragraph` for split fragments.

- [ ] **Step 5: Render IR sections without forking existing emitters**

For the first IR section reuse the page's current `NEW_PAGE` section. For later IR sections call `document.add_section(WD_SECTION.CONTINUOUS)`. Apply page geometry to every section, then call `_set_word_columns` with one or two explicit widths.

Render `LayoutItem.kind` as follows:

```python
if item.kind == "paragraph":
    _emit_paragraph(document, block, item.payload["lines"], column_bbox, prev_block)
elif item.kind == "table":
    _emit_table(document, pack, item.payload["block"], rules)
elif item.kind == "image":
    _emit_image(document, pack, item.payload["image"])
```

Reuse the current special-case branches before the generic paragraph call. Reset `prev_block` at a section or column boundary. In a two-column section, render left items, call `_add_column_break`, then render right items. The next PDF page must start via `WD_SECTION.NEW_PAGE`, not manual line breaks.

- [ ] **Step 6: Wire warnings and OCR policy**

Read `ocr_conf` from the manifest page index. With OCR, pass `infer_layout=False`, pass no stream candidates, and warn exactly once with page number and the phrase `single-column OCR fallback`. Digital pages continue normally. A page with no lines but `ocr_conf is None` still runs enhanced layout and may render lattice tables/images.

- [ ] **Step 7: Mutation-check integration ownership and fallback**

Temporarily render an accepted table without removing its paragraph lines; confirm the body/table exclusivity test fails. Restore. Temporarily gate OCR on `not lines`; confirm the lattice-only or mixed-page test fails. Restore.

- [ ] **Step 8: Run targeted regression tests and commit**

```bash
uv run pytest -q tests/test_layout_ir.py tests/test_ingest_tables.py tests/test_convert_docx_layout.py tests/test_convert_docx_exact.py
git diff --check
git add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py tests/fixtures.py tests/conftest.py
git commit -m "feat: render core fidelity layout in Word"
```

Only add `tests/fixtures.py` or `tests/conftest.py` if they changed.

---

### Task 7: Verify compatibility, regression safety, and Word artifact

**Files:**
- Modify if findings require it: files already in scope
- Do not commit: generated PDF/DOCX inspection artifacts

- [ ] **Step 1: Prove no forbidden dependency or version change**

```bash
git diff $(git merge-base dockit-implementation HEAD)..HEAD -- pyproject.toml uv.lock
uv run python -c "from dockit.docpack import DOCPACK_VERSION; assert DOCPACK_VERSION == 4"
```

Expected: dependency diff is empty and the assertion succeeds.

- [ ] **Step 2: Run all focused suites**

```bash
uv run pytest -q tests/test_layout_ir.py
uv run pytest -q tests/test_ingest_tables.py tests/test_convert_docx_layout.py tests/test_convert_docx_exact.py
```

Record exact pass/fail counts and warnings.

- [ ] **Step 3: Run the full project suite**

```bash
uv run pytest -q
```

Investigate any new failure with `superpowers:systematic-debugging`. Do not classify a failure as pre-existing without reproducing it on the branch point or citing the previously recorded baseline.

- [ ] **Step 4: Generate a representative inspection document outside the repository**

Create the fixture PDF and docpack under `/tmp/dockit-core-fidelity/`, then run the public CLI:

```bash
./bin/dockit ingest /tmp/dockit-core-fidelity/input.pdf -o /tmp/dockit-core-fidelity/docpack
./bin/dockit convert /tmp/dockit-core-fidelity/docpack --to docx-layout -o /tmp/dockit-core-fidelity/output.docx
```

Open `/tmp/dockit-core-fidelity/output.docx` in Microsoft Word only after requesting GUI permission. Check page count, one/two/one transitions, reading order, table placement, and duplicate text. Manual visual review supplements but does not replace automated OOXML assertions.

- [ ] **Step 5: Final diff and scope audit**

```bash
git status --short
git diff --check
git diff --stat $(git merge-base dockit-implementation HEAD)..HEAD
git log --oneline --decorate -8
```

Confirm user-owned untracked files remain untouched, only in-scope source/tests/docs changed, and no binary fixture entered Git.

- [ ] **Step 6: Commit any verification-only correction**

If verification required a correction, rerun the failing focused test plus the full suite, then commit only that correction:

```bash
git add src/dockit/convert/layout_ir.py src/dockit/convert/docx_layout.py src/dockit/ingest/tables.py src/dockit/ingest/__init__.py src/dockit/docpack.py tests/test_layout_ir.py tests/test_ingest_tables.py tests/test_convert_docx_layout.py tests/test_convert_docx_exact.py
git commit -m "fix: preserve docx fidelity compatibility"
```

If no correction was needed, do not create an empty commit.
