"""F4b amendment 2026-09-27, spec §14.5 A: a course table's source geometry
-> `tabel_mk@2` (and the lowest component that is enough). Fixtures are
synthetic (tests/spec_fixtures.py); the rule functions of `mk2` are also
checked on hand-built geometry, where a lattice ingest cannot read the shape."""

import json

from pypdf import PdfReader

from dockit.codegen import spec
from dockit.codegen.spec import mk2, units
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures
from tests.spec_helpers import render, validate

PT = units.PT_PER_MM


def _build(tmp_path, maker, jenis="transkrip", **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis=jenis)


def _rendered_pages(tmp_path, result) -> int:
    recipe, data = tmp_path / "resep.json", tmp_path / "data.json"
    recipe.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    data.write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    checked = validate(recipe)
    assert checked.stdout == "VALID\n", checked.stdout
    assert render(recipe, data, tmp_path / "out.pdf") == 0
    return len(PdfReader(str(tmp_path / "out.pdf")).pages)


def _rule(x0, y0, x1, y1, width=0.57):
    """A rule op in mm -> pt, horizontal when y0 == y1."""
    horizontal = y0 == y1
    return {"op": "rule", "x": x0 * PT, "y": y0 * PT, "w": (x1 - x0) * PT, "h": (y1 - y0) * PT,
            "width": width, "dir": "h" if horizontal else "v"}


def _facts(rules, *, rows=3, header=True):
    """One block of 3 columns (x 10-40-70-100mm), header 50-60mm, rows of 5mm."""
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    courses = [mk2.Course(top=(60 + 5 * i) * PT, bottom=(65 + 5 * i) * PT, cells=[[], [], []])
               for i in range(rows)]
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT if header else None,
                          header_bottom=60 * PT if header else None, courses=courses)
    return mk2.Facts(pages=[[block]], rules={1: rules})


BOX = [_rule(10, 50, 100, 50), _rule(10, 60, 100, 60), _rule(10, 50, 10, 60), _rule(100, 50, 100, 60)]
HEAD_IN = [_rule(40, 50, 40, 60), _rule(70, 50, 70, 60)]
BODY_IN = [_rule(40, 60, 40, 75), _rule(70, 60, 70, 75)]
BODY_OUT = [_rule(10, 60, 10, 75), _rule(100, 60, 100, 75), _rule(10, 75, 100, 75)]


def test_a1_a_rule_under_every_course_is_per_mk(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_mk2_lines_pdf, row_lines=True)
    mk = result.recipe["tabel_mk"]
    assert mk["komponen"] == "tabel_mk@2" and mk["garis"] == {"baris": "per_mk"}
    assert "garis_baris" not in mk and "warna_en" not in mk
    assert _rendered_pages(tmp_path, result) == 1
    warnings = []
    per_mk = mk2.garis(_facts(BOX + HEAD_IN + BODY_IN + BODY_OUT + [
        _rule(10, 65, 100, 65), _rule(10, 70, 100, 70)]), warnings)
    assert per_mk["baris"] == "per_mk" and warnings == []


def test_a2_every_zone_side_maps_to_the_garis_tabel_enum():
    full = mk2.garis(_facts(BOX + HEAD_IN + BODY_IN + BODY_OUT), [])
    assert {k: v for k, v in full.items() if k != "tebal"} == mk2.V1_GARIS
    top_bottom = mk2.garis(_facts([_rule(10, 50, 100, 50), _rule(10, 60, 100, 60)] + BODY_IN), [])
    assert (top_bottom["header_luar"], top_bottom["header_dalam"], top_bottom["isi_vertikal"],
            top_bottom["isi_luar"]) == ("atas_bawah", False, True, "tidak")
    boxed = mk2.garis(_facts(BOX + BODY_OUT), [])
    assert boxed["isi_luar"] == "kotak"          # the header's bottom line is the body's top
    sides = mk2.garis(_facts(BOX + [_rule(10, 60, 10, 75), _rule(100, 60, 100, 75)]), [])
    assert sides["isi_luar"] == "samping"        # no bottom line: the value that draws less
    only_sides = mk2.garis(_facts([_rule(10, 60, 10, 75), _rule(100, 60, 100, 75)]), [])
    assert (only_sides["header_luar"], only_sides["isi_luar"]) == ("tidak", "samping")
    bottom = mk2.garis(_facts([_rule(10, 75, 100, 75)]), [])
    assert bottom["isi_luar"] == "bawah"
    assert mk2.garis(_facts(BOX, rows=3), [])["tebal"] == 0.2


def test_a2_a_combination_without_an_enum_value_draws_less_and_says_so():
    warnings = []
    # header: top line and left side only -- no enum value draws exactly that
    odd = mk2.garis(_facts([_rule(10, 50, 100, 50), _rule(10, 50, 10, 60)]), warnings)
    assert odd["header_luar"] == "tidak"
    assert any("garis_tidak_persis" in w for w in warnings)
    warnings = []
    partial = mk2.garis(_facts(BOX + [HEAD_IN[0]]), warnings)
    assert partial["header_dalam"] is False
    assert any("sebagian garis dalam header" in w for w in warnings)


def test_a2_the_line_width_is_the_median_rounded_to_005():
    thick = mk2.garis(_facts([dict(r, width=1.42) for r in BOX]), [])
    assert thick["tebal"] == 0.5


def test_a3a_alignment_from_where_the_text_sits():
    left = [(11 * PT, 25 * PT, 10 * PT, 40 * PT)] * 4
    right = [(26 * PT, 39.2 * PT, 10 * PT, 40 * PT)] * 4
    centre = [(20 * PT, 30 * PT, 10 * PT, 40 * PT)] * 4
    mixed = left[:2] + right[:2]
    assert (mk2.align_of(left), mk2.align_of(right), mk2.align_of(centre), mk2.align_of(mixed)) == (
        "L", "R", "C", "L")
    assert mk2.align_of([]) is None


def test_a3b_valign_picks_the_engines_nearest_placement():
    line = 3.6 * PT     # one 9pt line
    cell = (50 * PT, 62 * PT)

    def stack(top_mm):
        return (top_mm * PT, top_mm * PT + line, *cell, line, 0.3 * PT)

    assert mk2.valign_of([stack(50.4)] * 3) == "T"
    assert mk2.valign_of([stack(54.2)] * 3) == "M"
    assert mk2.valign_of([stack(58.0)] * 3) == "B"
    assert mk2.valign_of([stack(53.0)] * 3) == "M"     # the source's ascent sits it high: still M
    tight = (50 * PT, 53.6 * PT, 50 * PT, 53.8 * PT, line, 0.1 * PT)
    assert mk2.valign_of([tight]) is None             # a cell no taller than its text says nothing


def test_a3c_a_parent_heading_over_two_columns_is_header_induk(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_mk2_header_induk_pdf)
    mk = result.recipe["tabel_mk"]
    assert mk["header_induk"] == [{"teks": ["Nilai"], "dari": 4, "sampai": 5}]
    assert mk["h_header_induk"] == 5.0 and mk["h_header"] == 10.0
    assert [h[0] for h in mk["header"]] == ["No", "Kode", "Mata Kuliah", "SKS", "Huruf", "Angka"]
    assert "valign_header" not in mk                  # centred in their cells: the default M
    assert _rendered_pages(tmp_path, result) == 1


def test_a3d_a_source_line_break_stays_when_the_joined_line_fits():
    face = ["Arial", "B", 9.0]
    assert mk2._joined(["Kode", "MK"], 30.0, face) == "Kode\nMK"
    assert mk2._joined(["Nilai Huruf Mutu Akhir", "Semester"], 20.0, face) == "Nilai Huruf Mutu Akhir Semester"
    cell = mk2.HeadCell(dari=0, sampai=0, x0=0, x1=30 * PT, top=0, bottom=10 * PT, lines=[
        mk2.Line("Mata Kuliah", 0, 20 * PT, 1 * PT, 4 * PT, 9.0),
        mk2.Line("Course", 0, 12 * PT, 4.5 * PT, 7.5 * PT, 8.0, italic=True)])
    assert mk2.header_texts(cell, face, ["Arial", "I", 8.0]) == (["Mata Kuliah"], ["Course"])
    smaller = mk2.HeadCell(dari=0, sampai=0, x0=0, x1=30 * PT, top=0, bottom=10 * PT, lines=[
        mk2.Line("SKS", 0, 8 * PT, 1 * PT, 4 * PT, 9.0), mk2.Line("Credit", 0, 9 * PT, 4.5 * PT, 7.5 * PT, 7.0)])
    assert mk2.header_texts(smaller, face, face) == (["SKS"], ["Credit"])


def test_a4_the_line_pitch_of_wrapped_cells_is_h_baris():
    def course(top, n_lines):
        lines = [mk2.Line("x", 0, 5 * PT, (top + 1 + 4.2 * i) * PT, (top + 4.2 + 4.2 * i) * PT, 9.0)
                 for i in range(n_lines)]
        return mk2.Course(top=top * PT, bottom=(top + n_lines * 4.2 + 3.1) * PT, cells=[lines, [], []])
    courses = [course(60, 3), course(75.7, 2), course(87.2, 4), course(106, 1)]
    facts = mk2.Facts(pages=[[mk2.BlockPage(page=1, cols=[(0, 1), (1, 2), (2, 3)], header_top=None,
                                            header_bottom=None, courses=courses)]], rules={})
    assert mk2._row_metrics(facts, {"h_baris": 3.6, "h_pad": 1.0}) == (4.2, 3.1)
    facts.exact_rows = False                           # rows holding several courses: keep @1's
    assert mk2._row_metrics(facts, {"h_baris": 3.6, "h_pad": 1.0}) == (3.6, 1.0)


def test_a5_a_continuation_without_its_header_draws_none(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_mk2_no_header_continuation_pdf)
    mk = result.recipe["tabel_mk"]
    assert mk["header_lanjutan"] is False
    assert mk["y_lanjutan"] == 20.0                   # the first course row's own top on page 2
    assert len(result.sample["content"]) == 41
    assert _rendered_pages(tmp_path, result) == 2


def test_a6_a_black_en_line_is_never_blue(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_mk2_en_colour_pdf)
    mk = result.recipe["tabel_mk"]
    assert mk["komponen"] == "tabel_mk@2" and "warna_en" not in mk and "warna_header_en" not in mk
    assert result.sample["content"][0]["mata_kuliah_en"] == "Course 01"
    red = _build(tmp_path / "red", spec_fixtures.make_mk2_en_colour_pdf, colour=spec_fixtures.RED)
    assert red.recipe["tabel_mk"]["warna_en"] == "#cc0000"


def test_a7_level_rows_are_sejajar_and_a_lower_block_gets_geser_y(tmp_path):
    level = _build(tmp_path, spec_fixtures.make_mk2_side_by_side_pdf)
    mk = level.recipe["tabel_mk"]
    assert [b["x"] for b in mk["blok"]] == [8.0, 106.0]
    assert mk["susunan"]["baris"] == "sejajar"
    assert [row["no"] for row in level.sample["content"]] == [str(n) for n in range(1, 20)]
    assert _rendered_pages(tmp_path, level) == 1
    dropped = _build(tmp_path / "drop", spec_fixtures.make_mk2_side_by_side_pdf, right_drop=5.0)
    mk = dropped.recipe["tabel_mk"]
    assert "baris" not in mk["susunan"]                  # mandiri: the default
    assert mk["blok"][1]["geser_y"] == {"pertama": 5.0}
    assert "penutup" not in dropped.recipe               # the blocks' own bottom lines are the table's


def test_a7_a_coloured_value_column_is_warna_kolom(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_mk2_lines_pdf, value_colour=spec_fixtures.RED)
    assert result.recipe["tabel_mk"]["warna_kolom"] == [None, None, None, None, "#cc0000", "#cc0000"]


def test_the_lowest_component_that_is_enough_stays_tabel_mk1(tmp_path):
    """§14.2 item 6: the mini transcript's table (boxed, blue EN, @1's header
    spots) needs nothing @2 has -- tabel_mk@1 and recipe v1, as before."""
    result = _build(tmp_path, spec_fixtures.make_mini_transkrip_pdf)
    assert result.recipe["versi"] == 1
    assert result.recipe["tabel_mk"]["komponen"] == "tabel_mk@1"
    assert result.recipe["tabel_mk"]["warna_en"] == "#0066ff"


def test_fitted_faces_never_grow_a_font():
    wide = [mk2.Line("PENGANTAR ILMU PERTANIAN", 0, 30 * PT, 0, 3 * PT, 9.0)] * 5
    assert mk2.fitted_face(["Arial", "", 9.0], wide)[2] < 9.0
    roomy = [mk2.Line("AB", 0, 40 * PT, 0, 3 * PT, 9.0)] * 5
    assert mk2.fitted_face(["Arial", "", 9.0], roomy) == ["Arial", "", 9.0]
    assert mk2.fitted_face(["Arial", "", 9.0], []) == ["Arial", "", 9.0]
