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
    # Monotype's regular-cut names carry no separator at all for
    # `split_style` to key on ("ArialMT", not "Arial-Regular"), so
    # without `_strip_monotype_suffix` the whole name survives as family
    # -- exactly `example_input/tes7.pdf`'s defect (18 body runs of
    # "AAAAAE+ArialMT" rendered in NotoSerif because "ArialMT" resolves
    # on no system).
    ("ArialMT", "Arial", ""),
    ("ArialNarrowMT", "Arial Narrow", ""),
    # Times/Courier's PostScript-flavoured stems: the regular cut adds
    # both "PS" and "MT" together ("TimesNewRomanPSMT"), while a styled
    # cut only adds "PS" to the head before the usual "-BoldMT" tail
    # ("TimesNewRomanPS-BoldMT") -- two different shapes of the same
    # Monotype-suffix problem, both resolved by the same helper.
    ("TimesNewRomanPSMT", "Times New Roman", ""),
    ("TimesNewRomanPS-BoldMT", "Times New Roman", "BoldMT"),
    ("CourierNewPSMT", "Courier New", ""),
    # Already worked before this fix (the dash gives `split_style` a
    # separator to key on), kept here as a guard against regressing the
    # bold+italic case while fixing the no-separator regular case above.
    ("Arial-BoldItalicMT", "Arial", "BoldItalicMT"),
    # A name that merely ENDS in "MT" but whose stem is not a recognised
    # Microsoft family must NOT be stripped -- `_MONOTYPE_STEMS` is a
    # closed table, not a generic "drop a trailing MT" rule.
    ("FooMT", "FooMT", ""),
    # Existing behaviour that must not change: "Comfortaa" does not end
    # in a Monotype suffix at all, and "SourceSansPro" ends in "ro"
    # (lowercase), not "PS" (uppercase) -- the case-sensitive suffix
    # match is what keeps a font plainly named "...Pro" from losing part
    # of its identity the way "Foo-Condensed" already guards against for
    # the dash path.
    ("Comfortaa-Regular", "Comfortaa", "Regular"),
    ("SourceSansPro-It", "SourceSansPro", "It"),
    # Adobe's abbreviated slant token, "It" rather than "Italic" -- the
    # spelling every Source family ships with, and the one
    # `example_input/tes2.pdf` actually embeds
    # ("AAAAAE+SourceSansPro-It"). Left unrecognised, the whole
    # "SourceSansPro-It" became the FAMILY, naming a font no system has
    # anywhere -- the very failure `strip_subset_prefix` exists to
    # prevent, reintroduced one dash further along.
    ("AAAAAE+SourceSansPro-It", "SourceSansPro", "It"),
    ("SourceSansPro-BoldIt", "SourceSansPro", "BoldIt"),
    ("SourceSerifPro-SemiboldIt", "SourceSerifPro", "SemiboldIt"),
    # An unrecognised suffix is NOT a style: keep the whole name as family,
    # or a font genuinely called "Foo-Condensed" loses half its identity.
    ("Foo-Condensed", "Foo-Condensed", ""),
    ("LiberationSerif", "LiberationSerif", ""),
])
def test_split_style(raw, family, style):
    assert fonts.split_style(raw) == (family, style)


def test_describe_reads_the_abbreviated_slant_token_as_italic():
    """`-It` must set `italic`, not just split cleanly. The two halves are
    independent: `split_style` deciding "It" is a style token is what
    saves the FAMILY, and the slant test on that token is what saves the
    ITALIC flag -- on `tes2` both were wrong at once, so the italic run
    reached Word as upright text in a font called "SourceSansPro-It"."""
    assert fonts.describe("AAAAAE+SourceSansPro-It") == {
        "family": "SourceSansPro", "bold": False, "italic": True}
    assert fonts.describe("SourceSansPro-BoldIt") == {
        "family": "SourceSansPro", "bold": True, "italic": True}


def test_describe_reports_family_weight_and_slant():
    assert fonts.describe("CAAAAA+LiberationSerif-Bold") == {
        "family": "LiberationSerif", "bold": True, "italic": False}
    assert fonts.describe("Courier-BoldOblique") == {
        "family": "Courier", "bold": True, "italic": True}
    assert fonts.describe("BAAAAA+LiberationSerif") == {
        "family": "LiberationSerif", "bold": False, "italic": False}
    assert fonts.describe("") == {"family": "", "bold": False, "italic": False}


def test_describe_strips_monotype_suffix_from_the_family():
    """The exact tuples measured from `example_input/tes7.pdf`'s docpack:
    18 body runs of the subset-prefixed regular cut, plus the bold and
    italic cuts that already worked (they have a dash for `split_style`
    to key on). Before this fix, `describe("AAAAAE+ArialMT")` reported
    family "ArialMT" -- a name LibreOffice cannot map, so every regular
    Arial run on tes7 rendered in NotoSerif instead."""
    assert fonts.describe("AAAAAE+ArialMT") == {
        "family": "Arial", "bold": False, "italic": False}
    assert fonts.describe("Arial-BoldMT") == {
        "family": "Arial", "bold": True, "italic": False}
    assert fonts.describe("Arial-ItalicMT") == {
        "family": "Arial", "bold": False, "italic": True}


@pytest.mark.parametrize("raw, expected", [
    # Windows core fonts embed under their FILE STEMS -- no dash, no
    # comma -- so `split_style` never sees a separator to key on and the
    # whole stem would otherwise survive as an unresolvable "family"
    # with the style silently lost (example_input/tes5.pdf: "calibrii",
    # "calibrib"). `_WINDOWS_CORE_FONTS` recovers both halves.
    ("calibrii", {"family": "Calibri", "bold": False, "italic": True}),
    ("calibriz", {"family": "Calibri", "bold": True, "italic": True}),
    # Windows' own bold-italic stem is `calibriz`, but tes5.pdf embeds
    # that cut as "calibribi" -- the `bi` convention Arial and Times use
    # -- and read as a whole-name family it lost both flags AND its
    # family, so the renderer fell back to a serif face for 'Subject'.
    ("calibribi", {"family": "Calibri", "bold": True, "italic": True}),
    ("arialbd", {"family": "Arial", "bold": True, "italic": False}),
    ("trebucit", {"family": "Trebuchet MS", "bold": False, "italic": True}),
    # The bare stem alone, with no suffix at all, is the regular cut.
    ("calibri", {"family": "Calibri", "bold": False, "italic": False}),
    # A subset prefix in front of a Windows stem must still be stripped
    # before the stem/suffix match is attempted.
    ("ABCDEF+calibrib", {"family": "Calibri", "bold": True, "italic": False}),
])
def test_describe_reads_windows_core_font_file_stems(raw, expected):
    assert fonts.describe(raw) == expected


def test_describe_does_not_let_the_windows_table_flag_a_trailing_i_italic():
    """A family that merely ENDS in "i" must not be flagged italic by the
    new table -- it is a closed stem+suffix match, not a generic "ends
    with i" rule, or every family ending in "i" would turn italic."""
    # "Bodoni" is not a Windows core stem at all, so it must fall through
    # to the unchanged existing path (whole name as family, regular).
    assert fonts.describe("Bodoni") == {
        "family": "Bodoni", "bold": False, "italic": False}
    # "SegoeUI-Italic" carries a real dash-separated style word and must
    # be read as italic via the EXISTING `_STYLE_WORDS`/`split_style`
    # path -- not by the new table matching "segoeui" against some
    # accidental suffix of "-Italic", which is not one of that stem's
    # recognised suffixes and so must not fire on it at all.
    assert fonts.describe("SegoeUI-Italic") == {
        "family": "SegoeUI", "bold": False, "italic": True}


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


def test_make_block_takes_its_heading_bold_from_describe():
    """The dependency `describe`'s docstring warns about must be REAL.

    It used to be a mirror, not a dependency: `textlayer._make_block`
    computed its own `"bold" in name.lower()` from the same raw name and
    then separately spliced in `fonts.describe(name)`. Identical values,
    so nothing was broken -- but the rule had two homes, and the
    docstring was a trap in both directions (an "improvement" to
    `describe` would look like it moved heading boundaries when it would
    not, and a refactor of `_make_block` to reuse `describe` would look
    like a no-op when it is precisely the change being warned about).
    `_make_block` now reads the value from `describe`, so this asserts
    the wiring rather than the arithmetic: monkeypatching `describe` to
    report bold must move the role.
    """
    from dockit.ingest import textlayer

    # A plain 10pt line against a 10pt body baseline: not big enough to be
    # a heading on size, so `bold and size > body_size` is the only route.
    group = [[{"text": "Ringkasan", "fontname": "Helvetica", "size": 10.5,
               "x0": 10.0, "x1": 60.0, "top": 10.0, "bottom": 20.0}]]
    assert textlayer._make_block(group, 1, 10.0)["role"] == "body"

    real = fonts.describe
    try:
        fonts.describe = lambda name: {**real(name), "bold": True}
        block = textlayer._make_block(group, 1, 10.0)
    finally:
        fonts.describe = real
    assert block["role"] == "heading"
    assert block["font"]["bold"] is True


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


@pytest.mark.parametrize("raw, anonymous", [
    ("CIDFont+F1", True), ("F12", True), ("ABCDEF+F3", True), ("CIDFont+F7", True),
    ("ABCDEF+Arial-BoldMT", False), ("Cambria", False), ("F1Sans", False),
])
def test_is_anonymous_names_the_placeholders_some_producers_write(raw, anonymous):
    assert fonts.is_anonymous(raw) is anonymous


@pytest.mark.parametrize("full, family, bold, italic", [
    ("Times New Roman Italique", "Times New Roman", False, True),
    ("Arial Gras", "Arial", True, False),
    ("Times New Roman", "Times New Roman", False, False),
    ("Cambria Bold Italic", "Cambria", True, True),
    ("Calibri", "Calibri", False, False),
])
def test_describe_full_name_reads_localised_style_words_and_keeps_roman(full, family, bold, italic):
    assert fonts.describe_full_name(full) == {"family": family, "bold": bold, "italic": italic}
