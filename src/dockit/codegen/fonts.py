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


def map_font(name: str) -> tuple[str, str]:
    """Return (family, style) where style is '', 'B', 'I' or 'BI'."""
    raw = (name or "").split("+")[-1]
    lowered = raw.lower().replace(" ", "").replace("-", "").replace("_", "")

    style = ""
    if "bold" in lowered or lowered.endswith("bd"):
        style += "B"
    if "italic" in lowered or "oblique" in lowered:
        style += "I"

    for family, (canonical, aliases) in CORE.items():
        if any(alias in lowered for alias in aliases):
            return canonical, style
    return FALLBACK, style
