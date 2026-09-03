"""Pure font-string and colour normalisation -- no PDF, no Word."""

import pytest

from dockit.ingest import fonts


@pytest.mark.parametrize("raw, expected", [
    # A PDF subset prefix is exactly six uppercase letters and a '+'.
    ("BAAAAA+LiberationSerif", "LiberationSerif"),
    ("CAAAAA+LiberationSerif-Bold", "LiberationSerif-Bold"),
    # Not a subset prefix: wrong length, wrong case, no '+'.
    ("ABCDE+Arial", "ABCDE+Arial"),
    ("abcdef+Arial", "abcdef+Arial"),
    ("Arial", "Arial"),
    ("", ""),
])
def test_strip_subset_prefix(raw, expected):
    assert fonts.strip_subset_prefix(raw) == expected


@pytest.mark.parametrize("raw, family, style", [
    # Real names observed in this repo's own example documents.
    ("BAAAAA+LiberationSerif", "LiberationSerif", ""),
    ("CAAAAA+LiberationSerif-Bold", "LiberationSerif", "Bold"),
    # PDF base-14 and common producer spellings.
    ("Times-Roman", "Times", "Roman"),
    ("Courier-BoldOblique", "Courier", "BoldOblique"),
    ("Arial,Bold", "Arial", "Bold"),
    ("Arial-BoldMT", "Arial", "BoldMT"),
    ("Calibri-Italic", "Calibri", "Italic"),
    # An unrecognised suffix is NOT a style: keep the whole name as family,
    # or a font genuinely called "Foo-Condensed" loses half its identity.
    ("Foo-Condensed", "Foo-Condensed", ""),
    ("LiberationSerif", "LiberationSerif", ""),
])
def test_split_style(raw, family, style):
    assert fonts.split_style(raw) == (family, style)


def test_describe_reports_family_weight_and_slant():
    assert fonts.describe("CAAAAA+LiberationSerif-Bold") == {
        "family": "LiberationSerif", "bold": True, "italic": False}
    assert fonts.describe("Courier-BoldOblique") == {
        "family": "Courier", "bold": True, "italic": True}
    assert fonts.describe("BAAAAA+LiberationSerif") == {
        "family": "LiberationSerif", "bold": False, "italic": False}
    assert fonts.describe("") == {"family": "", "bold": False, "italic": False}


@pytest.mark.parametrize("name", [
    "CAAAAA+LiberationSerif-Bold", "Arial-BoldMT", "Arial,Bold",
    "Courier-BoldOblique", "BAAAAA+LiberationSerif", "Times-Roman", "",
])
def test_describe_bold_matches_the_legacy_substring_rule_exactly(name):
    """`bold` MUST stay byte-identical to the rule role classification has
    always used (textlayer._make_block / ocr.py: `"bold" in name.lower()`).

    Deriving it from the parsed style token instead would be tidier and
    would also silently change which blocks classify as headings -- role
    classification consults `bold`, and this task is not allowed to move
    any role boundary. So `describe` computes `family` and `italic` from
    the parsed token but `bold` from the raw substring, and this test is
    what stops a future tidy-up from quietly re-classifying headings.
    """
    assert fonts.describe(name)["bold"] == ("bold" in name.lower())


@pytest.mark.parametrize("raw, expected", [
    # pdfplumber gives grayscale as a 1-tuple, RGB as a 3-tuple, CMYK as a
    # 4-tuple. Both of the first two appear in one real document.
    ((0.0, 0.0, 0.0), "#000000"),
    ((1.0, 1.0, 1.0), "#ffffff"),
    ((0,), "#000000"),
    ((1,), "#ffffff"),
    ((0.5,), "#808080"),
    ((0.0, 0.0, 0.0, 0.0), "#ffffff"),   # CMYK all-zero is white
    ((0.0, 0.0, 0.0, 1.0), "#000000"),   # pure K
    # Unknown shapes report unknown rather than guessing a colour.
    (None, None),
    ((), None),
    ((0.0, 0.0), None),
    ("black", None),
])
def test_color_to_hex(raw, expected):
    assert fonts.color_to_hex(raw) == expected


def test_dominant_picks_the_most_common_value_ties_to_first_seen():
    assert fonts.dominant(["a", "b", "a"]) == "a"
    assert fonts.dominant(["b", "a"]) == "b"      # tie -> first seen
    assert fonts.dominant([]) is None
    assert fonts.dominant([None, None]) is None
    # None values never win over a real one, however many there are.
    assert fonts.dominant([None, None, "a"]) == "a"
