"""Decide whether a page carries a usable text layer.

Blanket OCR on a digital document is both slower and less accurate, so this
runs per page and only pages that fail it are sent to tesseract.
"""

MIN_CHARS_DIGITAL = 20
MIN_DENSITY = 0.5  # characters per 10,000 square points


def page_kind(page) -> str:
    chars = page.chars
    if len(chars) < MIN_CHARS_DIGITAL:
        return "scanned"
    area = max(float(page.width) * float(page.height), 1.0)
    density = len(chars) / area * 10_000
    return "digital" if density >= MIN_DENSITY else "scanned"
