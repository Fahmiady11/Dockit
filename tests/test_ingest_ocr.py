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


def test_large_figure_caption_survives_ocr(large_figure_pdf, tmp_path):
    """A large figure (>50% page coverage) with a short caption classifies
    as "scanned" (see detect.py). OCR must not discard the caption's
    genuine, already-extractable text layer just because the page as a
    whole gets OCRed."""
    manifest = ingest(large_figure_pdf, tmp_path / "dp")
    assert manifest["kind"] == "scanned"
    assert manifest["ocr"] is not None  # tesseract did run over the page

    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    caption = fixtures.GROUND_TRUTH["large_figure"]["caption"]
    text_layer_blocks = [b for b in blocks if b["font"]["name"] != "ocr"]
    assert any(caption in b["text"] for b in text_layer_blocks), (
        "the pre-existing caption text layer should survive verbatim, not "
        "be replaced by OCR's guess at the same region")
