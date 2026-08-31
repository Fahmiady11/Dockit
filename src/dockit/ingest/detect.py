"""Decide whether a page carries a usable text layer.

Blanket OCR on a digital document is both slower and less accurate, so this
runs per page and only pages that fail it are sent to tesseract.

Rule
----
- No characters at all -> "scanned". There is nothing to extract.
- Otherwise -> "scanned" only if BOTH (a) the character count is below the
  low-text floor (MIN_CHARS_DIGITAL) AND (b) a raster image covers most of
  the page (>= SCAN_IMAGE_COVERAGE). Otherwise -> "digital".

Why not just a character floor
-------------------------------
An earlier version treated MIN_CHARS_DIGITAL as an absolute floor: any page
under it was declared "scanned", full stop. That is wrong, because a LOW
character count is not evidence of a scan by itself. A figure page, a cover,
a section divider, or any other mostly-blank/mostly-image page can carry
only a handful of characters (a caption, a title) and still have a perfectly
extractable text layer -- it is genuinely digital. The absolute floor sent
such pages to OCR (or, before OCR existed, rejected them outright) even
though there was nothing wrong with their text.

What actually makes a page a scan is not sparse text -- it is a page that is
essentially a photograph of paper: a raster image covering most of the page,
with at most a trace of text stamped on top of it (a page number, a header
added by the scanning software). So sparse text only becomes a "scanned"
verdict when it is corroborated by image coverage. A sparse-but-image-free
page (or a page whose image is incidental, like a small figure) stays
"digital".

Do not "simplify" this back to a bare character-count floor -- that
reintroduces a real ingest defect (see Task 6): it broke ingestion of any
digital page containing a small embedded image plus a short caption.

The sandwich-scan asymmetry (deliberate, Task 7)
-------------------------------------------------
Image coverage is consulted only when the character count is BELOW
MIN_CHARS_DIGITAL. At or above the floor, ``page_kind`` returns "digital"
unconditionally -- it never looks at image coverage at all, no matter how
much of the page a raster covers. This is asymmetric on purpose: it means a
"sandwich" scan (a full-page scanned image with a pre-existing OCR text
layer of, say, 30 characters, produced by some prior scan-and-OCR tool)
is classified "digital", and ingest uses that existing text layer rather
than re-rasterizing the page and running our own OCR over it a second
time.

That is the intended outcome, not an oversight: a text layer that is
already there -- however it got there -- is strictly better to read than
to discard and reconstruct. Re-OCRing throws away whatever accuracy the
original layer has (which may itself be hand-corrected or from a better
OCR engine) and replaces it with a fresh guess, at the cost of a render
plus a tesseract pass, for no accuracy benefit. This mirrors what
``pdftotext`` and other text-layer-first tools do, and Task 7's OCR path
relies on this rule to decide when it may skip rendering a page at all.

Do not "fix" this by making page_kind check image coverage above the
floor too -- that would send every sandwich scan through OCR a second
time, silently discarding a perfectly good existing text layer for a
strictly worse, re-guessed one.
"""

MIN_CHARS_DIGITAL = 20  # low-text floor; only decisive together with image coverage
SCAN_IMAGE_COVERAGE = 0.5  # a raster covering at least half the page

# NOTE on the previous MIN_DENSITY check: an earlier version additionally
# required chars-per-area density >= 0.5 per 10,000 sq points even for pages
# at or above MIN_CHARS_DIGITAL, and used density as the sole test below the
# floor. That was dropped deliberately, not silently: density alone has the
# same flaw as the absolute character floor. A large, mostly-blank divider
# page with a short heading and NO image (e.g. "PART ONE") has low
# chars-per-area density but is unambiguously digital -- there is no raster
# to justify OCR. Gating on image coverage instead of density fixes both the
# image-caption case (Task 6) and this text-only sparse case in one rule.


def _image_coverage(page) -> float:
    """Fraction of the page area covered by raster images, clamped to
    [0.0, 1.0].

    pdfplumber's ``page.images`` entries carry x0/x1/top/bottom in page
    coordinates; area is summed naively and divided by the page area.
    Overlapping images can push that naive sum above the true covered area,
    so the result is clamped rather than left to misbehave (e.g. letting a
    caller compare a >1.0 "coverage" against a <=1.0 threshold and always
    win).
    """
    area = float(page.width) * float(page.height)
    if area <= 0:
        return 0.0
    covered = sum(
        max(float(image["x1"]) - float(image["x0"]), 0.0)
        * max(float(image["bottom"]) - float(image["top"]), 0.0)
        for image in page.images
    )
    return min(covered / area, 1.0)


def page_kind(page) -> str:
    chars = page.chars
    if not chars:
        return "scanned"
    if len(chars) >= MIN_CHARS_DIGITAL:
        return "digital"
    return "scanned" if _image_coverage(page) >= SCAN_IMAGE_COVERAGE else "digital"
