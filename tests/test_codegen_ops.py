from dockit.codegen import fonts


def test_map_font_reads_the_structured_style_fields():
    """Defect 4: the old mapping re-derived bold/italic by substring-
    matching the embedded name while font.bold/font.italic sat unread
    beside it."""
    assert fonts.map_font({"name": "AAAAAV+Garamond-Bold", "family": "Garamond",
                           "bold": True, "italic": False})[1] == "B"
    assert fonts.map_font({"name": "X+Whatever", "family": "Times",
                           "bold": True, "italic": True})[1] == "BI"
    assert fonts.map_font({"name": "X+Whatever", "family": "Times",
                           "bold": False, "italic": False})[1] == ""


def test_map_font_matches_the_clean_family_before_the_embedded_name():
    """'AAAAAV+Times-Bold' normalises to 'timesbold', which matches no
    alias; the family field carries the clean 'Times New Roman'."""
    family, style, warning = fonts.map_font(
        {"name": "AAAAAV+TimesLTStd-Bold", "family": "Times New Roman",
         "bold": True, "italic": False})
    assert (family, style, warning) == ("times", "B", None)


def test_map_font_falls_back_to_the_name_for_a_v1_font_record():
    """A hand-built pack's font record carries neither `family` nor the
    bold/italic booleans. The old substring heuristic survives for
    exactly that case."""
    assert fonts.map_font({"name": "ABCDEF+Helvetica-Bold"}) == (
        "helvetica", "B", None)
    assert fonts.map_font({"name": "Times-BoldItalic"}) == ("times", "BI", None)
    assert fonts.map_font({"name": "Courier"}) == ("courier", "", None)


def test_map_font_warns_by_name_when_it_cannot_map_a_family():
    """Defect 11: the fallback was silent, and the pdf-codegen skill
    documents an unmapped font as the single most common cause of a low
    similarity score."""
    family, style, warning = fonts.map_font(
        {"name": "AAAAAV+Garamond-Bold", "family": "Garamond",
         "bold": True, "italic": False})
    assert (family, style) == ("helvetica", "B")
    assert warning == "Garamond -> helvetica (core-font fallback)"


def test_map_font_warning_names_the_embedded_font_when_family_is_absent():
    _, _, warning = fonts.map_font({"name": "ZZZZZZ+Wingdings-Nonsense"})
    assert warning == "Wingdings-Nonsense -> helvetica (core-font fallback)"


def test_map_font_tolerates_an_empty_record():
    assert fonts.map_font({})[0] == "helvetica"
    assert fonts.map_font(None)[0] == "helvetica"
