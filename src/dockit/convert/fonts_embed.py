"""Which font file a docx-layout document embeds for each face it uses.

Three tiers, in order (spec §3.2): the source's own face when it is free
to embed (from the pack, or the full face shipped with dockit when the
pack's subset is too thin), a metric-compatible free clone shipped with
dockit, or the class fallback (with per-run width fitting -- `width_fit`
below). The
point of all three is the same: the face a reader sets the text in is
IN the file, so its advance widths are known here, at conversion time,
on Word and LibreOffice alike.
"""

from __future__ import annotations

import shutil
import subprocess
import uuid
import warnings
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from . import webfonts

# Where `setup.sh` places the free clone and fallback fonts it fetches
# (spec 2026-09-18 §3.2). Never committed; `vendor_font` falls back to
# fontconfig when a file is missing here.
VENDOR_DIR = Path(__file__).resolve().parents[3] / "vendor" / "fonts"

# Families whose licence permits embedding (OFL / MIT / Apache). Keys are
# `webfonts._key` normalised. Extended by evidence, never by guess.
FREE_FAMILIES = frozenset({
    "notosans", "notoserif", "notosansmono", "notomono",
    "liberationsans", "liberationserif", "liberationmono",
    "dejavusans", "dejavuserif", "dejavusansmono",
    "opensans", "sourcesanspro", "sourcesans3", "sourceserifpro", "sourceserif4",
    "sourcecodepro", "roboto", "lato", "carlito", "caladea", "selawik",
    "gelasio", "ebgaramond", "playfairdisplay", "montserrat", "cinzel",
})

# Proprietary face -> metric-compatible free clone (spec §3.2 tier 2).
CLONES = {
    "segoeui": "Selawik",
    "calibri": "Carlito",
    "cambria": "Caladea",
    "arial": "Liberation Sans", "arialmt": "Liberation Sans",
    "helvetica": "Liberation Sans",
    "timesnewroman": "Liberation Serif", "times": "Liberation Serif",
    "timesroman": "Liberation Serif",
    "couriernew": "Liberation Mono", "courier": "Liberation Mono",
    "georgia": "Gelasio",
}

# CSS generic (what `webfonts.substitutes_for` ends a stack in) -> family.
FALLBACKS = {"serif": "Noto Serif", "sans-serif": "Noto Sans",
             "monospace": "Noto Sans Mono", "cursive": "Noto Sans"}

MIN_ASCII_COVERAGE = 0.90
CUTS = {"regular": "Regular", "bold": "Bold", "italic": "Italic",
        "bolditalic": "BoldItalic"}
FC_STYLES = {"regular": "", "bold": ":bold", "italic": ":italic",
             "bolditalic": ":bold:italic"}
# File types a docx can carry as an obfuscated font part. fontconfig's
# `%{file}` is also `.ttc` on a box whose Noto Sans CJK answers for
# "Noto Sans": a collection is not one face, Word rejects it as an
# odttf, and fontTools raises on it (see `_metrics`).
EMBEDDABLE_SUFFIXES = frozenset({".ttf", ".otf"})


def cut_for(bold, italic) -> str:
    """The `CUTS` key a (bold, italic) pair names."""
    return {(False, False): "regular", (True, False): "bold",
            (False, True): "italic", (True, True): "bolditalic"}[
                (bool(bold), bool(italic))]


def cut_for(bold, italic) -> str:
    """The `CUTS` key a (bold, italic) pair names."""
    return {(False, False): "regular", (True, False): "bold",
            (False, True): "italic", (True, True): "bolditalic"}[
                (bool(bold), bool(italic))]


@dataclass(frozen=True)
class Plan:
    tier: int
    family: str                      # the family the files really are
    files: dict[str, Path] = field(default_factory=dict)


def vendor_font(family: str, vendor_dir: Path | None) -> dict[str, Path]:
    """The files for `family`'s four cuts: `vendor_dir/<Family>-<Cut>.ttf`
    first, then whatever fontconfig resolves the family to. Each cut
    independently tries vendor_dir first, and falls back to fontconfig
    (accepting only an answer whose family is the requested one, not a
    substitute) when the vendor file is not found.

    The answer is matched by `webfonts._key`, not spelling: a PDF names
    its face the way its producer wrote it -- `tes8` says 'LiberationSans'
    -- and fontconfig answers 'Liberation Sans' for it. Same face. Whole
    family only, per comma-separated name in fontconfig's `%{family}`
    (a face lists every name it has: "Noto Sans Mono,Noto Mono"): a
    substring test took "Noto Sans CJK JP" for "Noto Sans" -- a
    different face, in a `.ttc` no docx can carry."""
    stem = family.replace(" ", "")
    key = webfonts._key(family)
    files: dict[str, Path] = {}
    for cut, suffix in CUTS.items():
        if vendor_dir is not None:
            path = Path(vendor_dir) / f"{stem}-{suffix}.ttf"
            if path.is_file():
                files[cut] = path
                continue
        if shutil.which("fc-match"):
            out = subprocess.run(
                ["fc-match", "-f", "%{family}|%{file}", f"{family}{FC_STYLES[cut]}"],
                capture_output=True, text=True)
            answered, _, path = out.stdout.partition("|")
            path = path.strip()
            if (key and any(webfonts._key(part) == key
                            for part in answered.split(","))
                    and path and Path(path).is_file()
                    and Path(path).suffix.lower() in EMBEDDABLE_SUFFIXES):
                files[cut] = Path(path)
    return files


def plan_for(family: str, pack, vendor_dir: Path | None) -> Plan | None:
    """The `Plan` for `family`, by tier: 1, the pack's own copy of a free
    face; 2, a free face that sets the source's widths and ships with
    dockit -- the family ITSELF when it is free (2a), else its metric
    clone (2b); 3, the class fallback, to be width-fitted per run.

    2a exists because a PDF usually carries a subset: `tes8`, `tes10` and
    `tes11` carry Liberation Sans/Serif at ascii_coverage 0.56-0.66,
    below tier 1's gate, and with no self-entry in `CLONES` they fell to
    Noto -- embedded under the Liberation name, which LibreOffice honours
    over the real face it has installed. mean_dy regressed 2.87->7.11,
    0.93->12.94 and 3.09->4.69pt; the full vendored face is an exact
    clone of itself and brings all three back to baseline. Only a
    `FREE_FAMILIES` face qualifies: a proprietary face fontconfig
    happens to have is not ours to embed.
    """
    key = webfonts._key(family)
    if not key:
        return None
    # Tier 1: the pack carries the face and it is free.
    carried = [r for r in pack.fonts() if webfonts._key(r.get("family")) == key]
    if carried and key in FREE_FAMILIES:
        files: dict[str, Path] = {}
        for record in carried:
            if record.get("fs_type", 0) != 0:
                continue
            if record.get("ascii_coverage", 0.0) < MIN_ASCII_COVERAGE:
                continue
            cut = cut_for(record.get("bold"), record.get("italic"))
            files[cut] = pack.root / record["file"]
        if "regular" in files:
            return Plan(1, family, files)
    # Tier 2a: the source's own free face, the full file.
    if key in FREE_FAMILIES:
        files = vendor_font(family, vendor_dir)
        if "regular" in files:
            return Plan(2, family, files)
    # Tier 2b: a shipped metric clone.
    clone = CLONES.get(key)
    if clone:
        files = vendor_font(clone, vendor_dir)
        if "regular" in files:
            return Plan(2, clone, files)
    # Tier 3: the class fallback.
    generic = (webfonts.substitutes_for(family) or ("sans-serif",))[-1]
    fallback = FALLBACKS.get(generic, "Noto Sans")
    files = vendor_font(fallback, vendor_dir)
    if "regular" in files:
        return Plan(3, fallback, files)
    return None


@lru_cache(maxsize=32)
def _metrics(font_path: str):
    """`(cmap, hmtx, unitsPerEm)` of the file, or None when fontTools
    cannot open it -- a collection, a truncated download, a file that is
    not a font at all. Warned once, here, because the cache makes this
    the one place a path is opened: the alternative was `TTFont` raising
    out of `text_width` and taking the whole conversion down for one
    run's fit."""
    from fontTools.ttLib import TTFont

    # The handle is ours, not `TTFont`'s: its constructor opens the path
    # itself and, when the bytes are not a font, raises with that file
    # still open (a ResourceWarning at collection). Kept open on success
    # -- `lazy=True` reads `hmtx` through it later, for as long as the
    # cache holds the tables.
    try:
        handle = open(font_path, "rb")
    except OSError as exc:
        warnings.warn(f"fonts: {font_path} cannot be measured ({exc}); "
                      "its runs are not width-fitted", stacklevel=3)
        return None
    try:
        font = TTFont(handle, lazy=True)
        return font.getBestCmap() or {}, font["hmtx"], font["head"].unitsPerEm
    except Exception as exc:  # fontTools raises TTLibError, KeyError...
        handle.close()
        warnings.warn(f"fonts: {font_path} cannot be measured ({exc}); "
                      "its runs are not width-fitted", stacklevel=3)
        return None


def text_width(text: str, size_pt: float, font_path: Path) -> float | None:
    """`text` set at `size_pt` in the face at `font_path`, in points, from
    the file's own advance widths; None when a character has no glyph or
    the file cannot be read."""
    metrics = _metrics(str(font_path))
    if metrics is None:
        return None
    cmap, hmtx, upem = metrics
    total = 0
    for char in text:
        glyph = cmap.get(ord(char))
        if glyph is None:
            return None
        total += hmtx[glyph][0]
    return total * size_pt / upem


FIT_TOLERANCE = 0.005
# The tolerance for a run set in the source's OWN face (tier 1/2) or its
# metric clone: their advances already match the ink to within the noise
# of a glyph box against an advance width, and only a run the generator
# itself condensed or expanded -- `holdout24`'s masthead line at ~75%
# horizontal scale -- is farther off than this.
OWN_FACE_FIT_TOLERANCE = 0.05


def width_fit(text: str, size_pt: float, ink_pt: float,
              font_path: Path, tolerance: float = FIT_TOLERANCE
              ) -> tuple[int, int] | None:
    """`(w_percent, spacing_twips)` that set `text` in the fallback face
    to the source's `ink_pt`: whole-percent character scaling (`w:w`)
    first, the remainder spread over the gaps as `w:spacing` (twips per
    character, negative allowed). None within `tolerance` of 1, or
    when the face cannot measure the text."""
    if not text.strip() or ink_pt <= 0:
        return None
    measured = text_width(text, size_pt, font_path)
    if not measured:
        return None
    ratio = ink_pt / measured
    if abs(ratio - 1.0) <= tolerance:
        return None
    w_percent = max(1, min(600, round(ratio * 100)))
    scaled = measured * w_percent / 100.0
    gaps = max(1, len(text) - 1)
    spacing_twips = round((ink_pt - scaled) / gaps * 20)
    return w_percent, spacing_twips


def new_font_key() -> str:
    return "{" + str(uuid.uuid4()).upper() + "}"


def obfuscate(data: bytes, font_key: str) -> bytes:
    """ECMA-376 Part 2 (Open Packaging Conventions), obfuscated font: the
    first 32 bytes XORed with the GUID's 16 bytes taken in reverse order,
    applied twice over. Its own inverse."""
    guid = bytes.fromhex(font_key.strip("{}").replace("-", ""))[::-1]
    head = bytes(b ^ guid[i % 16] for i, b in enumerate(data[:32]))
    return head + data[32:]
