"""F4b amendment 2026-09-27, spec §14.5 C and D: text style from the source --
biodata label style and value colour (C1, C2), a label never glued to its
value (C5) -- and a legend's own lines (D)."""

from dockit.codegen import spec
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures


def _build(tmp_path, maker, jenis="transkrip", **kw):
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis=jenis)


def _biodata(recipe):
    return next(e for e in recipe["halaman"]["pertama"] if e["tipe"] == "biodata")


def test_c1_c2_bold_labels_and_coloured_values_come_from_the_source(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_styled_biodata_pdf)
    element = _biodata(result.recipe)
    assert (element["gaya_label"], element["warna_isi"]) == ("B", "#cc0000")
    assert element["font_label"] == ["Arial", "", 9.0]          # font_label[1] stays ignored
    rows = {row["label"]: row for row in element["baris"]}
    assert rows["Angkatan"]["gaya_label"] == ""                  # the one regular label
    assert rows["Nomor Induk"]["warna_isi"] == "#000000"         # the one black value
    assert "gaya_label" not in rows["Nama"] and "warna_isi" not in rows["Nama"]
    assert result.recipe["versi"] == 2


def test_c1_a_regular_block_writes_no_style_field(tmp_path):
    element = _biodata(_build(tmp_path, spec_fixtures.make_mini_transkrip_pdf).recipe)
    assert "gaya_label" not in element and "warna_isi" not in element


def test_c5_a_label_and_its_distant_value_are_two_teks(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_label_value_gap_pdf)
    texts = [e for e in spec._recipe_elements(result.recipe) if e["tipe"] == "teks"]
    by_text = {e["isi"]: e for e in texts}
    assert {"Jumlah SKS", ": 24", "Indeks Prestasi Kumulatif", ": 3.25"} <= set(by_text)
    assert by_text[": 24"]["x"] > by_text["Jumlah SKS"]["x"] + by_text["Jumlah SKS"]["w"]


def test_d_a_legend_ruled_by_zone_is_a_garis_tabel_object(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_legend_partial_lines_pdf)
    legend = next(e for e in spec._recipe_elements(result.recipe) if e["tipe"] == "tabel_daftar")
    assert legend["garis"] == {"header_luar": "kotak", "header_dalam": True, "isi_vertikal": True,
                               "isi_luar": "kotak", "baris": "tidak"}
    assert [k["w"] for k in legend["kolom"]] == [14.0, 14.0, 22.0]


def test_d_a_legend_ruled_cell_by_cell_keeps_garis_true(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_legends_pdf)
    legends = [e for e in spec._recipe_elements(result.recipe) if e["tipe"] == "tabel_daftar"]
    assert legends and all(e["garis"] is True for e in legends)
