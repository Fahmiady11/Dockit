"""Extract images embedded in a page, in page order."""

from pathlib import Path

from .. import backends


def extract_images(pdf_path, page_no: int) -> list[tuple[str, bytes]]:
    backends.require("pikepdf", "PIL")
    import io

    import pikepdf
    from PIL import Image

    out: list[tuple[str, bytes]] = []
    with pikepdf.open(str(Path(pdf_path))) as pdf:
        page = pdf.pages[page_no - 1]
        for index, (_, raw) in enumerate(page.get_images().items(), start=1):
            try:
                pil = pikepdf.PdfImage(raw).as_pil_image()
            except Exception:
                continue
            if pil.mode not in ("RGB", "RGBA", "L"):
                pil = pil.convert("RGB")
            buffer = io.BytesIO()
            pil.save(buffer, format="PNG")
            out.append((f"p{page_no:04d}_i{index:02d}.png", buffer.getvalue()))
    return out
