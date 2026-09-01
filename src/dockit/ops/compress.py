"""Shrink a PDF without Ghostscript.

Two levers: recompress object streams, and downsample images whose effective
resolution exceeds the target. Text is never rasterized, so selectability is
preserved and reported.
"""

import io
import subprocess
from pathlib import Path

from .. import backends
from ..errors import DockitError

TARGET_DPI = {"screen": 72, "ebook": 150, "prepress": 300}


def _text_chars(path: Path) -> int | None:
    """Extractable characters, or None when extraction could not run.

    "pdftotext is absent" and "this PDF genuinely has no text" are different
    facts. Collapsing both to 0 made `text_after >= text_before * 0.95`
    compare 0 against 0 and report text_selectable=True for a check that
    never actually ran.
    """
    try:
        done = subprocess.run(["pdftotext", str(path), "-"], capture_output=True,
                              text=True, timeout=60)
    except Exception:
        return None
    if done.returncode != 0:
        return None
    return len((done.stdout or "").strip())


def _downsample(pdf, dpi: int) -> int:
    import pikepdf
    from PIL import Image

    resampled = 0
    for page in pdf.pages:
        box = page.mediabox
        width_pt = float(box[2]) - float(box[0]) or 612.0
        for name, raw in list(page.get_images().items()):
            try:
                pdf_image = pikepdf.PdfImage(raw)
                pil = pdf_image.as_pil_image()
            except Exception:
                continue
            effective = pil.width / (width_pt / 72.0)
            if effective <= dpi * 1.1:
                continue
            scale = dpi / effective
            new_size = (max(1, int(pil.width * scale)),
                        max(1, int(pil.height * scale)))
            pil = pil.convert("RGB").resize(new_size, Image.LANCZOS)
            buffer = io.BytesIO()
            pil.save(buffer, format="JPEG", quality=75, optimize=True)
            raw.write(buffer.getvalue(), filter=pikepdf.Name("/DCTDecode"))
            resampled += 1
    return resampled


def compress(src, out, *, target: str = "screen") -> dict:
    if target not in TARGET_DPI:
        raise DockitError("BAD_INPUT", f"unknown compression target: {target}",
                          hint=f"use one of {', '.join(TARGET_DPI)}")
    backends.require("pikepdf", "PIL")
    import pikepdf

    src, out = Path(src), Path(out)
    if not src.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {src}")

    before = src.stat().st_size
    text_before = _text_chars(src)

    try:
        with pikepdf.open(str(src)) as pdf:
            resampled = _downsample(pdf, TARGET_DPI[target])
            pdf.save(str(out), compress_streams=True, recompress_flate=True,
                     object_stream_mode=pikepdf.ObjectStreamMode.generate,
                     linearize=False)
    except pikepdf.PasswordError as exc:
        raise DockitError("ENCRYPTED", f"{src.name} is password protected",
                          hint="decrypt the file before compressing it") from exc
    except pikepdf.PdfError as exc:
        raise DockitError("DAMAGED", f"{src.name} could not be opened: {exc}",
                          hint="check the file opens in a PDF reader") from exc

    after = out.stat().st_size
    text_after = _text_chars(out)
    if text_before is None or text_after is None:
        selectable = None  # unknown, not confirmed
    else:
        selectable = text_after >= text_before * 0.95
    return {
        "before": before, "after": after,
        "ratio": round(after / before, 4) if before else 1.0,
        "target": target, "images_resampled": resampled,
        "text_selectable": selectable,
    }
