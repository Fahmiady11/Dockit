"""F5d (spec 2026-09-30): layout accuracy of `--target spec` -- a prose
column wide enough not to wrap where the source did not (item 4) and its
neighbour's alignment measured on the new edge (E1), one face per body
column (`font_kolom`, items 5-6), a block footer inside the last block
(`footer`, TP-3), `tabel_daftar` alignment and face per column (item 7,
E2), and a word's own baseline (TP-9). Synthetic fixtures only."""

import json

import pytest
from pypdf import PdfReader

from dockit.codegen import ops, spec
from dockit.codegen.spec import mk2, units
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures as F
from tests.spec_helpers import render, validate

PT = units.PT_PER_MM


def _build(tmp_path, maker, jenis="transkrip", **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis=jenis)


def _render(tmp_path, result) -> PdfReader:
    recipe, data = tmp_path / "resep.json", tmp_path / "data.json"
    recipe.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    data.write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    checked = validate(recipe)
    assert checked.stdout == "VALID\n", checked.stdout
    assert render(recipe, data, tmp_path / "out.pdf") == 0
    return PdfReader(str(tmp_path / "out.pdf"))


# ---------- item 4 + E1: a prose column the engine would wrap ----------

def _line(x0, x1, top=60.0):
    return mk2.Line(text="x" * 5, x0=x0 * PT, x1=x1 * PT, top=top * PT, bottom=(top + 3) * PT, size=9.0)


def _two_columns(*, name_x1=85.0, next_x0=87.2, rules=()):
    """One block, a name column 35.6-80.9mm (ingest's gutter midpoint) and a
    grade column 80.9-95.5mm; one name line runs on to `name_x1`, the grade
    column's text starts at `next_x0`."""
    cols = [(35.6 * PT, 80.9 * PT), (80.9 * PT, 95.5 * PT)]
    courses = [mk2.Course(top=59 * PT, bottom=64 * PT, cells=[[_line(38.0, 60.0, 60)], [_line(90.7, 92.3, 60)]]),
               mk2.Course(top=64 * PT, bottom=69 * PT, cells=[[_line(38.0, name_x1, 65)], [_line(next_x0, 92.3, 65)]])]
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=59 * PT, courses=courses)
    return mk2.Facts(pages=[[block]], rules={1: list(rules)})


def test_a_prose_column_gets_room_up_to_the_next_columns_text():
    blok = [{"x": 35.6, "kolom": [45.3, 14.6]}]
    facts = mk2._widen_prose(_two_columns(), blok, ["L", "C"])
    assert blok == [{"x": 35.6, "kolom": [50.6, 9.3]}]            # 86.2 = 87.2 - CMARGIN
    assert facts.pages[0][0].cols[0][1] == pytest.approx(86.2 * PT)
    assert facts.pages[0][0].cols[1][0] == pytest.approx(86.2 * PT)


def test_a_column_that_already_fits_or_is_not_left_aligned_is_left_alone():
    for facts, align in ((_two_columns(name_x1=78.0), ["L", "C"]), (_two_columns(), ["C", "C"])):
        blok = [{"x": 35.6, "kolom": [45.3, 14.6]}]
        assert mk2._widen_prose(facts, blok, align) is facts
        assert blok == [{"x": 35.6, "kolom": [45.3, 14.6]}]


def test_a_source_rule_on_the_edge_keeps_the_column():
    rule = {"op": "rule", "x": 80.9 * PT, "y": 59 * PT, "w": 0.2, "h": 10 * PT, "width": 0.57, "dir": "v"}
    blok = [{"x": 35.6, "kolom": [45.3, 14.6]}]
    facts = _two_columns(rules=[rule])
    assert mk2._widen_prose(facts, blok, ["L", "C"]) is facts
    assert blok == [{"x": 35.6, "kolom": [45.3, 14.6]}]


def test_the_long_names_fit_and_the_grade_column_is_centred(tmp_path):
    """example7's shape: rules only over/under the header and under the body.
    Before F5d the name column ended on ingest's gutter midpoint (60.3mm, the
    engine wraps at 58.3 < 59.6) and the SKS column read `L` against it."""
    tm = _build(tmp_path, F.make_mk2_long_names_pdf).recipe["tabel_mk"]
    kolom = tm["blok"][0]["kolom"]
    assert kolom[2:4] == [73.7, 10.3]
    assert kolom[2] - 2 * units.CMARGIN_MM >= 59.6            # the long name's own width
    assert round(sum(kolom), 1) == 140.0                      # the table keeps its width
    assert tm["align"][3] == "C"                              # E1: the SKS values sit centred


def test_the_long_names_render_on_one_line(tmp_path):
    result = _build(tmp_path, F.make_mk2_long_names_pdf)
    text = _render(tmp_path, result).pages[0].extract_text()
    assert text.count(F.LONG_NAME) == 2


def test_a_centred_ragged_neighbour_stays_centred_so_the_edge_does_not_move():
    """Widening would put the grade column's leftmost text 1mm inside its cell
    and read the ragged, centred values as L (align_of): the edge stays."""
    cols = [(35.6 * PT, 80.9 * PT), (80.9 * PT, 100.0 * PT)]
    courses = [mk2.Course(top=59 * PT, bottom=64 * PT, cells=[[_line(38.0, 60.0, 60)], [_line(89.0, 91.0, 60)]]),
               mk2.Course(top=64 * PT, bottom=69 * PT, cells=[[_line(38.0, 85.0, 65)], [_line(88.0, 92.0, 65)]]),
               mk2.Course(top=69 * PT, bottom=74 * PT, cells=[[_line(38.0, 60.0, 70)], [_line(89.0, 91.0, 70)]])]
    block = mk2.BlockPage(page=1, cols=cols, header_top=50 * PT, header_bottom=59 * PT, courses=courses)
    # at 80.9 the grades read C; with the edge moved to 87 (88 - CMARGIN) they would read L
    assert mk2.align_of([(89 * PT, 91 * PT, 80.9 * PT, 100 * PT), (88 * PT, 92 * PT, 80.9 * PT, 100 * PT)]) == "C"
    assert mk2.align_of([(89 * PT, 91 * PT, 87 * PT, 100 * PT), (88 * PT, 92 * PT, 87 * PT, 100 * PT)]) == "L"
    facts = mk2.Facts(pages=[[block]], rules={1: []})
    blok = [{"x": 35.6, "kolom": [45.3, 19.1]}]
    assert mk2._widen_prose(facts, blok, ["L", "C"]) is facts
    assert blok == [{"x": 35.6, "kolom": [45.3, 19.1]}]


def test_a_source_rule_on_the_edge_in_the_header_only_keeps_the_column():
    rule = {"op": "rule", "x": 80.9 * PT, "y": 50 * PT, "w": 0.2, "h": 9 * PT, "width": 0.57, "dir": "v"}
    blok = [{"x": 35.6, "kolom": [45.3, 14.6]}]
    facts = _two_columns(rules=[rule])
    assert mk2._widen_prose(facts, blok, ["L", "C"]) is facts
    assert blok == [{"x": 35.6, "kolom": [45.3, 14.6]}]


# ---------- item 7: tabel_daftar alignment per column ----------

def _daftar(result) -> dict:
    return next(e for e in spec._recipe_elements(result.recipe) if e["tipe"] == "tabel_daftar")


def test_a_legend_column_set_left_is_align_l_and_a_centred_one_writes_nothing(tmp_path):
    kolom = _daftar(_build(tmp_path, F.make_legend_left_pdf))["kolom"]
    assert kolom[1]["align"] == "L"
    assert "align" not in kolom[0]          # SKEMA-v2 kolom_daftar: default C


def test_a_legend_of_centred_columns_is_unchanged(tmp_path):
    for element in (e for e in spec._recipe_elements(_build(tmp_path, F.make_legends_pdf).recipe)
                    if e["tipe"] == "tabel_daftar"):
        assert all("align" not in k for k in element["kolom"])


def test_the_left_aligned_predicates_render_at_the_cell_margin(tmp_path):
    import pdfplumber
    result = _build(tmp_path, F.make_legend_left_pdf)
    element = _daftar(result)
    _render(tmp_path, result)
    with pdfplumber.open(tmp_path / "out.pdf") as pdf:
        words = [w for w in pdf.pages[0].extract_words() if w["text"] == "Dengan"]
    x_cell = element["x"] + element["kolom"][0]["w"]
    assert words and abs(words[0]["x0"] / PT - (x_cell + units.CMARGIN_MM)) < 0.3


# ---------- items 5-6: one face per body column (font_kolom) ----------

def test_an_italic_body_column_is_font_kolom(tmp_path):
    """example2: the EN course names are a column of their own, set italic;
    before F5d the table's one upright font_isi drew them upright."""
    tm = _build(tmp_path, F.make_mk2_column_faces_pdf, faces={2: ("I", 9)}).recipe["tabel_mk"]
    assert tm["font_kolom"] == [None, None, ["Arial", "I", 9.0], None, None, None]
    assert tm["font_isi"] == ["Arial", "", 9.0]


def test_a_bigger_name_column_is_font_kolom_and_font_isi_fits_the_rest(tmp_path):
    """The Transkrip Akademik: names 7pt among 6pt cells -- the pooled face was
    the 6pt one for every column."""
    tm = _build(tmp_path, F.make_mk2_column_faces_pdf, faces={2: ("", 11)}).recipe["tabel_mk"]
    assert tm["font_kolom"] == [None, None, ["Arial", "", 11.0], None, None, None]
    assert tm["font_isi"] == ["Arial", "", 9.0]


def test_a_one_face_table_writes_no_font_kolom(tmp_path):
    assert "font_kolom" not in _build(tmp_path, F.make_mk2_column_faces_pdf).recipe["tabel_mk"]


def test_an_italic_column_of_an_unruled_table_is_font_kolom(tmp_path):
    tm = _build(tmp_path, F.make_unruled_column_face_pdf).recipe["tabel_mk"]
    assert tm["font_kolom"] == [None, None, None, None, ["Arial", "I", 9.0], None, None]


def test_the_italic_column_renders_italic(tmp_path):
    import pdfplumber
    result = _build(tmp_path, F.make_mk2_column_faces_pdf, faces={2: ("I", 9)})
    _render(tmp_path, result)
    with pdfplumber.open(tmp_path / "out.pdf") as pdf:
        words = pdf.pages[0].extract_words(extra_attrs=["fontname"])
    italic = [w for w in words if w["text"] == "Kuliah" and "Oblique" in w["fontname"]]
    codes = [w for w in words if w["text"].startswith("MK1")]
    assert len(italic) == 12                      # every course name; the heading stays bold
    assert len(codes) == 12 and not any("Oblique" in w["fontname"] for w in codes)


def _recipe(tmp_path, **kw):
    return _build(tmp_path, F.make_mk2_column_faces_pdf, **kw).recipe


def test_a_column_face_within_rounding_of_the_rest_writes_no_font_kolom(tmp_path):
    """8.96pt beside 9.0pt. Ingest already rounds the size to 0.1, so this is
    one source face; it pins that a one-face table is the same recipe."""
    base = _recipe(tmp_path / "a")
    near = _recipe(tmp_path / "b", faces={2: ("", 8.96)})
    assert "font_kolom" not in near["tabel_mk"]
    assert near["tabel_mk"]["komponen"] == base["tabel_mk"]["komponen"]
    assert json.dumps(near["tabel_mk"]["font_isi"]) == json.dumps(base["tabel_mk"]["font_isi"])
    assert json.dumps(near["tabel_mk"], sort_keys=True) == json.dumps(base["tabel_mk"], sort_keys=True)


def test_a_stacked_en_line_is_not_a_column_face(tmp_path):
    """The name column's italic EN lines are font_en's: the name column gets no
    font_kolom entry, font_en is as without the other column's face."""
    base = _recipe(tmp_path / "a", en_colour=(0, 0, 0), row_h=8.0)
    tm = _recipe(tmp_path / "b", en_colour=(0, 0, 0), row_h=8.0, faces={4: ("I", 9)})["tabel_mk"]
    assert tm["font_kolom"][2] is None
    assert tm["font_kolom"][4] == ["Arial", "I", 9.0]
    assert tm["font_en"] == base["tabel_mk"]["font_en"]


def test_two_source_families_of_one_recipe_family_write_no_font_kolom():
    """An unruled column set in a family the recipe maps to the same Arial as
    the rest: no font_kolom, and the element is the one without that column."""
    from dockit.codegen.spec import kosakata, tabel_runs
    from tests.test_codegen_spec_fixG import _acuan_runs

    def element(family):
        runs = [dict(r, family=family) if r["x"] == 352.5 else r for r in _acuan_runs()]
        table = tabel_runs.detect({1: runs}, kosakata=kosakata.load("transkrip"),
                                  page_height_mm=297.0, warnings=[])
        return mk2.upgrade(table.element, table.facts, warnings=[])

    out, base = element("verdana"), element("helvetica")
    assert "font_kolom" not in out
    assert out == base


# ---------- item 7 + E2: tabel_daftar face and heading alignment per column ----------

def test_a_legend_column_in_another_face_is_kolom_font_and_its_heading_align(tmp_path):
    """tes6: the table face is the first body cell's (a bold range); the
    predicate column is regular, and its heading left-aligned."""
    element = _daftar(_build(tmp_path, F.make_legend_left_pdf))
    assert element["font"] == ["Arial", "B", 8.0]
    assert element["kolom"][1]["font"] == ["Arial", "", 8.0]
    assert element["kolom"][1]["align_header"] == "L"
    assert "font" not in element["kolom"][0] and "align_header" not in element["kolom"][0]


def test_a_one_face_centred_legend_writes_neither(tmp_path):
    for element in (e for e in spec._recipe_elements(_build(tmp_path, F.make_legends_pdf).recipe)
                    if e["tipe"] == "tabel_daftar"):
        assert all("font" not in k and "align_header" not in k for k in element["kolom"])


def test_the_predicates_render_regular_under_a_left_heading(tmp_path):
    import pdfplumber
    result = _build(tmp_path, F.make_legend_left_pdf)
    element = _daftar(result)
    _render(tmp_path, result)
    with pdfplumber.open(tmp_path / "out.pdf") as pdf:
        words = pdf.pages[0].extract_words(extra_attrs=["fontname"])
    pujian = [w for w in words if w["text"] == "Pujian"]
    heading = [w for w in words if w["text"] == "Predikat"]
    assert pujian and "Bold" not in pujian[0]["fontname"]
    x_cell = element["x"] + element["kolom"][0]["w"]
    assert heading and abs(heading[0]["x0"] / PT - (x_cell + units.CMARGIN_MM)) < 0.3


# ---------- TP-3: the last block's own footer rows (tabel_mk@2 footer) ----------

def test_the_right_blocks_label_value_rows_are_its_footer(tmp_path):
    result = _build(tmp_path, F.make_two_block_uneven_footer_pdf, n=5)
    tm = result.recipe["tabel_mk"]
    assert tm["komponen"] == "tabel_mk@2"
    assert tm["footer"] == {
        "baris": [{"tinggi": 8.2, "sel": [{"isi": "Jumlah SKS", "dari": 0, "sampai": 1},
                                          {"isi": "24", "dari": 2, "sampai": 3, "align": "C"}]},
                  {"tinggi": 8.2, "sel": [{"isi": "IPK", "dari": 0, "sampai": 1},
                                          {"isi": "3.25", "dari": 2, "sampai": 3, "align": "C"}]}],
        "font": ["Arial", "B", 9.0], "garis": True}
    penutup = json.dumps(result.recipe["penutup"])
    assert "Jumlah SKS" not in penutup and "Keterangan" in penutup
    # what the footer draws is not drawn again as penutup lines, and the penutup starts under it:
    # its base is the source footer's bottom (the rule closing the IPK row, y 0), the note 1.2 mm
    # under that rule as in the source (+ cell padding), nothing above the footer bottom
    elemen = result.recipe["penutup"]["elemen"]
    assert result.recipe["penutup"].get("jarak") == 0.0
    assert elemen[0] == {"tipe": "garis", "x1": 12.0, "y1": 0.0, "x2": 188.0, "y2": 0.0}
    note = next(e for e in elemen if e["tipe"] == "teks")
    assert note["isi"].startswith("Keterangan") and note["y"] == 1.4
    assert all(min(e.get("y", 0), e.get("y1", 0), e.get("y2", 0)) >= 0 for e in elemen)
    assert not any("clamped" in w for w in result.warnings)


def test_a_one_cell_footer_row_stays_penutup(tmp_path):
    """A merged `label : value` line (C5's gap), a note or a judul_ta is one
    cell: it stays penutup, where text.elements keeps its inner layout."""
    result = _build(tmp_path, F.make_label_value_gap_pdf)
    assert "footer" not in result.recipe["tabel_mk"]
    assert "Jumlah SKS" in json.dumps(result.recipe["penutup"])


def test_the_footer_renders_inside_the_right_block_under_its_last_course(tmp_path):
    import pdfplumber
    result = _build(tmp_path, F.make_two_block_uneven_footer_pdf, n=5)
    _render(tmp_path, result)
    right_x = result.recipe["tabel_mk"]["blok"][1]["x"]
    with pdfplumber.open(tmp_path / "out.pdf") as pdf:
        words = pdf.pages[0].extract_words()
    label = [w for w in words if w["text"] == "IPK"]
    last_right = max((w for w in words if w["text"].startswith("MK1") and w["x0"] / PT >= right_x),
                     key=lambda w: w["top"])
    left_last = max((w for w in words if w["text"].startswith("MK1") and w["x0"] / PT < right_x),
                    key=lambda w: w["top"])
    assert len(label) == 1 and label[0]["x0"] / PT >= right_x
    assert last_right["top"] < label[0]["top"] <= left_last["bottom"] + 8.2 * PT


def _footer_element(tinggi, *, h_baris_min=None, header_lanjutan=None):
    element = {"y_pertama": 50.0, "y_lanjutan": 20.0, "h_header": 8.0,
               "batas_y": {"pertama": 250.0, "lanjutan": 270.0},
               "blok": [{"x": 10.0}, {"x": 110.0, "geser_y": {"pertama": 2.0}}],
               "footer": {"baris": [{"tinggi": t, "sel": []} for t in tinggi]}}
    if h_baris_min is not None:
        element["h_baris_min"] = h_baris_min
    if header_lanjutan is not None:
        element["header_lanjutan"] = header_lanjutan
    return element


def test_footer_overflow_mirrors_the_validators_body_space_rule():
    # body space: pertama 250 - (50 + 2 + 8) = 190; lanjutan 270 - (20 + 8) = 242
    assert mk2.footer_overflow({"y_pertama": 50.0}) is None
    assert mk2.footer_overflow(_footer_element([95.0, 95.0])) is None
    assert mk2.footer_overflow(_footer_element([95.0, 90.0], h_baris_min=5.0)) is None
    assert "pertama" in mk2.footer_overflow(_footer_element([95.0, 90.0], h_baris_min=5.1))
    # without a repeated header the lanjutan page has more room; pertama still decides
    assert mk2.footer_overflow(_footer_element([191.0], header_lanjutan=False)) is not None
    element = _footer_element([200.0])
    element["batas_y"]["pertama"] = 270.0      # pertama 210, lanjutan 242 - fits both
    assert mk2.footer_overflow(element) is None
    element["y_lanjutan"] = 70.0               # lanjutan 270 - 78 = 192
    assert "lanjutan" in mk2.footer_overflow(element)


def test_a_footer_the_validator_would_reject_stays_penutup(tmp_path, monkeypatch):
    """A block footer taller than a page's body space (Σ tinggi + h_baris_min,
    PdfSpecValidator's F5d rule) is not emitted: the rows stay penutup, with
    a warning, and the recipe validates."""
    from dockit.codegen.spec import tabel
    real = tabel.block_footer

    def tall(mk, warnings):
        footer, cells = real(mk, warnings)
        if footer is not None:
            footer = dict(footer, baris=[dict(b, tinggi=150.0) for b in footer["baris"]])
        return footer, cells

    plain = _build(tmp_path / "a", F.make_two_block_uneven_footer_pdf, n=5)
    monkeypatch.setattr(tabel, "block_footer", tall)
    result = _build(tmp_path / "b", F.make_two_block_uneven_footer_pdf, n=5)
    assert "footer" not in result.recipe["tabel_mk"]
    assert "Jumlah SKS" in json.dumps(result.recipe["penutup"])
    assert any(w.startswith("tabel_mk: footer blok") and "penutup" in w for w in result.warnings)
    # the fallback is the recipe as it was before TP-3 (the plain build less its footer)
    monkeypatch.setattr(tabel, "block_footer", lambda mk, warnings: (None, []))
    before = _build(tmp_path / "c", F.make_two_block_uneven_footer_pdf, n=5)
    assert result.recipe == before.recipe and "footer" in plain.recipe["tabel_mk"]
    _render(tmp_path / "b", result)


# ---------- review fix round 1: block_footer's scan ----------

def _footer_mk(rows):
    """A fake MkTable: last block columns at x 100/120/140/160/180 pt; `rows`
    is a list of rows, each a list of (x0, x1, text[, dy]) cells at its top
    (+ dy pt)."""
    from types import SimpleNamespace
    from dockit.codegen.spec import tabel
    cells = []
    for k, row in enumerate(rows):
        for x0, x1, text, *dy in row:
            top = 300.0 + 20.0 * k + sum(dy)
            run = {"text": text, "font": {"family": "Arial", "bold": True, "italic": False, "size": 9.0},
                   "words": [[x0 + 2.0, x0 + 12.0]]}
            record = {"runs": [run], "bbox": [x0 + 2.0, top + 2.0, x0 + 12.0, top + 12.0]}
            cells.append({"bbox": [x0, top, x1, top + 20.0], "line_records": [record]})
    page = SimpleNamespace(page=1, cols=[(100.0, 120.0), (120.0, 140.0), (140.0, 160.0), (160.0, 180.0)])
    mk = tabel.MkTable(element={}, members=[], sample=[], footer_cells=cells)
    mk.facts = SimpleNamespace(pages=[[page]], rules={1: []})
    return tabel, mk


def test_a_note_across_the_table_ends_the_block_footer():
    """A full-width note between two qualifying rows: only the first row is
    the block footer (contiguous); the note and the row under it stay penutup."""
    tabel, mk = _footer_mk([[(100.0, 140.0, "Jumlah"), (140.0, 180.0, "24")],
                            [(10.0, 180.0, "Catatan")],
                            [(100.0, 140.0, "IPK"), (140.0, 180.0, "3.25")]])
    warnings: list[str] = []
    footer, taken = tabel.block_footer(mk, warnings)
    assert [[s["isi"] for s in b["sel"]] for b in footer["baris"]] == [["Jumlah", "24"]]
    assert [c["line_records"][0]["runs"][0]["text"] for c in taken] == ["Jumlah", "24"]
    assert any("menjangkau keluar blok" in w for w in warnings)


def test_another_blocks_cell_beside_a_footer_row_does_not_end_it():
    """A cell wholly in another block (its own total, at the same top) is no
    part of the scan: both right-block rows are the footer, that cell stays penutup."""
    tabel, mk = _footer_mk([[(100.0, 140.0, "Jumlah"), (140.0, 180.0, "24")],
                            [(20.0, 60.0, "Total"), (100.0, 140.0, "IPK"), (140.0, 180.0, "3.25")]])
    footer, taken = tabel.block_footer(mk, [])
    assert [[s["isi"] for s in b["sel"]] for b in footer["baris"]] == [["Jumlah", "24"], ["IPK", "3.25"]]
    assert "Total" not in [c["line_records"][0]["runs"][0]["text"] for c in taken]


def test_overlapping_footer_cells_end_the_block_footer_with_a_warning():
    """Two cells of one row on the same column (PdfSpecValidator::footerMk
    rejects an overlap): that row and those under it stay penutup."""
    tabel, mk = _footer_mk([[(100.0, 140.0, "Jumlah"), (140.0, 180.0, "24")],
                            [(100.0, 140.0, "IPK"), (120.0, 180.0, "3.25")]])
    warnings: list[str] = []
    footer, taken = tabel.block_footer(mk, warnings)
    assert [[s["isi"] for s in b["sel"]] for b in footer["baris"]] == [["Jumlah", "24"]]
    assert len(taken) == 2
    assert any("sel bertumpuk" in w for w in warnings)
    tabel, mk = _footer_mk([[(100.0, 140.0, "IPK"), (120.0, 180.0, "3.25")]])
    assert tabel.block_footer(mk, []) == (None, [])


def test_a_footer_row_whose_cells_tops_differ_slightly_stays_in_x_order():
    """Review round 2: a label 0.3 pt lower than its value (within
    EDGE_TOL_PT) is one row; its cells in x order -- no false overlap."""
    tabel, mk = _footer_mk([[(100.0, 140.0, "Jumlah", 0.3), (140.0, 180.0, "24")],
                            [(100.0, 140.0, "IPK", 0.3), (140.0, 180.0, "3.25")]])
    warnings: list[str] = []
    footer, taken = tabel.block_footer(mk, warnings)
    assert footer is not None
    assert [[(s["isi"], s["dari"], s["sampai"]) for s in b["sel"]] for b in footer["baris"]] == [
        [("Jumlah", 0, 1), ("24", 2, 3)], [("IPK", 0, 1), ("3.25", 2, 3)]]
    assert len(taken) == 4 and not any("bertumpuk" in w for w in warnings)


def test_a_closing_note_under_the_footer_gives_no_warning():
    """TA shape: the block's footer rows, then a note across the table with
    nothing qualifying under it -- the normal case, no warning (warnings reach
    the recipe report); content left out (note between rows) still warns."""
    tabel, mk = _footer_mk([[(100.0, 140.0, "Jumlah"), (140.0, 180.0, "24")],
                            [(100.0, 140.0, "IPK"), (140.0, 180.0, "3.25")],
                            [(10.0, 180.0, "Catatan")]])
    warnings: list[str] = []
    footer, taken = tabel.block_footer(mk, warnings)
    assert len(footer["baris"]) == 2 and len(taken) == 4
    assert not any("menjangkau keluar blok" in w for w in warnings)


# ---------- TP-9: a word's own baseline ----------

def _lines_json(tmp_path, maker) -> list[dict]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf"), tmp_path / "dp")
    return json.loads((tmp_path / "dp" / "pages" / "0001.lines.json").read_text(encoding="utf-8"))


def _line_with(lines, text) -> list[dict]:
    return [line for line in lines if text in " ".join(r["text"] for r in line["runs"])]


def test_a_signature_line_joined_to_a_row_keeps_its_own_baseline(tmp_path):
    """The Transkrip Akademik: the date line 2.84pt above the PREDIKAT row is
    still the SAME `_lines` line (LINE_TOLERANCE unchanged), but its words
    carry their own baseline; every other line writes no `baselines`."""
    lines = _lines_json(tmp_path, F.make_ttd_beside_row_pdf)
    joined = _line_with(lines, "PREDIKAT")
    assert len(joined) == 1
    run = joined[0]["runs"][0]
    assert run["text"] == "PREDIKAT : Sangat Memuaskan Kota Contoh, 1 Januari 2026"
    predikat, kota = run["baselines"][0], run["baselines"][4]
    assert run["baselines"] == [predikat] * 4 + [kota] * 5
    assert predikat - kota == pytest.approx(2.84, abs=0.02)
    assert not any("baselines" in r for line in lines if line is not joined[0] for r in line["runs"])


def test_the_reportlab_value_stays_on_its_labels_line(tmp_path):
    """tes2's shape, the reason LINE_TOLERANCE is 4.1pt: still one line, the
    label and its value 3.94pt apart each on their own baseline."""
    lines = _lines_json(tmp_path, F.make_reportlab_pair_pdf)
    pair = _line_with(lines, "Tanggal Lahir")
    assert len(pair) == 1 and pair[0]["runs"][0]["text"] == "Tanggal Lahir 1 Januari 2000"
    bases = pair[0]["runs"][0]["baselines"]
    assert bases[2] - bases[0] == pytest.approx(3.94, abs=0.05)


def test_a_run_is_cut_where_its_words_baselines_part():
    """Words close together (no gap cut) on two baselines: two pieces, each
    on its own; without `baselines`, one piece as before."""
    words = [[10.0, 30.0], [32.0, 50.0], [52.0, 70.0]]
    pieces = ops._run_pieces("a b c", words, 0, None, 2.5, baselines=[100.0, 100.0, 97.2])
    assert [(p[0], p[6]) for p in pieces] == [("a b", 100.0), ("c", 97.2)]
    assert [(p[0], p[6]) for p in ops._run_pieces("a b c", words, 0, None, 2.5)] == [("a b c", None)]


def test_each_piece_stands_on_its_own_baseline_at_its_own_size(tmp_path):
    from dockit.codegen import common
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(F.make_ttd_beside_row_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    lines = json.loads((tmp_path / "dp" / "pages" / "0001.lines.json").read_text(encoding="utf-8"))
    predikat, kota = _line_with(lines, "PREDIKAT")[0]["runs"][0]["baselines"][3:5]
    runs = {op["text"]: op for op in common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
            ["pages"][0]["ops"] if op["op"] == "run"}
    assert runs["PREDIKAT : Sangat Memuaskan"]["baseline"] == predikat
    assert runs["Kota Contoh, 1 Januari 2026"]["baseline"] == kota
    assert runs["Kota Contoh, 1 Januari 2026"]["size"] == 10.0


def test_the_date_line_stands_a_pitch_above_the_next_signature_line(tmp_path):
    """Before F5d the date line stood on the PREDIKAT row's baseline, 1mm low,
    against the next signature line 3mm under it."""
    result = _build(tmp_path, F.make_ttd_beside_row_pdf)
    teks = {e["isi"]: e for e in spec._recipe_elements(result.recipe) if e["tipe"] == "teks"}
    date, ketua = teks["Kota Contoh, 1 Januari 2026"], teks["Ketua Program Studi"]
    assert ketua["y"] - date["y"] == pytest.approx(3.0, abs=0.15)
    assert date["y"] < teks["PREDIKAT : Sangat Memuaskan"]["y"]
    assert date["font"] == ["Arial", "", 10.0]


# ---------- FT-1: a footer label indented inside its merged cell ----------

def test_an_indented_footer_label_stays_penutup_at_its_source_x(tmp_path):
    """FT-1: the label sits at an inner column edge of its merged cell; no
    L/C/R in the cell draws it there (the engine would print it at the cell's
    left edge), so the row stays penutup, where the label keeps its x."""
    import pdfplumber
    result = _build(tmp_path, F.make_one_block_indented_footer_pdf)
    assert "footer" not in result.recipe["tabel_mk"]
    label = [e for e in result.recipe["penutup"]["elemen"] if e.get("isi") == "Jumlah"]
    with pdfplumber.open(tmp_path / "t.pdf") as pdf:
        source = [w for w in pdf.pages[0].extract_words() if w["text"] == "Jumlah"][0]
    assert len(label) == 1 and abs(label[0]["x"] + units.CMARGIN_MM - source["x0"] / PT) < 0.5
    _render(tmp_path, result)


def test_a_footer_row_with_an_empty_cell_is_still_footer():
    """FT-1 fix: an empty cell (no text to place) does not end the scan."""
    tabel, mk = _footer_mk([[(100.0, 140.0, "Jumlah"), (140.0, 160.0, "24"), (160.0, 180.0, "")]])
    mk.footer_cells[-1]["line_records"] = []
    footer, taken = tabel.block_footer(mk, [])
    assert footer is not None and [s["isi"] for s in footer["baris"][0]["sel"]] == ["Jumlah", "24", ""]


def test_a_footer_label_on_its_cells_edge_is_still_footer(tmp_path):
    result = _build(tmp_path, F.make_one_block_indented_footer_pdf, indent=False)
    footer = result.recipe["tabel_mk"]["footer"]
    assert [(s["isi"], s["dari"], s["sampai"], s.get("align", "L")) for s in footer["baris"][0]["sel"]] == [
        ("Jumlah", 0, 1, "L"), ("24", 2, 2, "C"), ("418", 3, 3, "C")]
    _render(tmp_path, result)
