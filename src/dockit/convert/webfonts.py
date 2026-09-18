"""CSS `font-family` stacks for the fonts a PDF actually embeds.

A PDF names its fonts absolutely -- `Garamond`, `Calibri`, `Metropolis` --
and `convert/html.py` used to pass that name through as the WHOLE CSS
value (`font-family:"Garamond"`), with no fallback at all. Not one font in
this repo's corpus is a face a browser is guaranteed to have, so the
browser silently substituted its own default, and that default is WIDER
than every text face the corpus embeds. Measured with fontTools, as the
total advance width of each document's own glyph run under the candidate
face divided by the width the PDF itself records:

    embedded face          today's silent substitute   this table's head
    Calibri (tes5)         Noto Serif       +20.7%     Carlito       0.0%
    SourceSansPro (tes2)   Noto Serif       +18.5%     Carlito      -2.0%
    ArialMT (tes7)         Noto Serif       +10.6%     Lib. Sans     0.0%
    Garamond (tes)         Noto Serif        +5.4%     Lib. Serif   +1.7%
    Times-Roman (tes6)     Noto Serif        +4.0%     Lib. Serif    0.0%

That width error is the whole bug. `html.py` lays every block out
`position:absolute` at its source bbox, so a block is a fixed-width box
that does not affect its siblings: text 20% too wide wraps to a second
line, the block grows downward, and it overprints the block positioned
below it rather than pushing it down. A family that resolves to something
close in width simply does not wrap, so nothing overlaps.

Unlike `codegen/fonts.py`, which has to commit to ONE of FPDF's five core
faces because a PDF carries no fallback mechanism of its own, a CSS
`font-family` is a PRIORITY LIST. So nothing here replaces a font: each
entry names the real face first -- a viewer who actually has Garamond
still gets Garamond -- then progressively-degraded substitutes, then a
generic keyword that is guaranteed to resolve to something. Ordering
within a stack is "most faithful first", with the metric-verified free
clones (Carlito for Calibri, Caladea for Cambria, Liberation Sans/Serif
for Arial/Times) placed ahead of merely-similar faces.
"""

import re

# The five CSS generic keywords this module ever emits. They are the only
# entries written UNQUOTED, which is what makes them keywords rather than
# the name of a font someone might actually have installed.
_GENERIC = frozenset({"serif", "sans-serif", "monospace", "cursive"})

# Shared tails, so the metric-verified workhorses stay in one place. Each
# already ends in its generic keyword.
_SERIF_TAIL = ("Times New Roman", "Liberation Serif", "Nimbus Roman", "serif")
_SANS_TAIL = ("Arial", "Liberation Sans", "Nimbus Sans", "sans-serif")
_MONO_TAIL = ("Courier New", "Liberation Mono", "Nimbus Mono PS", "monospace")

# Keyed on the NORMALISED family (see `_key`), so "Times New Roman",
# "TimesNewRoman" and "times new roman" are one entry, and the spelling
# `ingest/fonts.py:describe` happens to produce does not have to be
# guessed at here.
_STACKS: dict[str, tuple[str, ...]] = {
    # tes.pdf, tes4.pdf. There is no free metric clone of Garamond, so the
    # real Garamonds are named first and Liberation Serif (+1.7% on tes,
    # 0.0% on tes4's bold cut) carries the layout when none is present.
    "garamond": ("Garamond", "Garamond MT", "EB Garamond",
                 "Adobe Garamond Pro", "Cormorant Garamond", *_SERIF_TAIL),
    # tes5.pdf, tes7.pdf. Carlito is a TRUE metric clone of Calibri
    # (measured 0.9999 on tes5's own 1678-glyph run), which is why it
    # comes before any merely-similar humanist sans.
    "calibri": ("Calibri", "Carlito", "Lato", "Segoe UI",
                "Liberation Sans", "sans-serif"),
    # Not in the corpus, but `ingest/fonts.py` recognises Cambria in both
    # its Monotype and its Windows file-stem table, so a pack can carry
    # it. Caladea is to Cambria what Carlito is to Calibri.
    "cambria": ("Cambria", "Caladea", "Georgia", "Liberation Serif", "serif"),
    # tes3.pdf, whole document, all semibold. A geometric sans: Montserrat
    # and Poppins are the faces it is actually related to; Liberation Sans
    # measures -1.1% against the semibold cut and holds the line lengths.
    "metropolis": ("Metropolis", "Montserrat", "Poppins", *_SANS_TAIL),
    # tes4.pdf's signature line. A formal SCRIPT face with no free clone.
    # Caladea happens to measure 0.998 against it, but naming a serif here
    # would claim a resemblance that is not there -- the same call
    # codegen/fonts.py makes when it deliberately leaves Pristina out of
    # its NEAREST table -- so the stack stays inside the script class and
    # ends in `cursive`.
    "pristina": ("Pristina", "Lucida Handwriting", "Segoe Script",
                 "Brush Script MT", "Z003", "cursive"),
    # tes2.pdf. Adobe's open face: Source Sans 3 is its current release,
    # and Carlito (-2.0%) is the closest installed stand-in because Source
    # Sans is a narrow humanist sans of Calibri's proportions, not Arial's.
    "sourcesanspro": ("Source Sans Pro", "Source Sans 3", "Carlito",
                      "Segoe UI", *_SANS_TAIL),
    "sourcesans3": ("Source Sans 3", "Source Sans Pro", "Carlito",
                    "Segoe UI", *_SANS_TAIL),
    # tes7.pdf. Liberation Sans and Arimo are both metric clones of Arial
    # (measured 1.0002 on tes7's run).
    "arial": ("Arial", "Liberation Sans", "Arimo", "Helvetica",
              "Nimbus Sans", "sans-serif"),
    "arialnarrow": ("Arial Narrow", "Liberation Sans Narrow",
                    "Nimbus Sans Narrow", "Arial", "sans-serif"),
    "arialblack": ("Arial Black", "Arial", "Liberation Sans", "sans-serif"),
    # tes2.pdf's stray runs, and the base-14 name every generator reaches
    # for. Arial is Helvetica's metric twin and is far more widely present.
    "helvetica": ("Helvetica", "Arial", "Liberation Sans", "Arimo",
                  "Nimbus Sans", "sans-serif"),
    "helveticaneue": ("Helvetica Neue", "Helvetica", "Arial",
                      "Liberation Sans", "sans-serif"),
    # tes6.pdf embeds the base-14 `Times-Roman`, which `split_style` reports
    # as the family "Times"; Word's PDFs spell the same face "Times New
    # Roman". Both spellings key here. Liberation Serif measured 1.0000.
    "times": ("Times New Roman", "Times", "Liberation Serif", "Tinos",
              "Nimbus Roman", "serif"),
    "timesnewroman": ("Times New Roman", "Times", "Liberation Serif",
                      "Tinos", "Nimbus Roman", "serif"),
    "courier": ("Courier New", "Courier", "Liberation Mono", "Cousine",
                "Nimbus Mono PS", "monospace"),
    "couriernew": ("Courier New", "Courier", "Liberation Mono", "Cousine",
                   "Nimbus Mono PS", "monospace"),
    "georgia": ("Georgia", "Gelasio", "Liberation Serif",
                "Times New Roman", "serif"),
    "verdana": ("Verdana", "DejaVu Sans", "Bitstream Vera Sans",
                "Liberation Sans", "sans-serif"),
    "tahoma": ("Tahoma", "Verdana", "DejaVu Sans", "Liberation Sans",
               "sans-serif"),
    "trebuchetms": ("Trebuchet MS", "Fira Sans", "DejaVu Sans",
                    "Liberation Sans", "sans-serif"),
    "segoeui": ("Segoe UI", "Selawik", "Carlito", "Liberation Sans",
                "sans-serif"),
    # Symbol fonts carry no text class at all. They still need SOME
    # terminal keyword or the whole declaration can resolve to nothing, but
    # the substitutes stay inside the symbol repertoire.
    "symbol": ("Symbol", "Standard Symbols PS", "OpenSymbol", "serif"),
    "wingdings": ("Wingdings", "OpenSymbol", "sans-serif"),
    "zapfdingbats": ("ZapfDingbats", "D050000L", "OpenSymbol", "sans-serif"),
}

# For a family with no table entry, the class is guessed from the name and
# the matching tail is appended. Order matters twice over: "sans" is tested
# before "serif" because "SansSerif" contains both and is a sans, and the
# mono/script tests come first because "Courier" and "Chancery" would
# otherwise be read as serif. Weight words ("Book", "Medium") are
# deliberately NOT hints -- "Gotham Book" is a sans.
_CLASS_HINTS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("mono", "courier", "consol", "typewriter"), _MONO_TAIL),
    (("script", "hand", "brush", "cursive", "calligr", "chancery",
      "signature"), ("Segoe Script", "Brush Script MT", "cursive")),
    (("sans", "grotesk", "grotesque", "gothic", "helvet", "arial",
      "futura", "avenir", "verdana", "tahoma"), _SANS_TAIL),
    (("serif", "roman", "times", "garamond", "georgia", "slab",
      "minion", "baskerville", "caslon", "playfair"), _SERIF_TAIL),
)

# The tail for a family whose name gives no hint at all. Sans, for two
# reasons that agree: it is the majority class among the corpus's embedded
# faces, and every candidate in it is NARROWER than the serif the browser
# would otherwise have picked -- and only too-WIDE text wraps and overlaps.
_DEFAULT_TAIL = _SANS_TAIL

_NON_KEY = re.compile(r"[^a-z0-9]+")


def _key(family: str) -> str:
    """Normalised lookup key: lowercase, punctuation and spaces removed.

    So "Times New Roman", "TimesNewRoman" and "times-new-roman" are one
    key, and callers never have to match the exact spelling that
    `ingest/fonts.py:describe` produced for a given producer's font name.
    """
    return _NON_KEY.sub("", (family or "").lower())


def _quote(name: str) -> str:
    """A stack entry as CSS: generic keywords bare, real families quoted.

    Quoting every family name (rather than only the ones with spaces) is
    what keeps a name that happens to collide with a keyword -- or with a
    CSS-wide value like `inherit` -- from being read as one.
    """
    return name if name in _GENERIC else f'"{name}"'


def substitutes_for(family: str | None) -> tuple[str, ...]:
    """The faces that stand in for `family` when it is missing, most
    faithful first, ending in the CSS generic keyword for its class --
    the same order `stack_for` writes, without `family` itself.

    Empty exactly when there is no family. `convert/docx.py` declares
    each face it uses from this: the generic keyword is the class a
    reader substitutes by, and the first named substitute is the one a
    reader asks for by name before it falls back on the class.
    """
    key = _key(family)
    if not key:
        return ()
    entries = _STACKS.get(key)
    if entries is None:
        entries = _DEFAULT_TAIL
        for hints, candidates in _CLASS_HINTS:
            if any(hint in key for hint in hints):
                entries = candidates
                break
    return tuple(entry for entry in entries
                 if entry.lower() != family.lower())


def stack_for(family: str | None) -> str | None:
    """A complete CSS `font-family` value for `family`, or None.

    None exactly when there is no family to render -- the caller then
    writes no `font-family` at all and the page's own default applies,
    which is the existing behaviour for a font record with no family.

    The requested family always leads the stack, so a viewer who has the
    real face still gets it; the substitutes only ever decide what happens
    when it is missing. Deduplication is CASE-insensitive but not
    SPACING-insensitive, which is the point: "Times" and "Times New Roman"
    from the table's own entry collapse to one, while a producer's
    run-together "SourceSansPro" is kept ALONGSIDE the real "Source Sans
    Pro" -- they are two different CSS family names and only the second
    one resolves anywhere.
    """
    entries = substitutes_for(family)
    if not entries:
        return None
    seen: set[str] = set()
    stack = []
    for entry in (family, *entries):
        if entry.lower() in seen:
            continue
        seen.add(entry.lower())
        stack.append(entry)
    return ",".join(_quote(entry) for entry in stack)
