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


def _two_level_member(courses: int = 1):
    """NO | NAMA | NILAI (ABS | MUTU), no EN line anywhere -- the KHS shape;
    `courses` body rows (F4b: detect() needs >= 3, the split tests one)."""
    head = [cell(0, 0, 10, 20, record(1, 5, 9, 14, ("NO", False, False))),
            cell(10, 0, 30, 20, record(11, 5, 29, 14, ("NAMA", False, False))),
            cell(30, 0, 60, 10, record(40, 1, 50, 9, ("NILAI", False, False))), None]
    sub = [None, None, cell(30, 10, 45, 20, record(31, 11, 44, 19, ("ABS", False, False))),
           cell(45, 10, 60, 20, record(46, 11, 59, 19, ("MUTU", False, False)))]
    body = []
    for n in range(courses):
        y = 20 + 10 * n
        body.append([cell(0, y, 10, y + 10, record(1, y + 1, 9, y + 9, (str(n + 1), False, False))),
                     cell(10, y, 30, y + 10, record(11, y + 1, 29, y + 9, ("Basis Data", False, False))),
                     cell(30, y, 45, y + 10, record(31, y + 1, 44, y + 9, ("85", False, False))),
                     cell(45, y, 60, y + 10, record(46, y + 1, 59, y + 9, ("3.5", False, False)))])
    y = 20 + 10 * courses
    footer = [cell(0, y, 30, y + 10, record(1, y + 1, 29, y + 9, ("Jumlah", False, False))), None,
              cell(30, y, 45, y + 10), cell(45, y, 60, y + 10)]
    cells = [head, sub, *body, footer]
    header, rows, rest = tabel._split_rows(cells)
    return tabel.Member({"id": "t"}, 1, cells, header, rows, rest, 0, 20, y, y + 10)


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


def _mk_table(rows_data, y0: float = 0.0):
    """A minimal KODE | NAMA | SKS table's `cells` (F4b: three columns is
    the least a course table has): `rows_data` is a list of (kode, nama)
    text tuples, one row each, 10pt tall, starting at `y0`; the third
    column reads "SKS" on a "KODE" row and "2" on every other."""
    cells = []
    y = y0
    for left_text, right_text in rows_data:
        third = "SKS" if left_text == "KODE" else "2"
        cells.append([cell(0, y, 20, y + 10, record(1, y + 1, 19, y + 9, (left_text, False, False))),
                      cell(20, y, 60, y + 10, record(21, y + 1, 59, y + 9, (right_text, False, False))),
                      cell(60, y, 75, y + 10, record(61, y + 1, 74, y + 9, (third, False, False)))])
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
    head_cells = _mk_table([("KODE", "NAMA"), ("MK1", "Basis Data")])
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
    head_cells = _mk_table([("KODE", "NAMA"), ("MK1", "Basis Data"), ("MK2", "Statistika")])
    cont_cells = _mk_table([("MK9", "Data Lanjutan"), ("MK10", "Data Lain")])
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
    assert {"kode": "MK9", "nama": "Data Lanjutan", "sks": "2"} in table.sample
    assert len(table.sample) == 4


def test_a_continuation_header_that_wraps_differently_is_still_recognised():
    """Finding 6 (b), fix round 2: comparing header text line-by-line
    misfiles a header that repeats the same words but happens to wrap
    them across a different number of lines on a later page. Comparing
    normalised (all lines joined, whitespace collapsed, casefolded)
    text on both sides fixes that -- it is still recognised as a
    repeated header, no warning, and the row is not lost as data."""
    def sks(y, text):
        return cell(60, y, 75, y + 10, record(61, y + 1, 74, y + 9, (text, False, False)))

    head_cells = [
        [cell(0, 0, 20, 10, record(1, 1, 19, 9, ("KODE", False, False))),
         cell(20, 0, 60, 10, record(21, 1, 59, 9, ("NAMA LENGKAP", False, False))), sks(0, "SKS")],
        [cell(0, 10, 20, 20, record(1, 11, 19, 19, ("MK1", False, False))),
         cell(20, 10, 60, 20, record(21, 11, 59, 19, ("Basis Data", False, False))), sks(10, "2")],
        [cell(0, 20, 20, 30, record(1, 21, 19, 29, ("MK3", False, False))),
         cell(20, 20, 60, 30, record(21, 21, 59, 29, ("Etika", False, False))), sks(20, "2")],
    ]
    cont_cells = [
        [cell(0, 0, 20, 10, record(1, 1, 19, 4, ("KODE", False, False))),
         cell(20, 0, 60, 10, record(21, 1, 59, 4, ("NAMA", False, False)),
              record(21, 5, 59, 9, ("LENGKAP", False, False))), sks(0, "SKS")],
        [cell(0, 10, 20, 20, record(1, 11, 19, 19, ("MK2", False, False))),
         cell(20, 10, 60, 20, record(21, 11, 59, 19, ("Statistika", False, False))), sks(10, "2")],
    ]
    entries = [{"id": "a", "page": 1, "continues": None},
               {"id": "b", "page": 2, "continues": "a"}]
    pack = _FakePack(entries, {"a": head_cells, "b": cont_cells})
    warnings = []
    table = tabel.detect(pack, page_rules={1: [], 2: []}, page_height_mm=297.0,
                         eligible={"a", "b"}, warnings=warnings)
    assert table is not None
    assert table.members[1].header_rows == [0]
    assert table.members[1].body_rows == [1]
    assert not any("tanpa header berulang" in w for w in warnings)
    assert {"kode": "MK2", "nama_lengkap": "Statistika", "sks": "2"} in table.sample
    assert len(table.sample) == 3


def test_a_third_page_whose_top_drifts_from_page_two_warns():
    """Finding 6 (a), fix round 2: `top` must match page 2 on EVERY
    continuation page (they are all drawn at `y_lanjutan`) -- including
    the chain's last page, since a wrong `top` there is still wrong."""
    head_cells = _mk_table([("KODE", "NAMA"), ("MK1", "Basis Data")])
    page2_cells = _mk_table([("KODE", "NAMA"), ("MK2", "Statistika")])
    page3_cells = _mk_table([("KODE", "NAMA"), ("MK3", "Metodologi")], y0=5.0)
    entries = [{"id": "a", "page": 1, "continues": None},
               {"id": "b", "page": 2, "continues": "a"},
               {"id": "c", "page": 3, "continues": "b"}]
    pack = _FakePack(entries, {"a": head_cells, "b": page2_cells, "c": page3_cells})
    warnings = []
    tabel.detect(pack, page_rules={1: [], 2: [], 3: []}, page_height_mm=297.0,
                 eligible={"a", "b", "c"}, warnings=warnings)
    assert ("tabel_mk: halaman lanjutan 3 berbeda dari halaman 2 "
            "(y_lanjutan/batas_y memakai halaman 2)") in warnings


def test_a_non_last_page_whose_body_bottom_drifts_from_page_two_warns():
    """Finding 6 (a), fix round 2: `body_bottom` is only comparable on a
    page that is itself full -- so it is checked for every continuation
    member EXCEPT the chain's last one (which legitimately ends early).
    Here page 3 is not last (page 4 follows), so its own shorter body
    (matching top, one fewer row than page 2) must still warn."""
    head_cells = _mk_table([("KODE", "NAMA"), ("MK1", "Basis Data")])
    page2_cells = _mk_table([("KODE", "NAMA"), ("MK2", "Statistika"), ("MK3", "Lainnya")])
    page3_cells = _mk_table([("KODE", "NAMA"), ("MK4", "Metodologi")])
    page4_cells = _mk_table([("KODE", "NAMA"), ("MK5", "Terakhir")])
    entries = [{"id": "a", "page": 1, "continues": None},
               {"id": "b", "page": 2, "continues": "a"},
               {"id": "c", "page": 3, "continues": "b"},
               {"id": "d", "page": 4, "continues": "c"}]
    pack = _FakePack(entries, {"a": head_cells, "b": page2_cells,
                               "c": page3_cells, "d": page4_cells})
    warnings = []
    tabel.detect(pack, page_rules={1: [], 2: [], 3: [], 4: []}, page_height_mm=297.0,
                 eligible={"a", "b", "c", "d"}, warnings=warnings)
    assert ("tabel_mk: halaman lanjutan 3 berbeda dari halaman 2 "
            "(y_lanjutan/batas_y memakai halaman 2)") in warnings
    # Page 4 IS the last member: its own (also shorter) body must not
    # trigger the same warning.
    assert not any("halaman lanjutan 4" in w for w in warnings)


def test_detect_on_a_two_level_header_warns_about_the_dropped_parent():
    """Finding 3: the two-level-header parent warning is only ever
    exercised through `_header_text` directly -- lock it through
    `detect()` too."""
    member = _two_level_member(courses=3)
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
    assert element["batas_y"] == {"pertama": 277.9, "lanjutan": 277.9}     # spec B2 (FW-D I-2)
    assert len(table.sample) == 76
    assert warnings == []


def test_three_page_table_locks_batas_y_lanjutan_to_page_two(tmp_path):
    """Finding 3: batas_y.lanjutan on a 3+ page table is measured from
    page 2's own body bottom, not page 1's or the last page's.

    Fix round 2 (finding 6a): a normal transcript's last page legitimately
    has fewer rows than page 2 (it's simply where the courses run out),
    so this must NOT trip the page-geometry-drift warning -- page 3's own
    `top` still matches page 2's, and it is the chain's last member, so
    its shorter `body_bottom` is not compared."""
    pdf = spec_fixtures.make_three_page_transkrip_pdf(tmp_path / "t.pdf")
    table, warnings = _detect(pdf, tmp_path)
    assert table.element["batas_y"] == {"pertama": 277.9, "lanjutan": 279.3}
    assert len(table.sample) == 63
    assert not any("berbeda dari halaman 2" in w for w in warnings)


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


# -- F4b: score instead of "most body rows", F4b minimum, legends ------------

from dockit.codegen.spec import kosakata  # noqa: E402


def _grid_table(rows_data, x0: float = 0.0, y0: float = 0.0, w: float = 30.0):
    """`rows_data`: text tuples, first the header; one 10pt row each."""
    cells, y = [], y0
    for values in rows_data:
        row, x = [], x0
        for value in values:
            row.append(cell(x, y, x + w, y + 10, record(x + 1, y + 1, x + w - 1, y + 9, (value, False, False))))
            x += w
        cells.append(row)
        y += 10
    return cells


LEGEND = [("Huruf", "Angka", "Keterangan"), ("A", "4.00", "Sangat Baik"), ("B", "3.00", "Baik"),
          ("C", "2.00", "Cukup"), ("D", "1.00", "Kurang"), ("E", "0.00", "Gagal")]
COURSES = [("KODE", "NAMA", "SKS"), ("MK1", "Basis Data", "3"), ("MK2", "Statistika", "2"),
           ("MK3", "Etika", "2")]


def test_a_legend_is_never_the_course_table_with_a_vocabulary():
    """F4b D3: header words from `daftar` and neither a code nor a name
    column -- never tabel_mk, whatever its size."""
    pack = _FakePack([{"id": "leg", "page": 1, "continues": None}], {"leg": _grid_table(LEGEND)})
    warnings = []
    table = tabel.detect(pack, page_rules={1: []}, page_height_mm=297.0, eligible={"leg"},
                         warnings=warnings, kosakata=kosakata.load("transkrip"))
    assert table is None
    assert "table leg: header legenda (skala/predikat), bukan tabel_mk" in warnings


def test_without_a_vocabulary_a_two_column_legend_fails_the_minimum():
    """Shape A: the page-2 legend (2 columns) used to win as "most rows"."""
    two = [row[:2] for row in LEGEND]
    pack = _FakePack([{"id": "leg", "page": 2, "continues": None}], {"leg": _grid_table(two)})
    warnings = []
    assert tabel.detect(pack, page_rules={2: []}, page_height_mm=297.0, eligible={"leg"},
                        warnings=warnings) is None
    assert ("table leg: 2 kolom x 5 baris isi, di bawah minimum tabel_mk (3 kolom, 3 baris); "
            "bukan tabel_mk") in warnings


def test_the_better_score_wins_over_the_longer_table():
    words = [("Catatan", "Isi", "Ket")] + [(f"kata {i}", "lain", "juga") for i in range(12)]
    pack = _FakePack([{"id": "prosa", "page": 1, "continues": None},
                      {"id": "mk", "page": 1, "continues": None}],
                     {"prosa": _grid_table(words), "mk": _grid_table(COURSES, y0=200)})
    warnings = []
    table = tabel.detect(pack, page_rules={1: []}, page_height_mm=297.0, eligible={"prosa", "mk"},
                         warnings=warnings, kosakata=kosakata.load("transkrip"))
    assert table is not None and table.members[0].entry["id"] == "mk"
    assert any(w.startswith("table prosa: ") and "bukan tabel_mk" in w for w in warnings)


def test_a_tie_goes_to_the_table_on_the_earliest_page():
    pack = _FakePack([{"id": "p2", "page": 2, "continues": None},
                      {"id": "p1", "page": 1, "continues": None}],
                     {"p2": _grid_table(COURSES), "p1": _grid_table(COURSES)})
    table = tabel.detect(pack, page_rules={1: [], 2: []}, page_height_mm=297.0,
                         eligible={"p1", "p2"}, warnings=[], kosakata=kosakata.load("transkrip"))
    assert table.first_page == 1


def test_a_course_table_needs_a_code_or_a_numeric_column():
    names = [("NAMA", "DOSEN", "RUANG"), ("Basis Data", "Dr Contoh", "Aula"),
             ("Statistika", "Dr Lain", "Lab"), ("Etika", "Dr Satu", "Kelas")]
    pack = _FakePack([{"id": "t", "page": 1, "continues": None}], {"t": _grid_table(names)})
    warnings = []
    assert tabel.detect(pack, page_rules={1: []}, page_height_mm=297.0, eligible={"t"},
                        warnings=warnings) is None
    assert "table t: tanpa kolom kode atau angka; bukan tabel_mk" in warnings


def test_member_edges_are_the_tables_own_x_range():
    pack = _FakePack([{"id": "mk", "page": 1, "continues": None}], {"mk": _grid_table(COURSES, x0=15)})
    table = tabel.detect(pack, page_rules={1: []}, page_height_mm=297.0, eligible={"mk"}, warnings=[])
    assert (table.members[0].x0, table.members[0].x1) == (15, 105)
