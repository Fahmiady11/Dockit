import json

from dockit.codegen import fit
from dockit.codegen.spec import biodata, units
from tests.spec_helpers import run, run_on, validate

BLUE = "#097eff"
LITERAL = "biodata: nilai literal dari sumber; F3 harus memetakan ke placeholder"


def _rows():
    """example1's two biodata columns (points), one shared baseline per row."""
    return [
        run(24.1, 173.58, "Nama", w=24.01, baseline=181.53),
        run(145.22, 173.58, ":", w=2.76, style="B", baseline=181.53),
        run(158.83, 173.58, "Contoh Mahasiswa", w=117.73, size=10, style="B", baseline=181.53),
        run(24.1, 186.08, "Name", w=21.34, size=8, style="I", color=BLUE, baseline=192.42),
        run(24.1, 197.11, "Tempat Lahir", w=105.59, baseline=204.22),
        run(145.22, 197.11, ":", w=3.0, style="B", baseline=204.22),
        run(158.83, 197.11, "Kota Contoh", w=118.1, baseline=204.22),
        run(347.65, 197.58, "Graduation Date", w=131.33, size=8, style="I", color=BLUE, baseline=203.92),
        run(24.1, 209.08, "Place of Birth", w=134.73, size=8, style="I", color=BLUE, baseline=215.42),
        run(347.65, 185.61, "Tanggal Lulus", w=74.53, baseline=192.72),
        run(465.48, 185.61, ":", w=3.0, style="B", baseline=192.72),
        run(478.98, 185.61, "01 Januari 2030", w=67.02, baseline=192.72),
        run(347.65, 208.61, "Gelar", w=22.0, baseline=215.72),
        run(465.48, 208.61, ":", w=3.0, style="B", baseline=215.72),
        run(478.98, 208.61, "A.Md.Contoh", w=43.52, style="B", baseline=215.72),
        run(347.65, 218.99, "Academic Degree", w=131.73, size=8, style="I", color=BLUE, baseline=225.33),
        run(479.38, 218.99, "Associate in Sector", w=68.54, size=8, style="I", color=BLUE, baseline=225.33),
        run(479.38, 227.19, "Science", w=28.54, size=8, style="I", color=BLUE, baseline=233.53),
    ]


def _en(x_mm, top_mm, text, size=8.0, color=BLUE, h_mm=2.8):
    """An italic EN line whose width is what Arial-I really measures; a
    Cell(2.8) line of an EN value, or Cell(3.2) for an EN label."""
    line = run_on(x_mm, top_mm, text, h_mm=h_mm, size=size, style="I", color=color)
    line["w"] = fit.width(text, "helvetica", "I", size)
    return line


def _column(x_mm, top_mm, rows, *, en_gap=4.2, label_en_gap=4.2, size_en=8.0, pitch=9.0):
    """A one-column biodata block built on engine offsets (`run_on`):
    label Cell(3.6) at `top`, ':' 40mm right, value 44mm right, italic EN
    label `label_en_gap` under the label and the EN value `en_gap` under
    the value (a list = one line per entry, 2.8mm apart)."""
    out = []
    for index, (label, label_en, value, value_en) in enumerate(rows):
        top = top_mm + pitch * index
        out.append(run_on(x_mm, top, label, h_mm=3.6, size=9.0))
        out.append(run_on(x_mm + 40, top, ":", h_mm=3.6, size=9.0, style="B"))
        out.append(run_on(x_mm + 44, top, value, h_mm=3.6, size=9.0))
        if label_en:
            out.append(_en(x_mm, top + label_en_gap, label_en, size_en, h_mm=3.2))
        lines = [value_en] if isinstance(value_en, str) else (value_en or [])
        for k, line in enumerate(lines):
            out.append(_en(x_mm + 44, top + en_gap + 2.8 * k, line, size_en))
    return out


def _room(element):
    return element["w_isi"] * units.PT_PER_MM - 2 * fit.PAD


def _wrapped(element, row=0):
    return fit.wrap(element["baris"][row]["isi_en"], "helvetica", "I", 8.0, _room(element))


TWO_ROWS = [("Nama", "Name", "Contoh Mahasiswa", None),
            ("Nomor Induk", "Student Number", "000000001", None)]


def test_two_colon_columns_become_two_biodata():
    warnings = []
    runs = _rows()
    elements, consumed = biodata.detect(runs, warnings=warnings)
    left, right = elements
    assert (left["x_label"], left["x_titik"], left["x_isi"]) == (7.5, 50.2, 55.0)
    assert [b["label"] for b in left["baris"]] == ["Nama", "Tempat Lahir"]
    assert left["baris"][0]["label_en"] == "Name"
    assert left["baris"][0]["font_isi"] == ["Arial", "B", 10.0]
    # the right column's EN label on the same baseline is not part of the value
    assert left["baris"][1]["isi"] == "Kota Contoh"
    assert right["baris"][1]["isi_en"] == "Associate in Sector Science"
    assert right["baris"][1]["font_isi"] == ["Arial", "B", 9.0]
    assert right["warna_en"] == BLUE
    assert len(consumed) == len(runs)  # every run, "Graduation Date" as an EN label
    # geometry: absolute row y from the label baseline
    assert [b["y"] for b in left["baris"]] == [61.3, 69.3]
    assert (right["x_label"], right["x_titik"], right["x_isi"]) == (121.6, 163.2, 168.0)
    # w_isi: left has no EN value -> widest value "Kota Contoh" 118.1pt = 41.66mm,
    # ceil-to-0.1 of 41.66 + 2.05 -> 43.8; right: "Associate in Sector" measures
    # 68.47pt in Arial-I 8 = 24.16mm -> 26.3
    assert (left["w_isi"], right["w_isi"]) == (43.8, 26.3)
    assert _wrapped(right, 1) == ["Associate in Sector", "Science"]
    assert left["font_label"] == ["Arial", "", 9.0]
    assert right["font_en"] == ["Arial", "I", 8.0]
    assert (left["komponen"], left["id"], right["id"]) == ("biodata@1", "biodata_1", "biodata_2")
    assert "y" not in left and "tebal" not in right["baris"][1]
    # the EN value sits 3.9mm under its row (source), not the default 4.2
    assert right["baris"][1]["en_offset"] == 3.9
    assert "en_offset" not in right["baris"][0]
    assert warnings.count(LITERAL) == 2
    assert [w for w in warnings if "recognised" in w] == [
        "biodata: biodata_1 recognised at x 7.5mm (2 rows)",
        "biodata: biodata_2 recognised at x 121.6mm (2 rows)"]
    assert not any("terbungkus" in w or "not attached" in w for w in warnings)


def test_a_row_out_of_column_is_left_as_teks():
    extra = [run(60.0, 240.0, "Semester", w=40.0, baseline=247.0),
             run(145.22, 240.0, ":", w=3.0, style="B", baseline=247.0),
             run(158.83, 240.0, "7", w=5.0, baseline=247.0)]
    runs = _rows() + extra
    warnings = []
    elements, consumed = biodata.detect(runs, warnings=warnings)
    assert [b["label"] for b in elements[0]["baris"]] == ["Nama", "Tempat Lahir"]
    assert any("out of column" in w for w in warnings)
    assert not any(id(r) in consumed for r in extra)


def test_a_column_with_fewer_than_two_clean_rows_stays_primitive():
    """Three colons, three different label x: the modal x keeps one row."""
    runs = (_column(10.0, 50.0, TWO_ROWS[:1]) + _column(20.0, 59.0, TWO_ROWS[1:])
            + _column(30.0, 68.0, [("Prodi", None, "Ilmu Contoh", None)]))
    for r in runs:  # every colon on one x
        if r["text"] == ":":
            r["x"] = 50.0 * units.PT_PER_MM
    warnings = []
    assert biodata.detect(runs, warnings=warnings) == ([], set())
    assert any("2 row(s) out of column" in w for w in warnings)
    assert any("has 1 clean row(s), fewer than 2" in w for w in warnings)


def test_a_label_with_its_colon_inside_one_run_is_not_biodata():
    """KHS 'TAHUN AKADEMIK :' -- no free-standing colon, so no row."""
    runs = [run(300, 190, "TAHUN AKADEMIK :", w=80, baseline=197),
            run(410, 190, "2030/2031", w=40, baseline=197)]
    assert biodata.detect(runs, warnings=[]) == ([], set())


def test_a_single_colon_row_stays_primitive_with_a_warning():
    warnings = []
    runs = _column(10.0, 50.0, TWO_ROWS[:1])
    assert biodata.detect(runs, warnings=warnings) == ([], set())
    assert warnings == ["biodata: colon column at x 50.0mm has 1 row(s), fewer than 2; kept as teks"]


def test_a_colon_without_a_label_or_a_value_is_reported():
    runs = _column(10.0, 50.0, TWO_ROWS)
    runs.append(run_on(50.0, 68.0, ":", h_mm=3.6, size=9.0, style="B"))  # nothing beside it
    warnings = []
    elements, consumed = biodata.detect(runs, warnings=warnings)
    assert [b["label"] for b in elements[0]["baris"]] == ["Nama", "Nomor Induk"]
    assert len(consumed) == len(runs) - 1
    assert any("no label/value beside it" in w for w in warnings)


def test_en_offset_is_written_only_when_it_differs_from_the_default():
    rows = [("Gelar", "Academic Degree", "A.Md.Contoh", "Associate in Sector"),
            ("Prodi", None, "Ilmu Contoh", "Science of Examples")]
    on_default = biodata.detect(_column(10.0, 50.0, rows), warnings=[])[0][0]
    assert all("en_offset" not in b for b in on_default["baris"])
    assert on_default["baris"][0]["isi_en"] == "Associate in Sector"
    lower = biodata.detect(_column(10.0, 50.0, rows, en_gap=6.0), warnings=[])[0][0]
    assert [b["en_offset"] for b in lower["baris"]] == [6.0, 6.0]


def test_en_offset_outside_the_validator_range_is_clamped_with_a_warning():
    """A run whose recorded baseline is far under its box (an ingest oddity)
    puts the EN cell 20.9mm under the row (a baseline 20.4mm under the
    value's, less the two cells' baseline offsets): `kecil` is 0-20."""
    runs = _column(10.0, 50.0, TWO_ROWS)
    value = next(r for r in runs if r["text"] == "Contoh Mahasiswa")
    odd = run(value["x"], value["y"] + 2.0, "Example Student", size=8.0, style="I",
              color=BLUE, baseline=value["baseline"] + 20.4 * units.PT_PER_MM)
    runs.append(odd)
    warnings = []
    element = biodata.detect(runs, warnings=warnings)[0][0]
    assert element["baris"][0]["en_offset"] == 20.0
    assert "biodata_1: en_offset 20.9 -> 20.0 (recipe v1 range 0-20)" in warnings


def test_a_second_italic_line_under_a_label_is_left_as_teks_with_a_warning():
    """The engine draws label_en as ONE Cell; a second line stays a teks at
    its own place rather than being glued into the cell."""
    runs = _column(10.0, 50.0, TWO_ROWS)
    second = _en(10.0, 50.0 + 4.2 + 2.8, "(second line)")
    runs.append(second)
    warnings = []
    elements, consumed = biodata.detect(runs, warnings=warnings)
    assert elements[0]["baris"][0]["label_en"] == "Name"
    assert id(second) not in consumed
    assert any("second line" in w and "not attached" in w for w in warnings)


def test_a_label_en_off_the_engine_offset_is_reported():
    """The engine draws label_en 4.2mm under the row, whatever the source did."""
    warnings = []
    biodata.detect(_column(10.0, 50.0, TWO_ROWS, label_en_gap=5.0), warnings=warnings)
    assert [w for w in warnings if "label_en" in w] == [
        ("biodata_1: label_en 'Name' sits 5.0mm under its row (default 4.2mm); "
         "recipe v2 draws it there (en_offset_label)"),
        ("biodata_1: label_en 'Student Number' sits 5.0mm under its row (default 4.2mm); "
         "recipe v2 draws it there (en_offset_label)")]
    warnings = []
    biodata.detect(_column(10.0, 50.0, TWO_ROWS, label_en_gap=4.6), warnings=warnings)
    assert not any("label_en" in w for w in warnings)


def test_a_value_mixing_faces_takes_the_first_face_with_a_warning():
    runs = _column(10.0, 50.0, TWO_ROWS)
    # 1mm after the value's right edge (16 chars x 5pt): inside text.JOIN_GAP_MM
    value_right = 54.0 + units.mm(5.0 * len("Contoh Mahasiswa"))
    bold = run_on(value_right + 1.0, 50.0, "(Cum Laude)", h_mm=3.6, size=9.0, style="B")
    runs.append(bold)
    warnings = []
    elements, consumed = biodata.detect(runs, warnings=warnings)
    row = elements[0]["baris"][0]
    assert row["isi"] == "Contoh Mahasiswa (Cum Laude)"
    assert "font_isi" not in row  # first piece has the label's face
    assert id(bold) in consumed
    assert any("mixes faces" in w for w in warnings)


def test_bold_labels_keep_their_style_in_gaya_label():
    """F4b amendment C1 (replaces "drawn regular with a warning"): the labels'
    own style is `gaya_label` (recipe v2); font_label[1] stays "" (ignored)."""
    runs = _column(10.0, 50.0, TWO_ROWS)
    for r in runs:
        if r["text"] in ("Nama", "Nomor Induk"):
            r["style"] = "B"
    warnings = []
    element = biodata.detect(runs, warnings=warnings)[0][0]
    assert element["font_label"] == ["Arial", "", 9.0]
    assert element["gaya_label"] == "B"
    assert all("gaya_label" not in row for row in element["baris"])


def test_a_wide_source_size_is_clamped_to_the_validator_range():
    runs = _column(10.0, 50.0, TWO_ROWS)
    colon = run_on(50.0, 68.0, ":", h_mm=3.6, size=9.0, style="B")
    # a 45pt label standing on the colon's baseline (run_on would derive
    # a different baseline from the size)
    big = run(10.0 * units.PT_PER_MM, colon["y"], "Catatan", size=45.0, h=45.0,
              baseline=colon["baseline"])
    runs += [big, colon, run_on(54.0, 68.0, "besar", h_mm=3.6, size=9.0)]
    warnings = []
    elements, _ = biodata.detect(runs, warnings=warnings)
    assert elements[0]["baris"][2]["size_label"] == 40.0
    assert "biodata_1: size_label 45.0 -> 40.0 (recipe v1 range 4-40)" in warnings


def test_coordinates_off_the_page_edges_are_clamped_with_a_warning():
    """A label 0.5mm from the left edge (x - cMargin < 0) on a line whose
    baseline is 1pt from the top (Cell top < 0)."""
    runs = _column(0.5, 50.0, [(label, None, value, None) for label, _, value, _ in TWO_ROWS])
    first_line = runs[0]["baseline"]
    for r in runs:
        if r["baseline"] == first_line:
            r["baseline"] = 1.0
            r["y"] = -5.0
    warnings = []
    element = biodata.detect(runs, warnings=warnings)[0][0]
    assert element["x_label"] == 0.0 and element["baris"][0]["y"] == 0.0
    assert "biodata_1: x_label -0.5mm -> 0.0mm (off the left edge)" in warnings
    assert "biodata_1: row y -2.4mm -> 0.0mm (off the top edge)" in warnings


# ---------- w_isi (review round 1, finding 1) ----------

def test_w_isi_is_the_measured_en_width_rounded_up():
    """'in Associate' measures 43.128pt = 15.215mm in Arial-I 8: rounding to
    the nearest 0.1 gave a 15.2mm room, narrower than the line, and the EN
    grew a third line. Ceiling keeps the source's two lines."""
    rows = [("Prodi", None, "X", None), ("Gelar", None, "A", ["in Associate", "Zz"])]
    warnings = []
    element = biodata.detect(_column(10.0, 50.0, rows, pitch=12.0), warnings=warnings)[0][0]
    assert element["w_isi"] == 17.3
    assert _wrapped(element, 1) == ["in Associate", "Zz"]
    assert biodata.bottom(element) == 71.8  # row 2 at 62.0 + 4.2 + 2 lines x 2.8
    assert not any("terbungkus" in w for w in warnings)


def test_a_value_wider_than_its_en_does_not_widen_w_isi():
    """`Cell(w_isi)` never clips the value, so the value's width must not
    enter w_isi -- it would merge the source's two EN lines into one."""
    rows = [("Gelar", None, "Contoh Mahasiswa Panjang Sekali", ["Associate in", "Sector Science"]),
            ("Prodi", None, "X", None)]
    warnings = []
    element = biodata.detect(_column(10.0, 50.0, rows, pitch=12.0), warnings=warnings)[0][0]
    assert element["w_isi"] == 21.1  # "Sector Science" 53.8pt = 18.98mm + 2.05, up to 0.1
    assert _wrapped(element) == ["Associate in", "Sector Science"]
    assert not any("terbungkus" in w for w in warnings)


def test_an_en_the_engine_would_wrap_differently_is_reported():
    """Source lines 'Associate' / 'in Sector Science': the engine's greedy
    fill at that width gives 'Associate in' / 'Sector Science' instead."""
    rows = [("Gelar", None, "A", ["Associate", "in Sector Science"]), ("Prodi", None, "X", None)]
    warnings = []
    element = biodata.detect(_column(10.0, 50.0, rows, pitch=12.0), warnings=warnings)[0][0]
    assert element["w_isi"] == 24.1
    assert _wrapped(element) == ["Associate in", "Sector Science"]
    assert "biodata biodata_1: baris EN terbungkus berbeda dari sumber (baris 1)" in warnings


# ---------- EN chain and stops (findings 2, 4, 5) ----------

def test_an_italic_note_under_the_last_row_is_not_absorbed():
    """6mm under the last EN line (17pt, over 1.5 x the 8pt EN size) is
    another block's italic, left as teks and reported."""
    rows = [("Gelar", None, "A", "Assoc"), ("Prodi", None, "X", "Sci")]
    runs = _column(10.0, 50.0, rows, pitch=12.0)
    note = _en(54.0, 62.0 + 4.2 + 6.0, "(next block italic note)", color="#000000")
    runs.append(note)
    warnings = []
    elements, consumed = biodata.detect(runs, warnings=warnings)
    assert elements[0]["baris"][1]["isi_en"] == "Sci"
    assert id(note) not in consumed
    assert any("next block italic note" in w and "not attached" in w for w in warnings)


def test_an_italic_under_an_unlabelled_colon_is_not_swallowed_by_the_row_above():
    """A third ':' with a label but no value is not a row, yet its EN line
    must still stop the row above's EN chain (4mm under 'Number', inside
    the chain gap)."""
    rows = [("Nama", "Name", "Contoh Mahasiswa", None),
            ("Nomor Induk", None, "000000001", ["Student", "Number"])]
    runs = _column(10.0, 50.0, rows)
    runs += [run_on(10.0, 67.0, "Catatan", h_mm=3.6, size=9.0),
             run_on(50.0, 67.0, ":", h_mm=3.6, size=9.0, style="B")]
    stray = _en(54.0, 70.0, "(stray)")
    runs.append(stray)
    warnings = []
    elements, consumed = biodata.detect(runs, warnings=warnings)
    assert elements[0]["baris"][1]["isi_en"] == "Student Number"
    assert id(stray) not in consumed
    assert any("stray" in w and "not attached" in w for w in warnings)


def test_a_right_column_row_without_a_label_does_not_eat_the_left_value():
    """Two columns; the right column's first ':' has no label. The left
    row's own value must not be taken for that missing label."""
    left = _column(10.0, 50.0, TWO_ROWS)
    right = _column(120.0, 50.0, [("", None, "01 Januari 2030", None),
                                  ("Gelar", None, "A.Md.Contoh", None)])
    right = [r for r in right if r["text"] != ""]
    warnings = []
    elements, _ = biodata.detect(left + right, warnings=warnings)
    assert [b["isi"] for b in elements[0]["baris"]] == ["Contoh Mahasiswa", "000000001"]
    assert len(elements) == 1  # the right column keeps one row: fewer than 2
    assert any("no label/value beside it" in w for w in warnings)


def test_a_glued_colon_row_inside_the_column_is_reported():
    """'Prodi:' (no free-standing colon) under two clean rows is not a
    row, but sits inside the element's box: said so, kept as teks."""
    runs = _column(10.0, 50.0, TWO_ROWS)
    runs += [run_on(10.0, 68.0, "Prodi:", h_mm=3.6, size=9.0),
             run_on(54.0, 68.0, "Ilmu Contoh", h_mm=3.6, size=9.0)]
    warnings = []
    elements, _ = biodata.detect(runs, warnings=warnings)
    assert [b["label"] for b in elements[0]["baris"]] == ["Nama", "Nomor Induk"]
    assert [w for w in warnings if "not attached" in w] == [
        "biodata_1: run 'Prodi:' at y 68.4mm not attached; kept as teks",
        "biodata_1: run 'Ilmu Contoh' at y 68.4mm not attached; kept as teks"]


def test_bottom_counts_wrapped_en_lines_like_the_engine():
    """`ukurBiodata`: a row's bottom is y + 3.6, y + 7.4 with an EN label,
    or y + en_offset + lines x 2.8 with an EN value wrapped in w_isi.
    Left: Tempat Lahir y 69.3 + 7.4 (EN label) = 76.7. Right: Gelar y 73.3
    + en_offset 3.9 + 2 lines x 2.8 = 82.8."""
    left, right = biodata.detect(_rows(), warnings=[])[0]
    assert biodata.bottom(left) == 76.7
    assert biodata.bottom(right) == 82.8


def test_ids_are_unique_across_calls_sharing_taken():
    taken: set[str] = set()
    warnings = []
    first = biodata.detect(_column(10.0, 50.0, TWO_ROWS), warnings=warnings, taken=taken)[0][0]
    second = biodata.detect(_column(10.0, 50.0, TWO_ROWS), warnings=warnings, taken=taken)[0][0]
    assert (first["id"], second["id"]) == ("biodata_1", "biodata_1_2")
    assert taken == {"biodata_1", "biodata_1_2"}
    assert any("already used" in w for w in warnings)


def test_a_biodata_recipe_passes_the_validator(tmp_path):
    elements, _ = biodata.detect(_rows(), warnings=[])
    recipe = {"versi": 1, "kertas": {"ukuran": [210, 297], "orientasi": "P",
                                      "margin": [10, 10, 10]},
              "halaman": {"pertama": elements}}
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    result = validate(path)
    assert result.returncode == 0 and result.stdout == "VALID\n", result.stdout + result.stderr
