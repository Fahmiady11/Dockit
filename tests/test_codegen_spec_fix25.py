"""Task 25 review fix round 1: a spilled penutup part holding a tabel_daftar
(which may not sit in a grup) is stacked under the table-page part in source
order, and fails with PENUTUP_TIDAK_LENGKAP when the whole cannot fit a page
-- never drawn inverted or past the page (spec §14.5 B4)."""

import pytest

from dockit.codegen.spec import penutup
from dockit.errors import DockitError


def _teks(ident, y, isi):
    return {"tipe": "teks", "id": ident, "x": 12.0, "y": y, "w": 80.0, "h": 4.0, "isi": isi}


def _daftar(y, tinggi):
    return {"tipe": "tabel_daftar", "id": "daftar", "x": 12.0, "y": y, "h_header": 5.0,
            "h_baris": 5.0, "_tinggi": tinggi}


def _abs(block):
    """Each element's absolute y: top-level elements are relative to the
    penutup's start (y) or chain under the one before (alir)."""
    return [e.get("y") for e in block["elemen"]]


def test_a_spilled_tabel_daftar_stays_under_the_table_page_part_in_source_order():
    warnings: list[str] = []
    block = penutup.compose([_teks("catatan", 255.0, "Catatan")], 250.0, warnings=warnings,
                            spill=[_daftar(20.0, 30.0), _teks("ketua", 60.0, "Ketua")],
                            y_lanjutan=25.0, y_maxpage=289.0)
    assert [e["id"] for e in block["elemen"]] == ["catatan", "daftar", "ketua"]
    ys = _abs(block)
    assert ys == sorted(ys) and ys[0] == 0.0
    assert block["jarak"] == 5.0
    daftar = block["elemen"][1]
    assert daftar["y"] >= 4.0                      # under Catatan's bottom (0 + 4mm), not over it
    assert block["elemen"][2]["y"] - daftar["y"] == 40.0   # the spill keeps its own spacing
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


def test_a_stacked_penutup_taller_than_a_page_is_penutup_tidak_lengkap():
    upper = [_teks("a", 40.0, "Atas"), _teks("b", 240.0, "Bawah")]
    with pytest.raises(DockitError) as err:
        penutup.compose(upper, 35.0, warnings=[], spill=[_daftar(20.0, 60.0)],
                        y_lanjutan=25.0, y_maxpage=289.0)
    assert err.value.code == "PENUTUP_TIDAK_LENGKAP"
    assert "tidak ada yang dibuang" in str(err.value)


def test_the_default_page_limit_is_one_named_constant():
    assert penutup.Y_MAXPAGE_DEFAULT_MM == 322.0
