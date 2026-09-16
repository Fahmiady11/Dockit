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


def test_a_rotated_annotation_lands_where_pdfplumber_puts_content(
        rotated_annot_image_pdf, tmp_path):
    """On a /Rotate 90 page an annotation /Rect must be rotated, not just
    flipped against a page height.

    A /Rect is written in UNROTATED user space; every other bbox in a
    docpack -- text, lines, graphics, content images, pages_index
    width/height -- comes from pdfplumber and is in the page's ROTATED
    display space. Flipping against a height alone silently mixes the two,
    which is why the fixture puts a content image on exactly the same
    unrotated rectangle as the annotation: pdfplumber's own reading of that
    content image is free ground truth for the space the answer must land
    in.
    """
    manifest = ingest(rotated_annot_image_pdf, tmp_path / "dp")
    records = json.loads(
        (tmp_path / "dp" / "pages" / "0001.images.json").read_text())
    content = next(r for r in records if r["src"] == "content")
    annot = next(r for r in records if r["src"] == "annot")
    assert annot["bbox"] == content["bbox"]

    # And that shared answer is genuinely in rotated space: the page is
    # reported landscape, and the bbox sits past the unrotated page's
    # 595.28pt width, where a naive height-flip ([40, 90, 96, 142]) never
    # could.
    page = manifest["pages_index"][0]
    assert page["width"] > page["height"]
    assert annot["bbox"][0] > 595.28
    assert annot["bbox"][2] <= page["width"]
    assert annot["bbox"][3] <= page["height"]


def test_content_images_pair_with_their_own_rectangles_by_name(
        crossed_image_names_pdf, tmp_path):
    """Resource-dictionary order and content-stream placement order are not
    the same order, and an equal-count check cannot tell them apart.

    The fixture crosses them deliberately: /I1 is the WIDE image drawn low
    on the page and /I2 the tall one drawn high, so pairing by position
    hands each image the other's rectangle while passing the count check.
    Pairing by XObject name is exact.
    """
    ingest(crossed_image_names_pdf, tmp_path / "dp")
    records = json.loads(
        (tmp_path / "dp" / "pages" / "0001.images.json").read_text())
    assert len(records) == 2
    # Records come out in resource order: i01 is /I1 (the wide, low image),
    # i02 is /I2 (the narrow, high one).
    first, second = records[0], records[1]
    assert round(first["bbox"][2] - first["bbox"][0]) == 100
    assert round(first["bbox"][1]) == 400
    assert round(second["bbox"][2] - second["bbox"][0]) == 56
    assert round(second["bbox"][1]) == 90


def test_an_unplaced_image_resource_is_not_extracted(image_pdf, tmp_path,
                                                     monkeypatch):
    """A resource that is never painted is not visible page content.

    pikepdf walks the resource dictionary while pdfplumber reports actual
    placements.  With no placement match, retaining the resource would make
    a converter invent an image that was not drawn in the source.
    """
    from dockit.ingest import images as images_mod

    monkeypatch.setattr(images_mod, "_content_bboxes", lambda page: {})
    ingest(image_pdf, tmp_path / "dp")
    records = json.loads(
        (tmp_path / "dp" / "pages" / "0001.images.json").read_text())
    assert records == []
    assert list((tmp_path / "dp" / "images").glob("*")) == []


def test_a_tiling_patterns_image_becomes_a_page_image(pattern_image_pdf,
                                                      tmp_path):
    """A logo painted through a pattern is an image, not an invisible box.

    `tes10`'s crest reached the docpack as nothing at all: the page's
    `/XObject` dict is empty and its content stream has no `Do`, so both
    existing image sources saw an imageless page, and the `re f` that
    actually draws it carries a pattern NAME where a colour would be, so
    graphics kept it as a box with no fill. Every converter drew a page
    with no logo because the docpack held no logo to draw.
    """
    ingest(pattern_image_pdf, tmp_path / "dp")
    records = json.loads(
        (tmp_path / "dp" / "pages" / "0001.images.json").read_text())
    assert len(records) == 1
    assert records[0]["src"] == "pattern"
    # The rect's own bbox: a pattern is painted THROUGH the path naming it,
    # so the path is where a reader sees it.
    assert records[0]["bbox"] == [60.0, 17.89, 136.0, 91.89]
    assert (tmp_path / "dp" / "images" / records[0]["name"]).is_file()


def test_a_pattern_image_carries_the_patterns_own_pixels(pattern_image_pdf,
                                                         tmp_path):
    """The bytes come from inside the pattern's resources, not a placeholder.

    The fixture's raster is a flat (0, 150, 60) green, so a wrong source --
    a blank tile, the page rendered, a colour guessed from the fill -- is
    not merely differently shaped, it is a different colour.
    """
    ingest(pattern_image_pdf, tmp_path / "dp")
    records = json.loads(
        (tmp_path / "dp" / "pages" / "0001.images.json").read_text())
    image = Image.open(tmp_path / "dp" / "images" / records[0]["name"])
    assert image.convert("RGB").getpixel((16, 16)) == (0, 150, 60)


def test_a_pattern_backed_rect_is_not_also_kept_as_a_box(pattern_image_pdf,
                                                         tmp_path):
    """It is the image now. Left in `boxes` as well it would offer every
    consumer that reads boxes a phantom frame sitting on top of a picture."""
    ingest(pattern_image_pdf, tmp_path / "dp")
    boxes = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())["boxes"]
    assert not any(round(b["bbox"][0]) == 60 and round(b["bbox"][1]) == 18
                   for b in boxes)


def test_a_shading_pattern_rect_keeps_todays_inert_box(pattern_image_pdf,
                                                       tmp_path):
    """A gradient holds no raster, so there is nothing honest to extract.

    The guard that matters: pattern detection must not reach for a
    PatternType 2, nor raise on one. It keeps exactly the behaviour every
    undecodable fill has today -- a box whose `fill` is None.
    """
    ingest(pattern_image_pdf, tmp_path / "dp")
    boxes = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())["boxes"]
    shading = [b for b in boxes if round(b["bbox"][0]) == 300]
    assert len(shading) == 1
    assert shading[0]["fill"] is None


def test_a_flat_filled_rect_beside_a_pattern_is_untouched(pattern_image_pdf,
                                                          tmp_path):
    """The ordinary case keeps its colour and stays a box."""
    ingest(pattern_image_pdf, tmp_path / "dp")
    boxes = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())["boxes"]
    flat = [b for b in boxes if round(b["bbox"][0]) == 200]
    assert len(flat) == 1
    assert flat[0]["fill"] == "#0000ff"


def test_a_page_with_no_images_still_gets_a_sidecar(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    records = json.loads(
        (tmp_path / "dp" / "pages" / "0001.images.json").read_text())
    assert records == []
