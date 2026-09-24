"""Rule and box ops -> `garis` / `kotak` elements.

The ops come from `ops.graphic_ops`, the same builder codegen's absolute
and template modes use; which of them a table owns is decided by
`ops.table_owned_rules` (see `tabel.py`), never re-measured here.
"""

from . import units

# The engine draws every line at FPDF's default 0.2mm. A source rule
# noticeably heavier than that is reported, not silently thinned.
HEAVY_PT = 1.2


def garis(rule: dict, *, warnings: list[str]) -> dict:
    """One rule op (pt, page-top origin) -> `garis` on its centre line."""
    x, y, w, h = rule["x"], rule["y"], rule["w"], rule["h"]
    if rule.get("dir") == "v":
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
    return {"tipe": "kotak", "x": units.mm(box["x"]), "y": units.mm(box["y"]),
            "w": max(units.mm(box["w"]), 0.1), "h": max(units.mm(box["h"]), 0.1)}


def elements(ops: list[dict], *, warnings: list[str]) -> list[dict]:
    out = []
    for op in ops:
        if op["op"] == "rule":
            out.append(garis(op, warnings=warnings))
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
