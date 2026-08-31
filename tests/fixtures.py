"""Deterministic PDF fixtures. Authored, so ground truth is exact."""

import subprocess
from pathlib import Path

from fpdf import FPDF
from pypdf import PdfWriter

GROUND_TRUTH = {
    "text": {
        "heading": "Quarterly Operations Review",
        "body_starts": "This document summarises operational",
        "page2_heading": "Appendix A",
    },
    "table": {
        "header": ["Region", "Q1", "Q2", "Q3"],
        "rows": [["North", "120", "134", "151"],
                 ["South", "98", "101", "97"],
                 ["East", "77", "88", "90"]],
    },
    "invoice": {
        "invoice_no": "INV-2026-0412",
        "invoice_date": "2026-04-12",
        "total": "1250.00",
        "vendor": "Sevima Nusantara",
    },
}

_FIXED_DATE = "D:20260101000000Z"


def _new_pdf() -> FPDF:
    pdf = FPDF(orientation="P", unit="pt", format="A4")
    # NOTE: fpdf2 2.8.8's set_creation_date() raises TypeError on None despite
    # its docstring ("current time if None given") -- it requires a real
    # datetime. FPDF.__init__ already stamps self.creation_date with
    # datetime.now(timezone.utc), which is the same non-deterministic value
    # set_creation_date(None) used to produce, so we simply don't call it.
    # Determinism rests entirely on _strip_variable_metadata below, per design.
    pdf.set_auto_page_break(auto=True, margin=40)
    return pdf


def _finish(pdf: FPDF, path: Path) -> Path:
    path = Path(path)
    pdf.output(str(path))
    _strip_variable_metadata(path)
    return path


def _strip_variable_metadata(path: Path) -> None:
    """Pin producer and dates so repeated generation is byte-identical."""
    writer = PdfWriter(clone_from=str(path))
    writer.add_metadata({"/Producer": "dockit-fixtures",
                         "/CreationDate": _FIXED_DATE,
                         "/ModDate": _FIXED_DATE})
    with open(path, "wb") as handle:
        writer.write(handle)


def make_text_pdf(path) -> Path:
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, GROUND_TRUTH["text"]["heading"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, GROUND_TRUTH["text"]["body_starts"]
                   + " performance for the period under review, covering"
                     " throughput, error rates and staffing across all"
                     " regional units.")
    pdf.add_page()
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, GROUND_TRUTH["text"]["page2_heading"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, "Supporting detail and methodology notes.")
    return _finish(pdf, path)


def make_twocol_pdf(path) -> Path:
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 10)
    left = "Left column sentence number {}. "
    right = "Right column sentence number {}. "
    pdf.set_xy(40, 60)
    pdf.multi_cell(230, 13, "".join(left.format(i) for i in range(1, 9)))
    pdf.set_xy(320, 60)
    pdf.multi_cell(230, 13, "".join(right.format(i) for i in range(1, 9)))
    return _finish(pdf, path)


def make_table_pdf(path) -> Path:
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Regional Totals", new_x="LMARGIN", new_y="NEXT")
    widths = [120, 80, 80, 80]
    rows = [GROUND_TRUTH["table"]["header"]] + GROUND_TRUTH["table"]["rows"]
    for index, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 11)
        for width, cell in zip(widths, row):
            pdf.cell(width, 20, cell, border=1)
        pdf.ln(20)
    return _finish(pdf, path)


def make_image_pdf(path) -> Path:
    from PIL import Image

    png = Path(path).with_suffix(".fixture.png")
    Image.new("RGB", (120, 90), (30, 90, 180)).save(png)
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 12)
    pdf.cell(0, 20, "Figure 1", new_x="LMARGIN", new_y="NEXT")
    pdf.image(str(png), x=40, y=90, w=120)
    return _finish(pdf, path)


def make_invoice_pdf(path) -> Path:
    truth = GROUND_TRUTH["invoice"]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 20)
    pdf.cell(0, 28, "INVOICE", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.cell(0, 18, f"Invoice No: {truth['invoice_no']}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 18, f"Date: {truth['invoice_date']}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 18, f"Vendor: {truth['vendor']}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(10)
    for width, cell in zip([220, 60, 90], ["Description", "Qty", "Amount"]):
        pdf.cell(width, 20, cell, border=1)
    pdf.ln(20)
    for desc, qty, amount in [("Consulting", "5", "1000.00"),
                              ("Support", "1", "250.00")]:
        for width, cell in zip([220, 60, 90], [desc, qty, amount]):
            pdf.cell(width, 20, cell, border=1)
        pdf.ln(20)
    pdf.ln(6)
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, f"Total: {truth['total']}", new_x="LMARGIN", new_y="NEXT")
    return _finish(pdf, path)


def make_scanned(src, dst, dpi: int = 200) -> Path:
    """Rasterize a PDF so the result carries page images and no text layer."""
    src, dst = Path(src), Path(dst)
    prefix = dst.with_suffix("")
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(src), str(prefix)],
                   check=True, capture_output=True)
    pages = sorted(prefix.parent.glob(f"{prefix.name}-*.png"))
    if not pages:
        raise RuntimeError(f"pdftoppm produced no pages for {src}")
    pdf = FPDF(orientation="P", unit="pt", format="A4")
    for page in pages:
        pdf.add_page()
        pdf.image(str(page), x=0, y=0, w=pdf.w, h=pdf.h)
    pdf.output(str(dst))
    _strip_variable_metadata(dst)
    return dst
