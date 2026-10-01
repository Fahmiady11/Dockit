import pytest

from dockit.codegen.spec import kosakata
from dockit.errors import DockitError


def test_no_jenis_means_no_vocabulary():
    assert kosakata.load(None) is None


def test_a_kind_without_a_file_has_no_vocabulary_yet():
    """F4b §3.1: a kind with no file keeps today's behaviour (KTM until F5);
    the amendment (§14.5 E) gave KHS, KRS, ijazah and kartu ujian theirs."""
    assert kosakata.load("ktm") is None


@pytest.mark.parametrize("bad", ["../transkrip", "Transkrip", "transkrip.json", "", "x" * 31, "a b"])
def test_a_malformed_code_is_bad_input_and_never_a_path(bad):
    with pytest.raises(DockitError) as err:
        kosakata.load(bad)
    assert err.value.code == "BAD_INPUT"


def test_transkrip_names_course_columns_in_indonesian_and_english():
    vocab = kosakata.load("transkrip")
    assert vocab.jenis == "transkrip"
    cases = {
        ("Kode MK",): "kode", ("Nama Mata Kuliah",): "nama", ("Course Title",): "nama",
        ("SKS",): "sks", ("Nilai", "Huruf"): "huruf", ("Nilai", "Angka"): "angka",
        ("Mutu",): "bobot", ("K x N",): "bobot", ("No.",): "nomor",
        ("N", "o"): "nomor",               # a word broken over two lines in a narrow column
        ("Mata Kuliah / Course",): "nama",  # bilingual in one line
        ("Jam Pembelajaran", "T"): None,
    }
    for lines, role in cases.items():
        assert vocab.role_of(list(lines)) == role, lines


def test_legend_words_come_from_the_daftar_sources():
    vocab = kosakata.load("transkrip")
    assert vocab.is_legend(["Huruf Mutu"]) and vocab.is_legend(["IPK"])
    assert not vocab.is_legend(["Kode MK"])
    assert set(vocab.daftar) == {"skala_nilai", "predikat_kelulusan"}
    assert vocab.daftar["skala_nilai"]["kunci"] == ["nhuruf", "nangka", "batasbawah", "batasatas",
                                                    "keterangan"]


def test_cell_patterns_with_and_without_a_vocabulary():
    for patterns in (kosakata.pola(kosakata.load("transkrip")), kosakata.pola(None)):
        assert patterns["kode"].search("MK101") and not patterns["kode"].search("Jumlah SKS")
        assert patterns["huruf"].search("B+") and not patterns["huruf"].search("4.00")
        assert patterns["angka"].search("3,75") and patterns["sks"].search("3")


def test_normalise_folds_case_accents_and_punctuation():
    assert kosakata.normalise("  Kode  M.K. ") == "kode m k"
    assert kosakata.normalise("Nilaí/Grade") == "nilai grade"


@pytest.mark.parametrize("code", ["ijazah", "krs", "kartuujian", "kartu_ujian"])
def test_the_amendment_kinds_have_a_vocabulary_without_daftar(code):
    """§14.5 E: no tabel_daftar source for them (F5h: khs has the grade scale,
    test_codegen_spec_f5h.py)."""
    vocab = kosakata.load(code)
    assert vocab is not None and vocab.jenis == code and vocab.daftar == {}


def test_ijazah_names_no_course_column_and_krs_names_its_schedule():
    assert kosakata.load("ijazah").kolom_mk == {}
    krs = kosakata.load("krs")
    assert krs.role_of(["Dosen Pengajar"]) == "dosen" and krs.role_of(["Ruang"]) == "ruang"
    assert krs.role_of(["Jadwal"]) == "jadwal" and krs.role_of(["Kelas"]) == "kelas"
    assert krs.pola_isi["jadwal"].search("Rabu 12:30 - 15:00")
    assert kosakata.load("kartuujian").role_of(["Paraf Dosen"]) == "dosen"
    assert kosakata.load("khs").role_of(["HM"]) == "huruf"
