"""F4b amendment §14.2 items 4-5: `versi.fitur_v2` is the twin of SIAKAD's
`PdfSpecValidator::fiturV2()` -- the same paths for the same recipes (checked
against the PHP one when the SIAKAD harness is there), and "versi": 2 only
when the recipe uses a v2 feature."""

import json
import shutil
import subprocess

import pytest

from dockit.codegen.spec import versi
from tests.spec_helpers import PDFSPEC_ROOT

TEKS = {"tipe": "teks", "x": 10, "y": 10, "isi": "Contoh"}
NOMOR = {"tipe": "teks", "x": 1, "y": 1, "isi": "{halaman}"}
KETERANGAN = {"tipe": "tabel_keterangan", "x": 110, "kolom": [20, 60],
              "header": [["Hal {halaman}", "Page"], ["Sebutan", "dari {jumlah_halaman}"]],
              "grup": [{"baris": [["A"]], "sebutan": "Biasa", "sebutan_en": "Plain"},
                       {"baris": [["B"], ["{halaman|angka:0}"]], "sebutan": "Hal {halaman}", "sebutan_en": "Page {halaman}"}]}


GANDA = {"tipe": "teks_ganda", "x": 10, "potongan": [{"isi": "Nama"}, {"isi": " : x"}]}
GANDA_NL = {"tipe": "teks_ganda", "x": 10, "potongan": [{"isi": "Nama"}, {"isi": "baris\nkedua"}]}


def _grup(element: dict) -> dict:
    return {"tipe": "grup", "elemen": [element]}


MK1 = {"komponen": "tabel_mk@1"}
CASES = {
    "v1": {"versi": 1, "halaman": {"pertama": [TEKS], "lanjutan": []}, "tabel_mk": MK1},
    "mk2": {"halaman": {"pertama": [TEKS]}, "tabel_mk": {"komponen": "tabel_mk@2"}},
    "nomor": {"halaman": {"pertama": [TEKS], "lanjutan": [
        {"tipe": "grup", "elemen": [{"tipe": "teks", "x": 1, "y": 1, "isi": "Hal {halaman|angka:0}"}]},
        {"tipe": "teks_ganda", "x": 1, "potongan": [{"isi": "dari "}, {"isi": "{jumlah_halaman}"}]}]}},
    "nomor_di_penutup": {"halaman": {"pertama": [TEKS]}, "penutup": {"elemen": [
        {"tipe": "teks", "x": 1, "y": 0, "isi": "{halaman}"}]}},
    "tambahan": {"halaman": {"pertama": [TEKS], "tambahan": [{"elemen": [
        {"tipe": "tabel_daftar", "sumber": "skala_nilai", "garis": {"baris": "per_mk"}}]}]}},
    "gaya": {"halaman": {"pertama": [{"tipe": "biodata", "gaya_label": "B", "baris": [
        {"y": 1, "label": "Nama", "isi": "x", "warna_isi": "#cc0000"}]}]},
             "penutup": {"elemen": [{"tipe": "rekap", "align_isi": "L", "baris": [{"tinggi": 5, "label": "IPK", "isi": "3",
                                                                                   "warna_isi": "#000000"}]}]}},
    # F4c: the colour fields codegen writes from per-word colours -- biodata.warna_label,
    # rekap.warna_isi on the element and on a row
    "warna_f4c": {"halaman": {"pertama": [{"tipe": "biodata", "warna_label": "#0000cc", "baris": [
        {"y": 1, "label": "Nama", "isi": "x"}]}]},
                  "penutup": {"elemen": [{"tipe": "rekap", "warna_isi": "#cc0000", "baris": [
                      {"tinggi": 5, "label": "IPK", "isi": "3", "warna_isi": "#000000"}]}]}},
    # G-D5: a biodata row's EN label offset (G-S3 item 7)
    "label_en": {"halaman": {"pertama": [{"tipe": "biodata", "baris": [
        {"y": 1, "label": "Nama", "label_en": "Name", "isi": "x", "en_offset_label": 3.2}]}]}},
    "daftar": {"halaman": {"pertama": [TEKS]}, "penutup": {"elemen": [
        {"tipe": "tabel_daftar", "sumber": "skala_nilai", "garis": True}]}},
    # task 29b-S: a page number in tabel_keterangan text is the recipe's only v2 feature
    "keterangan": {"halaman": {"pertama": [TEKS, KETERANGAN], "lanjutan": [{"tipe": "grup", "elemen": [KETERANGAN]}]},
                   "penutup": {"elemen": [KETERANGAN]}},
    # PHP isset(): a present-but-null halaman.tambahan / halaman.awal is not a v2 feature
    "tambahan_none": {"halaman": {"pertama": [TEKS], "tambahan": None, "awal": None}},
    "awal": {"halaman": {"pertama": [TEKS], "awal": [{"elemen": [{"tipe": "teks", "x": 1, "y": 1, "isi": "Hal {halaman}"}]}],
                         "tambahan": [{"elemen": [TEKS]}]}},
    # task 29: halaman.awal page numbers are found inside a grup too
    "awal_grup": {"halaman": {"pertama": [TEKS], "awal": [{"elemen": [
        {"tipe": "grup", "elemen": [{"tipe": "teks", "x": 1, "y": 1, "isi": "Hal {halaman}"}]}]}],
        "tambahan": [{"elemen": [TEKS]}]}},
    # fiturV2 does not descend past MAKS_GRUP (3) nested grup, the validator's own limit
    "grup_dalam": {"halaman": {"pertama": [_grup(_grup(_grup(NOMOR))), _grup(_grup(_grup(_grup(NOMOR))))]}},
    # FW-S I-1 (SIAKAD 8b4ebdea6a): a teks_ganda with no "\n" in any piece is v2, everywhere the walk goes
    # F5g W1: kotak.isi_warna/tepi, garis.tebal (a field present with any value counts, as PHP array_key_exists)
    "grafis_f5g": {"halaman": {"pertama": [{"tipe": "kotak", "isi_warna": "#fbe4d5", "tepi": False},
                                           {"tipe": "garis", "tebal": 1.06}, {"tipe": "kotak", "tepi": True}],
                               "lanjutan": [_grup({"tipe": "garis", "tebal": None})]},
                   "penutup": {"elemen": [{"tipe": "kotak"}, {"tipe": "garis"}]}},
    # F5g W2: every gambar, wherever it is
    "gambar_f5g": {"halaman": {"pertama": [{"tipe": "gambar", "sumber": "logo_institusi"}],
                               "tambahan": [{"elemen": [_grup({"tipe": "gambar", "sumber": "foto_mahasiswa"})]}]},
                   "penutup": {"elemen": [{"tipe": "gambar", "sumber": "ttd:dekan"}]}},
    # F5g W3: teks.spasi_huruf, teks_multi.inden_gantung, teks_multi.align only when "J"; a page
    # number in such a teks still counts after its field
    "teks_f5g": {"halaman": {"pertama": [{"tipe": "teks", "spasi_huruf": 1.5, "isi": "Hal {halaman}"},
                                         {"tipe": "teks_multi", "align": "J", "inden_gantung": 4, "isi": "x"},
                                         {"tipe": "teks_multi", "align": "R", "isi": "y"}]}},
    "ganda": {"halaman": {"pertama": [GANDA, GANDA_NL, _grup(GANDA), {**GANDA, "potongan": [{"isi": 3}, {}]}],
                          "awal": [{"elemen": [GANDA]}], "tambahan": [{"elemen": [GANDA]}]},
              "penutup": {"elemen": [GANDA, _grup(GANDA), GANDA_NL]}},
}
EXPECTED = {
    "v1": [],
    "mk2": ["tabel_mk"],
    "nomor": ["halaman.lanjutan[0].elemen[0].isi", "halaman.lanjutan[1]", "halaman.lanjutan[1].potongan[1].isi"],
    "nomor_di_penutup": [],
    "tambahan": ["halaman.tambahan", "halaman.tambahan[0].elemen[0]", "halaman.tambahan[0].elemen[0].garis"],
    "gaya": ["halaman.pertama[0].gaya_label", "halaman.pertama[0].baris[0].warna_isi",
             "penutup.elemen[0].align_isi", "penutup.elemen[0].baris[0].warna_isi"],
    "warna_f4c": ["halaman.pertama[0].warna_label", "penutup.elemen[0].warna_isi",
                  "penutup.elemen[0].baris[0].warna_isi"],
    "label_en": ["halaman.pertama[0].baris[0].en_offset_label"],
    "daftar": ["penutup.elemen[0]"],
    "keterangan": [f"{p}{sub}" for p in ("halaman.pertama[1]", "halaman.lanjutan[0].elemen[0]")
                   for sub in (".header[0][0]", ".header[1][1]", ".grup[1].sebutan", ".grup[1].sebutan_en",
                               ".grup[1].baris[1][0]")],
    "tambahan_none": [],
    "awal": ["halaman.awal", "halaman.tambahan", "halaman.awal[0].elemen[0].isi"],
    "awal_grup": ["halaman.awal", "halaman.tambahan", "halaman.awal[0].elemen[0].elemen[0].isi"],
    "grup_dalam": ["halaman.pertama[0].elemen[0].elemen[0].elemen[0].isi"],
    "grafis_f5g": ["halaman.pertama[0].isi_warna", "halaman.pertama[0].tepi", "halaman.pertama[1].tebal",
                   "halaman.pertama[2].tepi", "halaman.lanjutan[0].elemen[0].tebal"],
    "gambar_f5g": ["halaman.tambahan", "halaman.pertama[0]", "halaman.tambahan[0].elemen[0].elemen[0]",
                   "penutup.elemen[0]"],
    "teks_f5g": ["halaman.pertama[0].spasi_huruf", "halaman.pertama[0].isi", "halaman.pertama[1].align",
                 "halaman.pertama[1].inden_gantung"],
    "ganda": ["halaman.awal", "halaman.tambahan", "halaman.awal[0].elemen[0]", "halaman.pertama[0]",
              "halaman.pertama[2].elemen[0]", "halaman.pertama[3]", "halaman.tambahan[0].elemen[0]",
              "penutup.elemen[0]", "penutup.elemen[1].elemen[0]"],
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_fitur_v2_names_every_v2_feature(name):
    assert versi.fitur_v2(CASES[name]) == EXPECTED[name]


def test_the_php_twin_gives_the_same_paths():
    validator = PDFSPEC_ROOT / "includes/customreport/pdfspec/PdfSpecValidator.php"
    if shutil.which("php") is None or not validator.is_file():
        pytest.skip(f"php or {validator} not available (set PDFSPEC_ROOT)")
    code = ("require $argv[1] . '/PdfSpecFormat.php'; require $argv[1] . '/PdfSpecValidator.php';"
            "$out = []; foreach (json_decode(stream_get_contents(STDIN), true) as $k => $r)"
            " $out[$k] = PdfSpecValidator::fiturV2($r); echo json_encode($out);")
    result = subprocess.run(["php", "-r", code, str(validator.parent)], input=json.dumps(CASES),
                            capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == {name: versi.fitur_v2(recipe) for name, recipe in CASES.items()}


def test_apply_writes_version_2_and_jenis_only_for_a_v2_feature():
    assert versi.apply(CASES["v1"], "transkrip") is CASES["v1"]
    upgraded = versi.apply({"versi": 1, **CASES["mk2"]}, "transkrip")
    assert (upgraded["versi"], upgraded["jenis"]) == (2, "transkrip")
    assert list(upgraded)[:2] == ["versi", "jenis"]
    assert "jenis" not in versi.apply({"versi": 1, **CASES["mk2"]}, None)
