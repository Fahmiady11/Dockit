import pdfplumber
import pytest

from dockit.docpack import DocPack
from dockit.ingest import ingest
from dockit.ingest import tables as tables_mod
from tests import fixtures


def test_bordered_table_is_found_by_lattice(table_pdf, tmp_path):
    manifest = ingest(table_pdf, tmp_path / "dp")
    assert len(manifest["tables"]) == 1
    entry = manifest["tables"][0]
    assert entry["id"] == "p0001_t01"
    assert entry["header"] == fixtures.GROUND_TRUTH["table"]["header"]
    assert entry["row_count"] == 4
    assert entry["cols"] == 4
    assert entry["strategy"] == "lattice"


def test_a_table_ruled_only_down_its_columns_still_has_rows(
        column_ruled_table_pdf, tmp_path):
    """A source can rule its columns and leave its rows unruled. Lattice
    then reports one row per RULE -- a header and a single body row
    holding every course at once -- and every consumer downstream reads
    a table whose body is one cell containing the whole page.

    `tes3`'s transcript is the real case: 11 vertical rules and 3
    horizontal ones for 25 courses.

    Catches: taking lattice's row count at face value, and losing the
    wrapped course name -- the continuation must stay in ITS OWN row's
    cell rather than opening a row of its own."""
    ground = fixtures.GROUND_TRUTH["column_ruled_table"]
    manifest = ingest(column_ruled_table_pdf, tmp_path / "dp")
    entry = manifest["tables"][0]
    assert entry["strategy"] == "lattice"
    assert entry["unruled_rows"] is True
    assert entry["row_count"] == len(ground["rows"]) + 1  # + header

    rows = DocPack.open(tmp_path / "dp").table_rows("p0001_t01")
    assert rows[0] == ground["header"]
    assert rows[1:] == ground["rows"]


def test_a_row_s_shrunk_name_does_not_sort_before_its_own_code(
        mixed_font_row_table_pdf, tmp_path):
    """A course code and a name shrunk to a smaller size to fit the
    column are two RUNS on one line, not two lines -- pdfplumber's
    font-metric `top`/`bottom` puts the smaller run's centre a hair off
    the larger one's even on a shared baseline, and a centre-first sort
    once read that hair as "the name's line comes first".

    Catches: `_band_text` sorting a band by vertical centre before x0,
    which happened to also fix `column_ruled_table`'s genuine two-line
    wrap and so passed unnoticed until a real transcript (course code +
    a font-shrunk name, not a wrapped continuation) exposed it."""
    ground = fixtures.GROUND_TRUTH["mixed_font_row_table"]
    manifest = ingest(mixed_font_row_table_pdf, tmp_path / "dp")
    entry = manifest["tables"][0]
    assert entry["unruled_rows"] is True

    rows = DocPack.open(tmp_path / "dp").table_rows("p0001_t01")
    assert rows[0] == ground["header"]
    assert rows[1:] == ground["rows"]


def test_a_form_header_ruled_inside_a_table_becomes_its_own_table(
        form_header_table_pdf, tmp_path):
    """A source can draw a form header INSIDE the box of the grid below
    it: ruled across every row and down the outer edges only, never
    between the fields. Lattice then hands each of those rows back as ONE
    cell spanning the whole table, so the four fields arrive as a single
    run-together string and the grid below gets a column count the header
    does not share.

    `tes6` page 1 is the real case: four biodata rows ("Nomor Pokok
    Perguruan Tinggi : 101007   Nomor PIN : 542012021000400" and three
    more) on top of a 49-course grid, which rendered as four unaligned
    lines in Word, HTML, FPDF and TCPDF alike.

    The band becomes a table of its own, with the columns its own text
    rules, so the grid below keeps the widths it actually has.

    Catches: taking lattice's table boundary at face value; and giving
    the band the grid's column count, which puts every field in column 0.
    """
    manifest = ingest(form_header_table_pdf, tmp_path / "dp")
    page1 = [t for t in manifest["tables"] if t["page"] == 1]
    assert [t["id"] for t in page1] == ["p0001_t01", "p0001_t02"]
    band, grid = page1
    assert (band["row_count"], band["cols"]) == (3, 4)
    assert (grid["row_count"], grid["cols"]) == (3, 3)
    # The band sits directly on top of the grid and the two together
    # cover exactly what lattice found as one table.
    assert band["bbox"][3] == grid["bbox"][1]
    assert band["bbox"][0] == grid["bbox"][0]

    rows = DocPack.open(tmp_path / "dp").table_rows("p0001_t01")
    assert rows[0] == ["Nomor Induk", ": 101007", "Nomor PIN", ": 5420120"]
    assert rows[2] == ["Program", ": STRATA 1", "Program Studi",
                       ": Agribisnis"]


def test_a_colon_never_opens_a_column_of_its_own(
        form_header_table_pdf, tmp_path):
    """The colon belongs to the value it introduces. Every row of the
    band starts a word at the colon's x AND at the value's x, so reading
    alignment alone would give six columns, two of them holding nothing
    but ":" -- and the value would then be measured, wrapped and bordered
    as if its own cell began after the colon.

    This is `textlayer._is_key_value_gap`'s left-hand half, applied for
    the same reason it exists there.

    Catches: splitting on every aligned word start."""
    ingest(form_header_table_pdf, tmp_path / "dp")
    cells = DocPack.open(tmp_path / "dp").table_cells("p0001_t01")
    assert all(len(row) == 4 for row in cells)
    for row in cells:
        assert all(cell is not None for cell in row)
    assert not any(text == ":" for row in
                   DocPack.open(tmp_path / "dp").table_rows("p0001_t01")
                   for text in row)


def test_a_spanning_band_whose_rows_agree_on_nothing_stays_in_its_table(
        form_header_table_pdf, tmp_path):
    """Page 2 of the same fixture: the same three full-width rows over
    the same grid, but each is one label/value pair of its own length, so
    the rows agree on where they begin and nowhere else. One column is
    not a grid, and a band that cannot say where its columns are must
    stay exactly where lattice put it.

    `tes3` page 2's totals band is the real case ("Jumlah Bobot Kredit
    (SKS) : 144", "JUDUL :", ...). Its four rows agree on x 34.02 and
    nothing more.

    Catches: splitting on the band's SHAPE alone, which would turn every
    merged title or totals row into a one-column table."""
    manifest = ingest(form_header_table_pdf, tmp_path / "dp")
    page2 = [t for t in manifest["tables"] if t["page"] == 2]
    assert len(page2) == 1
    assert (page2[0]["row_count"], page2[0]["cols"]) == (6, 3)
    rows = DocPack.open(tmp_path / "dp").table_rows("p0002_t01")
    assert rows[0][0] == "Jumlah Bobot Kredit (SKS) : 144"
    assert rows[3] == ["Kode", "Nama", "Nilai"]


def test_a_column_gap_must_be_wider_than_the_band_s_own_space():
    """A column boundary is a blank wider than a space, measured against
    the band's NARROWEST word gap -- which IS its space width, nothing in
    a line of set text being tighter than one space.

    Not the median: `tes6`'s band is 38 gaps of which 18 are its 2.25pt
    space and the rest are field padding, so the median reads 5.50pt and
    would reject the real 5.64pt and 5.88pt boundaries this exists to
    admit.

    Catches: measuring the typical gap instead of the smallest, and
    dropping the gap test altogether -- one row's ordinary space landing
    under another row's would then pass for a column."""
    def _word(text, x0, x1):
        return {"text": text, "x0": x0, "x1": x1, "top": 0.0, "bottom": 10.0}

    # Two rows, aligned at x 0 and at x 30. The second column's blank is
    # 4pt in the first band and 1pt in the second.
    wide = [[_word("aa", 0.0, 26.0), _word("bb", 30.0, 40.0)],
            [_word("cc", 0.0, 20.0), _word("dd", 30.0, 40.0)]]
    tight = [[_word("aa", 0.0, 29.0), _word("bb", 30.0, 40.0)],
             [_word("cc", 0.0, 29.0), _word("dd", 30.0, 40.0)]]

    def _edges(rows):
        words = [w for row in rows for w in row]
        cells = [[0.0, 0.0, 40.0, 10.0] for _ in rows]
        for index, row in enumerate(rows):
            for word in row:
                word["top"] = index * 20.0
                word["bottom"] = index * 20.0 + 10.0
            cells[index] = [0.0, index * 20.0, 40.0, index * 20.0 + 10.0]
        return tables_mod._band_column_edges(cells, words, 0.0, 40.0)

    assert _edges(wide) is not None
    assert _edges(tight) is None


def test_an_ordinary_ruled_table_is_not_re_read_as_bands(table_pdf, tmp_path):
    """The row split must fire on the unruled shape ONLY. A table with a
    rule per row already has its rows, and re-reading them off the text
    could only disagree with what the source drew."""
    manifest = ingest(table_pdf, tmp_path / "dp")
    entry = manifest["tables"][0]
    assert entry.get("unruled_rows") is None
    assert entry["row_count"] == len(
        fixtures.GROUND_TRUTH["table"]["rows"]) + 1  # + header
    rows = DocPack.open(tmp_path / "dp").table_rows("p0001_t01")
    assert rows[1:] == fixtures.GROUND_TRUTH["table"]["rows"]


def test_a_row_whose_cells_wrap_to_different_counts_is_left_alone():
    """The discriminator is AGREEMENT, not line count. Wrapping is driven
    by text length, so a ruled row's cells wrap to different counts --
    here 3, 1 and 2 -- while an unruled row's narrow columns all carry
    exactly one line per logical row and report the same count.

    Catches: splitting on "some cell has three lines", which would cut a
    genuine wrapped row into three."""
    from dockit.ingest.tables import _row_bands

    chars = []

    def line(x0, x1, top, text):
        for index, glyph in enumerate(text):
            step = (x1 - x0) / max(1, len(text))
            chars.append({"text": glyph, "x0": x0 + index * step,
                          "x1": x0 + (index + 1) * step,
                          "top": top, "bottom": top + 8.0, "size": 8.0})

    line(10.0, 90.0, 100.0, "alpha")
    line(10.0, 90.0, 110.0, "beta")
    line(10.0, 90.0, 120.0, "gamma")
    line(110.0, 180.0, 100.0, "one")
    line(210.0, 280.0, 100.0, "two")
    line(210.0, 280.0, 110.0, "three")
    cells = [[10.0, 96.0, 100.0, 132.0], [100.0, 96.0, 200.0, 132.0],
             [200.0, 96.0, 300.0, 132.0]]
    words = [{"text": c["text"], "x0": c["x0"], "x1": c["x1"],
              "top": c["top"], "bottom": c["bottom"], "size": 8.0,
              "fontname": "F"} for c in chars]
    assert _row_bands(cells, words, chars) is None


def test_table_csv_holds_every_cell(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    rows = DocPack.open(tmp_path / "dp").table_rows("p0001_t01")
    assert rows[0] == fixtures.GROUND_TRUTH["table"]["header"]
    assert rows[1:] == fixtures.GROUND_TRUTH["table"]["rows"]


def test_page_index_counts_tables(table_pdf, tmp_path):
    manifest = ingest(table_pdf, tmp_path / "dp")
    assert manifest["pages_index"][0]["tables"] == 1


def test_pages_without_tables_report_none(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert manifest["tables"] == []
    assert all(p["tables"] == 0 for p in manifest["pages_index"])


def test_borderless_table_is_found_by_stream(borderless_table_pdf, tmp_path):
    manifest = ingest(borderless_table_pdf, tmp_path / "dp")
    assert len(manifest["tables"]) == 1
    entry = manifest["tables"][0]
    assert entry["header"] == fixtures.GROUND_TRUTH["borderless_table"]["header"]
    assert entry["strategy"] == "stream"
    assert entry["confidence"] == 0.6
    assert len(entry["bbox"]) == 4
    assert entry["bbox"][0] < entry["bbox"][2]
    assert entry["bbox"][1] < entry["bbox"][3]

    cells = DocPack.open(tmp_path / "dp").table_cells(entry["id"])
    assert cells is not None
    assert len(cells) >= 2
    assert all(len(row) >= 2 for row in cells)
    assert all(cell is None or "bbox" in cell for row in cells for cell in row)
    # Stream-strategy tables are never used for word exclusion (too
    # unreliable -- see ingest/__init__.py), so this table's content is
    # NOT excluded from the page's prose blocks; that known gap is
    # surfaced as a warning rather than being silent. See
    # test_stream_only_table_content_leaks_into_prose_blocks_with_warning
    # in this file for the dedicated regression coverage of that gap.
    assert manifest["warnings"] == [
        f"page 1: table {entry['id']} detected via stream heuristic only; "
        "its content may also appear duplicated in this page's prose "
        "blocks/markdown"]


def test_stream_only_table_content_leaks_into_prose_blocks_with_warning(
        borderless_table_pdf, tmp_path):
    """Pins the CURRENT, accepted gap (documented in ingest/__init__.py):
    stream-strategy detections are never used for word exclusion, so
    unlike a lattice table's stub-block treatment, a stream-only table's
    cell text is NOT removed from the page's prose blocks -- it still
    duplicates tables/*.csv. This test does not fix that gap (out of
    scope); it pins the current behavior and guards the warning that
    makes the gap visible to an agent instead of silent.
    """
    manifest = ingest(borderless_table_pdf, tmp_path / "dp")
    entry = manifest["tables"][0]
    assert entry["strategy"] == "stream"

    pack = DocPack.open(tmp_path / "dp")
    blocks = pack.page_blocks(1)
    # No "table" role stub was synthesized -- stream detections don't get
    # that treatment -- and every table role is absent from this page.
    assert all(b["role"] != "table" for b in blocks)
    # The table's own cell text still leaks into some prose block.
    truth = fixtures.GROUND_TRUTH["borderless_table"]
    combined = "\n".join(b["text"] for b in blocks)
    for cell in truth["header"] + [c for row in truth["rows"] for c in row]:
        assert cell in combined

    assert manifest["warnings"] == [
        f"page 1: table {entry['id']} detected via stream heuristic only; "
        "its content may also appear duplicated in this page's prose "
        "blocks/markdown"]


def test_airy_borderless_table_has_correct_row_count(airy_borderless_table_pdf, tmp_path):
    """Regression test for phantom blank rows in stream extraction.
    The airy table has 4 data rows + 1 header = 5 total rows. pdfplumber's
    stream strategy can insert phantom all-blank rows due to wide row pitch,
    which would inflate the count. Verify the row_count is 5, not higher."""
    manifest = ingest(airy_borderless_table_pdf, tmp_path / "dp")
    assert len(manifest["tables"]) == 1
    entry = manifest["tables"][0]
    assert entry["header"] == fixtures.GROUND_TRUTH["airy_borderless_table"]["header"]
    assert entry["row_count"] == 5, (
        f"Expected 5 rows (1 header + 4 data), got {entry['row_count']}. "
        "Phantom blank rows may not have been filtered."
    )
    assert entry["strategy"] == "stream"
    assert entry["confidence"] == 0.6
    # Same known stream-only-table gap as
    # test_borderless_table_is_found_by_stream above.
    assert manifest["warnings"] == [
        f"page 1: table {entry['id']} detected via stream heuristic only; "
        "its content may also appear duplicated in this page's prose "
        "blocks/markdown"]


def test_airy_borderless_table_csv_has_no_blank_rows(airy_borderless_table_pdf, tmp_path):
    """Verify that the extracted CSV contains no entirely-blank rows.
    Phantom rows would appear as completely empty rows in the CSV."""
    ingest(airy_borderless_table_pdf, tmp_path / "dp")
    rows = DocPack.open(tmp_path / "dp").table_rows("p0001_t01")

    # Check header
    assert rows[0] == fixtures.GROUND_TRUTH["airy_borderless_table"]["header"]

    # Check data rows
    assert rows[1:] == fixtures.GROUND_TRUTH["airy_borderless_table"]["rows"]

    # Explicitly verify no entirely-blank rows exist in the CSV
    for i, row in enumerate(rows):
        assert any(row), f"Row {i} is entirely blank: {row}"


def test_page2_continuation_inherits_page1_header(continued_table_pdf, tmp_path):
    """Finding C: a table spanning two pages with no repeated header on
    page 2. The page-2 entry's header must be inherited from page 1's
    table, not its own first (data) row, and must carry a `continues`
    marker pointing at page 1's table id."""
    manifest = ingest(continued_table_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 2
    page1, page2 = entries
    assert page1["page"] == 1 and page2["page"] == 2

    truth = fixtures.GROUND_TRUTH["continued_table"]
    assert page1["header"] == truth["header"]
    assert page1.get("continues") is None

    # The bug: page 2's header would otherwise be its own first data row.
    assert page2["header"] == truth["header"]
    assert page2["header"] != truth["page2_rows"][0]
    assert page2["continues"] == page1["id"]


def test_page2_continuation_csv_holds_would_be_header_as_data(
    continued_table_pdf, tmp_path
):
    ingest(continued_table_pdf, tmp_path / "dp")
    truth = fixtures.GROUND_TRUTH["continued_table"]
    rows = DocPack.open(tmp_path / "dp").table_rows("p0002_t01")
    # Every extracted row on the continuation page -- including what would
    # have been mistaken for a header -- is real data.
    assert rows == truth["page2_rows"]


def test_unrelated_same_column_count_tables_are_not_merged(
    unrelated_same_cols_table_pdf, tmp_path
):
    """Negative case: page 2's table shares page 1's column count but is
    NOT a continuation (it starts well below the top of its page and has
    its own real header). Column-count match alone must not be enough."""
    manifest = ingest(unrelated_same_cols_table_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 2
    page1, page2 = entries

    truth = fixtures.GROUND_TRUTH["unrelated_same_cols_table"]
    assert page1["header"] == truth["page1_header"]
    assert page1["cols"] == page2["cols"]  # same column count, by construction
    assert page2["header"] == truth["page2_header"]
    assert page2.get("continues") is None


class _FakeTable:
    """Stand-in for pdfplumber's Table, exposing just what extract_tables
    reads: .extract() and .bbox."""

    def __init__(self, rows):
        self._rows = rows
        self.bbox = (0.0, 0.0, 100.0, 100.0)

    def extract(self):
        return self._rows


class _FakePage:
    """Stand-in for pdfplumber's Page. find_tables returns one canned
    result per call, in order -- one per strategy extract_tables tries."""

    def __init__(self, results):
        self._results = iter(results)

    def find_tables(self, table_settings=None):
        result = next(self._results)
        if isinstance(result, Exception):
            raise result
        return result

    def extract_words(self, extra_attrs=None, **kwargs):
        # **kwargs: see the note on test_ingest_digital's _FakeTextPage.
        return []


def test_sparse_candidate_rejected_with_fill_ratio_warning():
    # 4 rows x 4 cols = 16 cells, 7 filled: ratio 0.4375, below the 0.5
    # gate. Entirely-blank rows are filtered out, so we test sparsity with
    # rows that have some content but the table overall remains sparse.
    # Legitimate MIN_ROWS/MIN_COLS shape, so only the fill ratio trips.
    sparse_rows = [
        ["Region", "Q1", "Q2", "Q3"],
        ["North", "", "", ""],
        ["South", "", "", ""],
        ["East", "", "", ""],
    ]
    page = _FakePage([[], [_FakeTable(sparse_rows)]])  # lattice: none, stream: sparse
    found, warnings = tables_mod.extract_tables(page, 3)
    assert found == []
    assert any("page 3" in w and "fill ratio" in w for w in warnings)


def test_sparse_ruled_candidate_is_kept_despite_fill_ratio():
    """Real ruled forms may intentionally leave most cells empty.

    Unlike stream detection, lattice has physical lines as evidence of the
    table.  It must not discard a valid grid merely because its right-hand
    columns have not been filled in.
    """
    sparse_rows = [
        ["Course", "Credits", "Grade", "Notes"],
        ["Nursing", "3", "", ""],
        ["Biology", "2", "", ""],
        ["Ethics", "2", "", ""],
    ]
    page = _FakePage([[_FakeTable(sparse_rows)], []])
    found, warnings = tables_mod.extract_tables(page, 2)
    assert len(found) == 1
    assert found[0]["strategy"] == "lattice"
    assert found[0]["rows"] == sparse_rows
    assert warnings == []


def test_too_few_rows_candidate_rejected_silently():
    """A candidate that never had a plausible table shape (fewer than
    MIN_ROWS rows) carries no useful signal -- pdfplumber's stream heuristic
    false-triggers on ordinary prose constantly, and warning about every one
    of those is noise, not signal. No warning should be emitted."""
    one_row = [["Region", "Q1"]]  # 1 row, below MIN_ROWS == 2
    page = _FakePage([[], [_FakeTable(one_row)]])  # lattice: none, stream: hit
    found, warnings = tables_mod.extract_tables(page, 4)
    assert found == []
    assert warnings == []


def test_too_few_columns_candidate_rejected_silently():
    """Same as above but for MIN_COLS -- this is the exact real-world case:
    pdfplumber's stream strategy mistaking an aligned single column of text
    for a 1-column 'table'. No warning should be emitted."""
    one_col_rows = [["Line one"], ["Line two"]]  # 1 col, below MIN_COLS == 2
    page = _FakePage([[], [_FakeTable(one_col_rows)]])
    found, warnings = tables_mod.extract_tables(page, 7)
    assert found == []
    assert warnings == []


def test_find_tables_exception_is_recorded_as_a_warning():
    boom = RuntimeError("pdfminer choked on malformed content stream")
    page = _FakePage([boom, boom])  # both strategies raise
    found, warnings = tables_mod.extract_tables(page, 1)
    assert found == []
    assert any("page 1" in w and "RuntimeError" in w
               and "pdfminer choked on malformed content stream" in w
               for w in warnings)


def test_is_continuation_requires_both_signals():
    near_top_entry = {"header": ["a", "b", "c"], "bbox": [0, 20.0, 100, 100]}
    page_height = 800.0  # 20/800 = 0.025, well under PAGE_TOP_RATIO
    # Same column count + near top -> continuation.
    assert tables_mod.is_continuation(near_top_entry, page_height, prev_cols=3)
    # Different column count, still near top -> not a continuation.
    assert not tables_mod.is_continuation(near_top_entry, page_height, prev_cols=4)
    # Same column count, but far from the top -> not a continuation.
    low_entry = {"header": ["a", "b", "c"], "bbox": [0, 400.0, 100, 500]}
    assert not tables_mod.is_continuation(low_entry, page_height, prev_cols=3)


def test_duplicate_header_produces_suspect_warning_but_table_is_kept():
    """Finding D: a lattice table whose header repeats non-empty column
    names (e.g. a 6-column layout printed twice, side by side, with no
    ruled boundary between the halves) must not be trusted structurally,
    but must still be returned -- this is advisory, not a rejection."""
    dup_header_rows = [
        ["No", "Mata Kuliah", "SKS", "Nilai", "", "Nilai x SKS",
         "No", "Mata Kuliah", "SKS", "Nilai", "", "Nilai x SKS"],
        ["1", "Kalkulus", "3", "A", "", "12",
         "7", "Fisika", "3", "B", "", "9"],
    ]
    page = _FakePage([[_FakeTable(dup_header_rows)]])  # lattice hit
    found, warnings = tables_mod.extract_tables(page, 5)

    assert len(found) == 1
    assert found[0]["header"] == dup_header_rows[0]
    assert found[0]["suspect"] == "duplicate_header"

    assert any(
        "page 5" in w and "p0005_t01" in w and "duplicate" in w.lower()
        for w in warnings
    ), warnings


def test_header_without_duplicates_produces_no_suspect_warning():
    """Negative case: a normal single header row, including an empty-string
    cell (common for merged sub-header columns), must not be flagged --
    only repeated *non-empty* values are a real signal."""
    clean_header_rows = [
        ["No", "Mata Kuliah", "SKS", "Nilai", "", "Nilai x SKS"],
        ["1", "Kalkulus", "3", "A", "", "12"],
    ]
    page = _FakePage([[_FakeTable(clean_header_rows)]])  # lattice hit
    found, warnings = tables_mod.extract_tables(page, 5)

    assert len(found) == 1
    assert "suspect" not in found[0]
    assert not any("duplicate" in w.lower() for w in warnings)


def test_find_tables_exception_on_real_page_is_recorded_as_a_warning(
    table_pdf,
):
    """The path that used to swallow pdfplumber/geometry failures silently:
    monkeypatch a real page's find_tables to raise and confirm the failure
    surfaces as a warning naming the page and the exception, rather than
    looking identical to a page with zero tables."""
    with pdfplumber.open(table_pdf) as pdf:
        page = pdf.pages[0]

        def _boom(table_settings=None):
            raise ValueError("bad geometry: overlapping edges")

        page.find_tables = _boom
        found, warnings = tables_mod.extract_tables(page, 1)

    assert found == []
    assert any("page 1" in w and "ValueError" in w
               and "bad geometry: overlapping edges" in w
               for w in warnings)


def test_page_gap_with_matching_columns_and_page_selection_produces_warning(
    gapped_table_pdf, tmp_path
):
    """When pages are selected with gaps (e.g. --pages 1,3) and a table's
    column count matches a previous table on a non-adjacent page,
    a warning should be emitted. This alerts the agent that a continuation
    might have been detected if pages were contiguous, but cannot be verified
    due to the gap."""
    manifest = ingest(gapped_table_pdf, tmp_path / "dp", pages="1,3")
    entries = manifest["tables"]
    assert len(entries) == 2
    page1, page3 = entries
    assert page1["page"] == 1
    assert page3["page"] == 3
    # Same column count by design
    assert page1["cols"] == page3["cols"] == 4

    # The warning should mention both pages and the gap
    warning_texts = manifest["warnings"]
    assert any("page 3" in w and "table p0003_t01" in w and "page 1" in w
               and ("not processed" in w or "cannot verify" in w)
               for w in warning_texts), \
        f"Expected gap warning not found in: {warning_texts}"


def test_page_gap_without_page_selection_produces_no_warning(
    gapped_table_pdf, tmp_path
):
    """When a full document is ingested (no --pages selection), tables
    on non-adjacent pages with matching column counts should NOT produce
    a warning, because the gap is part of the document structure, not
    due to page selection. The continuation logic already correctly
    declines to merge them due to the page-top ratio check."""
    manifest = ingest(gapped_table_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 2
    page1, page3 = entries
    # Same column count by design, but no continuation warning
    # because this is not a gap due to page selection.
    assert page1["cols"] == page3["cols"] == 4
    assert page3.get("continues") is None

    # No gap warning should appear (the continuation logic correctly
    # avoids merging them due to the page-top ratio check)
    warning_texts = manifest["warnings"]
    assert not any("cannot verify" in w and "page 1" in w and "page 3" in w
                   for w in warning_texts), \
        f"Unexpected gap warning in full-document ingest: {warning_texts}"


def test_page_gap_with_contiguous_full_selection_produces_no_warning(
    gapped_table_pdf, tmp_path
):
    """Regression test for a false positive: an explicit --pages selection
    that is contiguous and covers the *entire* document (nothing actually
    skipped) must not trigger the gap warning just because it was supplied
    at all. Page 2 genuinely has no table on it, but it *was* processed --
    unlike test_page_gap_with_matching_columns_and_page_selection_produces_warning
    above (--pages 1,3), which really does skip page 2."""
    manifest = ingest(gapped_table_pdf, tmp_path / "dp", pages="1,2,3")
    entries = manifest["tables"]
    assert len(entries) == 2
    page1, page3 = entries
    assert page1["page"] == 1
    assert page3["page"] == 3
    # Same column count by design, but no gap warning: page 2 was processed.
    assert page1["cols"] == page3["cols"] == 4

    warning_texts = manifest["warnings"]
    assert not any("cannot verify" in w and "page 1" in w and "page 3" in w
                   for w in warning_texts), \
        f"Unexpected gap warning for a contiguous full-document --pages " \
        f"selection: {warning_texts}"


# --- table/prose de-duplication ---------------------------------------
#
# tables.extract_tables and textlayer.extract_blocks used to read the same
# words on a page with zero coordination, so a table's cell text also
# ended up duplicated inside a giant, badly-ordered body block on top of
# already being correctly extracted into tables/*.csv. These tests prove
# the fix end to end through ingest(): the table's cell data appears
# exactly once (in tables/*.csv), never inside pages/*.blocks.json or
# pages/*.md.


def test_table_content_does_not_leak_into_page_blocks(
    heading_prose_table_pdf, tmp_path
):
    ingest(heading_prose_table_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    truth = fixtures.GROUND_TRUTH["heading_prose_table"]

    # Exactly one of each role, in true reading order: heading, prose
    # paragraph, then the table (the fixture places the table below the
    # paragraph) -- the table stub must sit where the table visually is,
    # not just be appended at the end.
    assert [b["role"] for b in blocks] == ["heading", "body", "table"]

    heading_block, body_block, table_block = blocks
    assert heading_block["text"] == truth["heading"]
    assert " ".join(body_block["text"].split()) == truth["prose"]
    assert table_block["text"], "table stub must carry a short reference, not be empty"

    all_text = "\n".join(b["text"] for b in blocks)
    for row in [truth["table_header"]] + truth["table_rows"]:
        for cell in row:
            assert cell not in all_text, (
                f"table cell {cell!r} leaked into page block text: {all_text!r}")


def test_table_content_does_not_leak_into_page_markdown(
    heading_prose_table_pdf, tmp_path
):
    ingest(heading_prose_table_pdf, tmp_path / "dp")
    md = DocPack.open(tmp_path / "dp").page_md(1)
    truth = fixtures.GROUND_TRUTH["heading_prose_table"]

    assert truth["heading"] in md
    assert "This catalog lists the courses" in md
    for row in [truth["table_header"]] + truth["table_rows"]:
        for cell in row:
            assert cell not in md, f"table cell {cell!r} leaked into page markdown"


def test_table_csv_is_unaffected_by_the_block_dedup_fix(
    heading_prose_table_pdf, tmp_path
):
    """Item 5 of the fix: tables.extract_tables and the CSV output must be
    completely untouched -- the table is still fully and correctly
    extracted, only its *duplicate* copy inside the page's blocks/markdown
    is removed."""
    manifest = ingest(heading_prose_table_pdf, tmp_path / "dp")
    truth = fixtures.GROUND_TRUTH["heading_prose_table"]
    assert len(manifest["tables"]) == 1
    entry = manifest["tables"][0]
    assert entry["strategy"] == "lattice"
    rows = DocPack.open(tmp_path / "dp").table_rows(entry["id"])
    assert rows[0] == truth["table_header"]
    assert rows[1:] == truth["table_rows"]


A4_WIDTH = 595.28


def _tbl(x0, top, x1, bottom, cols=3, id="t"):
    return {"id": id, "bbox": [x0, top, x1, bottom],
            "header": [f"c{i}" for i in range(cols)]}


def test_is_adjacent_requires_all_four_signals():
    left = _tbl(0.0, 70.0, 200.0, 170.0, id="L")
    right = _tbl(300.0, 70.0, 460.0, 170.0, id="R")  # same y-band, 100pt gutter
    assert tables_mod.is_adjacent(left, right, A4_WIDTH)
    # Same vertical band and same columns, but the gutter is too small.
    touching = _tbl(203.0, 70.0, 363.0, 170.0, id="R")
    assert not tables_mod.is_adjacent(left, touching, A4_WIDTH)
    # Tables that literally touch, or overlap horizontally, are never a pair.
    assert not tables_mod.is_adjacent(left, _tbl(200.0, 70.0, 360.0, 170.0),
                                      A4_WIDTH)
    assert not tables_mod.is_adjacent(left, _tbl(180.0, 70.0, 360.0, 170.0),
                                      A4_WIDTH)
    # Real gutter and same columns, but no vertical overlap (stacked).
    below = _tbl(300.0, 400.0, 460.0, 500.0, id="R")
    assert not tables_mod.is_adjacent(left, below, A4_WIDTH)
    # Real gutter and full vertical overlap, but a different column count.
    assert not tables_mod.is_adjacent(
        left, _tbl(300.0, 70.0, 460.0, 170.0, cols=5), A4_WIDTH)
    # Every geometric signal AND the column count pass, but the header text
    # differs -- the fourth signal, and the only one that rejects the whole
    # "unrelated table that happens to line up" class (N2).
    different_header = dict(_tbl(300.0, 70.0, 460.0, 170.0, id="R"),
                            header=["Nilai", "Huruf", "Bobot"])
    assert len(different_header["header"]) == len(left["header"])
    assert not tables_mod.is_adjacent(left, different_header, A4_WIDTH)


def test_identical_header_text_is_the_fourth_signal():
    """The positive counterpart to the three adversarial cases below: with
    all four signals satisfied the pair DOES merge, and the header
    comparison is case- and edge-whitespace-insensitive (a real PDF's two
    halves can differ by stray spacing) but nothing looser than that."""
    left = _tbl(0.0, 70.0, 200.0, 170.0, id="L")
    left["header"] = ["No.", "Mata Kuliah", "sks"]
    for right_header in (["No.", "Mata Kuliah", "sks"],
                         ["  no. ", "MATA KULIAH", "Sks "]):
        right = _tbl(300.0, 70.0, 460.0, 170.0, id="R")
        right["header"] = right_header
        assert tables_mod.is_adjacent(left, right, A4_WIDTH), right_header
    # Same words, different order: a different header, so not a pair.
    reordered = _tbl(300.0, 70.0, 460.0, 170.0, id="R")
    reordered["header"] = ["Mata Kuliah", "No.", "sks"]
    assert not tables_mod.is_adjacent(left, reordered, A4_WIDTH)


@pytest.mark.parametrize("fixture_name,expected_headers", [
    ("grade_legend_beside_courses_pdf",
     (["No.", "Mata Kuliah", "sks", "Nilai"],
      ["Nilai", "Huruf", "Bobot", "Predikat"])),
    ("semester_summary_beside_courses_pdf",
     (["No.", "Mata Kuliah", "sks", "Nilai"],
      ["Semester", "SKS", "IPS", "IPK"])),
    ("two_key_value_boxes_pdf",
     (["Keterangan", "Nilai"], ["Biaya", "Jumlah"])),
])
def test_adversarial_same_column_count_layouts_are_not_marked_adjacent(
    request, fixture_name, expected_headers, tmp_path
):
    """N2: three ordinary transcript/KHS layouts, built at the real
    document's own 14.5pt gutter, that pass ALL THREE of the geometric and
    column-count signals and used to merge into plausible-looking garbage.

    Measured vertical overlap against the taller member: 0.667 (grade-scale
    legend beside a course list), 0.583 (per-semester summary beside the
    same list) and 1.000 (two unrelated 2-column key/value boxes) -- all
    above VERTICAL_OVERLAP_RATIO, all with matching column counts. Only the
    header text differs, which is exactly why the header text is a required
    signal.
    """
    manifest = ingest(request.getfixturevalue(fixture_name), tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 2
    left, right = entries
    assert [left["header"], right["header"]] == list(expected_headers)
    # The signals this case does NOT fail on, asserted so a future re-tune
    # that "fixes" it via geometry instead is visible as a test change.
    assert left["cols"] == right["cols"]
    pack = DocPack.open(tmp_path / "dp")
    left_bbox, right_bbox = _bbox_of(pack, left), _bbox_of(pack, right)
    assert (tables_mod._vertical_overlap_ratio(left_bbox, right_bbox)
            >= tables_mod.VERTICAL_OVERLAP_RATIO)
    gutter = right_bbox[0] - left_bbox[2]
    assert gutter / 595.28 >= tables_mod.ADJACENT_GUTTER_MIN_RATIO
    for entry in entries:
        assert entry.get("adjacent") is None
    assert not any("side-by-side" in w for w in manifest["warnings"])


def _bbox_of(pack, entry) -> list[float]:
    """A table's bbox, reconstructed from its per-cell bboxes (the docpack
    keeps a per-cell geometry sidecar for lattice tables, but the table
    bbox itself is on neither the manifest entry nor the sidecar)."""
    cell_bbox = pack.table_cell_bbox(entry["id"])
    cells = [cell for row in cell_bbox for cell in row if cell]
    return [min(c[0] for c in cells), min(c[1] for c in cells),
            max(c[2] for c in cells), max(c[3] for c in cells)]


def test_vertical_overlap_ratio_measures_against_the_taller_table():
    """The load-bearing detail behind the summary-box false positive: a
    short table parked inside a tall one's band must NOT score 1.0."""
    tall = [0.0, 70.0, 200.0, 430.0]     # h 360
    short = [300.0, 70.0, 460.0, 110.0]  # h 40, fully inside tall's band
    assert tables_mod._vertical_overlap_ratio(tall, short) == pytest.approx(
        40.0 / 360.0, abs=1e-6)


@pytest.mark.parametrize("height,expected", [(42.0, True), (38.0, False)])
def test_vertical_overlap_threshold_boundary(height, expected):
    """Pins VERTICAL_OVERLAP_RATIO (0.4) from both sides: the right member's
    span is 42% of the left member's in one case and 38% in the other, with
    every other signal held identical and passing.

    Deliberately asserts BEHAVIOUR, not the constant's literal value: a
    test that reads the constant back would pass any re-tuning of it and
    pin nothing, which is exactly how the previous guards came to survive
    every mutation of both thresholds.
    """
    left = _tbl(0.0, 70.0, 200.0, 170.0, id="L")        # h 100
    right = _tbl(300.0, 70.0, 460.0, 70.0 + height, id="R")
    assert tables_mod.is_adjacent(left, right, A4_WIDTH) is expected


@pytest.mark.parametrize("gutter,expected", [(9.5, True), (8.0, False)])
def test_gutter_threshold_boundary(gutter, expected):
    """Pins ADJACENT_GUTTER_MIN_RATIO (0.015, i.e. 8.93pt on a 595.28pt A4
    page) from both sides, with every other signal held identical and
    passing. The real document's own gutter is 14.5pt, comfortably above.

    Behavioural for the same reason as the overlap boundary above.
    """
    left = _tbl(0.0, 70.0, 200.0, 170.0, id="L")
    right = _tbl(200.0 + gutter, 70.0, 400.0 + gutter, 170.0, id="R")
    assert tables_mod.is_adjacent(left, right, A4_WIDTH) is expected


def test_real_document_gutter_is_accepted(real_sejajar_geometry_pdf, tmp_path):
    """The feature's own real target document must be detected. Its gutter
    is 14.5pt -- the previous 18pt threshold rejected it outright. See
    GROUND_TRUTH["real_sejajar_geometry"] for the measurements this fixture
    replicates."""
    manifest = ingest(real_sejajar_geometry_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 2
    left, right = entries
    truth = fixtures.GROUND_TRUTH["real_sejajar_geometry"]
    assert left["row_count"] == 1 + len(truth["left_rows"])    # 33
    assert right["row_count"] == 1 + len(truth["right_rows"])  # 32
    assert left["header"] == right["header"] == truth["header"]
    assert left.get("adjacent") is None
    assert right["adjacent"] == left["id"]
    assert any("side-by-side" in w for w in manifest["warnings"])


def test_summary_box_beside_tall_table_is_not_marked_adjacent(
    summary_box_beside_tall_table_pdf, tmp_path
):
    """F1's adversarial case, at the real document's own 14.5pt gutter: a
    short unrelated summary box beside a tall grade list must stay a
    separate table. This used to merge, welding `144`/`3.55` onto the first
    course row."""
    manifest = ingest(summary_box_beside_tall_table_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 2
    for entry in entries:
        assert entry.get("adjacent") is None
    assert not any("side-by-side" in w for w in manifest["warnings"])


def test_genuine_pair_found_when_a_third_table_sorts_between_them():
    """F7: strictly-consecutive pairing missed a real pair whenever an
    unrelated table's x0 sorted between the two members. Pairing now takes
    the nearest qualifying neighbour to the right instead."""
    left = _tbl(40.0, 70.0, 200.0, 170.0, id="L")
    middle = _tbl(150.0, 400.0, 310.0, 500.0, id="M")  # unrelated, lower down
    right = _tbl(340.0, 70.0, 500.0, 170.0, id="R")
    page_tables = [left, middle, right]
    found = tables_mod.detect_adjacent(page_tables, 1, A4_WIDTH)
    assert right["adjacent"] == "L"
    assert middle.get("adjacent") is None
    assert left.get("adjacent") is None
    assert len(found) == 1


def test_detect_adjacent_never_claims_one_table_twice():
    """Each table is claimed at most once as a right neighbour, so the
    `adjacent` graph stays a set of acyclic left-to-right chains with no
    duplicate targets (which convert/docx.py would have to warn about)."""
    a = _tbl(40.0, 70.0, 200.0, 170.0, id="A")
    b = _tbl(220.0, 70.0, 380.0, 170.0, id="B")
    c = _tbl(400.0, 70.0, 560.0, 170.0, id="C")
    tables_mod.detect_adjacent([a, b, c], 1, A4_WIDTH)
    assert [a.get("adjacent"), b.get("adjacent"), c.get("adjacent")] == \
        [None, "A", "B"]


def test_stacked_previous_page_continuation_attaches_to_the_bottom_table(
    stacked_then_continued_same_cols_pdf, tmp_path
):
    """N1, case A: page 1 has two VERTICALLY STACKED 4-column tables and
    page 2 continues the BOTTOM one.

    Matching a continuation to the previous page's "nearest x0" table is
    wrong for this shape, which is at least as common as a side-by-side
    page: stacked tables share an x0 by construction, so the distances tie
    and min() (being stable) returns the TOP table -- the one that
    demonstrably did not run out of page. With matching column counts the
    wrong parent is then ACCEPTED, and page 2's activity rows get welded
    onto the course table and inherit its header, silently and with no
    warning at all. The bottom-most table is the only possible parent.
    """
    manifest = ingest(stacked_then_continued_same_cols_pdf, tmp_path / "dp")
    entries = {entry["id"]: entry for entry in manifest["tables"]}
    assert sorted(entries) == ["p0001_t01", "p0001_t02", "p0002_t01"]
    truth = fixtures.GROUND_TRUTH["stacked_then_continued"]

    # Stacked, so never a side-by-side group -- which is what makes the
    # positional branch inapplicable here.
    assert all(entry.get("adjacent") is None for entry in entries.values())
    assert entries["p0001_t01"]["header"] == truth["course_header"]
    assert entries["p0001_t02"]["header"] == truth["activity_header"]

    assert entries["p0002_t01"]["continues"] == "p0001_t02"
    assert entries["p0002_t01"]["header"] == truth["activity_header"]
    pack = DocPack.open(tmp_path / "dp")
    assert pack.table_rows("p0002_t01") == truth["activity_page2"]


def test_stacked_previous_page_continuation_found_with_differing_col_counts(
    stacked_then_continued_diff_cols_pdf, tmp_path
):
    """N1, case B: the same stacked shape, but page 1's two tables have
    DIFFERENT column counts (4 and 3) and page 2 continues the 3-column
    bottom one.

    Here the wrong (top) parent is rejected on column count instead of
    accepted, so the failure mode flips: the continuation is missed
    entirely, `continues` stays None, and the first data row is mistaken
    for a header.
    """
    manifest = ingest(stacked_then_continued_diff_cols_pdf, tmp_path / "dp")
    entries = {entry["id"]: entry for entry in manifest["tables"]}
    assert sorted(entries) == ["p0001_t01", "p0001_t02", "p0002_t01"]
    truth = fixtures.GROUND_TRUTH["stacked_then_continued"]
    assert entries["p0001_t01"]["cols"] == 4
    assert entries["p0001_t02"]["cols"] == 3

    assert entries["p0002_t01"]["continues"] == "p0001_t02"
    assert entries["p0002_t01"]["header"] == truth["narrow_header"]
    pack = DocPack.open(tmp_path / "dp")
    assert pack.table_rows("p0002_t01") == truth["narrow_page2"]


def test_side_by_side_members_each_keep_their_own_continuation(
    side_by_side_continued_pdf, tmp_path
):
    """F2: when BOTH members of a side-by-side pair carry on onto page 2,
    each page-2 table must attach to the page-1 member directly above it.
    Tracking only the previous page's LAST table attached page 2's left
    column to page 1's RIGHT-hand member instead."""
    manifest = ingest(side_by_side_continued_pdf, tmp_path / "dp")
    entries = {entry["id"]: entry for entry in manifest["tables"]}
    assert sorted(entries) == ["p0001_t01", "p0001_t02",
                               "p0002_t01", "p0002_t02"]
    truth = fixtures.GROUND_TRUTH["side_by_side_continued"]

    assert entries["p0001_t01"].get("continues") is None
    assert entries["p0001_t02"]["adjacent"] == "p0001_t01"
    # The correct pairing: left continues left, right continues right.
    assert entries["p0002_t01"]["continues"] == "p0001_t01"
    assert entries["p0002_t02"]["continues"] == "p0001_t02"
    assert entries["p0002_t02"]["adjacent"] == "p0002_t01"
    # Each continuation inherits ITS OWN parent's header.
    assert entries["p0002_t01"]["header"] == truth["header"]
    assert entries["p0002_t02"]["header"] == truth["header"]

    pack = DocPack.open(tmp_path / "dp")
    assert pack.table_rows("p0002_t01") == truth["left_page2"]
    assert pack.table_rows("p0002_t02") == truth["right_page2"]


def test_side_by_side_tables_get_adjacent_field_and_warning(
    side_by_side_tables_pdf, tmp_path
):
    manifest = ingest(side_by_side_tables_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 2
    left, right = entries
    assert left.get("adjacent") is None
    assert right["adjacent"] == left["id"]
    assert any(
        "side-by-side" in w and left["id"] in w and right["id"] in w
        for w in manifest["warnings"]
    ), manifest["warnings"]


# --- Welded panels: two side-by-side panels drawn inside ONE ruled box ---
#
# The family above covers panels separated by a gutter, which lattice
# returns as two tables. A source that shares ONE border between the halves
# gives lattice a single connected grid instead, and its rows are the union
# of both panels' row bands -- so a panel that prints a two-line row beside
# the other panel's two one-line rows contributes a band in which the other
# half is entirely blank. Those bands are rows in NEITHER printed list.
# See ingest/tables.py._split_repeated_panels.


def test_welded_panels_are_split_into_the_panels_they_were_printed_as(
    welded_panels_pdf, tmp_path
):
    manifest = ingest(welded_panels_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 2, [e["id"] for e in entries]
    left, right = entries
    assert left["cols"] == 4 and right["cols"] == 4
    assert left.get("adjacent") is None
    assert right["adjacent"] == left["id"]
    # The left panel is printed at x 40..274, the right at 274..508 -- one
    # shared border, no gutter at all, which is why `detect_adjacent` can
    # never find this pair and the split has to set `adjacent` itself.
    assert left["bbox"][2] == right["bbox"][0] == 274.0
    assert any(
        "side-by-side panel" in w and left["id"] in w and right["id"] in w
        for w in manifest["warnings"]
    ), manifest["warnings"]


def test_a_split_panel_has_no_row_the_source_never_printed(
    welded_panels_pdf, tmp_path
):
    """Each panel keeps its OWN row cadence: 6 courses on the left, 5 on
    the right, and not one blank filler row anywhere. Welded, this was a
    single 7-band grid -- 6 data bands, one of which held nothing but
    blanks on the right."""
    ingest(welded_panels_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    truth = fixtures.GROUND_TRUTH["welded_panels"]

    left = pack.table_rows("p0001_t01")
    right = pack.table_rows("p0001_t02")
    assert left == [truth["header"]] + truth["left_rows"]
    assert right == [truth["header"]] + truth["right_rows"][:5]
    for rows in (left, right):
        assert all(any(cell for cell in row) for row in rows), rows


def test_split_panels_are_no_longer_a_suspect_duplicate_header(
    welded_panels_pdf, tmp_path
):
    """The welded grid's header was its own column names printed twice,
    which `_duplicate_header_values` rightly called suspect. Split, each
    panel carries that header once and is trustworthy."""
    manifest = ingest(welded_panels_pdf, tmp_path / "dp")
    for entry in manifest["tables"]:
        assert entry.get("suspect") is None, entry
    assert not any("duplicate column name" in w for w in manifest["warnings"])


def test_welded_panels_on_one_cadence_are_left_welded(
    welded_panels_even_pdf, tmp_path
):
    """False-positive guard: the same shared-border layout with both panels
    on ONE row cadence has no band that is blank in either half, so the
    halves really are one grid's rows and the structure is left alone."""
    manifest = ingest(welded_panels_even_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 1, [e["id"] for e in entries]
    assert entries[0]["cols"] == 8
    assert not any("side-by-side panel" in w for w in manifest["warnings"])


def test_a_cell_crossing_the_boundary_keeps_the_grid_whole(
    welded_panels_spanning_row_pdf, tmp_path
):
    """False-positive guard: panels whose rows disagree, but with a summary
    row ruled across the whole width. That cell straddles the boundary, so
    the halves are ruled into each other and are one table after all."""
    manifest = ingest(welded_panels_spanning_row_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 1, [e["id"] for e in entries]
    assert entries[0]["cols"] == 8
    assert not any("side-by-side panel" in w for w in manifest["warnings"])


def test_a_period_needs_more_than_one_named_column():
    """`_panel_period` is arithmetic on the header, and arithmetic alone
    finds a period in any repetitive header. A panel that names fewer than
    PANEL_HEADER_MIN_NAMES columns is not evidence of a repeated layout."""
    assert tables_mod._panel_period(
        ["No", "Mata Kuliah", "No", "Mata Kuliah"]) == 2
    assert tables_mod._panel_period(["", "", "", ""]) is None
    assert tables_mod._panel_period(["Total", "", "Total", ""]) is None
    # Period 2 has one name; period 4 has two and divides the count.
    assert tables_mod._panel_period(
        ["Kode", "", "Kode", "Nilai", "Kode", "", "Kode", "Nilai"]) == 4


def test_a_boundary_every_row_does_not_agree_on_is_not_a_boundary():
    """The panel edge has to be ONE x. Rows that start their right half at
    different x are not two panels sharing a border."""
    rows = [[[0, 0, 10, 5], [10, 0, 20, 5]],
            [[0, 5, 12, 10], [12, 5, 20, 10]]]
    assert tables_mod._panel_boundaries(rows, 1, 2) is None
    straight = [[[0, 0, 10, 5], [10, 0, 20, 5]],
                [[0, 5, 10, 10], [10, 5, 20, 10]]]
    assert tables_mod._panel_boundaries(straight, 1, 2) == [10.0]


def test_stacked_tables_are_not_marked_adjacent(stacked_tables_pdf, tmp_path):
    """False-positive guard: two ordinary stacked tables on one page (no
    vertical overlap) must not be merged."""
    manifest = ingest(stacked_tables_pdf, tmp_path / "dp")
    entries = manifest["tables"]
    assert len(entries) == 2
    for entry in entries:
        assert entry.get("adjacent") is None
    assert not any("side-by-side" in w for w in manifest["warnings"])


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


def test_small_table_body_font_is_not_captured_by_its_header(small_table_pdf,
                                                             tmp_path):
    """The body font must be measured on the body BAND, not on the whole
    table box -- which contains the header row.

    `table_pdf` cannot catch this: its 4-word bold header is outvoted by
    12 plain body words, so the body measurement comes out plain even
    when it is taken over the header too. `small_table_pdf` is the real
    document shape that does catch it (a grade card: bold 4-word header,
    plain 2-word data row). With the header inside the body band,
    fonts.dominant's first-appearance tie-break hands the body
    measurement to the header, and both converters then render every
    body cell bold.
    """
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(small_table_pdf, tmp_path / "dp")
    entry = DocPack.open(tmp_path / "dp").manifest()["tables"][0]
    assert entry["header_font"]["bold"] is True
    assert entry["font"]["bold"] is False
    assert entry["font"]["family"] == "Helvetica"


def test_table_fonts_carry_a_measured_colour(table_pdf, tmp_path):
    """`color` is one of the six keys _font_of promises, and it has to be
    a real measurement, not a permanent null.

    It used to be read off `extract_words`, which only ever emits the
    extra attributes it was asked for -- and colour was not among them,
    so the comprehension was always empty and every table reported
    `color: None` while the table-stub BLOCK on the identical bbox
    reported a measured value. Colour is now read from `page.chars`
    through fonts.color_in, the same path textlayer._assign_colors uses.
    """
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]
    assert entry["font"]["color"] == "#000000"
    assert entry["header_font"]["color"] == "#000000"
    # ...and it agrees with the stub block sitting on the same region.
    stub = next(b for b in pack.page_blocks(entry["page"])
                if b.get("table_id") == entry["id"])
    assert stub["font"]["color"] == entry["font"]["color"]


def test_each_table_cell_carries_its_own_font(table_pdf, tmp_path):
    """`make_table_pdf` sets a BOLD header row over PLAIN body rows, so a
    genuinely per-cell measurement must report that split. A regression
    back to one dominant font stamped onto every cell -- the exact bug
    this task fixes -- would report the same `bold` value for every cell
    and slip past a merely-some-cell-has-a-size assertion; addressing
    cells positionally (row 0 vs. a body row) instead of searching for
    whichever cell happens to be bold is what catches that regression."""
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    cells = pack.table_cells(table_id)
    assert cells is not None
    present = [c for row in cells for c in row if c is not None]
    assert present
    assert all("bbox" in c and "font" in c for c in present)
    assert any(c["font"] and c["font"].get("size") for c in present)

    header_cell = next(c for c in cells[0] if c is not None)
    body_cell = next(c for c in cells[1] if c is not None)
    assert header_cell["font"]["bold"] is True
    assert body_cell["font"]["bold"] is False


def test_table_cell_bbox_still_returns_bare_bboxes(table_pdf, tmp_path):
    """docx-exact's 32 tests depend on this shape; the v2 sidecar must be
    normalised down rather than leaking through."""
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    bboxes = pack.table_cell_bbox(table_id)
    present = [c for row in bboxes for c in row if c is not None]
    assert present
    assert all(isinstance(c, list) and len(c) == 4 for c in present)
    assert all(isinstance(v, (int, float)) for c in present for v in c)


def test_cell_records_align_with_the_rows_csv(table_pdf, tmp_path):
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    assert len(pack.table_cells(table_id)) == len(pack.table_rows(table_id))


def _char(text, x0, x1, name="Garamond-Bold", size=9.0):
    """One `page.chars`-shaped dict, positioned on a single text line."""
    return {"text": text, "fontname": name, "size": size,
            "x0": x0, "x1": x1, "top": 10.0, "bottom": 19.0,
            "non_stroking_color": (0, 0, 0)}


def test_a_cell_font_falls_back_to_characters_when_no_word_lands_in_it():
    """A cell can hold text and yet own no word.

    pdfplumber merges two adjacent cell texts into ONE word when the
    source draws them with no gap between. The reference transcript's
    "Huruf"/"Angka" header pair comes out as a single `HurufAngka` word
    whose centre sits 0.32pt past the "Huruf" cell's right edge, so it
    is assigned to "Angka" and "Huruf" gets nothing.

    The cell still carries the right TEXT, because extract_table assigns
    CHARACTERS to cells; only the font was missing, because `_words_in`
    assigns WORDS by centre. Two different assignments inside one
    ingest, and the converter then fell back to Word's default face.
    Measuring from the characters when no word lands puts the font on
    the same basis as the text it describes.
    """
    from dockit.ingest.tables import _font_of

    # The left cell's view of "HurufAngka": its own glyphs are here, but
    # the merged word's centre is not.
    chars = [_char(c, 20.0 + i, 21.0 + i) for i, c in enumerate("Huruf")]
    font = _font_of([], chars, (19.0, 5.0, 27.0, 25.0))

    assert font is not None, "a cell holding characters must report a font"
    assert font["name"] == "Garamond-Bold"
    assert font["size"] == 9.0
    assert font["family"] == "Garamond"
    assert font["bold"] is True


def test_a_cell_font_ignores_characters_outside_its_own_box():
    """The fallback uses the same centre-inside-bbox test as
    `fonts.color_in`, so a neighbour's glyphs cannot speak for this
    cell. Without that, the fallback would relocate the bug rather than
    fix it -- handing "Huruf" whatever font sits beside it."""
    from dockit.ingest.tables import _font_of

    outside = [_char("A", 90.0, 91.0, name="Helvetica", size=20.0)]
    assert _font_of([], outside, (19.0, 5.0, 27.0, 25.0)) is None


def test_a_cell_with_neither_words_nor_characters_still_reports_none():
    """The fallback must not turn an empty cell into a measured font.
    `None` is the honest answer where there are no glyphs, and both
    converters rely on it to leave such a cell's font alone."""
    from dockit.ingest.tables import _font_of

    assert _font_of([], (), (19.0, 5.0, 27.0, 25.0)) is None
    assert _font_of([], (), None) is None


def test_cell_lines_group_characters_into_lines_by_font_size():
    """Two runs of glyphs a full line pitch apart are two lines; glyphs
    on one baseline are one. The band is half the font size -- 4.5pt at
    9pt -- against a real line pitch of 11pt or more, so the two cases
    are never confused."""
    from dockit.ingest.tables import _cell_lines

    top_line = [_char(c, 20.0 + i, 21.0 + i) for i, c in enumerate("AB")]
    lower = [dict(ch, top=25.0, bottom=34.0) for ch in top_line]
    lines = _cell_lines(top_line + lower, (10.0, 5.0, 60.0, 40.0), 9.0)

    assert len(lines) == 2
    assert lines[0] == [20.0, 10.0, 22.0, 19.0]
    assert lines[1] == [20.0, 25.0, 22.0, 34.0]


def test_cell_lines_exclude_whitespace_characters():
    """A trailing space would push the measured right edge outward and
    turn a centred cell into a left-aligned one. This is the likeliest
    way for cell alignment to fail quietly, so it is pinned here rather
    than left to the reader of the implementation."""
    from dockit.ingest.tables import _cell_lines

    glyphs = [_char(c, 20.0 + i, 21.0 + i) for i, c in enumerate("AB")]
    padded = glyphs + [_char(" ", 22.0, 30.0)]

    assert (_cell_lines(padded, (10.0, 5.0, 60.0, 40.0), 9.0)
            == _cell_lines(glyphs, (10.0, 5.0, 60.0, 40.0), 9.0))


def test_cell_lines_without_a_font_size_return_one_union_line():
    """An unmeasurable font size is not a reason to guess a line pitch.
    One union box is the conservative answer, and it still supports the
    horizontal question being asked of it."""
    from dockit.ingest.tables import _cell_lines

    glyphs = [_char("A", 20.0, 21.0)] + [
        dict(_char("B", 20.0, 21.0), top=25.0, bottom=34.0)]

    assert len(_cell_lines(glyphs, (10.0, 5.0, 60.0, 40.0), None)) == 1


def test_cell_lines_of_an_empty_region_are_empty():
    from dockit.ingest.tables import _cell_lines

    assert _cell_lines([], (10.0, 5.0, 60.0, 40.0), 9.0) == []


def test_each_table_cell_carries_its_own_text_extent(table_pdf, tmp_path):
    """The record gains `lines` beside `bbox` and `font`. Every cell
    holding text must report at least one line, and every line must sit
    inside the cell that owns it -- an extent wider than its own cell
    would make every margin comparison against it meaningless.

    Containment and non-emptiness are not enough on their own: a cell's
    own bbox trivially satisfies both, and that is exactly the wrong
    answer -- it would make every margin zero and every cell read
    "centred" downstream. So the `Region` header cell (left-aligned by
    the fixture's own `fpdf2` default, never centred) is pinned by its
    margins: its extent must sit unmistakably closer to the cell's left
    edge than its right, not merely somewhere inside the box."""
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    cells = pack.table_cells(table_id)
    rows = pack.table_rows(table_id)

    present = [c for row in cells for c in row if c is not None]
    assert present
    assert all("lines" in c for c in present)

    for r, row in enumerate(cells):
        for c, rec in enumerate(row):
            if rec is None:
                continue
            x0, top, x1, bottom = rec["bbox"]
            for line in rec["lines"]:
                assert x0 - 0.01 <= line[0] and line[2] <= x1 + 0.01
                assert top - 0.01 <= line[1] and line[3] <= bottom + 0.01
            if (rows[r][c] or "").strip():
                assert rec["lines"], f"cell ({r},{c}) has text but no extent"

    assert rows[0][0] == "Region"
    region = cells[0][0]
    x0, _, x1, _ = region["bbox"]
    line_x0, _, line_x1, _ = region["lines"][0]
    left_margin = line_x0 - x0
    right_margin = x1 - line_x1
    assert right_margin > left_margin + 20, (
        "the 'Region' cell's text is drawn left-aligned by the fixture; "
        "its extent must be narrower than its own box on the right by a "
        "wide, measurable margin -- an extent equal to the cell's own "
        "bbox (lines == [bbox]) would report a right margin equal to "
        "the left one instead")


def test_the_docpack_version_is_four(table_pdf, tmp_path):
    from dockit.ingest import ingest

    assert ingest(table_pdf, tmp_path / "dp")["version"] == 4


def test_require_version_names_the_reason_it_was_given(table_pdf, tmp_path):
    """`require_version`'s message enumerates what the caller needs. A
    second caller wanting something else would otherwise inherit a
    message naming data it does not read."""
    import pytest

    from dockit.docpack import DocPack
    from dockit.errors import DockitError
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    with pytest.raises(DockitError) as caught:
        pack.require_version(99, reason="per-cell text extents")
    assert "per-cell text extents" in str(caught.value)


def test_require_version_default_reason_is_pinned(table_pdf, tmp_path):
    """The default `reason` has no production caller any more --
    `docx_layout` now always passes its own explicit one -- but a future
    caller that omits it still gets this text, and today's message must
    not silently drift. Pinned so a mutated default string is caught
    rather than shipped unnoticed."""
    import pytest

    from dockit.docpack import DocPack
    from dockit.errors import DockitError
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    with pytest.raises(DockitError) as caught:
        pack.require_version(99)
    assert ("the per-line, graphics and image placement data"
            in str(caught.value))


def test_cell_lines_sorts_lines_top_to_bottom_regardless_of_input_order():
    """Deleting the sort entirely would leave the two lines in whatever
    order the caller fed their characters. Feeding the lower line's
    characters before the upper line's pins that the output order is
    genuinely reading order, not incidentally so because callers
    happen to hand characters in top-to-bottom order already."""
    from dockit.ingest.tables import _cell_lines

    top_line = [_char(c, 20.0 + i, 21.0 + i) for i, c in enumerate("AB")]
    lower = [dict(ch, top=25.0, bottom=34.0) for ch in top_line]

    lines = _cell_lines(lower + top_line, (10.0, 5.0, 60.0, 40.0), 9.0)

    assert lines == [[20.0, 10.0, 22.0, 19.0], [20.0, 25.0, 22.0, 34.0]]


def test_cell_lines_first_member_anchor_bounds_drift_across_a_long_line():
    """A synthetic steadily-drifting line, since real geometry never
    exercises the difference (see the docstring): anchoring each new
    character against its group's FIRST member re-anchors as soon as
    the drift since that first member reaches the band, so five
    characters stepping by 0.9x the band split into three short groups.
    Anchoring on the group's LAST (i.e. immediately preceding) member
    instead lets the same drift accumulate unchecked step by step, and
    never splits at all. The two rules are not interchangeable in
    general, even though they agree on every cell measured so far."""
    from dockit.ingest.tables import _cell_lines

    font_size = 4.0  # band = 2.0
    step = 1.8  # < band pairwise, but two steps together >= band
    chars = [dict(_char(chr(65 + i), 20.0, 21.0),
                  top=10.0 + i * step - 0.5, bottom=10.0 + i * step + 0.5)
             for i in range(5)]

    lines = _cell_lines(chars, (10.0, 5.0, 60.0, 40.0), font_size)

    assert len(lines) == 3


def test_cell_lines_treats_a_font_size_of_zero_as_unmeasurable():
    """`_font_of` can report `{"size": 0.0}` when its source lacks a
    `size` key at all (`round(float(w.get("size") or 0.0), 2)`). Zero
    must be treated the same as no font size -- one conservative union
    line -- rather than as a real zero-width band, which would put
    every character on its own line."""
    from dockit.ingest.tables import _cell_lines

    glyphs = [_char("A", 20.0, 21.0)] + [
        dict(_char("B", 20.0, 21.0), top=25.0, bottom=34.0)]

    assert len(_cell_lines(glyphs, (10.0, 5.0, 60.0, 40.0), 0.0)) == 1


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
    """tight_ledger's damage is 'c' and 'ol' fifty times each; multiplicities
    matter. The table holds c:2, ol:2, real:2 (six tokens total). The page
    holds real:2, c:1.

    Counter intersection takes the MINIMUM of each count: real min(2,2)=2,
    c min(2,1)=1, ol min(2,0)=0, so overlap is 3 and the ratio is 3/6 = 0.5.
    A distinct-set metric would score 2 matched / 3 distinct = 2/3 ≈ 0.6667.
    A per-instance membership bug (if token appears, count all instances) would
    score (2 real + 2 c) / 6 = 4/6 ≈ 0.6667.
    Catches: both wrong implementations, which score 2/3 where the correct
    Counter & scores 1/2."""
    rows = [["c", "ol"], ["c", "ol"], ["real", "real"]]
    assert _token_reality(rows, _words("real", "real", "c")) == 3 / 6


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


def test_a_mid_word_bold_prefix_does_not_depress_reality(
        bold_prefix_table_pdf, tmp_path):
    """FIX 1 regression: `bold_prefix_table` is a correct, legitimate stream
    table (identical shape/content to `borderless_table`) whose three
    body-row first-column words each carry a two-character bold prefix with
    no gap -- "Widget" is printed as bold "Wi" immediately followed by
    regular "dget".

    Hand-derived why the two tokenisations disagree: pdfplumber's
    `extract_words(extra_attrs=["fontname", "size"])` starts a NEW word
    wherever a requested extra attribute changes mid-run, so on the page
    that call sees "Wi" and "dget" as two separate page words -- neither of
    which is "widget". `extract_table` (what actually produces this
    table's cell text, and what `_token_reality` must agree with) reads
    cells by CHARACTER position and merges them into the intact "Widget"
    regardless of font changes. Measured directly against this fixture:
    reality with the attributed word list is 0.8696 (would be flagged,
    below TOKEN_REALITY_MIN); with a plain `extract_words()` (no
    extra_attrs) it is 1.0000 (correct) -- the two tokenisations start and
    end words in different places, and only the plain one agrees with how
    the cell text was itself extracted.

    Catches: measuring reality against the attributed `page_words` list
    (the one built with extra_attrs for font measurement) instead of a
    separately-extracted plain word list, which would flag this entirely
    correct table for a tokenisation artefact rather than any real damage.
    """
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(bold_prefix_table_pdf, tmp_path / "dp")
    entries = DocPack.open(tmp_path / "dp").manifest()["tables"]
    assert [e["strategy"] for e in entries] == ["stream"]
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


def test_low_token_reality_outranks_duplicate_header_on_one_entry():
    """A stream table can carry BOTH suspect reasons at once: a repeated
    non-empty header value and cells whose tokens are not page words. When
    both fire on the same entry, low_token_reality wins -- cells that are
    not words at all are a more fundamental problem than a repeated column
    name, and it is the flag the docx-exact converter keys off. The
    duplicate_header warning must still be reported even though it loses the
    entry['suspect'] slot.
    Catches: an unconditional `entry['suspect'] = 'duplicate_header'`
    assignment, which would leave suspect == 'duplicate_header' and silently
    lose the more severe reason."""
    dup_header_rows = [
        ["Col", "Col"],
        ["valu", "e"],
        ["valu", "e"],
    ]
    page = _FakePage([[], [_FakeTable(dup_header_rows)]])  # lattice: none, stream: hit
    _word_bbox = {"x0": 0.0, "x1": 10.0, "top": 0.0, "bottom": 5.0}
    page.extract_words = lambda extra_attrs=None, **kwargs: [
        {"text": "Please", **_word_bbox}, {"text": "read", **_word_bbox},
        {"text": "the", **_word_bbox}, {"text": "document", **_word_bbox},
        {"text": "carefully", **_word_bbox}]
    found, warnings = tables_mod.extract_tables(page, 9)

    assert len(found) == 1
    assert found[0]["suspect"] == "low_token_reality"
    assert any("low token reality" in w for w in warnings)
    assert any("duplicate" in w.lower() for w in warnings)


def test_a_cell_record_carries_its_own_line_records(table_pdf, tmp_path):
    """A cell's text is also stored as line records -- the same shape
    `pages/*.lines.json` uses -- because that file deliberately holds no
    line for a table: table words are removed before prose lines are
    built (textlayer.extract_blocks_with_lines). The word x-extents are
    what `convert/docx-layout` restates a whitespace-laid-out cell's
    spacing from, so without them here there is nothing to read.

    Each run's `words` stays positionally parallel to `text.split(" ")`,
    the contract `_runs_of_line` documents and every consumer checks.
    """
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    cells = pack.table_cells(table_id)
    rows = pack.table_rows(table_id)
    checked = 0
    for row, texts in zip(cells, rows):
        for cell, text in zip(row, texts):
            if cell is None or not text:
                continue
            records = cell["line_records"]
            assert records, f"no line record for {text!r}"
            for record in records:
                assert len(record["bbox"]) == 4
                for run in record["runs"]:
                    assert len(run["text"].split(" ")) == len(run["words"])
            words = " ".join(run["text"] for record in records
                             for run in record["runs"]).split()
            assert words == text.split()
            checked += 1
    assert checked
