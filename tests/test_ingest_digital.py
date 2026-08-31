from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def test_digital_pdf_is_classified_and_unpacked(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert manifest["kind"] == "digital"
    assert manifest["pages"] == 2
    assert manifest["ocr"] is None
    pack = DocPack.open(tmp_path / "dp")
    assert fixtures.GROUND_TRUTH["text"]["heading"] in pack.page_md(1)
    assert fixtures.GROUND_TRUTH["text"]["page2_heading"] in pack.page_md(2)


def test_headings_are_detected_by_relative_font_size(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    headings = [b for b in blocks if b["role"] == "heading"]
    assert [b["text"] for b in headings] == [
        fixtures.GROUND_TRUTH["text"]["heading"]]


def test_manifest_index_matches_the_pages(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    index = manifest["pages_index"]
    assert [p["n"] for p in index] == [1, 2]
    assert all(p["chars"] > 0 and p["est_tokens"] > 0 for p in index)
    assert index[0]["heading"] == fixtures.GROUND_TRUTH["text"]["heading"]
    # est_tokens_full is exactly the sum of the per-page estimates. Note we do
    # NOT assert the manifest is smaller than the document here: this fixture is
    # two short pages (~60 tokens), and a manifest carrying per-page structure
    # for them is legitimately larger. The compression claim is a property of
    # real documents and is proved at 42 pages by
    # test_manifest_stays_far_smaller_than_the_document in tests/test_docpack.py.
    assert manifest["totals"]["est_tokens_full"] == sum(
        p["est_tokens"] for p in index)


def test_two_column_pages_keep_reading_order(twocol_pdf, tmp_path):
    ingest(twocol_pdf, tmp_path / "dp")
    raw = DocPack.open(tmp_path / "dp").page_md(1)
    # multi_cell wraps, so a sentence can straddle a newline. Collapse
    # whitespace before asserting order, or the substrings never match.
    text = " ".join(raw.split())
    assert text.index("Left column sentence number 1") < text.index(
        "Right column sentence number 1")
    # The load-bearing assertion: the LAST sentence of the left column still
    # precedes the FIRST of the right, so the page was genuinely split into
    # columns rather than read line-by-line straight across the gutter.
    assert text.index("Left column sentence number 8") < text.index(
        "Right column sentence number 1")


def test_page_range_limits_the_work(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp", pages="1")
    assert manifest["pages"] == 1


def test_toc_is_built_from_headings(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert [entry["text"] for entry in manifest["toc"]] == [
        fixtures.GROUND_TRUTH["text"]["heading"],
        fixtures.GROUND_TRUTH["text"]["page2_heading"]]


def test_inline_bold_does_not_fragment_a_paragraph(inline_bold_pdf, tmp_path):
    """Bolded words mid-paragraph should not trigger block breaks.

    Regression test: an earlier version split blocks on bold-state changes,
    causing inline bold text to fragment a paragraph into multiple blocks.
    """
    ingest(inline_bold_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    body_blocks = [b for b in blocks if b["role"] == "body"]
    assert len(body_blocks) == 1, f"Expected 1 body block, got {len(body_blocks)}"
    # Verify the block contains both regular and bold text by checking that
    # the entire paragraph is present, including both regular and bold runs.
    block_text = body_blocks[0]["text"]
    assert "regular text" in block_text  # regular text that bookends the paragraph
    assert "bold information" in block_text  # the bold section in the middle
