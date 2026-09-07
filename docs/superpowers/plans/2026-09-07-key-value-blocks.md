# Key/value blocks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Emit the reference transcript's three `label : value` regions — biodata, `JUDUL SKRIPSI`, `PREDIKAT` — as real three-column Word tables whose colons sit where the source draws them, and draw their source boxes as table borders instead of paragraph borders.

**Architecture:** Two stages, in the shape the predecessor branch used. Ingest gains one purely geometric field (`words`: per-run word x-extents) and the docpack goes to v4; ingest infers nothing. The converter then finds colon columns across the page, decides which blocks are key/value blocks, and emits each as a table, taking its outer width from the source box when there is one.

**Tech Stack:** Python, pdfplumber (MIT) for ingest, python-docx for emission, pytest, fpdf2 for test fixtures.

**Spec:** `docs/superpowers/specs/2026-09-07-key-value-blocks-design.md`

## Global Constraints

- **No AGPL dependencies: PyMuPDF and Ghostscript are never used.** Add no dependency of any kind; `pyproject.toml` and `uv.lock` must be untouched by this branch.
- **The docpack invariant:** every stage after ingest reads a docpack and nothing else. The source PDF is never reopened after ingest.
- **Ingest measures; the converter decides.** Ingest must not look for a colon, must not label anything a key or a value, and must not know these regions differ from any other paragraph.
- **OOXML child order.** `CT_TcBorders` is `top, start, bottom, end`. `CT_PPr` puts `w:pBdr` before `w:jc`/`w:spacing`/`w:ind`. `CT_TblPrBase` is `... tblLayout, tblCellMar, tblLook ...`. This project has shipped out-of-order children twice; prefer python-docx's own API over hand-built elements wherever one exists.
- **Assert on the element, not the value.** Walk `<w:tbl>` → `<w:tr>` → `<w:tc>` in document order. Never satisfy an assertion by searching the whole document for a value string; the predecessor branch found seven tests that asserted nothing this way.
- **Make every test fail first and say so** in your report. **Then mutate your own code after implementing** and report each mutation red or green. The second instruction has caught defects the first missed on every branch so far.
- **Report numbers that disagree** with this plan or the spec. Do not reconcile them silently.
- Twip quantisation is real: OOXML stores whole twips (1/20 pt). Compare a grid width by **summing raw twips once**, never by rounding each column and then adding — that order of operations produced a false 0.1 pt regression report twice on the predecessor branch.
- No other convert target may change: `docx`, `docx-exact`, `html`, `json`, `pdf-searchable`, both codegen targets.
- Accepted suite baseline: **582 passed, 1 skipped, 1 failed** — the failure being the environmental `tests/test_ingest_ocr.py::test_unavailable_language_is_reported_clearly`.

---

## File Structure

**Modified:**

- `src/dockit/ingest/textlayer.py` — `_runs_of_line` gains `words`. The only ingest change.
- `src/dockit/docpack.py` — `DOCPACK_VERSION` 3 → 4; two docstrings.
- `src/dockit/convert/docx_layout.py` — the version gate, four new pure functions, one new emitter, and the wiring in `to_docx_layout`. Everything the converter learns lives here.
- `skills/doc-ingest/SKILL.md`, `skills/doc-convert/SKILL.md` — describe the new field and the new emission.

**Tests modified:**

- `tests/test_ingest_lines.py` — the `words` field.
- `tests/test_docpack.py` — the version literal.
- `tests/test_convert_docx_layout.py` — the v3 refusal, the pure functions, the emission.
- `tests/fixtures.py`, `tests/conftest.py` — one new fixture, additively.

No file is created. The converter is already the home of every inference this feature needs, and splitting four small pure functions into a new module would separate them from the `infer_*`/`cell_*` family they belong to.

---

### Task 1: Ingest captures word x-extents, and the docpack goes to v4

**Files:**
- Modify: `src/dockit/ingest/textlayer.py:113-145` (`_runs_of_line`)
- Modify: `src/dockit/docpack.py:15` (`DOCPACK_VERSION`), `src/dockit/docpack.py:238-268` (`require_version` docstring)
- Modify: `src/dockit/convert/docx_layout.py:1221-1223` (the version gate)
- Test: `tests/test_ingest_lines.py`, `tests/test_docpack.py`, `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: every run record in `pages/NNNN.lines.json` gains `words: list[[float, float]]` — one `[x0, x1]` pair per whitespace-separated token of that run's `text`, in reading order, each rounded to 2 decimals. `DOCPACK_VERSION == 4`. Task 2 reads `run["words"]` and `run["text"]`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_ingest_lines.py`:

```python
def test_each_run_carries_one_x_extent_per_word(text_pdf, tmp_path):
    """`words` is positionally parallel to `text.split(" ")`, which is what
    lets the x-extents be stored without repeating the text."""
    ingest(text_pdf, tmp_path / "dp")
    lines = _lines(tmp_path / "dp")
    assert lines, "fixture produced no line records"
    for line in lines:
        for run in line["runs"]:
            tokens = run["text"].split(" ")
            assert len(run["words"]) == len(tokens), (
                f"{len(run['words'])} extents for {len(tokens)} tokens "
                f"in {run['text']!r}")


def test_word_x_extents_ascend_and_stay_inside_the_line(text_pdf, tmp_path):
    """Reading order, and inside the line's own bbox -- the two properties
    Task 2's positional lookup depends on."""
    ingest(text_pdf, tmp_path / "dp")
    lines = _lines(tmp_path / "dp")
    for line in lines:
        x0, _, x1, _ = line["bbox"]
        flat = [pair for run in line["runs"] for pair in run["words"]]
        assert flat, "a line with runs reported no word extents"
        for lo, hi in flat:
            assert lo <= hi
            assert x0 - 0.01 <= lo and hi <= x1 + 0.01
        assert flat == sorted(flat), "word extents are not in reading order"


def test_a_run_split_by_face_keeps_its_own_words(inline_bold_pdf, tmp_path):
    """The `words` of a run cover that run's tokens only, not the line's.
    A run-level list that accidentally carried the whole line would still
    satisfy the count test on a single-run line.

    This is the live hazard, not a hypothetical: `_runs_of_line`'s
    parameter is `line` (the line's whole word list) and its loop variable
    is `words` (this run's slice of it). Writing `for w in line` instead of
    `for w in words` type-checks, runs, and gives every run the whole
    line's extents."""
    ingest(inline_bold_pdf, tmp_path / "dp")
    lines = _lines(tmp_path / "dp")
    multi = [l for l in lines if len(l["runs"]) > 1]
    assert multi, "inline_bold_pdf produced no multi-run line"
    for line in multi:
        for run in line["runs"]:
            assert len(run["words"]) == len(run["text"].split(" "))
        # Consecutive runs do not overlap: run N's last word ends at or
        # before run N+1's first word starts.
        for earlier, later in zip(line["runs"], line["runs"][1:]):
            assert earlier["words"][-1][1] <= later["words"][0][0] + 0.01
```

In `tests/test_docpack.py`, rename and repoint the existing version pin:

```python
def test_a_fresh_docpack_reports_version_four(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_manifest({"version": DOCPACK_VERSION})
    assert pack.manifest()["version"] == 4
```

In `tests/test_convert_docx_layout.py`, replace the v2 refusal test with a v3 one, keeping its reasoning:

```python
def test_a_v3_docpack_is_also_refused_pending_per_word_positions(text_pdf, tmp_path):
    """A v3 docpack has every geometry sidecar `require_version(3)` guarded,
    including per-cell `lines`, but not per-word `words` -- so it must be
    refused too, exactly like v1 and v2. Rejecting rather than degrading is
    a deliberate user choice: a v3 pack cannot express a colon column, so a
    converter that tolerated it would silently emit the very output this
    feature exists to replace. Nothing short of a v3 manifest exercises it --
    v1 fails against a minimum of 1, 2, 3 and 4 alike, so a regression back
    to `require_version(3)` would still refuse v1 and pass every other test.
    """
    import pytest
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    manifest_path = tmp_path / "dp" / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["version"] = 3
    manifest_path.write_text(json.dumps(manifest))

    with pytest.raises(DockitError) as caught:
        run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    assert caught.value.code == "BAD_INPUT"
    assert "re-ingest" in caught.value.hint
```

Keep the existing v1 and v2 refusal tests. Do **not** delete the v2 one — it still pins that a v2 pack is refused.

- [ ] **Step 2: Run them to verify they fail**

```
uv run pytest tests/test_ingest_lines.py tests/test_docpack.py -k "words or version" -v
uv run pytest tests/test_convert_docx_layout.py -k "v3_docpack" -v
```

Expected: the `words` tests fail with `KeyError: 'words'`; the version tests fail on `3 != 4`. Say in your report what each failure said.

- [ ] **Step 3: Add `words` to the run record**

In `src/dockit/ingest/textlayer.py`, inside `_runs_of_line`'s loop:

```python
    runs = []
    for (name, size), words in grouped:
        bbox = [round(min(w["x0"] for w in words), 2),
                round(min(w["top"] for w in words), 2),
                round(max(w["x1"] for w in words), 2),
                round(max(w["bottom"] for w in words), 2)]
        runs.append({"text": " ".join(w["text"] for w in words),
                     "words": [[round(w["x0"], 2), round(w["x1"], 2)]
                               for w in words],
                     "font": {"name": name, "size": size,
                              **fonts.describe(name),
                              "color": fonts.color_in(chars, bbox)}})
    return runs
```

Append to `_runs_of_line`'s docstring:

```
    `words` carries each word's horizontal extent, `[x0, x1]`, in reading
    order -- one pair per whitespace-separated token of `text`, which is
    what lets the text be stored once rather than twice. The alignment is
    exact rather than approximate: this function joins with a single
    space and pdfplumber's `extract_words` never emits a word containing
    one, so `text.split(" ")` recovers this list positionally. A consumer
    that finds the two lengths disagreeing is reading a docpack written by
    a different rule and should decline rather than guess.

    Only x is stored. A word's vertical extent adds nothing a consumer can
    use: pdfplumber derives `top`/`bottom` from font metrics, not glyph
    ink, so every word on a line reports the same pair -- measured spread
    within a line on the reference page is exactly 0.000, which is why the
    predecessor branch's ascender/descender reasoning was refuted.
```

- [ ] **Step 4: Bump the version and the gate**

`src/dockit/docpack.py`:

```python
DOCPACK_VERSION = 4
```

In `require_version`'s docstring, replace the paragraph beginning "Passing this check is not a promise":

```
        Passing this check is not a promise that the data is populated --
        only that the docpack is new enough to carry it. A v3 docpack's
        per-cell `lines` can still be empty on an OCR'd page, and so can a
        v4 docpack's per-run `words`: OCR recovers text, not geometry, so a
        scanned page has no word positions to report regardless of version.
        A consumer of `words` must therefore treat absence as "this feature
        is unavailable here", not as "this page has no text".
```

`src/dockit/convert/docx_layout.py`:

```python
    pack.require_version(
        4, reason="the per-line, graphics, image placement, per-cell "
                  "text extent and per-word position data")
```

- [ ] **Step 5: Run the targeted tests**

```
uv run pytest tests/test_ingest_lines.py tests/test_docpack.py tests/test_convert_docx_layout.py tests/test_ingest_tables.py -q
```

Expected: all pass. `tests/test_ingest_tables.py` is in this list deliberately — it carries its own docpack-version pin, and omitting it from a targeted run is exactly how the predecessor branch broke a version test that only the whole-suite run caught.

- [ ] **Step 6: Mutate your own code and report each result**

Apply each, run the targeted tests, record red or green, and restore the file before the next:

- `"words": [[round(w["x0"], 2), round(w["x1"], 2)] for w in words]` → `[... for w in words[:1]]`
- `for w in words` → `for w in line` (every run gets the whole line's extents — the shadowing hazard `_runs_of_line`'s own parameter names create)
- `round(w["x0"], 2), round(w["x1"], 2)` → `round(w["x1"], 2), round(w["x0"], 2)`
- `DOCPACK_VERSION = 4` → `3`

Confirm `git status --porcelain src tests` is empty after the last restore.

- [ ] **Step 7: Commit**

```bash
/usr/bin/git -C <worktree> add src/dockit/ingest/textlayer.py src/dockit/docpack.py src/dockit/convert/docx_layout.py tests/test_ingest_lines.py tests/test_docpack.py tests/test_convert_docx_layout.py
/usr/bin/git -C <worktree> commit -m "feat: record each word's x extent, and bump the docpack to v4"
```

Stage by name. Never `git add -A` or `git add .` — this worktree holds the user's untracked personal documents.

---

### Task 2: Recognise colon columns and key/value blocks

Pure functions only. Nothing in this task changes a single byte of emitted Word output — that is Task 3. Say so in your report if you are tempted to wire it up.

**Files:**
- Modify: `src/dockit/convert/docx_layout.py` — add after `cell_vertical` (which ends around line 188), keeping the `infer_*`/`cell_*` family together
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: `run["words"]` and `run["text"]` from Task 1.
- Produces, for Task 3:
  - `KV_COLON_TOL = 3.0`
  - `line_colon_x(line: dict) -> float | None`
  - `line_value_x(line: dict) -> float | None`
  - `split_at_colon(line: dict) -> tuple[list[dict], list[dict], dict | None]` — `(label_runs, value_runs, colon_font)`. Always a 3-tuple, never `None`: a line with no colon yields all its runs as `label_runs`, an empty `value_runs`, and `colon_font is None`. Callers reach it only for lines `line_colon_x` already accepted, so that degenerate case is a guard, not a path.
  - `colon_columns(lines_by_block: dict[str, list[dict]], tol: float = KV_COLON_TOL) -> list[dict]` — each `{"x": float, "xs": list[float], "blocks": list[str], "count": int}`. `x` is the median of `xs`; `xs` is every member colon x, and exists so a test can assert the cluster's spread rather than only its count.
  - `kv_column_of(lines: list[dict], columns: list[dict], tol: float = KV_COLON_TOL) -> dict | None` — returns one of the dicts from `columns` by identity, so a caller may compare with `is`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_convert_docx_layout.py`. These are unit tests over hand-built line records — no PDF, no fixture — because the geometry that matters is easier to state directly than to draw.

```python
def _line(*runs):
    """A line record from (text, [[x0, x1], ...]) pairs."""
    return {"block": "b1",
            "bbox": [runs[0][1][0][0], 100.0, runs[-1][1][-1][1], 112.0],
            "runs": [{"text": t, "words": w, "font": {"name": "X", "size": 10}}
                     for t, w in runs]}


def test_the_colon_x_comes_from_the_word_at_the_colons_index():
    from dockit.convert.docx_layout import line_colon_x

    line = _line(("PREDIKAT : SANGAT MEMUASKAN",
                  [[34.02, 86.21], [114.92, 117.52],
                   [128.98, 170.0], [172.5, 220.0]]))
    assert line_colon_x(line) == 114.92


def test_a_colon_inside_the_value_does_not_move_the_column():
    """Only the FIRST colon counts. A value containing one -- a time, a
    ratio -- must not be mistaken for the column."""
    from dockit.convert.docx_layout import line_colon_x

    line = _line(("Waktu : pukul 09:30 WIB",
                  [[34.0, 70.0], [80.0, 82.6], [90.0, 120.0],
                   [125.0, 160.0], [165.0, 190.0]]))
    assert line_colon_x(line) == 80.0


def test_a_line_whose_first_token_is_the_colon_has_no_label():
    """No label means no key/value row, so no column membership."""
    from dockit.convert.docx_layout import line_colon_x

    line = _line((": orphaned", [[34.0, 36.6], [40.0, 90.0]]))
    assert line_colon_x(line) is None


def test_a_line_with_no_colon_reports_none():
    from dockit.convert.docx_layout import line_colon_x

    assert line_colon_x(_line(("plain text", [[34.0, 60.0], [62.0, 90.0]]))) is None


def test_a_run_whose_text_and_words_disagree_is_declined_not_guessed():
    """A misaligned index would report another token's x, which is worse
    than reporting nothing. Reachable from a hand-built or older docpack."""
    from dockit.convert.docx_layout import line_colon_x

    line = _line(("A : B", [[34.0, 40.0], [50.0, 52.6]]))  # 3 tokens, 2 extents
    assert line_colon_x(line) is None


def test_the_colon_is_found_across_a_face_change():
    """`JUDUL SKRIPSI :` is bold and its title is not, so the colon sits in
    run 0 and the value in run 1. The scan must cross runs."""
    from dockit.convert.docx_layout import line_colon_x, line_value_x

    line = _line(("JUDUL SKRIPSI :",
                  [[34.02, 71.0], [73.5, 107.65], [112.74, 115.34]]),
                 ("TOKSISITAS AKUT", [[126.80, 200.0], [202.5, 240.0]]))
    assert line_colon_x(line) == 112.74
    assert line_value_x(line) == 126.80


def test_the_value_x_is_the_token_after_the_colon():
    from dockit.convert.docx_layout import line_value_x

    line = _line(("NIM : 202531116",
                  [[53.86, 77.36], [205.62, 208.25], [212.60, 260.0]]))
    assert line_value_x(line) == 212.60


def test_a_colon_with_nothing_after_it_has_no_value_x():
    from dockit.convert.docx_layout import line_value_x

    assert line_value_x(_line(("Label :", [[34.0, 60.0], [65.0, 67.6]]))) is None


def test_seven_identical_colons_form_one_column_at_their_own_x():
    """The reference transcript's biodata: colon x identical on all seven
    rows, so the median displaces nothing."""
    from dockit.convert.docx_layout import colon_columns

    lines = [_line((f"Label{i} : Value{i}",
                    [[53.86, 100.0], [205.62, 208.25], [212.60, 300.0]]))
             for i in range(7)]
    columns = colon_columns({"b1": lines})
    assert len(columns) == 1
    assert columns[0]["x"] == 205.62
    assert columns[0]["count"] == 7


def test_two_colons_two_points_apart_form_one_column_at_the_median():
    """JUDUL SKRIPSI at 112.74 and PREDIKAT at 114.92 -- 2.18pt apart, the
    whole of feedback item 8. The median displaces each by 1.09 rather than
    one of them by the full 2.18."""
    from dockit.convert.docx_layout import colon_columns

    skripsi = _line(("JUDUL SKRIPSI : X",
                     [[34.02, 107.65], [112.74, 115.34], [126.80, 200.0]]))
    predikat = _line(("PREDIKAT : Y",
                      [[34.02, 86.21], [114.92, 117.52], [128.98, 200.0]]))
    columns = colon_columns({"b8": [skripsi], "b9": [predikat]})
    assert len(columns) == 1
    assert columns[0]["x"] == 113.83
    assert sorted(columns[0]["blocks"]) == ["b8", "b9"]


def test_two_distant_colons_stay_two_columns():
    """Biodata's 205.62 and the skripsi pair's ~113 are 92.88pt apart."""
    from dockit.convert.docx_layout import colon_columns

    near = [_line(("A : 1", [[34.0, 50.0], [112.74, 115.34], [126.8, 200.0]])),
            _line(("B : 2", [[34.0, 50.0], [114.92, 117.52], [128.9, 200.0]]))]
    far = [_line(("C : 3", [[53.9, 100.0], [205.62, 208.25], [212.6, 300.0]])),
           _line(("D : 4", [[53.9, 100.0], [205.62, 208.25], [212.6, 300.0]]))]
    columns = colon_columns({"b1": near, "b2": far})
    assert len(columns) == 2
    assert sorted(round(c["x"], 2) for c in columns) == [113.83, 205.62]


def test_a_single_colon_line_is_not_a_column():
    """One `label : value` line does not establish a columnar layout, and
    converting it alone would turn an ordinary sentence into a table."""
    from dockit.convert.docx_layout import colon_columns

    assert colon_columns({"b1": [_line(("A : 1",
        [[34.0, 50.0], [60.0, 62.6], [70.0, 120.0]]))]}) == []


def test_cluster_membership_is_tested_against_the_clusters_first_member():
    """Four colons stepping 2.5pt apart span 7.5pt in total. Tested against
    the PREVIOUS member each, they would chain into one 7.5pt-wide cluster,
    which a 3.0pt tolerance must not permit. Asserted on the members'
    spread, which is the property the tolerance is supposed to bound --
    not on the cluster count, which a wrong implementation can also get
    right by accident."""
    from dockit.convert.docx_layout import KV_COLON_TOL, colon_columns

    lines = [_line((f"L{i} : V{i}",
                    [[34.0, 50.0], [100.0 + 2.5 * i, 102.6 + 2.5 * i],
                     [200.0, 260.0]]))
             for i in range(4)]
    columns = colon_columns({"b1": lines})
    assert columns, "four colon lines produced no column at all"
    for cluster in columns:
        spread = max(cluster["xs"]) - min(cluster["xs"])
        assert spread <= KV_COLON_TOL, (
            f"cluster at {cluster['x']} spans {spread}pt, over the "
            f"{KV_COLON_TOL}pt tolerance: membership chained off the "
            f"previous member instead of the first")


def test_a_block_joins_a_column_only_when_every_line_agrees():
    """A block mixing columnar and non-columnar lines is left alone --
    partial conversion is worse than none."""
    from dockit.convert.docx_layout import colon_columns, kv_column_of

    good = _line(("A : 1", [[34.0, 50.0], [112.74, 115.34], [126.8, 200.0]]))
    other = _line(("B : 2", [[34.0, 50.0], [114.92, 117.52], [128.9, 200.0]]))
    columns = colon_columns({"b1": [good], "b2": [other]})

    prose = _line(("just a sentence", [[34.0, 60.0], [62.0, 90.0], [92.0, 140.0]]))
    assert kv_column_of([good, prose], columns) is None
    assert kv_column_of([good], columns) is not None


def test_a_continuation_line_does_not_disqualify_a_block():
    """The wrapped thesis title has no colon and starts at the value x --
    that is a continuation, not a violation."""
    from dockit.convert.docx_layout import colon_columns, kv_column_of

    key = _line(("JUDUL SKRIPSI : TOKSISITAS",
                 [[34.02, 107.65], [112.74, 115.34], [126.80, 200.0]]))
    other = _line(("PREDIKAT : Y",
                   [[34.02, 86.21], [114.92, 117.52], [128.98, 200.0]]))
    columns = colon_columns({"b8": [key], "b9": [other]})
    wrap = _line(("PEPAYA JEPANG", [[126.80, 180.0], [182.5, 240.0]]))
    assert kv_column_of([key, wrap], columns) is not None


def test_a_line_left_of_the_value_column_is_not_a_continuation():
    """A no-colon line starting at the LABEL margin is a different
    paragraph that happens to follow, not a wrapped value."""
    from dockit.convert.docx_layout import colon_columns, kv_column_of

    key = _line(("A : 1", [[34.02, 60.0], [112.74, 115.34], [126.80, 200.0]]))
    other = _line(("B : 2", [[34.02, 60.0], [114.92, 117.52], [128.98, 200.0]]))
    columns = colon_columns({"b1": [key], "b2": [other]})
    at_label_margin = _line(("more prose", [[34.02, 80.0], [82.0, 140.0]]))
    assert kv_column_of([key, at_label_margin], columns) is None


def test_the_runs_split_at_the_colon_keeping_each_sides_fonts():
    from dockit.convert.docx_layout import split_at_colon

    line = _line(("JUDUL SKRIPSI :",
                  [[34.02, 71.0], [73.5, 107.65], [112.74, 115.34]]),
                 ("TOKSISITAS AKUT", [[126.80, 200.0], [202.5, 240.0]]))
    label, value, colon_font = split_at_colon(line)
    assert "".join(r["text"] for r in label).strip() == "JUDUL SKRIPSI"
    assert "".join(r["text"] for r in value).strip() == "TOKSISITAS AKUT"
    assert colon_font is line["runs"][0]["font"]


def test_the_colon_is_dropped_from_both_sides_of_the_split():
    """It is emitted as the middle column's own text, so carrying it in
    either side would print it twice."""
    from dockit.convert.docx_layout import split_at_colon

    line = _line(("PREDIKAT : SANGAT",
                  [[34.02, 86.21], [114.92, 117.52], [128.98, 190.0]]))
    label, value, _ = split_at_colon(line)
    assert ":" not in "".join(r["text"] for r in label)
    assert ":" not in "".join(r["text"] for r in value)


def test_a_split_inside_one_run_keeps_that_runs_font_on_both_sides():
    """Biodata and PREDIKAT put label, colon and value in ONE run, so both
    sides must inherit that run's font rather than losing it."""
    from dockit.convert.docx_layout import split_at_colon

    line = _line(("Fakultas : Sains dan Teknologi",
                  [[53.86, 92.50], [205.62, 208.25], [212.60, 250.0],
                   [252.0, 275.0], [277.0, 340.0]]))
    label, value, colon_font = split_at_colon(line)
    font = line["runs"][0]["font"]
    assert all(r["font"] is font for r in label)
    assert all(r["font"] is font for r in value)
    assert colon_font is font
```

- [ ] **Step 2: Run them to verify they fail**

```
uv run pytest tests/test_convert_docx_layout.py -k "colon or kv_column or split_at" -v
```

Expected: `ImportError`/`AttributeError` on every one. Report the count.

- [ ] **Step 3: Implement the pure functions**

In `src/dockit/convert/docx_layout.py`, after `cell_vertical`:

```python
# Points of slack when asking whether two lines' colons share a column.
# Sized from the reference transcript: it must swallow the 2.18pt between
# `JUDUL SKRIPSI`'s colon at 112.74 and `PREDIKAT`'s at 114.92, which is
# the whole of the user's "the colons should line up" complaint. It must
# not reach anything else, and it does not come close to: the next colon
# column on that page is the biodata block's at 205.62, 92.88pt away --
# roughly 31x the tolerance, comfortable headroom without being an
# implausibly large margin.
#
# Biodata's own seven colons are identical to the stored precision, so
# this tolerance is inert there and only ever decides the skripsi/predikat
# pair.
KV_COLON_TOL = 3.0


def _tokens_with_x(line: dict):
    """Yield ``(token, x0, x1, font)`` for every word of `line`, in reading
    order, skipping any run whose `text` and `words` disagree.

    A run's `words` is parallel to `text.split(" ")` by construction (see
    `_runs_of_line`), so a token's index in that split IS its index in
    `words`. When the two lengths differ, the docpack was written by a
    different rule and the only safe answer is to skip that run: a
    misaligned index reports one token's position for another, which is
    worse than reporting nothing.
    """
    for run in line.get("runs") or []:
        tokens = (run.get("text") or "").split(" ")
        positions = run.get("words") or []
        if len(tokens) != len(positions):
            continue
        font = run.get("font")
        for token, pair in zip(tokens, positions):
            yield token, float(pair[0]), float(pair[1]), font


def line_colon_x(line: dict) -> float | None:
    """The x0 of the first ``":"`` token of `line`, or None.

    None for three distinct reasons, all deliberate: the line has no colon;
    the colon is the line's FIRST token, so there is no label and no
    key/value row to build; or every run's text and positions disagree.

    Only the first colon counts. A value that itself contains one -- a
    time, a ratio -- must not move the column, and this is the one place
    the design tests text rather than geometry, so it is kept as narrow as
    possible.
    """
    labelled = False
    for token, x0, _x1, _font in _tokens_with_x(line):
        if token == ":":
            return x0 if labelled else None
        if token:
            labelled = True
    return None


def line_value_x(line: dict) -> float | None:
    """The x0 of the first token after `line`'s first ``":"``, or None when
    the colon is last (a label with no value on its own line)."""
    seen_colon = False
    for token, x0, _x1, _font in _tokens_with_x(line):
        if seen_colon and token:
            return x0
        if token == ":":
            seen_colon = True
    return None


def split_at_colon(line: dict):
    """`line`'s runs split into ``(label_runs, value_runs, colon_font)``.

    Each side is a list of ``{"text", "font"}`` in the shape
    `_emit_paragraph` already consumes, so a caller applies fonts through
    the same `_apply_font` path rather than a second one.

    The colon itself appears in neither side: it is emitted as the middle
    column's own text, and carrying it in a side too would print it twice.
    `colon_font` is the font of the run the colon came from, which is what
    makes the emitted colon match the label it belongs to -- bold for
    `PREDIKAT`, plain for biodata.

    A split can fall INSIDE a run, and usually does: biodata's whole line
    and `PREDIKAT`'s are one run each, because their label and value share
    a font. Both sides then inherit that run's font object.
    """
    label: list[dict] = []
    value: list[dict] = []
    colon_font = None
    side = label
    for run in line.get("runs") or []:
        tokens = (run.get("text") or "").split(" ")
        positions = run.get("words") or []
        font = run.get("font")
        if len(tokens) != len(positions):
            side.append({"text": run.get("text") or "", "font": font})
            continue
        taken: list[str] = []
        for token in tokens:
            if token == ":" and colon_font is None and (label or taken):
                if taken:
                    side.append({"text": " ".join(taken), "font": font})
                    taken = []
                colon_font = font
                side = value
                continue
            taken.append(token)
        if taken:
            side.append({"text": " ".join(taken), "font": font})
    return label, value, colon_font


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return round((ordered[middle - 1] + ordered[middle]) / 2.0, 2)


def colon_columns(lines_by_block: dict[str, list[dict]],
                  tol: float = KV_COLON_TOL) -> list[dict]:
    """Every colon column on a page: ``{"x", "xs", "blocks", "count"}``.

    `x` is the cluster's MEDIAN colon x, which is what gets emitted. The
    median rather than an endpoint because it minimises the largest
    displacement from the source: for the skripsi/predikat pair it moves
    each by 1.09pt, where picking either end would leave one exactly right
    and the other out by the full 2.18. For biodata's seven identical
    colons it displaces nothing.

    Membership is tested against the cluster's FIRST member, never the
    previous one. Chaining off the previous member lets a run of small
    steps drift a cluster arbitrarily wide -- four colons 2.5pt apart would
    become one 7.5pt cluster under a 3.0pt tolerance. Same discipline
    `_cell_lines` uses for its line bands, and for the same reason.

    A cluster of one is dropped. A single `label : value` line does not
    establish that a layout is columnar, and converting it alone would turn
    an ordinary sentence containing a colon into a table.
    """
    found: list[tuple[float, str]] = []
    for block_id, lines in lines_by_block.items():
        for line in lines:
            x = line_colon_x(line)
            if x is not None:
                found.append((x, block_id))
    found.sort()

    clusters: list[list[tuple[float, str]]] = []
    for entry in found:
        if clusters and entry[0] - clusters[-1][0][0] <= tol:
            clusters[-1].append(entry)
        else:
            clusters.append([entry])

    return [{"x": _median([e[0] for e in cluster]),
             "xs": [e[0] for e in cluster],
             "blocks": sorted({e[1] for e in cluster}),
             "count": len(cluster)}
            for cluster in clusters if len(cluster) >= 2]


def kv_column_of(lines: list[dict], columns: list[dict],
                 tol: float = KV_COLON_TOL) -> dict | None:
    """The colon column a block belongs to, or None.

    Every one of the block's lines must be either a key line whose colon
    falls in the same column, or a continuation: no colon, starting at or
    right of that column's value x. A block that mixes the two kinds gets
    None. Partial conversion -- some rows in a table, the rest flowed --
    would read worse than leaving the whole block as it is today, and it
    is the shape a spurious colon somewhere in a prose paragraph would
    produce.
    """
    if not lines or not columns:
        return None

    chosen = None
    value_x = None
    for line in lines:
        x = line_colon_x(line)
        if x is None:
            continue
        match = min(columns, key=lambda c: abs(c["x"] - x))
        if abs(match["x"] - x) > tol:
            return None
        if chosen is not None and match is not chosen:
            return None
        chosen = match
        candidate = line_value_x(line)
        if candidate is not None:
            value_x = candidate if value_x is None else min(value_x, candidate)
    if chosen is None:
        return None

    for line in lines:
        if line_colon_x(line) is not None:
            continue
        if value_x is None or line["bbox"][0] + tol < value_x:
            return None
    return chosen
```

- [ ] **Step 4: Run the tests**

```
uv run pytest tests/test_convert_docx_layout.py -k "colon or kv_column or split_at" -v
uv run pytest tests/test_convert_docx_layout.py tests/test_ingest_lines.py tests/test_docpack.py -q
```

Expected: all pass, and no previously passing test regresses. Nothing about emitted Word output should have changed in this task — if any emission test moves, stop and report it.

- [ ] **Step 5: Mutate your own code and report each result**

- `return x0 if labelled else None` → `return x0`
- `if token == ":"` in `line_colon_x` → `if ":" in token`
- `_median` → `min`, then → `max`
- `entry[0] - clusters[-1][0][0] <= tol` → `entry[0] - clusters[-1][-1][0] <= tol` (chain off the previous member)
- `if len(cluster) >= 2` → `>= 1`
- `if len(tokens) != len(positions): continue` → `pass`
- in `kv_column_of`, `return None` on the mixed-kind branch → `continue`
- in `kv_column_of`, `line["bbox"][0] + tol < value_x` → `line["bbox"][0] < value_x - 100`

Every one must go red. Any that stays green names a test that is not yet doing its job — fix the test, do not soften the mutation. Restore the file after each and confirm `git status --porcelain src tests` is empty at the end.

- [ ] **Step 6: Commit**

```bash
/usr/bin/git -C <worktree> add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
/usr/bin/git -C <worktree> commit -m "feat: recognise a table's colon column from per-word positions"
```

---

### Task 3: Emit key/value blocks as three-column tables

**Files:**
- Modify: `src/dockit/convert/docx_layout.py` — a new `_emit_kv_table`, and the wiring in `to_docx_layout` (the block loop at 1338-1354, and the consumed-boxes computation at 1295-1301)
- Test: `tests/test_convert_docx_layout.py`
- Modify: `tests/fixtures.py`, `tests/conftest.py` — one new fixture

**Interfaces:**
- Consumes: `KV_COLON_TOL`, `colon_columns`, `kv_column_of`, `split_at_colon`, `line_colon_x`, `line_value_x` from Task 2. `_zero_cell_margins(table)`, `_set_grid_widths(table, col_widths)`, `_set_cell_borders(cell, sides)` and `_encloses(box_bbox, block_bbox)` all already exist — reuse them, do not write new versions. `_set_cell_borders` takes `{side: width_in_points}` and omits any side whose value is `None`; it converts to `w:sz` eighths itself and writes children in `CT_TcBorders` order. Do not pass eighths.
- **Cell alignment does not reach these tables.** The spec says per-cell alignment inference "applies to these tables as it does to any other"; that sentence is wrong and is corrected in Task 4. `cell_alignment`/`cell_vertical` run inside `_emit_table` off `pack.table_cells(table_id)` records, and a key/value block has no table id and no cell records. So a key/value cell gets no explicit `w:jc` and no `w:vAlign` and inherits Word's default, left and top — which is right for all three regions, whose text is left-set in the source. Do not add alignment emission to make the spec sentence true.
- Produces: nothing further; this is the last behavioural task.

**A fixture is required.** No existing fixture draws a `label : value` layout, so
nothing in `tests/fixtures.py` can currently express this feature end to end. The
predecessor branch learned this the expensive way: it wrote a vertical-alignment
test against `centred_table_pdf` before discovering that fpdf2 centres text
vertically in every cell it draws, so the fixture could not fail. **Probe your
fixture before you write assertions against it** — ingest it, print the colon x
values it actually produces, and confirm they cluster the way you intend. Report
what you measured.

Draw two blocks, so the shared-column behaviour (item 8) is exercised and not
just the single-block case:

```python
def make_key_value_pdf(path) -> Path:
    """Two `label : value` regions whose colons are drawn a hair apart, plus
    a boxed one, plus a wrapped value.

    The reference transcript's shape, reduced: a multi-row block whose
    colons are exactly aligned (its biodata), and two single-row blocks
    whose colons differ by a couple of points (its JUDUL SKRIPSI and
    PREDIKAT), one of them inside a stroked rectangle wider than its text
    and one inside a rectangle only as wide as its content.

    Text is placed with explicit `set_xy` rather than `cell`, because the
    whole point is to control where the colon lands: fpdf2's `cell` would
    put it wherever the label's width happens to end, which is the one
    thing this fixture must not do.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 10)
    for index, (label, value) in enumerate([
            ("Diberikan Kepada", "ADELIA WULANDARI"),
            ("NIM", "202531116"),
            ("Program Studi", "Farmasi")]):
        y = 100 + index * 16
        pdf.set_xy(50, y)
        pdf.cell(0, 12, label)
        pdf.set_xy(200, y)
        pdf.cell(0, 12, ":")
        pdf.set_xy(210, y)
        pdf.cell(0, 12, value)
    return _finish(pdf, path)
```

Extend it with the two lower blocks and their rectangles (`pdf.rect`) yourself,
matching the widths the assertions below need, and register it in
`tests/conftest.py` following the pattern at lines 37-38 and 57-59.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_key_value_block_becomes_a_three_column_table(key_value_pdf, tmp_path):
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert doc.tables, "no table emitted"
    biodata = doc.tables[0]
    assert len(biodata.columns) == 3
    assert len(biodata.rows) == 3


def test_the_label_colon_and_value_land_in_their_own_cells(key_value_pdf, tmp_path):
    """Walked by grid position, not searched for. A whole-document search
    for ':' would be satisfied by the label cell carrying `NIM :`, which is
    exactly the bug this test exists to catch."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    row = doc.tables[0].rows[1]
    assert row.cells[0].text.strip() == "NIM"
    assert row.cells[1].text.strip() == ":"
    assert row.cells[2].text.strip() == "202531116"
    assert ":" not in row.cells[0].text
    assert ":" not in row.cells[2].text


def test_the_colon_column_has_one_x_across_every_row(key_value_pdf, tmp_path):
    """Item 3's "the colons should be level".

    Read off the grid, because under `tblLayout` fixed the grid is what
    Word lays out to. One `tblGrid` per table means one colon x for every
    row *by construction* -- so the thing that can actually break this is a
    per-cell `tcW` disagreeing with the grid and overriding it. That is
    what gets asserted. `_emit_kv_table` writes no `tcW` at all, so the
    expected state is absence; asserting `tcPr.tcW.w == grid[0]` would
    raise `AttributeError` on a correct implementation.
    """
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    table = doc.tables[0]
    grid = [int(c.w) for c in table._tbl.tblGrid.gridCol_lst]
    assert len(grid) == 3, f"expected a 3-column grid, got {grid}"
    assert grid[0] > 0, "the label column has no width"
    for row_index, row in enumerate(table.rows):
        for col_index in range(3):
            tc_pr = row.cells[col_index]._tc.tcPr
            if tc_pr is None:
                continue
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                continue
            assert int(tc_w.get(qn("w:w"))) == grid[col_index], (
                f"row {row_index} col {col_index} overrides the grid: "
                f"{tc_w.get(qn('w:w'))} against {grid[col_index]}")


def test_two_blocks_sharing_a_colon_column_emit_the_same_colon_x(key_value_pdf,
                                                                 tmp_path):
    """Item 8. The two lower blocks' colons differ in the source and must
    agree in the output."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert len(doc.tables) >= 3
    label_widths = [int(t._tbl.tblGrid.gridCol_lst[0].w)
                    for t in doc.tables[1:3]]
    assert label_widths[0] == label_widths[1], (
        f"colon columns disagree: {label_widths}")


def test_a_wrapped_value_stays_in_its_value_cell(key_value_pdf, tmp_path):
    """Item 6: a long value belongs beside its label, not below it. One
    cell holding both lines is what puts the continuation at the value
    column's left edge instead of the label margin."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    wrapped = [t for t in doc.tables
               if any("\n" in r.cells[2].text or len(r.cells[2].text) > 40
                      for r in t.rows)]
    assert wrapped, "no table carries a wrapped value"
    for table in wrapped:
        for row in table.rows:
            assert ":" not in row.cells[2].text


def test_a_boxed_key_value_block_gets_a_table_border_not_a_paragraph_border(
        key_value_pdf, tmp_path):
    """Item 5. A paragraph border spans the text column and can be neither
    the source box's width nor a content width; a table border is exactly
    as wide as its grid."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    xml = zipfile.ZipFile(str(out)).read("word/document.xml").decode()
    assert "<w:pBdr>" not in xml, "a paragraph border survived"
    doc = Document(str(out))
    boxed = doc.tables[1]
    for row in boxed.rows:
        for index in range(3):
            tc_pr = row.cells[index]._tc.tcPr
            assert tc_pr is not None
            assert tc_pr.find(qn("w:tcBorders")) is not None


def test_the_two_boxed_tables_take_their_boxes_widths(key_value_pdf, tmp_path):
    """Item 5's actual content: one full-width, one content-width. Compared
    as raw twips summed once -- rounding each column and then adding is the
    order of operations that produced a false 0.1pt regression twice."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    boxes = pack.page_graphics(1)["boxes"]
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    for table, box in zip(doc.tables[1:3],
                          sorted(boxes, key=lambda b: b["bbox"][1])):
        twips = sum(int(c.w) for c in table._tbl.tblGrid.gridCol_lst)
        expected = box["bbox"][2] - box["bbox"][0]
        assert abs(twips / 20.0 - expected) <= 0.1, (
            f"{twips} twips = {twips / 20.0}pt against box width {expected}")


def test_a_key_value_table_emits_no_new_unmatched_box_warning(key_value_pdf,
                                                              tmp_path):
    """A box drawn as a table border must be marked consumed, or the
    receipt warns that a box it DID draw "matched no block". The converter
    already emits one false warning of this family for the letterhead
    rule's second stroke; this must not add a second."""
    import warnings as warnings_mod

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    with warnings_mod.catch_warnings(record=True) as caught:
        warnings_mod.simplefilter("always")
        run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    unmatched = [str(w.message) for w in caught
                 if "matched no block" in str(w.message)]
    assert not unmatched, unmatched


def test_a_block_with_no_colon_column_is_still_a_paragraph(text_pdf, tmp_path):
    """The feature must be inert on a document that has no key/value
    layout. `text_pdf` has none, so its output must be unchanged."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert not doc.tables
    assert "Quarterly Operations Review" in "\n".join(
        p.text for p in doc.paragraphs)


def test_a_page_with_no_word_geometry_recognises_nothing(key_value_pdf, tmp_path):
    """Spec §9's OCR risk, made reachable without an OCR engine: strip
    `words` from the lines sidecar and the feature must go quiet rather
    than crash or guess. This is the state every scanned page is in, so
    the behaviour needs pinning even though no scan fixture exercises it.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    path = tmp_path / "dp" / "pages" / "0001.lines.json"
    lines = json.loads(path.read_text())
    for line in lines:
        for run_spec in line["runs"]:
            run_spec.pop("words", None)
    path.write_text(json.dumps(lines))

    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert not doc.tables, "recognised a key/value block with no word geometry"
    assert "ADELIA WULANDARI" in "\n".join(p.text for p in doc.paragraphs), (
        "content was dropped rather than falling back to a paragraph")
```

**Success criterion 6 — the untouched regions — is pinned here, not deferred to
Task 4.** Before your first change to `to_docx_layout`, convert
`file_input/tes.pdf` and record the MK table's `tc` count, its `tblGrid` twip
sum, the `<w:pBdr>` count, and the signature paragraphs' text. After Task 3,
convert again and confirm the MK table's two figures are unchanged. Report both
sets of numbers. Write the output under `/tmp/` and delete it — the file is a
real student's transcript.

Add `from docx.oxml.ns import qn` and `import zipfile` to the test module's
imports if they are not already there.

- [ ] **Step 2: Run them to verify they fail**

```
uv run pytest tests/test_convert_docx_layout.py -k "key_value or colon_column_has or boxed" -v
```

Expected: failures on the missing fixture first, then on missing emission. Report
the first failure message for each test.

- [ ] **Step 3: Write the emitter**

In `src/dockit/convert/docx_layout.py`, after `_emit_table`:

```python
def _kv_rows(lines: list[dict]) -> list[tuple[dict, list[dict]]]:
    """`lines` grouped into ``(key_line, [continuation lines])`` rows.

    A continuation carries no colon and belongs to the key line above it,
    so a wrapped value ends up in one cell with its own first line rather
    than in a row of its own. Any continuation before the first key line
    is dropped: `kv_column_of` has already refused any block where that
    could happen, so reaching it means the two disagree, and emitting the
    orphan as a headless row would be worse than omitting it.
    """
    rows: list[tuple[dict, list[dict]]] = []
    for line in lines:
        if line_colon_x(line) is not None:
            rows.append((line, []))
        elif rows:
            rows[-1][1].append(line)
    return rows


def _emit_kv_table(document, block: dict, lines: list[dict], colon_x: float,
                   box: dict | None) -> None:
    """One key/value block -> one three-column table.

    No `prev_block` parameter, deliberately. `_emit_paragraph` takes one to
    feed `infer_gaps` into `space_before`, but a table has no
    `paragraph_format` to put that on, and `_emit_table` takes none either
    for the same reason. The gap above a key/value table is therefore
    Word's own table spacing, which is what the existing table path
    already accepts.

    Three columns, not two with the colon glued to the label: the user
    asked for space between label, colon and value, and for the colons of
    two separate blocks to line up. Giving the colon its own column makes
    both fall out of the grid instead of being computed.

    The table's left edge is the source BOX's x0 when there is one, not the
    label text's x0. `_zero_cell_margins` zeroes `tblCellMar` on every
    table this converter emits, so a table started at the text edge would
    put the labels flush against a border the source draws 2.84pt to their
    left. The inset rides on the label paragraph's indent instead, which
    also keeps it out of the narrow colon column's width.
    """
    from docx.shared import Pt

    from .docx import _apply_font

    rows = _kv_rows(lines)
    if not rows:
        return

    left = box["bbox"][0] if box else min(l["bbox"][0] for l in lines)
    right = box["bbox"][2] if box else max(l["bbox"][2] for l in lines)
    value_x = min((x for x in (line_value_x(k) for k, _ in rows)
                   if x is not None), default=colon_x)

    table = document.add_table(rows=len(rows), cols=3)
    table.autofit = False
    _zero_cell_margins(table)
    _set_grid_widths(table, [max(0.0, colon_x - left),
                             max(0.0, value_x - colon_x),
                             max(0.0, right - value_x)])

    if box:
        width = float(box.get("width") or 0.0)
        sides = {side: width for side in ("top", "bottom", "start", "end")}
        for row in table.rows:
            for cell in row.cells:
                _set_cell_borders(cell, sides)

    for index, (key_line, continuations) in enumerate(rows):
        label_runs, value_runs, colon_font = split_at_colon(key_line)
        cells = table.rows[index].cells

        label_para = cells[0].paragraphs[0]
        inset = key_line["bbox"][0] - left
        if inset > 0:
            label_para.paragraph_format.left_indent = Pt(inset)
        for spec in label_runs:
            _apply_font(label_para.add_run(spec["text"]), spec.get("font"))

        _apply_font(cells[1].paragraphs[0].add_run(":"), colon_font)

        value_para = cells[2].paragraphs[0]
        for spec in value_runs:
            _apply_font(value_para.add_run(spec["text"]), spec.get("font"))
        for line in continuations:
            value_para.add_run().add_break()
            for spec in line.get("runs") or []:
                _apply_font(value_para.add_run(spec.get("text") or ""),
                            spec.get("font"))
```

`_set_cell_borders`' `sides` shape is already defined by its own signature —
read it at line 794 and match it exactly rather than assuming the dict above is
right. If it takes something other than `{side: width}`, use what it takes and
say so in your report.

- [ ] **Step 4: Wire it into `to_docx_layout`**

Between the `unconsumed_boxes` computation and the `classify_decorations` call
(around line 1298), insert:

```python
        # Key/value blocks and the boxes they will draw themselves. Computed
        # BEFORE `classify_decorations` so a box that becomes a table border
        # never reaches the paragraph-decoration path: otherwise the block
        # gets both a table border and a `w:pBdr`, and the receipt warns
        # that a box it did draw "matched no block".
        columns = colon_columns(lines_by_block)
        kv_by_block: dict[str, dict] = {}
        kv_box_by_block: dict[str, dict] = {}
        kv_box_indices: set[int] = set()
        for kblock in blocks:
            if kblock.get("role") == "table":
                continue
            match = kv_column_of(lines_by_block.get(kblock["id"], []), columns)
            if match is None:
                continue
            kv_by_block[kblock["id"]] = match
            for index, candidate in enumerate(graphics["boxes"]):
                if (candidate.get("stroke")
                        and _encloses(candidate["bbox"], kblock["bbox"])):
                    kv_box_by_block[kblock["id"]] = candidate
                    kv_box_indices.add(index)
                    break
        unconsumed_boxes = [b for i, b in enumerate(graphics["boxes"])
                            if i not in consumed_boxes
                            and i not in kv_box_indices]
```

Move the existing `unconsumed_boxes` assignment above this block, or fold the
extra condition into it — do not leave two assignments to the same name.

Then in the block loop, before the `_emit_paragraph` call:

```python
            if block["id"] in kv_by_block:
                _emit_kv_table(document, block,
                               lines_by_block.get(block["id"], []),
                               kv_by_block[block["id"]]["x"],
                               kv_box_by_block.get(block["id"]))
                prev_block = block
                continue
```

- [ ] **Step 5: Run the tests**

```
uv run pytest tests/test_convert_docx_layout.py -q
uv run pytest tests/test_ingest_lines.py tests/test_docpack.py tests/test_ingest_tables.py tests/test_convert_docx_exact.py -q
```

Expected: all pass. `test_convert_docx_exact.py` is in the list because it shares
`tests/fixtures.py` with this task's new fixture.

- [ ] **Step 6: Mutate your own code and report each result**

- `colon_x - left` → `colon_x - min(l["bbox"][0] for l in lines)` (the text edge, not the box edge)
- `_set_grid_widths(...)` call deleted entirely
- `kv_by_block[block["id"]]["x"]` → `line_colon_x(lines_by_block[block["id"]][0])` (each block's own colon rather than the shared column — this must break item 8's test)
- `and i not in kv_box_indices` removed from `unconsumed_boxes`
- `_apply_font(cells[1].paragraphs[0].add_run(":"), colon_font)` → `add_run("")`
- in `_kv_rows`, `elif rows: rows[-1][1].append(line)` → `else: rows.append((line, []))`

Restore after each; confirm `git status --porcelain src tests` empty at the end.

- [ ] **Step 7: Commit**

```bash
/usr/bin/git -C <worktree> add src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py tests/fixtures.py tests/conftest.py
/usr/bin/git -C <worktree> commit -m "feat: emit a label/colon/value block as a three-column table"
```

---

### Task 4: Acceptance on the reference document, and the docs

**Files:**
- Modify: `skills/doc-ingest/SKILL.md`, `skills/doc-convert/SKILL.md`
- Test: `tests/test_convert_docx_layout.py` (one end-to-end count assertion)

**Interfaces:**
- Consumes: everything above.
- Produces: nothing.

- [ ] **Step 1: Measure the reference document**

Ingest `file_input/tes.pdf` and convert it to `docx-layout`, writing everything
under `/tmp/dockit-accept/`. **Delete that directory when you are done** — the
file is a real student's academic transcript.

Report, as a table:

- table count, and each table's row × column shape
- each table's `tblGrid` sum, in **raw twips summed once** and in points
- the `<w:pBdr>` count in the document
- the colon column's first-column width for the biodata table and for each of
  the two boxed tables
- any warning convert emitted

Compare against the spec's §10 expectations: three new tables (7×3, 1×3, 1×3),
grid sums 555.59 pt and 208.99 pt for the boxed pair, `<w:pBdr>` count 0, no new
"matched no block" warning, and the two boxed tables reporting the same
first-column width as each other.

**Any figure that disagrees goes in your report as a disagreement.** Do not
adjust the code to match the spec's number without saying you did, and do not
adjust the number to match the code. Both of those have happened on this
project; the disagreements that got reported are what found the real defects.

- [ ] **Step 2: Pin what you measured**

Write one end-to-end test asserting the shape you found on the reference
document — table count and each table's row/column shape — so a regression in
the recognition logic cannot pass silently. Use `file_input/tes.pdf`, which is
now committed to the repo.

Do **not** assert exact grid twips in this test: they depend on the ingest
measurements and would make the test a second copy of the acceptance script.
Assert the shape and the equality of the two colon columns.

- [ ] **Step 3: Verify no other target moved**

```
uv run pytest tests/test_convert_docx_exact.py tests/test_convert_docx_advanced.py tests/test_convert_docx_html.py tests/test_convert_json_pdf.py tests/test_codegen_fpdf.py tests/test_codegen_tcpdf.py tests/test_skills.py -q
```

Expected: all pass, and `git diff --name-only` shows none of those test files
modified. Also confirm `pyproject.toml` and `uv.lock` are untouched by the whole
branch:

```
/usr/bin/git -C <worktree> diff --name-only <base>..HEAD -- pyproject.toml uv.lock
```

Expected: empty output.

- [ ] **Step 4: Update the skills docs**

`skills/doc-ingest/SKILL.md` — describe `words` where the line record is
described: each run carries its words' `[x0, x1]` extents, positionally aligned
to `text.split(" ")`, x only, empty on an OCR'd page. Say that ingest does not
interpret them.

`skills/doc-convert/SKILL.md` — describe the new emission: a block whose lines
share a colon column becomes a three-column `label | : | value` table; blocks
sharing a column share one colon x; a value wraps inside its own cell; a source
box around such a block becomes the table's border at the box's width rather
than a paragraph border. Say plainly which shapes are NOT converted — a single
`label : value` line, a block mixing columnar and non-columnar lines, and any
page with no word geometry (a scan).

Be exact about what the code does. The predecessor branch shipped a SKILL.md
sentence claiming an un-inferable cell "keeps Word's ordinary default, top
left" when the code writes an explicit `w:jc` and `w:vAlign` — a small
inaccuracy that a reviewer had to find.

- [ ] **Step 5: Run the targeted tests and commit**

```
uv run pytest tests/test_convert_docx_layout.py tests/test_skills.py -q
```

```bash
/usr/bin/git -C <worktree> add skills/doc-ingest/SKILL.md skills/doc-convert/SKILL.md tests/test_convert_docx_layout.py
/usr/bin/git -C <worktree> commit -m "docs: document per-word positions and key/value tables"
```

---

## Notes for the controller

- Run the full suite at each task boundary. Implementers must not: a watchdog
  has killed agents mid-suite on this project.
- Task 1 is transcription plus tests — cheapest tier. Task 2 is pure-function
  judgment — mid tier. Task 3 is the large one, touching emission and wiring —
  standard or better. Task 4 is measurement and prose — mid tier.
- A parked finding from the merged-cells branch applies to Task 3's neighbourhood:
  both merge safety guards reason over `cells` (geometry) while text lives in the
  parallel `rows` structure neither inspects. This task adds no merges, so it
  does not touch that, but an implementer changing `_emit_table` should be told.
