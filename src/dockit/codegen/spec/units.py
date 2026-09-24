"""Units and vocabulary of recipe v1 (SKEMA-v1.md in the SIAKAD repo).

Everything the emitter writes into a recipe passes through here: points
become millimetres, codegen's core-font names become the three exact-case
families the validator accepts, colours become `#rrggbb`, and literal
text is made safe for the placeholder grammar. Nothing here raises; a
value the recipe cannot hold degrades and says so in a warning.
"""

import re
import unicodedata

PT_PER_MM = 72 / 25.4

# FPDF's default cell margin in tcetak2's 'mm' unit: 28.35pt / k / 10.
# A left-aligned `Cell` starts its ink this far right of its x.
CMARGIN_MM = 1.0

# Same constant `emit.run_lines` solves an FPDF Cell's y from: the
# baseline sits at y + h/2 + 0.3 * font size.
FPDF_BASELINE_FACTOR = 0.3

# codegen's `fonts.map_font` canonical names -> the validator's whitelist.
FAMILY = {"helvetica": "Arial", "times": "Times", "courier": "Courier"}
STYLES = ("", "B", "I", "BI", "BU", "U")
MIN_FONT, MAX_FONT = 4.0, 40.0

# F0 report M7: specks under 2pt (a producer's watermark line) are noise.
MIN_TEXT_PT = 2.0

MAX_TEXT_BYTES = 1000
ALIGN = {"left": "L", "center": "C", "right": "R", "justify": "L"}


def mm(pt, digits: int = 1) -> float:
    """Points -> millimetres. One decimal: the recipe is read by people
    and by F3's AI mapper, and 0.05mm is below what either can see."""
    return round(float(pt) / PT_PER_MM, digits)


def font(family: str, style: str, size: float) -> tuple[list, str | None]:
    """`([Family, style, size], warning)` in the recipe's font vocabulary."""
    warning = None
    mapped = FAMILY.get(family)
    if mapped is None:
        mapped = "Arial"
        warning = f"font {family} -> Arial (recipe v1 has Arial|Times|Courier only)"
    style = "".join(flag for flag in "BIU" if flag in (style or "").upper())
    if style not in STYLES:
        style = style.replace("U", "")
        warning = warning or f"font style {style}U -> {style} (recipe v1 style set)"
    size = round(float(size or 9.0), 1)
    if size < MIN_FONT or size > MAX_FONT:
        clamped = min(MAX_FONT, max(MIN_FONT, size))
        warning = warning or f"font size {size}pt -> {clamped}pt (recipe v1 range 4-40)"
        size = clamped
    return [mapped, style, size], warning


def colour(value) -> str | None:
    """`#rrggbb`, or None for black -- black is every element's default,
    so it is left out of the recipe rather than repeated on every line."""
    text = (value or "").strip().lower()
    if not re.fullmatch(r"#[0-9a-f]{6}", text) or text == "#000000":
        return None
    return text


def is_white(value) -> bool:
    return (value or "").strip().lower() in ("#ffffff", "#fefefe")


def text_height(size_pt: float) -> float:
    """A Cell height for one line at this size: 1.15 x the em, the
    ratio the hand-made reference recipe uses (3.6mm at 9pt)."""
    return max(round(float(size_pt) / PT_PER_MM * 1.15, 1), 1.0)


def cell_top(baseline_pt: float, h_mm: float, size_pt: float) -> float:
    """The y an FPDF `Cell(w, h)` must start at for its text to stand on
    the source baseline -- `emit.run_lines`' FPDF formula, in mm."""
    size_mm = float(size_pt) / PT_PER_MM
    return round(float(baseline_pt) / PT_PER_MM - 0.5 * h_mm
                 - FPDF_BASELINE_FACTOR * size_mm, 1)


def literal(text: str) -> tuple[str, str | None]:
    """Source text made safe as a recipe literal.

    Curly braces would be read as placeholders (`{...}` must match the
    grammar or the recipe is invalid), so they become parentheses. The
    validator also refuses control bytes and anything over 1000 bytes.
    UTF-8 stays UTF-8: the engine converts to cp1252 itself.
    """
    warning = None
    clean = "".join(ch for ch in text if ch >= " " or ch == "\t").replace("\t", " ")
    if "{" in clean or "}" in clean:
        clean = clean.replace("{", "(").replace("}", ")")
        warning = f"text {clean[:40]!r}: curly braces replaced (placeholder syntax)"
    raw = clean.encode("utf-8")
    if len(raw) > MAX_TEXT_BYTES:
        clean = raw[:MAX_TEXT_BYTES].decode("utf-8", "ignore")
        warning = f"text {clean[:40]!r}: cut to {MAX_TEXT_BYTES} bytes"
    return clean, warning


def slug(text: str, taken: set[str], fallback: str) -> str:
    """A data key (`[a-z0-9_]{1,64}`) from a header text, unique in `taken`.

    `MATA KULIAH` -> `mata_kuliah`. F3's RuleMapper maps these to catalog
    keys; they only have to be stable and readable.
    """
    ascii_text = (unicodedata.normalize("NFKD", text or "")
                  .encode("ascii", "ignore").decode("ascii").lower())
    base = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")[:48] or fallback
    name, index = base, 2
    while name in taken:
        name = f"{base}_{index}"
        index += 1
    taken.add(name)
    return name
