"""Which font file a docx-layout document embeds for each face it uses.

Three tiers, in order (spec §3.2): the source's own face when it is free
to embed, a metric-compatible free clone shipped with dockit, or the
class fallback (with per-run width fitting -- `width_fit` below). The
point of all three is the same: the face a reader sets the text in is
IN the file, so its advance widths are known here, at conversion time,
on Word and LibreOffice alike.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import webfonts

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


@dataclass(frozen=True)
class Plan:
    tier: int
    family: str                      # the family the files really are
    files: dict[str, Path] = field(default_factory=dict)


def vendor_font(family: str, vendor_dir: Path | None) -> dict[str, Path]:
    """The files for `family`'s four cuts: `vendor_dir/<Family>-<Cut>.ttf`
    first, then whatever fontconfig resolves the family to -- accepted
    only when fontconfig answers with that family, not a substitute."""
    stem = family.replace(" ", "")
    files: dict[str, Path] = {}
    for cut, suffix in CUTS.items():
        if vendor_dir is not None:
            path = Path(vendor_dir) / f"{stem}-{suffix}.ttf"
            if path.is_file():
                files[cut] = path
        elif shutil.which("fc-match"):
            out = subprocess.run(
                ["fc-match", "-f", "%{family}|%{file}", f"{family}{FC_STYLES[cut]}"],
                capture_output=True, text=True)
            answered, _, path = out.stdout.partition("|")
            if family.lower() in answered.lower() and path and Path(path).is_file():
                files[cut] = Path(path)
    return files


def plan_for(family: str, pack, vendor_dir: Path | None) -> Plan | None:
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
            cut = {(False, False): "regular", (True, False): "bold",
                   (False, True): "italic", (True, True): "bolditalic"}[
                       (bool(record.get("bold")), bool(record.get("italic")))]
            files[cut] = pack.root / record["file"]
        if "regular" in files:
            return Plan(1, family, files)
    # Tier 2: a shipped metric clone.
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
