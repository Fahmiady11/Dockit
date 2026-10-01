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


# -- Fix round 1 (code review) fixtures -------------------------------------
#
# The shapes below are additional to the two above, added for findings from
# the first `--target spec` tabel_mk review round. They follow the same
# rules: fpdf2 at test time, never committed, no real data.

TWO_BLOCK_WIDTHS = [14, 52, 10, 12]
TWO_BLOCK_HEADS = [("KODE", "Code"), ("MATA KULIAH", "Course"),
                   ("SKS", "Credit"), ("NILAI", "Grade")]


def _mk_courses(n: int) -> list[tuple[str, str, str, str, str]]:
    """`n` invented courses, cycling a handful of made-up names/grades."""
    names = [("Pengantar Ilmu", "Introduction to Science"),
             ("Bahasa Indonesia", "Indonesian Language"),
             ("Statistika Dasar", "Basic Statistics"),
             ("Etika Profesi", "Professional Ethics"),
             ("Metodologi Penelitian", "Research Methodology")]
    grades = ["A", "B+", "A-", "B", "B-"]
    return [(f"MK{100 + i}", *names[i % len(names)], "2", grades[i % len(grades)])
            for i in range(n)]


def _ruled_course_table(pdf, left, top, heads, courses, widths, *, blocks=1,
                        en_line=True, row_lines=False) -> float:
    """A ruled course table, 1+ side-by-side blocks (a `duplicate_header`
    shape when `blocks > 1` and every block's `heads` match). Each course
    is one row with a name split over two lines -- italic EN under ID
    when `en_line`, plain-over-plain (no EN at all) otherwise. A
    horizontal rule is drawn under every course when `row_lines` (a
    *ruled*-rows table, not tabel_mk's own `unruled_rows` shape).
    Returns the table's own bottom (mm)."""
    block_w = sum(widths)
    right = left + blocks * block_w
    for b in range(blocks):
        x = left + b * block_w
        block_heads = heads[b] if isinstance(heads[0], list) else heads
        for w, (head, head_en) in zip(widths, block_heads):
            _text(pdf, x, top + 0.3, 3.6, head, "B", 9, w=w, align="C")
            if head_en:
                _text(pdf, x, top + 3.8, 3.2, head_en, "I", 8, BLUE, w=w, align="C")
            x += w
    header_bottom = top + 7.3
    pdf.line(left, top, right, top)
    pdf.line(left, header_bottom, right, header_bottom)
    per = (len(courses) + blocks - 1) // blocks
    bottoms = []
    for b in range(blocks):
        chunk = courses[b * per:(b + 1) * per]
        y = header_bottom
        x0 = left + b * block_w
        for code, name, name_en, sks, grade in chunk:
            ym = y + 0.5
            _text(pdf, x0, ym, 3.6, code, w=widths[0], align="C")
            _text(pdf, x0 + widths[0], ym, 3.6, name, w=widths[1])
            if en_line:
                _text(pdf, x0 + widths[0], ym + 3.6, 3.6, name_en, "I", 8, BLUE, w=widths[1])
            else:
                _text(pdf, x0 + widths[0], ym + 3.6, 3.6, "Lanjutan nama", w=widths[1])
            _text(pdf, x0 + widths[0] + widths[1], ym, 3.6, sks, w=widths[2], align="C")
            _text(pdf, x0 + sum(widths[:3]), ym, 3.6, grade, w=widths[3], align="C")
            y += 8.2
            if row_lines:
                pdf.line(x0, y, x0 + block_w, y)
        bottoms.append(y)
    bottom = max(bottoms)
    x = left
    for w in [0] + widths * blocks:
        x += w
        pdf.line(x, top, x, bottom)
    pdf.line(left, bottom, right, bottom)
    return bottom


def make_two_block_two_page_transkrip_pdf(path) -> Path:
    """Finding 3: a `duplicate_header` table (2 blocks) that continues
    onto a second page -- locks blok[].x, per-block column widths,
    batas_y.pertama (source body bottom + 1mm) and y_lanjutan."""
    pdf = _pdf("P")
    courses = _mk_courses(56 + 20)
    pdf.add_page()
    _ruled_course_table(pdf, 12, 40, TWO_BLOCK_HEADS, courses[:56], TWO_BLOCK_WIDTHS, blocks=2)
    pdf.add_page()
    _ruled_course_table(pdf, 12, 25, TWO_BLOCK_HEADS, courses[56:], TWO_BLOCK_WIDTHS, blocks=2)
    return _finish(pdf, path)


def make_three_page_transkrip_pdf(path) -> Path:
    """Finding 3: a single-block table spanning 3 pages -- locks
    batas_y.lanjutan against the *second* page's own body bottom, not
    the first's. Row counts (28/30/5) are chosen to fit each page's own
    A4 height at the 8.2mm row pitch, same as the 2-page fixture above."""
    pdf = _pdf("P")
    courses = _mk_courses(28 + 30 + 5)
    pdf.add_page()
    _ruled_course_table(pdf, 12, 40, TWO_BLOCK_HEADS, courses[:28], TWO_BLOCK_WIDTHS)
    pdf.add_page()
    _ruled_course_table(pdf, 12, 25, TWO_BLOCK_HEADS, courses[28:58], TWO_BLOCK_WIDTHS)
    pdf.add_page()
    _ruled_course_table(pdf, 12, 25, TWO_BLOCK_HEADS, courses[58:], TWO_BLOCK_WIDTHS)
    return _finish(pdf, path)


def make_duplicate_header_mismatch_pdf(path) -> Path:
    """Finding 3: repeated header text (`duplicate_header` fires because
    KODE/MATA KULIAH/SKS each appear twice) but the two halves' own
    NILAI/GRADE heading differs -- one block, with a warning, not two."""
    pdf = _pdf("P")
    pdf.add_page()
    courses = _mk_courses(20)
    right_heads = [("KODE", "Code"), ("MATA KULIAH", "Course"),
                   ("SKS", "Credit"), ("GRADE", "Grade")]
    _ruled_course_table(pdf, 12, 40, [TWO_BLOCK_HEADS, right_heads], courses,
                        TWO_BLOCK_WIDTHS, blocks=2)
    return _finish(pdf, path)


def make_wrapped_name_no_en_pdf(path) -> Path:
    """Finding 2: a course table whose name column wraps to two lines
    with no italic EN line at all -- the KHS 'no EN' shape."""
    pdf = _pdf("P")
    pdf.add_page()
    courses = _mk_courses(6)
    _ruled_course_table(pdf, 12, 40, TWO_BLOCK_HEADS, courses, TWO_BLOCK_WIDTHS,
                        en_line=False)
    return _finish(pdf, path)


def make_wide_table_pdf(path, ncols: int = 13) -> Path:
    """Finding 1: more than 12 columns -- the validator's MAKS_KOLOM=12
    rejects the whole recipe, so tabel_mk must refuse to emit one
    instead of handing back a recipe the engine will reject outright."""
    pdf = _pdf("P")
    pdf.add_page()
    left, top, w = 12, 20, 10
    right = left + ncols * w
    row_h = 5.0
    header_bottom = top + row_h
    bottom = header_bottom + row_h
    x = left
    for i in range(ncols):
        _text(pdf, x, top + 0.7, row_h - 1.4, f"H{i}", "B", 8, w=w, align="C")
        _text(pdf, x, header_bottom + 0.7, row_h - 1.4, str(i), w=w, align="C")
        x += w
    pdf.line(left, top, right, top)
    pdf.line(left, header_bottom, right, header_bottom)
    pdf.line(left, bottom, right, bottom)
    x = left
    for w_col in [0] + [w] * ncols:
        x += w_col
        pdf.line(x, top, x, bottom)
    return _finish(pdf, path)


def make_ruled_rows_transkrip_pdf(path) -> Path:
    """Finding 3: a course table with an actual rule under every row --
    NOT tabel_mk's `unruled_rows` shape, so `garis_baris` cannot be
    emitted false without saying so."""
    pdf = _pdf("P")
    pdf.add_page()
    courses = _mk_courses(4)
    _ruled_course_table(pdf, 12, 40, TWO_BLOCK_HEADS, courses, TWO_BLOCK_WIDTHS,
                        row_lines=True)
    return _finish(pdf, path)


def _title_and_biodata(pdf: FPDF, left: float, top: float) -> float:
    """The mini transcript's title and biodata rows; returns the y under them (mm)."""
    _text(pdf, left, top, 6, "TRANSKRIP AKADEMIK", "B", 12)
    y = top + 10
    for label, label_en, value in [("Nama", "Name", "Contoh Mahasiswa"),
                                   ("Program Studi", "Study Program", "Ilmu Contoh"),
                                   ("Nomor Induk", "Student Number", "0000000001")]:
        _text(pdf, left, y, 3.6, label)
        _text(pdf, left + 40, y, 3.6, ":", "B")
        _text(pdf, left + 44, y, 3.6, value)
        _text(pdf, left, y + 4.2, 3.2, label_en, "I", 8, BLUE)
        y += 9
    return y


def make_multi_page_transkrip_pdf(path, *, ttd_on_own_page: bool = False,
                                  continuation_pages: int = 2, cover: bool = False,
                                  strays: bool = False) -> Path:
    """Task 7: a transcript whose course table runs over several pages.

    Page 1 has the title and biodata above the table; each continuation
    page (`continuation_pages`, 1 or 2) repeats a running header line
    with a page number on the same line (different on each) above the
    continued table -- on page 2 the IR gives the header run a `w`
    reaching the number's x (room, not ink), the shape `ink_w` exists
    for. The signature block sits under the table on the last table
    page -- or, with `ttd_on_own_page`, alone on the page after it.

    `cover` puts a title-only page before everything; `strays` adds, on
    the table's first page, a note beside the table (inside its band)
    and a footnote under it (a non-final table page)."""
    pdf = _pdf("P")
    if cover:
        pdf.add_page()
        _text(pdf, 60, 120, 8, "HALAMAN SAMPUL CONTOH", "B", 14)
    chunks = [26] + [30] * (continuation_pages - 1) + [6]
    courses = _mk_courses(sum(chunks))
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _ruled_course_table(pdf, 12, y + 4, TWO_BLOCK_HEADS, courses[:26], TWO_BLOCK_WIDTHS)
    if strays:
        _text(pdf, 150, 150, 3.6, "Catatan samping")
        _text(pdf, 12, 283, 3.6, "Catatan kaki halaman pertama")
    bottom, used = 0.0, 26
    for offset, count in enumerate(chunks[1:]):
        page = offset + 2
        pdf.add_page()
        _text(pdf, 12, 12, 3.6, "Transkrip Akademik - lanjutan")
        _text(pdf, 170, 12, 3.6, f"Halaman {page}")
        bottom = _ruled_course_table(pdf, 12, 25, TWO_BLOCK_HEADS, courses[used:used + count],
                                     TWO_BLOCK_WIDTHS)
        used += count
    if ttd_on_own_page:
        pdf.add_page()
        _ttd(pdf, 120, 30)
    else:
        _ttd(pdf, 120, bottom + 8)
    return _finish(pdf, path)


def make_closing_extras_pdf(path) -> Path:
    """Task 7 review: one page, the course table ending in a merged footer
    row that holds a thesis title (label ':' over EN, title over EN), then
    a small unrecognised 2x2 table, then the signature block."""
    pdf = _pdf("P")
    pdf.add_page()
    left, widths = 12, TWO_BLOCK_WIDTHS
    right = left + sum(widths)
    y = _title_and_biodata(pdf, left, 15)
    bottom = _ruled_course_table(pdf, left, y + 4, TWO_BLOCK_HEADS, _mk_courses(4), widths)
    foot = bottom + 14
    pdf.line(left, bottom, left, foot)
    pdf.line(right, bottom, right, foot)
    pdf.line(left, foot, right, foot)
    # label over two lines, title set between their baselines (as the
    # source transcripts do): ingest keeps them as separate line records
    _text(pdf, left + 1, bottom + 1, 3.6, "Judul")
    _text(pdf, left + 1, bottom + 5, 3.6, "Tugas Akhir :")
    _text(pdf, left + 1, bottom + 9, 3.2, "Thesis", "I", 8, BLUE)
    _text(pdf, left + 45, bottom + 3, 3.6, "Analisis Contoh Data")
    _text(pdf, left + 45, bottom + 7.5, 3.2, "Analysis of Sample Data", "I", 8, BLUE)
    top = foot + 6
    for r, (label, value) in enumerate([("Catatan", "Isi satu"), ("Nomor", "Isi dua")]):
        _text(pdf, left + 1, top + r * 6 + 1, 3.6, label)
        _text(pdf, left + 31, top + r * 6 + 1, 3.6, value)
    for r in range(3):
        pdf.line(left, top + r * 6, left + 60, top + r * 6)
    for x in (left, left + 30, left + 60):
        pdf.line(x, top, x, top + 12)
    _ttd(pdf, 120, top + 18)
    return _finish(pdf, path)


def make_header_with_brace_pdf(path) -> Path:
    """Finding 4: a header cell containing '{' -- units.literal must
    warn about the substitution, not silently rewrite it."""
    pdf = _pdf("P")
    pdf.add_page()
    courses = _mk_courses(4)
    heads = [("KO{DE", "Code"), ("MATA KULIAH", "Course"),
             ("SKS", "Credit"), ("NILAI", "Grade")]
    _ruled_course_table(pdf, 12, 40, heads, courses, TWO_BLOCK_WIDTHS)
    return _finish(pdf, path)


# -- Final review fix wave fixtures -------------------------------------------

def make_table_then_dense_pages_pdf(path, *, dense_pages: int = 2, lines: int = 40) -> Path:
    """Final review C2: the mini transcript (table + signature on page 1),
    then `dense_pages` pages of prose, `lines` lines 5mm apart from 20mm
    down -- more than one fresh page's worth once stacked into penutup."""
    pdf = _pdf("P")
    pdf.add_page()
    bottom = _body(pdf, 12, 15)
    _ttd(pdf, 120, bottom + 8)
    for page in range(2, dense_pages + 2):
        pdf.add_page()
        for line in range(lines):
            _text(pdf, 20, 20 + line * 5, 4.5, f"Baris isi nomor {line + 1} halaman {page}.",
                  size=10)
    return _finish(pdf, path)


def make_small_paper_pdf(path) -> Path:
    """Final review M5: a 40x40mm page, under recipe v1's 50mm minimum."""
    pdf = FPDF(orientation="P", unit="mm", format=(40, 40))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    _text(pdf, 5, 5, 4, "Kecil")
    return _finish(pdf, path)


# -- F4b fixtures: unruled course tables, legends, blank/copy pages ----------
#
# Synthetic like everything above (fpdf2 at test time, never committed):
# students are "MHS-0001", courses "Mata Kuliah 01", codes "MK101".

UNRULED_COLS = [(12, 8, "No", "", "C"), (20, 20, "Kode", "", "L"),
                (40, 70, "Mata Kuliah", "", "L"), (110, 10, "SKS", "", "C"),
                (120, 14, "Nilai", "Huruf", "C"), (134, 14, "Nilai", "Angka", "C"),
                (148, 14, "Mutu", "", "C")]
GRADES = [("A", "4.00"), ("B+", "3.50"), ("A-", "3.75"), ("B", "3.00"), ("C", "2.00")]
FOOTER_TEXT = "Dicetak dari sistem akademik contoh"


def _unruled_course(n: int) -> list[str]:
    grade, point = GRADES[n % len(GRADES)]
    return [str(n + 1), f"MK{101 + n}", f"Mata Kuliah {n + 1:02d}", "3", grade, point,
            f"{3 * float(point):.2f}"]


def _unruled_table(pdf, top: float, first: int, count: int, *, cols=UNRULED_COLS,
                   pitch: float = 4.4, styles=None) -> float:
    """An unruled course table: a two-line header ("Nilai" over "Huruf" /
    "Angka"), then `count` one-line rows from course `first`, no rule
    anywhere. Returns the y under the last row (mm)."""
    for x, w, head, sub, _ in cols:
        _text(pdf, x, top, 4, head, "B", 9, w=w, align="C")
        if sub:
            _text(pdf, x, top + 4, 4, sub, "B", 9, w=w, align="C")
    y = top + 9
    for n in range(first, first + count):
        for c, ((x, w, _, _, align), value) in enumerate(zip(cols, _unruled_course(n))):
            _text(pdf, x, y, 4, value, (styles or {}).get(c, ""), 9, w=w, align=align)
        y += pitch
    return y


def _footer(pdf, page_h: float = 297.0) -> None:
    _text(pdf, 12, page_h - 10, 3, FOOTER_TEXT, "", 7)


def _grid(pdf, x: float, y: float, widths: list[float], rows: list[list[str]],
          row_h: float = 4.6, bold_first: bool = True) -> float:
    """A fully ruled small table (a lattice to ingest); returns its bottom."""
    for r, values in enumerate(rows):
        cx = x
        for w, value in zip(widths, values):
            if value:
                _text(pdf, cx, y + r * row_h + 0.5, row_h - 1, value,
                      "B" if (bold_first and r == 0) else "", 8, w=w, align="C")
            cx += w
    bottom = y + len(rows) * row_h
    for r in range(len(rows) + 1):
        pdf.line(x, y + r * row_h, x + sum(widths), y + r * row_h)
    cx = x
    for w in [0] + widths:
        cx += w
        pdf.line(cx, y, cx, bottom)
    return bottom


def _rekap(pdf, x: float, y: float) -> float:
    for label, value in (("Jumlah SKS", "138"), ("Jumlah Mutu", "450.00"), ("IPK", "3.26")):
        _text(pdf, x, y, 4, label, "B", 9)
        _text(pdf, x + 40, y, 4, ":", "B", 9)
        _text(pdf, x + 44, y, 4, value, "B", 9)
        y += 5
    return y


def _scale_legend(pdf, x: float, y: float) -> float:
    """Shape A's legend: one heading over two ruled halves with the same
    header, the right one ending in empty cells."""
    _text(pdf, x, y, 4, "I. SISTEM PENILAIAN", "B", 9)
    left = [["Huruf", "Angka"], ["A", "4.00"], ["A-", "3.75"], ["B+", "3.50"], ["B", "3.00"]]
    right = [["Huruf", "Angka"], ["B-", "2.75"], ["C", "2.00"], ["D", "1.00"], ["", ""]]
    bottom = _grid(pdf, x, y + 5, [16, 16], left)
    _grid(pdf, x + 36, y + 5, [16, 16], right)
    return bottom


def make_unruled_two_page_transkrip_pdf(path) -> Path:
    """F4b fixture 1 (shape A): an unruled single-block course table over
    two pages -- header repeated on page 2, three rows left there -- then
    a summary, a ruled grade-scale legend and, beside the legend, a
    signature block; a running footer on both pages."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _unruled_table(pdf, y + 4, 0, 42)
    _footer(pdf)
    pdf.add_page()
    _text(pdf, 12, 15, 6, "TRANSKRIP AKADEMIK", "B", 12)
    bottom = _unruled_table(pdf, 25, 42, 3)
    y = _rekap(pdf, 12, bottom + 4)
    _scale_legend(pdf, 12, y + 4)
    _ttd(pdf, 110, y + 4)
    _footer(pdf)
    return _finish(pdf, path)


TWO_BLOCK_UNRULED = [(0, 7, "No", "C"), (7, 15, "Kode", "L"), (22, 52, "Mata Kuliah", "L"),
                     (74, 8, "SKS", "C"), (82, 10, "Nilai", "C")]


def _block_rows(n0: int, count: int, *, wrap_every: int) -> list[tuple[list[str], str | None, float]]:
    """(cells, second name line or None, font size) per course."""
    rows = []
    for n in range(n0, n0 + count):
        grade = GRADES[n % len(GRADES)][0]
        second = "Lanjutan Nama" if wrap_every and n % wrap_every == 0 else None
        rows.append(([str(n + 1), f"MK{101 + n}", f"Mata Kuliah {n + 1:02d}", "2", grade],
                     second, (9, 10, 11)[n % 3]))
    return rows


def make_unruled_column_face_pdf(path) -> Path:
    """F5d items 5-6 (unruled path): one page, an unruled 20-course table whose
    "Huruf" grades are italic."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _unruled_table(pdf, y + 4, 0, 20, styles={4: "I"})
    return _finish(pdf, path)


def make_unruled_two_block_pdf(path) -> Path:
    """F4b fixture 2 (shape B): two unruled blocks side by side under one
    header line; the left block's rows 4.2mm apart, the right's 5.0mm,
    some names wrapped onto a second line, sizes 9/10/11 by row; then a
    summary and a signature."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    top = y + 4
    bottoms = []
    for left, pitch, n0, wrap in ((10, 4.2, 0, 7), (108, 5.0, 24, 5)):
        for dx, w, head, _ in TWO_BLOCK_UNRULED:
            _text(pdf, left + dx, top, 4, head, "B", 9, w=w, align="C")
        yy = top + 6
        for cells, second, size in _block_rows(n0, 24, wrap_every=wrap):
            for (dx, w, _, align), value in zip(TWO_BLOCK_UNRULED, cells):
                _text(pdf, left + dx, yy, 4, value, "", size, w=w, align=align)
            if second:
                yy += 3.8
                _text(pdf, left + 22, yy, 4, second, "", size, w=52)
            yy += pitch
        bottoms.append(yy)
    y = _rekap(pdf, 12, max(bottoms) + 3)
    _ttd(pdf, 120, y + 2)
    return _finish(pdf, path)


def make_ruled_legend_with_unruled_table_pdf(path) -> Path:
    """F4b fixture 3: a small ruled legend (Huruf | Angka | Keterangan, five
    rows) above an unruled course table: the legend is the only ruled
    table, and it must never become tabel_mk."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    y = _grid(pdf, 120, 15, [14, 14, 30], [["Huruf", "Angka", "Keterangan"],
                                          ["A", "4.00", "Sangat Baik"], ["B", "3.00", "Baik"],
                                          ["C", "2.00", "Cukup"], ["D", "1.00", "Kurang"],
                                          ["E", "0.00", "Gagal"]])
    _unruled_table(pdf, max(y, 60) + 6, 0, 20)
    return _finish(pdf, path)


def _english_title_and_biodata(pdf: FPDF, left: float, top: float) -> float:
    """`_title_and_biodata` laid out the same, in English (a translated copy)."""
    _text(pdf, left, top, 6, "ACADEMIC TRANSCRIPT", "B", 12)
    y = top + 10
    for label, value in (("Name", "Contoh Mahasiswa"), ("Study Program", "Example Science"),
                         ("Student Number", "0000000001")):
        _text(pdf, left, y, 3.6, label)
        _text(pdf, left + 40, y, 3.6, ":", "B")
        _text(pdf, left + 44, y, 3.6, value)
        _text(pdf, left, y + 4.2, 3.2, "-", "I", 8, BLUE)
        y += 9
    return y


def make_blank_and_copy_pages_pdf(path) -> Path:
    """F4b fixture 4 (shape B, pages 2-4): a one-page transcript closed by
    a summary and a signature; page 2 blank; page 3 the same transcript
    laid out the same way in English; page 4 blank but for one dot."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _unruled_table(pdf, y + 4, 0, 30)
    _ttd(pdf, 120, _rekap(pdf, 12, bottom + 4) + 2)
    pdf.add_page()
    pdf.add_page()
    y = _english_title_and_biodata(pdf, 12, 15)
    cols = [(x, w, {"Kode": "Code", "Mata Kuliah": "Course", "Nilai": "Grade", "Mutu": "Total"}
             .get(head, head), {"Huruf": "Letter", "Angka": "Point"}.get(sub, sub), align)
            for x, w, head, sub, align in UNRULED_COLS]
    bottom = _unruled_table(pdf, y + 4, 0, 30, cols=cols)
    _ttd(pdf, 120, _rekap(pdf, 12, bottom + 4) + 2)
    pdf.add_page()
    _text(pdf, 100, 150, 4, ".")
    return _finish(pdf, path)


def make_dense_text_page_pdf(path, *, lines: int = 70, columns: int = 3) -> Path:
    """F4b fixture 5: one page of `lines` x `columns` short separate texts
    (over 200 teks) and no table at all."""
    pdf = _pdf("P")
    pdf.add_page()
    for line in range(lines):
        for column in range(columns):
            _text(pdf, 12 + column * 65, 10 + line * 3.9, 3.4, f"Isi {line + 1}.{column + 1}", size=8)
    return _finish(pdf, path)


def make_legends_pdf(path) -> Path:
    """F4b fixture 6: the mini transcript's ruled course table, then under
    it one heading over a grade-scale legend in two halves of one ruled
    grid (the same header repeated; the right half ends in empty cells),
    a graduation-predicate legend beside it, and a legend whose header
    names no source (Kategori | Catatan)."""
    pdf = _pdf("P")
    pdf.add_page()
    bottom = _body(pdf, 12, 15)
    top = bottom + 8
    _text(pdf, 12, top, 4, "I. SISTEM PENILAIAN", "B", 9)
    _grid(pdf, 12, top + 5, [12, 12, 20, 12, 12, 20],
          [["Huruf", "Angka", "Rentang", "Huruf", "Angka", "Rentang"],
           ["A", "4.00", "85 - 100", "D", "1.00", "40 - 54"],
           ["B", "3.00", "70 - 84", "E", "0.00", "0 - 39"],
           ["C", "2.00", "55 - 69", "", "", ""]])
    _grid(pdf, 110, top + 5, [22, 34], [["IPK", "Predikat"], ["3.51 - 4.00", "Dengan Pujian"],
                                        ["3.01 - 3.50", "Sangat Memuaskan"],
                                        ["2.76 - 3.00", "Memuaskan"]])
    _grid(pdf, 12, top + 30, [30, 40], [["Kategori", "Catatan"], ["K1", "Isi satu"],
                                        ["K2", "Isi dua"], ["K3", "Isi tiga"]])
    return _finish(pdf, path)


def make_legend_left_pdf(path) -> Path:
    """F5d item 7 / E2 (tes6's legend): under the mini transcript, a ruled
    graduation-predicate legend whose ranges are bold and centred and whose
    predicates are regular and left-aligned -- their heading left-aligned too."""
    pdf = _pdf("P")
    pdf.add_page()
    bottom = _body(pdf, 12, 15)
    x, y, widths, row_h = 12, bottom + 10, [22, 50], 4.6
    rows = [["IPK", "Predikat"], ["3.51 - 4.00", "Dengan Pujian"], ["3.01 - 3.50", "Sangat Memuaskan"],
            ["2.76 - 3.00", "Memuaskan"]]
    _grid(pdf, x, y, widths, [["", ""] for _ in rows])
    for r, (rentang, predikat) in enumerate(rows):
        _text(pdf, x, y + r * row_h + 0.5, row_h - 1, rentang, "B", 8, w=widths[0], align="C")
        _text(pdf, x + widths[0], y + r * row_h + 0.5, row_h - 1, predikat, "B" if r == 0 else "", 8,
              w=widths[1], align="L")
    return _finish(pdf, path)


# -- F4b amendment fixtures (2026-09-27): tabel_mk@2, pages, text style -----
#
# Synthetic like everything above: courses "Mata Kuliah 01", codes "MK101",
# students "MHS-0001". One maker per rule of spec §14.5 (A1-A7, B1-B6,
# C1-C5, D), built on one ruled-table drawer whose lines are switched on
# zone by zone.

MK2_WIDTHS = [10, 20, 70, 12, 14, 14]
MK2_HEADS = [("No", ""), ("Kode", ""), ("Mata Kuliah", ""), ("SKS", ""), ("Huruf", ""), ("Angka", "")]
RED = (204, 0, 0)


def _mk2_course(n: int) -> list[str]:
    grade, point = GRADES[n % len(GRADES)]
    return [str(n + 1), f"MK{101 + n}", f"Mata Kuliah {n + 1:02d}", "3", grade, point]


def _mk2_table(pdf, left: float, top: float, first: int, count: int, *, header: bool = True,
               header_lines: str = "kotak", header_inner: bool = True, body_inner: bool = True,
               body_outer: str = "kotak", row_lines: bool = False, induk: bool = False,
               en_colour=None, value_colour=(0, 0, 0), row_h: float = 6.0,
               widths=MK2_WIDTHS, long_names=None, faces=None) -> float:
    """A ruled course table whose lines are drawn zone by zone (`garis_tabel`
    vocabulary): header box/top-bottom/none and inner lines, body verticals,
    body outline, a line under every course. With `induk`, "Nilai" spans
    the last two columns over "Huruf | Angka" and the other headings are
    rowspan cells. `en_colour`: each name gets an italic EN line in it.
    Returns the table bottom (mm)."""
    xs = [left]
    for w in widths:
        xs.append(xs[-1] + w)
    right = xs[-1]
    h_head = 10.0
    y = top
    if header:
        pdf.set_draw_color(0, 0, 0)
        for c, (head, _) in enumerate(MK2_HEADS):
            if induk and c >= 4:
                _text(pdf, xs[c], top + 5.6, 4, head, "B", 9, w=widths[c], align="C")
            else:
                _text(pdf, xs[c], top + 3.0, 4, head, "B", 9, w=widths[c], align="C")
        if induk:
            _text(pdf, xs[4], top + 0.6, 4, "Nilai", "B", 9, w=widths[4] + widths[5], align="C")
            if header_inner:
                pdf.line(xs[4], top + 5, right, top + 5)
        if header_lines in ("kotak", "atas_bawah"):
            pdf.line(left, top, right, top)
            pdf.line(left, top + h_head, right, top + h_head)
        if header_lines == "kotak":
            pdf.line(left, top, left, top + h_head)
            pdf.line(right, top, right, top + h_head)
        if header_inner:
            for c in range(1, len(widths)):
                pdf.line(xs[c], top + (5 if induk and c == 5 else 0), xs[c], top + h_head)
        y = top + h_head
    body_top = y
    if not header and body_outer == "kotak":
        pdf.line(left, body_top, right, body_top)
    for n in range(first, first + count):
        values = _mk2_course(n)
        if long_names and n in long_names:
            values[2] = long_names[n]
        for c, value in enumerate(values):
            align = "L" if c == 2 else "C"
            colour = value_colour if c >= 4 else (0, 0, 0)
            line_h = 3.6 if en_colour is not None and c == 2 else 4.0
            dy = 0.7 if en_colour is not None and c == 2 else (row_h - 4.0) / 2
            style, size = (faces or {}).get(c, ("", 9))
            _text(pdf, xs[c], y + dy, line_h, value, style, size, colour, w=widths[c], align=align)
        if en_colour is not None:
            _text(pdf, xs[2], y + 4.0, 3.2, f"Course {n + 1:02d}", "I", 8, en_colour, w=widths[2])
        y += row_h
        if row_lines and n < first + count - 1:
            pdf.line(left, y, right, y)
    if body_inner:
        for c in range(1, len(widths)):
            pdf.line(xs[c], body_top, xs[c], y)
    if body_outer in ("kotak", "samping"):
        pdf.line(left, body_top, left, y)
        pdf.line(right, body_top, right, y)
    if body_outer in ("kotak", "bawah"):
        pdf.line(left, y, right, y)
    return y


def make_mk2_lines_pdf(path, **lines) -> Path:
    """A1/A2: one page, a biodata block and a 12-course table whose lines are
    `lines` (the keyword arguments of `_mk2_table`)."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _mk2_table(pdf, 12, y + 6, 0, 12, **lines)
    return _finish(pdf, path)


def make_mk2_long_names_pdf(path) -> Path:
    """F5d item 4 / E1 (example7's shape): rules only over and under the header
    and under the body, no verticals; two of 12 names run on to within 3mm of
    the SKS column, so ingest's column edge lies on the gutter midpoint of the
    short names -- 'Mata Kuliah' would wrap there where the source did not."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _mk2_table(pdf, 12, y + 6, 0, 12, header_lines="atas_bawah", header_inner=False,
               body_inner=False, body_outer="bawah", long_names={3: LONG_NAME, 8: LONG_NAME})
    return _finish(pdf, path)


LONG_NAME = "Praktik Klinik Keperawatan Medikal Bedah"


def make_mk2_column_faces_pdf(path, *, faces=None, **table) -> Path:
    """F5d items 5-6: the 12-course table with body columns set in their own
    face -- `faces` maps a column to (style, size): example2's italic EN
    column is `{2: ("I", 9)}`, the Transkrip Akademik's bigger name column
    `{2: ("", 11)}`."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _mk2_table(pdf, 12, y + 6, 0, 12, faces=faces, **table)
    return _finish(pdf, path)


def make_mk2_header_induk_pdf(path) -> Path:
    """A3: "Nilai" over "Huruf | Angka", the other headings centred in their
    full-height cells; codes centred, names left, numbers centred."""
    return make_mk2_lines_pdf(path, induk=True)


def make_mk2_no_header_continuation_pdf(path) -> Path:
    """A5/B2: the table goes on to page 2 without repeating its header; the
    last page ends with a short remainder."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _mk2_table(pdf, 12, y + 6, 0, 36, row_lines=True)
    pdf.add_page()
    bottom = _mk2_table(pdf, 12, 20, 36, 5, header=False, row_lines=True)
    _ttd(pdf, 120, bottom + 6)
    return _finish(pdf, path)


def make_mk2_en_colour_pdf(path, colour=(0, 0, 0)) -> Path:
    """A6: every name with an italic EN line in `colour` (black by default)."""
    return make_mk2_lines_pdf(path, en_colour=colour, row_h=8.0)


def make_mk2_side_by_side_pdf(path, *, right_drop: float = 0.0) -> Path:
    """A7/B3: two ruled tables side by side with the same columns, 10 courses
    left and 9 right; the right one's header `right_drop` mm lower (rows
    then no longer level with the left's)."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    widths = [8, 14, 40, 8, 10, 10]
    _mk2_table(pdf, 8, y + 6, 0, 10, widths=widths)
    _mk2_table(pdf, 106, y + 6 + right_drop, 10, 9, widths=widths)
    return _finish(pdf, path)


def make_page_numbers_pdf(path) -> Path:
    """B1: a two-page table, "Halaman n dari 2" centred in each page's bottom
    band and a one-off number ("Nomor 0000000001") in the biodata."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _mk2_table(pdf, 12, y + 6, 0, 36)
    _text(pdf, 80, 285, 4, "Halaman 1 dari 2", w=50, align="C")
    pdf.add_page()
    bottom = _mk2_table(pdf, 12, 20, 36, 6)
    _ttd(pdf, 120, bottom + 6)
    _text(pdf, 80, 285, 4, "Halaman 2 dari 2", w=50, align="C")
    return _finish(pdf, path)


def make_penutup_spill_pdf(path) -> Path:
    """B2/B4: the table fills page 1; its summary stays under it and the
    signature went on to page 2 (the penutup spilled, no continuation)."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _mk2_table(pdf, 12, y + 6, 0, 36)
    _rekap(pdf, 12, bottom + 4)
    pdf.add_page()
    _text(pdf, 12, 20, 4, "Catatan: dokumen contoh", "", 9)
    _ttd(pdf, 120, 30)
    return _finish(pdf, path)


def make_no_table_pages_pdf(path, *, course_header: bool = False) -> Path:
    """B5 / §14.5 E: three pages of certificate-like text, no course table --
    each page a different synthetic student. With `course_header`, page 1
    carries a course-table header with no course row under it (a KHS
    printed without course data)."""
    pdf = _pdf("P")
    for page in range(3):
        pdf.add_page()
        _text(pdf, 60, 30, 8, "IJAZAH CONTOH", "B", 16)
        _text(pdf, 40, 50, 5, f"Diberikan kepada MHS-{page + 1:04d}", "", 11)
        _text(pdf, 40, 60, 5, f"Nomor Induk 000000000{page + 1}", "", 11)
        _text(pdf, 40, 70, 5, "Program Studi Ilmu Contoh", "", 11)
        if course_header and page == 0:
            _grid(pdf, 20, 90, [10, 60, 20, 12, 14], [["No", "Nama Mata Kuliah", "Kode", "SKS", "Nilai"],
                                                    ["", "Jumlah", "", "0", ""]])
    return _finish(pdf, path)


def make_copy_chain_pdf(path) -> Path:
    """B6: a one-page transcript closed by its summary and signature, then the
    same transcript laid out the same way with English headings."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _mk2_table(pdf, 12, y + 6, 0, 20)
    _ttd(pdf, 120, _rekap(pdf, 12, bottom + 4) + 2)
    pdf.add_page()
    y = _english_title_and_biodata(pdf, 12, 15)
    saved = list(MK2_HEADS)
    MK2_HEADS[:] = [("No", ""), ("Code", ""), ("Course", ""), ("Credit", ""), ("Grade", ""), ("Point", "")]
    try:
        bottom = _mk2_table(pdf, 12, y + 6, 0, 20)
    finally:
        MK2_HEADS[:] = saved
    _ttd(pdf, 120, _rekap(pdf, 12, bottom + 4) + 2)
    return _finish(pdf, path)


def make_styled_biodata_pdf(path) -> Path:
    """C1/C2: bold biodata labels (one row regular), red values (one row
    black), under a small course table."""
    pdf = _pdf("P")
    pdf.add_page()
    _text(pdf, 12, 15, 6, "TRANSKRIP AKADEMIK", "B", 12)
    y = 28
    for i, (label, value) in enumerate((("Nama", "Contoh Mahasiswa"), ("Program Studi", "Ilmu Contoh"),
                                        ("Nomor Induk", "0000000001"), ("Angkatan", "2020"))):
        _text(pdf, 12, y, 4, label, "" if i == 3 else "B", 9)
        _text(pdf, 52, y, 4, ":", "B", 9)
        _text(pdf, 56, y, 4, value, "", 9, (0, 0, 0) if i == 2 else RED)
        y += 5
    _mk2_table(pdf, 12, y + 6, 0, 6)
    return _finish(pdf, path)


def make_label_value_gap_pdf(path) -> Path:
    """C5: a course table whose merged footer rows print "label        : value"
    with a wide gap between the label and its value."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _mk2_table(pdf, 12, y + 6, 0, 8)
    right = 12 + sum(MK2_WIDTHS)
    for label, value in (("Jumlah SKS", ": 24"), ("Indeks Prestasi Kumulatif", ": 3.25")):
        _text(pdf, 13, bottom + 0.5, 4, label, "", 9)
        _text(pdf, 80, bottom + 0.5, 4, value, "", 9)
        pdf.line(12, bottom, 12, bottom + 5)
        pdf.line(right, bottom, right, bottom + 5)
        bottom += 5
        pdf.line(12, bottom, right, bottom)
    return _finish(pdf, path)


def make_legend_partial_lines_pdf(path) -> Path:
    """D: the mini transcript's table, then a grade-scale legend with its
    column lines, header lines and bottom, but no line between its rows."""
    pdf = _pdf("P")
    pdf.add_page()
    bottom = _body(pdf, 12, 15)
    top = bottom + 8
    rows = [["Huruf", "Angka", "Rentang"], ["A", "4.00", "85 - 100"], ["B", "3.00", "70 - 84"],
            ["C", "2.00", "55 - 69"]]
    widths = [14, 14, 22]
    for r, values in enumerate(rows):
        cx = 12
        for w, value in zip(widths, values):
            _text(pdf, cx, top + r * 5 + 0.5, 4, value, "B" if r == 0 else "", 8, w=w, align="C")
            cx += w
    right = 12 + sum(widths)
    pdf.line(12, top, right, top)
    pdf.line(12, top + 5, right, top + 5)
    pdf.line(12, top + 20, right, top + 20)
    cx = 12
    for w in [0] + widths:
        cx += w
        pdf.line(cx, top, cx, top + 20)
    return _finish(pdf, path)


def make_pre_table_page_pdf(path, *, blank: bool = False) -> Path:
    """Owner decision 2026-09-27 (halaman.awal): a description page before the
    course table -- a title and a few lines of prose, then the table page with
    title, biodata, table and signature. Without `blank`, each page carries
    "Halaman n dari 2" in its bottom band; with it, an empty page sits between
    the description and the table (it stays `kosong`, never halaman.awal)."""
    pdf = _pdf("P")
    pdf.add_page()
    _text(pdf, 40, 30, 8, "DESKRIPSI PROGRAM STUDI CONTOH", "B", 14)
    for i, line in enumerate(["Program studi contoh menyiapkan lulusan di bidang ilmu contoh.",
                              "Capaian pembelajaran: memahami konsep dasar dan menerapkannya.",
                              "Dokumen ini adalah fixture sintetis tanpa data nyata."]):
        _text(pdf, 20, 50 + 8 * i, 5, line, "", 10)
    if not blank:
        _text(pdf, 80, 285, 4, "Halaman 1 dari 2", w=50, align="C")
    else:
        pdf.add_page()
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _mk2_table(pdf, 12, y + 6, 0, 10)
    _ttd(pdf, 120, bottom + 6)
    if not blank:
        _text(pdf, 80, 285, 4, "Halaman 2 dari 2", w=50, align="C")
    return _finish(pdf, path)


# -- F4b fix-wave G (D1/D2, 2026-09-28) ---------------------------------------


def make_two_block_uneven_footer_pdf(path, n: int = 5, *, left_total: bool = False) -> Path:
    """G-D1 (TP-3): one lattice table, two blocks under a twin header. The left
    block holds n+2 courses; the right block n courses, then two rows of merged
    cells ("label | value", each spanning two columns) beside the left block's
    last two courses; a full-width note row closes the table. With
    `left_total`, the left block's last row is no course but its own total,
    drawn in unmerged cells ("| Jumlah SKS | 12 | |", no code)."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    left, top, widths, row_h = 12, y + 4, TWO_BLOCK_WIDTHS, 8.2
    block_w = sum(widths)
    right = left + 2 * block_w
    for b in range(2):
        x = left + b * block_w
        for w, (head, head_en) in zip(widths, TWO_BLOCK_HEADS):
            _text(pdf, x, top + 0.3, 3.6, head, "B", 9, w=w, align="C")
            _text(pdf, x, top + 3.8, 3.2, head_en, "I", 8, BLUE, w=w, align="C")
            x += w
    header_bottom = top + 7.3
    courses = _mk_courses(2 * n + 2 - left_total)
    blocks = [courses[:n + 2 - left_total], courses[n + 2 - left_total:]]
    if left_total:
        ym = header_bottom + (n + 1) * row_h + 2.3
        _text(pdf, left + widths[0], ym, 3.6, "Jumlah SKS", "B", 9, w=widths[1])
        _text(pdf, left + widths[0] + widths[1], ym, 3.6, "12", "B", 9, w=widths[2], align="C")
    for b, chunk in enumerate(blocks):
        x0 = left + b * block_w
        for k, (code, name, name_en, sks, grade) in enumerate(chunk):
            ym = header_bottom + k * row_h + 0.5
            _text(pdf, x0, ym, 3.6, code, w=widths[0], align="C")
            _text(pdf, x0 + widths[0], ym, 3.6, name, w=widths[1])
            _text(pdf, x0 + widths[0], ym + 3.6, 3.6, name_en, "I", 8, BLUE, w=widths[1])
            _text(pdf, x0 + widths[0] + widths[1], ym, 3.6, sks, w=widths[2], align="C")
            _text(pdf, x0 + sum(widths[:3]), ym, 3.6, grade, w=widths[3], align="C")
    x0 = left + block_w
    for k, (label, value) in enumerate((("Jumlah SKS", "24"), ("IPK", "3.25"))):
        ym = header_bottom + (n + k) * row_h + 2.3
        _text(pdf, x0, ym, 3.6, label, "B", 9, w=widths[0] + widths[1])
        _text(pdf, x0 + widths[0] + widths[1], ym, 3.6, value, "B", 9,
              w=widths[2] + widths[3], align="C")
    body_bottom = header_bottom + (n + 2) * row_h
    bottom = body_bottom + 6
    _text(pdf, left, body_bottom + 1.2, 3.6, "Keterangan: dokumen contoh", "", 8)
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.2)
    for yy in [top, header_bottom] + [header_bottom + k * row_h for k in range(1, n + 3)] + [bottom]:
        pdf.line(left, yy, right, yy)
    xs = [left]
    for w in widths * 2:
        xs.append(xs[-1] + w)
    for c, x in enumerate(xs):
        if c in (0, 8):
            pdf.line(x, top, x, bottom)               # outer sides
        elif c <= 4 or c == 6:
            pdf.line(x, top, x, body_bottom)          # left block, the right block's label | value
        else:
            pdf.line(x, top, x, header_bottom + n * row_h)   # right block inner, over its courses
    return _finish(pdf, path)


def make_repeated_header_continuation_pdf(path, *, restart: bool = False,
                                          footer: bool = False) -> Path:
    """G-D2 (TP-4): a numbered course table over two pages; page 2 repeats the
    title and biodata above the table (its top then lies under 15 % of the page,
    so ingest does not chain it) and repeats the header. The numbers go on
    (37..42) -- or, with `restart`, start again at 1 (a copy). With `footer`,
    page 1's table is closed by a merged total row."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _mk2_table(pdf, 12, y + 6, 0, 36)
    if footer:
        right = 12 + sum(MK2_WIDTHS)
        _text(pdf, 13, bottom + 0.5, 4, "Jumlah SKS : 108", "", 9)
        pdf.line(12, bottom, 12, bottom + 5)
        pdf.line(right, bottom, right, bottom + 5)
        pdf.line(12, bottom + 5, right, bottom + 5)
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _mk2_table(pdf, 12, y + 6, 0 if restart else 36, 6)
    _ttd(pdf, 120, bottom + 6)
    return _finish(pdf, path)


def _code_table(pdf, left: float, top: float, codes: list[str], row_h: float = 7.0) -> float:
    """A ruled course table with no numbering column (KODE first), a line under
    every course; returns its bottom (mm)."""
    widths = [16, 60, 12, 14]
    x = left
    for w, (head, head_en) in zip(widths, TWO_BLOCK_HEADS):
        _text(pdf, x, top + 0.3, 3.6, head, "B", 9, w=w, align="C")
        _text(pdf, x, top + 3.8, 3.2, head_en, "I", 8, BLUE, w=w, align="C")
        x += w
    right = left + sum(widths)
    y = top + 7.3
    pdf.line(left, top, right, top)
    pdf.line(left, y, right, y)
    for i, code in enumerate(codes):
        _text(pdf, left, y + 1.5, 4, code, w=widths[0], align="C")
        _text(pdf, left + widths[0], y + 1.5, 4, f"Mata kuliah {code}", w=widths[1])
        _text(pdf, left + widths[0] + widths[1], y + 1.5, 4, "2", w=widths[2], align="C")
        _text(pdf, left + sum(widths[:3]), y + 1.5, 4, "AB"[i % 2], w=widths[3], align="C")
        y += row_h
        pdf.line(left, y, right, y)
    x = left
    for w in [0] + widths:
        x += w
        pdf.line(x, top, x, y)
    return y


def make_code_table_two_pages_pdf(path, *, copy: bool = False, ttd_first: bool = False) -> Path:
    """G-D2 review: a code-first course table (no numbering column) over two
    pages, the title and biodata repeated above page 2's table. Page 2's codes
    are new ones -- or, with `copy`, page 1's again. With `ttd_first`, page 1
    is closed by its own signature (one document per page)."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _code_table(pdf, 12, y + 6, [f"MK{100 + i}" for i in range(22)])
    if ttd_first:
        _ttd(pdf, 120, bottom + 6)
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _code_table(pdf, 12, y + 6, [f"MK{(100 if copy else 200) + i}" for i in range(6)])
    _ttd(pdf, 120, bottom + 6)
    return _finish(pdf, path)


# -- F4b fix-wave G (D3/D4, 2026-09-28) ---------------------------------------

FIXED_WIDTHS = [10, 16, 40, 10, 10]
FIXED_HEADS = ["No", "Kode", "Mata Kuliah", "SKS", "Nilai"]


def make_fixed_rows_two_block_pdf(path, *, per_block: int = 25, p2_left: int = 1,
                                  double_row: bool = False, cut_last: bool = False,
                                  pair_wraps: bool = False, footer_at: float | None = None,
                                  p2_right: int = 0, right_rows_p1: int | None = None,
                                  right_pitch: float | None = None) -> Path:
    """G-D3/D4 (TP-6/TP-7/item 10): one fully ruled lattice table, two blocks
    under a twin header, every row 8.4mm high whether its name takes one line
    or two (line pitch 4.2mm; text at the row top). Page 1 holds `per_block`
    rows per block; page 2 `p2_left` courses in the left block beside framed
    empty cells of the right block, ruled down to the left block's bottom.
    With `double_row`, one right-block row of page 1 holds two courses (its
    rows no longer one course each) beside a left course of two lines. With
    `cut_last`, page 1's last row is cut short by the page (its frame 4.4mm).
    With `pair_wraps`, every left course takes one line and every right course
    two: each row's height is its two-line course's (no evidence of a floor).
    `footer_at`: a page line ("Halaman n dari 2") at that y (mm) on each page.
    `p2_right`: courses of the right block on page 2 (framed as the left's).
    `right_rows_p1`: the right block's rows on page 1 when fewer than
    `per_block`, its frame closed at its own last row, each block then drawn as
    its own ruled table on both pages; `right_pitch` (mm): the right block's row
    height there (independent row bounds -- 25 x 8.4 / 23 ends level with the
    left block: gelombang3)."""
    row_h, pitch, head_h = 8.4, 4.2, 8.0
    block_w = sum(FIXED_WIDTHS)
    pdf = _pdf("P")
    number = [0]

    def course(x0, y, lines2=False):
        number[0] += 1
        n = number[0]
        values = [str(n), f"MK{100 + n}", f"Mata Kuliah {n:02d}", "3", GRADES[n % len(GRADES)][0]]
        x = x0
        for c, (w, value) in enumerate(zip(FIXED_WIDTHS, values)):
            _text(pdf, x, y, pitch, value, "", 8, w=w, align="L" if c == 2 else "C")
            x += w
        if lines2:
            _text(pdf, x0 + sum(FIXED_WIDTHS[:2]), y + pitch, pitch, "Lanjutan Nama", "", 8,
                  w=FIXED_WIDTHS[2])

    def table(top, rows_left, rows_right, frame_rows, cut=0.0, right_frame=None, pitch_r=row_h):
        left = 12
        right = left + 2 * block_w
        gap = 4.0 if right_frame is not None else 0.0    # two tables of their own, side by side
        for b in range(2):
            x = left + b * (block_w + gap)
            for w, head in zip(FIXED_WIDTHS, FIXED_HEADS):
                _text(pdf, x, top + 2, 4, head, "B", 8, w=w, align="C")
                x += w
        body = top + head_h
        for b, rows in enumerate((rows_left, rows_right)):
            x0 = left + b * (block_w + gap)
            for k, spec in enumerate(rows):
                y = body + k * (pitch_r if b == 1 else row_h)
                if spec == "two":
                    course(x0, y)
                    course(x0, y + pitch)
                else:
                    course(x0, y, lines2=spec == "wrap")
        bottom = body + frame_rows * row_h - cut
        if right_frame is None:
            for yy in [top, body] + [body + k * row_h for k in range(1, frame_rows)] + [bottom]:
                pdf.line(left, yy, right, yy)
            x = left
            for w in [0] + FIXED_WIDTHS * 2:
                x += w
                pdf.line(x, top, x, bottom)
            return bottom
        for b, rows in enumerate((frame_rows, right_frame)):
            x0 = left + b * (block_w + gap)
            h = pitch_r if b == 1 else row_h
            low = body + rows * h - (cut if b == 0 else 0.0)
            for yy in [top, body] + [body + k * h for k in range(1, rows)] + [low]:
                pdf.line(x0, yy, x0 + block_w, yy)
            x = x0
            for w in [0] + FIXED_WIDTHS:
                x += w
                pdf.line(x, top, x, low)
        return bottom

    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    left_rows = ["wrap" if k % 5 == 2 and not pair_wraps else "one" for k in range(per_block)]
    right_rows = ["wrap" if k % 5 == 4 or pair_wraps else "one" for k in range(per_block)]
    if right_rows_p1 is not None:
        right_rows = right_rows[:right_rows_p1]
    if double_row:
        left_rows[3] = "wrap"
        right_rows[3] = "two"
    table(y + 4, left_rows, right_rows, per_block, cut=4.0 if cut_last else 0.0,
          right_frame=right_rows_p1, pitch_r=right_pitch or row_h)
    if footer_at is not None:
        _text(pdf, 80, footer_at, 4, "Halaman 1 dari 2", w=50, align="C")
    pdf.add_page()
    bottom = table(20, ["one"] * p2_left, ["one"] * p2_right, p2_left,
                   right_frame=p2_right if right_rows_p1 is not None else None)
    if footer_at is not None:
        _text(pdf, 80, footer_at, 4, "Halaman 2 dari 2", w=50, align="C")
    _ttd(pdf, 120, bottom + 6)
    return _finish(pdf, path)


def make_side_by_side_stretched_pdf(path) -> Path:
    """G-D4 (item 10, example7 shape): two ruled tables side by side, 10 courses
    left and 9 right; the right table's last row is drawn on down to the left
    table's bottom (both frames end level), its text at the row top."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    widths = [8, 14, 40, 8, 10, 10]
    bottom = _mk2_table(pdf, 8, y + 6, 0, 10, widths=widths)
    right_bottom = _mk2_table(pdf, 106, y + 6, 10, 9, widths=widths, body_outer="samping")
    x1 = 106 + sum(widths)
    pdf.line(106, right_bottom, 106, bottom)
    pdf.line(x1, right_bottom, x1, bottom)
    x = 106
    for w in widths[:-1]:
        x += w
        pdf.line(x, right_bottom, x, bottom)
    pdf.line(106, bottom, x1, bottom)
    return _finish(pdf, path)


# -- F4b fix-wave G (D5-D7, 2026-09-28) ---------------------------------------


def make_tight_biodata_pdf(path, *, en_gap: float = 3.2, pitch: float = 6.0) -> Path:
    """G-D5 (TP-1): biodata rows `pitch` mm apart whose italic EN label sits
    `en_gap` mm under its row (the engine's default is 4.2), over a small table."""
    pdf = _pdf("P")
    pdf.add_page()
    _text(pdf, 12, 15, 6, "TRANSKRIP AKADEMIK", "B", 12)
    y = 25
    for label, label_en, value in [("Nama", "Name", "Contoh Mahasiswa"),
                                   ("Program Studi", "Study Program", "Ilmu Contoh"),
                                   ("Nomor Induk", "Student Number", "0000000001"),
                                   ("Angkatan", "Class Of", "2020")]:
        _text(pdf, 12, y, 3.6, label)
        _text(pdf, 52, y, 3.6, ":", "B")
        _text(pdf, 56, y, 3.6, value)
        _text(pdf, 12, y + en_gap, 3.2, label_en, "I", 8, BLUE)
        y += pitch
    _mk2_table(pdf, 12, y + 6, 0, 6)
    return _finish(pdf, path)


def make_closing_spill_with_legend_pdf(path, *, short_value: bool = False, note_under: bool = False) -> Path:
    """G-D6 (TP-8, tes6 shape): page 1 holds the table closed by its merged
    total rows; page 2 opens with a "label : 10-digit" line in its top band,
    then the grade-scale legend and the signature (the penutup's spill).
    With `short_value`, a "Jumlah SKS : 144" line follows in the top band.
    With `note_under`, a note line sits 8mm under the legend, in its x range."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _mk2_table(pdf, 12, y + 6, 0, 34)
    right = 12 + sum(MK2_WIDTHS)
    for label, value in (("Sub Total SKS", ": 102"), ("Indeks Prestasi Kumulatif", ": 3.25")):
        _text(pdf, 13, bottom + 0.5, 4, label, "", 9)
        _text(pdf, 80, bottom + 0.5, 4, value, "", 9)
        pdf.line(12, bottom, 12, bottom + 5)
        pdf.line(right, bottom, right, bottom + 5)
        bottom += 5
        pdf.line(12, bottom, right, bottom)
    pdf.add_page()
    _text(pdf, 12, 18, 4, "Nomor Induk", "", 9)
    _text(pdf, 50, 18, 4, ": 1234567890", "", 9)
    if short_value:
        _text(pdf, 12, 23, 4, "Jumlah SKS", "", 9)
        _text(pdf, 50, 23, 4, ": 144", "", 9)
    legend_bottom = _scale_legend(pdf, 12, 30)
    if note_under:
        _text(pdf, 12, legend_bottom + 8, 4, "Catatan: nilai sesuai pedoman akademik", "", 9)
    _ttd(pdf, 110, legend_bottom + 6)
    return _finish(pdf, path)


# -- F4b final fix wave (FW-D, 2026-09-28) -------------------------------------


def make_semester_tables_pdf(path, *, ruled: bool = True) -> Path:
    """FW-D I-1: a semester-grouped transcript -- two course tables stacked on
    one page ("Semester 1" over 6 courses, "Semester 2" over 7 or 8 others),
    ruled or unruled, then the signature."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _text(pdf, 12, y + 2, 4, "Semester 1", "B", 10)
    if ruled:
        b1 = _ruled_course_table(pdf, 12, y + 8, TWO_BLOCK_HEADS, _mk_courses(6), TWO_BLOCK_WIDTHS)
        _text(pdf, 12, b1 + 6, 4, "Semester 2", "B", 10)
        other = [(f"MK2{i:02d}", *rest) for i, (_, *rest) in enumerate(_mk_courses(7))]
        bottom = _ruled_course_table(pdf, 12, b1 + 12, TWO_BLOCK_HEADS, other, TWO_BLOCK_WIDTHS)
    else:
        b1 = _unruled_table(pdf, y + 8, 0, 6)
        _text(pdf, 12, b1 + 4, 4, "Semester 2", "B", 10)
        bottom = _unruled_table(pdf, b1 + 10, 6, 8)
    _ttd(pdf, 110, bottom + 8)
    return _finish(pdf, path)


def make_course_table_on_extra_page_pdf(path) -> Path:
    """FW-D / spec B5: a one-page transcript closed by its signature, a notes
    page (the penutup's spill), then an extra page holding another course
    table (other courses, fewer rows: no copy)."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _mk2_table(pdf, 12, y + 6, 0, 20)
    _ttd(pdf, 120, bottom + 6)
    pdf.add_page()
    _text(pdf, 12, 20, 4, "Catatan: dokumen contoh", "", 9)
    pdf.add_page()
    _text(pdf, 12, 15, 6, "LAMPIRAN MATA KULIAH PILIHAN", "B", 12)
    _mk2_table(pdf, 12, 30, 40, 6)
    return _finish(pdf, path)


def make_one_page_numbered_pdf(path) -> Path:
    """FW-D I-2 (tes6 shape): a one-page transcript -- table, signature -- with
    "Halaman 1 dari 1" in its bottom band."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    bottom = _mk2_table(pdf, 12, y + 6, 0, 20)
    _ttd(pdf, 120, bottom + 6)
    _text(pdf, 80, 285, 4, "Halaman 1 dari 1", w=50, align="C")
    return _finish(pdf, path)


def make_band_value_pdf(path) -> Path:
    """FW-D M-1: the mini transcript and its signature, then a "Jumlah Lampiran : 1"
    line in the bottom band -- a value that equals the page number."""
    pdf = _pdf("P")
    pdf.add_page()
    bottom = _body(pdf, 12, 15)
    _ttd(pdf, 120, bottom + 8)
    _text(pdf, 12, 262, 3.6, "Jumlah Lampiran")
    _text(pdf, 60, 262, 3.6, ":")
    _text(pdf, 64, 262, 3.6, "1")
    return _finish(pdf, path)


def make_zero_padded_page_numbers_pdf(path) -> Path:
    """FW-D / G-D567 M5: make_page_numbers_pdf's shape with "Hal. 01" / "Hal. 02"."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    _mk2_table(pdf, 12, y + 6, 0, 36)
    _text(pdf, 80, 285, 4, "Hal. 01", w=50, align="C")
    pdf.add_page()
    bottom = _mk2_table(pdf, 12, 20, 36, 6)
    _ttd(pdf, 120, bottom + 6)
    _text(pdf, 80, 285, 4, "Hal. 02", w=50, align="C")
    return _finish(pdf, path)


def make_unruled_with_side_rules_pdf(path, *, reach: float = 3.0) -> Path:
    """FW-D parked 29b-E concern 3 (TABLE_TOP_REACH_MM): an unruled course table
    whose only rules are its two outer verticals, starting `reach` mm above its
    header text and running down to its last row."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 12, 15)
    top = y + 12
    bottom = _unruled_table(pdf, top, 0, 12)
    for x in (11.0, 163.0):
        pdf.line(x, top - reach, x, bottom)
    return _finish(pdf, path)


# -- F4c fixtures (2026-09-29): per-word text colour ------------------------
#
# Words of ONE face whose colour changes inside a line -- the shapes of the
# owner's notes H22-1 (a grey letterhead line with two blue values), E4-3
# (biodata: black label, red value, one run per row) and E4-5 (IPK and
# predikat under the table: black label, short red value). Invented text.

GREY = (51, 51, 51)
LINK_BLUE = (66, 136, 202)


def _segments(pdf, x: float, baseline: float, parts, size: float = 9, style: str = "") -> float:
    """`parts` = [(text, rgb)] written one after another on one baseline with
    `FPDF.text` (no cell margin), so the spaces inside the strings are the
    only word gaps; returns the x after the last part (mm)."""
    pdf.set_font("helvetica", style, size)
    for text, colour in parts:
        pdf.set_text_color(*colour)
        pdf.text(x, baseline, text)
        x += pdf.get_string_width(text)
    pdf.set_text_color(0, 0, 0)
    return x


F4C_BIODATA = [("Nama", "Contoh Mahasiswa Satu"), ("Nomor Induk Mahasiswa", "0001"),
               ("Program Studi", "Ilmu Contoh"), ("Tempat dan Tanggal Lahir", "Kota, 1-1-2000"),
               ("Angkatan", "2020")]


def make_warna_kop_biodata_pdf(path) -> Path:
    """H22-1 + E4-3 + E4-5 + the mixed header line: a grey two-line letterhead
    whose second line holds two blue values, a line with a black label and a
    red value in one run, five biodata rows (black label and ':', red value;
    rows 2 and 4 have more label than value), a course table, then IPK and
    predikat lines (black label, short red value)."""
    pdf = _pdf("P")
    pdf.add_page()
    _segments(pdf, 40, 12, [("Jl. Contoh Raya No. 1, Kota Contoh 00000", GREY)])
    _segments(pdf, 40, 16.5, [("Website: www.contoh.ac.id e-Mail: ", GREY),
                              ("info@contoh.ac.id ", LINK_BLUE), ("Telepon: ", GREY),
                              ("(021) 000000", LINK_BLUE)])
    _text(pdf, 12, 22, 6, "TRANSKRIP AKADEMIK", "B", 12)
    _segments(pdf, 12, 33, [("Jenjang Studi ", (0, 0, 0)), ("SARJANA ILMU CONTOH TERAPAN", RED)])
    y = 40.0
    for label, value in F4C_BIODATA:
        _segments(pdf, 12, y, [(label, (0, 0, 0))])
        _segments(pdf, 60, y, [(":", (0, 0, 0))])
        _segments(pdf, 63, y, [(value, RED)])
        y += 5
    bottom = _mk2_table(pdf, 12, y + 2, 0, 5)
    for k, (label, value) in enumerate((("Indeks Prestasi Kumulatif", "3.51"),
                                        ("Predikat Kelulusan", "Pujian"))):
        base = bottom + 8 + 5 * k
        _segments(pdf, 12, base, [(label, (0, 0, 0))])
        _segments(pdf, 60, base, [(":", (0, 0, 0))])
        _segments(pdf, 63, base, [(value, RED)])
    _ttd(pdf, 120, bottom + 20)
    return _finish(pdf, path)


def make_warna_rekap_pdf(path) -> Path:
    """A course table, then a ruled two-column summary of "Label / EN" rows
    (the rekap shape): the first value black, the other two red."""
    pdf = _pdf("P")
    pdf.add_page()
    _text(pdf, 12, 15, 6, "TRANSKRIP AKADEMIK", "B", 12)
    bottom = _mk2_table(pdf, 12, 25, 0, 5)
    top, row_h, widths = bottom + 6, 6.0, (70, 30)
    rows = (("Jumlah SKS /", "Total Credits", "24", (0, 0, 0)),
            ("Indeks Prestasi Kumulatif /", "GPA", "3.51", RED),
            ("Predikat /", "Honours", "Pujian", RED))
    for r, (label, label_en, value, colour) in enumerate(rows):
        base = top + r * row_h + 4.2
        x = _segments(pdf, 13, base, [(label + " ", (0, 0, 0))])
        _segments(pdf, x, base, [(label_en, (0, 0, 0))], style="I")
        _segments(pdf, 12 + widths[0] + 8, base, [(value, colour)])
    for r in range(len(rows) + 1):
        pdf.line(12, top + r * row_h, 12 + sum(widths), top + r * row_h)
    for x in (12, 12 + widths[0], 12 + sum(widths)):
        pdf.line(x, top, x, top + len(rows) * row_h)
    _ttd(pdf, 120, top + len(rows) * row_h + 8)
    return _finish(pdf, path)


# -- F5d fixtures (2026-09-30): a word's own baseline (TP-9) -----------------

def make_ttd_beside_row_pdf(path) -> Path:
    """F5d TP-9 (the Transkrip Akademik): under the mini transcript's table,
    rows "IPK : 3.51" and "PREDIKAT : Sangat Memuaskan" on the left; on the
    right a signature block whose date line stands 1mm (2.84pt) ABOVE the
    PREDIKAT row -- so ingest's `_lines` (LINE_TOLERANCE 4.1pt) joins the
    two into one line -- and whose next lines follow at a 3mm pitch. A
    full-width note under it keeps the two sides one column."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _body(pdf, 12, 15) + 8
    _text(pdf, 12, y, 4, "IPK : 3.51", size=10)
    _text(pdf, 12, y + 5, 4, "PREDIKAT : Sangat Memuaskan", size=10)
    _text(pdf, 130, y + 4, 4, "Kota Contoh, 1 Januari 2026", size=10)
    _text(pdf, 130, y + 7, 4, "Ketua Program Studi", size=10)
    _text(pdf, 130, y + 10, 4, "Head of Study Program", "I", 10)
    _text(pdf, 130, y + 28, 4, "Dr. Contoh Pejabat", "B", 10)
    _text(pdf, 12, y + 40, 4, "Catatan: transkrip ini sah tanpa tanda tangan basah bila dicetak dari "
          "sistem akademik contoh.", size=9)
    return _finish(pdf, path)


def make_reportlab_pair_pdf(path) -> Path:
    """F5d TP-9, the case LINE_TOLERANCE was written for (tes2's ReportLab
    form): a bilingual label pair and, between them, its value set 3.95pt
    (1.39mm) below the ID label -- one visual row, one `_lines` line.
    Full-width lines between the rows keep label and value one column."""
    pdf = _pdf("P")
    pdf.add_page()
    _text(pdf, 20, 20, 6, "Formulir Contoh", "B", 12)
    for k, (label, label_en, value) in enumerate((("Tanggal Lahir", "Date of Birth", "1 Januari 2000"),
                                                  ("Tempat Lahir", "Place of Birth", "Kota Contoh"))):
        y = 34 + 16 * k
        _text(pdf, 20, y, 4, label, size=10)
        _text(pdf, 20, y + 4.2, 4, label_en, "I", 9)
        _text(pdf, 80, y + 1.39, 4, value, size=10)
        _text(pdf, 20, y + 9.5, 4, "Isian ini diisi sesuai dokumen kependudukan yang berlaku di daerah asal.",
              size=9)
    return _finish(pdf, path)


def make_one_block_indented_footer_pdf(path, n: int = 4, *, indent: bool = True) -> Path:
    """F5d FT-1 (TP-3): a one-block lattice table whose closing row is
    "label | SKS | NM": the label cell merges the KODE and MATA KULIAH
    columns (no rule between them in that row). With `indent` the label is
    set at the MATA KULIAH column's left edge, inside the merged cell (as a
    source transcript does); else at the cell's own left edge."""
    pdf = _pdf("P")
    pdf.add_page()
    y = _title_and_biodata(pdf, 20, 15)
    left, top, widths, row_h = 20, y + 4, TWO_BLOCK_WIDTHS, 6.0
    x = left
    for w, (head, _en) in zip(widths, TWO_BLOCK_HEADS):
        _text(pdf, x, top + 1.2, 3.6, head, "B", 9, w=w, align="C")
        x += w
    header_bottom = top + 6.0
    for k, (code, name, _name_en, sks, grade) in enumerate(_mk_courses(n)):
        ym = header_bottom + k * row_h + 1.2
        _text(pdf, left, ym, 3.6, code, w=widths[0], align="C")
        _text(pdf, left + widths[0], ym, 3.6, name, w=widths[1])
        _text(pdf, left + widths[0] + widths[1], ym, 3.6, sks, w=widths[2], align="C")
        _text(pdf, left + sum(widths[:3]), ym, 3.6, grade, w=widths[3], align="C")
    body_bottom = header_bottom + n * row_h
    ym = body_bottom + 1.2
    label_x = left + (widths[0] if indent else 0)
    _text(pdf, label_x, ym, 3.6, "Jumlah", w=widths[1])
    _text(pdf, left + widths[0] + widths[1], ym, 3.6, "24", w=widths[2], align="C")
    _text(pdf, left + sum(widths[:3]), ym, 3.6, "418", w=widths[3], align="C")
    bottom = body_bottom + row_h
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(0.2)
    for yy in [top, header_bottom] + [header_bottom + k * row_h for k in range(1, n + 1)] + [bottom]:
        pdf.line(left, yy, left + sum(widths), yy)
    xs = [left]
    for w in widths:
        xs.append(xs[-1] + w)
    for c, xx in enumerate(xs):
        pdf.line(xx, top, xx, body_bottom if c == 1 else bottom)   # no KODE | MATA KULIAH rule in the label row
    return _finish(pdf, path)
