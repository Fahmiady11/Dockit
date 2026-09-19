import re
import pytest
from docx import Document

from dockit import convert
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures


@pytest.fixture
def table_pack(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    return DocPack.open(tmp_path / "dp")


def test_docx_opens_and_keeps_headings(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    out = convert.to_docx(DocPack.open(tmp_path / "dp"), tmp_path / "o.docx")
    document = Document(str(out))
    headings = [p.text for p in document.paragraphs
                if p.style.name.startswith("Heading")]
    assert fixtures.GROUND_TRUTH["text"]["heading"] in headings


def test_docx_tables_are_real_word_tables(table_pack, tmp_path):
    out = convert.to_docx(table_pack, tmp_path / "o.docx")
    document = Document(str(out))
    assert len(document.tables) == 1
    header = [cell.text for cell in document.tables[0].rows[0].cells]
    assert header == fixtures.GROUND_TRUTH["table"]["header"]


def test_html_is_semantic_and_self_contained(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    out = convert.to_html(DocPack.open(tmp_path / "dp"), tmp_path / "o.html")
    markup = out.read_text(encoding="utf-8")
    assert markup.startswith("<!doctype html>")
    # The heading's line is placed at its measured position inside the
    # <h2> (see html._placed_lines); the element is still an <h2>.
    assert re.search(r"<h2>(<span[^>]*>)?"
                     + re.escape(fixtures.GROUND_TRUTH["text"]["heading"])
                     + r"(</span>)?</h2>", markup)
    assert "<style>" in markup and 'src="http' not in markup


def test_html_escapes_document_content(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "bbox": [0, 0, 1, 1],
                             "role": "body", "text": "<script>alert(1)</script>",
                             "font": {"name": "x", "size": 10.0}, "order": 0}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None}], tables=[]))
    markup = convert.to_html(pack, tmp_path / "o.html").read_text()
    assert "<script>alert(1)</script>" not in markup
    assert "&lt;script&gt;" in markup


def test_html_embeds_images_as_data_uris(image_pdf, tmp_path):
    ingest(image_pdf, tmp_path / "dp")
    out = convert.to_html(DocPack.open(tmp_path / "dp"), tmp_path / "o.html",
                          embed_images=True)
    assert "data:image/png;base64," in out.read_text(encoding="utf-8")


def test_html_uses_the_manifest_header_for_a_continuation_table(
    continued_table_pdf, tmp_path
):
    """rows[0] of a continuation table's CSV is a data row; rendering it as
    <th> contradicts the header the manifest records."""
    ingest(continued_table_pdf, tmp_path / "dp")
    out = convert.to_html(DocPack.open(tmp_path / "dp"), tmp_path / "o.html")
    markup = out.read_text(encoding="utf-8")
    truth = fixtures.GROUND_TRUTH["continued_table"]

    # Two tables, both headed by the real column names. Cells carry the
    # borders the page draws as inline style, so match on tag and text.
    def cells(tag, values):
        # A cell drawn from its line records wraps its text in spans.
        return "".join(f"<{tag}[^>]*>(<span[^>]*>)*{re.escape(c)}"
                       f"(</span>)*</{tag}>" for c in values)

    assert markup.count("<table>") == 2
    assert len(re.findall(cells("th", truth["header"]), markup)) == 2
    # The continuation's would-be-header row stays a data row, and stays.
    first = truth["page2_rows"][0]
    assert not re.search(cells("th", first), markup)
    # `<tr>` now carries the row's measured height as inline style.
    assert re.search("<tr[^>]*>" + cells("td", first) + "</tr>", markup)


def test_html_omits_table_stub_placeholder_text(table_pack, tmp_path):
    """A "table"-role stub block (see ingest/roles.py:make_table_stub_block)
    is ingest-internal reference text, not renderable content -- it must
    not leak into the HTML as a stray <p> next to the real <table> that's
    already rendered from the manifest/CSV data."""
    out = convert.to_html(table_pack, tmp_path / "o.html")
    markup = out.read_text(encoding="utf-8")
    assert "-- see tables/" not in markup
    assert "<p>[table" not in markup
    # The real table content still renders correctly.
    assert "<table>" in markup
    assert fixtures.GROUND_TRUTH["table"]["header"][0] in markup


def test_docx_omits_table_stub_placeholder_text(table_pack, tmp_path):
    out = convert.to_docx(table_pack, tmp_path / "o.docx")
    document = Document(str(out))
    paragraphs = [p.text for p in document.paragraphs]
    assert not any("-- see tables/" in text for text in paragraphs)
    assert not any("p0001_t01" in text for text in paragraphs)
    # The real table still renders as a Word table.
    assert len(document.tables) == 1
    header = [cell.text for cell in document.tables[0].rows[0].cells]
    assert header == fixtures.GROUND_TRUTH["table"]["header"]


def test_unknown_target_is_rejected(table_pack, tmp_path):
    with pytest.raises(DockitError) as caught:
        convert.run(table_pack, "papyrus", tmp_path / "o.pap")
    assert caught.value.code == "BAD_INPUT"


