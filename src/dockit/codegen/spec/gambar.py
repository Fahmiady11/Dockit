"""F5g W2: image ops -> `gambar` slots of recipe v2.

A slot names a SIAKAD asset KEY (`PdfSpecValidator::SUMBER_GAMBAR`) -- the
institution's logo setting, the student's uploaded photo, a signing
official's uploaded signature -- which the engine resolves when it prints.
The sample's own image never enters the recipe: not its bytes, not a path,
not a URL (the owner's rule "aset klien apa adanya": the client's file is
used as is, at print time; a photo or a signature in a sample PDF is
someone's personal data). The docpack image a slot came from is reported
in `SpecResult.stats["gambar"]`, for a sandboxed preview only.

The role is a guess from geometry, kept conservative: an image that fits
no rule below is left out with a warning -- the default when in doubt is
no slot (custom-report-ai's admin can still add or change one).

* logo_institusi -- starts in the top LOGO_BAND of the page and is at most
  LOGO_MAX_MM on its longer side (the corpus' crests: 14-22mm, 1-5% down);
* foto_mahasiswa -- square or 3:4 (h/w), FOTO_MM on each side, anywhere
  below that band (holdout10 30x30mm at 74%, holdout14 23x31mm at 18%);
* ttd:<jabatan> -- a scan wider than tall (TTD_RATIO_MIN), TTD_W_MM x
  TTD_H_MM, inside a `ttd` block of the same page (x overlapping, between
  its top and its name line) whose jabatan names exactly one of SIAKAD's
  signing officials (JABATAN); a deputy is never read as the head.
"""

import re

from . import units

LOGO_BAND = 0.08            # of the page height
LOGO_MAX_MM = 45.0
FOTO_RATIOS = ((0.9, 1.1), (1.2, 1.45))     # h / w: square, 3:4
FOTO_MM = (18.0, 50.0)
TTD_RATIO_MIN = 1.2         # w / h
TTD_W_MM = (15.0, 90.0)
TTD_H_MM = (5.0, 40.0)
TTD_NAME_MM = 41.2          # ttd@1: the name line's offset under the block's y

DEPUTY = re.compile(r"\b(wakil|pembantu|puket|purek|warek|wadek)\b")
JABATAN = (
    ("pembantu1", re.compile(r"\b((pembantu|wakil)\s+(ketua|rektor)\s+(i|1)|puket\s*(i|1)|purek\s*(i|1)|warek\s*(i|1))\b")),
    ("kaprodi", re.compile(r"\b((ketua|koordinator|kepala)\s+(program\s+studi|prodi|jurusan)|kaprodi)\b")),
    ("dekan", re.compile(r"\bdekan\b")),
    ("rektor", re.compile(r"\brektor\b")),
    ("ketua", re.compile(r"\bketua\b")),
)


def jabatan_key(jabatan: str) -> str | None:
    """`dekan` for "Dekan,", `kaprodi` for "Ketua Program Studi", `pembantu1`
    for "Wakil Ketua I"; None for anything else -- another deputy ("Wakil
    Dekan"), two officials, or an unknown title."""
    text = re.sub(r"[^a-z0-9 ]+", " ", (jabatan or "").lower())
    for key, pattern in JABATAN:
        if pattern.search(text):
            if key != "pembantu1" and DEPUTY.search(text):
                return None
            return key
    return None


def role(op: dict, *, page_h_pt: float, signatures: list[dict]) -> str | None:
    """The asset key an image op (pt, page-top origin) stands for, or None."""
    w_mm, h_mm = units.mm(op["w"]), units.mm(op["h"])
    if w_mm <= 0 or h_mm <= 0:
        return None
    if float(op["y"]) < LOGO_BAND * page_h_pt and max(w_mm, h_mm) <= LOGO_MAX_MM:
        return "logo_institusi"
    ratio = h_mm / w_mm
    if (FOTO_MM[0] <= min(w_mm, h_mm) and max(w_mm, h_mm) <= FOTO_MM[1]
            and any(low <= ratio <= high for low, high in FOTO_RATIOS)):
        return "foto_mahasiswa"
    if (w_mm / h_mm >= TTD_RATIO_MIN and TTD_W_MM[0] <= w_mm <= TTD_W_MM[1]
            and TTD_H_MM[0] <= h_mm <= TTD_H_MM[1]):
        x0, y0 = units.mm(op["x"]), units.mm(op["y"])
        for block in signatures:
            inside_x = x0 < block["x"] + block["w"] and x0 + w_mm > block["x"]
            inside_y = block["y"] <= y0 <= block["y"] + TTD_NAME_MM
            key = jabatan_key(block.get("jabatan", "")) if inside_x and inside_y else None
            if key is not None:
                return "ttd:" + key
    return None


def element(op: dict, sumber: str, ident: str) -> dict:
    """The slot, at the source image's own box (mm); `pas` is left to the
    engine's default `muat` (the printed asset keeps its own proportions)."""
    return {"tipe": "gambar", "id": ident, "x": units.mm(op["x"]), "y": units.mm(op["y"]),
            "w": max(units.mm(op["w"]), 0.1), "h": max(units.mm(op["h"]), 0.1), "sumber": sumber}
