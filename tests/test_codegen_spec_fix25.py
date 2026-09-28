"""Task 25 review fix round 1, amended by G-D6 (G0 item 3a): a spilled penutup
part holding a tabel_daftar is a `grup` like any other spill (SIAKAD allows
tabel_daftar in a grup of penutup.elemen since 9062e922f2) -- the table-page
part stays `bagian_atas` -- and a spilled part taller than a fresh page is
PENUTUP_TIDAK_LENGKAP; never drawn inverted or past the page (spec §14.5 B4)."""

import pytest

from dockit.codegen.spec import penutup
from dockit.errors import DockitError


def _teks(ident, y, isi):
    return {"tipe": "teks", "id": ident, "x": 12.0, "y": y, "w": 80.0, "h": 4.0, "isi": isi}


def _daftar(y, tinggi):
    return {"tipe": "tabel_daftar", "id": "daftar", "x": 12.0, "y": y, "h_header": 5.0,
            "h_baris": 5.0, "_tinggi": tinggi}


def test_a_spilled_tabel_daftar_is_a_grup_under_the_table_page_part():
    warnings: list[str] = []
    block = penutup.compose([_teks("catatan", 255.0, "Catatan")], 250.0, warnings=warnings,
                            spill=[_daftar(20.0, 30.0), _teks("ketua", 60.0, "Ketua")],
                            y_lanjutan=25.0, y_maxpage=289.0)
    assert [e["id"] for e in block["elemen"]] == ["catatan", "penutup_lanjut"]
    assert block["bagian_atas"] == 1 and block["jarak"] == 5.0
    grup = block["elemen"][1]
    assert [e["id"] for e in grup["elemen"]] == ["daftar", "ketua"]
    assert [e["y"] for e in grup["elemen"]] == [0.0, 40.0]   # the spill keeps its own spacing
    assert not any("clamped" in w for w in warnings)


def test_a_spilled_tabel_daftar_alone_starts_on_a_new_page():
    warnings: list[str] = []
    block = penutup.compose([], 250.0, warnings=warnings,
                            spill=[_daftar(20.0, 30.0), _teks("ketua", 60.0, "Ketua")],
                            y_lanjutan=25.0, y_maxpage=289.0)
    assert [e["id"] for e in block["elemen"]] == ["daftar", "ketua"]
    height = 60.0 + 4.0 - 20.0
    assert block["jarak"] + height > 289.0 - 250.0     # does not fit under the table: new page
    assert [e["y"] for e in block["elemen"]] == [0.0, 40.0]
    assert not any("clamped" in w for w in warnings)


def test_a_spilled_part_taller_than_a_page_is_penutup_tidak_lengkap():
    upper = [_teks("a", 40.0, "Atas"), _teks("b", 240.0, "Bawah")]
    with pytest.raises(DockitError) as err:
        penutup.compose(upper, 35.0, warnings=[], spill=[_daftar(20.0, 270.0)],
                        y_lanjutan=25.0, y_maxpage=289.0)
    assert err.value.code == "PENUTUP_TIDAK_LENGKAP"
    assert "tidak ada yang dibuang" in str(err.value)


def test_the_default_page_limit_is_one_named_constant():
    assert penutup.Y_MAXPAGE_DEFAULT_MM == 322.0
