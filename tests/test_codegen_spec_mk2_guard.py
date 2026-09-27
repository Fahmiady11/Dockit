"""Fix round 1 for Task 22 (review-22-report.md): upgrade()-level coverage the
original test file only reached through its pure rule-function tests, plus
the purity, header_induk-validity, colour, tolerance, and lowest-component
fixes the review named. A NEW file -- Task 23 patches
tests/test_codegen_spec_mk2.py verbatim, so nothing here is imported from it;
its small geometry helpers are duplicated rather than shared."""

import copy
import json

from dockit.codegen.spec import mk2, units
from tests.spec_helpers import validate

PT = units.PT_PER_MM


def _rule(x0, y0, x1, y1, width=0.57):
    """A rule op in mm -> pt, horizontal when y0 == y1."""
    horizontal = y0 == y1
    return {"op": "rule", "x": x0 * PT, "y": y0 * PT, "w": (x1 - x0) * PT, "h": (y1 - y0) * PT,
            "width": width, "dir": "h" if horizontal else "v"}


def _element(ncols, **over):
    """A minimal valid tabel_mk@1 element, `ncols` 30mm columns from x=10mm."""
    base = {
        "komponen": "tabel_mk@1", "y_pertama": 50.0, "y_lanjutan": 30.0,
        "batas_y": {"pertama": 270.0, "lanjutan": 270.0},
        "blok": [{"x": 10.0, "kolom": [30.0] * ncols}],
        "isi": [f"kolom{c}" for c in range(ncols)],
        "align": ["L"] * ncols,
        "header": [[f"H{c}"] for c in range(ncols)],
        "font_isi": ["Arial", "", 9.0], "font_en": ["Arial", "I", 8.0],
        "font_header": ["Arial", "B", 9.0], "font_header_en": ["Arial", "I", 8.0],
        "warna_en": "#0066ff", "h_baris": 3.6, "h_pad": 1.0, "h_header": 10.0,
    }
    base.update(over)
    return base


# the review's own V1_GARIS-matching geometry: 3 columns (10-40-70-100mm),
# header 50-60mm, 3 courses of 5mm each -- a fixture that isolates one field
# at a time, since its rules alone already produce every @1 default.
BOX = [_rule(10, 50, 100, 50), _rule(10, 60, 100, 60), _rule(10, 50, 10, 60), _rule(100, 50, 100, 60)]
HEAD_IN = [_rule(40, 50, 40, 60), _rule(70, 50, 70, 60)]
BODY_IN = [_rule(40, 60, 40, 75), _rule(70, 60, 70, 75)]
BODY_OUT = [_rule(10, 60, 10, 75), _rule(100, 60, 100, 75), _rule(10, 75, 100, 75)]
V1_MATCHING_RULES = BOX + HEAD_IN + BODY_IN + BODY_OUT
PER_MK_RULES = V1_MATCHING_RULES + [_rule(10, 65, 100, 65), _rule(10, 70, 100, 70)]


def _v1_facts(rules, courses_cells=None):
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    courses = []
    for i in range(3):
        top, bottom = (60 + 5 * i) * PT, (65 + 5 * i) * PT
        cells = courses_cells(i, top, bottom) if courses_cells else [[], [], []]
        courses.append(mk2.Course(top=top, bottom=bottom, cells=cells))
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=courses)
    return mk2.Facts(pages=[[block]], rules={1: rules})


# ---------- item 1: warna_en compares against the name column, not a blackness guess ----------

def test_warna_en_is_written_when_it_differs_from_the_name_columns_colour():
    def cells(i, top, bottom):
        red = mk2.Line("Contoh Mahasiswa", 42 * PT, 68 * PT, top + 1 * PT, top + 4 * PT, 9.0, colour="#ff0000")
        return [[], [red], []]

    facts = _v1_facts([], cells)
    facts.pages[0][0].courses[0].en = [mk2.Line("Example Student", 42 * PT, 65 * PT, 61 * PT, 63 * PT, 8.0,
                                               italic=True)]           # black
    facts.name = 1
    element = _element(3, header=[["H0"], ["Nama", "Name"], ["H2"]])
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["komponen"] == "tabel_mk@2"
    assert out["warna_en"] == "#000000"


def test_warna_en_omitted_when_it_matches_the_name_columns_colour():
    facts = _v1_facts([])
    facts.pages[0][0].courses[0].en = [mk2.Line("Example Student", 42 * PT, 65 * PT, 61 * PT, 63 * PT, 8.0,
                                               italic=True)]           # black, matches the (black) name column
    facts.name = 1
    element = _element(3, header=[["H0"], ["Nama", "Name"], ["H2"]])
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["komponen"] == "tabel_mk@2"          # still forced (EN isn't @1's default blue)
    assert "warna_en" not in out


# ---------- fix round 2: warna_header_en mirrors the warna_en fix ----------

def _header_cell_with_en(id_colour, en_colour):
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    return mk2.HeadCell(dari=0, sampai=0, x0=cols[0][0], x1=cols[0][1], top=50 * PT, bottom=60 * PT,
                        lines=[mk2.Line("Kode", 20 * PT, 30 * PT, 50.3 * PT, 53.3 * PT, 9.0, colour=id_colour),
                              mk2.Line("Code", 20 * PT, 30 * PT, 53.8 * PT, 56.8 * PT, 8.0, italic=True,
                                       colour=en_colour)])


def test_warna_header_en_is_written_when_it_differs_from_the_header_ids_colour():
    facts = _v1_facts(PER_MK_RULES)
    facts.pages[0][0].cells = [_header_cell_with_en("#ff0000", "#000000")]
    element = _element(3)
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["komponen"] == "tabel_mk@2"
    assert out["warna_header"] == "#ff0000"
    assert out["warna_header_en"] == "#000000"


def test_warna_header_en_omitted_when_it_matches_the_header_ids_colour():
    facts = _v1_facts(PER_MK_RULES)
    facts.pages[0][0].cells = [_header_cell_with_en("#ff0000", "#ff0000")]
    element = _element(3)
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["komponen"] == "tabel_mk@2"
    assert out["warna_header"] == "#ff0000"
    assert "warna_header_en" not in out


# ---------- item 2: upgrade() does not mutate its inputs ----------

def test_upgrade_does_not_mutate_element_or_facts():
    facts = _v1_facts(PER_MK_RULES)
    element = _element(3)
    element_snapshot = copy.deepcopy(element)
    facts_snapshot = copy.deepcopy(facts)
    warnings = []
    out1 = mk2.upgrade(element, facts, warnings=warnings)
    assert element == element_snapshot
    assert facts == facts_snapshot
    out2 = mk2.upgrade(element, facts, warnings=[])
    assert out1 == out2
    assert out1["komponen"] == "tabel_mk@2"


def test_upgrade_does_not_mutate_unruled_facts_geometry():
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    cell = mk2.HeadCell(dari=0, sampai=0, x0=cols[0][0], x1=cols[0][1], top=50 * PT, bottom=60 * PT,
                        lines=[mk2.Line("H0", 15 * PT, 25 * PT, 51 * PT, 54 * PT, 9.0)])
    course = mk2.Course(top=70 * PT, bottom=75 * PT, cells=[[], [], []])
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT,
                          courses=[course], cells=[cell])
    rules = [_rule(10, 48, 100, 48), _rule(10, 62, 100, 62)]
    facts = mk2.Facts(pages=[[block]], rules={1: rules}, unruled=True)
    facts_snapshot = copy.deepcopy(facts)
    element = _element(3)
    mk2.upgrade(element, facts, warnings=[])
    assert facts == facts_snapshot                                  # the caller's Facts, untouched
    assert (block.header_top, block.header_bottom) == (50 * PT, 60 * PT)


def test_output_batas_y_and_isi_are_independent_copies():
    facts = _v1_facts(PER_MK_RULES)
    element = _element(3)
    out = mk2.upgrade(element, facts, warnings=[])
    out["batas_y"]["pertama"] = 999.0
    out["isi"].append("extra")
    assert element["batas_y"]["pertama"] == 270.0
    assert element["isi"] == ["kolom0", "kolom1", "kolom2"]


# ---------- item 7: an align-only difference stays @1 ----------

def test_align_only_stays_at_1_and_does_not_mutate_the_element():
    def cells(i, top, bottom):
        # column 0's text sits at the cell's right edge on every course -> R
        line = mk2.Line("9", 36 * PT, 39.5 * PT, top + 1 * PT, top + 4 * PT, 9.0)
        return [[line], [], []]

    facts = _v1_facts(V1_MATCHING_RULES, cells)
    element = _element(3)
    warnings = []
    out = mk2.upgrade(element, facts, warnings=warnings)
    assert out["komponen"] == "tabel_mk@1"
    assert out["align"] == ["R", "L", "L"]
    assert out is not element
    assert element["align"] == ["L", "L", "L"]      # the input is untouched
    assert warnings == []


# ---------- item 3: upgrade()-level coverage ----------

def test_per_mk_lines_when_rules_sit_on_the_course_boundaries():
    facts = _v1_facts(PER_MK_RULES)
    element = _element(3)
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["komponen"] == "tabel_mk@2"
    assert out["garis"]["baris"] == "per_mk"


def test_header_induk_spans_children_and_a_rowspan_column_keeps_its_own_header():
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    rowspan = mk2.HeadCell(dari=0, sampai=0, x0=cols[0][0], x1=cols[0][1], top=50 * PT, bottom=65 * PT,
                           lines=[mk2.Line("Kode", 20 * PT, 30 * PT, 56 * PT, 59 * PT, 9.0)], level="penuh")
    parent = mk2.HeadCell(dari=1, sampai=2, x0=cols[1][0], x1=cols[2][1], top=50 * PT, bottom=56 * PT,
                          lines=[mk2.Line("Nilai", 60 * PT, 80 * PT, 51 * PT, 54 * PT, 9.0)], level="induk")
    child1 = mk2.HeadCell(dari=1, sampai=1, x0=cols[1][0], x1=cols[1][1], top=56 * PT, bottom=65 * PT,
                          lines=[mk2.Line("Angka", 45 * PT, 65 * PT, 57 * PT, 60 * PT, 9.0)], level="anak")
    child2 = mk2.HeadCell(dari=2, sampai=2, x0=cols[2][0], x1=cols[2][1], top=56 * PT, bottom=65 * PT,
                          lines=[mk2.Line("Huruf", 75 * PT, 95 * PT, 57 * PT, 60 * PT, 9.0)], level="anak")
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=65 * PT, courses=[],
                          cells=[rowspan, parent, child1, child2])
    facts = mk2.Facts(pages=[[block]], rules={1: [_rule(40, 56, 100, 56)]})
    element = _element(3, blok=[{"x": 10.0, "kolom": [30.0] * 3}], h_header=15.0)
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["header_induk"] == [{"teks": ["Nilai"], "dari": 1, "sampai": 2}]
    assert out["h_header_induk"] == 6.0
    assert out["header"][0] == ["Kode"]
    assert out["header"][1] == ["Angka"]
    assert out["header"][2] == ["Huruf"]


def test_header_lanjutan_false_when_the_continuation_page_has_no_header():
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT)]
    page1 = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=[])
    page2 = mk2.BlockPage(page=2, cols=cols, header_top=None, header_bottom=None, courses=[])
    facts = mk2.Facts(pages=[[page1], [page2]], rules={1: [], 2: []})
    element = _element(2, blok=[{"x": 10.0, "kolom": [30.0, 30.0]}])
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["komponen"] == "tabel_mk@2"
    assert out["header_lanjutan"] is False


def test_sejajar_when_two_blocks_rows_are_level():
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT)]

    def _block():
        courses = [mk2.Course(top=(60 + 5 * i) * PT, bottom=(65 + 5 * i) * PT, cells=[[], []])
                   for i in range(4)]
        return mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=courses)

    facts = mk2.Facts(pages=[[_block(), _block()]], rules={1: []})
    element = _element(2, blok=[{"x": 10.0, "kolom": [30.0, 30.0]}, {"x": 110.0, "kolom": [30.0, 30.0]}])
    out = mk2.upgrade(element, facts, warnings=[])
    assert out.get("susunan", {}).get("baris") == "sejajar"
    assert all("geser_y" not in b for b in out["blok"])


def test_geser_y_is_applied_to_whichever_block_is_lower():
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT)]

    def _block(header_top_mm):
        return mk2.BlockPage(page=1, cols=cols, header_top=header_top_mm * PT,
                             header_bottom=(header_top_mm + 10) * PT, courses=[])

    element = _element(2, blok=[{"x": 10.0, "kolom": [30.0, 30.0]}, {"x": 110.0, "kolom": [30.0, 30.0]}])

    facts_left_lower = mk2.Facts(pages=[[_block(54), _block(50)]], rules={1: []})
    out = mk2.upgrade(element, facts_left_lower, warnings=[])
    assert out["blok"][0]["geser_y"] == {"pertama": 4.0}
    assert "geser_y" not in out["blok"][1]

    facts_right_lower = mk2.Facts(pages=[[_block(50), _block(55)]], rules={1: []})
    out2 = mk2.upgrade(element, facts_right_lower, warnings=[])
    assert out2["blok"][1]["geser_y"] == {"pertama": 5.0}
    assert "geser_y" not in out2["blok"][0]


def test_warna_kolom_marks_only_the_non_black_column():
    def cells(i, top, bottom):
        red = mk2.Line("A", 12 * PT, 20 * PT, top + 1 * PT, top + 4 * PT, 9.0, colour="#ff0000")
        black = mk2.Line("B", 42 * PT, 50 * PT, top + 1 * PT, top + 4 * PT, 9.0)
        return [[red], [black], []]

    facts = _v1_facts([], cells)
    element = _element(3)
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["warna_kolom"] == ["#ff0000", None, None]


def test_upgrade_output_passes_the_real_validator(tmp_path):
    facts = _v1_facts(PER_MK_RULES)
    element = _element(3)
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["komponen"] == "tabel_mk@2"
    recipe = {"versi": 2, "kertas": {"ukuran": [210, 297], "orientasi": "P", "margin": [10, 10, 10]},
              "halaman": {"pertama": []}, "tabel_mk": out}
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    result = validate(path)
    assert result.returncode == 0 and result.stdout == "VALID\n", result.stdout + result.stderr


# ---------- item 4: header_induk validity (span, overlap, MAKS_INDUK, clamp, batas_y) ----------

def test_header_induk_drops_a_parent_spanning_fewer_than_2_columns():
    cols = [(c * 30 * PT, (c + 1) * 30 * PT) for c in range(4)]
    valid = mk2.HeadCell(dari=0, sampai=1, x0=cols[0][0], x1=cols[1][1], top=50 * PT, bottom=55 * PT,
                         lines=[mk2.Line("Nilai", 25 * PT, 55 * PT, 51 * PT, 54 * PT, 9.0)], level="induk")
    bad = mk2.HeadCell(dari=2, sampai=2, x0=cols[2][0], x1=cols[2][1], top=50 * PT, bottom=55 * PT,
                       lines=[mk2.Line("Solo", 65 * PT, 85 * PT, 51 * PT, 54 * PT, 9.0)], level="induk")
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=[],
                          cells=[valid, bad])
    facts = mk2.Facts(pages=[[block]], rules={1: []})
    element = _element(4, blok=[{"x": 10.0, "kolom": [30.0] * 4}], h_header=15.0)
    warnings = []
    out = mk2.upgrade(element, facts, warnings=warnings)
    assert [item["dari"] for item in out["header_induk"]] == [0]
    assert any("header_induk" in w and "kurang dari 2 kolom" in w for w in warnings)


def test_header_induk_drops_an_overlapping_parent():
    cols = [(c * 30 * PT, (c + 1) * 30 * PT) for c in range(4)]
    first = mk2.HeadCell(dari=0, sampai=1, x0=cols[0][0], x1=cols[1][1], top=50 * PT, bottom=55 * PT,
                         lines=[mk2.Line("A", 25 * PT, 55 * PT, 51 * PT, 54 * PT, 9.0)], level="induk")
    overlapping = mk2.HeadCell(dari=1, sampai=2, x0=cols[1][0], x1=cols[2][1], top=50 * PT, bottom=55 * PT,
                               lines=[mk2.Line("B", 55 * PT, 85 * PT, 51 * PT, 54 * PT, 9.0)], level="induk")
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=[],
                          cells=[first, overlapping])
    facts = mk2.Facts(pages=[[block]], rules={1: []})
    element = _element(4, blok=[{"x": 10.0, "kolom": [30.0] * 4}], h_header=15.0)
    warnings = []
    out = mk2.upgrade(element, facts, warnings=warnings)
    assert [item["dari"] for item in out["header_induk"]] == [0]
    assert any("header_induk" in w and "tumpang tindih" in w for w in warnings)


def test_header_induk_caps_at_maks_induk_entries():
    n = 16
    cols = [(c * 10 * PT, (c + 1) * 10 * PT) for c in range(n)]
    cells = [mk2.HeadCell(dari=2 * i, sampai=2 * i + 1, x0=cols[2 * i][0], x1=cols[2 * i + 1][1],
                          top=50 * PT, bottom=55 * PT,
                          lines=[mk2.Line(f"P{i}", cols[2 * i][0] + 1, cols[2 * i + 1][1] - 1,
                                          51 * PT, 54 * PT, 9.0)], level="induk")
             for i in range(7)]
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=[], cells=cells)
    facts = mk2.Facts(pages=[[block]], rules={1: []})
    element = _element(n, blok=[{"x": 10.0, "kolom": [10.0] * n}], h_header=15.0)
    warnings = []
    out = mk2.upgrade(element, facts, warnings=warnings)
    assert len(out["header_induk"]) == mk2.MAKS_INDUK
    assert any("header_induk" in w and "melebihi" in w for w in warnings)


def test_h_header_induk_clamped_to_h_header_minus_1():
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    parent = mk2.HeadCell(dari=0, sampai=1, x0=cols[0][0], x1=cols[1][1], top=50 * PT, bottom=59.5 * PT,
                          lines=[mk2.Line("Nilai", 20 * PT, 60 * PT, 51 * PT, 54 * PT, 9.0)], level="induk")
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=[], cells=[parent])
    facts = mk2.Facts(pages=[[block]], rules={1: [_rule(10, 59.5, 70, 59.5)]})
    element = _element(3, blok=[{"x": 10.0, "kolom": [30.0] * 3}], h_header=10.0)
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["h_header_induk"] == 9.0          # raw 9.5mm clamped to h_header - 1


def test_h_header_induk_clamped_to_at_least_1mm():
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    parent = mk2.HeadCell(dari=0, sampai=1, x0=cols[0][0], x1=cols[1][1], top=50 * PT, bottom=50.2 * PT,
                          lines=[mk2.Line("Nilai", 20 * PT, 60 * PT, 50.01 * PT, 50.15 * PT, 9.0)], level="induk")
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=[], cells=[parent])
    facts = mk2.Facts(pages=[[block]], rules={1: [_rule(10, 50.2, 70, 50.2)]})
    element = _element(3, blok=[{"x": 10.0, "kolom": [30.0] * 3}], h_header=10.0)
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["h_header_induk"] == 1.0          # raw 0.2mm clamped up to 1.0


def test_geser_y_is_dropped_with_a_warning_when_it_would_overflow_batas_y():
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    courses = [mk2.Course(top=(60 + 5 * i) * PT, bottom=(65 + 5 * i) * PT, cells=[[], [], []]) for i in range(3)]
    block0 = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=courses)
    block1 = mk2.BlockPage(page=1, cols=cols, header_top=45 * PT, header_bottom=55 * PT, courses=[])
    facts = mk2.Facts(pages=[[block0, block1]], rules={1: PER_MK_RULES})
    element = _element(3, blok=[{"x": 10.0, "kolom": [30.0] * 3}, {"x": 110.0, "kolom": [30.0] * 3}],
                      batas_y={"pertama": 61.0, "lanjutan": 270.0})
    warnings = []
    out = mk2.upgrade(element, facts, warnings=warnings)
    assert out["komponen"] == "tabel_mk@2"          # per_mk still forces @2
    assert "geser_y" not in out["blok"][0]
    assert any("geser_y" in w and "dibuang" in w for w in warnings)


# ---------- item 5: _h_induk takes the max across every parent ----------

def test_h_induk_uses_the_max_across_every_parent():
    cols = [(0 * PT, 30 * PT), (30 * PT, 60 * PT), (60 * PT, 90 * PT), (90 * PT, 120 * PT)]
    parent_a = mk2.HeadCell(dari=0, sampai=1, x0=cols[0][0], x1=cols[1][1], top=50 * PT, bottom=54 * PT,
                            lines=[mk2.Line("A", 1 * PT, 50 * PT, 51 * PT, 53 * PT, 9.0)], level="induk")
    parent_b = mk2.HeadCell(dari=2, sampai=3, x0=cols[2][0], x1=cols[3][1], top=50 * PT, bottom=54 * PT,
                            lines=[mk2.Line("B", 61 * PT, 110 * PT, 55 * PT, 57 * PT, 9.0)], level="induk")
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=[],
                          cells=[parent_a, parent_b])
    # a rule under parent A's bottom only -> A's height is measured (2.0mm); B has none, so B
    # falls back to its own text midpoint, which sits lower (7.0mm) -- the max must pick B
    facts = mk2.Facts(pages=[[block]], rules={1: [_rule(0, 52, 60, 52)]})
    assert mk2._h_induk(facts, []) == 7.0


# ---------- item 6: an all-italic parent header is promoted from EN to ID ----------

def test_all_italic_parent_header_is_promoted_from_en_to_id():
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    parent = mk2.HeadCell(dari=0, sampai=1, x0=cols[0][0], x1=cols[1][1], top=50 * PT, bottom=55 * PT,
                          lines=[mk2.Line("Score", 25 * PT, 55 * PT, 51 * PT, 54 * PT, 9.0, italic=True)],
                          level="induk")
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=[], cells=[parent])
    facts = mk2.Facts(pages=[[block]], rules={1: []})
    element = _element(3, blok=[{"x": 10.0, "kolom": [30.0] * 3}], h_header=10.0)
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["header_induk"] == [{"teks": ["Score"], "dari": 0, "sampai": 1}]


# ---------- item 8: geser_y regression already covered above (whichever block is lower) ----------
# (test_geser_y_is_applied_to_whichever_block_is_lower)


# ---------- item 9: named tolerances (V1_EN_DY_MM actually checked) ----------

def test_header_position_check_also_looks_at_the_en_line():
    def cells(i, top, bottom):
        return [[], [], []]

    facts = _v1_facts(V1_MATCHING_RULES, cells)
    block = facts.pages[0][0]
    block.cells = [mk2.HeadCell(dari=0, sampai=0, x0=block.cols[0][0], x1=block.cols[0][1],
                                top=50 * PT, bottom=60 * PT,
                                lines=[mk2.Line("Kode", 20 * PT, 30 * PT, 50.3 * PT, 53.3 * PT, 9.0),
                                      mk2.Line("Code", 20 * PT, 30 * PT, 58.0 * PT, 60.0 * PT, 8.0,
                                               italic=True)])]
    element = _element(3)
    warnings = []
    out = mk2.upgrade(element, facts, warnings=warnings)
    assert out["komponen"] == "tabel_mk@2"
    assert any("posisi header" in w for w in warnings)


# ---------- item 10: colour normalisation ----------

def test_is_black_handles_3_digit_hex_and_unparsable_values():
    assert mk2.is_black(None) is True
    assert mk2.is_black("#000000") is True
    assert mk2.is_black("#FFFFFF") is False
    assert mk2.is_black("#fff") is False            # 3-digit hex expands: white is not "black"
    assert mk2.is_black("#181818") is True          # every channel <= BLACK_MAX (24)
    assert mk2.is_black("#191919") is False
    assert mk2.is_black("not-a-colour") is True     # unparsable: nothing to draw, treated as black


def test_blue_en_default_comparison_is_case_insensitive():
    courses = []
    cols = [(10 * PT, 40 * PT), (40 * PT, 70 * PT), (70 * PT, 100 * PT)]
    for i in range(3):
        top, bottom = (60 + 5 * i) * PT, (65 + 5 * i) * PT
        en = [mk2.Line("Name", 42 * PT, 65 * PT, top + 1 * PT, top + 3 * PT, 8.0, italic=True,
                       colour="#0066FF")]
        courses.append(mk2.Course(top=top, bottom=bottom, cells=[[], [], []], en=en))
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=60 * PT, courses=courses)
    facts = mk2.Facts(pages=[[block]], rules={1: V1_MATCHING_RULES}, name=1)
    element = _element(3, header=[["H0"], ["H1", "En1"], ["H2"]])
    out = mk2.upgrade(element, facts, warnings=[])
    assert out["komponen"] == "tabel_mk@1"          # upper-case #0066FF still reads as @1's default blue
    assert out is element


# ---------- unit tests for the smaller helpers ----------

def test_strokes_expands_a_stroked_box_into_its_four_edges():
    graphic = [
        {"op": "rule", "x": 5.0, "y": 5.0, "w": 10.0, "h": 0.0, "width": 0.3, "dir": "h"},
        {"op": "box", "x": 0.0, "y": 0.0, "w": 20.0, "h": 10.0, "width": 0.4, "stroke": True},
        {"op": "box", "x": 0.0, "y": 0.0, "w": 20.0, "h": 10.0, "width": 0.4, "stroke": False},
    ]
    out = mk2.strokes(graphic)
    assert out[0] == graphic[0]
    assert len(out) == 5            # the one rule + the stroked box's 4 edges
    edges = {(e["dir"], e["x"], e["y"], e["w"], e["h"]) for e in out[1:]}
    assert edges == {
        ("h", 0.0, 0.0, 20.0, 0.0), ("h", 0.0, 10.0, 20.0, 0.0),
        ("v", 0.0, 0.0, 0.0, 10.0), ("v", 20.0, 0.0, 0.0, 10.0)}


def test_header_height_mm_matches_pdfspec_tabelmk2s_own_measurement():
    header = [["AB"]]
    blok = [{"x": 10.0, "kolom": [30.0]}]
    face_id, face_en = ["Arial", "", 9.0], ["Arial", "", 8.0]
    assert mk2.header_height_mm(header, blok, face_id, face_en) == 4.2


def test_zone_reads_the_header_band_from_full_width_rules_and_moves_the_block():
    x0mm, x1mm = 10.0, 100.0
    block = mk2.BlockPage(page=1, cols=[(x0mm * PT, x1mm * PT)], header_top=55 * PT, header_bottom=60 * PT,
                          courses=[mk2.Course(top=70 * PT, bottom=80 * PT, cells=[[]])], cells=[])
    rules = [_rule(x0mm, 50, x1mm, 50), _rule(x0mm, 65, x1mm, 65)]
    facts = mk2.Facts(pages=[[block]], rules={1: rules})
    zone = mk2._zone(facts)
    assert zone["pertama"] == (50.0, 15.0)
    assert (block.header_top, block.header_bottom) == (50 * PT, 65 * PT)
