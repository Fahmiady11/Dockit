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


def test_unavailable_language_is_reported_clearly(
        scanned_pdf, tmp_path, monkeypatch):
    from dockit.ingest import ocr as ocr_mod

    monkeypatch.setattr(ocr_mod, "available_languages", lambda: ["eng"])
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

    def fake_ocr_page(image, page_no, dpi, lang="eng", psm=3, table_bboxes=None):
        blocks, _ = real_ocr_page(image, page_no, dpi, lang=lang, psm=psm,
                                  table_bboxes=table_bboxes)
        return blocks, 0.5

    monkeypatch.setattr(ocr_mod, "ocr_page", fake_ocr_page)
    manifest = ingest(scanned_pdf, tmp_path / "dp")

    assert 1 in manifest["ocr"]["low_conf_pages"]
    assert any("1" in w and "confidence" in w.lower()
               for w in manifest["warnings"]), manifest["warnings"]


# --- table/prose de-duplication, OCR path -----------------------------
#
# Mirrors the textlayer.py fix in tests/test_ingest_tables.py: a table's
# cell text must not leak into an OCR'd page's prose blocks either. Real
# scanned pages (rasterized, no vector content) rarely have this problem
# in practice -- tables.extract_tables' lattice/stream strategies need
# real vector/text content and typically find nothing on an image-only
# page -- so the interaction that actually matters is a page that has both
# a real vector-drawn table (lattice finds it) and gets OCR'd anyway,
# e.g. via --ocr force.


def test_ocr_forced_page_does_not_duplicate_table_content(
    heading_prose_table_pdf, tmp_path
):
    """--ocr force on a normal digital page keeps its real vector table
    lines (lattice still finds the table) while OCR reads the page's
    words from a rendered image -- the exact case where the OCR path and
    a real table detection interact. The table's cell text must not
    survive into any OCR'd block's text.
    """
    manifest = ingest(heading_prose_table_pdf, tmp_path / "dp", ocr="force")
    assert manifest["ocr"] is not None  # OCR really ran
    assert len(manifest["tables"]) == 1
    assert manifest["tables"][0]["strategy"] == "lattice"

    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    assert any(b["role"] == "table" for b in blocks), (
        "expected one role=='table' stub block among the OCR'd blocks")

    truth = fixtures.GROUND_TRUTH["heading_prose_table"]
    all_text = "\n".join(b["text"] for b in blocks)
    for row in [truth["table_header"]] + truth["table_rows"]:
        for cell in row:
            assert cell not in all_text, (
                f"table cell {cell!r} leaked into an OCR'd block: {all_text!r}")


def test_ocr_table_bboxes_are_compared_in_point_space_not_raw_pixels(monkeypatch):
    """table_bboxes come from pdfplumber in 72-dpi PDF points; OCR words
    are rasterized-image pixel coordinates at whatever dpi the page was
    rendered at. ocr_page must scale words to point space (scale = 72 /
    dpi) before comparing against table_bboxes -- a wrong or missing scale
    would silently misplace the exclusion region. This pins that
    conversion at a genuinely non-1:1 dpi (300); every other test in this
    file uses dpi=72 (scale == 1), where a missing scale factor would go
    completely undetected.
    """
    import pytesseract

    from dockit.ingest import ocr as ocr_mod

    dpi = 300
    scale = 72.0 / dpi
    table_bboxes = [{"id": "p0001_t01", "bbox": [40.0, 40.0, 200.0, 80.0]}]

    # TableWord: pixel bbox that scales (72/300) into the table's point
    # bbox [40,200] x [40,80] -- center (76.8, 52.8) -- must be excluded.
    # ProseWord: pixel coordinates chosen so a BUGGY implementation that
    # compared raw pixel coords directly against the point-space bbox
    # would also (wrongly) exclude it (center (120, 70), inside the same
    # bbox) -- but the correctly-scaled center (28.8, 16.8) falls well
    # outside it, so it must survive.
    data = {
        "text": ["TableWord", "ProseWord"],
        "conf": [95, 95],
        "block_num": [0, 1],
        "par_num": [0, 0],
        "line_num": [0, 0],
        "left": [300, 100],
        "top": [200, 60],
        "width": [40, 40],
        "height": [40, 20],
    }
    # Sanity-check the scenario's own arithmetic before trusting the
    # assertions below.
    table_cx = (300 * scale + (300 + 40) * scale) / 2
    table_cy = (200 * scale + (200 + 40) * scale) / 2
    assert 40.0 <= table_cx <= 200.0 and 40.0 <= table_cy <= 80.0
    prose_cx_scaled = (100 * scale + (100 + 40) * scale) / 2
    prose_cy_scaled = (60 * scale + (60 + 20) * scale) / 2
    assert not (40.0 <= prose_cx_scaled <= 200.0 and 40.0 <= prose_cy_scaled <= 80.0)
    prose_cx_unscaled = (100 + (100 + 40)) / 2
    prose_cy_unscaled = (60 + (60 + 20)) / 2
    assert 40.0 <= prose_cx_unscaled <= 200.0 and 40.0 <= prose_cy_unscaled <= 80.0

    monkeypatch.setattr(pytesseract, "image_to_data", lambda *a, **k: data)

    blocks, _ = ocr_mod.ocr_page(object(), 1, dpi=dpi, table_bboxes=table_bboxes)

    all_text = " ".join(b["text"] for b in blocks)
    assert "TableWord" not in all_text, (
        "table word survived exclusion -- scale factor not applied correctly")
    assert "ProseWord" in all_text, (
        "prose word was wrongly excluded -- comparison likely used raw "
        "pixel coordinates against a point-space bbox instead of scaling")
    assert any(b["role"] == "table" for b in blocks)


def test_ocr_block_font_reports_unknown_rather_than_false(scanned_pdf, tmp_path):
    """OCR sees pixels: family, weight, slant and colour are genuinely
    unknown, and must be reported as None. Reporting `bold: False` would
    be a fabricated fact -- a converter cannot tell it apart from a
    measured "this text is not bold"."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(scanned_pdf, tmp_path / "dp", ocr="force", lang="eng")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    text_blocks = [b for b in blocks if b["role"] != "table"]
    assert text_blocks
    for block in text_blocks:
        font = block["font"]
        assert font["name"] == "ocr"
        assert isinstance(font["size"], (int, float))
        assert font["family"] is None
        assert font["bold"] is None
        assert font["italic"] is None
        assert font["color"] is None
