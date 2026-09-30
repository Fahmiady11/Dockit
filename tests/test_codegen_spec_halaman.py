"""F4b amendment 2026-09-27, spec §14.5 B: pages and flow -- page numbers as
{halaman}/{jumlah_halaman} (B1), the continuation margins (B2), two tables
on one page as one table (B3), the penutup the source spilled onto the next
page (B4), halaman.tambahan (B5), copies per chain and the render order the
gate pairs by (B6), and KHS without course data staying one page (§14.5 E)."""

import json

from pypdf import PdfReader

from dockit.codegen import spec
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import spec_fixtures
from tests.spec_helpers import render, validate


def _build(tmp_path, maker, jenis="transkrip", **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis=jenis)


def _render(tmp_path, result):
    recipe, data = tmp_path / "resep.json", tmp_path / "data.json"
    recipe.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    data.write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    checked = validate(recipe)
    assert checked.stdout == "VALID\n", checked.stdout
    assert render(recipe, data, tmp_path / "out.pdf") == 0
    return PdfReader(str(tmp_path / "out.pdf"))


def _isi(elements):
    return [e.get("isi") for e in elements]


def test_b1_page_numbers_become_placeholders_on_every_page(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_page_numbers_pdf)
    recipe = result.recipe
    assert recipe["versi"] == 2
    assert "Halaman {halaman} dari {jumlah_halaman}" in _isi(recipe["halaman"]["pertama"])
    assert _isi(recipe["halaman"]["lanjutan"]) == ["Halaman {halaman} dari {jumlah_halaman}"]
    assert recipe["tabel_mk"]["komponen"] == "tabel_mk@2"      # {jumlah_halaman} needs @2
    reader = _render(tmp_path, result)
    texts = [page.extract_text() for page in reader.pages]
    assert len(texts) == 2
    assert "Halaman 1 dari 2" in texts[0] and "Halaman 2 dari 2" in texts[1]


def test_b1_an_identifier_or_a_count_in_the_band_is_never_a_page_number(tmp_path):
    assert spec._page_placeholder({"tipe": "teks", "isi": "0000000001"}, 1, 2) is None
    assert spec._page_placeholder({"tipe": "teks", "isi": "138"}, 1, 2) is None
    assert spec._page_placeholder({"tipe": "teks", "isi": "Hal 2/3"}, 2, 3)["isi"] == (
        "Hal {halaman}/{jumlah_halaman}")
    assert spec._page_placeholder({"tipe": "teks", "isi": "2"}, 2, 2)["isi"] == "{halaman}"
    result = _build(tmp_path, spec_fixtures.make_penutup_spill_pdf)
    texts = [e.get("isi") for e in spec._recipe_elements(result.recipe)]
    assert "138" in texts                                    # the summary's value stays
    assert not any("'138'" in w for w in result.warnings)


def test_b2_b4_a_penutup_the_source_spilled_keeps_its_page(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_penutup_spill_pdf)
    penutup = result.recipe["penutup"]
    assert [e["tipe"] for e in penutup["elemen"]][-1] == "grup"
    assert penutup["elemen"][-1]["id"] == "penutup_lanjut"
    assert penutup["bagian_atas"] == len(penutup["elemen"]) - 1
    assert [e["tipe"] for e in penutup["elemen"][-1]["elemen"]] == ["teks", "ttd"]
    assert result.recipe["tabel_mk"]["y_lanjutan"] == 20.1    # B2: the spill page's own top
    assert result.stats["urutan_halaman"] == [1, 2]
    reader = _render(tmp_path, result)
    assert len(reader.pages) == 2
    assert "Ketua Program Studi" in reader.pages[1].extract_text()


def test_b4_a_spilled_part_taller_than_a_page_fails_instead_of_dropping():
    try:
        spec.penutup.compose([], 250.0, warnings=[], spill=[
            {"tipe": "kotak", "x": 10.0, "y": 20.0, "w": 10.0, "h": 280.0}], y_lanjutan=25.0, y_maxpage=289.0)
    except DockitError as err:
        assert err.code == "PENUTUP_TIDAK_LENGKAP" and "tidak ada yang dibuang" in str(err)
    else:
        raise AssertionError("expected PENUTUP_TIDAK_LENGKAP")


def test_b5_a_document_without_a_course_table_keeps_every_page(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_no_table_pages_pdf, jenis="ijazah")
    halaman = result.recipe["halaman"]
    assert result.recipe["versi"] == 2 and "tabel_mk" not in result.recipe
    assert [e["isi"] for e in halaman["tambahan"][1]["elemen"]][:2] == [
        "IJAZAH CONTOH", "Diberikan kepada MHS-0003"]
    assert result.stats["urutan_halaman"] == [1, 2, 3]
    assert len(_render(tmp_path, result).pages) == 3


def test_b5_more_than_ten_extra_pages_is_too_many_elements(tmp_path, monkeypatch):
    monkeypatch.setattr(spec, "MAX_TAMBAHAN", 1)
    try:
        _build(tmp_path, spec_fixtures.make_no_table_pages_pdf, jenis="ijazah")
    except DockitError as err:
        assert err.code == "TOO_MANY_ELEMENTS" and "halaman.tambahan: 2 halaman" in str(err)
    else:
        raise AssertionError("expected TOO_MANY_ELEMENTS")


def test_awal_a_content_page_before_the_table_is_halaman_awal(tmp_path):
    """Owner decision 2026-09-27 (spec §14.12): a content page before the course
    table is reproduced as halaman.awal, drawn before halaman.pertama and counted
    in the engine's page plan; nothing is left out of the gate."""
    result = _build(tmp_path, spec_fixtures.make_pre_table_page_pdf)
    recipe = result.recipe
    assert recipe["versi"] == 2 and recipe["tabel_mk"]["komponen"] == "tabel_mk@2"
    awal = recipe["halaman"]["awal"]
    assert len(awal) == 1
    assert _isi(awal[0]["elemen"])[0] == "DESKRIPSI PROGRAM STUDI CONTOH"
    assert "Halaman {halaman} dari {jumlah_halaman}" in _isi(awal[0]["elemen"])
    assert "DESKRIPSI PROGRAM STUDI CONTOH" not in _isi(recipe["halaman"]["pertama"])
    assert "halaman_diabaikan" not in result.stats
    assert result.stats["urutan_halaman"] == [1, 2]
    assert any("page 1: halaman.awal[0]" in w for w in result.warnings)
    reader = _render(tmp_path, result)
    texts = [page.extract_text() for page in reader.pages]
    assert len(texts) == 2
    assert "DESKRIPSI PROGRAM STUDI CONTOH" in texts[0] and "Halaman 1 dari 2" in texts[0]
    assert "Halaman 2 dari 2" in texts[1]


def test_awal_a_blank_page_before_the_table_stays_ignored(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_pre_table_page_pdf, blank=True)
    assert result.stats["halaman_diabaikan"] == [{"halaman": 2, "alasan": "kosong"}]
    assert len(result.recipe["halaman"]["awal"]) == 1
    assert result.stats["urutan_halaman"] == [1, 3]
    assert len(_render(tmp_path, result).pages) == 2


def test_awal_more_than_ten_pages_before_the_table_is_too_many_elements(tmp_path, monkeypatch):
    monkeypatch.setattr(spec, "MAX_AWAL", 0)
    try:
        _build(tmp_path, spec_fixtures.make_pre_table_page_pdf)
    except DockitError as err:
        assert err.code == "TOO_MANY_ELEMENTS" and "halaman.awal: 1 halaman" in str(err)
    else:
        raise AssertionError("expected TOO_MANY_ELEMENTS")


def test_e_a_khs_without_course_rows_stays_one_page(tmp_path):
    """§14.5 E: the vocabulary sees a course-table header with no course row --
    no halaman.tambahan, so the gate still fails on the pages left out."""
    result = _build(tmp_path, spec_fixtures.make_no_table_pages_pdf, jenis="khs", course_header=True)
    assert "tambahan" not in result.recipe["halaman"] and "tabel_mk" not in result.recipe
    assert result.stats["urutan_halaman"] == [1]
    assert any("header tabel MK tanpa baris MK" in w for w in result.warnings)


def test_b6_a_later_chain_repeating_the_table_is_a_copy(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_copy_chain_pdf)
    assert result.stats["halaman_diabaikan"] == [{"halaman": 2, "alasan": "salinan"}]
    assert result.stats["urutan_halaman"] == [1]
    assert len(result.sample["content"]) == 20
    assert len(_render(tmp_path, result).pages) == 1
    assert "tabel_mk: rantai halaman [2] mengulang tabel halaman [1]; salinan (B6)" in result.warnings


def test_b6_build_skips_exactly_the_pages_tabel_marks_as_copies(tmp_path, monkeypatch):
    """The ruled path: tabel._copies finds the copy chain, MkTable.copy_pages
    carries it, and build() ignores those pages -- without it, page 2 is not
    a copy any more: a second course table on a drawn page (FW-D I-1)."""
    seen = []
    real = spec.tabel._copies

    def spy(*args, **kw):
        seen.append(real(*args, **kw))
        return seen[-1]
    monkeypatch.setattr(spec.tabel, "_copies", spy)
    _build(tmp_path / "a", spec_fixtures.make_copy_chain_pdf)
    assert seen == [[2]]
    monkeypatch.setattr(spec.tabel, "_copies", lambda *a, **k: [])
    try:
        _build(tmp_path / "b", spec_fixtures.make_copy_chain_pdf)
    except DockitError as err:
        assert err.code == "TABEL_MK_GANDA"
    else:
        raise AssertionError("expected TABEL_MK_GANDA")


def test_e_course_header_only_needs_a_vocabulary_header_without_course_rows(tmp_path):
    from dockit.codegen import common

    def check(name, jenis, **kw):
        ingest(spec_fixtures.make_no_table_pages_pdf(tmp_path / f"{name}.pdf", **kw), tmp_path / name)
        pack = DocPack.open(tmp_path / name)
        eligible = {op["id"] for page in common.build_ir(pack, mode="template")["pages"]
                    for op in page["ops"] if op["op"] == "table" and op.get("id")}
        return spec.tabel.course_header_only(pack, spec.vocab.load(jenis) if jenis else None, eligible)
    assert check("header", "khs", course_header=True) is True
    assert check("plain", "khs") is False
    assert check("novocab", None, course_header=True) is False
    rows = _build(tmp_path / "rows", spec_fixtures.make_copy_chain_pdf, jenis="khs")
    assert not any("header tabel MK tanpa baris MK" in w for w in rows.warnings)


def test_b3_two_tables_side_by_side_are_one_table_on_one_page(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_mk2_side_by_side_pdf)
    assert len(result.recipe["tabel_mk"]["blok"]) == 2
    assert any("dibaca sebagai blok kanan (B3)" in w for w in result.warnings)
    assert result.stats["urutan_halaman"] == [1]
    assert len(_render(tmp_path, result).pages) == 1


def test_f5a_a_zero_padded_page_number_keeps_its_width():
    """"Hal. 02" prints {halaman|nol:2}, not a plain {halaman} that would print "Hal. 2"."""
    ph = spec._page_placeholder
    assert ph({"tipe": "teks", "isi": "Hal. 02"}, 2, 10)["isi"] == "Hal. {halaman|nol:2}"
    assert ph({"tipe": "teks", "isi": "Halaman 2 dari 10"}, 2, 10)["isi"] == (
        "Halaman {halaman} dari {jumlah_halaman}")
    assert ph({"tipe": "teks", "isi": "Hal. 02 dari 02"}, 2, 2)["isi"] == (
        "Hal. {halaman|nol:2} dari {jumlah_halaman|nol:2}")
    assert ph({"tipe": "teks", "isi": "Hal. 002"}, 2, 10)["isi"] == "Hal. {halaman|nol:3}"
    ganda = {"tipe": "teks_ganda", "potongan": [{"isi": "Hal. "}, {"isi": "02"}]}
    assert ph(ganda, 2, 10)["potongan"][1]["isi"] == "{halaman|nol:2}"
    assert ph({"tipe": "teks", "isi": "0000000001"}, 1, 2) is None


def test_f5a_padded_pages_crossing_9_to_10_keep_the_padding_in_lanjutan():
    """"09" and "10" are the same header; the survivor keeps nol:2 whichever page is ref."""
    assert spec.PAGE_DIGITS <= 4        # |nol:N takes N 1..4
    warnings: list[str] = []
    ph = spec._page_placeholder
    items = [(n, ph({"tipe": "teks", "x": 5, "y": 5, "isi": f"Hal. {n:02d}"}, n, 12)) for n in (9, 10, 11)]
    assert [e["isi"] for _, e in items] == ["Hal. {halaman|nol:2}", "Hal. {halaman}", "Hal. {halaman}"]
    out = spec._lanjutan(items, [9, 10, 11], warnings)
    assert [e["isi"] for e in out] == ["Hal. {halaman|nol:2}"] and not warnings
    warnings = []
    out = spec._lanjutan(items[1:] + items[:1], [10, 11, 9], warnings)     # ref is an unpadded page
    assert [e["isi"] for e in out] == ["Hal. {halaman|nol:2}"] and not warnings
