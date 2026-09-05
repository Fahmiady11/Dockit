import json

from PIL import Image

from dockit.ingest import ingest, raster


def test_render_pages_writes_padded_filenames(text_pdf, tmp_path):
    out = raster.render_pages(text_pdf, tmp_path / "r", dpi=100)
    assert [p.name for p in out] == ["0001.png", "0002.png"]
    assert Image.open(out[0]).width > 400


def test_render_honours_a_page_selection(text_pdf, tmp_path):
    out = raster.render_pages(text_pdf, tmp_path / "r", dpi=72, pages=[2])
    assert [p.name for p in out] == ["0002.png"]


def test_render_flag_populates_the_docpack(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp", render=True)
    assert sorted(p.name for p in (tmp_path / "dp" / "render").glob("*.png")) == [
        "0001.png", "0002.png"]


def test_render_is_off_by_default(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    assert list((tmp_path / "dp" / "render").glob("*.png")) == []


def test_embedded_images_are_extracted(image_pdf, tmp_path):
    manifest = ingest(image_pdf, tmp_path / "dp")
    files = sorted(p.name for p in (tmp_path / "dp" / "images").glob("*"))
    assert len(files) == 1
    assert files[0].startswith("p0001_i01")
    assert manifest["pages_index"][0]["images"] == 1


def test_warning_when_image_extraction_fails(image_pdf, tmp_path, monkeypatch):
    """When image conversion fails, a warning should be added to the manifest."""
    import pikepdf

    call_count = [0]

    original_as_pil = pikepdf.PdfImage.as_pil_image

    def failing_as_pil(self):
        call_count[0] += 1
        if call_count[0] == 1:
            # Fail on first image
            raise Exception("Unsupported color space")
        return original_as_pil(self)

    monkeypatch.setattr(pikepdf.PdfImage, "as_pil_image", failing_as_pil)

    manifest = ingest(image_pdf, tmp_path / "dp")

    # Should have a warning about the failed extraction from extract_images()
    warning_found = False
    for warning in manifest.get("warnings", []):
        if "page 1" in warning and "image conversion raised" in warning and "Exception" in warning:
            warning_found = True
            break
    assert warning_found, f"Expected warning not found. Warnings: {manifest.get('warnings', [])}"
    # The image count in the index should be 0 since extraction failed
    assert manifest["pages_index"][0]["images"] == 0


def test_no_warnings_when_images_extract_cleanly(image_pdf, tmp_path):
    """When all images convert successfully, no warnings should be added."""
    manifest = ingest(image_pdf, tmp_path / "dp")

    # Should have no warnings about image extraction
    image_warnings = [w for w in manifest.get("warnings", []) if "image" in w.lower()]
    assert len(image_warnings) == 0, f"Unexpected image warnings: {image_warnings}"
    # The image count should match the extracted count
    assert manifest["pages_index"][0]["images"] == 1


def test_an_annotation_only_image_is_found(annot_image_pdf, tmp_path):
    """pikepdf's page-level get_images() reports zero here; the annotation
    walk is the only way to reach it."""
    manifest = ingest(annot_image_pdf, tmp_path / "dp")
    files = sorted(p.name for p in (tmp_path / "dp" / "images").glob("*"))
    assert len(files) == 1
    assert manifest["pages_index"][0]["images"] == 1


def test_an_annotation_image_records_its_page_rectangle(annot_image_pdf,
                                                        tmp_path):
    ingest(annot_image_pdf, tmp_path / "dp")
    records = json.loads(
        (tmp_path / "dp" / "pages" / "0001.images.json").read_text())
    assert len(records) == 1
    assert records[0]["src"] == "annot"
    x0, top, x1, bottom = records[0]["bbox"]
    # /Rect is [100, 700, 156, 752] bottom-up. Fixtures in this codebase are
    # A4 (see fixtures._new_pdf), so the page is 841.89pt tall, not the
    # 792pt US-Letter page a naive reading of /Rect might assume -- top-down
    # that is top=841.89-752=89.89, bottom=841.89-700=141.89.
    assert round(x0) == 100 and round(x1) == 156
    assert round(top) == 90 and round(bottom) == 142


def test_a_content_image_records_a_bbox_too(image_pdf, tmp_path):
    ingest(image_pdf, tmp_path / "dp")
    records = json.loads(
        (tmp_path / "dp" / "pages" / "0001.images.json").read_text())
    assert len(records) == 1
    assert records[0]["src"] == "content"
    assert records[0]["bbox"] is not None


def test_a_page_with_no_images_still_gets_a_sidecar(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    records = json.loads(
        (tmp_path / "dp" / "pages" / "0001.images.json").read_text())
    assert records == []
