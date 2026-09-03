# Font Enrichment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every font fact the source PDF already carries survive all the way into converted Word output — family, size, weight, slant, colour — including inside tables, where it is currently discarded entirely.

**Architecture:** One new pure module (`ingest/fonts.py`) owns font-string and colour normalisation, with no PDF or Word dependency so it is directly unit-testable. Ingest calls it to enrich each block's existing `font` dict and to attach two font scalars per table. The two Word converters then read those fields instead of falling back to Word's defaults. Every contract change is additive: existing keys keep their names, types, and meanings.

**Tech Stack:** Python 3.14, pdfplumber (already a dependency, supplies `fontname`/`size`/`non_stroking_color`), python-docx (already a dependency), pytest.

**Spec:** `docs/superpowers/specs/2026-09-03-custom-report-ai-design.md` — this plan implements sub-project 1 of §15, scoped by §5 (Font enrichment) and §3 (Contract changes).

## Global Constraints

- Repo `/var/www/project-ai`, branch `dockit-implementation`. Git is **local only**. There is a remote named `origin`, added deliberately by the repo owner: never run `git push`, `git fetch`, `git pull`, `git remote add`, or any command that contacts a network.
- **Shell hazard:** `cat` is aliased to `bat`, which is not installed. This silently breaks `cmd > file <<EOF` heredocs and `git commit -m "$(cat <<EOF ... EOF)"`. Write file content with the Write/Edit tools and commit with `git commit -F <tmpfile>`.
- **Licensing:** permissive only. No AGPL anywhere in the default install path — no PyMuPDF/`fitz`, no Ghostscript. No new third-party dependency is needed by this plan; do not add one.
- **Baseline:** `uv run pytest -q` must report `348 passed` and **0 warnings** before you start. This project holds a strict zero-warnings standard; if a change surfaces a new warning in the suite, capture and assert it properly rather than leaving it in the summary.
- **Additive contract only.** `role` keeps exactly its four values (`heading`, `body`, `table`, `figure`) — it is not extended and not replaced. Existing keys (`font.name`, `font.size`) keep their names, types, and meanings.
- **The manifest must never grow with cell count.** Per-cell table geometry was already removed from the manifest for exactly this reason (commit `3385b08`: `cell_bbox` was 92% of a 14,730-byte manifest). Table font is therefore **two scalars per table**, not per cell.
- **Read-only:** everything under `example_dokumen/` is a real user's private documents (student records, proprietary templates). It is gitignored. You may read and ingest from it; never modify, move, or commit any file under it.
- Do not touch `src/dockit/ingest/detect.py`, the block-segmentation logic in `textlayer.py` (`_columns`, `_lines`, `_gap_threshold`, `_starts_new_block`), table extraction geometry (`is_continuation`, `is_adjacent`, `detect_adjacent`, `match_continuations`), the receipt contract, the retrieval commands, or `ops/`.
- `$SCRATCH` in the commands below means your session's scratchpad directory. Set it once (`SCRATCH=<your scratchpad path>`) and keep every commit message file, throwaway docpack, and converted output inside it. Nothing temporary belongs in the repo root or in `/tmp`.

## Out of scope for this plan

Named so a reader does not take them for oversights:

- **Reading embedded font programs with `fontTools`** for a true family name when the PDF's own name is opaque even after prefix stripping. Spec §5 marks this optional and low priority, and the subset prefix carries the family in the common case (verified on this repo's example documents). Revisit only if a real document produces a family name a converter cannot use.
- **`label` / `label_confidence` / `region`** on blocks. Those are spec §3 fields belonging to sub-projects 2 and 3 (`layout-merge`, region typing); adding them here would ship a field nothing populates.
- **Font approximation for scanned pages** (serif/sans, weight, size from glyph height). Spec §1 rules it out as a non-goal: the data is absent from the file, and this plan reports it as `null` rather than guessing.

---

### Task 1: `ingest/fonts.py` — pure font and colour normalisation

**Files:**
- Create: `src/dockit/ingest/fonts.py`
- Test: `tests/test_ingest_fonts.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `strip_subset_prefix(name: str) -> str`
  - `split_style(name: str) -> tuple[str, str]` — returns `(family, style_token)`; `style_token` is `""` when no recognised style suffix is present.
  - `describe(name: str) -> dict` — returns `{"family": str, "bold": bool, "italic": bool}`
  - `color_to_hex(raw) -> str | None` — returns `"#rrggbb"` or `None`
  - `dominant(values: list) -> object | None`

- [ ] **Step 1: Write the failing test**

Create `tests/test_ingest_fonts.py`:

```python
"""Pure font-string and colour normalisation -- no PDF, no Word."""

import pytest

from dockit.ingest import fonts


@pytest.mark.parametrize("raw, expected", [
    # A PDF subset prefix is exactly six uppercase letters and a '+'.
    ("BAAAAA+LiberationSerif", "LiberationSerif"),
    ("CAAAAA+LiberationSerif-Bold", "LiberationSerif-Bold"),
    # Not a subset prefix: wrong length, wrong case, no '+'.
    ("ABCDE+Arial", "ABCDE+Arial"),
    ("abcdef+Arial", "abcdef+Arial"),
    ("Arial", "Arial"),
    ("", ""),
])
def test_strip_subset_prefix(raw, expected):
    assert fonts.strip_subset_prefix(raw) == expected


@pytest.mark.parametrize("raw, family, style", [
    # Real names observed in this repo's own example documents.
    ("BAAAAA+LiberationSerif", "LiberationSerif", ""),
    ("CAAAAA+LiberationSerif-Bold", "LiberationSerif", "Bold"),
    # PDF base-14 and common producer spellings.
    ("Times-Roman", "Times", "Roman"),
    ("Courier-BoldOblique", "Courier", "BoldOblique"),
    ("Arial,Bold", "Arial", "Bold"),
    ("Arial-BoldMT", "Arial", "BoldMT"),
    ("Calibri-Italic", "Calibri", "Italic"),
    # An unrecognised suffix is NOT a style: keep the whole name as family,
    # or a font genuinely called "Foo-Condensed" loses half its identity.
    ("Foo-Condensed", "Foo-Condensed", ""),
    ("LiberationSerif", "LiberationSerif", ""),
])
def test_split_style(raw, family, style):
    assert fonts.split_style(raw) == (family, style)


def test_describe_reports_family_weight_and_slant():
    assert fonts.describe("CAAAAA+LiberationSerif-Bold") == {
        "family": "LiberationSerif", "bold": True, "italic": False}
    assert fonts.describe("Courier-BoldOblique") == {
        "family": "Courier", "bold": True, "italic": True}
    assert fonts.describe("BAAAAA+LiberationSerif") == {
        "family": "LiberationSerif", "bold": False, "italic": False}
    assert fonts.describe("") == {"family": "", "bold": False, "italic": False}


@pytest.mark.parametrize("name", [
    "CAAAAA+LiberationSerif-Bold", "Arial-BoldMT", "Arial,Bold",
    "Courier-BoldOblique", "BAAAAA+LiberationSerif", "Times-Roman", "",
])
def test_describe_bold_matches_the_legacy_substring_rule_exactly(name):
    """`bold` MUST stay byte-identical to the rule role classification has
    always used (textlayer._make_block / ocr.py: `"bold" in name.lower()`).

    Deriving it from the parsed style token instead would be tidier and
    would also silently change which blocks classify as headings -- role
    classification consults `bold`, and this task is not allowed to move
    any role boundary. So `describe` computes `family` and `italic` from
    the parsed token but `bold` from the raw substring, and this test is
    what stops a future tidy-up from quietly re-classifying headings.
    """
    assert fonts.describe(name)["bold"] == ("bold" in name.lower())


@pytest.mark.parametrize("raw, expected", [
    # pdfplumber gives grayscale as a 1-tuple, RGB as a 3-tuple, CMYK as a
    # 4-tuple. Both of the first two appear in one real document.
    ((0.0, 0.0, 0.0), "#000000"),
    ((1.0, 1.0, 1.0), "#ffffff"),
    ((0,), "#000000"),
    ((1,), "#ffffff"),
    ((0.5,), "#808080"),
    ((0.0, 0.0, 0.0, 0.0), "#ffffff"),   # CMYK all-zero is white
    ((0.0, 0.0, 0.0, 1.0), "#000000"),   # pure K
    # Unknown shapes report unknown rather than guessing a colour.
    (None, None),
    ((), None),
    ((0.0, 0.0), None),
    ("black", None),
])
def test_color_to_hex(raw, expected):
    assert fonts.color_to_hex(raw) == expected


def test_dominant_picks_the_most_common_value_ties_to_first_seen():
    assert fonts.dominant(["a", "b", "a"]) == "a"
    assert fonts.dominant(["b", "a"]) == "b"      # tie -> first seen
    assert fonts.dominant([]) is None
    assert fonts.dominant([None, None]) is None
    # None values never win over a real one, however many there are.
    assert fonts.dominant([None, None, "a"]) == "a"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_ingest_fonts.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'dockit.ingest.fonts'`

- [ ] **Step 3: Write minimal implementation**

Create `src/dockit/ingest/fonts.py`:

```python
"""Font-string and colour normalisation.

Deliberately pure: no pdfplumber, no python-docx, nothing that needs a
document. A PDF font name is a small string-parsing problem with a lot of
producer-specific spellings, and the only way to keep it honest is to pin
every spelling in a table of examples (see tests/test_ingest_fonts.py).
"""

import collections
import re

# A PDF subset prefix is exactly six uppercase letters and a '+', e.g.
# "BAAAAA+LiberationSerif". Passed to Word verbatim it names a font no
# system has, and Word substitutes silently -- which is why the family has
# to be split out before it reaches a converter.
_SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")

# Style tokens are matched against a closed list rather than "anything
# after the dash", because a suffix is not always a style: a font really
# called "Foo-Condensed" would otherwise be reported as family "Foo".
# Order matters only for readability; matching is exact (case-insensitive)
# against the token with any trailing foundry initials removed.
_STYLE_WORDS = frozenset({
    "regular", "roman", "book", "normal",
    "bold", "italic", "oblique", "bolditalic", "boldoblique",
    "light", "lightitalic", "medium", "mediumitalic",
    "semibold", "semibolditalic", "demibold",
    "black", "blackitalic", "heavy",
})

# Trailing foundry initials seen on real names: Arial-BoldMT,
# TimesNewRomanPS-BoldMT. Stripped only to test the token against
# _STYLE_WORDS; the token itself is returned unchanged.
_FOUNDRY_SUFFIX = re.compile(r"(mt|ps|std|pro)$")


def strip_subset_prefix(name: str) -> str:
    return _SUBSET_PREFIX.sub("", name or "")


def split_style(name: str) -> tuple[str, str]:
    """`(family, style_token)`; `style_token` is "" when the name carries no
    recognised style suffix, in which case the whole name is the family."""
    bare = strip_subset_prefix(name)
    for separator in ("-", ","):
        head, sep, tail = bare.rpartition(separator)
        if not sep or not head:
            continue
        probe = _FOUNDRY_SUFFIX.sub("", tail.lower())
        if probe in _STYLE_WORDS:
            return head, tail
    return bare, ""


def describe(name: str) -> dict:
    """`{"family", "bold", "italic"}` for a raw PDF font name.

    `bold` is computed from the RAW substring, not from the parsed style
    token, and must stay that way: role classification consults it (see
    textlayer._make_block), so deriving it differently would move heading
    boundaries as a side effect of a font-metadata change. `family` and
    `italic` come from the parsed token.
    """
    name = name or ""
    family, style = split_style(name)
    token = style.lower()
    return {
        "family": family,
        "bold": "bold" in name.lower(),
        "italic": "italic" in token or "oblique" in token,
    }


def color_to_hex(raw) -> str | None:
    """pdfplumber's `non_stroking_color` -> "#rrggbb", or None if unknown.

    A 1-tuple is grayscale, a 3-tuple RGB, a 4-tuple CMYK -- both of the
    first two appear in a single real document. Anything else reports
    unknown rather than inventing a colour, because a wrong colour is
    worse than an absent one for a template a human will edit.
    """
    if not isinstance(raw, (tuple, list)) or not raw:
        return None
    try:
        values = [float(v) for v in raw]
    except (TypeError, ValueError):
        return None
    if len(values) == 1:
        gray = values[0]
        rgb = (gray, gray, gray)
    elif len(values) == 3:
        rgb = tuple(values)
    elif len(values) == 4:
        c, m, y, k = values
        rgb = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    else:
        return None
    channels = [max(0, min(255, round(v * 255))) for v in rgb]
    return "#{:02x}{:02x}{:02x}".format(*channels)


def dominant(values: list):
    """The most common non-None value, ties broken by first appearance.

    Used for "what font/colour is this block, really" where a single stray
    glyph must not outvote the run it sits in. Counter.most_common is
    insertion-ordered for equal counts on Python 3.7+, which gives the
    tie-break for free.
    """
    counts = collections.Counter(v for v in values if v is not None)
    if not counts:
        return None
    return counts.most_common(1)[0][0]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_ingest_fonts.py -q`
Expected: PASS, and `uv run pytest -q` still reports 348 + the new tests, 0 warnings.

- [ ] **Step 5: Commit**

```bash
git add src/dockit/ingest/fonts.py tests/test_ingest_fonts.py
git commit -F $SCRATCH/msg.txt   # write the message with the Write tool first
```

Message subject: `feat: add pure font-string and colour normalisation`

---

### Task 2: enrich each block's `font` dict

**Files:**
- Modify: `src/dockit/ingest/textlayer.py` — `_make_block` (~line 227) and `extract_blocks`
- Modify: `src/dockit/ingest/ocr.py` — the block dict built around line 184
- Modify: `skills/doc-ingest/SKILL.md` — the block-shape documentation
- Test: `tests/test_ingest_digital.py`, `tests/test_ingest_ocr.py`

**Interfaces:**
- Consumes: `fonts.describe`, `fonts.color_to_hex`, `fonts.dominant` from Task 1.
- Produces: every block's `font` dict gains `family: str | None`, `bold: bool | None`, `italic: bool | None`, `color: str | None`. `name` and `size` are unchanged. Text-layer blocks always populate all six; OCR blocks populate `name`/`size` and set the rest to `None`, meaning *unknown* — not `False`.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_ingest_digital.py`:

```python
def test_block_font_carries_family_weight_slant_and_colour(
        heading_prose_table_pdf, tmp_path):
    """The raw `name`/`size` keep their meaning; the derived facts are
    added beside them so a converter never has to parse a font name."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(heading_prose_table_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    text_blocks = [b for b in blocks if b["role"] != "table"]
    assert text_blocks, "fixture should have at least one text block"

    for block in text_blocks:
        font = block["font"]
        # Existing contract, unchanged.
        assert set(("name", "size")) <= set(font)
        # New, additive.
        assert isinstance(font["family"], str)
        assert isinstance(font["bold"], bool)
        assert isinstance(font["italic"], bool)
        # No subset prefix survives into `family` -- Word would substitute.
        assert "+" not in font["family"]
        assert font["color"] is None or font["color"].startswith("#")


def test_block_font_family_strips_the_subset_prefix_from_a_real_document():
    """Pinned against this repo's own example document, whose text layer
    uses LiberationSerif with a 'BAAAAA+'/'CAAAAA+' subset prefix."""
    import pathlib
    from dockit.ingest import fonts
    import pdfplumber

    src = pathlib.Path("example_dokumen/79d7470c-7a04-456b-8cc7-b8a903840ba8.pdf")
    if not src.is_file():
        import pytest
        pytest.skip("real example document not present")
    with pdfplumber.open(src) as pdf:
        names = {w["fontname"] for w
                 in pdf.pages[0].extract_words(extra_attrs=["fontname"])}
    families = {fonts.describe(n)["family"] for n in names}
    assert families == {"LiberationSerif"}
```

Append to `tests/test_ingest_ocr.py`:

```python
def test_ocr_block_font_reports_unknown_rather_than_false(scanned_pdf, tmp_path):
    """OCR sees pixels: family, weight, slant and colour are genuinely
    unknown, and must be reported as None. Reporting `bold: False` would
    be a fabricated fact -- a converter cannot tell it apart from a
    measured "this text is not bold"."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(scanned_pdf, tmp_path / "dp", ocr="force", lang="eng")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    text_blocks = [b for b in blocks if b["role"] != "table"]
    assert text_blocks
    for block in text_blocks:
        font = block["font"]
        assert font["name"] == "ocr"
        assert isinstance(font["size"], (int, float))
        assert font["family"] is None
        assert font["bold"] is None
        assert font["italic"] is None
        assert font["color"] is None
```

Both fixtures already exist in `tests/conftest.py` (`heading_prose_table_pdf`
gives a heading, a prose paragraph and a ruled table; `scanned_pdf` is a
rasterised page with no text layer). Create no new fixtures in this task.

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_ingest_digital.py -k font tests/test_ingest_ocr.py -k font -q`
Expected: FAIL with `KeyError: 'family'`

- [ ] **Step 3: Write minimal implementation**

In `src/dockit/ingest/textlayer.py`, add the import beside the existing `roles` import:

```python
from . import fonts
```

Replace `_make_block`'s returned `font` value:

```python
        "font": {"name": name, "size": round(size, 2),
                 **fonts.describe(name), "color": None},
```

`fonts.describe` supplies `family`, `bold` and `italic`; `color` is filled in afterwards by `_assign_colors`, because it cannot be derived from the font name.

Then add, in the same module:

```python
def _assign_colors(blocks: list[dict], chars: list[dict]) -> None:
    """Fill each block's `font["color"]` from the characters inside it.

    Colour is read from `page.chars` in a separate pass rather than added
    to `extract_words(extra_attrs=...)`. That looks like the obvious place
    for it and is a trap: `extra_attrs` splits a word wherever the
    attribute changes, so adding colour there changes word segmentation,
    which feeds _lines, _columns and the gap thresholds -- i.e. it would
    silently re-open the block-segmentation behaviour this task is not
    allowed to touch.

    A block's colour is the dominant colour of its characters, not the
    first one's: a single differently-coloured glyph must not repaint the
    run it sits in.
    """
    for block in blocks:
        x0, top, x1, bottom = block["bbox"]
        values = [tuple(char["non_stroking_color"])
                  for char in chars
                  if char.get("non_stroking_color") is not None
                  and x0 <= (char["x0"] + char["x1"]) / 2 <= x1
                  and top <= (char["top"] + char["bottom"]) / 2 <= bottom]
        block["font"]["color"] = fonts.color_to_hex(fonts.dominant(values))
```

Call it in `extract_blocks` immediately before each of its two `return` statements — i.e. after the block list is complete but before ordering/ids are assigned — passing `page.chars`:

```python
    _assign_colors(blocks, page.chars)
```

In `src/dockit/ingest/ocr.py`, replace the block's `font` value:

```python
            # OCR sees pixels. family/bold/italic/colour are UNKNOWN, and
            # None says so; False would be a fabricated measurement a
            # consumer could not distinguish from a real one.
            "font": {"name": "ocr", "size": round(size, 2),
                     "family": None, "bold": None, "italic": None,
                     "color": None},
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest -q`
Expected: PASS, all previous tests included, 0 warnings. If any existing test asserted the exact key set of a `font` dict, update that assertion — the change is additive and the test was over-specified.

- [ ] **Step 5: Document the new block shape**

In `skills/doc-ingest/SKILL.md`, find the block-shape documentation and extend the `font` description to list all six keys, stating plainly that on OCR'd pages `family`/`bold`/`italic`/`color` are `null` because they are unknown, not because they are absent.

- [ ] **Step 6: Commit**

```bash
git add src/dockit/ingest/textlayer.py src/dockit/ingest/ocr.py \
        skills/doc-ingest/SKILL.md \
        tests/test_ingest_digital.py tests/test_ingest_ocr.py
git commit -F $SCRATCH/msg.txt
```

Message subject: `feat: carry font family, weight, slant and colour on every block`

---

### Task 3: two font scalars per table

**Files:**
- Modify: `src/dockit/ingest/tables.py` — the entry dict at ~line 507
- Modify: `src/dockit/ingest/__init__.py` — `table_index.append` at ~line 238
- Modify: `skills/doc-ingest/SKILL.md` — the table-entry field list
- Test: `tests/test_ingest_tables.py`, `tests/test_docpack.py`

**Interfaces:**
- Consumes: `fonts.describe`, `fonts.dominant` from Task 1.
- Produces: each manifest table entry gains `font` and `header_font`, each a dict of the same shape as a block's font (`name`, `size`, `family`, `bold`, `italic`, `color`), or `None` when no words could be measured inside the table.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_ingest_tables.py`:

```python
def test_table_entry_carries_two_font_scalars(table_pdf, tmp_path):
    """A table gets exactly two font values -- body and header row -- not
    one per cell. Per-cell font on a 65x7 table is 455 values, which is
    the mistake `cell_bbox` already made and paid for (3385b08)."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    entry = DocPack.open(tmp_path / "dp").manifest()["tables"][0]

    for key in ("font", "header_font"):
        assert key in entry, f"table entry should carry {key}"
        assert entry[key] is None or set(entry[key]) == {
            "name", "size", "family", "bold", "italic", "color"}
    # No per-cell font structure anywhere on the entry.
    assert "cell_font" not in entry
    assert not any(k.endswith("_fonts") for k in entry)


def test_table_header_font_is_measured_separately_from_the_body(table_pdf,
                                                                tmp_path):
    """The header row is the one row whose font routinely differs from the
    body, and a template needs it right: it is what a Word table's repeated
    header row renders in.

    `table_pdf` already draws exactly this shape -- see
    fixtures.make_table_pdf's `"B" if index == 0 else ""` -- and measures
    (verified 2026-09-03) as Helvetica-Bold 11pt on the header row and
    Helvetica 11pt on the body rows.
    """
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    entry = DocPack.open(tmp_path / "dp").manifest()["tables"][0]
    assert entry["header_font"]["family"] == "Helvetica"
    assert entry["header_font"]["bold"] is True
    assert entry["font"]["family"] == "Helvetica"
    assert entry["font"]["bold"] is False
```

`table_pdf` already exists in `tests/conftest.py` and is already registered
for the byte-reproducibility check, so this task adds no fixture.

Append to `tests/test_docpack.py`, beside the existing manifest-size test:

```python
def test_table_font_does_not_scale_with_table_size(real_sejajar_geometry_pdf,
                                                   tmp_path):
    """Two scalars per table, so the manifest stays an index. This is the
    same invariant `test_manifest_does_not_scale_with_table_cell_count`
    protects; font must not reintroduce what cell_bbox was moved out for."""
    import json
    from dockit.ingest import ingest

    ingest(real_sejajar_geometry_pdf, tmp_path / "dp")
    raw = (tmp_path / "dp" / "manifest.json").read_text()
    manifest = json.loads(raw)
    per_table = len(raw) / max(1, len(manifest["tables"]))
    total_cells = sum(e["row_count"] * e["cols"] for e in manifest["tables"])
    assert total_cells > 100, "fixture should be big enough to matter"
    # Bytes per table must not track cell count: a per-cell font structure
    # on this fixture would be hundreds of entries per table.
    assert per_table < 900, f"{per_table:.0f} bytes/table suggests per-cell data"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_ingest_tables.py -k font -q`
Expected: FAIL — `AssertionError: table entry should carry font`

- [ ] **Step 3: Write minimal implementation**

In `src/dockit/ingest/tables.py`, add `from . import fonts` beside the existing imports, and add:

```python
def _words_in(words, bbox) -> list[dict]:
    """Words whose centre falls inside `bbox`.

    Filters an already-extracted word list rather than calling
    `page.crop(bbox).extract_words()`: crop raises when a bbox strays a
    hair outside the page box, and a table's bbox comes from
    find_tables rather than from a guaranteed-inside rectangle.
    """
    x0, top, x1, bottom = bbox
    return [w for w in words
            if x0 <= (w["x0"] + w["x1"]) / 2 <= x1
            and top <= (w["top"] + w["bottom"]) / 2 <= bottom]


def _font_of(words) -> dict | None:
    """One font dict for a set of words, or None if there are none.

    Same six keys as a block's font (see textlayer._make_block) so a
    consumer reads tables and prose through one shape. Both the name and
    the size are the DOMINANT values, not the first word's: a table's
    body is many words and one oddity must not speak for it.
    """
    if not words:
        return None
    name = fonts.dominant([w.get("fontname") or "" for w in words]) or ""
    size = fonts.dominant([round(float(w.get("size") or 0.0), 2)
                           for w in words])
    color = fonts.color_to_hex(fonts.dominant(
        [tuple(w["non_stroking_color"]) for w in words
         if w.get("non_stroking_color") is not None]))
    return {"name": name, "size": size, **fonts.describe(name),
            "color": color}
```

Word dicts from `extract_words` do not carry `non_stroking_color` unless
asked for, and asking for it in `extra_attrs` changes word segmentation
(see Task 2's note). `_font_of` therefore tolerates its absence and
reports `color: None` in that case; the table's colour is a nice-to-have,
its family/size/weight are the point.

In `extract_tables`, extract the page's words once before the candidate
loop:

```python
    page_words = page.extract_words(extra_attrs=["fontname", "size"])
```

and inside the loop where `entry` is built, after the existing keys:

```python
                body_words = _words_in(page_words, table.bbox)
                entry["font"] = _font_of(body_words)
                # The header row's own band. With per-cell geometry the
                # first row's cells give it exactly; without (a stream
                # table), fall back to the top 1/nrows of the table box,
                # which is the best available estimate and is only ever
                # used for a table whose structure is already distrusted.
                header_bbox = None
                if cell_bbox and cell_bbox[0]:
                    present = [c for c in cell_bbox[0] if c is not None]
                    if present:
                        header_bbox = [min(c[0] for c in present),
                                       min(c[1] for c in present),
                                       max(c[2] for c in present),
                                       max(c[3] for c in present)]
                if header_bbox is None and rows:
                    x0, top, x1, bottom = table.bbox
                    header_bbox = [x0, top, x1,
                                   top + (bottom - top) / max(1, len(rows))]
                entry["header_font"] = _font_of(
                    _words_in(page_words, header_bbox)) if header_bbox else None
```

In `src/dockit/ingest/__init__.py`, add the two keys to the
`table_index.append({...})` dict:

```python
                    "font": entry.get("font"),
                    "header_font": entry.get("header_font"),
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest -q`
Expected: PASS, 0 warnings. Then confirm the manifest actually stayed small on the real document:

```bash
env -u VIRTUAL_ENV PATH="/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin" \
  dockit ingest "example_dokumen/Transkrip Akademik - 1674201165.pdf" -o $SCRATCH/fontpack
wc -c $SCRATCH/fontpack/manifest.json
```

Expected: a little over the pre-task 1,187 bytes (two font dicts per table), and nowhere near the 14,752 bytes it reached when per-cell data lived there.

- [ ] **Step 5: Document the new table fields**

In `skills/doc-ingest/SKILL.md`, add `font` and `header_font` to the table-entry field enumeration (which already lists `id`, `page`, `row_count`, `cols`, `header`, `strategy`, `confidence`, `continues`, `adjacent`, `suspect`), stating that they are two per-table values rather than per-cell, and that either may be `null` when no words could be measured.

- [ ] **Step 6: Commit**

```bash
git add src/dockit/ingest/tables.py src/dockit/ingest/__init__.py \
        skills/doc-ingest/SKILL.md \
        tests/test_ingest_tables.py tests/test_docpack.py
git commit -F $SCRATCH/msg.txt
```

Message subject: `feat: measure a body and header font for every table`

---

### Task 4: `to_docx` applies font

**Files:**
- Modify: `src/dockit/convert/docx.py`
- Modify: `skills/doc-convert/SKILL.md`
- Test: `tests/test_convert_docx_advanced.py`

**Interfaces:**
- Consumes: the block `font` dict from Task 2 and the table `font`/`header_font` from Task 3.
- Produces: `_apply_font(run, font: dict | None) -> None` (module-private; no other task calls it).

- [ ] **Step 1: Write the failing test**

Append to `tests/test_convert_docx_advanced.py`:

```python
def test_docx_paragraph_runs_carry_the_source_font(heading_prose_table_pdf,
                                                   tmp_path):
    """Before this, `convert/docx.py` never read font information at all
    -- grep for "font" in it returned nothing -- so every converted
    document rendered in Word's default face regardless of the source."""
    from docx import Document
    from dockit import convert
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(heading_prose_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    blocks = [b for b in pack.page_blocks(1) if b["role"] != "table"]
    expected = {b["font"]["family"] for b in blocks if b["font"]["family"]}
    assert expected, "fixture should have a measurable font family"

    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    seen = {run.font.name for p in document.paragraphs for run in p.runs
            if run.font.name}
    assert seen and seen <= expected
    # A subset-prefixed name would name a font no system has.
    assert not any("+" in name for name in seen)


def test_docx_table_cells_carry_the_table_font(table_pdf,
                                               tmp_path):
    """Header row renders in the header font, body rows in the body font."""
    from docx import Document
    from dockit import convert
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]

    out = convert.to_docx(pack, tmp_path / "o.docx")
    table = Document(str(out)).tables[0]

    def one_run(cell):
        return cell.paragraphs[0].runs[0]

    assert one_run(table.rows[0].cells[0]).font.bold is True
    assert one_run(table.rows[0].cells[0]).font.name == \
        entry["header_font"]["family"]
    assert one_run(table.rows[1].cells[0]).font.bold is False
    assert one_run(table.rows[1].cells[0]).font.name == entry["font"]["family"]


def test_docx_font_is_left_alone_when_the_source_reports_unknown(scanned_pdf,
                                                                 tmp_path):
    """An OCR'd page reports family/weight as None (unknown). The converter
    must then set nothing and let Word's default stand, rather than writing
    a guessed value that looks measured."""
    from docx import Document
    from dockit import convert
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(scanned_pdf, tmp_path / "dp", ocr="force", lang="eng")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")
    for paragraph in Document(str(out)).paragraphs:
        for run in paragraph.runs:
            assert run.font.name is None
            assert run.font.bold is None
            assert run.font.italic is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_convert_docx_advanced.py -k font -q`
Expected: FAIL — `assert seen and seen <= expected` fails because `seen` is empty; no run carries a font.

- [ ] **Step 3: Write minimal implementation**

In `src/dockit/convert/docx.py`, add:

```python
def _apply_font(run, font: dict | None) -> None:
    """Set a run's face from a docpack font dict.

    Every field is optional and a missing or None value means UNKNOWN, in
    which case nothing is set and Word's own default stands. That
    distinction matters: an OCR'd page genuinely does not know its font
    (ingest/ocr.py reports None, not False), and writing a guess there
    would be indistinguishable from a measurement.

    `family` is used, never `name`: `name` is the raw PDF string, often
    subset-prefixed ("BAAAAA+LiberationSerif"), which names no installed
    font and makes Word substitute silently.
    """
    if not font:
        return
    from docx.shared import Pt, RGBColor

    family = font.get("family")
    if family:
        run.font.name = family
    size = font.get("size")
    if size:
        run.font.size = Pt(size)
    if font.get("bold") is not None:
        run.font.bold = bool(font["bold"])
    if font.get("italic") is not None:
        run.font.italic = bool(font["italic"])
    color = font.get("color")
    if color:
        try:
            run.font.color.rgb = RGBColor.from_string(
                color.lstrip("#").upper())
        except ValueError:
            pass   # a malformed colour is not worth failing a conversion
```

In `to_docx`'s per-block loop, apply it to the runs the existing calls create:

```python
            if block["role"] == "heading":
                paragraph = document.add_heading(block["text"],
                                                 level=_LEVEL["heading"])
            elif block["text"].strip():
                paragraph = document.add_paragraph(block["text"])
            else:
                continue
            for run in paragraph.runs:
                _apply_font(run, block.get("font"))
```

Applying an explicit face over `add_heading`'s style is deliberate: the
source document's own heading font is a measurement, and Word resolves a
direct run property over a style.

In the table-writing loop, take the two fonts from the head entry and
apply them per row:

```python
            body_font = entry.get("font")
            header_font = entry.get("header_font") or body_font
            ...
            for r, row in enumerate(all_rows):
                row_font = header_font if (header and r == 0) else body_font
                for c, cell in enumerate(row):
                    if c < len(table.rows[r].cells):
                        target = table.rows[r].cells[c]
                        target.text = cell
                        for paragraph in target.paragraphs:
                            for run in paragraph.runs:
                                _apply_font(run, row_font)
```

A side-by-side group adopts its leftmost member's fonts: the group renders
as one Word table, so it has one body font and one header font to give.
Note it in a comment.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest -q`
Expected: PASS, 0 warnings.

- [ ] **Step 5: Verify against the real document**

```bash
env -u VIRTUAL_ENV PATH="/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin" bash -c '
  dockit ingest "example_dokumen/79d7470c-7a04-456b-8cc7-b8a903840ba8.pdf" -o $SCRATCH/fp
  dockit convert $SCRATCH/fp --to docx -o $SCRATCH/fp.docx'
uv run python -c "
import docx
d = docx.Document('$SCRATCH/fp.docx')
print({r.font.name for p in d.paragraphs for r in p.runs if r.font.name})
t = d.tables[0]
print(t.rows[0].cells[0].paragraphs[0].runs[0].font.name)
"
```

Expected: `{'LiberationSerif'}` — not `BAAAAA+LiberationSerif`, not `None`.

- [ ] **Step 6: Document it**

In `skills/doc-convert/SKILL.md`, state that `--to docx` now applies the source document's font family, size, weight, slant and colour; that unknown values (OCR'd pages) are left to Word's default rather than guessed; and that a merged side-by-side group renders in its leftmost member's fonts.

- [ ] **Step 7: Commit**

```bash
git add src/dockit/convert/docx.py skills/doc-convert/SKILL.md \
        tests/test_convert_docx_advanced.py
git commit -F $SCRATCH/msg.txt
```

Message subject: `feat: apply the source document's fonts in --to docx`

---

### Task 5: `docx_exact` stops discarding table-cell font

**Files:**
- Modify: `src/dockit/convert/docx_exact.py` — `_text_region` (~line 111) and `_table_regions` (~line 132)
- Test: `tests/test_convert_docx_exact.py`

**Interfaces:**
- Consumes: block `font` from Task 2, table `font`/`header_font` from Task 3, `pack.table_entry` (already exists).
- Produces: no new public names.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_convert_docx_exact.py`:

```python
def test_docx_exact_text_regions_use_the_family_not_the_raw_name(
        heading_prose_table_pdf, tmp_path):
    """`font_name` fed Word the raw, often subset-prefixed PDF string, so
    Word substituted silently. It must carry the parsed family."""
    from dockit.convert import docx_exact
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(heading_prose_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    regions = docx_exact._page_regions(pack, 1)
    names = {r["payload"].get("font_name") for r in regions
             if r["kind"] == "text" and r["payload"].get("font_name")}
    assert names
    assert not any("+" in name for name in names)


def test_docx_exact_table_cells_use_the_table_font(table_pdf,
                                                   tmp_path):
    """Table-cell regions used to hard-code font_name ""/font_size None, so
    every cell rendered in Word's default face. They now carry the table's
    measured body font, and the first row its header font."""
    from dockit.convert import docx_exact
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]
    regions = docx_exact._page_regions(pack, 1)

    cells = [r for r in regions if r["kind"] == "text"
             and r["payload"].get("cell_row") is not None]
    assert cells, "fixture should produce per-cell regions"
    header_cells = [r for r in cells if r["payload"]["cell_row"] == 0]
    body_cells = [r for r in cells if r["payload"]["cell_row"] > 0]
    assert header_cells and body_cells
    for region in header_cells:
        assert region["payload"]["font_name"] == entry["header_font"]["family"]
        assert region["payload"]["bold"] is True
    for region in body_cells:
        assert region["payload"]["font_name"] == entry["font"]["family"]
        assert region["payload"]["bold"] is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_convert_docx_exact.py -k "family_not_the_raw_name or table_cells_use" -q`
Expected: FAIL — the first on a `+` in the name, the second on `cell_row` being absent from the payload.

- [ ] **Step 3: Write minimal implementation**

In `_text_region`, use the parsed family and carry the slant through:

```python
def _text_region(block: dict) -> dict:
    font = block.get("font") or {}
    # `family`, never `name`: the raw name is often subset-prefixed
    # ("BAAAAA+LiberationSerif"), which names no installed font and makes
    # Word substitute silently. Falls back to the raw name for a docpack
    # written before font enrichment existed.
    family = font.get("family") or font.get("name") or ""
    return {"bbox": block["bbox"], "kind": "text",
            "payload": {"text": block.get("text", ""),
                        "font_name": family,
                        "font_size": font.get("size") or None,
                        "bold": bool(font.get("bold")),
                        "italic": bool(font.get("italic"))}}
```

In `_table_regions`, replace the hard-coded payload — and the comment
that explained why it was hard-coded, which no longer describes the code:

```python
        entry = pack.table_entry(table_id) or {}
        body_font = entry.get("font") or {}
        header_font = entry.get("header_font") or body_font
        regions = []
        for ri, bbox_row in enumerate(cell_bbox):
            if ri >= len(rows_text):
                continue
            text_row = rows_text[ri]
            cell_font = header_font if ri == 0 else body_font
            for ci, cell_bb in enumerate(bbox_row):
                if cell_bb is None or ci >= len(text_row):
                    continue
                # Table font is two per-table scalars, not per-cell (see
                # ingest/tables.py._font_of): the header row gets the
                # header font, every other row the body font. Enough for
                # a real table, which uses one or two faces, and it does
                # not make the manifest grow with cell count.
                regions.append({"bbox": cell_bb, "kind": "text",
                                "payload": {"text": text_row[ci],
                                            "font_name": cell_font.get("family") or "",
                                            "font_size": cell_font.get("size") or None,
                                            "bold": bool(cell_font.get("bold")),
                                            "italic": bool(cell_font.get("italic")),
                                            "cell_row": ri}})
        return regions or [_stub_region(block)]
```

If `_fill_cell` does not already read `italic` from a payload, extend it
the same way it reads `bold`, so the new field is not silently ignored.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest -q`
Expected: PASS, 0 warnings. Existing `docx_exact` font tests may assert the
raw prefixed name; update them — the prefixed name was the defect.

- [ ] **Step 5: Verify against the real document**

```bash
env -u VIRTUAL_ENV PATH="/usr/local/bin:/usr/bin:/bin:$HOME/.local/bin" bash -c '
  dockit convert $SCRATCH/fp --to docx-exact -o $SCRATCH/fpx.docx'
uv run python -c "
import docx
d = docx.Document('$SCRATCH/fpx.docx')
names = {r.font.name for t in d.tables for row in t.rows for c in row.cells
         for p in c.paragraphs for r in p.runs if r.font.name}
print(sorted(names))
"
```

Expected: `['LiberationSerif']` — previously empty, because every table
cell was written with no font at all.

- [ ] **Step 6: Commit**

```bash
git add src/dockit/convert/docx_exact.py tests/test_convert_docx_exact.py
git commit -F $SCRATCH/msg.txt
```

Message subject: `fix: give docx-exact table cells the table's measured font`

---

## Done when

- `uv run pytest -q` reports the full suite green with 0 warnings.
- Converting `example_dokumen/79d7470c-7a04-456b-8cc7-b8a903840ba8.pdf` with
  `--to docx` produces runs whose font name is `LiberationSerif` — in both
  paragraphs and table cells — and never a subset-prefixed name.
- `manifest.json` for `example_dokumen/Transkrip Akademik - 1674201165.pdf`
  stays close to its pre-task size, confirming font did not reintroduce
  per-cell growth.
- An OCR'd page's blocks report `family`/`bold`/`italic`/`color` as `null`,
  and its converted output sets no font at all.
