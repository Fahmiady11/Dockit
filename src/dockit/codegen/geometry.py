"""Page geometry and op ordering for PHP code generation.

Every coordinate here is a point measured from the page TOP -- the
pdfplumber convention every other consumer in this codebase assumes.
Keeping the bbox conversion in one function is what stops a future op
builder from quietly reading `y0`/`y1` and flipping a page.
"""

A4_PORTRAIT = (595.28, 841.89)


def page_setup(entry: dict) -> tuple[str, float, float, str | None]:
    """`(orient, width, height, warning)` for one `pages_index` entry.

    A hand-built docpack records no dimensions at all, so absence is
    degraded (A4 portrait, warning naming the page) rather than raised:
    codegen always has to leave a runnable .php behind. A zero counts as
    absent -- a page cannot be zero points wide, so the value is missing
    rather than meant.
    """
    width, height = entry.get("width"), entry.get("height")
    if not width or not height:
        return ("P", A4_PORTRAIT[0], A4_PORTRAIT[1],
                f"page {entry.get('n')}: no recorded page size; "
                "assumed A4 portrait")
    try:
        width, height = float(width), float(height)
    except (TypeError, ValueError):
        return ("P", A4_PORTRAIT[0], A4_PORTRAIT[1],
                f"page {entry.get('n')}: no recorded page size; "
                "assumed A4 portrait")
    return ("L" if width > height else "P",
            round(width, 2), round(height, 2), None)


def to_rect(bbox) -> tuple[float, float, float, float]:
    """`[x0, top, x1, bottom]` -> `(x, y, w, h)`, all rounded to 2dp."""
    x0, top, x1, bottom = (float(value) for value in bbox)
    return (round(x0, 2), round(top, 2),
            round(x1 - x0, 2), round(bottom - top, 2))


def rgb(color) -> tuple[int, int, int]:
    """`'#rrggbb'` -> `(r, g, b)`; black for anything unparseable.

    Black rather than an exception because a malformed colour is a
    document-shaped surprise, and the ingest convention for those is to
    degrade. Black is also what an absent colour means.
    """
    text = (color or "").strip().lstrip("#")
    if len(text) != 6:
        return (0, 0, 0)
    try:
        return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))
    except ValueError:
        return (0, 0, 0)


# Ops that paint the page's background, drawn before any content. A filled
# box sorted purely by `y` would cover every run above it.
GRAPHIC_OPS = ("box", "rule")


def order_ops(ops: list[dict]) -> list[dict]:
    """Graphics layer first, then content in reading order.

    Boxes precede rules so a lattice's strokes survive a filled backdrop.
    Content rounds its `y` key to 0.1pt: runs on one visual line differ by
    sub-point amounts, and an unrounded key interleaves them by jitter
    instead of reading left to right. Sorting `table` in the same pass as
    `run` is what puts a table back into document position.

    Absolute mode only. A `flow`-mode `text` op carries `x`/`y` of None,
    and flow output must stay byte-identical, so `build_ir` does not call
    this there.
    """
    graphics = [op for op in ops if op["op"] in GRAPHIC_OPS]
    content = [op for op in ops if op["op"] not in GRAPHIC_OPS]
    graphics.sort(key=lambda op: (GRAPHIC_OPS.index(op["op"]),
                                  op["y"], op["x"]))
    content.sort(key=lambda op: (round(op["y"], 1), op["x"]))
    return graphics + content
