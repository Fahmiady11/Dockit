"""docpack sidecars -> the drawing ops both PHP emitters consume.

One builder per op kind, each reading its own sidecar and returning
`(ops, warnings)`. Nothing here raises: a missing sidecar, an unmapped
font, a run without word geometry and an image without a placement all
degrade with a warning, because `codegen` has to leave a runnable .php
behind whatever the docpack turns out to be missing.
"""

from . import geometry
from .fonts import map_font

DEFAULT_SIZE = 11.0


def run_ops(pack, n: int) -> tuple[list[dict], list[str]]:
    """One page's text, placed per run where the geometry allows it.

    Prefers `page_lines`, which carries a bbox per line and a font per
    run. Falls back to `page_blocks` when that sidecar is empty -- an
    OCR'd page has no line geometry (OCR recovers text, not positions)
    and a pack older than v4 has none at all. Both paths split on
    newlines, because neither library honours `\\n` inside `Cell`.
    """
    blocks = pack.page_blocks(n)
    lines = pack.page_lines(n)
    if lines:
        return _line_runs(lines, {block["id"]: block for block in blocks}, n)
    return _block_runs(blocks, n)


def _line_runs(lines, blocks, n) -> tuple[list[dict], list[str]]:
    built: list[dict] = []
    warnings: list[str] = []
    for line in lines:
        owner = blocks.get(line.get("block"))
        if owner is not None and owner.get("role") == "table":
            continue
        _, top, _, height = geometry.to_rect(line["bbox"])
        for run in line.get("runs") or []:
            text = run.get("text") or ""
            if not text.strip():
                continue
            words = run.get("words") or []
            if not words:
                warnings.append(f"page {n}: run without word geometry "
                                f"skipped: {text.strip()!r}")
                continue
            font = run.get("font") or {}
            family, style, warning = map_font(font)
            if warning:
                warnings.append(warning)
            x0, x1 = float(words[0][0]), float(words[-1][1])
            built.append({
                "op": "run", "x": round(x0, 2), "y": top,
                "w": round(x1 - x0, 2), "h": height, "text": text,
                "family": family, "style": style,
                "size": round(float(font.get("size") or DEFAULT_SIZE), 2),
                "color": font.get("color"), "align": "L",
            })
    return built, warnings


def _block_runs(blocks, n) -> tuple[list[dict], list[str]]:
    """The degraded path: one op per newline-separated segment of a block.

    The block's measured height is divided evenly across its segments.
    That is an estimate, but it is a far better one than the old
    `min(bottom - top, size * 1.4)` single Cell, which put every line of
    a seven-line block on one baseline.

    A heading with no style keeps today's implicit bold. That guess is
    worth making where nothing better is recorded, and worth dropping on
    the preferred path where the run's real face is known.
    """
    renderable = [block for block in blocks if block.get("role") != "table"]
    if not renderable:
        # A page with no blocks is blank, not degraded.
        return [], []

    built: list[dict] = []
    warnings = [f"page {n}: no line geometry; emitted block-level"]
    for block in renderable:
        segments = (block.get("text") or "").split("\n")
        x, top, width, height = geometry.to_rect(block["bbox"])
        step = round(height / max(len(segments), 1), 2)
        font = block.get("font") or {}
        family, style, warning = map_font(font)
        if warning:
            warnings.append(warning)
        if block.get("role") == "heading" and not style:
            style = "B"
        for index, segment in enumerate(segments):
            if not segment.strip():
                continue
            built.append({
                "op": "run", "x": x, "y": round(top + index * step, 2),
                "w": width, "h": step, "text": segment,
                "family": family, "style": style,
                "size": round(float(font.get("size") or DEFAULT_SIZE), 2),
                "color": font.get("color"), "align": "L",
            })
    return built, warnings


# The 0.2mm hairline both libraries default to. pdfplumber reports a
# stroked line's width as 0 when the PDF sets none, and a 0 passed to
# SetLineWidth would draw the thinnest line the device can manage --
# device-dependent, so pin it instead.
HAIRLINE = 0.567


def graphic_ops(pack, n: int) -> tuple[list[dict], list[str]]:
    """One page's vector rules and boxes.

    `dir` is trusted when present and inferred from the aspect when not,
    matching `ingest.graphics.orientation`'s own rule: thin in height and
    wider than tall is horizontal.
    """
    data = pack.page_graphics(n)
    built: list[dict] = []

    for rule in data.get("rules") or []:
        x, y, width, height = geometry.to_rect(rule["bbox"])
        built.append({
            "op": "rule", "x": x, "y": y, "w": width, "h": height,
            "width": round(float(rule.get("width") or 0.0), 2),
            "dir": rule.get("dir") or ("h" if width >= height else "v"),
        })

    for box in data.get("boxes") or []:
        stroke, fill = bool(box.get("stroke")), box.get("fill")
        if not stroke and not fill:
            continue
        x, y, width, height = geometry.to_rect(box["bbox"])
        built.append({
            "op": "box", "x": x, "y": y, "w": width, "h": height,
            "width": round(float(box.get("width") or 0.0), 2),
            "stroke": stroke, "fill": fill,
        })

    return built, []


def image_ops(pack, n: int) -> tuple[list[dict], list[str]]:
    """One page's image placements.

    `name` is the file `write_image` wrote into the docpack's `images/`
    directory; `_cmd_codegen` copies that directory next to the generated
    .php so the emitted path resolves.
    """
    built: list[dict] = []
    warnings: list[str] = []
    for record in pack.page_images(n):
        if not record.get("bbox"):
            warnings.append(f"page {n}: image {record.get('name')} has no "
                            "recorded placement; skipped")
            continue
        x, y, width, height = geometry.to_rect(record["bbox"])
        built.append({"op": "image", "name": record["name"], "x": x, "y": y,
                      "w": width, "h": height})
    return built, warnings
