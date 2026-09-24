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
