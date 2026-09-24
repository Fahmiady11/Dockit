from dockit.codegen.spec import units


def test_mm_rounds_points_to_a_tenth():
    """612pt x 936pt (F4) -> 215.9 x 330.2mm, the paper example1 uses."""
    assert units.mm(612.0) == 215.9
    assert units.mm(936.0) == 330.2
    assert units.mm(71.04, 2) == 25.06


def test_core_fonts_map_to_the_exact_case_whitelist():
    assert units.font("helvetica", "B", 9) == (["Arial", "B", 9.0], None)
    assert units.font("times", "I", 10.47) == (["Times", "I", 10.5], None)
    assert units.font("courier", "", 8) == (["Courier", "", 8.0], None)


def test_a_font_outside_the_core_set_becomes_arial_with_a_warning():
    """Review Focus 5: symbol/zapfdingbats come out of `map_font` as core
    names, but the recipe whitelist is Arial|Times|Courier only."""
    face, warning = units.font("zapfdingbats", "", 9)
    assert face == ["Arial", "", 9.0]
    assert "zapfdingbats" in warning


def test_style_and_size_are_forced_into_the_recipe_ranges():
    face, warning = units.font("helvetica", "IU", 9)
    assert face[1] == "I" and warning
    face, warning = units.font("helvetica", "B", 55)
    assert face == ["Arial", "B", 40.0] and "40" in warning


def test_black_is_left_out_and_other_colours_are_hex():
    assert units.colour("#000000") is None
    assert units.colour("#0066FF") == "#0066ff"
    assert units.colour("blue") is None


def test_cell_top_solves_the_fpdf_cell_from_the_baseline():
    """Nama on example1: baseline 181.53pt = 64.04mm; Cell(3.6) at 9pt
    starts 1.8 + 0.3 * 3.175 above it -> 61.3."""
    assert units.cell_top(181.53, 3.6, 9.0) == 61.3


def test_literal_text_cannot_become_a_placeholder():
    text, warning = units.literal("Nilai {A} dan }")
    assert "{" not in text and "}" not in text and warning
    long_text, warning = units.literal("é" * 600)
    assert len(long_text.encode("utf-8")) <= 1000 and warning


def test_text_height_ratio_is_documented_and_exact():
    """1.15 x size in mm -> 3.7mm at 9pt; the hand-made recipe uses 3.6,
    the 0.1mm difference is below the engine's cell rounding."""
    assert units.text_height(9.0) == 3.7
    assert units.text_height(8.0) == 3.2
    assert units.text_height(13.0) == 5.3


def test_font_reports_every_degradation_not_just_the_first():
    face, warning = units.font("unknownface", "IU", 999)
    assert face == ["Arial", "I", 40.0]
    assert "unknownface" in warning
    assert "style" in warning
    assert "40" in warning
    assert warning.count(";") == 2


def test_font_size_zero_is_not_treated_as_the_default():
    """`size=0` is a real (if degenerate) value, not a missing one --
    only `None` should fall back to 9.0pt."""
    face, warning = units.font("helvetica", "", 0)
    assert face == ["Arial", "", 4.0]
    assert warning and "4.0" in warning


def test_colour_degrades_non_string_input_without_raising():
    assert units.colour((255, 0, 0)) is None
    assert units.colour(None) is None
    assert units.colour(42) is None


def test_literal_reports_every_degradation_not_just_the_first():
    text, warning = units.literal("{a} " * 400)
    assert "{" not in text and "}" not in text
    assert len(text.encode("utf-8")) <= 1000
    assert "curly" in warning
    assert "1000" in warning


def test_literal_keeps_newlines_and_strips_other_control_bytes():
    text, warning = units.literal("a\x00b\nc")
    assert text == "ab\nc"
    assert warning


def test_slugs_are_data_keys_and_unique():
    taken: set[str] = set()
    assert units.slug("MATA KULIAH", taken, "kolom1") == "mata_kuliah"
    assert units.slug("Mata Kuliah", taken, "kolom2") == "mata_kuliah_2"
    assert units.slug("", taken, "kolom3") == "kolom3"
    assert units.slug("Nilai × SKS", taken, "kolom4") == "nilai_sks"


def test_is_white_takes_any_value():
    """Final review M8: a non-string colour is simply not white."""
    for value in ((255, 255, 255), 16777215, None, ["#ffffff"]):
        assert units.is_white(value) is False
    assert units.is_white(" #FFFFFF ")


def test_literal_replaces_a_lone_surrogate_with_a_warning():
    """Final review M6: a lone surrogate cannot be written as UTF-8."""
    text, warning = units.literal("a\ud800b")
    assert text == "a?b"
    assert "not encodable" in warning


def test_align_maps_codegen_names_and_warns_on_justify():
    """Final review M3."""
    warnings = []
    assert [units.align(v, warnings) for v in ("left", "center", "right", None)] == [
        "L", "C", "R", "L"]
    assert warnings == []
    assert units.align("justify", warnings) == "L"
    assert warnings == ["align justify -> L (recipe v1 has no justify)"]
