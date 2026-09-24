"""Font-string and colour normalisation.

Deliberately pure: no pdfplumber, no python-docx, nothing that needs a
document. A PDF font name is a small string-parsing problem with a lot of
producer-specific spellings, and the only way to keep it honest is to pin
every spelling in a table of examples (see tests/test_ingest_fonts.py).
"""

import collections
import re

# A PDF subset prefix is exactly six uppercase letters and a '+', e.g.
# "BAAAAA+LiberationSerif". Passed to Word verbatim it names a font no
# system has, and Word substitutes silently -- which is why the family has
# to be split out before it reaches a converter.
_SUBSET_PREFIX = re.compile(r"^[A-Z]{6}\+")

# Style tokens are matched against a closed list rather than "anything
# after the dash", because a suffix is not always a style: a font really
# called "Foo-Condensed" would otherwise be reported as family "Foo".
# Order matters only for readability; matching is exact (case-insensitive)
# against the token with any trailing foundry initials removed.
_STYLE_WORDS = frozenset({
    "regular", "roman", "book", "normal",
    "bold", "italic", "oblique", "bolditalic", "boldoblique",
    "light", "lightitalic", "medium", "mediumitalic",
    "semibold", "semibolditalic", "demibold",
    "black", "blackitalic", "heavy",
    # Adobe abbreviates Italic to "It" -- the spelling every Source
    # family ships with, and the one `example_input/tes2.pdf` embeds
    # ("AAAAAE+SourceSansPro-It"). Unlisted, the abbreviation is not a
    # style token at all, so the whole "SourceSansPro-It" survives as
    # the FAMILY: a font name no system resolves, silently substituted
    # by Word -- exactly what `strip_subset_prefix` exists to prevent,
    # one dash further along. One entry per weight already above, since
    # the abbreviation composes the same way the full word does.
    "it", "boldit", "lightit", "mediumit",
    "semiboldit", "demiboldit", "blackit", "heavyit",
})

# Trailing foundry initials seen on real names: Arial-BoldMT,
# TimesNewRomanPS-BoldMT. Stripped only to test the token against
# _STYLE_WORDS; the token itself is returned unchanged.
_FOUNDRY_SUFFIX = re.compile(r"(mt|ps|std|pro)$")

# Monotype's own font converter appends "MT" (regular cuts: ArialMT) or
# "PS"/"PSMT" (Times/Courier's PostScript-flavoured stems: CourierNewPSMT,
# or TimesNewRomanPS- before a dash-separated style like "-BoldMT") to the
# FAMILY half of the name -- a separate, family-side suffix from the
# STYLE-side "MT" that `_FOUNDRY_SUFFIX` already strips off tokens like
# "BoldMT" before matching them against `_STYLE_WORDS`. Left on the
# family, "ArialMT" (no separator for `split_style` to key on at all,
# same shape problem as the Windows file-stem names above) reports family
# "ArialMT" -- a name no system resolves, so LibreOffice silently
# substitutes a serif face for every regular Arial run (`tes7.pdf`).
#
# Order matters: "PSMT" must be tried before the plain "MT" it contains,
# or "TimesNewRomanPSMT" would strip to "TimesNewRomanPS" -- not a table
# key -- and never reach the correct "TimesNewRoman" stem at all.
_MONOTYPE_SUFFIXES = ("PSMT", "MT", "PS")

# The CamelCase stem left after stripping a Monotype suffix is expanded to
# its spaced Microsoft family name via this closed table -- NOT a regex on
# capital letters, which would also mangle a font that is simply called
# "Comfortaa" or "SourceSansPro" the moment it happened to end in "MT" or
# "PS". Matching is exact-key, so a stem with no entry here (e.g. "Foo"
# from "FooMT") is left exactly as `_strip_monotype_suffix` found it.
_MONOTYPE_STEMS: dict[str, str] = {
    "Arial": "Arial",
    "ArialNarrow": "Arial Narrow",
    "ArialBlack": "Arial Black",
    "TimesNewRoman": "Times New Roman",
    "CourierNew": "Courier New",
    "Verdana": "Verdana",
    "Tahoma": "Tahoma",
    "Georgia": "Georgia",
    "TrebuchetMS": "Trebuchet MS",
    "Calibri": "Calibri",
    "Cambria": "Cambria",
    "Symbol": "Symbol",
    "Wingdings": "Wingdings",
}


def _strip_monotype_suffix(family: str) -> str:
    """Strip a trailing Monotype `MT`/`PSMT`/`PS` from `family` and expand
    the remaining CamelCase stem to its spaced Microsoft family name --
    but ONLY when that stem is an exact key in `_MONOTYPE_STEMS`; anything
    else (an unrecognised stem, or no matching suffix at all) is returned
    unchanged. The suffixes are matched case-sensitively, which is what
    keeps this from firing on "SourceSansPro" (ends in "ro", not "PS")
    even though both end in two letters.
    """
    for suffix in _MONOTYPE_SUFFIXES:
        if family.endswith(suffix):
            stem = family[:-len(suffix)]
            spaced = _MONOTYPE_STEMS.get(stem)
            if spaced is not None:
                return spaced
    return family

# Windows core fonts embed under their FILE STEMS, with no separator at
# all between family and style ("calibrib", not "Calibri-Bold"), so
# `split_style`'s dash/comma partitioning never sees a style token to
# match against `_STYLE_WORDS` -- the whole stem survives as an
# unresolvable "family" and the style is silently lost. There is no
# separator to recover here, so this is a second, closed table keyed on
# the exact stems Windows ships, each mapped to its exact suffix set --
# NOT a generic "ends with i means italic" rule, which would also flag
# any family that plainly ends in "i" (Bodoni, or "SegoeUI-Italic" before
# its "-Italic" is even split off) as italic. Two suffix shapes exist
# among these stems: b/i/z (Calibri, Cambria, Verdana, Georgia, Segoe UI)
# and bd/i/bi (Arial, Times New Roman, Cour[ier], and Tahoma which has no
# italic cut at all); Trebuchet MS uses bd/it/bi. `""` is the suffix for
# the bare stem, i.e. the regular cut.
_WINDOWS_CORE_FONTS: dict[str, tuple[str, dict[str, tuple[bool, bool]]]] = {
    # Windows ships the bold-italic cut of these five as `<stem>z`, but a
    # PDF embeds whatever the generator's font converter was handed, and
    # `<stem>bi` is the name the other core families use for that cut:
    # `tes5.pdf` embeds its bold-italic Calibri as "calibribi" (pdffonts),
    # the face its table header's 'Subject' is set in. Still an exact
    # stem+suffix match, so nothing else can fire on it.
    "calibri": ("Calibri", {"": (False, False), "b": (True, False),
                             "i": (False, True), "z": (True, True),
                             "bi": (True, True)}),
    "cambria": ("Cambria", {"": (False, False), "b": (True, False),
                             "i": (False, True), "z": (True, True),
                             "bi": (True, True)}),
    "verdana": ("Verdana", {"": (False, False), "b": (True, False),
                             "i": (False, True), "z": (True, True),
                             "bi": (True, True)}),
    "georgia": ("Georgia", {"": (False, False), "b": (True, False),
                             "i": (False, True), "z": (True, True),
                             "bi": (True, True)}),
    "segoeui": ("Segoe UI", {"": (False, False), "b": (True, False),
                              "i": (False, True), "z": (True, True),
                              "bi": (True, True)}),
    "arial": ("Arial", {"": (False, False), "bd": (True, False),
                         "i": (False, True), "bi": (True, True)}),
    "times": ("Times New Roman", {"": (False, False), "bd": (True, False),
                                   "i": (False, True), "bi": (True, True)}),
    "tahoma": ("Tahoma", {"": (False, False), "bd": (True, False)}),
    "cour": ("Courier New", {"": (False, False), "bd": (True, False),
                              "i": (False, True), "bi": (True, True)}),
    "trebuc": ("Trebuchet MS", {"": (False, False), "bd": (True, False),
                                 "it": (False, True), "bi": (True, True)}),
}


def _match_windows_core_font(name: str) -> tuple[str, bool, bool] | None:
    """`(family, bold, italic)` when `name`, subset-prefix stripped and
    lowercased, is EXACTLY one of `_WINDOWS_CORE_FONTS`'s stems plus one
    of that stem's own suffixes -- else `None`, so anything not an exact
    hit falls through to the existing dash/comma path unchanged."""
    bare_lower = strip_subset_prefix(name).lower()
    for stem, (family, suffixes) in _WINDOWS_CORE_FONTS.items():
        if not bare_lower.startswith(stem):
            continue
        suffix = bare_lower[len(stem):]
        if suffix in suffixes:
            bold, italic = suffixes[suffix]
            return family, bold, italic
    return None


def strip_subset_prefix(name: str) -> str:
    return _SUBSET_PREFIX.sub("", name or "")


def split_style(name: str) -> tuple[str, str]:
    """`(family, style_token)`; `style_token` is "" when the name carries no
    recognised style suffix, in which case the whole name is the family.

    Whichever family half is about to be returned -- the dash/comma head,
    or the whole bare name when no separator was found at all -- is passed
    through `_strip_monotype_suffix` first, so "ArialMT" (no separator to
    split on) and "TimesNewRomanPS" (the head of "TimesNewRomanPS-BoldMT")
    both reach a table-recognised family instead of surviving as a
    Monotype-suffixed name no system can resolve.
    """
    bare = strip_subset_prefix(name)
    for separator in ("-", ","):
        head, sep, tail = bare.rpartition(separator)
        if not sep or not head:
            continue
        probe = _FOUNDRY_SUFFIX.sub("", tail.lower())
        if probe in _STYLE_WORDS:
            return _strip_monotype_suffix(head), tail
    return _strip_monotype_suffix(bare), ""


_ANONYMOUS_FACE = re.compile(r"^(?:CIDFont\+)?F\d+$|^CIDFont$|^Font\d*$")

# Style words as localised Windows builds write them into a face's full
# name -- `example_input`-class PDFs from a French Windows carry
# "Times New Roman Italique" and "Arial Gras" (`custom-report-ai` job
# a1d5fcd8). Value: which of bold/italic the word means.
_LOCALISED_STYLE_WORDS = {
    "gras": "bold", "italique": "italic",            # fr
    "fett": "bold", "kursiv": "italic",              # de
    "negrita": "bold", "cursiva": "italic",          # es
    "grassetto": "bold", "corsivo": "italic",        # it
    "vet": "bold", "cursief": "italic",              # nl
    "tebal": "bold", "miring": "italic",             # id
}


def is_anonymous(name: str) -> bool:
    """True for a PDF font name that names nothing: the `CIDFont+F1`,
    `F2` placeholders some producers (Qt, older LibreOffice exports)
    write for every embedded face. Nothing can be recovered from the
    name; the embedded file itself may still say what it is -- see
    `fontfiles.infer_face`."""
    return bool(_ANONYMOUS_FACE.match(strip_subset_prefix(name or "").strip()))


def describe_full_name(full_name: str) -> dict:
    """`describe()` for a face's FULL name as its `name` table spells it
    ("Times New Roman Italique"), where the style is trailing words --
    localised ones included -- rather than a hyphenated suffix."""
    words = (full_name or "").replace("-", " ").split()
    bold = italic = False
    while words:
        token = words[-1].lower()
        if token in _LOCALISED_STYLE_WORDS:
            if _LOCALISED_STYLE_WORDS[token] == "bold":
                bold = True
            else:
                italic = True
        elif token in _STYLE_WORDS:
            # "Roman" is a style word ("Book Roman") except in the one
            # family name that ends in it.
            if token == "roman" and [w.lower() for w in words[-3:-1]] == ["times", "new"]:
                break
            bold = bold or "bold" in token or token in ("black", "heavy")
            italic = italic or "italic" in token or "oblique" in token
        else:
            break
        words.pop()
    return {"family": " ".join(words), "bold": bold, "italic": italic}


def describe(name: str) -> dict:
    """`{"family", "bold", "italic"}` for a raw PDF font name.

    `bold` is computed from the RAW substring, not from the parsed style
    token, and must stay that way: role classification consults it --
    textlayer._make_block takes its heading-scoring `bold` from THIS
    function's result (one rule, one home), so deriving it differently
    here would move heading boundaries as a side effect of what looks
    like a font-metadata change. `family` and `italic` come from the
    parsed token.

    Windows core fonts are checked first: their file-stem names carry no
    separator for `split_style` to key on, so an exact hit in
    `_WINDOWS_CORE_FONTS` reports `bold`/`italic` from that stem's own
    table instead of the substring/token rules below -- the whole point
    is recovering a style that the separator-based path cannot see at
    all (a name like "calibrib" contains no substring "bold").
    """
    name = name or ""
    windows_match = _match_windows_core_font(name)
    if windows_match is not None:
        family, bold, italic = windows_match
        return {"family": family, "bold": bold, "italic": italic}
    family, style = split_style(name)
    token = style.lower()
    return {
        "family": family,
        "bold": "bold" in name.lower(),
        # `endswith("it")` covers Adobe's abbreviation without loosening
        # the test into a substring search: `token` has already been
        # matched against `_STYLE_WORDS`, and no non-slanted member of
        # that set ends in "it" (regular, roman, book, normal, bold,
        # light, medium, semibold, demibold, black, heavy). A raw
        # substring test would be wrong here -- it is the closed list
        # that makes the suffix safe to read.
        "italic": ("italic" in token or "oblique" in token
                   or token.endswith("it")),
    }


def color_to_hex(raw) -> str | None:
    """pdfplumber's `non_stroking_color` -> "#rrggbb", or None if unknown.

    A 1-tuple is grayscale, a 3-tuple RGB, a 4-tuple CMYK -- both of the
    first two appear in a single real document. Anything else reports
    unknown rather than inventing a colour, because a wrong colour is
    worse than an absent one for a template a human will edit.
    """
    if not isinstance(raw, (tuple, list)) or not raw:
        return None
    try:
        values = [float(v) for v in raw]
    except (TypeError, ValueError):
        return None
    if len(values) == 1:
        gray = values[0]
        rgb = (gray, gray, gray)
    elif len(values) == 3:
        rgb = tuple(values)
    elif len(values) == 4:
        c, m, y, k = values
        rgb = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    else:
        return None
    channels = [max(0, min(255, round(v * 255))) for v in rgb]
    return "#{:02x}{:02x}{:02x}".format(*channels)


def size_is_estimated(font: dict | None) -> bool:
    """True when a font dict's `size` is a glyph-height ESTIMATE, not a
    real point size a converter may write into a document.

    ingest/ocr.py is explicit that an OCR word's height "is a
    bounding-box measurement that genuinely varies with ascenders and
    descenders" -- on a real scan the same body text measured 8.4 where
    its digital source says 11.0, 24% too small. Writing that into Word
    as a point size fabricates a measurement, which the spec's non-goals
    ("size from glyph height") and the plan's Done-when #4 ("its
    converted output sets no font at all") both rule out.

    The discriminator is the shape ocr.py writes and nothing else does:
    `name == "ocr"` with `family` unknown. A dedicated flag on the
    manifest was the alternative and was not worth widening the
    contract for a single producer.
    """
    if not font:
        return False
    return font.get("name") == "ocr" and font.get("family") is None


def color_in(chars, bbox) -> str | None:
    """Dominant fill colour of the characters centred inside `bbox`.

    Colour is read from a page's CHARACTERS, never by adding
    `non_stroking_color` to `extract_words(extra_attrs=...)`. That looks
    like the obvious place for it and is a trap: `extra_attrs` splits a
    word wherever the attribute changes, so asking for colour there
    changes word segmentation -- which in textlayer.py feeds _lines,
    _columns and the gap thresholds, i.e. the block segmentation that is
    off-limits. Doing it the same way everywhere means the two call sites
    (textlayer._assign_colors and tables._font_of) cannot drift apart.

    Dominant, not first: a single differently-coloured glyph must not
    repaint the run it sits in. Returns None when nothing measurable
    falls inside the box.

    Takes plain dicts (pdfplumber's `page.chars` shape), keeping this
    module free of any document dependency.
    """
    x0, top, x1, bottom = bbox
    values = [tuple(char["non_stroking_color"])
              for char in chars
              if char.get("non_stroking_color") is not None
              and x0 <= (char["x0"] + char["x1"]) / 2 <= x1
              and top <= (char["top"] + char["bottom"]) / 2 <= bottom]
    return color_to_hex(dominant(values))


def baseline_in(chars, bbox) -> float | None:
    """The baseline (top-down y) of the characters centred inside `bbox`.

    A line's bbox says nothing about where its glyphs sit on it:
    pdfminer's char box runs from `baseline + Descent` up exactly one
    font size, and `Descent` is whatever the PDF's font descriptor says
    -- 0.20em on `tes3`'s Metropolis, 0.26 on `tes`'s Garamond, 0.44 on
    the Liberation Serif LibreOffice embeds in `tes10`/`tes11`. A
    renderer that puts the text `bbox_top + ascent` down, as a browser
    does, lands it up to a third of an em below the source. The text
    matrix carries the truth: its `f` IS the baseline, and a char's
    `top` is `page_height - y1`, so the baseline in the page's own
    top-down space is `top + (y1 - f)` without knowing the page height.

    Median, not mean, so a superscript or a straddling glyph cannot
    drag it. None for rotated text (a matrix with shear), for chars
    that carry no matrix, and for a box nothing measurable lies in --
    the consumer then falls back to the bbox, as it always did.

    Takes plain dicts (pdfplumber's `page.chars` shape), like `color_in`.
    """
    x0, top, x1, bottom = bbox
    values = []
    for char in chars:
        matrix = char.get("matrix")
        if (not matrix or len(matrix) < 6 or char.get("y1") is None
                or abs(matrix[1]) > 1e-6 or abs(matrix[2]) > 1e-6
                or matrix[3] <= 0):
            continue
        if not (x0 <= (char["x0"] + char["x1"]) / 2 <= x1
                and top <= (char["top"] + char["bottom"]) / 2 <= bottom):
            continue
        values.append(float(char["top"]) + float(char["y1"])
                      - float(matrix[5]))
    if not values:
        return None
    values.sort()
    return round(values[len(values) // 2], 2)


def dominant(values: list):
    """The most common non-None value, ties broken by first appearance.

    Used for "what font/colour is this block, really" where a single stray
    glyph must not outvote the run it sits in. Counter.most_common is
    insertion-ordered for equal counts on Python 3.7+, which gives the
    tie-break for free.
    """
    counts = collections.Counter(v for v in values if v is not None)
    if not counts:
        return None
    return counts.most_common(1)[0][0]
