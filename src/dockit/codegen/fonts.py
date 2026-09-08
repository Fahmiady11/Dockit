"""Map an embedded PDF font name onto a TCPDF/FPDF core font.

This is where these conversions usually break, so unmapped families fall back
to helvetica and the caller is expected to surface a warning.
"""

CORE = {
    "helvetica": ("helvetica", ("helvetica", "arial", "liberationsans", "sans")),
    "times": ("times", ("times", "timesnewroman", "liberationserif", "serif")),
    "courier": ("courier", ("courier", "couriernew", "liberationmono", "mono")),
    "symbol": ("symbol", ("symbol",)),
    "zapfdingbats": ("zapfdingbats", ("zapfdingbats", "dingbats")),
}
FALLBACK = "helvetica"


def map_font(font: dict | None) -> tuple[str, str, str | None]:
    """`(family, style, warning)` for one block, run or cell font record.

    `family`, `bold` and `italic` are read in preference to the embedded
    name: `AAAAAV+Garamond-Bold` normalises to `garamondbold`, which
    matches no alias, while `family` carries the clean `Garamond`. The
    name-substring heuristic survives only as the fallback for a v1
    pack's font record, which carries neither key.

    `warning` is non-None exactly when the family fell back. This is the
    whole of the silent-fallback fix: the mapping itself does not improve
    -- we stay inside the five core fonts by design -- its silence ends.
    """
    font = font or {}
    embedded = (font.get("name") or "").split("+")[-1]
    lowered = embedded.lower().replace(" ", "").replace("-", "").replace("_", "")

    if "bold" in font or "italic" in font:
        style = (("B" if font.get("bold") else "")
                 + ("I" if font.get("italic") else ""))
    else:
        style = ""
        if "bold" in lowered or lowered.endswith("bd"):
            style += "B"
        if "italic" in lowered or "oblique" in lowered:
            style += "I"

    declared = (font.get("family") or "").lower().replace(" ", "")
    for candidate in (declared, lowered):
        if not candidate:
            continue
        for canonical, aliases in CORE.values():
            if any(alias in candidate for alias in aliases):
                return canonical, style, None

    label = font.get("family") or embedded or "unknown"
    return FALLBACK, style, f"{label} -> {FALLBACK} (core-font fallback)"
