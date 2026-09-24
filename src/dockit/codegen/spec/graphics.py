"""Rule and box ops -> `garis` / `kotak` elements.

The ops come from `ops.graphic_ops`, the same builder codegen's absolute
and template modes use; which of them a table owns is decided by
`ops.table_owned_rules` (see `tabel.py`), never re-measured here.
"""

from . import units

# The engine draws every line at FPDF's default 0.2mm. A source rule
# noticeably heavier than that is reported, not silently thinned.
HEAVY_PT = 1.2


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
    if max(float(rule.get("width") or 0), min(w, h)) > HEAVY_PT:
        warnings.append(f"rule at y {units.mm(y)}mm: {max(rule.get('width') or 0, min(w, h)):.1f}pt "
                        "drawn at the engine's 0.2mm (recipe v1 has no line width)")
    return element


def kotak(box: dict, *, warnings: list[str]) -> dict | None:
    """A stroked box -> `kotak`; a filled one has no v1 element."""
    if box.get("fill") and not units.is_white(box.get("fill")):
        warnings.append(f"filled box at y {units.mm(box['y'])}mm skipped "
                        "(recipe v1 kotak is stroke-only)")
        return None
    if not box.get("stroke"):
        return None
    width = float(box.get("width") or 0)
    if width > HEAVY_PT:
        warnings.append(f"kotak border at y {units.mm(box['y'])}mm: {width:.1f}pt "
                        "drawn at the engine's 0.2mm (recipe v1 has no line width)")
    w_mm, h_mm = units.mm(box["w"]), units.mm(box["h"])
    floored_w, floored_h = max(w_mm, 0.1), max(h_mm, 0.1)
    if floored_w != w_mm or floored_h != h_mm:
        warnings.append(f"kotak at y {units.mm(box['y'])}mm: {w_mm}x{h_mm}mm too small, "
                        "floored to 0.1mm (recipe v1 kotak has a minimum size)")
    return {"tipe": "kotak", "x": units.mm(box["x"]), "y": units.mm(box["y"]),
            "w": floored_w, "h": floored_h}


def elements(ops: list[dict], *, warnings: list[str]) -> list[dict]:
    out = []
    for op in ops:
        if op["op"] == "rule":
            element = garis(op, warnings=warnings)
            if element:
                out.append(element)
        elif op["op"] == "box":
            element = kotak(op, warnings=warnings)
            if element:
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
