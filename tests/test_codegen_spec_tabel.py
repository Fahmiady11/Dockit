from dockit.codegen import common, ops
from dockit.codegen.spec import tabel
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures
from tests.spec_helpers import cell, record


def _detect(pdf, tmp_path):
    ingest(pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    ir = common.build_ir(pack, mode="template")
    rules = {page["n"]: [op for op in ops.graphic_ops(pack, page["n"])[0]
                         if op["op"] == "rule"] for page in ir["pages"]}
    eligible = {op["id"] for page in ir["pages"] for op in page["ops"]
                if op["op"] == "table" and op.get("id")}
    warnings = []
    table = tabel.detect(pack, page_rules=rules, page_height_mm=297.0,
                         eligible=eligible, warnings=warnings)
    return table, warnings


def test_the_course_table_becomes_tabel_mk(tmp_path):
    pdf = spec_fixtures.make_mini_transkrip_pdf(tmp_path / "t.pdf")
    table, warnings = _detect(pdf, tmp_path)
    element = table.element
    assert element["komponen"] == "tabel_mk@1"
    assert element["y_pertama"] == 56.0 and element["y_lanjutan"] == 25.0
    assert element["blok"] == [{"x": 12.0, "kolom": [18.0, 70.0, 12.0, 14.0]}]
    assert element["isi"] == ["kode", {"id": "mata_kuliah", "en": "mata_kuliah_en",
                                       "mode": "tumpuk"}, "sks", "nilai"]
    assert element["header"] == [["KODE", "Code"], ["MATA KULIAH", "Course"],
                                 ["SKS", "Credit"], ["NILAI", "Grade"]]
    assert element["align"] == ["C", "L", "C", "C"]
    assert element["h_baris"] == 3.6 and element["h_pad"] == 1.0
    assert element["h_header"] == 7.3
    assert element["garis_baris"] is False
    assert element["batas_y"] == {"pertama": 289.0, "lanjutan": 289.0}
    assert element["font_en"] == ["Arial", "I", 8.0] and element["warna_en"] == "#0066ff"
    assert table.sample[0] == {"kode": "MK101", "mata_kuliah": "Pengantar Ilmu",
                               "mata_kuliah_en": "Introduction to Science",
                               "sks": "2", "nilai": "A"}
    assert len(table.sample) == 4
    assert warnings == []


def test_prose_read_as_a_stream_table_is_not_a_course_table(tmp_path):
    """Review Focus 3: ingest reads prose lines as a stream table; codegen's
    IR skips it (text already in the page stream), and so must we."""
    pdf = spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf")
    table, _ = _detect(pdf, tmp_path)
    assert table is None


def _two_level_member():
    """NO | NAMA | NILAI (ABS | MUTU), no EN line anywhere -- the KHS shape."""
    head = [cell(0, 0, 10, 20, record(1, 5, 9, 14, ("NO", False, False))),
            cell(10, 0, 30, 20, record(11, 5, 29, 14, ("NAMA", False, False))),
            cell(30, 0, 60, 10, record(40, 1, 50, 9, ("NILAI", False, False))), None]
    sub = [None, None, cell(30, 10, 45, 20, record(31, 11, 44, 19, ("ABS", False, False))),
           cell(45, 10, 60, 20, record(46, 11, 59, 19, ("MUTU", False, False)))]
    body = [cell(0, 20, 10, 30, record(1, 21, 9, 29, ("1", False, False))),
            cell(10, 20, 30, 30, record(11, 21, 29, 29, ("Basis Data", False, False))),
            cell(30, 20, 45, 30, record(31, 21, 44, 29, ("85", False, False))),
            cell(45, 20, 60, 30, record(46, 21, 59, 29, ("3.5", False, False)))]
    footer = [cell(0, 30, 30, 40, record(1, 31, 29, 39, ("Jumlah", False, False))), None,
              cell(30, 30, 45, 40), cell(45, 30, 60, 40)]
    cells = [head, sub, body, footer]
    header, rows, rest = tabel._split_rows(cells)
    return tabel.Member({"id": "t"}, 1, cells, header, rows, rest, 0, 20, 30, 40)


def test_a_two_level_header_splits_into_header_body_and_footer():
    member = _two_level_member()
    assert (member.header_rows, member.body_rows, member.footer_rows) == ([0, 1], [2], [3])


def test_a_two_level_header_keeps_its_lowest_level_and_names_the_parent():
    """Review Focus 2: a header without EN lines is `[id]`, not `[id, ""]`."""
    member = _two_level_member()
    edges = tabel._edges(member)
    assert tabel._header_text(member, 2, edges)[0] == ["ABS"]
    assert tabel._header_text(member, 2, edges)[3] == ["NILAI"]
    ids, ens, _, parents = tabel._header_text(member, 0, edges)
    assert (ids, ens, parents) == (["NO"], [], [])


# -- Fix round 1 (code review), findings 1-6 --------------------------------


class _FakePack:
    """A minimal `pack` stand-in for `detect()` unit tests that don't need
    a real PDF -- just `manifest()` and `table_cells(id)`."""

    def __init__(self, entries, cells_by_id):
        self._manifest = {"tables": entries}
        self._cells = cells_by_id

    def manifest(self):
        return self._manifest

    def table_cells(self, table_id):
        return self._cells.get(table_id)


def _two_col_table(rows_data, y0: float = 0.0):
    """A minimal 2-column table's `cells`: `rows_data` is a list of
    (left, right) text tuples, one row each, 10pt tall, starting at `y0`."""
    cells = []
    y = y0
    for left_text, right_text in rows_data:
        cells.append([cell(0, y, 20, y + 10, record(1, y + 1, 19, y + 9, (left_text, False, False))),
                      cell(20, y, 60, y + 10, record(21, y + 1, 59, y + 9, (right_text, False, False)))])
        y += 10
    return cells


def test_more_than_12_columns_is_dropped(tmp_path):
    """Finding 1: PdfSpecValidator::MAKS_KOLOM = 12 rejects the whole
    recipe outright -- tabel_mk must refuse to emit one instead."""
    pdf = spec_fixtures.make_wide_table_pdf(tmp_path / "t.pdf")
    table, warnings = _detect(pdf, tmp_path)
    assert table is None
    assert "tabel_mk: 13 kolom melebihi 12, tabel dilewati" in warnings


def test_wrapped_name_column_without_en_becomes_tumpuk(tmp_path):
    """Finding 2: the KHS shape -- a name column that wraps to two lines
    with no italic EN line at all must still be drawn `tumpuk`, or the
    engine's own row-height math (which only wraps `is_array($kolom)`
    columns) undercounts every row's height."""
    pdf = spec_fixtures.make_wrapped_name_no_en_pdf(tmp_path / "t.pdf")
    table, warnings = _detect(pdf, tmp_path)
    element = table.element
    assert element["isi"][1] == {"id": "mata_kuliah", "mode": "tumpuk"}
    assert "tabel_mk: kolom nama tanpa baris EN (deteksi dari nama 2 baris)" in warnings
    # The pitch between courses is 8.2mm; h_pad is 1.0mm; the wrapped name
    # is 2 lines -- h_baris must reproduce that pitch: (8.2 - 1.0) / 2.
    assert element["h_baris"] == round((8.2 - 1.0) / 2, 2) == 3.6
    assert len(table.sample) == 6
    assert table.sample[0]["mata_kuliah"] == "Pengantar Ilmu Lanjutan nama"


def test_header_literal_warnings_are_not_dropped(tmp_path):
    """Finding 4: `units.literal`'s warning was thrown away for header
    text -- a curly brace in a heading must surface a warning like it
    does everywhere else in the module."""
    pdf = spec_fixtures.make_header_with_brace_pdf(tmp_path / "t.pdf")
    table, warnings = _detect(pdf, tmp_path)
    assert table.element["header"][0][0] == "KO(DE"
    assert any("curly braces replaced" in w for w in warnings)


def test_a_chain_with_an_unreadable_member_is_skipped_entirely():
    """Finding 5: a member that fails to parse must not silently vanish
    from its chain (which would let a later page become `members[0]`)
    -- the whole chain is skipped, with a warning naming the page."""
    head_cells = _two_col_table([("KODE", "NAMA"), ("MK1", "Basis Data")])
    entries = [{"id": "a", "page": 1, "continues": None},
               {"id": "b", "page": 2, "continues": "a"}]
    pack = _FakePack(entries, {"a": head_cells, "b": [[None, None]]})
    warnings = []
    table = tabel.detect(pack, page_rules={}, page_height_mm=297.0,
                         eligible={"a", "b"}, warnings=warnings)
    assert table is None
    assert "tabel_mk: anggota rantai halaman 2 tidak bisa dibaca, tabel dilewati" in warnings


def test_a_continuation_page_that_skips_its_header_keeps_its_data():
    """Finding 6 (b): a continuation page whose first row is NOT a
    repeated header (an irregular source) must not have that row folded
    into a discarded 'header' -- it is data, with a warning."""
    head_cells = _two_col_table([("KODE", "NAMA"), ("MK1", "Basis Data"), ("MK2", "Statistika")])
    cont_cells = _two_col_table([("MK9", "Data Lanjutan"), ("MK10", "Data Lain")])
    entries = [{"id": "a", "page": 1, "continues": None},
               {"id": "b", "page": 2, "continues": "a"}]
    pack = _FakePack(entries, {"a": head_cells, "b": cont_cells})
    warnings = []
    table = tabel.detect(pack, page_rules={1: [], 2: []}, page_height_mm=297.0,
                         eligible={"a", "b"}, warnings=warnings)
    assert table is not None
    assert table.members[1].header_rows == []
    assert table.members[1].body_rows == [0, 1]
    assert "tabel_mk: halaman 2 tanpa header berulang" in warnings
    assert {"kode": "MK9", "nama": "Data Lanjutan"} in table.sample
    assert len(table.sample) == 4


def test_a_third_page_whose_geometry_drifts_from_page_two_warns():
    """Finding 6 (a): y_lanjutan/batas_y.lanjutan are only ever measured
    from page 2 -- page 3+ is assumed to match it. When it doesn't,
    that assumption must say so."""
    head_cells = _two_col_table([("KODE", "NAMA"), ("MK1", "Basis Data")])
    page2_cells = _two_col_table([("KODE", "NAMA"), ("MK2", "Statistika")])
    page3_cells = _two_col_table([("KODE", "NAMA"), ("MK3", "Metodologi")], y0=5.0)
    entries = [{"id": "a", "page": 1, "continues": None},
               {"id": "b", "page": 2, "continues": "a"},
               {"id": "c", "page": 3, "continues": "b"}]
    pack = _FakePack(entries, {"a": head_cells, "b": page2_cells, "c": page3_cells})
    warnings = []
    tabel.detect(pack, page_rules={1: [], 2: [], 3: []}, page_height_mm=297.0,
                 eligible={"a", "b", "c"}, warnings=warnings)
    assert ("tabel_mk: halaman lanjutan 3 berbeda dari halaman 2 "
            "(y_lanjutan/batas_y memakai halaman 2)") in warnings


def test_detect_on_a_two_level_header_warns_about_the_dropped_parent():
    """Finding 3: the two-level-header parent warning is only ever
    exercised through `_header_text` directly -- lock it through
    `detect()` too."""
    member = _two_level_member()
    entries = [{"id": "t", "page": 1, "continues": None}]
    pack = _FakePack(entries, {"t": member.cells})
    warnings = []
    table = tabel.detect(pack, page_rules={1: []}, page_height_mm=297.0,
                         eligible={"t"}, warnings=warnings)
    assert table is not None
    assert any("two-level header 'NILAI' over 'ABS'" in w for w in warnings)
    assert any("two-level header 'NILAI' over 'MUTU'" in w for w in warnings)


def test_two_block_table_continuing_to_a_second_page_locks_geometry(tmp_path):
    """Finding 3: the main rulings (duplicate_header -> 2 blocks, each
    with its own column widths; batas_y.pertama = source body bottom +
    1mm when the table continues; y_lanjutan = page 2's own top) had no
    end-to-end test."""
    pdf = spec_fixtures.make_two_block_two_page_transkrip_pdf(tmp_path / "t.pdf")
    table, warnings = _detect(pdf, tmp_path)
    element = table.element
    assert element["blok"] == [{"x": 12.0, "kolom": [14.0, 52.0, 10.0, 12.0]},
                               {"x": 100.0, "kolom": [14.0, 52.0, 10.0, 12.0]}]
    assert element["y_pertama"] == 40.0
    assert element["y_lanjutan"] == 25.0
    assert element["batas_y"] == {"pertama": 277.9, "lanjutan": 289.0}
    assert len(table.sample) == 76
    assert warnings == []


def test_three_page_table_locks_batas_y_lanjutan_to_page_two(tmp_path):
    """Finding 3: batas_y.lanjutan on a 3+ page table is measured from
    page 2's own body bottom, not page 1's or the last page's."""
    pdf = spec_fixtures.make_three_page_transkrip_pdf(tmp_path / "t.pdf")
    table, warnings = _detect(pdf, tmp_path)
    assert table.element["batas_y"] == {"pertama": 277.9, "lanjutan": 279.3}
    assert len(table.sample) == 63
    # The (shorter) 3rd page's own body bottom differs from page 2's --
    # finding 6(a)'s warning is expected here too.
    assert any("halaman lanjutan 3 berbeda dari halaman 2" in w for w in warnings)


def test_duplicate_header_with_mismatched_halves_stays_one_block(tmp_path):
    """Finding 3: `duplicate_header` fires from repeated column names
    even when the two halves' own headings differ -- that must fall
    back to one (8-column) block, with a warning, not crash or silently
    pick a half."""
    pdf = spec_fixtures.make_duplicate_header_mismatch_pdf(tmp_path / "t.pdf")
    table, warnings = _detect(pdf, tmp_path)
    element = table.element
    assert element["blok"] == [{"x": 12.0, "kolom": [14.0, 52.0, 10.0, 12.0,
                                                      14.0, 52.0, 10.0, 12.0]}]
    assert any("duplicate_header but halves differ" in w for w in warnings)


def test_ruled_rows_table_warns_instead_of_claiming_unruled(tmp_path):
    """Finding 3: a table with an actual rule under every row (not
    tabel_mk's `unruled_rows` shape) must warn, not silently emit
    `garis_baris: false` for a layout the engine can't draw."""
    pdf = spec_fixtures.make_ruled_rows_transkrip_pdf(tmp_path / "t.pdf")
    table, warnings = _detect(pdf, tmp_path)
    assert "garis_baris" not in table.element
    assert any("rows are ruled" in w for w in warnings)
