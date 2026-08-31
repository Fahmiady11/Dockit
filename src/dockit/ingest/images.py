"""Extract images embedded in a page, in page order."""

from pathlib import Path

from .. import backends


def extract_images(pdf_path, page_no: int) -> tuple[list[tuple[str, bytes]], list[str]]:
    backends.require("pikepdf", "PIL")
    import io

    import pikepdf
    from PIL import Image

    out: list[tuple[str, bytes]] = []
    warnings: list[str] = []
    with pikepdf.open(str(Path(pdf_path))) as pdf:
        page = pdf.pages[page_no - 1]
        for index, (_, raw) in enumerate(page.get_images().items(), start=1):
            try:
                pil = pikepdf.PdfImage(raw).as_pil_image()
            except Exception as exc:
                detail = str(exc)
                if len(detail) > 200:
                    detail = detail[:200] + "..."
                warnings.append(
                    f"page {page_no}: image conversion raised "
                    f"{type(exc).__name__}: {detail}")
                continue
            if pil.mode not in ("RGB", "RGBA", "L"):
                pil = pil.convert("RGB")
            buffer = io.BytesIO()
            pil.save(buffer, format="PNG")
            out.append((f"p{page_no:04d}_i{index:02d}.png", buffer.getvalue()))
    return out, warnings
