import pdfplumber
from tests import fixtures


def test_text_pdf_has_known_text(text_pdf):
    with pdfplumber.open(text_pdf) as pdf:
        assert len(pdf.pages) == 2
        text = pdf.pages[0].extract_text()
    assert fixtures.GROUND_TRUTH["text"]["heading"] in text


def test_table_pdf_exposes_its_rows(table_pdf):
    with pdfplumber.open(table_pdf) as pdf:
        tables = pdf.pages[0].extract_tables()
    assert tables and tables[0][0] == fixtures.GROUND_TRUTH["table"]["header"]


def test_scanned_pdf_has_no_text_layer(scanned_pdf):
    with pdfplumber.open(scanned_pdf) as pdf:
        assert all(len(page.chars) == 0 for page in pdf.pages)


def test_generation_is_deterministic(tmp_path):
    a = fixtures.make_text_pdf(tmp_path / "a.pdf").read_bytes()
    b = fixtures.make_text_pdf(tmp_path / "b.pdf").read_bytes()
    assert a == b
