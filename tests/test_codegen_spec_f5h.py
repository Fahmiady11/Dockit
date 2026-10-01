"""F5h (spec 2026-10-02): KHS and KRS as recipe kinds.

W2. The khs vocabulary reads SIAKAD's own KHS headings (HM / NM / KN / Ket:
    huruf, angka, bobot, keterangan) and its grade-scale legend: a KHS with
    a scale under the course table is one `tabel_mk` plus a `tabel_daftar`
    (`skala_nilai`, the source SIAKAD's validator allows for khs), never a
    second course table. An advisor's signature (Dosen Wali / Pembimbing
    Akademik) is the asset key `ttd:dosenwali`.
W3. The krs vocabulary reads SIAKAD's own KRS headings (Kelas, Dosen
    Pembina): a KRS is one `tabel_mk` whose class and lecturer columns are
    roles, with no daftar.

Synthetic fixtures only (`tests.f5h_fixtures`)."""

import json

import pytest

from dockit.codegen import spec
from dockit.codegen.spec import gambar, kosakata
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import f5h_fixtures as H
from tests.spec_helpers import render, validate


def _build(tmp_path, maker, jenis):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf"), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis=jenis)


def _valid_and_renders(tmp_path, result):
    (tmp_path / "resep.json").write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data.json").write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    checked = validate(tmp_path / "resep.json")
    assert checked.stdout == "VALID\n", checked.stdout + checked.stderr
    assert render(tmp_path / "resep.json", tmp_path / "data.json", tmp_path / "out.pdf") == 0


# ---------- W2. KHS ----------

@pytest.mark.parametrize("lines, role", [
    (["HM"], "huruf"), (["NM"], "angka"), (["KN"], "bobot"), (["Ket"], "keterangan"), (["Keterangan"], "keterangan"),
    (["Nilai SKS"], "bobot"), (["Nama Mata Kuliah"], "nama"), (["Kode"], "kode"), (["No."], "nomor"),
])
def test_the_khs_vocabulary_reads_siakads_own_khs_headings(lines, role):
    assert kosakata.load("khs").role_of(lines) == role


def test_the_transkrip_vocabulary_is_unchanged():
    transkrip = kosakata.load("transkrip")
    assert transkrip.role_of(["NM"]) == "bobot" and transkrip.role_of(["Ket"]) is None
    assert set(transkrip.daftar) == {"skala_nilai", "predikat_kelulusan"}


def test_khs_has_the_grade_scale_as_its_only_daftar_source():
    khs, transkrip = kosakata.load("khs"), kosakata.load("transkrip")
    assert set(khs.daftar) == {"skala_nilai"}
    assert khs.daftar["skala_nilai"] == transkrip.daftar["skala_nilai"]
    assert khs.is_legend(["Rentang"]) and not khs.is_legend(["Kode"])


def test_a_khs_is_one_course_table_and_a_grade_scale_legend(tmp_path):
    result = _build(tmp_path, H.make_khs_pdf, "khs")
    recipe = result.recipe
    assert (recipe["versi"], recipe["jenis"]) == (2, "khs")
    assert recipe["tabel_mk"]["isi"] == ["no", "kode", "nama_mata_kuliah", "sks", "hm", "nm", "kn", "ket"]
    daftar = [e for e in spec._recipe_elements(recipe) if e["tipe"] == "tabel_daftar"]
    assert [e["sumber"] for e in daftar] == ["skala_nilai"]
    assert [k["isi"] for k in daftar[0]["kolom"]] == ["{nhuruf}", "{nangka}", "{batasbawah} - {batasatas}"]
    assert [r["nhuruf"] for r in result.sample["skala_nilai"]] == ["A", "B", "C"]
    assert "tabel_daftar skala_nilai recognised from table p0001_t02 (3 baris contoh)" in result.warnings


def test_without_the_khs_daftar_the_legend_would_be_a_second_course_table(tmp_path, monkeypatch):
    """Why khs needs the scale: without it the legend reads as a second course
    table and codegen refuses the KHS (DOKUMEN_GANDA guard)."""
    real = kosakata.load

    def no_daftar(jenis):
        vocab = real(jenis)
        return vocab if vocab is None else kosakata.Kosakata(vocab.jenis, vocab.kolom_mk, vocab.pola_isi, {})
    monkeypatch.setattr(kosakata, "load", no_daftar)
    with pytest.raises(Exception, match="tabel MK kedua"):
        _build(tmp_path, H.make_khs_pdf, "khs")


def test_the_khs_recipe_validates_and_renders_with_its_sample(tmp_path):
    _valid_and_renders(tmp_path, _build(tmp_path, H.make_khs_pdf, "khs"))


@pytest.mark.parametrize("jabatan, jenis, key", [
    ("Dosen Wali", "khs", "dosenwali"), ("Pembimbing Akademik", "khs", "dosenwali"),
    ("Dosen Pembimbing Akademik", "krs", "dosenwali"), ("Dosen PA", "khs", "dosenwali"),
    ("Ketua Program Studi", "khs", "kaprodi"), ("Dosen Wali / Ketua Program Studi", "khs", None),
    # every other kind keeps the F5g reading: no advisor key
    ("Pembimbing Akademik", "transkrip", None), ("Dosen Wali", "ijazah", None),
    ("Pembimbing Akademik", None, None), ("Ketua Program Studi", "transkrip", "kaprodi"),
    ("Dosen Wali / Ketua Program Studi", "transkrip", "kaprodi"),
])
def test_the_academic_advisor_is_ttd_dosenwali_for_khs_and_krs_only(jabatan, jenis, key):
    assert gambar.jabatan_key(jabatan, jenis) == key


def test_a_khs_advisor_signature_image_is_a_ttd_dosenwali_slot(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(H.make_khs_pdf(tmp_path / "t.pdf", advisor_signature=True), tmp_path / "dp")
    result = spec.build(DocPack.open(tmp_path / "dp"), jenis="khs")
    slots = [e for e in spec._recipe_elements(result.recipe) if e["tipe"] == "gambar"]
    assert [e["sumber"] for e in slots] == ["ttd:dosenwali"]
    _valid_and_renders(tmp_path, result)


# ---------- W3. KRS ----------

@pytest.mark.parametrize("lines, role", [
    (["Dosen Pembina"], "dosen"), (["Dosen Pengajar"], "dosen"), (["Kelas"], "kelas"), (["Kode MK"], "kode"),
    (["Mata Kuliah"], "nama"), (["Jadwal Kuliah"], "jadwal"), (["Ruang"], "ruang"),
])
def test_the_krs_vocabulary_reads_siakads_own_krs_headings(lines, role):
    assert kosakata.load("krs").role_of(lines) == role


def test_a_krs_is_one_course_table_with_class_and_lecturer_and_no_daftar(tmp_path):
    result = _build(tmp_path, H.make_krs_pdf, "krs")
    recipe = result.recipe
    assert (recipe["versi"], recipe["jenis"]) == (2, "krs")
    assert recipe["tabel_mk"]["isi"] == ["no", "kode_mk", "mata_kuliah", "sks", "kelas", "dosen_pembina"]
    assert not any(e["tipe"] == "tabel_daftar" for e in spec._recipe_elements(recipe))
    assert set(result.sample) == {"content"} and len(result.sample["content"]) == 4


def test_the_krs_recipe_validates_and_renders_with_its_sample(tmp_path):
    _valid_and_renders(tmp_path, _build(tmp_path, H.make_krs_pdf, "krs"))
