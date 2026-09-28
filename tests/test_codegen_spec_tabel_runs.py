"""F4b §3.2: unruled course tables read from text runs (tabel_runs)."""

from dockit.codegen import common
from dockit.codegen.spec import kosakata, tabel_runs, text
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures
from tests.spec_helpers import run

VOCAB = kosakata.load("transkrip")


def _runs(tmp_path, pdf):
    ingest(pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    return {page["n"]: [op for op in page["ops"] if op["op"] == "run" and text.visible(op)]
            for page in ir["pages"]}


def _footer(run_op) -> bool:
    return run_op["text"].strip() == spec_fixtures.FOOTER_TEXT


def test_an_unruled_table_over_two_pages_is_one_chain(tmp_path):
    """Shape A: the header repeats on page 2, three rows are left there."""
    pages = _runs(tmp_path, spec_fixtures.make_unruled_two_page_transkrip_pdf(tmp_path / "t.pdf"))
    warnings = []
    table = tabel_runs.detect(pages, kosakata=VOCAB, page_height_mm=297.0, warnings=warnings,
                              is_footer=_footer)
    assert [m.page for m in table.members] == [1, 2]
    element = table.element
    assert element["isi"] == ["no", "kode", {"id": "mata_kuliah", "mode": "tumpuk"}, "sks",
                              "nilai_huruf", "nilai_angka", "mutu"]
    assert element["header"] == [["No"], ["Kode"], ["Mata Kuliah"], ["SKS"], ["Nilai", "Huruf"],
                                 ["Nilai", "Angka"], ["Mutu"]]
    assert (element["y_pertama"], element["y_lanjutan"], element["h_header"]) == (55.9, 24.9, 8.9)
    assert element["batas_y"] == {"pertama": 250.6, "lanjutan": 250.6}     # spec B2 (FW-D I-2)
    assert (element["h_baris"], element["h_pad"]) == (3.7, 0.7)   # pitch 4.4mm at 9pt
    assert element["garis_baris"] is False and element["warna_en"] == "#000000"
    assert len(table.sample) == 45
    assert table.sample[0] == {"no": "1", "kode": "MK101", "mata_kuliah": "Mata Kuliah 01", "sks": "3",
                               "nilai_huruf": "A", "nilai_angka": "4.00", "mutu": "12.00"}
    assert table.sample[-1]["kode"] == "MK145"
    assert all(len(ids) > 0 for ids in table.consumed_runs.values())
    assert "tabel_mk (run teks, halaman 1): tabel tanpa garis dibaca dari run teks, 2 halaman, 45 baris" in warnings


def test_a_page_closed_by_other_content_is_not_continued(tmp_path):
    """Without the footer predicate the page-1 footer 'closes' the chain."""
    pages = _runs(tmp_path, spec_fixtures.make_unruled_two_page_transkrip_pdf(tmp_path / "t.pdf"))
    table = tabel_runs.detect(pages, kosakata=VOCAB, page_height_mm=297.0, warnings=[])
    assert [m.page for m in table.members] == [1]


def test_two_blocks_side_by_side_with_their_own_row_pitch(tmp_path):
    """Shape B: left rows 4.2mm apart, right 5.0mm, names wrapped, 9/10/11pt."""
    pages = _runs(tmp_path, spec_fixtures.make_unruled_two_block_pdf(tmp_path / "t.pdf"))
    warnings = []
    table = tabel_runs.detect(pages, kosakata=VOCAB, page_height_mm=297.0, warnings=warnings)
    element = table.element
    assert [b["x"] for b in element["blok"]] == [10.4, 108.4]   # F4b amendment: the first column reaches its heading
    assert element["isi"] == ["no", "kode", {"id": "mata_kuliah", "mode": "tumpuk"}, "sks", "nilai"]
    assert len(table.sample) == 48
    assert table.sample[0]["mata_kuliah"] == "Mata Kuliah 01 Lanjutan Nama"   # wrapped line joined
    assert table.sample[24]["kode"] == "MK125"                               # right block after left
    assert element["font_isi"] == ["Arial", "", 9.0]                         # the smallest size in use


def test_a_legend_or_prose_never_reads_as_a_course_table(tmp_path):
    for maker in (spec_fixtures.make_text_only_pdf, spec_fixtures.make_dense_text_page_pdf):
        pages = _runs(tmp_path / maker.__name__, maker(tmp_path / f"{maker.__name__}.pdf"))
        assert tabel_runs.detect(pages, kosakata=VOCAB, page_height_mm=297.0, warnings=[]) is None


def test_without_a_vocabulary_the_detector_is_off(tmp_path):
    pages = _runs(tmp_path, spec_fixtures.make_unruled_two_block_pdf(tmp_path / "t.pdf"))
    assert tabel_runs.detect(pages, kosakata=None, page_height_mm=297.0, warnings=[]) is None


def test_rows_group_runs_by_baseline_and_cut_at_column_gaps():
    runs = [run(10, 100, "MK101", w=25, size=9), run(60, 100.5, "Basis Data", w=40, size=9),
            run(10, 112, "MK102", w=25, size=11)]
    rows = tabel_runs.rows_of(runs)
    assert [[c.text for c in row.chunks] for row in rows] == [["MK101", "Basis Data"], ["MK102"]]


def test_a_header_needs_three_roles_with_a_code_or_name_column():
    def row(*words):
        return tabel_runs.rows_of([run(10 + 60 * i, 100, w, w=30) for i, w in enumerate(words)])[0]
    assert tabel_runs.find_header([row("Kode", "Mata Kuliah", "SKS")], 0, VOCAB) is not None
    assert tabel_runs.find_header([row("Huruf", "Angka", "Bobot")], 0, VOCAB) is None     # legend
    assert tabel_runs.find_header([row("Kode", "SKS")], 0, VOCAB) is None


def test_a_header_repeated_side_by_side_is_two_blocks():
    cols = [tabel_runs.Column(x, x + 5, [name], role=role) for x, (name, role) in
            enumerate([("Kode", "kode"), ("MK", "nama"), ("SKS", "sks")] * 2)]
    assert [len(b) for b in tabel_runs.split_blocks(cols)] == [3, 3]
    assert [len(b) for b in tabel_runs.split_blocks(cols[:5])] == [5]


def test_bagi_rata_split_matches_the_engine():
    assert tabel_runs._rata_left([1.0] * 64) == 32
    assert tabel_runs._rata_left([1.0] * 33 + [2.0] + [1.0] * 30) == 33
