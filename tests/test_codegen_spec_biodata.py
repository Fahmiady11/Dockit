import json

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
        run(478.98, 185.61, "31 Oktober 2025", w=67.02, baseline=192.72),
        run(347.65, 208.61, "Gelar", w=22.0, baseline=215.72),
        run(465.48, 208.61, ":", w=3.0, style="B", baseline=215.72),
        run(478.98, 208.61, "A.Md.Kes.", w=43.52, style="B", baseline=215.72),
        run(347.65, 218.99, "Academic Degree", w=131.73, size=8, style="I", color=BLUE, baseline=225.33),
        run(479.38, 218.99, "Associate in Health", w=68.54, size=8, style="I", color=BLUE, baseline=225.33),
        run(479.38, 227.19, "Science", w=28.54, size=8, style="I", color=BLUE, baseline=233.53),
    ]


def _column(x_mm, top_mm, rows, *, en_gap=4.2, size_en=8.0):
    """A one-column biodata block built on engine offsets (`run_on`):
    label Cell(3.6) at `top`, ':' 40mm right, value 44mm right, italic EN
    label 4.2mm under the label and the EN value `en_gap` under the value."""
    out = []
    for index, (label, label_en, value, value_en) in enumerate(rows):
        top = top_mm + 9.0 * index
        out.append(run_on(x_mm, top, label, h_mm=3.6, size=9.0))
        out.append(run_on(x_mm + 40, top, ":", h_mm=3.6, size=9.0, style="B"))
        out.append(run_on(x_mm + 44, top, value, h_mm=3.6, size=9.0))
        if label_en:
            out.append(run_on(x_mm, top + 4.2, label_en, h_mm=2.8, size=size_en,
                              style="I", color=BLUE))
        if value_en:
            out.append(run_on(x_mm + 44, top + en_gap, value_en, h_mm=2.8, size=size_en,
                              style="I", color=BLUE))
    return out


TWO_ROWS = [("Nama", "Name", "Contoh Mahasiswa", None),
            ("Nomor Induk", "Student Number", "221310000", None)]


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
    assert right["baris"][1]["isi_en"] == "Associate in Health Science"
    assert right["baris"][1]["font_isi"] == ["Arial", "B", 9.0]
    assert right["warna_en"] == BLUE
    assert len(consumed) == len(runs)  # every run, "Graduation Date" as an EN label
    # geometry: absolute row y from the label baseline, w_isi from the widest value/EN
    assert [b["y"] for b in left["baris"]] == [61.3, 69.3]
    assert (right["x_label"], right["x_titik"], right["x_isi"]) == (121.6, 163.2, 168.0)
    # left: "Kota Contoh" 118.1pt = 41.7mm is the widest value; right: the EN line 68.54pt
    assert (left["w_isi"], right["w_isi"]) == (43.7, 26.2)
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


def test_a_label_with_its_colon_inside_one_run_is_not_biodata():
    """KHS 'TAHUN AKADEMIK :' -- no free-standing colon, so no row."""
    runs = [run(300, 190, "TAHUN AKADEMIK :", w=80, baseline=197),
            run(410, 190, "2024/2025", w=40, baseline=197)]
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
    rows = [("Gelar", "Academic Degree", "A.Md.Kes.", "Associate in Health"),
            ("Prodi", None, "Ilmu Contoh", "Science of Examples")]
    on_default = biodata.detect(_column(10.0, 50.0, rows), warnings=[])[0][0]
    assert all("en_offset" not in b for b in on_default["baris"])
    assert on_default["baris"][0]["isi_en"] == "Associate in Health"
    lower = biodata.detect(_column(10.0, 50.0, rows, en_gap=6.0), warnings=[])[0][0]
    assert [b["en_offset"] for b in lower["baris"]] == [6.0, 6.0]


def test_a_second_italic_line_under_a_label_is_left_as_teks_with_a_warning():
    """The engine draws label_en as ONE Cell; a second line stays a teks at
    its own place rather than being glued into the cell."""
    runs = _column(10.0, 50.0, TWO_ROWS)
    second = run_on(10.0, 50.0 + 4.2 + 2.8, "(second line)", h_mm=2.8, size=8.0,
                    style="I", color=BLUE)
    runs.append(second)
    warnings = []
    elements, consumed = biodata.detect(runs, warnings=warnings)
    assert elements[0]["baris"][0]["label_en"] == "Name"
    assert id(second) not in consumed
    assert any("second line" in w and "not attached" in w for w in warnings)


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
    assert any("45.0" in w and "40" in w for w in warnings)


def test_bottom_counts_wrapped_en_lines_like_the_engine():
    """`ukurBiodata`: a row's bottom is y + 3.6, y + 7.4 with an EN label,
    or y + en_offset + lines x 2.8 with an EN value wrapped in w_isi."""
    left, right = biodata.detect(_rows(), warnings=[])[0]
    assert biodata.bottom(left) == 69.3 + 7.4
    assert biodata.bottom(right) == round(73.3 + 3.9 + 2 * 2.8, 1)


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
