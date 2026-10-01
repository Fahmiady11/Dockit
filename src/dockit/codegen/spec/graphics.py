"""Rule and box ops -> `garis` / `kotak` elements.

The ops come from `ops.graphic_ops`, the same builder codegen's absolute
and template modes use; which of them a table owns is decided by
`ops.table_owned_rules` (see `tabel.py`), never re-measured here.
"""

from . import units

# The engine draws a line at FPDF's default 0.2mm unless the recipe says
# otherwise. A source rule noticeably heavier than that carries its own
# `garis.tebal` (F5g, recipe v2); a kotak border that heavy is still reported
# (the recipe has no kotak line width).
HEAVY_PT = 1.2
TEBAL_MAX_MM = 2.0      # PdfSpecValidator `tebal_garis`: 0.05-2mm


def garis(rule: dict, *, warnings: list[str]) -> dict | None:
    """One rule op (pt, page-top origin) -> `garis` on its centre line.

    A rule with zero length in its own direction is a point, not a
    line -- reported and left out rather than emitted as a degenerate
    `garis` with equal endpoints.
    """
    x, y, w, h = rule["x"], rule["y"], rule["w"], rule["h"]
    vertical = rule.get("dir") == "v"
    if vertical and h == 0:
        warnings.append(f"rule at y {units.mm(y)}mm: zero length (h=0), "
                        "skipped (a point is not a line)")
        return None
    if not vertical and w == 0:
        warnings.append(f"rule at y {units.mm(y)}mm: zero length (w=0), "
                        "skipped (a point is not a line)")
        return None
    if vertical:
        cx = units.mm(x + w / 2)
        element = {"tipe": "garis", "x1": cx, "y1": units.mm(y),
                   "x2": cx, "y2": units.mm(y + h)}
    else:
        cy = units.mm(y + h / 2)
        element = {"tipe": "garis", "x1": units.mm(x), "y1": cy,
                   "x2": units.mm(x + w), "y2": cy}
    heavy = max(float(rule.get("width") or 0), min(w, h))
    if heavy > HEAVY_PT:
        # F5g: the source's own thickness (a stroke's width, or a filled bar's height)
        tebal = round(heavy / units.PT_PER_MM, 2)
        if tebal > TEBAL_MAX_MM:
            warnings.append(f"rule at y {units.mm(y)}mm: {tebal}mm thick -> {TEBAL_MAX_MM}mm "
                            "(garis.tebal maximum)")
            tebal = TEBAL_MAX_MM
        element["tebal"] = tebal
    return element


def kotak(box: dict, *, warnings: list[str]) -> dict | None:
    """A stroked box -> `kotak`; a box filled with a colour (not white) ->
    `kotak` with `isi_warna` (F5g: a page background, a coloured band), and
    `tepi: false` when the source draws no border round it. A white fill
    alone draws nothing on paper and stays out."""
    fill = box.get("fill")
    filled = isinstance(fill, str) and not units.is_white(fill)
    stroked = bool(box.get("stroke"))
    if not stroked and not filled:
        return None
    width = float(box.get("width") or 0)
    if stroked and width > HEAVY_PT:
        warnings.append(f"kotak border at y {units.mm(box['y'])}mm: {width:.1f}pt "
                        "drawn at the engine's 0.2mm (recipe v1 has no line width)")
    w_mm, h_mm = units.mm(box["w"]), units.mm(box["h"])
    floored_w, floored_h = max(w_mm, 0.1), max(h_mm, 0.1)
    if floored_w != w_mm or floored_h != h_mm:
        warnings.append(f"kotak at y {units.mm(box['y'])}mm: {w_mm}x{h_mm}mm too small, "
                        "floored to 0.1mm (recipe v1 kotak has a minimum size)")
    element = {"tipe": "kotak", "x": units.mm(box["x"]), "y": units.mm(box["y"]),
               "w": floored_w, "h": floored_h}
    if filled:
        element["isi_warna"] = units.colour(fill) or "#000000"   # colour() leaves black out
        if not stroked:
            element["tepi"] = False
    return element


def is_latar(element: dict) -> bool:
    """A filled kotak: drawn before the rest of its list (`latar_dulu`)."""
    return element.get("tipe") == "kotak" and "isi_warna" in element


def latar_dulu(elements: list[dict]) -> list[dict]:
    """F5g: the filled kotak of a list first, the rest in their own order --
    the engine draws in list order, so a background drawn later would cover
    the text and rules on it."""
    return [e for e in elements if is_latar(e)] + [e for e in elements if not is_latar(e)]


def elements(ops: list[dict], *, warnings: list[str]) -> list[dict]:
    out = []
    for op in ops:
        if op["op"] == "rule":
            element = garis(op, warnings=warnings)
            if element:
                out.append(element)
        elif op["op"] == "box":
            element = kotak(op, warnings=warnings)
            if element and element not in out:    # a source that paints the same box twice
                out.append(element)
    return out


def shift(element: dict, dy_mm: float) -> dict:
    """An element moved up by `dy_mm`, clamped at 0 -- for `penutup` and
    `grup`, whose y is relative to where they start."""
    moved = dict(element)
    for key in ("y", "y1", "y2"):
        if key in moved:
            moved[key] = max(round(moved[key] - dy_mm, 1), 0.0)
    return moved
