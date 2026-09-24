from dockit.codegen.spec import text
from tests.spec_helpers import run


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
        run(322.65, 152.32, "0864/083054-13453/TN/I/2026", w=136.33, h=10.15, size=10.0, baseline=160.22),
    ]
    elements = text.elements(line, page=1, align_of=lambda r: "center", warnings=[])
    assert len(elements) == 1
    element = elements[0]
    assert element["tipe"] == "teks_ganda" and element["align"] == "C"
    assert element["w"] > 0
    assert [p["isi"] for p in element["potongan"]] == [
        "No. Seri Transkrip / ", "Transcript Serial No.", ": 0864/083054-13453/TN/I/2026"]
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
