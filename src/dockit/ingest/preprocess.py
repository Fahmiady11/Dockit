"""Image cleanup before OCR. Every step is opt-in except deskew."""

from ..errors import DockitError

STEPS = ("deskew", "denoise", "contrast", "grayscale")
DESKEW_MIN_DEGREES = 0.5


def autodeskew(image):
    """Rotate using tesseract's own orientation detection. Returns (image, degrees)."""
    import pytesseract

    try:
        osd = pytesseract.image_to_osd(image, output_type=pytesseract.Output.DICT)
        angle = float(osd.get("rotate", 0) or 0)
    except Exception:
        return image, 0.0
    if abs(angle) < DESKEW_MIN_DEGREES:
        return image, 0.0
    return image.rotate(-angle, expand=True, fillcolor="white"), angle


def apply(image, steps: tuple[str, ...]):
    from PIL import ImageFilter, ImageOps

    unknown = [s for s in steps if s and s not in STEPS]
    if unknown:
        raise DockitError("BAD_INPUT", f"unknown preprocess step(s): {unknown}",
                          hint=f"available: {', '.join(STEPS)}")
    for step in steps:
        if step == "deskew":
            image, _ = autodeskew(image)
        elif step == "denoise":
            image = image.filter(ImageFilter.MedianFilter(size=3))
        elif step == "grayscale":
            image = ImageOps.grayscale(image)
        elif step == "contrast":
            image = ImageOps.autocontrast(ImageOps.grayscale(image))
    return image
