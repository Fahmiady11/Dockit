# Codegen Template Graphics Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Emit rules, boxes and images in codegen template mode, and stop drawing a table's lattice twice in absolute mode.

**Architecture:** A rule that `ops._cell_border` consumed for some cell's border is dropped from the page's op stream, in absolute and template mode, keyed on the rule dict's object identity. Template mode then emits the surviving rules, boxes and images as an anchored millimetre layer at the top of each page, before the flowing rows -- `Line`, `Rect` and `Image` take their own coordinates and never move the cursor, so they do not break the flow that defines the mode.

**Tech Stack:** Python 3.14, pytest, `.venv/bin/python`; PHP 8.4 + FPDF 1.86 and `pdftoppm` for the render check.

**Spec:** `docs/superpowers/specs/2026-09-09-codegen-template-graphics-design.md`

## Global Constraints

- Run everything with the project venv: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python`. Use absolute binary paths for verification commands -- the `rtk` shell wrapper has twice misreported test and diff results in this project.
- Branch is `dockit-implementation`. Commit straight to it. **Never create a git worktree.**
- **Never touch `src/dockit/convert/`.** `git diff --stat -- src/dockit/convert/` must print nothing after every commit. That tree is another engineer's active work and currently carries uncommitted changes.
- **Never edit** `README.md`, `tests/test_install.py`, `tests/test_convert_html_fidelity.py`.
- Pre-existing `html` test failures are known and out of scope -- skip them, do not fix them, do not count them as regressions.
- `flow` mode output is frozen and must stay **byte-identical**. `_flow_ops` and `emit.flow_page_ops` are not to be modified.
- pdfplumber coordinates are top-down: `bbox = [x0, top, x1, bottom]`. There is no `y0`/`y1`.
- Font size is always **points**, in both libraries, whatever unit the document was constructed with. Every other length in template mode is millimetres via `template.mm` (`round(pt * 25.4/72, 2)`).
- **Never `git add tests/` or `git add -A`.** This working tree carries
  another engineer's uncommitted `tests/test_convert_docx_layout.py`,
  `tests/test_layout_ir.py` and `src/dockit/convert/*`. Stage the exact
  files you changed, by name.
- The `src/dockit/convert/` check is COMMIT-scoped, not working-tree
  scoped: `git diff --stat <task-base> <task-head> -- src/dockit/convert/`
  must print nothing. A bare `git diff` against that path is non-empty
  for reasons no task in this plan causes, and must not be "cleaned up".
- 21 failures in `tests/test_convert_docx_layout.py` are pre-existing and
  out of scope: they also fail against the pre-change source extracted
  from `80f759f`. Do not investigate or fix them.
- Strict-assertion policy: assert equality rather than membership, assert exact counts, hand-derive every numeric expectation, and give every test a docstring naming a wrong implementation the assertion actually catches -- a claim that must be TRUE.

---

### Task 1: A fixture whose lattice is drawn as real strokes

No existing fixture has one. `fixtures.py` contains exactly two `pdf.line()` call sites and neither forms a table, while `fpdf2`'s `cell(border=1)` draws borders as **rects**, so `table_pdf`'s lattice arrives as 16 `box` ops with the table's `borders` all empty. Without this fixture there is nothing in the test corpus for rule suppression to act on.

**Files:**
- Modify: `tests/fixtures.py` (add `make_stroked_lattice_pdf` after `make_ruled_page_pdf`, which ends at line 1477)
- Modify: `tests/conftest.py` (add the `stroked_lattice_pdf` fixture next to `ruled_page_pdf` at line 220-222)
- Test: `tests/test_codegen_ops.py`

**Interfaces:**
- Consumes: `fixtures._new_pdf()` (an A4 portrait FPDF in **points** with auto page break at margin 40), `fixtures._finish(pdf, path)` (writes the PDF and pins its variable metadata for byte-determinism).
- Produces: `fixtures.make_stroked_lattice_pdf(path) -> Path` and the pytest fixture `stroked_lattice_pdf`. Tasks 3 and 4 use the pytest fixture.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_codegen_ops.py`:

```python
def test_the_stroked_lattice_fixture_gives_rules_and_bordered_cells(
        stroked_lattice_pdf, tmp_path):
    """The suppression tests need a lattice made of RULES, and no other
    fixture has one: fpdf2's `cell(border=1)` emits rects, so `table_pdf`
    yields 16 box ops and a table whose `borders` are all ''. This pins
    the fixture's own measurements -- 4 horizontal strokes at y=100, 124,
    148, 172 and 4 vertical at x=60, 180, 300, 420, giving 8 rules and 9
    cells that each name all four edges.
    Catches: a fixture whose grid ingest reads as boxes (borders all ''),
    or whose strokes merge into fewer than 8 rules."""
    from dockit.ingest import ingest
    ingest(stroked_lattice_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]
    assert entry["strategy"] == "lattice"
    assert pack.table_rows(entry["id"]) == [["Kode", "Nama", "Nilai"],
                                            ["A1", "Satu", "90"],
                                            ["A2", "Dua", "85"]]

    graphics, _ = ops.graphic_ops(pack, 1)
    rules = [op for op in graphics if op["op"] == "rule"]
    assert len(rules) == 8
    assert len([op for op in graphics if op["op"] == "box"]) == 0
    assert sorted((op["dir"], op["x"], op["y"]) for op in rules) == [
        ("h", 60.0, 100.0), ("h", 60.0, 124.0),
        ("h", 60.0, 148.0), ("h", 60.0, 172.0),
        ("v", 60.0, 100.0), ("v", 180.0, 100.0),
        ("v", 300.0, 100.0), ("v", 420.0, 100.0)]

    built, warnings = ops.table_ops(pack, entry, rules)
    assert warnings == []
    assert built[0]["borders"] == [["LTRB", "LTRB", "LTRB"],
                                   ["LTRB", "LTRB", "LTRB"],
                                   ["LTRB", "LTRB", "LTRB"]]
    assert built[0]["widths"] == [120.0, 120.0, 120.0]
    assert built[0]["heights"] == [24.0, 24.0, 24.0]
    assert built[0]["tops"] == [100.0, 124.0, 148.0]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_codegen_ops.py::test_the_stroked_lattice_fixture_gives_rules_and_bordered_cells -v`

Expected: FAIL with `fixture 'stroked_lattice_pdf' not found`.

- [ ] **Step 3: Add the fixture builder**

In `tests/fixtures.py`, immediately after `make_ruled_page_pdf` (which ends with `return _finish(pdf, path)` at line 1477):

```python
def make_stroked_lattice_pdf(path) -> Path:
    """A 3x3 table whose grid is drawn as real LINE STROKES.

    Exists because every other table fixture draws its lattice through
    `cell(border=1)`, which fpdf2 emits as one rect per cell -- so ingest
    records boxes, `_cell_border` (which inspects rules only) consumes
    nothing, and the table op's `borders` come out empty. That shape
    cannot exercise rule suppression at all.

    The real documents are the other way round: `dp_tes` page 1 carries 52
    rules of which 50 are cell borders. This fixture reproduces that shape
    at a size whose numbers can be checked by hand -- 4 horizontal strokes
    and 4 vertical, one per grid line, drawn whole rather than fragmented
    (`make_ruled_page_pdf` is the fixture that exercises merge_collinear).

    Text is placed with `set_xy` + `cell` INSIDE the grid so pdfplumber's
    lattice strategy finds a cell for each of the 9 positions; the words
    are then excluded from the prose stream, leaving the page a single
    `role == "table"` block and no `run` ops.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 10)
    pdf.set_line_width(0.6)
    xs = (60.0, 180.0, 300.0, 420.0)
    ys = (100.0, 124.0, 148.0, 172.0)
    for y in ys:
        pdf.line(xs[0], y, xs[-1], y)
    for x in xs:
        pdf.line(x, ys[0], x, ys[-1])
    data = [["Kode", "Nama", "Nilai"],
            ["A1", "Satu", "90"],
            ["A2", "Dua", "85"]]
    for r, row in enumerate(data):
        for c, value in enumerate(row):
            pdf.set_xy(xs[c] + 4, ys[r] + 6)
            pdf.cell(0, 12, value)
    return _finish(pdf, path)
```

- [ ] **Step 4: Add the pytest fixture**

In `tests/conftest.py`, after the `ruled_page_pdf` fixture (lines 220-222):

```python
@pytest.fixture
def stroked_lattice_pdf(tmp_path):
    return fixtures.make_stroked_lattice_pdf(tmp_path / "stroked_lattice.pdf")
```

- [ ] **Step 5: Run test to verify it passes**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_codegen_ops.py::test_the_stroked_lattice_fixture_gives_rules_and_bordered_cells -v`

Expected: PASS.

- [ ] **Step 6: Confirm no other test moved**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_fixtures.py tests/test_codegen_ops.py -q`

Expected: all pass. A new fixture builder must not disturb the existing ones.

- [ ] **Step 7: Commit**

```bash
git add tests/fixtures.py tests/conftest.py tests/test_codegen_ops.py
git commit -m "test: add a fixture whose lattice is drawn as line strokes

Every existing table fixture draws its grid with cell(border=1), which
fpdf2 emits as one rect per cell -- so ingest records boxes, _cell_border
consumes nothing, and the table op's borders come out empty. That shape
cannot exercise rule suppression. The real documents are the opposite: 50
of dp_tes page 1's 52 rules are cell borders.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_014mYfZG1JQTz7aUg9ezAjVp"
```

---

### Task 2: `consumed_rules` -- the inverse of `_cell_border`

**Files:**
- Modify: `src/dockit/codegen/ops.py:285-300` (`_cell_border`, currently at line 285)
- Test: `tests/test_codegen_ops.py`

**Interfaces:**
- Consumes: `ops._rule_covers(rule, segment)` (existing, unchanged: `segment` is `(ax, ay, bx, by)`; compares against `BORDER_TOL = 1.0`), `geometry.to_rect(bbox) -> (x, y, width, height)`.
- Produces:
  - `ops._cell_edges(cell) -> tuple[tuple[str, tuple[float, float, float, float]], ...]` -- the four `(code, segment)` pairs in `L`, `T`, `R`, `B` order.
  - `ops.consumed_rules(cells, rules) -> list[int]` -- sorted indices into `rules`. `cells` is `pack.table_cells(id)`'s return value: a list of rows of cell dicts, or `None`, possibly containing `None` cells. Task 3 calls this.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_ops.py`:

```python
def test_consumed_rules_reports_the_indices_of_rules_drawn_as_borders():
    """Suppression needs the inverse of `_cell_border`: not which edges a
    cell draws, but which rules those edges consumed. One cell at
    (40, 200)-(140, 220) with a rule along its top and a rule 60pt below
    it that touches nothing: index 0 is consumed, index 1 is not.
    Catches: returning the rules themselves (unhashable dicts, and useless
    for identity removal), and returning every rule handed in."""
    cells = [[_cell(40.0, 200.0, 140.0, 220.0)]]
    rules = [{"op": "rule", "x": 40.0, "y": 200.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"},
             {"op": "rule", "x": 40.0, "y": 280.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"}]
    assert ops.consumed_rules(cells, rules) == [0]


def test_consumed_rules_reports_a_rule_shared_by_two_cells_once():
    """The horizontal rule at y=220 is the bottom edge of the upper cell
    AND the top edge of the lower one. It must be reported once, or the
    warning count would say 3 rules for a 2-rule page.
    Catches: collecting into a list instead of a set."""
    cells = [[_cell(40.0, 200.0, 140.0, 220.0)],
             [_cell(40.0, 220.0, 140.0, 240.0)]]
    rules = [{"op": "rule", "x": 40.0, "y": 220.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"}]
    assert ops.consumed_rules(cells, rules) == [0]


def test_consumed_rules_is_empty_without_cell_geometry():
    """`pack.table_cells` returns None for a pack with no captured cell
    geometry, and `table_ops` then takes the `_uniform_table` path, which
    never consults `rules` and so draws no borders from them. Consuming a
    rule there would delete a line nothing redraws.
    Catches: iterating None (TypeError), and reporting consumption on the
    uniform fallback path."""
    rules = [{"op": "rule", "x": 40.0, "y": 200.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"}]
    assert ops.consumed_rules(None, rules) == []
    assert ops.consumed_rules([], rules) == []
    assert ops.consumed_rules([[None, None]], rules) == []


def test_cell_edges_names_the_four_segments_in_ltrb_order():
    """`_cell_border` builds its string by concatenating these codes, so
    the order IS the output order -- 'LTRB', never 'TLBR'. Segments are
    (ax, ay, bx, by) in pdfplumber's top-down space.
    Catches: reordering the pairs, and emitting a bottom edge at `top`
    instead of `top + height`."""
    assert ops._cell_edges(_cell(40.0, 200.0, 140.0, 220.0)) == (
        ("L", (40.0, 200.0, 40.0, 220.0)),
        ("T", (40.0, 200.0, 140.0, 200.0)),
        ("R", (140.0, 200.0, 140.0, 220.0)),
        ("B", (40.0, 220.0, 140.0, 220.0)))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_codegen_ops.py -k "consumed_rules or cell_edges" -v`

Expected: 4 FAIL with `AttributeError: module 'dockit.codegen.ops' has no attribute 'consumed_rules'` / `'_cell_edges'`.

- [ ] **Step 3: Replace `_cell_border` with the shared edge helper**

In `src/dockit/codegen/ops.py`, replace the whole existing `_cell_border` function:

```python
def _cell_border(cell, rules) -> str:
    """The subset of "LTRB" whose edges have a rule along them."""
    x, y, width, height = geometry.to_rect(cell["bbox"])
    edges = ""
    for code, segment in (("L", (x, y, x, y + height)),
                          ("T", (x, y, x + width, y)),
                          ("R", (x + width, y, x + width, y + height)),
                          ("B", (x, y + height, x + width, y + height))):
        if any(_rule_covers(rule, segment) for rule in rules):
            edges += code
    return edges
```

with:

```python
def _cell_edges(cell) -> tuple[tuple[str, tuple[float, float, float, float]], ...]:
    """A cell's four ("L"/"T"/"R"/"B", segment) pairs, in that order.

    The single definition of a cell's edge geometry. `_cell_border` asks
    which edges have a rule along them; `consumed_rules` asks which rules
    lie along an edge. They must agree on the segments exactly -- a rule
    suppressed without its edge being drawn is a line that vanishes from
    the output -- so neither computes them itself.

    Segments are `(ax, ay, bx, by)` in pdfplumber's top-down space, which
    is what `_rule_covers` expects.
    """
    x, y, width, height = geometry.to_rect(cell["bbox"])
    return (("L", (x, y, x, y + height)),
            ("T", (x, y, x + width, y)),
            ("R", (x + width, y, x + width, y + height)),
            ("B", (x, y + height, x + width, y + height)))


def _cell_border(cell, rules) -> str:
    """The subset of "LTRB" whose edges have a rule along them."""
    return "".join(code for code, segment in _cell_edges(cell)
                   if any(_rule_covers(rule, segment) for rule in rules))


def consumed_rules(cells, rules: list[dict]) -> list[int]:
    """Indices into `rules` of every rule drawn as one of `cells`' borders.

    The inverse of `_cell_border`, over the same `_cell_edges` segments and
    the same `_rule_covers` predicate, so a rule reported here is exactly a
    rule some cell already draws. `common._absolute_ops` drops those from
    the page's op stream: emitting them as `Line` calls as well draws the
    lattice twice -- 50 of `dp_tes` page 1's 52 rules, and all 14 of
    `dp_tes3` page 1's.

    Indices, not the dicts: rule dicts are unhashable, and the caller
    removes by object identity, for which an index into the list it already
    holds is the direct answer.

    `cells` is `pack.table_cells(...)`'s return value -- `None` when the
    pack captured no cell geometry, and possibly holding `None` cells. Both
    yield `[]`, which is correct rather than merely safe: without cell
    geometry `table_ops` takes the `_uniform_table` path, which never
    consults `rules`, so nothing it emits would redraw a suppressed rule.
    """
    if not cells:
        return []
    return sorted({index for row in cells for cell in row if cell
                   for _code, segment in _cell_edges(cell)
                   for index, rule in enumerate(rules)
                   if _rule_covers(rule, segment)})
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_codegen_ops.py -v`

Expected: all pass, including the pre-existing `test_table_ops_derives_cell_borders_from_coincident_rules` (asserts `"LT"`) and `test_table_ops_gives_no_borders_when_the_page_has_no_rules` (asserts `""`) -- the rewritten `_cell_border` must be behaviour-identical.

- [ ] **Step 5: Commit**

```bash
git add src/dockit/codegen/ops.py tests/test_codegen_ops.py
git commit -m "feat: report which rules a table draws as cell borders

_cell_border answers which of a cell's edges have a rule along them.
Suppression needs the inverse -- which rules those edges consumed -- and
the two must agree on the segments exactly, or a rule gets suppressed
without its edge being drawn. Both now read _cell_edges.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_014mYfZG1JQTz7aUg9ezAjVp"
```

---

### Task 3: Suppress table-owned rules in absolute and template mode

**Files:**
- Modify: `src/dockit/codegen/common.py:78-124` (`_absolute_ops`)
- Test: `tests/test_codegen_ops.py`

**Interfaces:**
- Consumes: `ops.consumed_rules(cells, rules) -> list[int]` from Task 2; the `stroked_lattice_pdf` pytest fixture from Task 1; `pack.table_cells(id)`; `pack.write_page_graphics(n, {"rules": [...], "boxes": [...]})` (a rule sidecar entry is `{"bbox": [x0, top, x1, bottom], "width": float, "dir": "h"|"v"}`).
- Produces: `_absolute_ops` returns the same `(ops, warnings)` tuple, with consumed rules absent from the ops and one warning per table that consumed any. Both `mode="absolute"` and `mode="template"` reach it -- `build_ir` calls `_absolute_ops` for every mode that is not `flow`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_codegen_ops.py`:

```python
def test_a_tables_own_rules_are_not_emitted_separately(stroked_lattice_pdf,
                                                       tmp_path):
    """The lattice must be drawn once. The fixture's 8 strokes are all
    consumed as the 9 cells' 'LTRB' borders, so absolute mode emits zero
    Line ops -- on `dp_tes` page 1 this is 50 of 52 rules, which the
    template phase's final review recorded as F5 and left standing.
    Catches: emitting both halves (8 rule ops survive), and suppressing so
    hard the borders go too (borders would stop being 'LTRB')."""
    from dockit.ingest import ingest
    ingest(stroked_lattice_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    manifest = pack.manifest()
    page_ops, warnings = common._absolute_ops(pack, 1, manifest["tables"])
    assert [op["op"] for op in page_ops] == ["table"]
    assert page_ops[0]["borders"] == [["LTRB", "LTRB", "LTRB"],
                                      ["LTRB", "LTRB", "LTRB"],
                                      ["LTRB", "LTRB", "LTRB"]]
    assert warnings == ["table p0001_t01: 8 rules drawn as cell borders; "
                        "not emitted separately"]


def test_suppression_reaches_template_mode_too(stroked_lattice_pdf, tmp_path):
    """The user's call was to suppress in BOTH modes. `build_ir` routes
    template through `_absolute_ops`, so this pins that the routing is not
    special-cased back out.
    Catches: gating suppression on `mode == "absolute"`."""
    from dockit.ingest import ingest
    ingest(stroked_lattice_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    for mode in ("absolute", "template"):
        ir = common.build_ir(pack, mode=mode)
        kinds = [op["op"] for page in ir["pages"] for op in page["ops"]]
        assert kinds == ["table"], mode


def test_flow_mode_is_untouched_by_suppression(stroked_lattice_pdf, tmp_path):
    """`_flow_ops` never emitted a rule, so its frozen output cannot move.
    Stated as a test rather than assumed, because the suppression code sits
    in the function flow mode does NOT call.
    Catches: routing flow through `_absolute_ops` -- the "unify the modes"
    refactor. Measured: that mutation turns page 1's op kinds into
    ['box', 'image', 'rule', 'run', 'table'], so the equality below fails at
    once. (An earlier draft of this docstring claimed it catches a filter
    placed in `build_ir`. It does not: flow's stream carries only `text` and
    `table` ops -- measured `['table', 'text']` on both reference documents --
    so `rules` is empty, `consumed_rules` returns [], and neither assertion
    can move. The test still earns its place as a frozen-output pin.)"""
    from dockit.ingest import ingest
    ingest(stroked_lattice_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    assert [op["op"] for page in ir["pages"] for op in page["ops"]] == ["table"]
    assert [w for w in ir["warnings"] if "cell borders" in w] == []


def test_boxes_are_never_suppressed(table_pdf, tmp_path):
    """The containment-regression guard. fpdf2 draws cell(border=1) as one
    rect per cell, so this fixture's lattice arrives as 16 BOX ops while
    the table's own borders come out all '' -- those boxes are the only
    thing drawing the grid. A containment rule ("inside the table's bbox")
    would delete all 16 and leave a table with no lines at all.
    Catches: suppressing by bbox containment, and extending suppression
    from rules to boxes."""
    from dockit.ingest import ingest
    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    manifest = pack.manifest()
    page_ops, warnings = common._absolute_ops(pack, 1, manifest["tables"])
    assert len([op for op in page_ops if op["op"] == "box"]) == 16
    table = [op for op in page_ops if op["op"] == "table"][0]
    assert table["borders"] == [["", "", "", ""], ["", "", "", ""],
                                ["", "", "", ""], ["", "", "", ""]]
    assert [w for w in warnings if "cell borders" in w] == []


def test_a_skipped_tables_rules_are_still_emitted(tmp_path):
    """A table flagged `low_token_reality` is not emitted, so nothing
    redraws its edges -- suppressing its rules would delete lines that are
    on the page and drawn by no one. Two rules along the single cell's top
    and left, on a pack whose table is suspect.
    Catches: collecting consumed rules before the skip check, or from
    `entries` rather than from the tables actually emitted."""
    rows = [["A"]]
    pack, entry = _table_pack(tmp_path, rows,
                              [[_cell(40.0, 200.0, 140.0, 220.0)]],
                              name="skipped")
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [40.0, 200.0, 140.0, 200.0], "width": 1.0, "dir": "h"},
        {"bbox": [40.0, 200.0, 40.0, 220.0], "width": 1.0, "dir": "v"}],
        "boxes": []})
    entry["suspect"] = "low_token_reality"
    page_ops, warnings = common._absolute_ops(pack, 1, [entry])
    assert [op["op"] for op in page_ops] == ["rule", "rule"]
    assert [w for w in warnings if "cell borders" in w] == []


def test_the_suppression_warning_is_singular_for_one_rule(tmp_path):
    """A receipt reading "1 rules" is the kind of thing the strict-
    assertion policy exists to stop.
    Catches: an unconditional plural."""
    rows = [["A"]]
    pack, entry = _table_pack(tmp_path, rows,
                              [[_cell(40.0, 200.0, 140.0, 220.0)]],
                              name="one_rule")
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [40.0, 200.0, 140.0, 200.0], "width": 1.0, "dir": "h"}],
        "boxes": []})
    _, warnings = common._absolute_ops(pack, 1, [entry])
    assert warnings == ["table p0001_t01: 1 rule drawn as cell borders; "
                        "not emitted separately"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_codegen_ops.py -k "own_rules or suppress or skipped_tables or never_suppressed or untouched_by" -v`

Expected: the suppression tests FAIL (rule ops still present, no warning); `test_boxes_are_never_suppressed`, `test_a_skipped_tables_rules_are_still_emitted` and `test_flow_mode_is_untouched_by_suppression` PASS already -- they are regression guards for behaviour that must not change.

- [ ] **Step 3: Add suppression to `_absolute_ops`**

In `src/dockit/codegen/common.py`, the loop currently ends:

```python
        if skip:
            continue
        table, table_warnings = ops.table_ops(pack, entry, rules)
        built.extend(table)
        warnings.extend(table_warnings)

    return geometry.order_ops(built), warnings
```

Replace that tail with:

```python
        if skip:
            continue
        table, table_warnings = ops.table_ops(pack, entry, rules)
        built.extend(table)
        warnings.extend(table_warnings)
        # Collected AFTER the skip checks, and per emitted table: a table
        # nobody draws leaves its rules to be drawn as rules, or the lines
        # disappear from the page entirely.
        taken = ops.consumed_rules(pack.table_cells(entry["id"]), rules)
        if taken:
            consumed.update(taken)
            warnings.append(
                f"table {entry['id']}: {len(taken)} rule"
                f"{'' if len(taken) == 1 else 's'} drawn as cell borders; "
                "not emitted separately")

    # By object identity, not by value: `graphic_ops` builds each rule dict
    # once per page and hands those same objects to `table_ops`, while two
    # rules on one page can be geometrically identical -- dropping by value
    # would take a rule no table draws along with the one it does.
    if consumed:
        owned = {id(rules[index]) for index in consumed}
        built = [op for op in built if id(op) not in owned]

    return geometry.order_ops(built), warnings
```

and declare the accumulator with the other locals, immediately after the `skip_tables = ...` line:

```python
    consumed: set[int] = set()
```

Extend the function's own docstring -- it has none today, so add one above `warnings: list[str] = []`:

```python
    """One page's placed ops, with each table's own rules drawn once.

    A rule that some emitted table takes as a cell border is removed from
    the stream: `emit.page_ops` would otherwise draw it as a `Line` and the
    `Cell` border would draw it again. Absolute and template mode both
    arrive here -- `build_ir` routes every non-`flow` mode through this
    function -- so the two modes cannot disagree about who owns a rule.
    `flow` never calls this and never emitted a rule.
    """
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_codegen_ops.py tests/test_codegen_fpdf.py tests/test_codegen_tcpdf.py tests/test_codegen_template.py -q`

Expected: the six new tests pass. **Some pre-existing absolute-mode tests that count `Line` calls or op kinds are expected to fail here** -- the spec accounts for this in §4 ("absolute mode output changes"). For each failure: re-derive the expected number by hand from the fixture's geometry, update the expectation, and note in the commit message which test moved and from what to what. Do not delete a failing assertion.

- [ ] **Step 5: Verify against the real documents**

Run:

```bash
/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python - <<'PY'
import sys, collections
sys.path.insert(0, "/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/src")
SP = "/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad"
from dockit.docpack import DocPack
from dockit.codegen import common
for name in ("dp_tes", "dp_tes3", "dp_tes4"):
    ir = common.build_ir(DocPack.open(f"{SP}/{name}"), mode="absolute")
    for page in ir["pages"]:
        print(name, "p%d" % page["n"],
              dict(collections.Counter(op["op"] for op in page["ops"])))
PY
```

Expected, hand-derived from the pre-change measurements in the spec's §2.1:

- `dp_tes p1`: `{'box': 2, 'rule': 2, 'image': 1, 'run': 23, 'table': 1}` -- was 52 rules, 50 consumed.
- `dp_tes3 p1`: `{'run': 13, 'image': 1, 'table': 1}` -- was 14 rules, all 14 consumed, so the key is gone entirely.
- `dp_tes3 p2`: `{'box': 1, 'rule': 16, 'run': 12}` -- unchanged, that page has no table.
- `dp_tes4 p1`: `{'run': 23}`; `p2`: `{}` -- unchanged, no graphics at all.

If any count differs, stop and reconcile before committing.

- [ ] **Step 6: Confirm the Word tree is untouched**

Run: `/usr/bin/git diff --stat -- src/dockit/convert/`

Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add src/dockit/codegen/common.py tests/test_codegen_ops.py
git commit -m "fix: draw a table's own rules once, not twice

50 of dp_tes page 1's 52 rules, and all 14 of dp_tes3 page 1's, are
already painted as the table's per-cell 'LTRB' borders. Absolute mode
emitted them as Line calls as well -- the double-draw the template
phase's final review recorded as F5. They are now dropped from the op
stream, by object identity, in absolute and template mode.

Only rules, and only rules some EMITTED table consumed: a skipped table
leaves its rules to be drawn as rules, and boxes are never suppressed
because a fixture lattice arrives as one rect per cell with the table's
borders empty.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_014mYfZG1JQTz7aUg9ezAjVp"
```

---

### Task 4: The anchored graphics layer in template mode

**Files:**
- Modify: `src/dockit/codegen/template.py` (add `GRAPHIC_KINDS`, `GRAPHIC_HEADER`, `_graphic_lines`; call it in `generate`)
- Modify: `src/dockit/codegen/common.py:281,289-306` (delete `DROPPED_KINDS` and `_dropped_op_warnings`) and `:68` (its call site)
- Modify: `src/dockit/cli.py:338-339` (`emits_images`)
- Test: `tests/test_codegen_template.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `template.mm(pt) -> float` and `template._num(value) -> str` (existing, both in `template.py`); `emit.php_string(text) -> str`; `geometry.rgb(color) -> (int, int, int)`; the op dicts built by `ops.graphic_ops` (`rule`: `x`, `y`, `w`, `h`, `width`, `dir`; `box`: `x`, `y`, `w`, `h`, `width`, `stroke`, `fill`) and `ops.image_ops` (`image`: `name`, `x`, `y`, `w`, `h`).
- Produces: `template._graphic_lines(page: dict) -> list[str]` -- PHP lines, empty for a page with no graphics.

- [ ] **Step 1: Write the failing tests**

In `tests/test_codegen_template.py`, **replace** the two existing tests
`test_dropped_non_text_ops_are_reported_per_kind_with_a_count` and
`test_a_dropped_image_is_reported_and_absolute_mode_is_silent` with:

```python
def test_rules_and_boxes_are_emitted_in_millimetres(tmp_path, ruled_page_pdf):
    """The whole point of the change: template mode used to drop these and
    warn. The fixture's box is at (340, 120, 120, 80)pt and its rules at
    y=120, 140 (vertical), 278 and 280 -- 0.6pt line width. Divide by
    72/25.4: the box lands at 119.94, 42.33 sized 42.33 x 28.22 and the
    width becomes 0.21mm.

    An endpoint is converted from the SUM of points, never added after
    conversion: mm(60)+mm(240) is 105.84 while mm(300) is 105.83, and
    absolute mode already converts the sum.

    Catches: emitting the ops in points (a 0.6mm-wide line, 3x too thick,
    and a box 2.8x too far right), adding converted endpoints, and
    dropping the ops as before."""
    from dockit.ingest import ingest
    ingest(ruled_page_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    php = template.generate(ir)
    assert "$pdf->SetLineWidth(0.21);" in php
    assert "$pdf->Rect(119.94, 42.33, 42.33, 28.22, 'D');" in php
    assert php.count("$pdf->Line(") == 4
    assert "$pdf->Line(21.17, 42.33, 105.83, 42.33);" in php
    assert "$pdf->Line(21.17, 49.39, 21.17, 91.72);" in php
    assert "$pdf->Line(21.17, 98.07, 105.83, 98.07);" in php
    assert "$pdf->Line(21.17, 98.78, 105.83, 98.78);" in php
    assert [w for w in ir["warnings"] if "dropped" in w] == []


def test_an_image_is_emitted_with_a_dir_relative_path(tmp_path,
                                                      masthead_image_pdf):
    """The masthead logo, at (200, 10) sized 120x56 pt -> 70.56, 3.53,
    42.33, 19.76 mm. The path is __DIR__-relative because `dockit codegen`
    copies the docpack's images/ directory next to the .php.
    Catches: an absolute or docpack-relative path (broken the moment the
    .php is moved), and points instead of millimetres."""
    from dockit.ingest import ingest
    ingest(masthead_image_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    php = template.generate(ir)
    assert ("$pdf->Image(__DIR__ . '/images/p0001_i01.png', 70.56, 3.53, "
            "42.33, 19.76);") in php


def test_graphics_precede_the_first_row_and_stay_cursor_free(tmp_path,
                                                             ruled_page_pdf):
    """`geometry.order_ops` puts graphics in a background layer so a filled
    box cannot paint over the text it frames, and template mode must keep
    that: every graphic before the first Cell. And the mode's defining rule
    still holds -- Line/Rect/Image take their own coordinates and never
    move the cursor, so no SetXY/SetX is needed or allowed.
    Catches: appending graphics after the rows (a filled box would hide
    them), and reaching for SetXY to place them."""
    from dockit.ingest import ingest
    ingest(ruled_page_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    php = template.generate(ir)
    assert "SetXY" not in php
    assert "SetX(" not in php
    assert php.index("$pdf->Rect(") < php.index("$pdf->Cell(")
    assert php.index("$pdf->Line(") < php.index("$pdf->Cell(")
    assert php.index("$pdf->AddPage(") < php.index("$pdf->Rect(")


def test_a_page_without_graphics_gets_no_layer_at_all(tmp_path, text_pdf):
    """A page of pure prose must not gain a header comment for an empty
    layer -- template output is meant to be hand-edited, and a comment
    announcing a block that is not there is noise. `text_pdf` is the
    graphics-free fixture: two pages, 3 runs then 2, and no rule, box or
    image on either.
    Catches: emitting GRAPHIC_HEADER unconditionally."""
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    assert [op["op"] for page in ir["pages"] for op in page["ops"]] == [
        "run", "run", "run", "run", "run"]
    php = template.generate(ir)
    assert "anchored layer" not in php
    assert "$pdf->Line(" not in php
    assert "$pdf->Rect(" not in php
    assert "$pdf->Image(" not in php


def test_no_receipt_claims_an_op_was_dropped(tmp_path, ruled_page_pdf):
    """`DROPPED_KINDS` and `_dropped_op_warnings` existed only because
    template mode discarded these ops. It emits them now, so a receipt
    still saying "dropped" would be a lie about the generated file.
    Catches: leaving the warning in place beside the new emission."""
    from dockit.ingest import ingest
    ingest(ruled_page_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    assert [w for w in ir["warnings"] if "dropped" in w] == []
    assert not hasattr(common, "DROPPED_KINDS")
    assert not hasattr(common, "_dropped_op_warnings")
```

`masthead_image_pdf` and `text_pdf` are both existing pytest fixtures in
`tests/conftest.py` (lines 242-243 and 11-13); no new fixture is needed in
this task beyond Task 1's.

In `tests/test_cli.py`, **replace the whole existing test**
`test_codegen_template_mode_does_not_copy_the_images_directory` (lines
355-382) -- it asserts the behaviour this task reverses -- with its
inverse. Same fixture, same shape, opposite expectation:

```python
def test_codegen_template_mode_copies_the_images_directory(image_pdf,
                                                           tmp_path,
                                                           capsys):
    """Template mode now emits Image() calls, so the PNG has to sit beside
    the .php or PHP fails at run time. This test previously asserted the
    opposite, correctly: the copy was skipped BECAUSE the generator
    dropped every image op.
    Catches: leaving `args.mode != "template"` in the condition, which
    would emit a .php referencing an images/ tree that was never copied.
    Asserted against the absolute run on the same docpack, which must
    still copy."""
    import json
    from dockit.cli import main

    main(["ingest", str(image_pdf), "-o", str(tmp_path / "dp")])
    capsys.readouterr()
    out = tmp_path / "tpl" / "out.php"
    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "template", "-o", str(out)])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert (out.parent / "images").is_dir()
    assert any(p.suffix == ".png" for p in (out.parent / "images").iterdir())
    assert str(out.parent / "images") in receipt["out"]
    assert "$pdf->Image(__DIR__ . '/images/" in out.read_text(encoding="utf-8")

    absolute = tmp_path / "abs" / "out.php"
    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "absolute", "-o", str(absolute)])
    capsys.readouterr()
    assert (absolute.parent / "images").is_dir()
```

The neighbouring `test_codegen_copies_the_images_directory_next_to_the_php`
(absolute mode, lines 337-352) is unchanged and must keep passing.

- [ ] **Step 2: Run tests to verify they fail**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_codegen_template.py tests/test_cli.py -k "graphic or millimetres or dir_relative or dropped or images_directory" -v`

Expected: FAIL -- no `Line`/`Rect`/`Image` in template output, `DROPPED_KINDS` still present, no `images/` copied.

- [ ] **Step 3: Add the graphics layer to `template.py`**

Change the import line at the top of `src/dockit/codegen/template.py` from:

```python
from . import rows
```

to:

```python
from . import geometry, rows
```

Then, after `ALIGN_CODE` (line 24), add:

```python
# `geometry.order_ops` builds a background layer of exactly these kinds and
# sorts it ahead of the content ops. Named here so the filter below tracks
# that definition instead of restating it as a literal tuple in two places.
GRAPHIC_KINDS = geometry.GRAPHIC_OPS + ("image",)

GRAPHIC_HEADER = [
    "// --- anchored layer: absolute mm coordinates, does NOT flow with",
    "// the rows below. Line/Rect/Image take their own coordinates and",
    "// never move the cursor, so drawing them here is safe -- but they",
    "// also never re-position when a bound value changes length. That is",
    "// correct for a masthead or a footer outline; a rule that must",
    "// follow the text belongs in the flow, placed by hand.",
]
```

and after `_config_block` (which ends at line 81), add:

```python
def _graphic_lines(page: dict) -> list[str]:
    """The page's boxes, rules and images at their own mm coordinates.

    Filtered from `page["ops"]`, never re-sorted: `geometry.order_ops`
    already placed every graphic ahead of the content ops and every box
    ahead of every rule, so a filled box cannot paint over the text it
    frames. Preserving that order is the whole reason to filter.

    Line width is converted like any other length. FPDF's own default is
    0.567pt, which is 0.2mm in a mm-unit document, so passing an
    unconverted 0.567 would draw a line nearly three times too thick. The
    last graphic's width stays in effect for whatever follows, exactly as
    `emit._State` leaves it in absolute mode.

    A rule's far endpoint is converted from the SUM in points --
    `mm(x + w)`, not `mm(x) + mm(w)`. On the reference fixture those give
    105.83 and 105.84; absolute mode adds in points too.
    """
    graphics = [op for op in page["ops"] if op["op"] in GRAPHIC_KINDS]
    if not graphics:
        return []

    out = list(GRAPHIC_HEADER)
    width = None
    for op in graphics:
        kind = op["op"]
        if kind == "rule":
            value = mm(op["width"])
            if value != width:
                width = value
                out.append(f"$pdf->SetLineWidth({_num(value)});")
            if op["dir"] == "h":
                out.append(
                    f"$pdf->Line({_num(mm(op['x']))}, {_num(mm(op['y']))}, "
                    f"{_num(mm(op['x'] + op['w']))}, {_num(mm(op['y']))});")
            else:
                out.append(
                    f"$pdf->Line({_num(mm(op['x']))}, {_num(mm(op['y']))}, "
                    f"{_num(mm(op['x']))}, {_num(mm(op['y'] + op['h']))});")
        elif kind == "box":
            style = ("DF" if op["stroke"] and op["fill"]
                     else "F" if op["fill"] else "D")
            if op["fill"]:
                red, green, blue = geometry.rgb(op["fill"])
                out.append(f"$pdf->SetFillColor({red}, {green}, {blue});")
            if op["stroke"]:
                value = mm(op["width"])
                if value != width:
                    width = value
                    out.append(f"$pdf->SetLineWidth({_num(value)});")
            out.append(
                f"$pdf->Rect({_num(mm(op['x']))}, {_num(mm(op['y']))}, "
                f"{_num(mm(op['w']))}, {_num(mm(op['h']))}, "
                f"{php_string(style)});")
        elif kind == "image":
            out.append(
                f"$pdf->Image(__DIR__ . "
                f"{php_string('/images/' + op['name'])}, "
                f"{_num(mm(op['x']))}, {_num(mm(op['y']))}, "
                f"{_num(mm(op['w']))}, {_num(mm(op['h']))});")
    out.append("")
    return out
```

In `generate`, the per-page loop currently reads:

```python
    for page in pages:
        lines.append(_add_page(page, first))
        font = _Font(modal)
```

Insert the layer between those two lines:

```python
    for page in pages:
        lines.append(_add_page(page, first))
        lines += _graphic_lines(page)
        font = _Font(modal)
```

- [ ] **Step 4: Delete the dropped-op warnings**

In `src/dockit/codegen/common.py`, delete the constant at line 281:

```python
DROPPED_KINDS = ("image", "rule", "box")
```

delete the whole `_dropped_op_warnings` function (lines 289-306), and
delete its call site inside `build_ir`:

```python
            warnings.extend(_dropped_op_warnings(page["n"], page_ops))
```

leaving that branch as:

```python
        if mode == "template":
            entry["rows"] = _template_rows(pack, page["n"], page_ops)
```

- [ ] **Step 5: Copy `images/` for template mode too**

In `src/dockit/cli.py`, replace lines 333-339 -- the comment and the
condition:

```python
    # The generated Image() calls are __DIR__-relative, so the bytes have
    # to sit beside the .php or the PHP fails at run time. Conditioned on
    # the ops the GENERATOR emits, not on the ops the IR carries: template
    # mode keeps image ops in the IR but emits none of them, and copying an
    # images/ tree next to a .php that never references it is litter.
    emits_images = args.mode != "template" and any(
        op["op"] == "image" for page in ir["pages"] for op in page["ops"])
```

with:

```python
    # The generated Image() calls are __DIR__-relative, so the bytes have
    # to sit beside the .php or the PHP fails at run time. Absolute and
    # template mode both emit them; `flow` carries no image op at all, so
    # the op test covers every mode on its own and no mode name appears
    # here. An images/ tree beside a .php that never references it is
    # litter, which is why this is conditioned rather than unconditional.
    emits_images = any(
        op["op"] == "image" for page in ir["pages"] for op in page["ops"])
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest tests/test_codegen_template.py tests/test_cli.py tests/test_codegen_ops.py tests/test_codegen_fpdf.py tests/test_codegen_tcpdf.py -q`

Expected: all pass.

- [ ] **Step 7: Check the generated PHP parses**

Run:

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
SP=/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad
for m in flow absolute template; do
  ./bin/dockit codegen "$SP/dp_tes" --target fpdf --mode $m -o "$SP/lint_$m.php" >/dev/null
  /opt/homebrew/bin/php -l "$SP/lint_$m.php"
done
```

Expected: `No syntax errors detected` three times.

Then check the graphics-free real document gains no layer -- the spec's
success criterion 6 named `dp_tes4`, which has no rule, box or image on
either page and so must produce no header comment:

```bash
./bin/dockit codegen "$SP/dp_tes4" --target fpdf --mode template \
  -o "$SP/lint_tes4.php" >/dev/null
/opt/homebrew/bin/php -l "$SP/lint_tes4.php"
/usr/bin/grep -c "anchored layer" "$SP/lint_tes4.php" || echo "absent (grep found 0)"
```

Expected: `No syntax errors detected`, then `0` matches -- `grep -c`
exits 1 on zero matches, which is why the `|| echo` is there. Read the
printed count, not the exit status.

- [ ] **Step 8: Confirm the Word tree is untouched**

Run: `/usr/bin/git diff --stat -- src/dockit/convert/`

Expected: no output.

- [ ] **Step 9: Commit**

```bash
git add src/dockit/codegen/template.py src/dockit/codegen/common.py \
  src/dockit/cli.py tests/test_codegen_template.py tests/test_cli.py
git commit -m "feat: emit rules, boxes and images in template mode

Template mode dropped every graphic and warned about it; on the reference
document that was a masthead logo, 2 rules and 2 footer outlines missing
from the generated PHP. They are now emitted in mm as an anchored layer
at the top of each page, before the flowing rows.

Anchored, not flowing, and the comment above the layer says so: Line,
Rect and Image take their own coordinates and never move the cursor, so
they do not break the flow that defines this mode -- but they also do not
re-position when a bound value changes length. For a masthead that is the
behaviour we want.

DROPPED_KINDS and _dropped_op_warnings are gone, and the images/ copy no
longer excludes template mode.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_014mYfZG1JQTz7aUg9ezAjVp"
```

---

### Task 5: The regression gate

Nothing new is built here. This task proves the three things the spec
promised would not move, and re-measures the one that does.

**Files:**
- Create: `/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad/gate/` (scratch only -- nothing in this task is committed to the repo)

**Interfaces:**
- Consumes: everything from Tasks 1-4.
- Produces: a pass/fail verdict on each of the spec's success criteria 7-10, recorded in the ledger.

- [ ] **Step 1: Capture the flow-mode baseline from `git stash`**

Flow output must be byte-identical. Generate it from the current tree and
from the pre-change tree, then compare:

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
SP=/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad
mkdir -p "$SP/gate"
BASE=80f759f   # the last commit before this plan's work
for pack in dp_tes dp_tes3 dp_tes4; do
  for target in fpdf tcpdf; do
    ./bin/dockit codegen "$SP/$pack" --target $target --mode flow \
      -o "$SP/gate/now_${pack}_${target}.php" >/dev/null
  done
done
/usr/bin/git worktree list   # must show ONE entry; never create another
/usr/bin/git stash list
```

Then, without creating a worktree, read the old generator from git and run
it against the same packs:

```bash
mkdir -p "$SP/gate/old"
/usr/bin/git archive $BASE src bin | tar -x -C "$SP/gate/old"
for pack in dp_tes dp_tes3 dp_tes4; do
  for target in fpdf tcpdf; do
    PYTHONPATH="$SP/gate/old/src" \
      /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python \
      -m dockit codegen "$SP/$pack" --target $target --mode flow \
      -o "$SP/gate/old_${pack}_${target}.php" >/dev/null
  done
done
```

- [ ] **Step 2: Compare, reading the exit code directly**

```bash
SP=/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad
fail=0
for pack in dp_tes dp_tes3 dp_tes4; do
  for target in fpdf tcpdf; do
    if /usr/bin/diff -q "$SP/gate/old_${pack}_${target}.php" \
                        "$SP/gate/now_${pack}_${target}.php"; then
      echo "IDENTICAL $pack $target"
    else
      echo "DIFFERS   $pack $target"; fail=1
    fi
  done
done
echo "flow_gate_failures=$fail"
```

Expected: `IDENTICAL` six times and `flow_gate_failures=0`. Read that
printed value -- an `rtk` wrapper has already mangled a `diff` exit code
in this project and printed a success banner over a real difference.

- [ ] **Step 3: Re-measure `--verify` on the absolute path**

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
SP=/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad
for pack in dp_tes dp_tes3 dp_tes4; do
  ./bin/dockit codegen "$SP/$pack" --target fpdf --mode absolute \
    --lib-path "$SP/fpdflib/fpdf.php" --verify \
    -o "$SP/gate/verify_$pack.php"
done
```

Expected: a similarity figure per pack on the receipt. The previous phase
measured `[0.937, 1.0]` across the corpus. **Record each number.** A
figure that falls is a regression -- suppression should raise or hold it,
because the double-drawn lines were drawn at the same coordinates and
removing a redundant line cannot make the raster less similar. If one
falls, stop: it means a rule was suppressed that no border redraws.

- [ ] **Step 4: Prove the Word output is unchanged**

Re-ingest the reference inputs and hash the docx **zip member content** --
not the archive bytes, whose entry mtimes have two-second granularity and
differ between runs of identical output:

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
SP=/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad
for pack in dp_tes dp_tes3 dp_tes4; do
  for conv in docx docx-exact docx-layout; do
    # The CLI's --to choices are HYPHENATED: docx, docx-exact, docx-layout,
    # html, json, pdf-searchable. An underscore is rejected as BAD_INPUT.
    ./bin/dockit convert "$SP/$pack" --to $conv \
      -o "$SP/gate/new_${pack}_${conv//-/_}.docx" >/dev/null
  done
done
/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python - <<'PY'
import hashlib, pathlib, zipfile
SP = pathlib.Path("/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad/gate")
for path in sorted(SP.glob("new_*.docx")):
    z = zipfile.ZipFile(path)
    h = hashlib.sha256()
    for name in sorted(z.namelist()):
        h.update(name.encode())
        h.update(z.read(name))
    print(path.name, h.hexdigest()[:16])
PY
```

Expected: nine hashes, matching these baselines, which the controller
captured from the pre-change tree at commit `80f759f` BEFORE Task 1 ran
(the docpacks are unchanged by this plan, so these stay valid):

| file | sha256[:16] |
| --- | --- |
| `dp_tes_docx` | `7132e86e6a60d104` |
| `dp_tes_docx_exact` | `c6f6b21c19edecb7` |
| `dp_tes_docx_layout` | `eae41420186bc648` |
| `dp_tes3_docx` | `8fb552f7a3e3ce1d` |
| `dp_tes3_docx_exact` | `307f1a0cdc8cc8d1` |
| `dp_tes3_docx_layout` | `fa91502367d619cb` |
| `dp_tes4_docx` | `1b8efa8e7f917072` |
| `dp_tes4_docx_exact` | `86bc244901815485` |
| `dp_tes4_docx_layout` | `c4eb2309f10f8a3c` |

The glob in the Python block must match the `new_` prefix written above.
Every pair must match exactly. Also run:

```bash
/usr/bin/git diff --stat -- src/dockit/convert/
```

Expected: no output.

- [ ] **Step 5: Full suite**

Run: `/Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI/.venv/bin/python -m pytest -q 2>&1 | tail -30`

Expected: green apart from the known `html` failures, which are
pre-existing and explicitly out of scope. Report the exact pass/fail/skip
counts; do not summarise them as "green" without the numbers.

- [ ] **Step 6: Record the gate in the ledger**

Write the flow verdict, the three `--verify` figures, the nine docx
hashes and the suite counts into the plan's SDD ledger. Nothing in
`$SP/gate/` is committed.

---

### Task 6: Render the output and put it beside the input

The feedback loop the user asked for: turn the generated PHP into a real
PDF, rasterise it next to the source page, and hand both over so the
comparison can be judged by eye rather than by test count.

**Files:**
- Create: `/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad/compare/` (scratch only)

**Interfaces:**
- Consumes: `./bin/dockit codegen` with `--mode template` and `--mode absolute`; FPDF 1.86 at `$SP/fpdflib/fpdf.php`; `/opt/homebrew/bin/php`; `/opt/homebrew/bin/pdftoppm`.
- Produces: PNG pairs under `$SP/compare/`, and a short written comparison for the user.

- [ ] **Step 1: Generate and run the PHP for both real documents**

```bash
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
SP=/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad
for pack in dp_tes dp_tes3; do
  for mode in absolute template; do
    d="$SP/compare/${pack}_${mode}"
    mkdir -p "$d"
    cp "$SP/fpdflib/fpdf.php" "$d/fpdf.php"
    ./bin/dockit codegen "$SP/$pack" --target fpdf --mode $mode \
      --lib-path "$d/fpdf.php" -o "$d/report.php"
    /opt/homebrew/bin/php -l "$d/report.php"
    (cd "$d" && /opt/homebrew/bin/php report.php) && echo "RAN $pack $mode"
    ls -l "$d/output.pdf"
  done
done
```

Expected: `No syntax errors detected`, `RAN ...` and a non-empty
`output.pdf` for all four combinations. `--lib-path` points at the copy
inside the output directory because the generated `require_once` is
emitted verbatim from that path.

FPDF 1.86 needs the font metrics directory beside `fpdf.php`; if a run
fails with a font error, copy `$SP/fpdflib/font` into `$d/` as well.

- [ ] **Step 2: Rasterise input and output at the same DPI**

```bash
SP=/private/tmp/claude-501/-Users-muhammadfahmiadysusilo-Documents-Disk-Dev-Python-project-AI/ad20ffe7-d83f-425d-a499-cf7422d05b51/scratchpad
cd /Users/muhammadfahmiadysusilo/Documents/Disk/Dev/Python/project-AI
/opt/homebrew/bin/pdftoppm -png -r 110 -f 1 -l 1 file_input/tes.pdf  "$SP/compare/in_tes"
/opt/homebrew/bin/pdftoppm -png -r 110 -f 1 -l 1 file_input/tes3.pdf "$SP/compare/in_tes3"
for pack in dp_tes dp_tes3; do
  for mode in absolute template; do
    /opt/homebrew/bin/pdftoppm -png -r 110 -f 1 -l 1 \
      "$SP/compare/${pack}_${mode}/output.pdf" \
      "$SP/compare/out_${pack}_${mode}"
  done
done
ls "$SP/compare"/*.png
```

- [ ] **Step 3: Read the images and judge them**

Read each PNG with the Read tool (it renders images visually) and compare,
specifically checking:

- the masthead logo is present in template output, at the top, not
  overlapping the first text row
- the double rule under the masthead appears **once**, not twice
- the table lattice appears **once** -- no doubled or thickened lines
- the two footer boxes are present in `tes`
- no graphic has moved relative to the input page

- [ ] **Step 4: Put the pair in front of the user**

Send the input and the template output for `tes` page 1 with
`SendUserFile`, and state plainly what matches and what does not. Where
something is wrong, name the measurement that is wrong, not just the
impression -- the numbers are all in the spec's §2.1 and Task 3's Step 5.

- [ ] **Step 5: No commit**

Nothing in this task belongs in the repository. `$SP/compare/` is scratch.
Confirm with `/usr/bin/git status --porcelain` that the working tree has
gained nothing beyond the untracked files that were already there.
