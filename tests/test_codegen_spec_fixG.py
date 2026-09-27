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
