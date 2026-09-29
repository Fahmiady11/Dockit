"""F4c (spec 2026-09-29): a word's own colour survives into `--target spec`
when the words of one run change colour -- the owner's notes H22-1 (a grey
letterhead line with two blue values), E4-3 (biodata values red, labels
black) and E4-5 (IPK/predikat values red). Ingest records it per word
(`lines.json` `colors`), `ops._run_pieces` carries it per piece
(`piece_color`, read by the spec target only), and `teks`, `teks_ganda`,
`biodata` and `rekap` write it. Synthetic fixtures only."""

import json

import pdfplumber

from dockit.codegen import ops, spec
from dockit.codegen.spec import biodata, penutup, text, versi
from dockit.docpack import DocPack
from dockit.ingest import fonts, ingest
from tests import spec_fixtures as F
from tests.spec_helpers import cell, record, render, run, run_on, validate

GREY, LINK_BLUE, RED = "#333333", "#4288ca", "#cc0000"
KOP = "Website: www.contoh.ac.id e-Mail: info@contoh.ac.id Telepon: (021) 000000"


def _build(tmp_path, maker):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf"), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis="transkrip")


def _elements(result):
    return list(spec._recipe_elements(result.recipe))


def _by_isi(result) -> dict:
    return {e["isi"]: e for e in _elements(result) if e["tipe"] == "teks"}


# ---------- ops: colour stretches per piece ----------

def test_colour_spans_cut_where_the_colour_changes():
    tokens = ["Website:", "www.contoh.ac.id", "e-Mail:", "info@contoh.ac.id"]
    assert ops.colour_spans(tokens, [GREY, GREY, GREY, LINK_BLUE]) == [
        ["Website: www.contoh.ac.id e-Mail:", GREY], ["info@contoh.ac.id", LINK_BLUE]]
    assert ops.colour_spans(["a", "b"], [RED, RED]) == [["a b", RED]]


def test_an_unmeasured_word_joins_its_neighbours_stretch():
    assert ops.colour_spans(["a", "b", "c"], [RED, None, GREY]) == [["a b", RED], ["c", GREY]]
    assert ops.colour_spans(["a", "b", "c"], [None, RED, GREY]) == [["a b", RED], ["c", GREY]]
    assert ops.colour_spans(["a", "b"], [None, None]) == [["a b", None]]


def _line(colors=None):
    """One biodata-shaped line, 'Nama : Contoh Satu', in one run."""
    run_ = {"text": "Nama : Contoh Satu", "words": [[30.0, 52.0], [150.0, 153.0],
                                                   [160.0, 195.0], [197.0, 215.0]],
            "font": {"name": "Helvetica", "family": "Helvetica", "size": 9.0,
                     "bold": False, "italic": False, "color": "#000000"}}
    if colors is not None:
        run_["colors"] = colors
    return {"block": "b1", "bbox": [30.0, 100.0, 215.0, 110.0], "baseline": 108.0, "runs": [run_]}


def _ops(lines):
    built, _ = ops._line_runs(lines, {"b1": {"id": "b1", "role": "body"}}, 1)
    return built


def test_pieces_carry_their_colours_and_are_otherwise_unchanged():
    """Two lines so the colon is a column (`_colon_shift`): each run is dealt
    into label / ':' / value. The ops without `colors` are the ops with
    them, minus `piece_color` -- the PHP targets read the same stream."""
    second = _line()
    second["bbox"] = [30.0, 120.0, 215.0, 130.0]
    second["baseline"] = 128.0
    plain = _ops([_line(), second])
    colours = ["#000000", "#000000", RED, RED]
    coloured_second = _line(colours)
    coloured_second["bbox"], coloured_second["baseline"] = second["bbox"], second["baseline"]
    coloured = _ops([_line(colours), coloured_second])
    assert [op["text"] for op in coloured[:3]] == ["Nama", ":", "Contoh Satu"]
    assert [op["piece_color"] for op in coloured[:3]] == [
        [["Nama", "#000000"]], [[":", "#000000"]], [["Contoh Satu", RED]]]
    assert [{k: v for k, v in op.items() if k != "piece_color"} for op in coloured] == plain
    assert all("piece_color" not in op for op in plain)


def test_colours_not_parallel_to_the_words_are_ignored():
    """A docpack written by some other rule (three colours for four words)
    must not colour the wrong words: the op is the one without colours."""
    assert _ops([_line(["#000000", RED, RED])]) == _ops([_line()])


def test_a_dealt_table_cell_keeps_its_own_words_colours():
    run_ = {"text": "Jumlah SKS 24", "words": [[10.0, 40.0], [42.0, 60.0], [150.0, 160.0]],
            "font": {"name": "Helvetica", "size": 9.0, "color": "#000000"},
            "colors": ["#000000", "#000000", RED]}
    cell_ = {"bbox": [5.0, 0.0, 170.0, 12.0], "line_records": [{"bbox": [10.0, 2.0, 160.0, 11.0],
                                                             "runs": [run_]}]}
    pieces = ops._deal_cell(cell_, "Jumlah SKS 24", [(2, 100.0)], 170.0)
    runs = [piece[1]["line_records"][0]["runs"][0] for piece in pieces]
    assert [(r["text"], r["colors"]) for r in runs] == [("Jumlah SKS", ["#000000", "#000000"]),
                                                        ("24", [RED])]


def test_a_misaligned_colours_list_is_dropped_from_both_dealt_pieces():
    run_ = {"text": "Jumlah SKS 24 sks", "words": [[10.0, 40.0], [42.0, 60.0], [150.0, 160.0],
                                                  [162.0, 170.0]],
            "font": {"name": "Helvetica", "size": 9.0, "color": "#000000"},
            "colors": ["#000000", RED, RED]}
    cell_ = {"bbox": [5.0, 0.0, 175.0, 12.0], "line_records": [{"bbox": [10.0, 2.0, 170.0, 11.0],
                                                             "runs": [run_]}]}
    pieces = ops._deal_cell(cell_, "Jumlah SKS 24 sks", [(2, 100.0)], 175.0)
    runs = [piece[1]["line_records"][0]["runs"][0] for piece in pieces]
    assert len(runs) == 2 and all("colors" not in r for r in runs)


def test_a_colour_change_inside_one_piece_reaches_the_op():
    line = _line([GREY, GREY, LINK_BLUE, LINK_BLUE])
    line["runs"][0]["text"] = "Website: www.contoh.ac.id"
    line["runs"][0]["words"] = [[30.0, 60.0], [62.0, 120.0]]
    line["runs"][0]["colors"] = [GREY, LINK_BLUE]
    (op,) = _ops([line])
    assert op["piece_color"] == [["Website:", GREY], ["www.contoh.ac.id", LINK_BLUE]]


def test_a_run_whose_tokens_are_not_its_words_is_kept_whole_without_colours():
    line = _line()
    line["runs"][0]["text"] = "Nama Contoh Satu"
    line["runs"][0]["colors"] = [RED, RED, RED, RED]
    (op,) = _ops([line])
    assert "piece_color" not in op


# ---------- spec: teks / teks_ganda ----------

def test_h22_1_letterhead_values_are_blue_pieces_of_a_teks_ganda(tmp_path):
    result = _build(tmp_path, F.make_warna_kop_biodata_pdf)
    ganda = next(e for e in _elements(result) if e["tipe"] == "teks_ganda"
                 and "".join(p["isi"] for p in e["potongan"]) == KOP)
    assert [(p["isi"], p.get("warna")) for p in ganda["potongan"]] == [
        ("Website: www.contoh.ac.id e-Mail: ", GREY), ("info@contoh.ac.id ", LINK_BLUE),
        ("Telepon: ", GREY), ("(021) 000000", LINK_BLUE)]
    address = _by_isi(result)["Jl. Contoh Raya No. 1, Kota Contoh 00000"]
    assert address["warna"] == GREY                           # one colour: still one teks


def test_a_mixed_line_keeps_its_label_black(tmp_path):
    """The example4 header line: 13 black + 24 red glyphs in one run used to
    print all red, label included."""
    result = _build(tmp_path, F.make_warna_kop_biodata_pdf)
    ganda = next(e for e in _elements(result) if e["tipe"] == "teks_ganda"
                 and e["potongan"][0]["isi"].startswith("Jenjang Studi"))
    assert [(p["isi"], p.get("warna")) for p in ganda["potongan"]] == [
        ("Jenjang Studi ", None), ("SARJANA ILMU CONTOH TERAPAN", RED)]


def test_e4_5_ipk_and_predikat_values_are_red_and_their_labels_black(tmp_path):
    texts = _by_isi(_build(tmp_path, F.make_warna_kop_biodata_pdf))
    assert texts["3.51"]["warna"] == RED and texts["Pujian"]["warna"] == RED
    for label in ("Indeks Prestasi Kumulatif", "Predikat Kelulusan", ":"):
        assert "warna" not in texts[label]


def test_a_centred_line_of_two_colours_is_a_centred_teks_ganda():
    """A letterhead is usually centred: the stretches of one run are one
    `teks_ganda` that keeps the width the engine centres it in."""
    line = run(100.0, 50.0, "e-Mail: info@contoh.ac.id", w=120.0)
    line["piece_color"] = [["e-Mail:", GREY], ["info@contoh.ac.id", LINK_BLUE]]
    element = text.chunk_element([line], align="C", ident="kop", warnings=[])
    assert element["tipe"] == "teks_ganda" and element["align"] == "C" and element["w"] > 0
    assert [(p["isi"], p.get("warna")) for p in element["potongan"]] == [
        ("e-Mail: ", GREY), ("info@contoh.ac.id", LINK_BLUE)]


def test_a_run_without_piece_colours_is_drawn_as_before():
    line = run(100.0, 50.0, "Nama", color=RED)
    assert text.colour_of(line) == RED
    assert text.chunk_element([line], align="L", ident="t", warnings=[])["warna"] == RED
    line["piece_color"] = [["Nama", "#000000"]]
    assert text.colour_of(line) == "#000000"
    assert "warna" not in text.chunk_element([line], align="L", ident="t", warnings=[])


# ---------- spec: biodata ----------

def test_e4_3_every_biodata_value_is_red_and_no_label_is(tmp_path):
    """Rows 2 and 4 hold more black label glyphs than red value glyphs: their
    run's dominant colour was black and their value printed black."""
    element = next(e for e in _elements(_build(tmp_path, F.make_warna_kop_biodata_pdf))
                   if e["tipe"] == "biodata")
    assert element["warna_isi"] == RED
    assert [row["label"] for row in element["baris"]] == [label for label, _ in F.F4C_BIODATA]
    assert all("warna_isi" not in row for row in element["baris"])
    assert "warna_label" not in element


def test_coloured_labels_are_one_warna_label():
    runs = []
    for k, (label, value) in enumerate((("Nama", "Contoh"), ("Program Studi", "Ilmu Contoh"),
                                        ("Angkatan", "2020"))):
        top = 30 + 5 * k
        label_run = run_on(12, top, label, h_mm=3.6, size=9.0)
        label_run["piece_color"] = [[label, "#0000cc"]]        # measured per word
        runs += [label_run, run_on(52, top, ":", h_mm=3.6, size=9.0, style="B"),
                 run_on(56, top, value, h_mm=3.6, size=9.0)]
    (element,), _ = biodata.detect(runs, warnings=[])
    assert element["warna_label"] == "#0000cc"
    assert "warna_isi" not in element


# ---------- a real render ----------

def _rendered_colours(tmp_path, result) -> dict[str, set[str]]:
    """Every word of the SIAKAD render with the colours its glyphs are filled in."""
    (tmp_path / "resep.json").write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data.json").write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    assert validate(tmp_path / "resep.json").stdout == "VALID\n"
    assert render(tmp_path / "resep.json", tmp_path / "data.json", tmp_path / "out.pdf") == 0
    out: dict[str, set[str]] = {}
    with pdfplumber.open(tmp_path / "out.pdf") as pdf:
        for word in pdf.pages[0].extract_words(extra_attrs=["non_stroking_color"]):
            out.setdefault(word["text"], set()).add(fonts.color_to_hex(word["non_stroking_color"]))
    return out


def test_the_siakad_render_prints_the_source_colours(tmp_path):
    colours = _rendered_colours(tmp_path, _build(tmp_path, F.make_warna_kop_biodata_pdf))
    assert colours["info@contoh.ac.id"] == {LINK_BLUE}
    assert colours["000000"] == {LINK_BLUE}
    assert colours["Website:"] == {GREY} and colours["Telepon:"] == {GREY}
    assert colours["0001"] == {RED} and colours["3.51"] == {RED} and colours["Pujian"] == {RED}
    assert colours["Nomor"] == {"#000000"} and colours["Jenjang"] == {"#000000"}
    assert colours["SARJANA"] == {RED}


# ---------- spec: rekap ----------

def test_rekap_values_write_warna_isi_and_the_odd_row_its_own(tmp_path):
    rekap = next(e for e in _elements(_build(tmp_path, F.make_warna_rekap_pdf))
                 if e["tipe"] == "rekap")
    assert rekap["warna_isi"] == RED
    assert [(row["isi"], row.get("warna_isi")) for row in rekap["baris"]] == [
        ("24", "#000000"), ("3.51", None), ("Pujian", None)]


def _rekap_row(value_run):
    label = record(5, 5, 60, 15, ("IPK /", False, False), ("GPA", False, True, 8.0))
    value = {"bbox": [105, 5, 150, 15], "runs": [value_run], "baseline": 13.0}
    return [cell(0, 0, 100, 20, label), cell(100, 0, 200, 20, value)]


def test_a_rekap_value_is_coloured_by_its_words_not_its_run():
    """A value cell whose run is dominantly black but whose words are mostly
    red (`colors`) is red; a plain black value writes no colour."""
    value = {"text": "3.51 dari 4.00", "words": [[105, 115], [117, 125], [127, 137]],
             "font": {"name": "ArialMT", "family": "Arial", "size": 9.0, "bold": False,
                      "italic": False, "color": "#000000"},
             "colors": [RED, "#000000", RED]}
    element = penutup.rekap({"id": "t1"}, [_rekap_row(value)], warnings=[])
    assert element["warna_isi"] == RED
    plain = dict(value, colors=None)
    del plain["colors"]
    assert "warna_isi" not in penutup.rekap({"id": "t1"}, [_rekap_row(plain)], warnings=[])


# ---------- recipe version and validator ----------

def test_the_colours_are_v2_fields_and_the_recipe_validates(tmp_path):
    for maker in (F.make_warna_kop_biodata_pdf, F.make_warna_rekap_pdf):
        result = _build(tmp_path / maker.__name__, maker)
        assert result.recipe["versi"] == 2
        path = tmp_path / maker.__name__ / "resep.json"
        path.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
        assert validate(path).stdout == "VALID\n"
    rekap = next(p for p in versi.fitur_v2(result.recipe) if p.endswith(".warna_isi"))
    assert rekap.startswith("penutup.elemen[")


def test_the_siakad_render_prints_the_rekap_colours(tmp_path):
    colours = _rendered_colours(tmp_path, _build(tmp_path, F.make_warna_rekap_pdf))
    assert colours["3.51"] == {RED} and colours["Pujian"] == {RED}
    assert colours["24"] == {"#000000"}


# ---------- final review fixes ----------

def test_biodata_value_mixing_colours_takes_the_majority_span_and_warns():
    """M-1: the value's own spans decide, not the run's dominant colour
    (the black label's)."""
    rows = [("Nama", "Contoh", [["Contoh", RED]]),
            ("Tempat dan Tanggal Lahir", "Kota, 1-1-2000",
             [["Kota,", RED], ["1-1-2000", "#0000cc"]]),
            ("Angkatan", "2020", [["2020", RED]])]
    runs = []
    for k, (label, value, spans) in enumerate(rows):
        top = 30 + 5 * k
        lr = run_on(12, top, label, h_mm=3.6, size=9.0)
        lr["piece_color"] = [[label, "#000000"]]
        vr = run_on(74, top, value, h_mm=3.6, size=9.0, color="#000000")
        vr["piece_color"] = spans
        runs += [lr, run_on(70, top, ":", h_mm=3.6, size=9.0), vr]
    warnings = []
    (element,), _ = biodata.detect(runs, warnings=warnings)
    assert element["warna_isi"] == RED
    row = element["baris"][1]
    assert row["warna_isi"] == "#0000cc"      # 8 characters beat 5
    assert any("mixes colours" in w and "#0000cc" in w for w in warnings)
    assert text.colour_of({"color": "#000000", "piece_color": [["ab", RED], ["cd", "#0000cc"]]}) == RED


def test_black_and_near_black_words_stay_one_teks():
    """A black word and a near-black one (BLACK_MAX 24) look the same: one
    stretch, so no teks_ganda and no v2 flip."""
    line = run_on(20, 40, "Nomor 123 abc def", h_mm=3.6, size=9.0)
    line["piece_color"] = [["Nomor 123", "#000000"], ["abc def", "#010101"]]
    element = text.chunk_element([line], align="L", ident="t1", warnings=[])
    assert element["tipe"] == "teks" and element["isi"] == "Nomor 123 abc def"
    assert "warna" not in element
    line["piece_color"] = [["Nomor 123", "#000000"], ["abc def", RED]]
    assert text.chunk_element([line], align="L", ident="t1", warnings=[])["tipe"] == "teks_ganda"


def test_a_one_colour_navy_document_gains_label_and_value_colours(tmp_path):
    """I-1 (owner ruling): one-colour but not black -> the biodata now writes
    warna_label as well as warna_isi, and the recipe is v2."""
    NAVY = (0, 0, 128)

    def maker(path):
        pdf = F._pdf("P")
        pdf.add_page()
        F._text(pdf, 12, 15, 6, "TRANSKRIP AKADEMIK", "B", 12)
        y = 30.0
        for label, value in F.F4C_BIODATA:
            F._segments(pdf, 12, y, [(label, NAVY)])
            F._segments(pdf, 60, y, [(":", NAVY)])
            F._segments(pdf, 63, y, [(value, NAVY)])
            y += 5
        bottom = F._mk2_table(pdf, 12, y + 2, 0, 5)
        F._ttd(pdf, 120, bottom + 20)
        return F._finish(pdf, path)

    result = _build(tmp_path, maker)
    (element,) = [e for e in _elements(result) if e["tipe"] == "biodata"]
    assert element["warna_label"] == "#000080" and element["warna_isi"] == "#000080"
    assert result.recipe["versi"] == 2
