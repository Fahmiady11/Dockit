"""Extract images embedded in a page, in page order, with their placement.

Three sources, because one is not enough on real documents:

* images referenced by the page's own resources;
* images reachable only through an annotation's appearance stream -- a
  university seal placed as a /Screen annotation lives entirely here, and
  `Page.get_images()` cannot see it: it recurses form XObjects reachable
  from page CONTENT, never from annotations, and so reports a page with a
  visible logo as having no images at all;
* images reachable only through a PATTERN -- `tes10` draws its crest as a
  plain rect whose FILL is a tiling pattern, and the raster lives in that
  pattern's own resource dictionary. The page's `/XObject` dict is empty,
  its content stream has no `Do` and no inline `BI`, so both sources above
  see nothing, and the rect itself reaches `graphics.extract_graphics` as a
  fill pdfplumber cannot turn into a colour -- an invisible box. The logo
  was missing from every converter's output because it was missing from
  the docpack.

All three land in the same records, so every converter draws a
pattern-backed logo exactly the way it already draws any other image.
"""

from pathlib import Path

from .. import backends
from .graphics import pattern_fill_name

# An appearance stream nests a form inside a form on real documents (the
# sample's logo is two deep). The bound stops a malformed or hostile file
# from recursing without end.
_MAX_FORM_DEPTH = 8


def _to_png(raw, page_no: int, warnings: list[str]) -> bytes | None:
    import io

    import pikepdf
    from PIL import Image

    try:
        pil = pikepdf.PdfImage(raw).as_pil_image()
    except Exception as exc:
        detail = str(exc)
        if len(detail) > 200:
            detail = detail[:200] + "..."
        warnings.append(
            f"page {page_no}: image conversion raised "
            f"{type(exc).__name__}: {detail}")
        return None
    if pil.mode not in ("RGB", "RGBA", "L"):
        pil = pil.convert("RGB")
    buffer = io.BytesIO()
    pil.save(buffer, format="PNG")
    return buffer.getvalue()


def _images_in_resources(resources, depth: int = 0) -> list:
    """Every image XObject reachable from a resources dictionary.

    Recurses through form XObjects, which is exactly what
    `Page.get_images()` does for page content and exactly what nothing does
    for an appearance stream.
    """
    if resources is None or depth > _MAX_FORM_DEPTH:
        return []
    xobjects = resources.get("/XObject")
    if xobjects is None:
        return []
    out = []
    for obj in xobjects.values():
        subtype = obj.get("/Subtype")
        if subtype == "/Image":
            out.append(obj)
        elif subtype == "/Form":
            out.extend(_images_in_resources(obj.get("/Resources"), depth + 1))
    return out


def _tiling_pattern_image(pikepdf_page, key: str):
    """The one image XObject a tiling pattern paints, or None.

    A PatternType 1 (tiling) pattern is a little content stream with its
    OWN resource dictionary, and an author who wants a logo without a
    page-level `Do` can put the raster there: `tes10`'s `/P1` is exactly
    `76.12 0 0 74.25 0 0 cm /X1 Do` over an `/XObject` holding one
    DCTDecode image. Nothing that walks the PAGE's resources can reach it.

    Deliberately conservative -- None, never a guess, for everything this
    is not sure of, so the caller falls back to today's behaviour:

    * a PatternType 2 (shading) pattern is a gradient, not a raster. There
      is no image to take and rasterising the shading ourselves would be
      inventing pixels the file does not contain.
    * a tiling pattern painting NO image is a hatch or a texture built
      from vectors; there is nothing to extract.
    * a tiling pattern painting SEVERAL images is a genuine tile whose
      placement cannot be reduced to the single rect the caller has. All
      of them would be stacked at one bbox, so none of them is taken.
    * a malformed or unreadable pattern raises here and is swallowed. An
      ingest that refuses the whole document over one decorative fill is
      worse than one that leaves the fill out, which is the ingest
      convention everywhere else in this package.
    """
    try:
        resources = pikepdf_page.resources
        patterns = resources.get("/Pattern") if resources is not None else None
        if patterns is None:
            return None
        pattern = patterns.get(key)
        if pattern is None or int(pattern.get("/PatternType", 0)) != 1:
            return None
        found = _images_in_resources(pattern.get("/Resources"))
    except Exception:
        return None
    return found[0] if len(found) == 1 else None


def _page_extent(plumber_page) -> tuple[float, float]:
    """The page's UNROTATED width and height, in points.

    `plumber_page.width`/`.height` are the page as *displayed*: pdfplumber
    swaps them on a /Rotate 90 or 270 page. `_rect_to_bbox` needs the
    unrotated pair, because an annotation `/Rect` is written in unrotated
    user space, so the swap is undone here.
    """
    width = float(plumber_page.width)
    height = float(plumber_page.height)
    if _rotation_of(plumber_page) in (90, 270):
        return height, width
    return width, height


def _rotation_of(plumber_page) -> int:
    return int(getattr(plumber_page, "rotation", 0) or 0) % 360


def _rect_to_bbox(rect, width: float, height: float,
                  rotation: int) -> list[float] | None:
    """An annotation /Rect as this codebase's top-down, ROTATED bbox.

    A `/Rect` is bottom-up and, crucially, in *unrotated* user space, while
    every other bbox in a docpack -- text, lines, graphics, content images,
    `pages_index[].width/height` -- comes from pdfplumber and is in the
    page's rotated display space. On a /Rotate 90 page, flipping the rect
    against a page height alone lands it in a different coordinate space
    from everything else it will be compared against, with nothing to catch
    it. So the page rotation is applied here too.

    `width`/`height` are the UNROTATED page extent (see `_page_extent`).
    The four mappings from unrotated bottom-up `(x, y)` to displayed
    top-down `(dx, dtop)` were verified against pdfplumber's own content-
    image rectangles on a rotated page -- see
    `test_a_rotated_annotation_lands_where_pdfplumber_puts_content`.

    Returns None for a rotation that is not a multiple of 90; the PDF
    specification does not permit one, and an honest "unknown" beats a
    confidently wrong rectangle.
    """
    x0, y0, x1, y1 = (float(v) for v in rect)
    xs = (min(x0, x1), max(x0, x1))
    ys = (min(y0, y1), max(y0, y1))
    if rotation == 0:
        corners = [(x, height - y) for x in xs for y in ys]
    elif rotation == 90:
        corners = [(y, x) for x in xs for y in ys]
    elif rotation == 180:
        corners = [(width - x, y) for x in xs for y in ys]
    elif rotation == 270:
        corners = [(height - y, width - x) for x in xs for y in ys]
    else:
        return None
    dxs = [c[0] for c in corners]
    dtops = [c[1] for c in corners]
    return [round(min(dxs), 2), round(min(dtops), 2),
            round(max(dxs), 2), round(max(dtops), 2)]


def _content_bboxes(plumber_page) -> dict[str, list[float]]:
    """Top-down bboxes for the page's content-stream images, by XObject name.

    Read through pdfplumber rather than resolved from the CTM by hand: it
    already interprets the content stream and reports each placed image's
    page rectangle, and the ingest loop already holds the page -- so it is
    passed in rather than reopened, which is the whole cost of this
    function.

    Keyed by resource name, not by position. pdfplumber lists images in
    content-stream *placement* order and pikepdf's `get_images()` keys them
    in resource-dictionary order; those coincide by convention, not by rule,
    and two images placed out of resource-name order would pass an
    equal-count check and then receive each other's rectangles. The name is
    an exact key and is free: pdfplumber reports `'I1'` where pikepdf's key
    is `'/I1'`.
    """
    out: dict[str, list[float]] = {}
    for im in (getattr(plumber_page, "images", None) or []):
        name = im.get("name")
        if name is None:
            continue
        out["/" + str(name)] = [
            round(float(im["x0"]), 2), round(float(im["top"]), 2),
            round(float(im["x1"]), 2), round(float(im["bottom"]), 2)]
    return out


def extract_images(pdf_path, page_no: int,
                   plumber_page) -> tuple[list[dict], list[str]]:
    """`([{name, data, bbox, src}], warnings)` for one page.

    `plumber_page` is the live `pdfplumber.page.Page` the ingest loop is
    already holding for this page. It is passed in rather than reopened:
    reopening the whole document once per page cost 0.158s per page of pure
    duplicate parsing, and it is also the only rotation-aware view of the
    page's coordinate space, which the annotation rectangles below need.

    `bbox` is None when position could not be established -- an honest
    "unknown", never a guess. `src` is "content", "pattern" or "annot".
    A "pattern" record carries an extra `pattern` key (the /Pattern
    resource name it came from) for the caller to pass on to
    `graphics.extract_graphics`; it is not part of the docpack record.
    """
    backends.require("pikepdf", "PIL")

    import pikepdf

    out: list[dict] = []
    warnings: list[str] = []
    index = 0
    boxes = _content_bboxes(plumber_page)
    width, height = _page_extent(plumber_page)
    rotation = _rotation_of(plumber_page)
    skew_warned = False
    with pikepdf.open(str(Path(pdf_path))) as pdf:
        page = pdf.pages[page_no - 1]

        for key, raw in page.get_images().items():
            bbox = boxes.get(str(key))
            # get_images() walks the resource dictionary, not the page's
            # drawing operators.  A resource can therefore be inherited or
            # left over without ever being painted on this page (tes3 page
            # 2 carries its page-1 logo as /I1 but has no /I1 Do operator).
            # pdfplumber only reports images that are actually placed.  No
            # matching rectangle means there is no visible page image to
            # preserve, and extracting the raw resource would later invent
            # a full-size image on a page of its own.
            if bbox is None:
                continue
            data = _to_png(raw, page_no, warnings)
            if data is None:
                continue
            index += 1
            out.append({"name": f"p{page_no:04d}_i{index:02d}.png",
                        "data": data, "bbox": bbox,
                        "src": "content"})

        # Pattern-filled rects, read BEFORE annotations because they are
        # page content and belong in content order. The rect's own bbox is
        # the placement: a pattern is painted THROUGH the path that names
        # it, so the path is where the reader sees it, and on `tes10` the
        # rect ([62.6, 10.12, 138.72, 84.37]) matches the pattern matrix's
        # own placement of the image to a hundredth of a point.
        for item in (getattr(plumber_page, "rects", None) or []):
            key = pattern_fill_name(item)
            if key is None:
                continue
            raw = _tiling_pattern_image(page, key)
            if raw is None:
                continue
            data = _to_png(raw, page_no, warnings)
            if data is None:
                continue
            index += 1
            out.append({"name": f"p{page_no:04d}_i{index:02d}.png",
                        "data": data,
                        "bbox": [round(float(item["x0"]), 2),
                                 round(float(item["top"]), 2),
                                 round(float(item["x1"]), 2),
                                 round(float(item["bottom"]), 2)],
                        "src": "pattern",
                        # Read back by the ingest loop, which hands the
                        # consumed keys to `graphics.extract_graphics` so
                        # the same rect is not ALSO kept as a box. Not
                        # written to the docpack.
                        "pattern": key})

        for annot in (page.obj.get("/Annots") or []):
            appearance = (annot.get("/AP") or {}).get("/N")
            if appearance is None:
                continue
            rect = annot.get("/Rect")
            bbox = (None if rect is None
                    else _rect_to_bbox(rect, width, height, rotation))
            for raw in _images_in_resources(appearance.get("/Resources")):
                data = _to_png(raw, page_no, warnings)
                if data is None:
                    continue
                index += 1
                if rect is not None and bbox is None and not skew_warned:
                    skew_warned = True
                    warnings.append(
                        f"page {page_no}: /Rotate {rotation} is not a "
                        f"multiple of 90, so an annotation image's page "
                        f"rectangle could not be resolved; its position is "
                        f"recorded as unknown")
                out.append({"name": f"p{page_no:04d}_i{index:02d}.png",
                            "data": data, "bbox": bbox, "src": "annot"})
    return out, warnings
