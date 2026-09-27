import json

from dockit.codegen.spec import text, units
from tests.spec_helpers import record, run, validate


def test_a_run_becomes_teks_on_its_own_baseline():
    """Nama, example1 page 1: x 24.1pt -> 8.5mm less the 1mm cell margin."""
    warnings = []
    element = text.teks(run(24.1, 173.58, "Nama", w=24.01, h=10.25, baseline=181.53),
                        ident="p1_l4_r1", warnings=warnings)
    assert element == {"tipe": "teks", "id": "p1_l4_r1", "x": 7.5, "y": 61.2,
                       "w": 10.5, "h": 3.7, "font": ["Arial", "", 9.0], "isi": "Nama"}
    assert warnings == []


def test_several_styles_on_one_line_become_one_centred_teks_ganda():
    """example1's serial-number line: five runs, three faces."""
    line = [
        run(148.83, 152.32, "No. Seri Transkrip /", w=85.02, h=10.15, size=9.87, baseline=160.22),
        run(236.05, 152.32, "Transcript Serial No", w=79.5, h=10.15, style="I", color="#097eff", baseline=160.22),
        run(315.55, 152.32, ".", w=2.27, h=10.15, style="I", color="#097eff", baseline=160.22),
        run(317.85, 152.32, ":", w=2.64, h=10.15, size=10.0, baseline=160.22),
        run(322.65, 152.32, "0000/000000-00000/XX/I/2030", w=136.33, h=10.15, size=10.0, baseline=160.22),
    ]
    elements = text.elements(line, page=1, align_of=lambda r: "center", warnings=[])
    assert len(elements) == 1
    element = elements[0]
    assert element["tipe"] == "teks_ganda" and element["align"] == "C"
    assert element["w"] > 0
    assert [p["isi"] for p in element["potongan"]] == [
        "No. Seri Transkrip / ", "Transcript Serial No.", ": 0000/000000-00000/XX/I/2030"]
    assert element["potongan"][1]["warna"] == "#097eff"


def test_specks_and_white_text_are_dropped():
    runs = [run(10, 10, "Powered by", size=1.0), run(10, 30, "hidden", color="#ffffff"),
            run(10, 50, "kept")]
    elements = text.elements(runs, page=1, align_of=lambda r: None, warnings=[])
    assert [e["isi"] for e in elements] == ["kept"]


def test_a_line_straddling_two_columns_stays_two_elements():
    """Review Focus 4: a label at the left margin and another column's
    label on the same baseline are two elements, never one teks_ganda."""
    line = [run(24.0, 100, "NAMA", w=30), run(300.0, 100, "JURUSAN", w=40)]
    elements = text.elements(line, page=1, align_of=lambda r: "left", warnings=[])
    assert [(e["tipe"], e["id"], e["isi"]) for e in elements] == [
        ("teks", "p1_l1_r1", "NAMA"), ("teks", "p1_l1_r2", "JURUSAN")]


def test_a_centred_row_of_columns_keeps_each_column_left():
    line = [run(24.0, 100, "A", w=30), run(300.0, 100, "B", w=40)]
    elements = text.elements(line, page=1, align_of=lambda r: "center", warnings=[])
    assert all("align" not in e for e in elements)


# --- F1/F2: runs_from_line_record (a table cell's line_records -> runs) ---

def test_runs_from_line_record_measures_x_and_w_from_word_geometry():
    """A cell's line_records give word boxes narrower than the bbox --
    the run is measured from the words, not the surrounding bbox."""
    line_record = {
        "bbox": [100.0, 50.0, 300.0, 60.0],
        "runs": [{"text": "Nama Lengkap", "words": [[110.0, 150.0], [153.0, 210.0]],
                  "font": {"family": "Arial", "size": 9.0}}],
        "baseline": 58.0,
    }
    runs = text.runs_from_line_record(line_record, warnings=[])
    assert len(runs) == 1
    assert runs[0]["x"] == 110.0
    assert runs[0]["w"] == 100.0


def test_a_wide_word_gap_parts_a_label_from_its_value():
    """F4b amendment C5: words more than two spaces apart are separate runs,
    each at its own x -- "Jumlah SKS        : 144" is never one teks."""
    line_record = {
        "bbox": [100.0, 50.0, 300.0, 60.0],
        "runs": [{"text": "Jumlah SKS : 144", "words": [[110.0, 140.0], [142.0, 160.0],
                                                         [220.0, 223.0], [225.0, 240.0]],
                  "font": {"family": "Arial", "size": 9.0}}],
        "baseline": 58.0,
    }
    runs = text.runs_from_line_record(line_record, warnings=[])
    assert [(r["text"], r["x"], r["w"]) for r in runs] == [("Jumlah SKS", 110.0, 50.0),
                                                           (": 144", 220.0, 20.0)]


def test_runs_from_line_record_uses_the_records_baseline_when_given():
    rec = record(10.0, 20.0, 60.0, 30.0, ("Label", False, False), baseline=27.5)
    runs = text.runs_from_line_record(rec, warnings=[])
    assert runs[0]["baseline"] == 27.5


def test_runs_from_line_record_falls_back_to_bbox_bottom_when_baseline_absent():
    rec = record(10.0, 20.0, 60.0, 30.0, ("Label", False, False))
    del rec["baseline"]
    runs = text.runs_from_line_record(rec, warnings=[])
    assert runs[0]["baseline"] == 30.0 - 0.2 * 9.0


def test_runs_from_line_record_maps_font_family_and_style():
    rec = record(10.0, 20.0, 60.0, 30.0, ("Bold Label", True, False))
    runs = text.runs_from_line_record(rec, warnings=[])
    assert runs[0]["family"] == "helvetica" and runs[0]["style"] == "B"


def test_runs_from_line_record_carries_the_records_colour():
    rec = record(10.0, 20.0, 60.0, 30.0, ("Italic Label", False, True))
    runs = text.runs_from_line_record(rec, warnings=[])
    assert runs[0]["color"] == "#0066ff"


def test_runs_from_line_record_drops_empty_and_whitespace_only_runs():
    rec = record(10.0, 20.0, 60.0, 30.0, ("", False, False), ("   ", False, False),
                 ("kept", False, False))
    runs = text.runs_from_line_record(rec, warnings=[])
    assert [r["text"] for r in runs] == ["kept"]


def test_runs_from_line_record_reports_an_unmapped_family():
    """F2: `map_font`'s warning must not be swallowed."""
    rec = record(10.0, 20.0, 60.0, 30.0, ("Fancy", False, False))
    rec["runs"][0]["font"]["family"] = "Lucida Bright"
    rec["runs"][0]["font"]["name"] = "LucidaBright"
    warnings = []
    text.runs_from_line_record(rec, warnings=warnings)
    assert any("Lucida Bright" in w for w in warnings)


# --- F3: a teks_ganda that would need align R degrades to L, with a warning ---

def test_teks_ganda_align_right_falls_back_to_left_with_a_warning():
    chunk = [run(24.0, 100, "Kanan", w=30, size=9.0),
             run(60.0, 100, "Rata", w=30, style="I", color="#097eff", size=9.0)]
    warnings = []
    element = text.chunk_element(chunk, align="R", ident="p1_l1_r1", warnings=warnings)
    assert element["tipe"] == "teks_ganda" and "align" not in element
    assert any("p1_l1_r1: teks_ganda align R -> L" in w for w in warnings)


# --- M4: teks() warns when a negative x/y is clamped to the page edge ---

def test_teks_reports_a_clamp_off_the_left_edge():
    warnings = []
    element = text.teks(run(0.5 * units.PT_PER_MM, 100, "Off", w=10, baseline=108),
                        ident="p1_l1_r1", warnings=warnings)
    assert element["x"] == 0.0
    assert any("-0.5" in w and "0.0" in w for w in warnings)


def test_a_run_whose_room_reaches_the_next_piece_is_split_on_its_ink():
    """Review T7 #3: the template IR's `w` is the room up to the next
    piece; `ink_w` is where the type really ends. Two pieces 116mm apart
    are two elements, not one glued 'lanjutanHalaman 2'."""
    header = run(36.9, 34.7, "Transkrip Akademik - lanjutan", w=447.9, baseline=42.0)
    header["ink_w"] = 119.0
    number = run(484.7, 34.7, "Halaman 2", w=43.5, baseline=42.0)
    number["ink_w"] = 43.5
    elements = text.elements([header, number], page=2, align_of=lambda r: None, warnings=[])
    assert [e["isi"] for e in elements] == ["Transkrip Akademik - lanjutan", "Halaman 2"]
    assert elements[0]["w"] == round(units.mm(119.0) + 2 * units.CMARGIN_MM, 1)
    assert elements[1]["x"] == round(units.mm(484.7) - units.CMARGIN_MM, 1)


def test_the_space_between_joined_pieces_is_read_from_the_ink_gap():
    """Room reaches the next piece (gap 0), ink stops 3pt short of it:
    one chunk, with the space the source left."""
    left = run(100, 50, "Nomor", w=40.0, baseline=58)
    left["ink_w"] = 37.0
    right = run(140, 50, "Induk", w=25.0, style="B", baseline=58)
    right["ink_w"] = 25.0
    (element,) = text.elements([left, right], page=1, align_of=lambda r: None, warnings=[])
    assert [p["isi"] for p in element["potongan"]] == ["Nomor ", "Induk"]


def test_more_than_200_pieces_are_split_into_several_teks_ganda(tmp_path):
    """Final review C4: the validator caps `potongan` at 200. 250 runs of
    alternating faces on one line -> teks_ganda of <= 200 pieces each, on
    the same y, the next one starting at its own first run's x."""
    line = [run(20.0 + 2.0 * i, 100, "ab"[i % 2], w=2.0, style="B" if i % 2 else "",
                baseline=108) for i in range(250)]
    warnings = []
    parts = text.elements(line, page=1, align_of=lambda r: None, warnings=warnings)
    assert [e["tipe"] for e in parts] == ["teks_ganda", "teks_ganda"]
    assert [len(e["potongan"]) for e in parts] == [200, 50]
    assert parts[0]["y"] == parts[1]["y"]
    assert parts[1]["x"] == round(units.mm(20.0 + 2.0 * 200) - units.CMARGIN_MM, 1)
    assert "".join(p["isi"] for e in parts for p in e["potongan"]) == "ab" * 125
    assert len({e["id"] for e in parts}) == 2
    assert any("250 potongan" in w and "2 teks_ganda" in w for w in warnings)
    recipe = {"versi": 1, "kertas": {"ukuran": [210, 297], "orientasi": "P",
                                     "margin": [10, 10, 10]},
              "halaman": {"pertama": parts}}
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    checked = validate(path)
    assert checked.stdout == "VALID\n", checked.stdout


def test_justify_is_drawn_left_with_a_warning():
    """Final review M3."""
    warnings = []
    (element,) = text.elements([run(100, 50, "Rata kiri kanan", baseline=58)], page=1,
                               align_of=lambda r: "justify", warnings=warnings)
    assert "align" not in element
    assert any("justify -> L" in w for w in warnings)
