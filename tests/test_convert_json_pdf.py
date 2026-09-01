import json as jsonlib
import subprocess

import pytest

from dockit import convert
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures


def test_json_tree_carries_pages_blocks_and_tables(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    out = convert.run(DocPack.open(tmp_path / "dp"), "json", tmp_path / "o.json")
    tree = jsonlib.loads(out.read_text(encoding="utf-8"))
    assert tree["version"] == 1
    assert len(tree["pages"]) == 1
    assert tree["pages"][0]["tables"][0]["rows"][0] == \
        fixtures.GROUND_TRUTH["table"]["header"]
    assert tree["pages"][0]["blocks"][0]["role"] in ("heading", "body")


def test_json_with_a_schema_emits_the_field_shape(invoice_pdf, tmp_path):
    from pathlib import Path

    ingest(invoice_pdf, tmp_path / "dp")
    schema = Path(__file__).resolve().parent.parent / "schemas" / "invoice.json"
    out = convert.run(DocPack.open(tmp_path / "dp"), "json", tmp_path / "o.json",
                      schema=str(schema))
    payload = jsonlib.loads(out.read_text(encoding="utf-8"))
    assert payload["schema"] == "invoice"
    assert payload["resolved"]["invoice_no"]["value"] == \
        fixtures.GROUND_TRUTH["invoice"]["invoice_no"]
    assert "pages" not in payload  # field shape only, not the whole tree


def test_searchable_pdf_makes_a_scan_selectable(scanned_pdf, tmp_path):
    ingest(scanned_pdf, tmp_path / "dp")
    out = convert.run(DocPack.open(tmp_path / "dp"), "pdf-searchable",
                      tmp_path / "o.pdf", source=str(scanned_pdf))
    done = subprocess.run(["pdftotext", str(out), "-"], capture_output=True,
                          text=True, check=True)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in done.stdout


def test_searchable_pdf_keeps_the_page_count(scanned_pdf, tmp_path):
    from pypdf import PdfReader

    ingest(scanned_pdf, tmp_path / "dp")
    out = convert.run(DocPack.open(tmp_path / "dp"), "pdf-searchable",
                      tmp_path / "o.pdf", source=str(scanned_pdf))
    assert len(PdfReader(str(out)).pages) == 2


def test_searchable_pdf_passes_digital_pages_through(text_pdf, tmp_path):
    from pypdf import PdfReader

    ingest(text_pdf, tmp_path / "dp")
    out = convert.run(DocPack.open(tmp_path / "dp"), "pdf-searchable",
                      tmp_path / "o.pdf", source=str(text_pdf))
    text = "".join(page.extract_text() for page in PdfReader(str(out)).pages)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in text


def test_searchable_pdf_requires_the_source(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    with pytest.raises(DockitError) as caught:
        convert.run(DocPack.open(tmp_path / "dp"), "pdf-searchable",
                    tmp_path / "o.pdf")
    assert caught.value.code == "BAD_INPUT"
