"""docpack -> a drawing IR both PHP generators consume.

Both generators emit in points, matching pdfplumber's coordinate space --
`bbox` is `[x0, top, x1, bottom]` measured from the page top -- so a
block's bounding box transfers into `SetXY`/`Cell` calls with no
conversion.

Two modes, two op vocabularies:

`flow` emits one `text` op per block, in block order, with no
coordinates, and the generators turn each into a `MultiCell` that the
library wraps and paginates itself. It is the starting point for a
hand-edited template, and its output is deliberately frozen.

`absolute` emits placed ops -- `run`, `rule`, `box`, `image`, `table` --
built by `ops.py` from the per-line, graphics, image and per-cell table
sidecars, ordered by `geometry.order_ops` into a background layer and a
content layer. It is the mode `--verify` measures.

Nothing here raises except `BAD_INPUT` on an unknown mode. Every
shortfall in the docpack -- a missing sidecar, an unmapped font, a page
with no recorded size -- becomes a string in `ir["warnings"]`, which
`_cmd_codegen` puts on the receipt. `codegen` always has to leave a
runnable .php behind.
"""

from ..errors import DockitError
from . import geometry, ops
from .fonts import map_font

MODES = ("flow", "absolute")
DEFAULT_SIZE = ops.DEFAULT_SIZE


def build_ir(pack, *, pages=None, mode: str = "flow") -> dict:
    if mode not in MODES:
        raise DockitError("BAD_INPUT", f"unknown codegen mode: {mode}",
                          hint=f"use one of {', '.join(MODES)}")

    manifest = pack.manifest()
    wanted = set(pages) if pages else {p["n"] for p in manifest["pages_index"]}
    tables_by_page: dict[int, list[dict]] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry)

    warnings: list[str] = []
    out_pages = []
    for page in manifest["pages_index"]:
        if page["n"] not in wanted:
            continue
        orient, width, height, warning = geometry.page_setup(page)
        if warning:
            warnings.append(warning)

        if mode == "flow":
            page_ops, page_warnings = _flow_ops(
                pack, page["n"], tables_by_page.get(page["n"], []))
        else:
            page_ops, page_warnings = _absolute_ops(
                pack, page["n"], tables_by_page.get(page["n"], []))
        warnings.extend(page_warnings)

        out_pages.append({"n": page["n"], "width": width, "height": height,
                          "orient": orient, "ops": page_ops})

    return {"unit": "pt", "mode": mode, "pages": out_pages,
            "source": manifest["source"], "warnings": _dedupe(warnings)}


def _absolute_ops(pack, n, entries) -> tuple[list[dict], list[str]]:
    warnings: list[str] = []
    built: list[dict] = []
    for builder in (ops.graphic_ops, ops.run_ops, ops.image_ops):
        page_ops, page_warnings = builder(pack, n)
        built.extend(page_ops)
        warnings.extend(page_warnings)

    rules = [op for op in built if op["op"] == "rule"]
    has_stub = any(block.get("role") == "table" for block in pack.page_blocks(n))
    emitted_text = any(op["op"] == "run" for op in built)
    skip_tables = emitted_text and not has_stub
    for entry in entries:
        if skip_tables:
            warnings.append(
                f"table {entry['id']}: text is already in the page text stream "
                "(no table stub block); table skipped to avoid duplication")
            continue
        table, table_warnings = ops.table_ops(pack, entry, rules)
        built.extend(table)
        warnings.extend(table_warnings)

    return geometry.order_ops(built), warnings


def _flow_ops(pack, n, entries) -> tuple[list[dict], list[str]]:
    """The frozen pre-fidelity op stream, block-level and unordered.

    Kept byte-for-byte compatible: one `text` op per non-table block with
    `x`/`y` of None, then one `table` op per table, in manifest order. The
    only change is that a font fallback now surfaces as a warning instead
    of being discarded.
    """
    built: list[dict] = []
    warnings: list[str] = []
    for block in pack.page_blocks(n):
        if block["role"] == "table" or not block["text"].strip():
            continue
        family, style, warning = map_font(block["font"])
        if warning:
            warnings.append(warning)
        size = block["font"]["size"] or DEFAULT_SIZE
        if block["role"] == "heading" and not style:
            style = "B"
        _, top, _, _ = geometry.to_rect(block["bbox"])
        bottom = float(block["bbox"][3])
        built.append({
            "op": "text", "x": None, "y": None, "w": 0,
            "h": round(min(bottom - top, size * 1.4), 2),
            "text": block["text"], "family": family, "style": style,
            "size": round(size, 2), "role": block["role"],
        })

    for entry in entries:
        rows = pack.table_rows(entry["id"])
        if not rows:
            continue
        width = ops.UNIFORM_TABLE_WIDTH / len(rows[0])
        built.append({"op": "table", "x": None, "y": None, "rows": rows,
                      "widths": [round(width, 2)] * len(rows[0])})
    return built, warnings


def _dedupe(warnings: list[str]) -> list[str]:
    """First-seen order, no repeats -- a receipt reporting the same font
    fallback once per run is unreadable."""
    seen: set[str] = set()
    out = []
    for warning in warnings:
        if warning not in seen:
            seen.add(warning)
            out.append(warning)
    return out
