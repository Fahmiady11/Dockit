"""F4b §4.6: ruled legends of SIAKAD data -> tabel_daftar (recipe v2)."""

import json

from dockit.codegen import spec
from dockit.codegen.spec import daftar, kosakata
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures
from tests.spec_helpers import render, validate

VOCAB = kosakata.load("transkrip")


def _build(tmp_path, jenis="transkrip"):
    ingest(spec_fixtures.make_legends_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis=jenis)


def _daftar(recipe):
    return [e for e in recipe["penutup"]["elemen"] if e["tipe"] == "tabel_daftar"]


def test_legends_become_tabel_daftar_and_the_recipe_version_2(tmp_path):
    result = _build(tmp_path)
    recipe = result.recipe
    assert (recipe["versi"], recipe["jenis"]) == (2, "transkrip")
    assert list(recipe)[:2] == ["versi", "jenis"]
    skala, predikat = _daftar(recipe)
    assert (skala["sumber"], skala["bagi"], skala["jarak_bagi"], skala["garis"]) == ("skala_nilai", 2, 0.0, True)
    assert [k["isi"] for k in skala["kolom"]] == ["{nhuruf}", "{nangka}", "{batasbawah} - {batasatas}"]
    assert [k["header"] for k in skala["kolom"]] == [["Huruf"], ["Angka"], ["Rentang"]]
    assert [k["w"] for k in skala["kolom"]] == [12.0, 12.0, 20.0]
    assert (skala["h_baris"], skala["h_header"]) == (4.6, 4.6)
    assert [k["isi"] for k in predikat["kolom"]] == ["{ipbawah} - {ipatas}", "{namapredikat}"]
    assert "_tinggi" not in skala
    assert result.stats["elements"]["tabel_daftar"] == 2


def test_the_sample_holds_the_legends_own_rows_under_their_source(tmp_path):
    sample = _build(tmp_path).sample
    assert [r["nhuruf"] for r in sample["skala_nilai"]] == ["A", "B", "C", "D", "E"]
    assert sample["skala_nilai"][0] == {"nhuruf": "A", "nangka": "4.00", "batasbawah": "85",
                                        "batasatas": "100", "keterangan": ""}
    assert sample["predikat_kelulusan"][2] == {"namapredikat": "Memuaskan", "namapredikaten": "",
                                               "ipbawah": "2.76", "ipatas": "3.00", "bataswaktu": ""}


def test_a_legend_of_unknown_words_keeps_the_old_path(tmp_path):
    result = _build(tmp_path)
    assert "table p0001_t05: not a recognised component; drawn as garis + teks (static, not data-driven)" in result.warnings
    texts = [e.get("isi") for e in spec._recipe_elements(result.recipe)]
    assert "Kategori" in texts and "K1" in texts


def test_the_v2_recipe_validates_and_renders_with_its_sample(tmp_path):
    result = _build(tmp_path)
    recipe, data = tmp_path / "resep.json", tmp_path / "data.json"
    recipe.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    data.write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    assert validate(recipe).stdout == "VALID\n"
    assert render(recipe, data, tmp_path / "out.pdf") == 0


def test_without_jenis_no_tabel_daftar_and_version_1(tmp_path):
    result = _build(tmp_path, jenis=None)
    assert result.recipe["versi"] == 1 and "jenis" not in result.recipe
    assert set(result.sample) == {"content"}
    assert not any(e["tipe"] == "tabel_daftar" for e in spec._recipe_elements(result.recipe))


def test_every_column_must_map_to_one_source():
    assert daftar.match(["Huruf", "Angka"], [["A", "B"], ["4.00", "3.00"]], VOCAB) == (
        "skala_nilai", ["{nhuruf}", "{nangka}"])
    assert daftar.match(["Huruf", "Catatan"], [["A"], ["x"]], VOCAB) is None       # one unknown column
    assert daftar.match(["IPK", "Predikat"], [["3.51 - 4.00"], ["Pujian"]], VOCAB) == (
        "predikat_kelulusan", ["{ipbawah} - {ipatas}", "{namapredikat}"])


def test_a_range_column_needs_ranges_and_keeps_the_sources_separator():
    assert daftar.match(["Huruf", "Rentang"], [["A"], ["85 s.d. 100"]], VOCAB) == (
        "skala_nilai", ["{nhuruf}", "{batasbawah} s.d. {batasatas}"])
    assert daftar.match(["Huruf", "Rentang"], [["A"], ["delapan puluh"]], VOCAB) is None
    # "Nilai Angka" over plain numbers is the grade point, not a range
    assert daftar.match(["Huruf", "Nilai Angka"], [["A"], ["4.00"]], VOCAB) == (
        "skala_nilai", ["{nhuruf}", "{nangka}"])


def test_side_by_side_halves_of_one_source_merge_up_to_three():
    def half(x, n):
        element = {"tipe": "tabel_daftar", "id": f"d{x}", "y": 10.0, "x": x, "h_baris": 4.0, "h_header": 5.0,
                   "kolom": [{"isi": "{nhuruf}", "w": 10.0, "header": ["Huruf"]}]}
        return element, "skala_nilai", [{"nhuruf": str(i)} for i in range(n)], {x}
    merged = daftar.merge([half(0.0, 3), half(12.0, 3), half(24.0, 2), half(36.0, 1)])
    assert [(m[0]["x"], m[0].get("bagi"), m[0].get("jarak_bagi"), len(m[2])) for m in merged] == [
        (0.0, 3, 2.0, 8), (36.0, None, None, 1)]
    assert merged[0][0]["_tinggi"] == 5.0 + 3 * 4.0
    other = half(12.0, 3)
    other[0]["kolom"] = [{"isi": "{nangka}", "w": 10.0}]
    assert len(daftar.merge([half(0.0, 3), other])) == 2
