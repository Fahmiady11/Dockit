"""F4b fix-wave G, dockit D1/D2 (G0 diagnosis items 1 and 2): real course rows
are never printed as static text.

D1 (TP-3): a two-block lattice table whose left block runs on beside the right
block's merged footer cells -- body rows are judged per block.
D2 (TP-4): a continuation page whose table sits lower than ingest's page-top
ratio (the title and biodata repeated above it) -- chained in codegen when the
header, the column edges and the numbering say so. Synthetic fixtures only."""

import json

from dockit.codegen import spec
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures as F
from tests.spec_helpers import validate


def _build(tmp_path, maker, **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis="transkrip")


def _elements(tree):
    for element in tree or []:
        yield element
        yield from _elements(element.get("elemen"))


def _texts(elements) -> str:
    out = []
    for element in elements:
        out.append(str(element.get("isi", "")))
        out += [str(p.get("isi", "")) for p in element.get("potongan") or []]
    return " ".join(out)


def _static(result) -> list[dict]:
    recipe = result.recipe
    parts = [recipe["halaman"]["pertama"], recipe["halaman"]["lanjutan"],
             (recipe.get("penutup") or {}).get("elemen")]
    return [e for part in parts for e in _elements(part)]


def _valid(tmp_path, result):
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    checked = validate(path)
    assert checked.stdout == "VALID\n", checked.stdout


# ---------- D1: body rows per block ----------

def test_d1_left_block_courses_beside_right_footer_stay_courses(tmp_path):
    n = 5
    result = _build(tmp_path, F.make_two_block_uneven_footer_pdf, n=n)
    rows = result.sample["content"]
    assert len(rows) == 2 * n + 2
    codes = {row["kode"] for row in rows}
    assert {f"MK{100 + i}" for i in range(2 * n + 2)} == codes
    penutup = list(_elements((result.recipe.get("penutup") or {}).get("elemen")))
    footer_text = _texts(e for e in penutup if str(e.get("id", "")).startswith("footer_"))
    # the left block's last two courses are data, never penutup text
    for i in (n, n + 1):
        assert f"MK{100 + i}" not in footer_text
    assert "MK1" not in _texts(_static(result))
    # the right block's merged cells and the full-width note stay in the penutup
    assert "Jumlah SKS" in footer_text and "IPK" in footer_text
    assert "Keterangan" in footer_text
    _valid(tmp_path, result)


def test_d1_unmerged_total_row_of_one_block_is_no_course(tmp_path):
    """Review I-1: a block's own total row drawn in unmerged cells (no code)
    beside the other block's merged cells stays footer."""
    n = 5
    result = _build(tmp_path, F.make_two_block_uneven_footer_pdf, n=n, left_total=True)
    rows = result.sample["content"]
    assert len(rows) == 2 * n + 1
    assert all(row["kode"] for row in rows)
    assert not any("Jumlah" in json.dumps(row) for row in rows)


def test_d1_clamped_jarak_warning_names_its_cause(tmp_path):
    result = _build(tmp_path, F.make_two_block_uneven_footer_pdf, n=5)
    clamped = [w for w in result.warnings if w.startswith("penutup: jarak") and "clamped" in w]
    assert clamped and all("blok" in w for w in clamped)


def test_d1_one_block_table_footer_unchanged(tmp_path):
    """A one-block table closed by merged rows keeps them as footer."""
    result = _build(tmp_path, F.make_label_value_gap_pdf)
    assert len(result.sample["content"]) == 8
    penutup = list(_elements((result.recipe.get("penutup") or {}).get("elemen")))
    assert "Jumlah SKS" in _texts(penutup)


# ---------- D2: chains through a repeated page head ----------

def test_d2_repeated_header_continuation_is_one_chain(tmp_path):
    result = _build(tmp_path, F.make_repeated_header_continuation_pdf)
    rows = result.sample["content"]
    assert len(rows) == 42
    assert [row["no"] for row in rows] == [str(i) for i in range(1, 43)]
    assert not any("not a recognised component" in w for w in result.warnings)
    assert "MK1" not in _texts(_static(result))
    tm = result.recipe["tabel_mk"]
    # the continuation page keeps its own header, drawn under the repeated page head
    assert tm["y_lanjutan"] > 0.15 * 297
    assert result.stats["urutan_halaman"] == [1, 2]
    _valid(tmp_path, result)


def test_d2_restarted_numbering_is_not_chained(tmp_path):
    result = _build(tmp_path, F.make_repeated_header_continuation_pdf, restart=True)
    assert len(result.sample["content"]) == 36


def test_d2_closed_first_page_is_not_chained(tmp_path):
    result = _build(tmp_path, F.make_repeated_header_continuation_pdf, footer=True)
    assert len(result.sample["content"]) == 36


def test_d2_code_table_with_new_codes_is_one_chain(tmp_path):
    """No numbering column: page 2's codes are none of page 1's -> one chain."""
    result = _build(tmp_path, F.make_code_table_two_pages_pdf)
    assert len(result.sample["content"]) == 28
    assert any("menyambung" in w for w in result.warnings)


def test_d2_code_table_copy_is_not_chained(tmp_path):
    result = _build(tmp_path, F.make_code_table_two_pages_pdf, copy=True)
    assert len(result.sample["content"]) == 22
    assert not any("menyambung" in w for w in result.warnings)


def test_d2_page_closed_by_signature_is_not_chained(tmp_path):
    """Review I-2: page 1 closed by its own ttd is a document of its own; its
    signature is kept, never dropped as text under a non-final table page."""
    result = _build(tmp_path, F.make_code_table_two_pages_pdf, ttd_first=True)
    assert len(result.sample["content"]) == 22
    assert not any("menyambung" in w for w in result.warnings)
    assert not any("non-final" in w and "dropped" in w for w in result.warnings)
    assert "Ketua Program Studi" in json.dumps(result.recipe, ensure_ascii=False)
