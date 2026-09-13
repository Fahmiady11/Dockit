"""docpack -> one semantic, self-contained HTML file."""

import base64
import html
import shutil
import warnings
from pathlib import Path

from ..docpack import table_with_header
from ..errors import DockitError
from ..ingest import fonts as ingest_fonts
from . import webfonts

_CSS = """
:root { color-scheme: light; background: #e9e5dc; }
body { margin: 0; padding: 2rem 1rem; overflow-x: auto; color: #111;
       font: 11pt/1.15 Georgia, serif; }
.page { box-sizing: border-box; width: var(--page-width);
        height: var(--page-height); margin: 0 auto 2rem; padding: 0;
        position: relative; overflow: hidden; background: #fff;
        box-shadow: 0 1rem 3rem #302b221f; }
.page-content.native-layout { position: absolute; inset: 0; }
.block { margin: 0; }
/* A block's line breaks are already in its text: ingest stores one line
   per source line and _text_html turns each newline into a <br>. So an
   AUTOMATIC break can only ever contradict the source, and in this
   absolute layout it is the expensive kind of wrong -- a block is a
   fixed-width box at its own bbox with no effect on its siblings, so a
   line that re-wraps grows the block downward and overprints whatever is
   positioned below it instead of pushing it down. The bbox is the ink
   extent with no slack at all, so this fires on an error of a fraction of
   a percent: `UNIVERSITAS SEMBILANBELAS NOVEMBER KOLAKA` (tes.pdf, one
   line in the source) is 498.1pt wide and needs 505.7pt in the nearest
   substitute for Garamond that exists -- 1.5% over, one extra line, and
   `KOLAKA` lands on the address line below it. Nowrap turns that 1.5%
   into 1.5% of horizontal overhang, which `.page`'s overflow:hidden
   bounds and which no longer moves anything vertically. <br> still
   breaks, so multi-line blocks keep every line the source gave them. */
.block h2, .block p { margin: 0; font: inherit; white-space: nowrap; }
.align-center { text-align: center; }
.table-wrap { margin: 0; overflow: hidden; }
table { border-collapse: collapse; table-layout: fixed; width: 100%; height: 100%; }
th, td { border: 1px solid #222; padding: 0 2pt; line-height: 1;
         text-align: left;
         vertical-align: top; }
figure { margin: 0; text-align: center; }
img { display: block; max-width: 100%; height: auto; }
.graphic { position: absolute; display: block; box-sizing: border-box;
           pointer-events: none; }
.graphic.rule { background: #111; }
.graphic.box { border-style: solid; border-color: #111; }
@media (max-width: 640px) {
  body { padding: 0; background: #e9e5dc; }
  .page { margin: 0 0 1rem; box-shadow: none; }
}
@media print {
  :root, body { background: #fff; }
  body { padding: 0; }
  .page { width: var(--page-width); height: var(--page-height); margin: 0;
          box-shadow: none; break-after: page; }
  .page:last-child { break-after: auto; }
}
"""


def _text_html(value) -> str:
    return html.escape(str(value)).replace("\n", "<br>")


def _number(value: float) -> str:
    return f"{float(value):g}"


def _safe_family(value) -> str | None:
    family = str(value or "").strip()
    if not family or any(not (char.isalnum() or char in " _-")
                         for char in family):
        return None
    return family


def _family_of(font: dict) -> str | None:
    """The family name to render `font` in, cleaned of PDF spellings.

    A v2 pack's `family` is already `ingest/fonts.py:describe`'s output and
    is used as-is. Only a v1 record, which carries the raw embedded `name`
    and nothing else, is put through `describe` here -- and it has to be:
    `_safe_family` rejects "AAAAAN+Garamond" outright (the '+' is not in
    its allowed set), so such a record used to render with no font-family
    at all, and the subset prefix would name a face no system has even if
    it were let through. `describe` strips the prefix, the style suffix and
    any Monotype "MT"/"PS" tail, which is the same normalisation every
    other converter already reads a font record through.
    """
    family = font.get("family")
    if not family:
        family = ingest_fonts.describe(str(font.get("name") or ""))["family"]
    return _safe_family(family)


def _safe_color(value) -> str | None:
    color = str(value or "")
    if (len(color) == 7 and color.startswith("#")
            and all(char in "0123456789abcdefABCDEF" for char in color[1:])):
        return color.lower()
    return None


def _safe_asset(pack, path: Path) -> Path | None:
    if not path.exists() and not path.is_symlink():
        return None
    root = pack.root.resolve()
    resolved = path.resolve()
    if path.is_symlink() or not resolved.is_relative_to(root):
        raise DockitError(
            "DAMAGED",
            f"unsafe asset path in docpack: {path}",
            "re-ingest the source into a clean docpack",
        )
    if not resolved.is_file():
        return None
    return resolved


def _asset_src(pack, path: Path, folder: str, embed: bool) -> str | None:
    path = _safe_asset(pack, path)
    if path is None:
        return None
    if not embed:
        return f"{folder}/{html.escape(path.name, quote=True)}"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    mime = ("image/jpeg"
            if path.suffix.lower() in {".jpg", ".jpeg"}
            else "image/png")
    return f"data:{mime};base64,{data}"


def _copy_asset(pack, out: Path, source: Path) -> None:
    source_dir = pack.root / "images"
    destination_dir = out.parent / "images"
    if source_dir.is_symlink():
        raise DockitError(
            "DAMAGED",
            f"unsafe asset directory in docpack: {source_dir}",
            "re-ingest the source into a clean docpack",
        )
    if destination_dir.is_symlink():
        raise DockitError(
            "BAD_INPUT",
            f"unsafe asset destination: {destination_dir}",
            "remove the symlink or choose another output directory",
        )
    safe_source = _safe_asset(pack, source)
    if safe_source is None:
        return
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / source.name
    if destination.is_symlink():
        raise DockitError(
            "BAD_INPUT",
            f"unsafe asset destination: {destination}",
            "remove the symlink or choose another output directory",
        )
    if safe_source != destination.resolve():
        shutil.copyfile(safe_source, destination)


def _font_style(font: dict | None) -> str:
    font = font or {}
    styles = []
    # A bare `font-family:"Garamond"` is not a font the browser has -- see
    # webfonts.py for the measured width error that substituting silently
    # for it costs, and why it lands as overlapping text in this
    # converter's absolute layout specifically.
    stack = webfonts.stack_for(_family_of(font))
    if stack:
        styles.append(f"font-family:{stack}")
    size = font.get("size")
    if isinstance(size, (int, float)) and size > 0:
        styles.append(f"font-size:{_number(size)}pt")
    if font.get("bold") is True:
        styles.append("font-weight:700")
    if font.get("italic") is True:
        styles.append("font-style:italic")
    color = _safe_color(font.get("color"))
    if color:
        styles.append(f"color:{color}")
    return ";".join(styles)


def _layout_style(bbox) -> str:
    if not bbox:
        return ""
    left, top, right, bottom = map(float, bbox)
    width = max(0.0, right - left)
    height = max(0.0, bottom - top)
    return (f"position:absolute;left:{_number(left)}pt;top:{_number(top)}pt;"
            f"width:{_number(width)}pt;min-height:{_number(height)}pt")


def _block_presentation(
    block: dict,
    page_width: float,
    layout_style: str,
) -> tuple[str, str]:
    styles = [style for style in (
        _font_style(block.get("font")), layout_style) if style]

    classes = ["block"]
    bbox = block.get("bbox")
    if bbox and page_width > 0:
        center = (float(bbox[0]) + float(bbox[2])) / 2.0
        tolerance = max(4.0, page_width * 0.01)
        if abs(center - page_width / 2.0) <= tolerance:
            classes.append("align-center")
    return " ".join(classes), ";".join(styles)


def _column_widths(cells, column_count: int) -> list[float]:
    edges = sorted({float(x)
                    for row in (cells or [])
                    for cell in row if cell and cell.get("bbox")
                    for x in (cell["bbox"][0], cell["bbox"][2])})
    if len(edges) != column_count + 1:
        return []
    total = edges[-1] - edges[0]
    if total <= 0:
        return []
    return [(right - left) / total * 100.0
            for left, right in zip(edges, edges[1:])]


def _table_html(entry, rows, cells=None, layout_style: str = "") -> str:
    # The header comes from the manifest entry, never blindly from rows[0]:
    # a continuation table's CSV is entirely data rows.
    header, body = table_with_header(entry, rows)
    if not header and not body:
        return ""
    column_count = max([len(header), *(len(row) for row in body)])
    widths = _column_widths(cells, column_count)
    colgroup = ""
    if widths:
        columns = "".join(
            f'<col style="width:{_number(width)}%">' for width in widths)
        colgroup = f"<colgroup>{columns}</colgroup>"
    head = "".join(f"<th>{_text_html(c)}</th>" for c in header)
    head_style = html.escape(_font_style(entry.get("header_font")), quote=True)
    body_html = "".join(
        "<tr>" + "".join(f"<td>{_text_html(c)}</td>" for c in row) + "</tr>"
        for row in body)
    styles = [style for style in (
        _font_style(entry.get("font")), layout_style) if style]
    table_style = html.escape(";".join(styles), quote=True)
    return (f'<div class="table-wrap" style="{table_style}"><table>{colgroup}'
            f'<thead style="{head_style}"><tr>{head}</tr></thead>'
            f"<tbody>{body_html}</tbody></table></div>")


def _image_html(
    pack,
    record: dict,
    embed_images: bool,
    layout_style: str = "",
    out: Path | None = None,
) -> str:
    name = Path(record["name"]).name
    image_path = pack.root / "images" / name
    if not image_path.is_file():
        return ""
    if embed_images:
        src = _asset_src(pack, image_path, "images", True)
    else:
        if out is not None:
            _copy_asset(pack, out, image_path)
        src = _asset_src(pack, image_path, "images", False)
    if src is None:
        return ""
    bbox = record.get("bbox")
    size = ""
    if bbox:
        width = max(0.0, float(bbox[2]) - float(bbox[0]))
        height = max(0.0, float(bbox[3]) - float(bbox[1]))
        size = f' style="width:{_number(width)}pt;height:{_number(height)}pt"'
    alt = html.escape(image_path.stem, quote=True)
    figure_style = (f' style="{html.escape(layout_style, quote=True)}"'
                    if layout_style else "")
    return (f'<figure class="image"{figure_style}><img src="{src}" alt="{alt}"'
            f"{size}></figure>")


def _is_full_page_image(record: dict, page_width: float, page_height: float) -> bool:
    bbox = record.get("bbox")
    if not bbox or page_width <= 0 or page_height <= 0:
        return False
    left, top, right, bottom = map(float, bbox)
    covered_width = max(0.0, min(right, page_width) - max(left, 0.0))
    covered_height = max(0.0, min(bottom, page_height) - max(top, 0.0))
    return (covered_width / page_width >= 0.9
            and covered_height / page_height >= 0.9)


def _unique_image_records(records: list[dict]) -> list[dict]:
    unique = []
    seen = set()
    for record in records:
        key = (Path(record["name"]).name, tuple(record.get("bbox") or ()))
        if key in seen:
            continue
        seen.add(key)
        unique.append(record)
    return unique


def _graphics_html(graphics: dict) -> list[str]:
    markup = []
    rules_markup = []
    for rule in graphics.get("rules", []):
        bbox = rule.get("bbox")
        if not bbox:
            continue
        left, top, right, bottom = map(float, bbox)
        direction = rule.get("dir")
        if direction not in {"h", "v"}:
            direction = "h" if abs(right - left) >= abs(bottom - top) else "v"
        measured = (abs(bottom - top) if direction == "h"
                    else abs(right - left))
        recorded = float(rule.get("width") or 0.0)
        thickness = max(0.1, recorded or measured or 0.5)
        if direction == "h":
            left_pos = min(left, right)
            top_pos = (top + bottom) / 2.0 - thickness / 2.0
            width = abs(right - left)
            height = thickness
            css_class = "horizontal"
        else:
            left_pos = (left + right) / 2.0 - thickness / 2.0
            top_pos = min(top, bottom)
            width = thickness
            height = abs(bottom - top)
            css_class = "vertical"
        style = (f"left:{_number(left_pos)}pt;top:{_number(top_pos)}pt;"
                 f"width:{_number(width)}pt;height:{_number(height)}pt")
        rules_markup.append(
            f'<span class="graphic rule {css_class}" aria-hidden="true" '
            f'style="{style}"></span>')

    for box in graphics.get("boxes", []):
        bbox = box.get("bbox")
        stroke = bool(box.get("stroke"))
        fill = _safe_color(box.get("fill"))
        if not bbox or (not stroke and not fill):
            continue
        left, top, right, bottom = map(float, bbox)
        border_width = max(0.1, float(box.get("width") or 0.5))
        style = (
            f"left:{_number(min(left, right))}pt;top:{_number(min(top, bottom))}pt;"
            f"width:{_number(abs(right - left))}pt;"
            f"height:{_number(abs(bottom - top))}pt;"
        )
        style += (f"border-width:{_number(border_width)}pt"
                  if stroke else "border:none")
        if fill:
            style += f";background:{fill}"
        markup.append(
            f'<span class="graphic box" aria-hidden="true" '
            f'style="{style}"></span>')
    return markup + rules_markup


def to_html(pack, out, *, embed_images: bool = False) -> Path:
    manifest = pack.manifest()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tables_by_page: dict[int, list[dict]] = {}
    tables_by_id: dict[str, dict] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry)
        tables_by_id[entry["id"]] = entry

    parts = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             f"<title>{html.escape(str(manifest['source']))}</title>",
             f"<style>{_CSS}</style></head><body>"]

    for page in manifest["pages_index"]:
        page_width = float(page.get("width") or 612.0)
        page_height = float(page.get("height") or 792.0)
        image_records = _unique_image_records(
            list(pack.page_images(page["n"])))
        scanned = (page.get("ocr_conf") is not None
                   or manifest.get("kind") == "scanned")
        page_style = (f"--page-width:{_number(page_width)}pt;"
                      f"--page-height:{_number(page_height)}pt")
        parts.append(
            f'<section class="page" id="page-{page["n"]}" '
            f'style="{page_style}">')
        parts.append('<div class="page-content native-layout">')
        parts.extend(_graphics_html(pack.page_graphics(page["n"])))
        emitted_tables: set[str] = set()
        blocks = pack.page_blocks(page["n"])
        recorded_names = {Path(record["name"]).name for record in image_records}
        if scanned:
            image_records = [
                record for record in image_records
                if not _is_full_page_image(record, page_width, page_height)
            ]
        image_records.extend(
            {"name": image.name, "bbox": None}
            for image in sorted(
                (pack.root / "images").glob(f"p{page['n']:04d}_*"))
            if image.name not in recorded_names
        )
        elements = [
            (float((block.get("bbox") or [0, float("inf")])[1]),
             order, "block", block)
            for order, block in enumerate(blocks)
        ]
        elements.extend(
            (float(record["bbox"][1]) if record.get("bbox") else float("inf"),
             len(blocks) + order, "image", record)
            for order, record in enumerate(image_records)
        )
        for top, _, kind, payload in sorted(elements):
            bbox = payload.get("bbox")
            layout_style = _layout_style(bbox)
            if kind == "image":
                markup = _image_html(
                    pack, payload, embed_images, layout_style, out)
                if markup:
                    parts.append(markup)
                continue
            block = payload
            if block["role"] == "table":
                # Ingest-internal placeholder text (see
                # ingest/roles.py:make_table_stub_block) -- the real table
                # is rendered here from the manifest/CSV data so following
                # content stays after it in source order.
                table_id = block.get("table_id")
                entry = tables_by_id.get(table_id)
                if entry is not None:
                    emitted_tables.add(entry["id"])
                    if entry.get("suspect") == "low_token_reality":
                        warnings.warn(
                            f"html: table {entry['id']}: flagged suspect "
                            "(low_token_reality); table skipped to avoid "
                            "drawing a garbage grid over prose")
                    else:
                        parts.append(_table_html(
                            entry,
                            pack.table_rows(entry["id"]),
                            pack.table_cells(entry["id"]),
                            layout_style,
                        ))
                continue
            text = _text_html(block["text"])
            classes, style = _block_presentation(
                block, page_width, layout_style)
            open_block = (f'<div class="{classes}"'
                          f' style="{html.escape(style, quote=True)}">')
            if block["role"] == "heading":
                parts.append(f"{open_block}<h2>{text}</h2></div>")
            elif block["text"].strip():
                parts.append(f"{open_block}<p>{text}</p></div>")
        for entry in tables_by_page.get(page["n"], []):
            if entry["id"] in emitted_tables:
                continue
            if entry.get("suspect") == "low_token_reality":
                warnings.warn(
                    f"html: table {entry['id']}: flagged suspect "
                    "(low_token_reality); table skipped to avoid drawing "
                    "a garbage grid over prose")
                continue
            # A table with no stub block never entered the loop above, so
            # its position has to come from the manifest entry rather than
            # from an owning block's bbox. Without it the absolute layout
            # drops the table at the container origin, on top of the prose
            # that still holds its words -- a stream table's text is not
            # excluded from the page (see ingest/__init__.py), which is
            # exactly why it has no stub.
            parts.append(_table_html(
                entry,
                pack.table_rows(entry["id"]),
                pack.table_cells(entry["id"]),
                _layout_style(entry.get("bbox")),
            ))
        parts.append("</div>")
        parts.append("</section>")

    parts.append("</body></html>")
    out.write_text("\n".join(parts), encoding="utf-8")
    return out
