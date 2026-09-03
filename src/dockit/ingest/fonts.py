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
})

# Trailing foundry initials seen on real names: Arial-BoldMT,
# TimesNewRomanPS-BoldMT. Stripped only to test the token against
# _STYLE_WORDS; the token itself is returned unchanged.
_FOUNDRY_SUFFIX = re.compile(r"(mt|ps|std|pro)$")


def strip_subset_prefix(name: str) -> str:
    return _SUBSET_PREFIX.sub("", name or "")


def split_style(name: str) -> tuple[str, str]:
    """`(family, style_token)`; `style_token` is "" when the name carries no
    recognised style suffix, in which case the whole name is the family."""
    bare = strip_subset_prefix(name)
    for separator in ("-", ","):
        head, sep, tail = bare.rpartition(separator)
        if not sep or not head:
            continue
        probe = _FOUNDRY_SUFFIX.sub("", tail.lower())
        if probe in _STYLE_WORDS:
            return head, tail
    return bare, ""


def describe(name: str) -> dict:
    """`{"family", "bold", "italic"}` for a raw PDF font name.

    `bold` is computed from the RAW substring, not from the parsed style
    token, and must stay that way: role classification consults it (see
    textlayer._make_block), so deriving it differently would move heading
    boundaries as a side effect of a font-metadata change. `family` and
    `italic` come from the parsed token.
    """
    name = name or ""
    family, style = split_style(name)
    token = style.lower()
    return {
        "family": family,
        "bold": "bold" in name.lower(),
        "italic": "italic" in token or "oblique" in token,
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
