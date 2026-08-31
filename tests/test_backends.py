from dockit import backends


def test_probe_reports_every_known_backend():
    probed = backends.probe()
    for name in ("pypdf", "pdfplumber", "pikepdf", "PIL", "pytesseract",
                 "docx", "fpdf", "dateutil", "tesseract", "pdftoppm", "php"):
        assert name in probed
        assert set(probed[name]) == {"present", "version", "provides", "install"}
        assert isinstance(probed[name]["present"], bool)


def test_probe_never_reports_agpl_backends():
    probed = backends.probe()
    assert "fitz" not in probed and "pymupdf" not in probed
    assert "gs" not in probed and "ghostscript" not in probed
