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
    # F5h: the student's academic advisor (PdfSpecValidator::SUMBER_GAMBAR ttd:dosenwali); only
    # for the ADVISOR_JENIS kinds (jabatan_key), so other kinds read exactly as in F5g
    ("dosenwali", re.compile(r"\b(dosen\s+wali|(dosen\s+)?pembimbing\s+akademik|dosen\s+pa)\b")),
    ("dekan", re.compile(r"\bdekan\b")),
    ("rektor", re.compile(r"\brektor\b")),
    ("ketua", re.compile(r"\bketua\b")),
)
ADVISOR_JENIS = ("khs", "krs")      # the only kinds whose provider has an advisor (dosenwali)

OUTSIDE = re.compile(r"\b(yayasan|senat|dewan|badan|komite|panitia)\b")
MAKS_GAMBAR = 20            # PdfSpecValidator: gambar per recipe
FOTO_LABEL = re.compile(r"\b(pas\s*)?(foto|photo)\b(?!\s*-?\s*(copy|kopi))", re.I)
FOTO_COPY = re.compile(r"\b(copy|fotokopi|fotocopy|photocopy|kopi)\b", re.I)
LABEL_NEAR_MM = 25.0
BIODATA_BESIDE_MM = 30.0
FRAME_MAX_RATIO = 1.5
FRAME_SLACK_MM = 1.5
PORTRAIT = (1.3, 1.37)      # h/w of a 3:4 photo; example4's 16x20 crest (1.25) is not one

# Known limit: an image the PDF clips (a crop mask) is placed at its unclipped box.


def jabatan_key(jabatan: str, jenis: str | None = None) -> str | None:
    """`dekan` for "Dekan,", `kaprodi` for "Ketua Program Studi", `pembantu1`
    for "Wakil Ketua I". None when the title names an outside body (yayasan,
    senat), another deputy ("Wakil Dekan"), more than one official, or none.
    The words of one match are used up ("Ketua" in "Ketua Program Studi" or
    "Wakil Ketua I" is not a second official), but a "Dekan" or "Rektor" left
    over after them is. `dosenwali` exists only for khs/krs (`jenis`); for any
    other kind (or none) that wording is read as before F5h."""
    text = re.sub(r"[^a-z0-9 ]+", " ", (jabatan or "").lower())
    if OUTSIDE.search(text):
        return None
    whole, keys = text, []
    for key, pattern in JABATAN:      # a wording one key matched is not read again by a later one
        if key == "dosenwali" and jenis not in ADVISOR_JENIS:
            continue
        if pattern.search(text):
            keys.append(key)
            text = pattern.sub(" ", text)
    if len(keys) != 1:
        return None
    if keys[0] != "pembantu1" and DEPUTY.search(whole):
        return None
    return keys[0]


def _mm_box(op: dict) -> tuple[float, float, float, float]:
    x, y = units.mm(op["x"]), units.mm(op["y"])
    return x, y, x + units.mm(op["w"]), y + units.mm(op["h"])


def _on_signature(op: dict, signatures: list[dict]) -> bool:
    x0, y0, x1, y1 = _mm_box(op)
    return any(x0 < b["x"] + b["w"] and x1 > b["x"] and y1 > b["y"] and y0 < b["y"] + TTD_NAME_MM + 10
               for b in signatures)


def _framed(op: dict, frames: list[dict]) -> bool:
    """Inside, or coinciding with, a TIGHT kotak frame: within FRAME_SLACK_MM
    round the image and no side more than FRAME_MAX_RATIO times the image's
    (a page border or a panel that happens to enclose it is no photo frame)."""
    x0, y0, x1, y1 = _mm_box(op)
    for f in frames:
        fx0, fy0 = units.mm(f["x"]), units.mm(f["y"])
        fw, fh = units.mm(f["w"]), units.mm(f["h"])
        if (fx0 - FRAME_SLACK_MM <= x0 and fy0 - FRAME_SLACK_MM <= y0
                and x1 <= fx0 + fw + FRAME_SLACK_MM and y1 <= fy0 + fh + FRAME_SLACK_MM
                and fw <= FRAME_MAX_RATIO * (x1 - x0) and fh <= FRAME_MAX_RATIO * (y1 - y0)):
            return True
    return False


def _labelled(op: dict, runs: list[dict]) -> bool:
    x0, y0, x1, y1 = _mm_box(op)
    for r in runs:
        text = r.get("text") or ""
        if not FOTO_LABEL.search(text) or FOTO_COPY.search(text):
            continue
        rx, ry = units.mm(r["x"]), units.mm(r["y"])
        if x0 - LABEL_NEAR_MM <= rx <= x1 + LABEL_NEAR_MM and y0 - LABEL_NEAR_MM <= ry <= y1 + LABEL_NEAR_MM:
            return True
    return False


def _beside_biodata(op: dict, biodata: tuple[float, float] | None, runs: list[dict]) -> bool:
    """Level with the biodata rows and beside their ink: no run of those rows
    crosses the image's x range, and the nearest one ends (or starts) within
    BIODATA_BESIDE_MM of it. `biodata` is (top, bottom) mm of the block, given
    on the table's first page only."""
    if biodata is None:
        return False
    top, bottom = biodata
    x0, y0, x1, y1 = _mm_box(op)
    if not (y1 >= top and y0 <= bottom and y0 >= top - 5):
        return False
    left_end = right_start = None
    for r in runs:
        if not top - 1 <= units.mm(r["y"]) <= bottom + 1:
            continue
        rx0 = units.mm(r["x"])
        rx1 = units.mm(float(r["x"]) + float(r.get("ink_w", r.get("w", 0.0))))
        if rx1 > x0 and rx0 < x1:
            return False
        if rx1 <= x0:
            left_end = max(left_end or 0.0, rx1)
        else:
            right_start = rx0 if right_start is None else min(right_start, rx0)
    return ((left_end is not None and x0 - left_end <= BIODATA_BESIDE_MM)
            or (right_start is not None and right_start - x1 <= BIODATA_BESIDE_MM))


def role(op: dict, *, page_h_pt: float, signatures: list[dict], frames: list[dict] | None = None,
         runs: list[dict] | None = None, biodata: tuple[float, float] | None = None,
         closing: bool = False, jenis: str | None = None) -> str | None:
    """The asset key an image op (pt, page-top origin) stands for, or None.

    A photo needs more than its shape: it must lie outside every ttd block and
    outside the closing area, and sit in a kotak frame, beside a "foto" label,
    or beside the biodata block (`biodata`, first table page only). `frames` are kotak ops, `runs` text runs (pt)."""
    w_mm, h_mm = units.mm(op["w"]), units.mm(op["h"])
    if w_mm <= 0 or h_mm <= 0:
        return None
    ratio = h_mm / w_mm
    portrait = PORTRAIT[0] <= ratio <= PORTRAIT[1]
    if float(op["y"]) < LOGO_BAND * page_h_pt and max(w_mm, h_mm) <= LOGO_MAX_MM and not portrait:
        return "logo_institusi"
    if (FOTO_MM[0] <= min(w_mm, h_mm) and max(w_mm, h_mm) <= FOTO_MM[1]
            and any(low <= ratio <= high for low, high in FOTO_RATIOS)
            and not closing and not _on_signature(op, signatures)):
        if _framed(op, frames or []) or _labelled(op, runs or []) or _beside_biodata(op, biodata, runs or []):
            return "foto_mahasiswa"
    if (w_mm / h_mm >= TTD_RATIO_MIN and TTD_W_MM[0] <= w_mm <= TTD_W_MM[1]
            and TTD_H_MM[0] <= h_mm <= TTD_H_MM[1]):
        x0, y0 = units.mm(op["x"]), units.mm(op["y"])
        for block in signatures:
            inside_x = x0 < block["x"] + block["w"] and x0 + w_mm > block["x"]
            inside_y = block["y"] <= y0 <= block["y"] + TTD_NAME_MM
            key = jabatan_key(block.get("jabatan", ""), jenis) if inside_x and inside_y else None
            if key is not None:
                return "ttd:" + key
    return None


def element(op: dict, sumber: str, ident: str) -> dict:
    """The slot, at the source image's own box (mm); `pas` is left to the
    engine's default `muat` (the printed asset keeps its own proportions)."""
    return {"tipe": "gambar", "id": ident, "x": units.mm(op["x"]), "y": units.mm(op["y"]),
            "w": max(units.mm(op["w"]), 0.1), "h": max(units.mm(op["h"]), 0.1), "sumber": sumber}


def choose(candidates: list[tuple[dict, str]], runs: list[dict]) -> tuple[list[tuple[dict, str]], list[tuple[dict, str]]]:
    """At most one logo and one photo per page: the largest logo (a tie goes to
    the one nearest a text run), the first photo. Returns (kept, dropped)."""
    kept, dropped = [], []
    logos = [c for c in candidates if c[1] == "logo_institusi"]
    if len(logos) > 1:
        def near(op):
            x, y, _, _ = _mm_box(op)
            return min((abs(units.mm(r["x"]) - x) + abs(units.mm(r["y"]) - y) for r in runs), default=0.0)
        best = min(logos, key=lambda c: (-(units.mm(c[0]["w"]) * units.mm(c[0]["h"])), near(c[0])))
    else:
        best = logos[0] if logos else None
    photo = None
    for c in candidates:
        if c[1] == "logo_institusi":
            (kept if c is best else dropped).append(c)
        elif c[1] == "foto_mahasiswa":
            if photo is None:
                photo = c
                kept.append(c)
            else:
                dropped.append(c)
        else:
            kept.append(c)
    return kept, dropped
