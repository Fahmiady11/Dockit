"""Extract images embedded in a page, in page order, with their placement.

Two sources, because one is not enough on real documents: images referenced
by the page's own resources, and images reachable only through an
annotation's appearance stream. A university seal placed as a /Screen
annotation lives entirely in the second, and `Page.get_images()` cannot see
it -- it recurses form XObjects reachable from page CONTENT, never from
annotations, and so reports a page with a visible logo as having no images
at all.
"""

from pathlib import Path

from .. import backends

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


def _page_height(page) -> float:
    box = page.get("/MediaBox") or [0, 0, 612, 792]
    return abs(float(box[3]) - float(box[1]))


def _rect_to_bbox(rect, page_height: float) -> list[float]:
    """An annotation /Rect (bottom-up) as this codebase's top-down bbox."""
    x0, y0, x1, y1 = (float(v) for v in rect)
    return [round(min(x0, x1), 2), round(page_height - max(y0, y1), 2),
            round(max(x0, x1), 2), round(page_height - min(y0, y1), 2)]


def _content_bboxes(pdf_path, page_no: int) -> list[list[float]]:
    """Top-down bboxes for the page's content-stream images.

    Read through pdfplumber rather than resolved from the CTM by hand: it
    already interprets the content stream and reports each placed image's
    page rectangle, and it is already a dependency. Order matches
    `get_images()` closely enough in practice; where it does not, the count
    check in `extract_images` drops back to no position rather than
    reporting a wrong one.
    """
    import pdfplumber

    with pdfplumber.open(str(pdf_path)) as pdf:
        if page_no > len(pdf.pages):
            return []
        page = pdf.pages[page_no - 1]
        return [[round(float(im["x0"]), 2), round(float(im["top"]), 2),
                 round(float(im["x1"]), 2), round(float(im["bottom"]), 2)]
                for im in (getattr(page, "images", None) or [])]


def extract_images(pdf_path, page_no: int) -> tuple[list[dict], list[str]]:
    """`([{name, data, bbox, src}], warnings)` for one page.

    `bbox` is None when position could not be established -- an honest
    "unknown", never a guess. `src` is "content" or "annot".
    """
    backends.require("pikepdf", "PIL")

    import pikepdf

    out: list[dict] = []
    warnings: list[str] = []
    index = 0
    with pikepdf.open(str(Path(pdf_path))) as pdf:
        page = pdf.pages[page_no - 1]

        content = [raw for _, raw in page.get_images().items()]
        boxes = _content_bboxes(pdf_path, page_no)
        if len(boxes) != len(content):
            # Counts disagree, so pairing by order would risk attaching one
            # image's rectangle to another. Report no position instead.
            boxes = [None] * len(content)
        for raw, bbox in zip(content, boxes):
            data = _to_png(raw, page_no, warnings)
            if data is None:
                continue
            index += 1
            out.append({"name": f"p{page_no:04d}_i{index:02d}.png",
                        "data": data, "bbox": bbox, "src": "content"})

        height = _page_height(page.obj)
        for annot in (page.obj.get("/Annots") or []):
            appearance = (annot.get("/AP") or {}).get("/N")
            if appearance is None:
                continue
            rect = annot.get("/Rect")
            bbox = _rect_to_bbox(rect, height) if rect is not None else None
            for raw in _images_in_resources(appearance.get("/Resources")):
                data = _to_png(raw, page_no, warnings)
                if data is None:
                    continue
                index += 1
                out.append({"name": f"p{page_no:04d}_i{index:02d}.png",
                            "data": data, "bbox": bbox, "src": "annot"})
    return out, warnings
