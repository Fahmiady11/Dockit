import pytest

from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures


def _fake_tesseract_data(blocks):
    """Build a pytesseract.image_to_data(output_type=Output.DICT)-shaped
    dict directly, bypassing tesseract entirely, so OCR role logic can be
    driven with exact, controlled word heights instead of whatever a real
    OCR pass happens to measure off a rendered fixture.

    `blocks` is a list of blocks; each block is a list of lines; each line
    is a list of (text, height) word tuples. Positions (left/top/width)
    are synthesized just well enough to keep words orderable -- only
    `height` is under test.
    """
    data = {"text": [], "conf": [], "block_num": [], "par_num": [],
            "line_num": [], "left": [], "top": [], "width": [], "height": []}
    top = 0
    for block_index, lines in enumerate(blocks):
        for line_index, words in enumerate(lines):
            left = 0
            for text, height in words:
                width = len(text) * 6
                data["text"].append(text)
                data["conf"].append(95)
                data["block_num"].append(block_index)
                data["par_num"].append(0)
                data["line_num"].append(line_index)
                data["left"].append(left)
                data["top"].append(top)
                data["width"].append(width)
                data["height"].append(height)
                left += width + 10
            top += 20
        top += 40  # gap between blocks; irrelevant to role logic
    return data


def test_scanned_pdf_is_classified_and_ocred(scanned_pdf, tmp_path):
    manifest = ingest(scanned_pdf, tmp_path / "dp", lang="eng")
    assert manifest["kind"] == "scanned"
    assert manifest["ocr"]["engine"] == "tesseract"
    assert manifest["ocr"]["lang"] == "eng"
    assert 0.0 < manifest["ocr"]["mean_conf"] <= 1.0


def test_ocr_recovers_the_known_text(scanned_pdf, tmp_path):
    ingest(scanned_pdf, tmp_path / "dp")
    text = DocPack.open(tmp_path / "dp").page_md(1)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in text


def test_low_confidence_pages_are_named_in_the_manifest(scanned_pdf, tmp_path):
    manifest = ingest(scanned_pdf, tmp_path / "dp")
    assert isinstance(manifest["ocr"]["low_conf_pages"], list)
    assert all(p["ocr_conf"] is not None for p in manifest["pages_index"])


def test_ocr_never_refuses_a_page_that_has_a_text_layer(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert manifest["ocr"] is None  # auto mode did not invoke tesseract


def test_force_ocr_runs_even_on_digital_pages(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp", ocr="force")
    assert manifest["ocr"] is not None


def test_never_ocr_fails_loudly_on_a_scan(scanned_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        ingest(scanned_pdf, tmp_path / "dp", ocr="never")
    assert caught.value.code == "NO_TEXT_LAYER"


def test_unavailable_language_is_reported_clearly(scanned_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        ingest(scanned_pdf, tmp_path / "dp", lang="fra")
    assert caught.value.code == "BAD_INPUT"
    assert "eng" in caught.value.hint


def test_ocr_body_paragraph_is_not_misread_as_heading(scanned_pdf, tmp_path):
    """Regression pin for the block-max-vs-word-median heading defect: a
    long body paragraph is likely to contain one word combining an
    ascender and a descender (e.g. "throughput,"), which made a
    block-wide max() read as tall as a real heading. Both ground-truth
    blocks are checked so the fix can't just widen the ratio -- see
    ocr.py's module docstring / HEADING_SIZE_RATIO comment for why that
    would only shift where the bug reproduces, not fix it.
    """
    manifest = ingest(scanned_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    body_block = next(b for b in blocks if "summarises" in b["text"])
    heading_block = next(
        b for b in blocks
        if fixtures.GROUND_TRUTH["text"]["heading"] in b["text"])
    assert body_block["role"] == "body"
    assert heading_block["role"] == "heading"


def test_ocr_tall_first_line_body_block_stays_body(monkeypatch):
    """The reviewer's exact repro for round 2: a body block whose FIRST
    line is a single tall word ("Throughput,", 10.56pt -- an
    ascender+descender word) sits on a page baselined at 8.4pt (threshold
    8.4 * HEADING_SIZE_RATIO = 9.66). Round 1's "block = first line's
    median" read this block as a heading purely because the outlier
    landed in line 0. Representing the block by the median of its
    per-line medians (round 2's fix) must average that outlier out. A
    genuine 17.28pt one-line heading is on the same page so the fix can't
    just be "nothing is ever a heading".

    The body block under test is deliberately kept to 3 lines (tall first
    line + 2 baseline lines), and a separate filler paragraph supplies the
    rest of the page's 8.4pt lines needed to pin the page baseline at
    exactly 8.4. That keeps the body block itself under
    roles.HEADING_MAX_LINES, so this test's pass/fail hinges purely on
    Fix 1 (the per-line-medians block score) and is not also rescued by
    Fix 2's block-length gate, which is covered by its own tests below.
    """
    from dockit.ingest import ocr as ocr_mod
    import pytesseract

    data = _fake_tesseract_data([
        [  # body block under test: outlier-tall first line, 2 baseline lines
            [("Throughput,", 10.56)],
            [("This", 8.4), ("document", 8.4)],
            [("summarises", 8.4), ("operations", 8.4)],
        ],
        [  # a genuine heading block elsewhere on the page
            [("Genuine", 17.28), ("Heading", 17.28)],
        ],
        [  # filler body paragraph: pins the page baseline at exactly 8.4
            [("Supporting", 8.4), ("detail", 8.4)],
            [("and", 8.4), ("methodology", 8.4)],
            [("notes", 8.4), ("follow", 8.4)],
            [("here", 8.4), ("below", 8.4)],
        ],
    ])
    monkeypatch.setattr(pytesseract, "image_to_data", lambda *a, **k: data)

    blocks, _ = ocr_mod.ocr_page(object(), 1, dpi=72)

    body_block = next(b for b in blocks if "Throughput" in b["text"])
    heading_block = next(b for b in blocks if "Genuine" in b["text"])
    assert body_block["font"]["size"] == 8.4  # sanity: page baseline is exactly 8.4
    assert body_block["role"] == "body"
    assert heading_block["role"] == "heading"


def test_ocr_long_block_is_never_a_heading_even_if_tall(monkeypatch):
    """Fix 2, OCR path: a block spanning many lines, all measured tall
    enough to clear HEADING_SIZE_RATIO against the page baseline, must
    still be "body" -- the block-length gate (roles.HEADING_MAX_LINES)
    backstops the size score regardless of how the geometry measures.
    """
    from dockit.ingest import ocr as ocr_mod
    import pytesseract

    data = _fake_tesseract_data([
        # 8 baseline lines so the page median is unambiguously 8.4 even
        # against a 5-line tall block (line COUNT, not just presence,
        # would otherwise skew statistics.median toward the tall block)
        [[(f"row{i}a", 8.4), (f"row{i}b", 8.4)] for i in range(8)],
        [[(f"line{i}", 17.28), ("word", 17.28)] for i in range(5)],  # 5 tall lines
    ])
    monkeypatch.setattr(pytesseract, "image_to_data", lambda *a, **k: data)

    blocks, _ = ocr_mod.ocr_page(object(), 1, dpi=72)

    long_block = next(b for b in blocks if "line0" in b["text"])
    assert long_block["font"]["size"] == 17.28  # sanity: size alone would score "heading"
    assert long_block["role"] == "body"


def test_ocr_wrapped_heading_still_classified_as_heading(monkeypatch):
    """Fix 2 must not be too aggressive: a heading that wraps across two
    or three lines (e.g. a long title set narrow) is still within
    HEADING_MAX_LINES and must still read "heading".
    """
    from dockit.ingest import ocr as ocr_mod
    import pytesseract

    data = _fake_tesseract_data([
        # several baseline lines so the page median is unambiguously 8.4,
        # not pulled toward the heading by sheer line-count parity
        [[("This", 8.4), ("is", 8.4), ("baseline", 8.4), ("text", 8.4)],
         [("across", 8.4), ("a", 8.4), ("few", 8.4), ("lines", 8.4)],
         [("of", 8.4), ("ordinary", 8.4), ("body", 8.4), ("content", 8.4)]],
        [
            [("A", 17.28), ("Very", 17.28), ("Long", 17.28)],
            [("Wrapped", 17.28), ("Heading", 17.28), ("Title", 17.28)],
        ],
    ])
    monkeypatch.setattr(pytesseract, "image_to_data", lambda *a, **k: data)

    blocks, _ = ocr_mod.ocr_page(object(), 1, dpi=72)

    heading_block = next(b for b in blocks if "Wrapped" in b["text"])
    assert heading_block["role"] == "heading"


def test_low_confidence_page_is_flagged_and_warned(scanned_pdf, tmp_path, monkeypatch):
    """low_conf_pages / the matching warning never execute in the rest of
    the suite because the fixture always scores > 0.95 confidence. Force a
    sub-LOW_CONFIDENCE score so this path actually runs at least once."""
    from dockit.ingest import ocr as ocr_mod

    real_ocr_page = ocr_mod.ocr_page

    def fake_ocr_page(image, page_no, dpi, lang="eng", psm=3):
        blocks, _ = real_ocr_page(image, page_no, dpi, lang=lang, psm=psm)
        return blocks, 0.5

    monkeypatch.setattr(ocr_mod, "ocr_page", fake_ocr_page)
    manifest = ingest(scanned_pdf, tmp_path / "dp")

    assert 1 in manifest["ocr"]["low_conf_pages"]
    assert any("1" in w and "confidence" in w.lower()
               for w in manifest["warnings"]), manifest["warnings"]
