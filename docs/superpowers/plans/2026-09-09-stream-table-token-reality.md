# Stream Table Token Reality Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Flag a `stream`-strategy table whose cells contain tokens that are not words on the page — the signature of a grid laid over prose, shredding words across cell boundaries — so every consumer can see that ingest doubts it.

**Architecture:** One measurement inside `ingest/tables.py` at the point of detection, using `page.extract_words()` which that function already computes. Below a threshold, the entry gains `suspect: "low_token_reality"` plus a warning, reusing the `suspect` mechanism that already runs end to end for `duplicate_header`. The table is still written; nothing is deleted. `codegen` extends its existing skip rule to honour the flag.

**Tech Stack:** Python 3.14, pytest, pdfplumber. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-09-09-stream-table-token-reality-design.md`

## Global Constraints

- **Do not touch anything under `src/dockit/convert/`.** `git diff --stat <base>..HEAD -- src/dockit/convert/` must print NOTHING. Those files carry uncommitted changes from someone else's concurrent work.
- **Do not share code with `convert/layout_ir.accept_stream_table`.** It asks a different question on different input and its threshold runs the OPPOSITE direction — there, low coverage means the table failed to explain its region; here, low reality means the table invented tokens. `ingest` must not import from `convert` at all: the dependency runs one way, and `convert` is downstream.
- The metric applies to **`stream` detections only**. A lattice table's text is removed from the page, so the same measurement reads 0.000–0.091 for perfectly good tables and would invert.
- `TOKEN_REALITY_MIN = 0.90`, chosen inside the measured gap: every legitimate stream table in the corpus scores 1.000; the damaged ones score 0.691 and 0.576.
- **No table is ever deleted or rejected.** The flag is advisory.
- Only `BAD_INPUT` and `NOT_FOUND` may raise. Everything else warns.
- Do NOT edit `README.md`, `tests/test_install.py`, or `tests/test_convert_html_fidelity.py` — their failures are pre-existing and belong to someone else. Run the suite as:
  ```bash
  .venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py \
    --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file
  ```
- Every `python`/`pytest` means `.venv/bin/…`. **Never use the `rtk` shell wrapper** — it has misreported results, including mangling a `diff` exit code so a failing comparison printed as identical. Use `/usr/bin/diff`, `/usr/bin/grep`, plain `php`.
- Commit straight to `dockit-implementation`. No worktree, no branch, no push.

### Strict-assertion policy — binds every test in this plan

- Assert equality, not membership. Assert exact counts.
- **Every test states in its docstring the wrong implementation it would catch, and that claim must be TRUE of the assertion.** Three tests in the previous phase failed this check; verify yours before committing.
- Hand-derive every numeric expectation in the docstring.
- At least one test per behaviour drives the real pipeline — ingest a fixture PDF, open the docpack, assert — rather than hand-building an entry.

### Measured values this plan is built on

| document | strategy | token reality | verdict at 0.90 |
| --- | --- | --- | --- |
| `borderless_table` fixture | stream | 1.000 | not flagged |
| `airy_borderless_table` fixture | stream | 1.000 | not flagged |
| `tight_ledger` fixture | stream | 0.691 | flagged |
| `file_input/tes4.pdf` (the `ijazah1` source) | stream | 0.576 | flagged |
| `table_pdf`, `invoice_pdf`, `heading_prose_table` | lattice | n/a | never measured |

---

### Task 0: Capture the Word baseline

Writes no source, makes no commit. The docpacks themselves change in this work (they gain a field), so the previous phase's nine hashes are NOT reusable — they were taken from docpacks ingested by the old code. This captures fresh ones.

**Files:** none modified.

**Interfaces:**
- Consumes: nothing.
- Produces: `/tmp/tr_base/word_hashes.txt` and three docpacks under `/tmp/tr_base/`.

- [ ] **Step 1: Confirm the tree is clean where it matters**

Run:
```bash
git status --short src/dockit/ingest/ src/dockit/codegen/
git log --oneline -1
```
Expected: no output from the first command. `src/dockit/convert/` IS expected to be dirty — leave it alone.

- [ ] **Step 2: Ingest fresh docpacks and hash the Word output**

Run:
```bash
mkdir -p /tmp/tr_base
.venv/bin/python - <<'PY' | tee /tmp/tr_base/word_hashes.txt
import hashlib, warnings, pathlib, zipfile
warnings.filterwarnings("ignore")
from dockit.ingest import ingest
from dockit.docpack import DocPack
from dockit.convert import docx, docx_exact, docx_layout

def content_hash(path):
    """Zip MEMBER content -- entry mtimes vary between runs, content does not."""
    z = zipfile.ZipFile(path)
    h = hashlib.sha256()
    for name in sorted(z.namelist()):
        h.update(name.encode()); h.update(z.read(name))
    return h.hexdigest()[:16]

for name, src in (("tes", "file_input/tes.pdf"),
                  ("tes3", "file_input/tes3.pdf"),
                  ("tes4", "file_input/tes4.pdf")):
    d = f"/tmp/tr_base/dp_{name}"
    if not pathlib.Path(d).exists():
        ingest(src, d)
    pack = DocPack.open(d)
    for label, fn in (("to_docx", docx.to_docx),
                      ("to_docx_exact", docx_exact.to_docx_exact),
                      ("to_docx_layout", docx_layout.to_docx_layout)):
        out = f"/tmp/tr_base/{name}_{label}.docx"
        fn(pack, out)
        print("%-6s %-16s %s" % (name, label, content_hash(out)))
PY
```
Expected: nine rows. **Record them** — Task 3's gate compares against exactly these. `tes4.pdf` is the source of the reference `ijazah1` docpack and is the document carrying the false table.

- [ ] **Step 3: Record the suite baseline**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py \
  --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
.venv/bin/python -m pytest tests/test_convert_docx_layout.py tests/test_convert_docx_exact.py \
  tests/test_convert_docx_advanced.py tests/test_convert_docx_html.py tests/test_layout_ir.py -q 2>&1 | tail -1
```
Expected: full suite `843 passed, 2 skipped, 1 deselected`; the five Word files `297 passed`. Note both — every later task compares against them.

---

### Task 1: The token-reality metric

**Files:**
- Modify: `src/dockit/ingest/tables.py` (add a constant, a normaliser and a measurement function near `_duplicate_header_values` at line 408)
- Test: `tests/test_ingest_tables.py` (append)

**Interfaces:**
- Consumes: nothing outside the standard library.
- Produces, in `src/dockit/ingest/tables.py`:
  - `TOKEN_REALITY_MIN: float = 0.90`
  - `_page_tokens(words) -> collections.Counter[str]` — token multiplicities over an iterable of pdfplumber word dicts
  - `_token_reality(rows, page_words) -> float | None` — the fraction of the table's tokens that exist among the page's words, or `None` when it cannot be measured

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_ingest_tables.py`:

```python
from dockit.ingest.tables import (TOKEN_REALITY_MIN, _page_tokens,
                                  _token_reality)


def _words(*texts):
    """pdfplumber word dicts, reduced to the one key the metric reads."""
    return [{"text": t} for t in texts]


def test_the_threshold_sits_inside_the_measured_gap():
    """Every legitimate stream table in the corpus scores 1.000; the damaged
    ones score 0.691 (tight_ledger) and 0.576 (tes4.pdf). Any value strictly
    between 0.691 and 1.000 separates them.
    Catches: a threshold moved outside that band, which would either flag a
    clean table or pass a shredded one."""
    assert 0.691 < TOKEN_REALITY_MIN < 1.000


def test_page_tokens_case_folds_and_splits_on_word_characters():
    """'Nomor:' and 'nomor' are the same token; punctuation is not a token.
    Catches: a naive str.split(), which would make 'Nomor:' and 'Nomor'
    distinct and depress every score."""
    assert _page_tokens(_words("Nomor: 0010", "KEMENTERIAN")) == {
        "nomor": 1, "0010": 1, "kementerian": 1}


def test_a_table_whose_every_token_is_a_real_page_word_scores_one():
    """The borderless_table and airy_borderless fixtures both measure 1.000.
    Catches: a metric that counts page tokens missing from the table -- the
    inverse ratio -- which would score a small clean table far below 1."""
    rows = [["Item", "Qty"], ["Bolt", "12"]]
    assert _token_reality(rows, _words("Item", "Qty", "Bolt", "12",
                                       "and", "some", "prose")) == 1.0


def test_a_table_that_shredded_words_scores_below_the_threshold():
    """The real failure shape: a grid cutting 'PENDIDIKAN,' into 'PENDIDIKA'
    and 'N,'. Neither fragment is a page word. 2 of 4 table tokens are real,
    so the ratio is 0.5.
    Catches: a substring or prefix match, which would count 'pendidika' as
    present inside 'pendidikan' and score 1.0."""
    rows = [["KEMENTERIAN", "PENDIDIKA"], ["N,", "KEBUDAYAAN"]]
    got = _token_reality(rows, _words("KEMENTERIAN", "PENDIDIKAN,",
                                      "KEBUDAYAAN"))
    assert got == 0.5
    assert got < TOKEN_REALITY_MIN


def test_repeated_fragments_count_every_time():
    """tight_ledger's damage is 'c' and 'ol' fifty times each; a set-based
    metric would count that as two misses and score ~0.98.

    The table holds c:2, ol:2, real:2 -- six tokens. The page holds real:2.
    Counter intersection takes the MINIMUM of each count, so the overlap is
    real:2 and the ratio is 2/6. The page must supply two 'real' words for
    that: with only one, the minimum is 1 and the ratio is 1/6.
    Catches: using sets instead of multiplicities, which would score 1/3 of
    the DISTINCT tokens matched and hide fifty repeats of one fragment."""
    rows = [["c", "ol"], ["c", "ol"], ["real", "real"]]
    assert _token_reality(rows, _words("real", "real")) == 2 / 6


def test_the_page_side_is_also_counted_with_multiplicity():
    """The mirror of the test above, pinning the Counter-intersection
    semantics rather than assuming them: the same table against a page with
    only ONE 'real' scores 1/6, not 2/6, because the minimum of (2, 1) is 1.
    Catches: an implementation testing `token in page` instead of
    intersecting counters, which would score 2/6 here."""
    rows = [["c", "ol"], ["c", "ol"], ["real", "real"]]
    assert _token_reality(rows, _words("real")) == 1 / 6


def test_an_empty_table_is_unmeasurable_rather_than_zero():
    """No tokens means no evidence, not evidence of fabrication.
    Catches: returning 0.0, which would flag every empty-celled table."""
    assert _token_reality([["", ""], [None, ""]], _words("prose")) is None


def test_a_page_with_no_words_is_unmeasurable():
    """An OCR page can yield no extract_words output.
    Catches: a ZeroDivisionError, or returning 0.0 and flagging the table."""
    assert _token_reality([["Item"]], []) is None


def test_none_cells_are_skipped_not_stringified():
    """pdfplumber writes None for a missing cell. str(None) would add the
    token 'none' to the table and depress the score.
    Catches: joining cells without filtering None."""
    assert _token_reality([["Item", None]], _words("Item")) == 1.0
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_ingest_tables.py -k "token_reality or page_tokens or threshold" -v`
Expected: FAIL — `ImportError: cannot import name 'TOKEN_REALITY_MIN'`

- [ ] **Step 3: Write the implementation**

In `src/dockit/ingest/tables.py`, add `import re` and `from collections import Counter` to the imports at the top, then add this immediately above `_duplicate_header_values` (line 408):

```python
# A stream table is accepted on whitespace alignment alone, so pdfplumber
# will happily lay a grid over ordinary prose and cut through words --
# "PENDIDIKAN," becomes "PENDIDIKA" and "N,". Neither fragment is a word on
# the page, and that is the signal: a real table's cells contain real words.
#
# Measured over this repo's corpus, legitimate stream tables score exactly
# 1.000 (borderless_table, airy_borderless_table) while damaged ones score
# 0.691 (tight_ledger -- "c"+"ol" fifty times) and 0.576 (file_input/tes4.pdf
# -- a 20x6 grid over a page of prose). 0.90 sits inside that gap at the
# conservative end: it tolerates one token in ten being unmatched, which
# absorbs a stray hyphenation without flagging, and still catches a table
# that has begun to fragment.
#
# DELIBERATELY NOT shared with convert/layout_ir.accept_stream_table. That
# function is handed the candidate table's own lines and asks whether the
# cells explain the region they claim, so LOW coverage there means the table
# under-explains. Here the input is the whole page's words and LOW reality
# means the table invented tokens. Opposite sign, different input; the two
# thresholds share a number and nothing else. `ingest` must also never
# import from `convert`, which is downstream of it.
TOKEN_REALITY_MIN = 0.90

# Lattice tables are never measured: ingest removes their text from the page
# (see ingest/__init__.py's table_bboxes), so the same ratio reads 0.000 to
# 0.091 for perfectly good tables.
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def _page_tokens(words) -> Counter:
    """Case-folded word-token multiplicities over pdfplumber word dicts."""
    counter: Counter = Counter()
    for word in words:
        counter.update(_TOKEN_RE.findall((word.get("text") or "").casefold()))
    return counter


def _token_reality(rows, page_words) -> float | None:
    """What fraction of this table's tokens are real words on the page.

    None -- not 0.0 -- when there is nothing to measure: a table of empty
    cells, or a page whose words could not be extracted. Absence of evidence
    is not evidence of fabrication, and returning 0.0 there would flag every
    such table.

    Multiplicities, not sets: tight_ledger's damage is the same two fragments
    repeated fifty times, which a set would score as two misses.
    """
    table: Counter = Counter()
    for row in rows:
        for cell in row:
            if cell:
                table.update(_TOKEN_RE.findall(str(cell).casefold()))
    if not table:
        return None
    page = _page_tokens(page_words)
    if not page:
        return None
    return sum((table & page).values()) / sum(table.values())
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_ingest_tables.py -k "token_reality or page_tokens or threshold" -v`
Expected: 9 passed

- [ ] **Step 5: Full suite and the untouched-Word check**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py \
  --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
git diff --stat -- src/dockit/convert/
```
Expected: `852 passed, 2 skipped, 1 deselected` (843 + 9). Nothing new under `src/dockit/convert/` — compare against Task 0's record; the metric has no callers yet, so no behaviour changed.

- [ ] **Step 6: Commit**

```bash
git add src/dockit/ingest/tables.py tests/test_ingest_tables.py
git commit -m "feat: measure whether a table's tokens are real page words

A stream table is accepted on whitespace alignment alone, so pdfplumber will
lay a grid over prose and cut through words -- 'PENDIDIKAN,' becomes
'PENDIDIKA' and 'N,'. Neither fragment is a word on the page, and that is the
signal. Legitimate stream tables in this repo's corpus score exactly 1.000;
the damaged ones score 0.691 and 0.576.

Unmeasurable cases return None rather than 0.0: a table of empty cells or a
page with no extractable words is not evidence of fabrication."
```

---

### Task 2: Flag the table

**Files:**
- Modify: `src/dockit/ingest/tables.py` (the entry-building loop, beside the `duplicate_header` block at lines 766-775)
- Test: `tests/test_ingest_tables.py` (append)

**Interfaces:**
- Consumes: `TOKEN_REALITY_MIN`, `_token_reality` (Task 1). `page_words` is already computed at `extract_tables`'s line 619 and is in scope.
- Produces: an entry that may carry `entry["suspect"] = "low_token_reality"`, plus a warning appended to the function's `warnings` list.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_ingest_tables.py`:

```python
def test_a_shredded_stream_table_is_flagged_end_to_end(tight_ledger_pdf,
                                                       tmp_path):
    """The real pipeline, not a hand-built entry. tight_ledger measures 0.691
    -- its cells contain 'valu'+'e' and 'c'+'ol' fifty times, none of which
    are page words.
    Catches: a metric wired up but never consulted, and a flag written under
    a different key than the manifest reader expects."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(tight_ledger_pdf, tmp_path / "dp")
    entries = DocPack.open(tmp_path / "dp").manifest()["tables"]
    assert [e["strategy"] for e in entries] == ["stream"]
    assert entries[0]["suspect"] == "low_token_reality"


def test_a_clean_stream_table_is_not_flagged(borderless_table_pdf, tmp_path):
    """borderless_table measures 1.000 -- every token is a real page word.
    This is the regression guard that matters most: without it the fix could
    flag every stream table and the suite would stay green.
    Catches: an inverted comparison, or a threshold of 1.0 that leaves no
    slack."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(borderless_table_pdf, tmp_path / "dp")
    entries = DocPack.open(tmp_path / "dp").manifest()["tables"]
    assert [e["strategy"] for e in entries] == ["stream"]
    assert entries[0].get("suspect") is None


def test_an_airy_borderless_table_is_not_flagged(airy_borderless_table_pdf,
                                                 tmp_path):
    """Also 1.000. A second clean case, because one is a coincidence.
    Catches: a threshold tuned until exactly one fixture passes."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(airy_borderless_table_pdf, tmp_path / "dp")
    entries = DocPack.open(tmp_path / "dp").manifest()["tables"]
    assert entries[0].get("suspect") is None


def test_a_lattice_table_is_never_measured(table_pdf, tmp_path):
    """A lattice table's text is removed from the page, so the same ratio
    reads 0.000-0.091 for a perfectly good table. Measuring it would flag
    every ruled table in existence.
    Catches: applying the metric to both strategies."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(table_pdf, tmp_path / "dp")
    entries = DocPack.open(tmp_path / "dp").manifest()["tables"]
    assert [e["strategy"] for e in entries] == ["lattice"]
    assert entries[0].get("suspect") is None


def test_the_flag_carries_a_warning_naming_the_table_and_the_ratio(
        tight_ledger_pdf, tmp_path):
    """A flag with no warning is invisible at the command line.
    Catches: setting suspect without appending to warnings."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(tight_ledger_pdf, tmp_path / "dp")
    warnings = DocPack.open(tmp_path / "dp").manifest()["warnings"]
    hits = [w for w in warnings if "low token reality" in w]
    assert len(hits) == 1
    assert "p0001_t01" in hits[0]
    assert "0.69" in hits[0]
    assert "read the page" in hits[0]


def test_a_duplicate_header_table_keeps_its_own_suspect_reason(
        merged_header_table_pdf, tmp_path):
    """Two suspect reasons exist now. The older one must not be overwritten
    by a later check that happens to run afterwards.
    Catches: assigning entry['suspect'] unconditionally rather than only when
    the reality check fires."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(merged_header_table_pdf, tmp_path / "dp")
    entries = DocPack.open(tmp_path / "dp").manifest()["tables"]
    suspects = [e.get("suspect") for e in entries]
    assert "low_token_reality" not in suspects
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_ingest_tables.py -k "flagged or never_measured or naming_the_table or keeps_its_own" -v`
Expected: FAIL — `assert None == 'low_token_reality'`

- [ ] **Step 3: Write the implementation**

In `src/dockit/ingest/tables.py`, inside the entry-building loop, immediately BEFORE the `dupes = _duplicate_header_values(header)` line at 766, insert:

```python
                # Stream only: a lattice table's text has been removed from
                # the page by the time anything reads it, so this ratio would
                # read near zero for a perfectly good ruled table.
                if strategy == "stream":
                    reality = _token_reality(rows, page_words)
                    if reality is not None and reality < TOKEN_REALITY_MIN:
                        entry["suspect"] = "low_token_reality"
                        warnings.append(
                            f"page {page_no}: table {table_id} has low token "
                            f"reality ({reality:.2f}) -- {1 - reality:.0%} of "
                            "its cell tokens are not words on the page, which "
                            "usually means the grid cut through words rather "
                            "than finding real columns; read the page "
                            "directly rather than trusting its rows")
```

The existing `dupes` block stays exactly as it is, below this. Because a lattice hit `break`s out of the strategy loop before stream ever runs, and because each entry is built fresh, the two reasons cannot collide on one entry today — but this check runs first and assigns only inside its own `if`, so a future second reason cannot silently clobber it either.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_ingest_tables.py -v`
Expected: all passed

- [ ] **Step 5: Full suite**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py \
  --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
git diff --stat -- src/dockit/convert/
```
Expected: `858 passed, 2 skipped, 1 deselected` (852 + 6). Nothing new under `src/dockit/convert/`.

**If any pre-existing test now fails, STOP and report which** — that would mean a fixture this plan did not measure has crossed the threshold, and the threshold needs re-justifying rather than the test needs editing.

- [ ] **Step 6: Verify the reference document by hand**

Run:
```bash
rm -rf /tmp/tr_check && .venv/bin/python -m dockit ingest file_input/tes4.pdf -o /tmp/tr_check
.venv/bin/python -c "
from dockit.docpack import DocPack
m = DocPack.open('/tmp/tr_check').manifest()
print('suspect:', [e.get('suspect') for e in m['tables']])
print([w for w in m['warnings'] if 'token reality' in w])
"
```
Expected: `suspect: ['low_token_reality']` and one warning naming `p0001_t01` with a ratio near 0.58.

- [ ] **Step 7: Commit**

```bash
git add src/dockit/ingest/tables.py tests/test_ingest_tables.py
git commit -m "feat: flag a stream table whose tokens are not page words

Reuses the suspect mechanism duplicate_header already runs on, so the flag
reaches the manifest, dockit table's receipt and JSON output with no consumer
plumbing changes. Stream only -- a lattice table's text is removed from the
page, so the same ratio would flag every ruled table.

The table is still written. The flag is advisory: this reports damage the
stream heuristic did, it does not delete anything."
```

---

### Task 3: Codegen honours the flag, and the Word gate

**Files:**
- Modify: `src/dockit/codegen/common.py` (the existing table-skip predicate)
- Test: `tests/test_codegen_template.py` (append)

**Interfaces:**
- Consumes: the manifest entry's `suspect` key (Task 2).
- Produces: no new API. The existing skip warning gains a sibling.

- [ ] **Step 1: Find the existing rule**

Run: `/usr/bin/grep -n "skipped to avoid duplication" -B 12 src/dockit/codegen/common.py`

Read it before editing. It currently skips a table when the page has emitted run ops and no `role == "table"` stub block exists. You are extending the condition, not replacing it.

- [ ] **Step 2: Write the failing tests**

Append to `tests/test_codegen_template.py`:

```python
def test_a_suspect_table_is_skipped_in_template_mode(tight_ledger_pdf,
                                                     tmp_path):
    """tight_ledger is flagged low_token_reality by ingest. Its rows are
    'valu'/'e'/'c'/'ol' fragments; drawing them as a grid puts garbage in the
    generated document.
    Catches: honouring only the no-stub rule, which does not fire here --
    this table HAS a stub, so the older rule alone would emit it."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(tight_ledger_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    kinds = [r.get("kind") for p in ir["pages"] for r in p.get("rows", [])]
    assert kinds.count("table") == 0
    assert any("suspect" in w for w in ir["warnings"])


def test_a_suspect_table_is_skipped_in_absolute_mode(tight_ledger_pdf,
                                                     tmp_path):
    """The same rule must hold in the replica mode, which is the one --verify
    measures.
    Catches: wiring the check into only one of the two modes."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(tight_ledger_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    kinds = {o["op"] for p in ir["pages"] for o in p["ops"]}
    assert "table" not in kinds


def test_a_clean_table_is_still_emitted(table_pdf, tmp_path):
    """The regression guard. table_pdf is lattice, never measured, never
    flagged, and must still produce its grid.
    Catches: a predicate that skips every table -- which would leave the
    suite green while silently deleting all tables."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(table_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    kinds = [o["op"] for p in ir["pages"] for o in p["ops"]]
    assert kinds.count("table") == 1
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest tests/test_codegen_template.py -k "suspect or still_emitted" -v`
Expected: FAIL — the suspect table is emitted

- [ ] **Step 4: Extend the predicate**

In `src/dockit/codegen/common.py`, widen the table-skip condition so a table is skipped when the existing no-stub rule fires **or** the manifest entry carries any truthy `suspect`. Emit a distinct warning for the suspect case, in the file's established wording, naming the table id and the suspect reason — do not reuse the duplication warning's text, because the two reasons are different and an agent reading the receipt needs to know which one fired.

Keep the no-stub rule's behaviour and wording exactly as they are.

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/python -m pytest tests/test_codegen_template.py tests/test_codegen_ops.py -v`
Expected: all passed

- [ ] **Step 6: Full suite**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py \
  --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file 2>&1 | tail -1
```
Expected: `861 passed, 2 skipped, 1 deselected` (858 + 3).

- [ ] **Step 7: The Word gate — the proof this change is additive**

`docx`, `docx_exact` and `docx_layout` do not read `suspect`, so re-ingesting and re-converting must produce identical content. Run:

```bash
.venv/bin/python - <<'PY'
import hashlib, warnings, pathlib, zipfile, shutil
warnings.filterwarnings("ignore")
from dockit.ingest import ingest
from dockit.docpack import DocPack
from dockit.convert import docx, docx_exact, docx_layout

def content_hash(path):
    z = zipfile.ZipFile(path); h = hashlib.sha256()
    for name in sorted(z.namelist()):
        h.update(name.encode()); h.update(z.read(name))
    return h.hexdigest()[:16]

expected = {}
for line in open("/tmp/tr_base/word_hashes.txt"):
    parts = line.split()
    if len(parts) == 3:
        expected[(parts[0], parts[1])] = parts[2]

bad = 0
for name, src in (("tes", "file_input/tes.pdf"),
                  ("tes3", "file_input/tes3.pdf"),
                  ("tes4", "file_input/tes4.pdf")):
    d = f"/tmp/tr_after/dp_{name}"
    shutil.rmtree(d, ignore_errors=True)
    ingest(src, d)
    pack = DocPack.open(d)
    for label, fn in (("to_docx", docx.to_docx),
                      ("to_docx_exact", docx_exact.to_docx_exact),
                      ("to_docx_layout", docx_layout.to_docx_layout)):
        out = f"/tmp/tr_after/{name}_{label}.docx"
        pathlib.Path(out).parent.mkdir(parents=True, exist_ok=True)
        fn(pack, out)
        got = content_hash(out)
        want = expected.get((name, label))
        ok = got == want
        bad += 0 if ok else 1
        print(("ok   " if ok else "DIFF "), name, label, got, "expected", want)
print("MISMATCHES:", bad)
PY
.venv/bin/python -m pytest tests/test_convert_docx_layout.py tests/test_convert_docx_exact.py \
  tests/test_convert_docx_advanced.py tests/test_convert_docx_html.py tests/test_layout_ir.py -q 2>&1 | tail -1
git diff --stat -- src/dockit/convert/
```
Expected: `MISMATCHES: 0`, exactly `297 passed`, and nothing new under `src/dockit/convert/`.

**A mismatch stops the work.** It would mean a Word converter reads `suspect` after all, or that the ingest change altered something else in the docpack — either way the "additive" claim is false and needs investigating, not working around.

- [ ] **Step 8: Commit**

```bash
git add src/dockit/codegen/common.py tests/test_codegen_template.py
git commit -m "feat: skip a suspect table in generated PHP

Extends the existing rule from 'no stub block' to 'no stub block or flagged
suspect', in both absolute and template mode, with its own warning so the
receipt says which reason fired. tight_ledger is the case: it HAS a stub, so
the older rule alone would have drawn its 'valu'/'e'/'c'/'ol' fragments as a
grid."
```

---

### Task 4: Documentation

**Files:**
- Modify: `skills/doc-ingest/SKILL.md`
- Modify: `skills/doc-extract/references/tables.md`

**Interfaces:**
- Consumes: the finished behaviour.
- Produces: no code.

- [ ] **Step 1: Read what the docs say about `suspect` today**

Run:
```bash
/usr/bin/grep -n "suspect" skills/doc-ingest/SKILL.md skills/doc-extract/references/tables.md
```

Both already document `duplicate_header`. You are adding a second reason alongside it, in the same voice.

- [ ] **Step 2: Document the new reason**

In `skills/doc-extract/references/tables.md`, beside the existing `duplicate_header` explanation, document `low_token_reality`: the table is still written, but flagged, when under 10% — state `TOKEN_REALITY_MIN` as 0.90 — of its cell tokens are not words on the page. Say what that means in practice: the stream heuristic laid a grid over prose and cut through words, so the rows are fragments rather than data, and the page should be read directly. Note it applies to `stream`-strategy tables only and why: a lattice table's text is removed from the page, so the same measurement would flag every ruled table.

In `skills/doc-ingest/SKILL.md`, extend the line that lists `suspect`'s values so `"low_token_reality"` appears alongside `"duplicate_header"`.

Also note, in whichever of the two files discusses consuming tables, that `dockit codegen` skips a suspect table entirely rather than drawing it.

- [ ] **Step 3: Verify every documented string exists in the source**

Run:
```bash
for s in "low_token_reality" "duplicate_header" "read the page"; do
  /usr/bin/grep -rqF "$s" src/dockit/ && echo "ok: $s" || echo "MISSING: $s"
done
.venv/bin/python -m pytest tests/test_skills.py -q 2>&1 | tail -1
```
Expected: three `ok:` lines and the skill validator passing. A `MISSING:` means the doc and the code disagree — fix the doc.

- [ ] **Step 4: Commit**

```bash
git add skills/
git commit -m "docs: document the low_token_reality suspect reason

Second reason alongside duplicate_header, in the same voice: the table is
still written but flagged when its cells contain tokens that are not words on
the page. Records that it is stream-only and why, and that codegen skips a
flagged table rather than drawing it."
```

---

## Final verification

- [ ] **Full suite**

Run:
```bash
.venv/bin/python -m pytest -q --ignore=tests/test_convert_html_fidelity.py \
  --deselect tests/test_install.py::test_the_mit_claim_is_backed_by_a_licence_file
```
Expected: `861 passed, 2 skipped, 1 deselected` — Task 0's 843 plus exactly the 18 tests this plan adds. A different number means a test was lost or skipped.

- [ ] **Success criteria 1-4 on real documents**

Run:
```bash
rm -rf /tmp/tr_final && .venv/bin/python -m dockit ingest file_input/tes4.pdf -o /tmp/tr_final >/dev/null
.venv/bin/python -c "
from dockit.docpack import DocPack
m = DocPack.open('/tmp/tr_final').manifest()
print('tes4 suspect:', [e.get('suspect') for e in m['tables']])
"
```
Expected: `['low_token_reality']`. Criteria 2-4 are covered by Task 2's fixture tests.

- [ ] **Criterion 5 — the flag reaches the CLI and JSON**

Run:
```bash
.venv/bin/python -m dockit table /tmp/tr_final p0001_t01 2>&1 | /usr/bin/head -3
.venv/bin/python -m dockit convert /tmp/tr_final --to json -o /tmp/tr_final.json >/dev/null
/usr/bin/grep -o '"suspect": *"[^"]*"' /tmp/tr_final.json | /usr/bin/head -2
```
Expected: the `dockit table` receipt warns "suspect (low_token_reality) — read the page to confirm"; the JSON carries `"suspect": "low_token_reality"`.

- [ ] **Criterion 6 — codegen**

Covered by Task 3's three tests. Spot-check:
```bash
.venv/bin/python -m dockit codegen /tmp/tr_final --target fpdf --mode template -o /tmp/tr_final.php
php -l /tmp/tr_final.php
```
Expected: `ok:true` with a suspect-skip warning in the receipt, and lint clean.

- [ ] **Criteria 7-8 — Word untouched**

Re-run Task 3 Step 7 in full. `MISMATCHES: 0`, exactly `297 passed`, and `git diff --stat -- src/dockit/convert/` prints nothing.

---

## Self-Review

**Spec coverage:**

| Spec section | Task |
| --- | --- |
| §3.1 The metric | 1 |
| §3.2 The threshold | 1 (constant + the band test) |
| §3.3 Where the code lives, not shared | 1 (the module comment) |
| §3.4 The flag | 2 |
| §3.5 The one consumer change | 3 |
| §4 What changes in existing output | 2 step 5's stop-on-failure instruction |
| §5 The Word gate | 0 (baseline), 3 step 7, Final verification |
| §6 Error handling | 1 (the `None` cases) |
| §7 Testing strategy | Global Constraints; every task's tests |
| §8 Success criteria | Final verification |
| §9 Files in scope | File paths in each task |
| §10 Non-goals | No task retunes detection, changes the lattice-only rule, deletes a table, or touches `convert/` |

**Placeholder scan:** none — every step carries its actual code or command. Task 3 step 4 and Task 4 step 2 describe an edit in prose rather than a diff; both name the exact file, the exact condition or content to change, and the constraint on what must not change, because the surrounding code is short and reading it first is part of the step.

**Type consistency:** `_token_reality(rows, page_words) -> float | None` is called once, in Task 2, with `rows` and the `page_words` already in scope at `extract_tables`'s line 619. `_page_tokens(words)` takes pdfplumber word dicts and is called only by `_token_reality`. `TOKEN_REALITY_MIN` is read in Task 1's band test and Task 2's comparison. The `suspect` value string `"low_token_reality"` appears in Tasks 2, 3 and 4 and is spelled identically in each.

**One thing I checked rather than assumed:** whether flagging `tight_ledger` would move existing expectations. It does not — the fixture is referenced only by `conftest.py:95`, its builder in `fixtures.py`, a round-trip check in `test_fixtures.py:44`, and a docstring in `test_ingest_digital.py:283`, none of which assert warnings or `suspect`. Task 2 step 5 still says to stop if a pre-existing test fails, because a fixture I did not measure could cross the threshold.
