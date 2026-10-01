"""F5f task 2 (spec 2026-10-02): B5 for a second document, and F5d backlog
items 2-4 of `--target spec`.

1. A second course table on a `halaman.tambahan` page under page 1's head
   repeated (a second document whose head B4 matched within HEAD_REPEAT_MM,
   or `_new_document`'s NEW_DOCUMENT_MM) fails with DOKUMEN_GANDA -- drawn
   as primitives it froze another student's grades into every printout. A
   course table on a tambahan page under any other heading keeps spec B5's
   warning.
2. `mk2.footer_overflow` mirrors PdfSpecValidator's F5f footer rule: one
   course row of max(h_baris_min ?? 0, h_baris + h_pad) plus the footer's
   Σ tinggi fits the body space of the first and the continuation page.
3. `tabel.block_footer` gives no footer when the last page does not hold
   every block (a B3 merged table).
4. `mk2._widen_prose` stops short of the last block's footer text in the
   neighbour column.

Synthetic fixtures only."""

import pytest

from dockit.codegen import spec
from dockit.codegen.spec import mk2, units
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import spec_fixtures as F
from tests.test_codegen_spec_dokumen_ganda import make_two_documents_pdf
from tests.test_codegen_spec_f5d import _footer_mk, _two_columns

PT = units.PT_PER_MM
HINT = ("PDF memuat lebih dari satu dokumen (mis. transkrip beberapa mahasiswa, atau salinan "
        "dokumen yang sama); unggah contoh satu dokumen satu mahasiswa saja")


def _build(tmp_path, maker, **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis="transkrip")


# ---------- 1. B5: a second document on a halaman.tambahan page ----------

@pytest.mark.parametrize("shift", [0.0, 0.5])
def test_a_second_document_with_the_head_at_the_same_y_fails_with_dokumen_ganda(tmp_path, shift):
    """Document B's head within B4's 1mm: page 3 is a halaman.tambahan (B4),
    and its course table is another student's -- never static primitives."""
    with pytest.raises(DockitError) as err:
        _build(tmp_path, make_two_documents_pdf, shift=shift)
    assert err.value.code == "DOKUMEN_GANDA"
    assert str(err.value).startswith("halaman 3: tabel MK kedua (halaman 3) di bawah kepala yang sama "
                                     "dengan halaman 1")
    assert err.value.hint == HINT


def test_a_course_table_on_a_tambahan_page_under_another_heading_keeps_the_b5_warning(tmp_path):
    result = _build(tmp_path, F.make_course_table_on_extra_page_pdf)
    assert result.recipe["tabel_mk"]
    assert any(w.startswith("tabel_di_halaman_tambahan") and "halaman 3" in w for w in result.warnings)


# ---------- 2. footer_overflow mirrors PdfSpecValidator (F5f) ----------

def _validator_mk2(tinggi, **change):
    """test_validator.php's `mk2()` element (h_baris 3.6 + h_pad 1 = 4.6mm;
    body space pertama 300 - 60 - 8 = 232, lanjutan 310 - 20 - 8 = 282) with
    `footerTinggi(tinggi)`."""
    element = {"komponen": "tabel_mk@2", "y_pertama": 60, "y_lanjutan": 20,
               "batas_y": {"pertama": 300, "lanjutan": 310},
               "blok": [{"x": 10, "kolom": [20, 60, 12, 12]}],
               "h_baris": 3.6, "h_pad": 1, "h_header": 8,
               "footer": {"baris": [{"tinggi": t, "sel": [{"isi": "Jumlah SKS", "dari": 0, "sampai": 3}]}
                                    for t in tinggi]}}
    element.update(change)
    return element


@pytest.mark.parametrize("tinggi, change, rejected", [
    ([60, 60, 60, 60, 60], {}, "pertama"),
    ([58, 58, 58, 58], {}, "pertama"),                      # fills the body space: no room for a row
    ([57, 57, 57, 56.4], {}, None),                         # 227.4 + 4.6 = 232 exactly
    ([57, 57, 57, 56.4], {"h_baris_min": 4.7}, "pertama"),  # h_baris_min above h_baris + h_pad decides
    ([57, 57, 57, 56.4], {"h_baris_min": 4.5}, None),       # below it loosens nothing (4.6)
    ([3.5, 3.5], {}, None),                                 # a real TA footer
    ([40, 40], {"batas_y": {"pertama": 300, "lanjutan": 100}}, "lanjutan"),
    ([40, 35.4], {"header_lanjutan": False, "batas_y": {"pertama": 300, "lanjutan": 100}}, None),
    ([40, 40], {"header_lanjutan": False, "batas_y": {"pertama": 300, "lanjutan": 100}}, "lanjutan"),
])
def test_footer_overflow_matches_the_validators_f5f_cases(tinggi, change, rejected):
    """The cases of test_validator.php (F5f), case for case."""
    overflow = mk2.footer_overflow(_validator_mk2(tinggi, **change))
    if rejected is None:
        assert overflow is None
    else:
        assert overflow is not None and f"ruang isi halaman {rejected}" in overflow


def test_footer_overflow_names_the_course_row_it_reserved():
    overflow = mk2.footer_overflow(_validator_mk2([58, 58, 58, 58]))
    assert overflow == ("232 mm + satu baris MK 4.6 mm (max(h_baris_min, h_baris + h_pad)) > ruang isi "
                        "halaman pertama 232 mm")


# ---------- 3. block_footer: a B3 merged table's last page without every block ----------

def test_no_block_footer_when_the_last_page_lacks_a_block():
    rows = [[(100.0, 140.0, "Jumlah"), (140.0, 180.0, "24")]]
    tabel, mk = _footer_mk(rows)
    page = mk.facts.pages[0][0]
    mk.facts.pages = [[page, page], [page, page]]
    footer, taken = tabel.block_footer(mk, [])
    assert footer is not None and len(taken) == 2
    tabel, mk = _footer_mk(rows)
    mk.facts.pages = [[page, page], [page]]                 # B3: the last page holds one block of two
    assert tabel.block_footer(mk, []) == (None, [])


# ---------- 4. _widen_prose: the footer's text in the neighbour column ----------

def test_footer_starts_are_the_cells_text_left_by_column():
    tabel, mk = _footer_mk([[(100.0, 140.0, "Jumlah"), (140.0, 160.0, "24"), (160.0, 180.0, "")]])
    mk.footer_cells[-1]["line_records"] = []                # an empty cell has no text to keep clear
    footer, taken = tabel.block_footer(mk, [])
    assert tabel.footer_starts(footer, taken) == [(0, 102.0), (2, 142.0)]
    assert tabel.footer_starts(None, []) == []


def test_the_widened_edge_stops_short_of_the_footer_text():
    """The body's grade text starts at 87.2mm, the footer's value under it
    at 86.0mm: the edge goes to 85.0 (86.0 - CMARGIN), not 86.2."""
    facts = _two_columns()
    facts.footer_starts = [(0, 40.0 * PT), (1, 86.0 * PT)]
    blok = [{"x": 35.6, "kolom": [45.3, 14.6]}]
    out = mk2._widen_prose(facts, blok, ["L", "C"])
    assert blok == [{"x": 35.6, "kolom": [49.4, 10.5]}]
    assert out.pages[0][0].cols[0][1] == pytest.approx(85.0 * PT)


def test_a_footer_text_left_of_the_column_edge_keeps_the_column():
    facts = _two_columns()
    facts.footer_starts = [(1, 81.5 * PT)]                  # 81.5 - CMARGIN <= 80.9: no room
    blok = [{"x": 35.6, "kolom": [45.3, 14.6]}]
    assert mk2._widen_prose(facts, blok, ["L", "C"]) is facts
    assert blok == [{"x": 35.6, "kolom": [45.3, 14.6]}]
