"""Review fixes for Task 23 (tabel_mk@2 from source facts, B3): the runs
path keeps an equal-width centred column in place, B3's merge keeps the
facts of both blocks, B3's pairing is symmetric and bounded, and the
parent headings of an unruled header are split per parent. Synthetic
fixtures only (tests/spec_fixtures.py helpers)."""

import json

import pytest

from dockit.codegen import spec
from dockit.codegen.spec import tabel, tabel_runs, units
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import spec_fixtures as F
from tests.spec_helpers import validate

PT = units.PT_PER_MM
PAIR_WIDTHS = [8, 14, 40, 8, 10, 10]
B3_WARNING = "dibaca sebagai blok kanan (B3)"


def _build(tmp_path, maker, jenis="transkrip", **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis=jenis)


def _valid(tmp_path, result) -> None:
    tmp_path.mkdir(parents=True, exist_ok=True)
    recipe = tmp_path / "resep.json"
    recipe.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    checked = validate(recipe)
    assert checked.stdout == "VALID\n", checked.stdout


def _pair_pdf(path, *, right_widths=PAIR_WIDTHS, drop: float = 0.0):
    """Two ruled course tables side by side on one page: 10 courses left,
    9 right; the right one with `right_widths`, `drop` mm lower."""
    pdf = F._pdf("P")
    pdf.add_page()
    y = F._title_and_biodata(pdf, 12, 15)
    F._mk2_table(pdf, 8, y + 6, 0, 10, widths=PAIR_WIDTHS)
    F._mk2_table(pdf, 106, y + 6 + drop, 10, 9, widths=right_widths)
    return F._finish(pdf, path)


def _long_left_pair_pdf(path):
    """B3 where the left table runs on to page 2 and the right one does not."""
    pdf = F._pdf("P")
    pdf.add_page()
    y = F._title_and_biodata(pdf, 12, 15)
    F._mk2_table(pdf, 8, y + 6, 0, 30, widths=PAIR_WIDTHS, row_lines=True)
    F._mk2_table(pdf, 106, y + 6, 30, 25, widths=PAIR_WIDTHS, row_lines=True)
    pdf.add_page()
    F._mk2_table(pdf, 8, 20, 55, 5, header=False, widths=PAIR_WIDTHS, row_lines=True)
    return F._finish(pdf, path)


# ---------- #2: an A3a-centred column keeps its place (runs path) ----------

def test_a3a_centred_column_keeps_its_source_position(tmp_path):
    result = _build(tmp_path, F.make_mk2_lines_pdf, body_outer="samping")
    assert any("run teks" in w for w in result.warnings)          # the unruled (runs) path
    mk = result.recipe["tabel_mk"]
    assert mk["align"][3] == "C"                                  # SKS: every value "3", centred
    x, kolom = mk["blok"][0]["x"], mk["blok"][0]["kolom"]
    starts = [x + sum(kolom[:i]) for i in range(len(kolom) + 1)]
    sks_centre = (starts[3] + starts[4]) / 2
    assert abs(sks_centre - 118.0) <= 1.0                         # source: 112..124
    assert abs(kolom[2] - 70.0) <= 2.0                            # the name column keeps its width
    assert abs(kolom[3] - 12.0) <= 2.0


def test_a3a_edges_mirror_only_against_a_fixed_edge():
    """Unit: a centred column between a left-aligned one and another centred
    one takes its left edge by mirroring its right edge around its values."""
    def chunk(x0, x1, top, text):
        return tabel_runs.Chunk(x0 * PT, x1 * PT, top * PT, (top + 3) * PT, (top + 3) * PT, 9.0, text, [])
    head = [tabel_runs.Column(12 * PT, 20 * PT, ["Nama"]), tabel_runs.Column(56 * PT, 64 * PT, ["SKS"]),
            tabel_runs.Column(72 * PT, 78 * PT, ["Nilai"])]
    rows = [tabel_runs.Row((y + 3) * PT, [chunk(11, 30, y, "Mata Kuliah"), chunk(59, 61, y, "3"),
                                          chunk(74, 76 + (y - 40) / 12, y, "A")]) for y in (40, 46, 52)]
    regions = [(11 * PT, 30 * PT), (59 * PT, 61 * PT), (74 * PT, 77 * PT)]
    block = tabel_runs.Block(header=head, regions=regions, courses=[], rows=rows, header_rows=[])
    edges = [e / PT for e in tabel_runs._edges(block, ["L", "C", "C"])]
    right = edges[2]                                              # SKS | Nilai: the gap's midpoint
    assert right == pytest.approx((61 + 74) / 2)
    assert edges[1] == pytest.approx(2 * 60 - right)              # mirrored around the "3"s


# ---------- #3: _merge keeps both blocks' facts ----------

def test_b3_merge_keeps_exact_rows_notes_and_aligns(tmp_path, monkeypatch):
    real_facts, real_merge = tabel._facts, tabel._merge
    merged = []

    def facts(members, *args, **kw):
        out = real_facts(members, *args, **kw)
        out.notes = [f"note {members[0].entry['id']}"]
        out.aligns = ["x"] * 6
        # the right block holds several courses per lattice row (stacked): no
        # synthetic lattice both scores as tabel_mk and stacks, so it is set here
        out.exact_rows = members[0].entry["id"] != "p0001_t02"
        return out

    def merge(left, right, warnings):
        table = real_merge(left, right, warnings)
        merged.append(table)
        return table

    monkeypatch.setattr(tabel, "_facts", facts)
    monkeypatch.setattr(tabel, "_merge", merge)
    result = _build(tmp_path, _pair_pdf)
    assert len(result.recipe["tabel_mk"]["blok"]) == 2
    (table,) = merged
    assert table.facts.exact_rows is False                        # one block stacks: the table does
    assert table.facts.notes == ["note p0001_t01", "note p0001_t02"]
    assert table.facts.aligns == ["x"] * 6


# ---------- #4 / #5 / #6: B3 pairing ----------

def _ganda(tmp_path, **kw):
    """FW-D I-1: an unpaired second course table on the page fails the build
    (it used to stay a separate static table)."""
    try:
        _build(tmp_path, _pair_pdf, **kw)
    except DockitError as err:
        return err.code
    return None


def test_b3_a_different_column_pattern_stays_separate(tmp_path):
    assert _ganda(tmp_path, right_widths=[8, 20, 34, 8, 10, 10]) == "TABEL_MK_GANDA"


def test_b3_a_table_further_down_than_partner_top_stays_separate(tmp_path):
    assert tabel.PARTNER_TOP_MM < 20.0
    assert _ganda(tmp_path, drop=20.0) == "TABEL_MK_GANDA"


def test_b3_column_starts_within_partner_tol_pair_and_beyond_do_not(tmp_path):
    assert tabel.PARTNER_TOL_MM == 1.5
    near = _build(tmp_path / "near", _pair_pdf, right_widths=[8, 14, 41.3, 6.7, 10, 10])   # 1.3mm off
    assert len(near.recipe["tabel_mk"]["blok"]) == 2
    assert any(B3_WARNING in w for w in near.warnings)
    assert _ganda(tmp_path / "far", right_widths=[8, 14, 42.0, 6.0, 10, 10]) == "TABEL_MK_GANDA"  # 2.0mm off


def test_b3_pairs_a_longer_left_chain_when_the_right_table_was_picked(tmp_path, monkeypatch):
    monkeypatch.setattr(tabel, "pick", lambda candidates: max(
        candidates, key=lambda c: c.members[0].x0) if candidates else None)
    result = _build(tmp_path, _long_left_pair_pdf)
    mk = result.recipe["tabel_mk"]
    assert any(B3_WARNING in w for w in result.warnings)
    assert [b["x"] for b in mk["blok"]] == [8.0, 106.0]
    assert len(result.sample["content"]) == 60


def test_b3_keeps_the_right_tables_own_warnings(tmp_path, monkeypatch):
    real_build = tabel._build

    def build(best, page_rules, page_height_mm, warnings):
        warnings.append("probe: shared")
        warnings.append(f"probe: {best.members[0].entry['id']}")
        return real_build(best, page_rules, page_height_mm, warnings)

    monkeypatch.setattr(tabel, "_build", build)
    result = _build(tmp_path, _pair_pdf)
    assert "probe: p0001_t01" in result.warnings and "probe: p0001_t02" in result.warnings
    assert result.warnings.count("probe: shared") == 1


# ---------- #10: unruled parent headings, rows before the first course ----------

def _chunk(x0, x1, top, bottom, text="x"):
    return tabel_runs.Chunk(x0 * PT, x1 * PT, top * PT, bottom * PT, bottom * PT, 9.0, text, [])


def test_runs_head_cells_split_each_parent_at_its_own_height():
    cols = [(x * PT, (x + 10) * PT) for x in (10, 20, 30, 40)]
    nilai = _chunk(11, 29, 0, 4, "Nilai")                  # over columns 0-1, children at 10
    mutu = _chunk(31, 49, 0, 2, "Mutu")                    # over columns 2-3, children at 4
    kids = [_chunk(13, 17, 10, 14, "H"), _chunk(23, 27, 10, 14, "A"),
            _chunk(33, 37, 4, 8, "K"), _chunk(43, 47, 4, 8, "M")]
    block = tabel_runs.Block(header=[], regions=[], courses=[], rows=[],
                             header_rows=[tabel_runs.Row(3 * PT, [nilai, mutu]),
                                          tabel_runs.Row(12 * PT, kids)])
    cells = tabel_runs._head_cells(block, cols, 0.0, 16 * PT)
    induk = {(c.dari, c.sampai): c for c in cells if c.level == "induk"}
    anak = {c.dari: c for c in cells if c.level == "anak"}
    assert induk[(0, 1)].bottom == pytest.approx(7 * PT) and induk[(2, 3)].bottom == pytest.approx(3 * PT)
    assert [anak[i].top / PT for i in range(4)] == pytest.approx([7, 7, 3, 3])


def test_runs_facts_skip_rows_above_the_first_course():
    regions = [(10 * PT, 20 * PT), (30 * PT, 60 * PT)]
    header = [tabel_runs.Column(10 * PT, 20 * PT, ["Kode"]), tabel_runs.Column(30 * PT, 60 * PT, ["Nama"])]
    stray = tabel_runs.Row(53 * PT, [_chunk(30, 45, 50, 53, "stray")])
    rows = [stray] + [tabel_runs.Row((y + 3) * PT, [_chunk(10, 18, y, y + 3, "MK1"),
                                                    _chunk(30, 50, y, y + 3, "Nama")]) for y in (60, 66)]
    courses = [tabel_runs.Course(cells={}, baseline=r.baseline) for r in rows[1:]]
    block = tabel_runs.Block(header=header, regions=regions, courses=courses, rows=rows,
                             header_rows=[tabel_runs.Row(43 * PT, [_chunk(10, 18, 40, 43, "Kode")])])
    table = tabel_runs.PageTable(page=1, blocks=[block], signature=(), consumed=set())
    facts = tabel_runs._facts([table], ["L", "L"], 1, 40.0, 25.0, 5.0)
    courses = facts.pages[0][0].courses
    assert len(courses) == 2
    assert courses[0].top == pytest.approx(60 * PT)
    assert [line.text for line in courses[0].cells[1]] == ["Nama"]


# ---------- #11: the new recipes pass the real SIAKAD validator ----------

@pytest.mark.parametrize("maker, kw", [
    (F.make_mk2_en_colour_pdf, {}),
    (F.make_mk2_en_colour_pdf, {"colour": F.RED}),
    (F.make_mk2_side_by_side_pdf, {"right_drop": 5.0}),
    (F.make_mk2_lines_pdf, {"value_colour": F.RED}),
    (F.make_mini_transkrip_pdf, {}),
], ids=["a6_black", "a6_red", "a7_dropped", "a7_warna_kolom", "stays_tabel_mk1"])
def test_task23_recipes_are_valid_for_siakad(tmp_path, maker, kw):
    _valid(tmp_path, _build(tmp_path, maker, **kw))
