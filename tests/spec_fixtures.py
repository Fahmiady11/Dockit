"""Synthetic transcript-shaped PDFs for the `--target spec` tests.

Generated with fpdf2 at test time, never committed, and free of real
student data: every name and value here is invented. The shapes are the
ones the emitter's heuristics look for -- a biodata column of
"Label : value" rows with italic EN labels, a ruled course table whose
name column stacks an ID line over an italic EN line, and a signature
block laid out to `ttd@1`'s fixed offsets.
"""

from pathlib import Path

from fpdf import FPDF

from tests.fixtures import _finish

BLUE = (0, 102, 255)
COURSES = [
    ("MK101", "Pengantar Ilmu", "Introduction to Science", "2", "A"),
    ("MK102", "Bahasa Indonesia", "Indonesian Language", "2", "B+"),
    ("MK103", "Statistika Dasar", "Basic Statistics", "3", "A-"),
    ("MK104", "Etika Profesi", "Professional Ethics", "2", "B"),
]


def _pdf(orientation: str) -> FPDF:
    pdf = FPDF(orientation=orientation, unit="mm", format="A4")
    pdf.set_auto_page_break(False)
    pdf.set_margins(0, 0, 0)
    pdf.c_margin = 1.0
    return pdf


def _text(pdf, x, y, h, text, style="", size=9, colour=(0, 0, 0), w=0, align="L"):
    pdf.set_font("helvetica", style, size)
    pdf.set_text_color(*colour)
    pdf.set_xy(x, y)
    pdf.cell(w or pdf.get_string_width(text) + 2, h, text, align=align)
    pdf.set_text_color(0, 0, 0)


def _body(pdf: FPDF, left: float, top: float) -> float:
    """Title, biodata and the course table; returns the table bottom (mm)."""
    _text(pdf, left, top, 6, "TRANSKRIP AKADEMIK", "B", 12)
    rows = [("Nama", "Name", "Contoh Mahasiswa"), ("Program Studi", "Study Program", "Ilmu Contoh"),
            ("Nomor Induk", "Student Number", "0000000001")]
    y = top + 10
    for label, label_en, value in rows:
        _text(pdf, left, y, 3.6, label)
        _text(pdf, left + 40, y, 3.6, ":", "B")
        _text(pdf, left + 44, y, 3.6, value)
        _text(pdf, left, y + 4.2, 3.2, label_en, "I", 8, BLUE)
        y += 9
    widths = [18, 70, 12, 14]
    table_top = y + 4
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.2)
    x = left
    for w, (head, head_en) in zip(widths, [("KODE", "Code"), ("MATA KULIAH", "Course"),
                                           ("SKS", "Credit"), ("NILAI", "Grade")]):
        _text(pdf, x, table_top + 0.3, 3.6, head, "B", 9, w=w, align="C")
        _text(pdf, x, table_top + 3.8, 3.2, head_en, "I", 8, BLUE, w=w, align="C")
        x += w
    right = left + sum(widths)
    header_bottom = table_top + 7.3
    pdf.line(left, table_top, right, table_top)
    pdf.line(left, header_bottom, right, header_bottom)
    y = header_bottom
    for code, name, name_en, sks, grade in COURSES:
        ym = y + 0.5
        x = left
        _text(pdf, x, ym, 3.6, code, w=widths[0], align="C")
        _text(pdf, x + widths[0], ym, 3.6, name, w=widths[1])
        _text(pdf, x + widths[0], ym + 3.6, 3.6, name_en, "I", 8, BLUE, w=widths[1])
        _text(pdf, x + widths[0] + widths[1], ym, 3.6, sks, w=widths[2], align="C")
        _text(pdf, x + sum(widths[:3]), ym, 3.6, grade, w=widths[3], align="C")
        y += 8.2
    x = left
    for w in [0] + widths:
        x += w
        pdf.line(x, table_top, x, y)
    pdf.line(left, y, right, y)
    return y


def _ttd(pdf: FPDF, x: float, y: float) -> None:
    """A signature block on ttd@1's own offsets (jabatan +11.3, nama +29.9)."""
    _text(pdf, x, y, 4, "Kota Contoh, 1 Januari 2026", size=10)
    _text(pdf, x, y + 11.3, 4.1, "Ketua Program Studi", size=10)
    _text(pdf, x, y + 15.4, 3.7, "Head of Study Program", "I", 9, BLUE)
    _text(pdf, x, y + 41.2, 4.1, "Dr. Contoh Pejabat", "B", 10)
    _text(pdf, x, y + 45.3, 4.1, "NIK. 0000000000", size=10)


def make_mini_transkrip_pdf(path, orientation: str = "P") -> Path:
    pdf = _pdf(orientation)
    pdf.add_page()
    bottom = _body(pdf, 12, 15)
    _ttd(pdf, 120 if orientation == "P" else 200, bottom + 8)
    return _finish(pdf, path)


def make_text_only_pdf(path) -> Path:
    """Two pages of prose, no table anywhere."""
    pdf = _pdf("P")
    for page in (1, 2):
        pdf.add_page()
        _text(pdf, 20, 20, 6, f"Surat Keterangan {page}", "B", 12)
        for line in range(5):
            _text(pdf, 20, 32 + line * 5, 4.5, f"Baris isi nomor {line + 1} halaman {page}.", size=10)
    return _finish(pdf, path)
