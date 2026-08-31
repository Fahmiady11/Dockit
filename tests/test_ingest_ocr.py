import pytest

from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures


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
