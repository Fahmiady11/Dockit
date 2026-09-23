"""Deterministic PDF fixtures. Authored, so ground truth is exact."""

import subprocess
from pathlib import Path

from fpdf import FPDF
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, ByteStringObject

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
    # A grade-card / diploma shape: ONE bold header row over ONE plain
    # data row, with the header carrying at least as many words as the
    # body. That word-count parity is the whole point -- see
    # make_small_table_pdf.
    "small_table": {
        "header": ["Mata Kuliah", "Nilai Akhir"],
        "rows": [["Kalkulus", "A"]],
    },
    "invoice": {
        "invoice_no": "INV-2026-0412",
        "invoice_date": "2026-04-12",
        "total": "1250.00",
        "vendor": "Sevima Nusantara",
    },
    "inline_bold": {
        "paragraph": "This is regular text that comes before important bold information that continues for a long run to force it to wrap across to a new line and more bold and then regular text again.",
    },
    "borderless_table": {
        "header": ["Item", "Qty", "Unit Price", "Total"],
        "rows": [["Widget", "3", "10.00", "30.00"],
                 ["Gadget", "1", "45.00", "45.00"],
                 ["Sprocket", "7", "2.50", "17.50"]],
    },
    "airy_borderless_table": {
        "header": ["Product", "Stock", "Price"],
        "rows": [["Notebook", "450", "8.50"],
                 ["Pen", "1200", "1.25"],
                 ["Pencil", "800", "0.75"],
                 ["Eraser", "320", "2.00"]],
    },
    "tight_ledger": {
        "header_lines": 14,
        "table_lines": 30,
    },
    # A table ruled down its columns but NOT across its rows -- the shape
    # `tes3`'s transcript has. Row 3's first cell wraps onto a second
    # line, which is the case that separates "one line per logical row"
    # from "one line per line". See make_column_ruled_table_pdf.
    # Same column-ruled-only shape as column_ruled_table, except row 2's
    # course cell is set as two runs at DIFFERENT font sizes -- a code at
    # the row's normal size, a name shrunk to fit -- reproducing a real
    # transcript's row (see make_mixed_font_row_table_pdf).
    "mixed_font_row_table": {
        "header": ["Mata Kuliah", "SKS", "Nilai"],
        "rows": [["ABC101 Kalkulus Dasar", "3", "A"],
                 ["ABC102 Pengantar Ilmu Pertanian Lanjutan", "2", "A"],
                 ["ABC103 Fisika Terapan", "4", "B"]],
    },
    "column_ruled_table": {
        "header": ["Mata Kuliah", "SKS", "Nilai"],
        "rows": [["Kalkulus Dasar", "3", "A"],
                 ["Fisika Terapan", "4", "B"],
                 ["Metodologi Penelitian Kuantitatif Lanjutan", "2", "A"],
                 ["Biostatistik", "3", "C"],
                 ["Kewarganegaraan", "2", "A"]],
    },
    # Same header/rows as borderless_table -- a legitimate stream table --
    # but three body-row cells carry a two-character BOLD prefix mid-word
    # ("Wi" + "dget"), reproducing pdfplumber's word-splitting-on-extra_attrs
    # artefact (see ingest/tables.py's _token_reality docstring).
    # extract_table still reads each cell as the intact word; only a word
    # list built with extra_attrs=["fontname", "size"] sees it as two words.
    "bold_prefix_table": {
        "header": ["Item", "Qty", "Unit Price", "Total"],
        "rows": [["Widget", "3", "10.00", "30.00"],
                 ["Gadget", "1", "45.00", "45.00"],
                 ["Sprocket", "7", "2.50", "17.50"]],
    },
    "continued_table": {
        "header": ["No", "Kode", "Nama", "Nilai"],
        "page1_rows": [["1", "ABC101", "Course One", "A"],
                       ["2", "ABC102", "Course Two", "B"]],
        # Page 2 has no repeated header -- the first of these rows is the
        # "would-be header" row a naive per-page reader would mistake for a
        # column-name row (mirrors the real transcript's "35, BDJ428, ..."
        # first row on its unheaded continuation page).
        "page2_rows": [["35", "BDJ428", "Course Continues", "A"],
                       ["36", "BDJ429", "Course Continues Two", "B"]],
    },
    "unrelated_same_cols_table": {
        "page1_header": ["No", "Kode", "Nama", "Nilai"],
        "page1_rows": [["1", "ABC101", "Course One", "A"],
                       ["2", "ABC102", "Course Two", "B"]],
        # Same column count as page 1's table, but this table is NOT a
        # continuation: it sits well below the top of page 2 (pushed down
        # by a heading and a paragraph) and carries its own real header.
        "page2_header": ["Ref", "Item", "Description", "Amt"],
        "page2_rows": [["9", "X1", "Something", "10"],
                       ["10", "X2", "Something Else", "20"]],
    },
    "near_blank_gap": {
        # Reviewer repro: the middle page is not truly empty -- it carries a
        # short, plausible page-number/running-header string (6 chars) that
        # is well under the old BLANK_MAX_CHARS=8 threshold. A correct
        # --at-blank implementation must NOT treat this as a split boundary,
        # because doing so silently discards a real page.
        "page1_heading": "Section One",
        "page2_text": "Page 3",
        "page3_heading": "Section Two",
    },
    "heading_prose_table": {
        # A page with all three block roles this fix distinguishes: a real
        # heading, a real prose paragraph, and a ruled (lattice-detected)
        # table -- used to prove tables.extract_tables and
        # textlayer.extract_blocks/ocr.ocr_page partition the page's words
        # instead of the table's cell text also leaking into a body block.
        "heading": "Course Catalog",
        "prose": "This catalog lists the courses offered this term, "
                 "along with a summary table of enrollment figures by "
                 "region for the current academic period.",
        "table_header": ["Region", "Q1", "Q2", "Q3"],
        "table_rows": [["North", "120", "134", "151"],
                       ["South", "98", "101", "97"],
                       ["East", "77", "88", "90"]],
    },
    "gapped_table": {
        # A 3-page PDF with tables on pages 1 and 3 only (page 2 has just text).
        # Page 3's table has the same column count as page 1's, creating a
        # scenario where continuation detection would normally fire if the
        # pages were contiguous. Used to test the warning when pages are
        # selected with gaps (e.g., --pages 1,3) and continuation cannot be
        # verified due to the missing middle page.
        "page1_header": ["No", "Kode", "Nama", "Nilai"],
        "page1_rows": [["1", "ABC101", "Course One", "A"],
                       ["2", "ABC102", "Course Two", "B"]],
        "page3_header": ["No", "Kode", "Nama", "Nilai"],
        "page3_rows": [["3", "ABC103", "Course Three", "C"],
                       ["4", "ABC104", "Course Four", "B"]],
    },
    "table_with_blank_row": {
        # A ruled (lattice) table with a genuinely blank row in the middle
        # -- regression fixture for preserving a real writable row and for
        # keeping its CSV/cell_bbox indices aligned. Stream-only phantom
        # blank rows are still filtered separately.
        "header": ["Item", "Qty", "Price"],
        "row1": ["Widget", "3", "10.00"],
        "row2": ["Gadget", "1", "45.00"],
    },
    "side_by_side_tables": {
        # Two genuinely side-by-side ("sejajar") bordered tables, same row
        # count -- the KHS-reference case: a doubled header, rows paired by
        # index. Coordinates are deliberately known/measured (see
        # make_side_by_side_tables_pdf's docstring): both tables share the
        # same y0/y1 band (overlap ratio 1.000 against the taller table)
        # with a 100pt horizontal gutter between them, = 0.1680 of the
        # 595.28pt page width, well over ADJACENT_GUTTER_MIN_RATIO (0.015).
        # Their headers are identical, as a real sejajar layout's are.
        "left_header": ["No", "Kode", "Nilai"],
        "left_rows": [["1", "A1", "A"], ["2", "A2", "B"], ["3", "A3", "C"]],
        "right_header": ["No", "Kode", "Nilai"],
        "right_rows": [["1", "B1", "A"], ["2", "B2", "B"], ["3", "B3", "C"]],
    },
    "side_by_side_uneven_tables": {
        # Same side-by-side geometry, but the right table has fewer data
        # rows than the left one -- regression fixture for "pad the
        # shorter member, never drop the taller member's data".
        "left_header": ["No", "Kode", "Nilai"],
        "left_rows": [["1", "A1", "A"], ["2", "A2", "B"], ["3", "A3", "C"]],
        "right_header": ["No", "Kode", "Nilai"],
        "right_rows": [["1", "B1", "A"]],
    },
    "stacked_tables": {
        # Two bordered tables on the SAME page, one well above the other
        # (real vertical margin between them, zero vertical overlap) --
        # the false-positive guard: an ordinary "2 tables, not side by
        # side" page must never trigger `adjacent`.
        "top_header": ["No", "Kode", "Nilai"],
        "top_rows": [["1", "A1", "A"], ["2", "A2", "B"], ["3", "A3", "C"]],
        "bottom_header": ["Ref", "Item", "Amt"],
        "bottom_rows": [["9", "X1", "10"], ["10", "X2", "20"]],
    },
    "welded_panels": {
        # Two independently numbered course lists printed side by side
        # with NO gutter -- the left panel's right border IS the right
        # panel's left border, so lattice returns them welded into one
        # 8-column grid. Courses 1-6 on the left, 7-11 on the right; the
        # right panel's first course is printed over two line-heights,
        # which is what makes the two panels' row bands disagree. The
        # shape of example_input/tes.pdf's grade table, in miniature.
        "header": ["No", "Mata Kuliah", "SKS", "Nilai"],
        "left_rows": [["1", "KIMIA DASAR", "3", "A"],
                      ["2", "FISIKA DASAR", "3", "AB"],
                      ["3", "BOTANI FARMASI", "2", "AB"],
                      ["4", "BIOLOGI SEL", "3", "A"],
                      ["5", "MATEMATIKA", "2", "A"],
                      ["6", "BAHASA INGGRIS", "2", "B"]],
        "right_rows": [["7", "TEKNOLOGI SEDIAAN", "3", "AB"],
                       ["8", "FITOKIMIA", "3", "B"],
                       ["9", "BIOFARMASETIKA", "2", "A"],
                       ["10", "ANALISIS FARMASI", "2", "AB"],
                       ["11", "SKRIPSI", "6", "A"],
                       ["12", "FARMASI SOSIAL", "2", "B"]],
    },
    "real_sejajar_geometry": {
        # Calibration fixture: a synthetic replica of the MEASURED geometry
        # of the real side-by-side ("sejajar") document in this project's
        # sample set, example_dokumen/79d7470c-7a04-456b-8cc7-
        # b8a903840ba8.pdf. That file is a real user document and is
        # deliberately gitignored, so it can never be a committed fixture --
        # but the thresholds in ingest/tables.py are calibrated against its
        # numbers, and something committed has to pin them. Measured there,
        # on a 595.30 x 841.89pt A4 page:
        #
        #   t01  bbox [38.30, 287.75, 282.20, 645.85]  w 243.90  h 358.10
        #        33 rows, header ['No.','Mata Kuliah','sks','Nilai'],
        #        rows numbered 1..32
        #   t02  bbox [296.70, 287.75, 555.20, 634.95]  w 258.50  h 347.20
        #        32 rows, identical header, rows numbered 33..63
        #
        #   gutter 14.50pt = 0.0244 of the page width
        #   vertical overlap 347.20pt = 0.970 of the taller table's height
        #
        # make_real_sejajar_geometry_pdf reproduces the gutter (14.5pt), the
        # shared top edge, the 33/32 row split and its identical headers, so
        # the overlap ratio comes out at the same 32/33 = 0.970.
        "header": ["No.", "Mata Kuliah", "sks", "Nilai"],
        "left_rows": [[str(i), f"Mata Kuliah {i}", "2", "A"]
                      for i in range(1, 33)],
        "right_rows": [[str(i), f"Mata Kuliah {i}", "2", "A"]
                       for i in range(33, 64)],
    },
    "summary_box_beside_tall_table": {
        # The dangerous false positive, at the real document's own gutter:
        # a long 4-column grade list with a small unrelated 2-column summary
        # box parked beside its top. Any short table sitting anywhere inside
        # a tall table's vertical band used to score a perfect 1.0 overlap
        # (the ratio divided by the SHORTER table's height), so this merged
        # into one table with the summary's values welded onto the first
        # course row and every later row blank-padded -- garbage that reads
        # as real per-course data. Must stay TWO tables.
        "course_header": ["No.", "Mata Kuliah", "sks", "Nilai"],
        "course_rows": [[str(i), f"Mata Kuliah {i}", "2", "A"]
                        for i in range(1, 13)],
        "summary_header": ["Keterangan", "Nilai"],
        "summary_rows": [["Total SKS", "144"], ["IPK", "3.55"]],
    },
    "grade_legend_beside_courses": {
        # N2's first adversarial case, and the nastiest: a 4-column
        # grade-scale legend (Nilai/Huruf/Bobot/Predikat) printed beside a
        # 4-column course list, at the real document's own 14.5pt gutter.
        # This is an ORDINARY layout in exactly these transcript/KHS
        # documents. It passes the gutter signal, passes the equal-column-
        # count signal (4 = 4) and passes the vertical-overlap signal
        # (measured 0.667 against the taller table, above the 0.4
        # threshold), so geometry plus column count merged it into a
        # doubled 8-column table whose rows read as real per-course data
        # ('1', 'Mata Kuliah 1', '2', 'A', '80-100', 'A', '4.00', 'Sangat
        # Baik') and whose tail is blank-padded on the right. Only the
        # header-TEXT signal rejects it. Must stay TWO tables.
        "course_header": ["No.", "Mata Kuliah", "sks", "Nilai"],
        "course_rows": [[str(i), f"Mata Kuliah {i}", "2", "A"]
                        for i in range(1, 12)],
        "legend_header": ["Nilai", "Huruf", "Bobot", "Predikat"],
        "legend_rows": [["80-100", "A", "4.00", "Sangat Baik"],
                        ["70-79", "B", "3.00", "Baik"],
                        ["60-69", "C", "2.00", "Cukup"],
                        ["50-59", "D", "1.00", "Kurang"],
                        ["0-49", "E", "0.00", "Gagal"],
                        ["-", "T", "0.00", "Tunda"],
                        ["-", "K", "0.00", "Kosong"]],
    },
    "semester_summary_beside_courses": {
        # N2's second adversarial case: a 4-column per-semester
        # Semester/SKS/IPS/IPK summary beside the same 4-column course
        # list, again at the 14.5pt gutter. Equal column counts (4 = 4) and
        # a measured 0.583 vertical overlap against the taller table, so
        # once more every geometric signal and the column count all pass
        # and only the header text differs. Must stay TWO tables.
        "course_header": ["No.", "Mata Kuliah", "sks", "Nilai"],
        "course_rows": [[str(i), f"Mata Kuliah {i}", "2", "A"]
                        for i in range(1, 12)],
        "summary_header": ["Semester", "SKS", "IPS", "IPK"],
        "summary_rows": [["1", "20", "3.40", "3.40"],
                         ["2", "22", "3.55", "3.48"],
                         ["3", "21", "3.60", "3.52"],
                         ["4", "24", "3.70", "3.57"],
                         ["5", "20", "3.65", "3.59"],
                         ["6", "18", "3.80", "3.62"]],
    },
    "two_key_value_boxes": {
        # N2's third adversarial case, and the one where geometry is
        # maximally misleading: two unrelated 2-column key/value boxes of
        # identical height side by side, so the vertical overlap is a
        # perfect 1.000 and the column counts match exactly (2 = 2). Two
        # small boxes on one line is about the most common "two tables that
        # are not one table" layout there is. Must stay TWO tables.
        "left_header": ["Keterangan", "Nilai"],
        "left_rows": [["Total SKS", "144"], ["IPK", "3.55"],
                      ["Predikat", "Cumlaude"]],
        "right_header": ["Biaya", "Jumlah"],
        "right_rows": [["SPP", "5.000.000"], ["Praktikum", "750.000"],
                       ["Wisuda", "1.250.000"]],
    },
    "stacked_then_continued": {
        # N1's regression shape, and the one with no coverage at all before:
        # page 1 carries TWO VERTICALLY STACKED tables and page 2 carries a
        # header-less continuation of the BOTTOM one. Two stacked tables
        # share an x0 by construction, so matching a continuation to the
        # previous page's "nearest x0" table ties and (min() being stable)
        # picks the TOP one -- the table that demonstrably did not run out
        # of page. The bottom-most table is the only possible parent.
        #
        # Two variants, because they fail differently:
        #   same_cols  -- both page-1 tables are 4-column, so the wrong
        #                 parent is ACCEPTED: the activity rows get welded
        #                 onto the course table and inherit its header,
        #                 with zero warnings.
        #   diff_cols  -- the page-1 tables are 4- and 3-column, so the
        #                 wrong parent is REJECTED and the continuation is
        #                 missed entirely: `continues` stays None and the
        #                 first data row is mistaken for a header.
        "course_header": ["No", "Mata Kuliah", "sks", "Nilai"],
        "course_rows": [["1", "MK Satu", "2", "A"], ["2", "MK Dua", "2", "B"]],
        "activity_header": ["Kode", "Kegiatan", "Jam", "Status"],
        "activity_rows": [["K1", "Seminar Nasional", "8", "Lulus"],
                          ["K2", "Workshop Data", "6", "Lulus"]],
        "activity_page2": [["K3", "Kuliah Umum", "4", "Lulus"],
                           ["K4", "Pelatihan Karier", "10", "Lulus"]],
        "narrow_header": ["Kode", "Kegiatan", "Jam"],
        "narrow_rows": [["K1", "Seminar Nasional", "8"],
                        ["K2", "Workshop Data", "6"]],
        "narrow_page2": [["K3", "Kuliah Umum", "4"],
                         ["K4", "Pelatihan Karier", "10"]],
    },
    "side_by_side_continued": {
        # Both members of a side-by-side pair carry on onto page 2 -- the
        # combination that had no coverage at all. Page 2 repeats no header,
        # so continuation detection has to attach each of its tables to the
        # correct page-1 MEMBER (by horizontal position), not to whichever
        # one happened to be detected last.
        "header": ["No", "Kode", "Nilai"],
        "left_page1": [["1", "A1", "A"], ["2", "A2", "B"]],
        "right_page1": [["5", "B1", "A"], ["6", "B2", "B"]],
        "left_page2": [["3", "A3", "C"], ["4", "A4", "A"]],
        "right_page2": [["7", "B3", "C"], ["8", "B4", "A"]],
    },
    "landscape_page": {
        "heading": "Landscape Certificate",
        "body": "This page is wider than it is tall, mirroring a real "
                "landscape-oriented source document such as an ijazah.",
    },
    "docx_exact": {
        # A heading, two short paragraphs positioned side-by-side (same
        # x/gutter geometry as make_twocol_pdf, already proven to split into
        # two separate columns -- see test_two_column_pages_keep_reading_order),
        # and a small ruled (lattice) 3-col x 2-row table below both -- used
        # to prove the docx-exact coordinate-compression grid keeps
        # non-overlapping regions in separate columns without merging them,
        # and positions every region (text block or table cell) at its own
        # grid row/col range.
        "heading": "Layout Fidelity Test",
        "left_paragraph": "Left block text stays separate from the right block.",
        "right_paragraph": "Right block text stays separate from the left block.",
        "table_header": ["Item", "Qty", "Price"],
        "table_rows": [["Widget", "3", "10.00"],
                       ["Gadget", "1", "45.00"]],
    },
}

_FIXED_DATE = "D:20260101000000Z"

# FPDF._default_file_id() (fpdf.py:6113-6126) derives the trailer /ID by
# hashing the page-content buffer *plus* self.creation_date at second
# granularity, and pypdf's clone_from copies that /ID verbatim. So two
# generations that land in different wall-clock seconds get different /ID
# bytes even though every visible byte of content is identical. Pin the ID
# explicitly rather than relying on the clone -- do not remove this as
# "redundant" with Producer/CreationDate/ModDate below; it is a distinct
# trailer entry fpdf derives from wall-clock time, not from those fields.
_FIXED_ID = ByteStringObject(b"dockit-fixtures-fixed-id-00000000")


def _new_pdf() -> FPDF:
    pdf = FPDF(orientation="P", unit="pt", format="A4")
    # NOTE: fpdf2 2.8.8's set_creation_date() raises TypeError on None despite
    # its docstring ("current time if None given") -- it requires a real
    # datetime. FPDF.__init__ already stamps self.creation_date with
    # datetime.now(timezone.utc), which is the same non-deterministic value
    # set_creation_date(None) used to produce, so we simply don't call it.
    # Determinism rests on _strip_variable_metadata below pinning Producer,
    # CreationDate, ModDate, AND the trailer /ID (see _FIXED_ID) -- fpdf's
    # wall-clock-derived /ID is not covered by the date/producer pins alone.
    pdf.set_auto_page_break(auto=True, margin=40)
    return pdf


def _finish(pdf: FPDF, path: Path) -> Path:
    path = Path(path)
    pdf.output(str(path))
    _strip_variable_metadata(path)
    return path


def _strip_variable_metadata(path: Path) -> None:
    """Pin producer, dates and trailer ID so repeated generation is
    byte-identical.

    Pinning Producer/CreationDate/ModDate alone is not enough: fpdf derives
    the trailer /ID from a hash that includes wall-clock time (see the note
    by _FIXED_ID above), and pypdf's clone_from carries that /ID through
    verbatim. Without also pinning /ID here, two generations that straddle a
    second boundary produce byte-different files despite identical content
    and identical Producer/date fields.
    """
    writer = PdfWriter(clone_from=str(path))
    writer.add_metadata({"/Producer": "dockit-fixtures",
                         "/CreationDate": _FIXED_DATE,
                         "/ModDate": _FIXED_DATE})
    writer._ID = ArrayObject((_FIXED_ID, _FIXED_ID))
    with open(path, "wb") as handle:
        writer.write(handle)
    reader = PdfReader(str(path))
    trailer_id = reader.trailer["/ID"]
    fixed = bytes(_FIXED_ID)
    got = (trailer_id[0].get_original_bytes(), trailer_id[1].get_original_bytes())
    assert got == (fixed, fixed), (
        f"trailer /ID pin did not take effect: got {got!r}, expected {fixed!r}"
    )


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


def make_blank_gap_pdf(path) -> Path:
    """Three pages: real content, a genuinely blank page (fpdf2 writes no
    content stream for it), real content again -- mirrors a scanned-and-
    reassembled document with a stray blank separator page. Used to test
    --at-blank splitting against a real layout rather than an all-empty doc.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, "Section One", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, "Content for the first section, filling the page"
                          " with real body text describing the period under"
                          " review.")
    pdf.add_page()  # intentionally left blank
    pdf.add_page()
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, "Section Two", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, "Content for the second section, filling the page"
                          " with real body text describing supporting"
                          " detail and methodology notes.")
    return _finish(pdf, path)


def make_near_blank_gap_pdf(path) -> Path:
    """Three pages: real content, a page with minimal-but-real text (a
    short page-number-like string, NOT empty), real content again --
    reproduces the reviewer's finding that a page like this must not be
    silently discarded by --at-blank just because its text is short.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, GROUND_TRUTH["near_blank_gap"]["page1_heading"],
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, "Content for the first section, filling the page"
                          " with real body text describing the period under"
                          " review.")
    pdf.add_page()
    pdf.set_font("helvetica", "", 11)
    pdf.cell(0, 14, GROUND_TRUTH["near_blank_gap"]["page2_text"],
             new_x="LMARGIN", new_y="NEXT")
    pdf.add_page()
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, GROUND_TRUTH["near_blank_gap"]["page3_heading"],
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, "Content for the second section, filling the page"
                          " with real body text describing supporting"
                          " detail and methodology notes.")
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


def make_centred_table_pdf(path) -> Path:
    """A ruled table whose first column is drawn with `align="C"`, wide
    enough that the text sits well clear of both edges, over a second
    column left at fpdf2's own default (left) alignment.

    Every other `table_pdf`-family fixture in this file calls `pdf.cell()`
    with no `align` argument, so its text always lands flush against the
    cell's left edge -- accurate to what was drawn, but it means none of
    them can round-trip a genuinely centred cell through a real PDF: task
    3's end-to-end alignment test needs one that does, so `cell_alignment`
    has something true to say "center" about rather than "left" by
    construction.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 11)
    pdf.cell(200, 20, "Centered", border=1, align="C")
    pdf.cell(100, 20, "Left", border=1)
    pdf.ln(20)
    pdf.set_font("helvetica", "", 11)
    pdf.cell(200, 20, "Val1", border=1, align="C")
    pdf.cell(100, 20, "Val2", border=1)
    return _finish(pdf, path)


def make_small_table_pdf(path) -> Path:
    """A ruled table of exactly two rows: a BOLD 4-word header over a
    PLAIN 2-word data row.

    The small-table case `make_table_pdf` cannot expose. `table_pdf` has
    a 4-word header against 12 body words, a 3:1 majority, so a body
    font measured over the whole table box still comes out plain by
    sheer word count -- the measurement is contaminated but the assertion
    passes anyway. Here the bold header OUTWEIGHS the body 4 words to 2,
    and `fonts.dominant` breaks ties by first appearance with
    `extract_words` returning words top-down, so a body font measured
    over the whole box reports the HEADER's bold face and the converters
    render every body cell bold. This is a real document shape -- a grade
    card, a diploma, a certificate: a wordy bold header over short
    values.
    """
    pdf = _new_pdf()
    pdf.add_page()
    truth = GROUND_TRUTH["small_table"]
    widths = [140, 100]
    for index, row in enumerate([truth["header"]] + truth["rows"]):
        pdf.set_font("helvetica", "B" if index == 0 else "", 11)
        for width, cell in zip(widths, row):
            pdf.cell(width, 20, cell, border=1)
        pdf.ln(20)
    return _finish(pdf, path)


def make_merged_header_table_pdf(path) -> Path:
    """A ruled table whose header row has one cell spanning two columns --
    a "Merged Header" cell drawn 120pt wide over what the two data rows
    below rule as two separate 60pt columns, plus an ordinary 60pt "C"
    column. pdfplumber's lattice strategy reports a spanning cell as the
    wide bbox at its LEFTMOST column index and `None` at the column(s) it
    covers to the right (confirmed by probing pdfplumber directly: row 0's
    cells come back as [(x0..x0+120), None, (x0+120..x0+180)]) -- so column
    0 alone sees a width sample (120) wider than its true 60pt width, while
    column 1 only ever sees the two data rows' genuine 60pt cells.

    This is the regression fixture for `_emit_table`'s column-width
    derivation: taking the MAX per-column cell width folds that merged
    cell's span into column 0 (60 -> 120, table width 180 -> 240), while
    the MIN recovers the true 60pt column regardless of the merge. Every
    other table_pdf-family fixture in this file draws each header cell at
    the same width as the column below it, so `min` and `max` agree on
    them and cannot discriminate between the two derivations -- only a
    fixture with a genuine span, like this one, can.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 11)
    pdf.cell(120, 20, "Merged Header", border=1)
    pdf.cell(60, 20, "C", border=1)
    pdf.ln(20)
    pdf.set_font("helvetica", "", 11)
    for row in (("A1", "B1", "C1"), ("A2", "B2", "C2")):
        for cell in row:
            pdf.cell(60, 20, cell, border=1)
        pdf.ln(20)
    return _finish(pdf, path)


def make_spanned_table_pdf(path) -> Path:
    """A lattice table with a two-column header span and a two-row entry.

    Drawn with explicit cell rectangles rather than fpdf's table helper, so
    the spans are real lattice geometry that pdfplumber reports as merged
    (the spanned-over positions come back as None), not text that merely
    looks wide.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 10)
    pdf.set_line_width(0.6)
    # header: "Item" (1x2 rows), "Score" spanning two columns
    pdf.rect(40, 40, 80, 40)
    pdf.rect(120, 40, 120, 20)
    pdf.rect(120, 60, 60, 20)
    pdf.rect(180, 60, 60, 20)
    # body: two rows
    pdf.rect(40, 80, 80, 20)
    pdf.rect(120, 80, 60, 20)
    pdf.rect(180, 80, 60, 20)
    pdf.rect(40, 100, 80, 20)
    pdf.rect(120, 100, 60, 20)
    pdf.rect(180, 100, 60, 20)
    for x, y, t in ((44, 54, "Item"), (124, 46, "Score"), (124, 66, "A"),
                    (184, 66, "B"), (44, 86, "First"), (124, 86, "1"),
                    (184, 86, "2"), (44, 106, "Second"), (124, 106, "3"),
                    (184, 106, "4")):
        pdf.set_xy(x, y)
        pdf.cell(0, 10, t)
    return _finish(pdf, path)


def make_top_and_centred_table_pdf(path) -> Path:
    """A 2x2 lattice table whose first row is drawn 80pt tall against
    ~11pt text, with each of its two cells' text placed by hand at a
    known offset from the rect's own top -- one hard against the top
    edge, one at the row's true vertical centre -- so the row holds one
    genuinely `top` cell and one genuinely `center` cell to pin the
    vertical axis against.

    Neither existing fixture can do this. `centred_table_pdf` draws every
    cell through fpdf2's own `cell()` helper, which centres text
    vertically inside whatever height it is given -- true of the
    horizontal axis (why that fixture exists) but it means every one of
    its cells is vertically centred by construction, with no top or
    bottom to contrast it against. `spanned_table_pdf` draws rects by
    hand, but every one of its ten cells is 20pt tall against ~10pt text
    with the same +6pt offset from the rect's top, which works out to
    genuine vertical centring everywhere (confirmed directly: every one
    of its records reports `cell_vertical() == "center"`) -- so it cannot
    express `top` either, despite drawing its own geometry.

    The second row here is filler text, present only so pdfplumber's
    lattice strategy recognises a real 2-row grid -- a single row of two
    side-by-side rects was tried first and was not detected as a table at
    all.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 11)
    pdf.set_line_width(0.6)
    pdf.rect(40, 40, 100, 80)
    pdf.rect(140, 40, 100, 80)
    pdf.rect(40, 120, 100, 20)
    pdf.rect(140, 120, 100, 20)
    pdf.set_xy(46, 44)
    pdf.cell(0, 10, "Top")
    pdf.set_xy(146, 75)
    pdf.cell(0, 10, "Center")
    pdf.set_xy(46, 126)
    pdf.cell(0, 10, "R2C0")
    pdf.set_xy(146, 126)
    pdf.cell(0, 10, "R2C1")
    return _finish(pdf, path)


def make_table_only_pdf(path) -> Path:
    """A page containing nothing but a ruled table -- no heading, no
    prose, not even an untabled title cell like make_table_pdf's "Regional
    Totals". Every word on the page falls inside the table's own bbox, so
    textlayer.extract_blocks(table_bboxes=...) takes its early
    `if not words:` branch and returns only synthesized table-stub blocks.
    Regression fixture for that branch: it must still call _assign_colors
    on the stubs it builds, exactly like every other exit path.
    """
    pdf = _new_pdf()
    pdf.add_page()
    widths = [120, 80, 80, 80]
    rows = [GROUND_TRUTH["table"]["header"]] + GROUND_TRUTH["table"]["rows"]
    for index, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 11)
        for width, cell in zip(widths, row):
            pdf.cell(width, 20, cell, border=1)
        pdf.ln(20)
    return _finish(pdf, path)


def make_table_with_blank_row_pdf(path) -> Path:
    """A ruled (lattice) table whose middle physical row is entirely blank
    cells -- see GROUND_TRUTH["table_with_blank_row"]'s docstring."""
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Ledger", new_x="LMARGIN", new_y="NEXT")
    truth = GROUND_TRUTH["table_with_blank_row"]
    widths = [90, 90, 90]
    physical_rows = [truth["header"], truth["row1"], ["", "", ""], truth["row2"]]
    for index, row in enumerate(physical_rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 11)
        for width, cell in zip(widths, row):
            pdf.cell(width, 20, cell, border=1)
        pdf.ln(20)
    return _finish(pdf, path)


def make_docx_exact_pdf(path) -> Path:
    """Fixture for `--to docx-exact`: a heading, two side-by-side paragraphs
    (same x/gutter geometry as make_twocol_pdf), and a small ruled (lattice)
    table below both -- see GROUND_TRUTH["docx_exact"]'s docstring."""
    pdf = _new_pdf()
    pdf.add_page()
    truth = GROUND_TRUTH["docx_exact"]
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, truth["heading"], new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("helvetica", "", 11)
    pdf.set_xy(40, 90)
    pdf.multi_cell(230, 13, truth["left_paragraph"])
    pdf.set_xy(320, 90)
    pdf.multi_cell(230, 13, truth["right_paragraph"])

    pdf.set_xy(pdf.l_margin, 200)
    widths = [90, 90, 90]
    rows = [truth["table_header"]] + truth["table_rows"]
    for index, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 11)
        pdf.set_x(pdf.l_margin)
        for width, cell in zip(widths, row):
            pdf.cell(width, 20, cell, border=1)
        pdf.ln(20)
    return _finish(pdf, path)


def make_heading_prose_table_pdf(path) -> Path:
    """Heading + prose paragraph + ruled table, all on one page -- see the
    GROUND_TRUTH["heading_prose_table"] docstring for why this fixture
    exists.
    """
    pdf = _new_pdf()
    pdf.add_page()
    truth = GROUND_TRUTH["heading_prose_table"]
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, truth["heading"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, truth["prose"])
    pdf.ln(10)
    widths = [120, 80, 80, 80]
    rows = [truth["table_header"]] + truth["table_rows"]
    for index, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 11)
        for width, cell in zip(widths, row):
            pdf.cell(width, 20, cell, border=1)
        pdf.ln(20)
    return _finish(pdf, path)


def make_continued_table_pdf(path) -> Path:
    """Fix C (Finding C) regression fixture: a bordered table that spans two
    pages with no repeated header on page 2 -- the same shape as a real
    academic transcript's grade table. Page 1 has a heading and a real
    header row followed by data rows; page 2 has NO heading and NO header
    row of its own -- its bordered table starts immediately at the top
    margin, exactly like the genuine continuation measured on doc2
    ("Transkrip Akademik - 1674201165.pdf": table bbox top at ratio 0.060
    of page height). Generation confirms this fixture's page-2 table bbox
    top lands at ratio ~0.034 of an A4 page -- comfortably under the 0.15
    PAGE_TOP_RATIO threshold.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Grades Page 1", new_x="LMARGIN", new_y="NEXT")
    widths = [40, 90, 200, 60]
    truth = GROUND_TRUTH["continued_table"]
    rows = [truth["header"]] + truth["page1_rows"]
    for index, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 10)
        for width, cell in zip(widths, row):
            pdf.cell(width, 18, cell, border=1)
        pdf.ln(18)
    pdf.add_page()
    # No heading, no header row here -- mirrors the source document simply
    # not reprinting the header on the continuation page.
    for row in truth["page2_rows"]:
        pdf.set_font("helvetica", "", 10)
        for width, cell in zip(widths, row):
            pdf.cell(width, 18, cell, border=1)
        pdf.ln(18)
    return _finish(pdf, path)


def make_unrelated_same_cols_table_pdf(path) -> Path:
    """Negative-case fixture for Finding C's continuation detection: page 2
    has a table with the same column count as page 1's, but it is a
    genuinely unrelated table, not a continuation -- it has its own real
    header row, and (the signal continuation detection actually checks) it
    is pushed well below the top of the page by a heading and a paragraph.
    Generation confirms this fixture's page-2 table bbox top lands at ratio
    ~0.18 of an A4 page -- above the 0.15 PAGE_TOP_RATIO threshold, so it
    must NOT be treated as a continuation.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Grades Page 1", new_x="LMARGIN", new_y="NEXT")
    widths = [40, 90, 200, 60]
    truth = GROUND_TRUTH["unrelated_same_cols_table"]
    rows = [truth["page1_header"]] + truth["page1_rows"]
    for index, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 10)
        for width, cell in zip(widths, row):
            pdf.cell(width, 18, cell, border=1)
        pdf.ln(18)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Unrelated Section", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    pdf.multi_cell(0, 14, "Some unrelated paragraph text that pushes the "
                   "next table well below the page's continuation-detection "
                   "threshold.")
    pdf.ln(90)
    rows2 = [truth["page2_header"]] + truth["page2_rows"]
    for index, row in enumerate(rows2):
        pdf.set_font("helvetica", "B" if index == 0 else "", 10)
        for width, cell in zip(widths, row):
            pdf.cell(width, 18, cell, border=1)
        pdf.ln(18)
    return _finish(pdf, path)


def make_gapped_table_pdf(path) -> Path:
    """A 3-page PDF with bordered tables on pages 1 and 3 only (page 2 has
    only text). Page 3's table has the same column count as page 1's,
    creating a scenario where continuation detection could potentially fire
    if the pages were contiguous. When ingested with pages="1,3", the gap
    means the continuation logic cannot verify that page 3 truly continues
    page 1 -- a warning should be emitted to alert the agent that it should
    manually verify page 3's header is correct.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Grades Page 1", new_x="LMARGIN", new_y="NEXT")
    widths = [40, 90, 200, 60]
    truth = GROUND_TRUTH["gapped_table"]
    rows = [truth["page1_header"]] + truth["page1_rows"]
    for index, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 10)
        for width, cell in zip(widths, row):
            pdf.cell(width, 18, cell, border=1)
        pdf.ln(18)
    pdf.add_page()
    # Page 2: just text, no table
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, "This is page 2 with only text content. "
                   "It separates the two tables and when ingested with "
                   "--pages 1,3, this gap prevents continuation detection.")
    pdf.add_page()
    # Page 3: another table with same column count as page 1
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Grades Page 3", new_x="LMARGIN", new_y="NEXT")
    rows3 = [truth["page3_header"]] + truth["page3_rows"]
    for index, row in enumerate(rows3):
        pdf.set_font("helvetica", "B" if index == 0 else "", 10)
        for width, cell in zip(widths, row):
            pdf.cell(width, 18, cell, border=1)
        pdf.ln(18)
    return _finish(pdf, path)


def make_borderless_table_pdf(path) -> Path:
    """A table laid out by whitespace alignment only -- no ruling lines --
    so lattice detection finds nothing and only the stream strategy (0.6
    confidence) can find it. Row height must closely track the text's own
    line height: a 20pt gap (as in make_table_pdf, which draws real
    borders) leaves enough vertical whitespace that pdfplumber's text-based
    row clustering inserts phantom blank rows between the real ones. 14pt
    keeps rows tight enough that only the real rows are detected.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Line Items", new_x="LMARGIN", new_y="NEXT")
    widths = [140, 80, 110, 110]
    y_gap = 14
    x0, y0 = 40, 70
    rows = [GROUND_TRUTH["borderless_table"]["header"]] + \
        GROUND_TRUTH["borderless_table"]["rows"]
    for r, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if r == 0 else "", 11)
        x = x0
        for width, cell in zip(widths, row):
            pdf.set_xy(x, y0 + r * y_gap)
            pdf.cell(width, y_gap, cell, border=0)
            x += width
    return _finish(pdf, path)


def make_mixed_font_row_table_pdf(path) -> Path:
    """Same column-ruled-only shape as `make_column_ruled_table_pdf`, but
    row 2's course cell is drawn as two `cell()` calls at different font
    sizes back to back -- a code at the row's normal size immediately
    followed by a name shrunk to fit the column -- rather than one
    `multi_cell()` at one size.

    This is the real transcript's shape (a course code beside a course
    name the source shrinks to fit), not the wrapped-continuation shape
    `column_ruled_table` already covers: two RUNS on one line, not two
    LINES. pdfplumber derives a word's `top`/`bottom` from font metrics,
    so the smaller run's vertical centre lands a hair off the larger
    run's even on one shared baseline -- reproducing the jitter that
    once sorted a row's name before its own code.
    """
    pdf = _new_pdf()
    pdf.add_page()
    edges = [40.0, 200.0, 250.0, 320.0]
    top, header_h, row_h = 60.0, 18.0, 16.0
    rows = [GROUND_TRUTH["mixed_font_row_table"]["header"]] + \
        GROUND_TRUTH["mixed_font_row_table"]["rows"]
    heights = [header_h] + [row_h] * (len(rows) - 1)
    bottom = top + sum(heights)

    pdf.set_line_width(0.5)
    for x in edges:
        pdf.line(x, top, x, bottom)
    for y in (top, top + header_h, bottom):
        pdf.line(edges[0], y, edges[-1], y)

    y = top
    for index, row in enumerate(rows):
        if index == 2:
            code, name = row[0].split(" ", 1)
            pdf.set_xy(edges[0] + 2, y + 2)
            pdf.set_font("helvetica", "", 9)
            pdf.cell(30, row_h - 4, code, border=0)
            pdf.set_font("helvetica", "", 7)
            pdf.cell(edges[1] - edges[0] - 34, row_h - 4, name, border=0)
            for x, width, cell in list(zip(edges, [160, 50, 70], row))[1:]:
                pdf.set_xy(x + 2, y + 2)
                pdf.cell(width - 4, row_h - 4, cell, border=0)
        else:
            pdf.set_font("helvetica", "B" if index == 0 else "", 9)
            for x, width, cell in zip(edges, [160, 50, 70], row):
                pdf.set_xy(x + 2, y + 2)
                pdf.cell(width - 4, heights[index] - 4, cell, border=0)
        y += heights[index]
    return _finish(pdf, path)


def make_column_ruled_table_pdf(path) -> Path:
    """A table whose columns are ruled and whose rows are not.

    Three vertical rules plus an outer frame, and exactly three
    horizontal ones: the top, under the header, and the bottom. That is
    `tes3`'s transcript, where 25 courses live inside one lattice row
    because there is no rule between any two of them.

    Row 3's course name is long enough to wrap, so the fixture also
    carries the case that separates "one line per logical row" from "one
    line per line" -- the continuation must stay in its own row's cell
    and not open a sixth row.
    """
    pdf = _new_pdf()
    pdf.add_page()
    edges = [40.0, 200.0, 250.0, 320.0]
    top, header_h, row_h = 60.0, 18.0, 16.0
    rows = [GROUND_TRUTH["column_ruled_table"]["header"]] + \
        GROUND_TRUTH["column_ruled_table"]["rows"]
    # Row 3 wraps, so it is two line-heights tall; every other row is one.
    heights = [header_h] + [row_h * (2 if index == 3 else 1)
                            for index in range(1, len(rows))]
    bottom = top + sum(heights)

    pdf.set_line_width(0.5)
    for x in edges:
        pdf.line(x, top, x, bottom)
    for y in (top, top + header_h, bottom):
        pdf.line(edges[0], y, edges[-1], y)

    y = top
    for index, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if index == 0 else "", 9)
        for x, width, cell in zip(edges, [160, 50, 70], row):
            pdf.set_xy(x + 2, y + 2)
            # `multi_cell` wraps inside the column, which is what puts a
            # continuation line in the same cell as its own row.
            pdf.multi_cell(width - 4, 12, cell, border=0, align="L")
        y += heights[index]
    return _finish(pdf, path)


def make_bold_prefix_table_pdf(path) -> Path:
    """Same shape and content as `borderless_table` -- a legitimate 4x4
    stream table -- except the first column's three body-row words each
    carry a two-character BOLD prefix with no gap before the regular
    remainder: "Wi" + "dget", "Ga" + "dget", "Sp" + "rocket". `pdf.write()`
    (not `pdf.cell()`) draws the two runs back to back at the same
    baseline, exactly as a source document bolds part of a word.

    This reproduces pdfplumber's word-splitting-on-extra_attrs artefact:
    `extract_words(extra_attrs=["fontname", "size"])` starts a new word
    wherever fontname changes, so "Widget" arrives as page words "Wi" and
    "dget" -- neither of which is the table cell's own text (extract_table
    reads it, correctly, as the intact "Widget"). A plain
    `extract_words()` has no such boundary and reads "Widget" as one word,
    matching the cell. See `ingest/tables.py`'s `_token_reality` docstring.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Line Items", new_x="LMARGIN", new_y="NEXT")
    widths = [140, 80, 110, 110]
    y_gap = 14
    x0, y0 = 40, 70
    rows = [GROUND_TRUTH["bold_prefix_table"]["header"]] + \
        GROUND_TRUTH["bold_prefix_table"]["rows"]
    for r, row in enumerate(rows):
        x = x0
        for c, (width, cell) in enumerate(zip(widths, row)):
            pdf.set_xy(x, y0 + r * y_gap)
            if r == 0:
                pdf.set_font("helvetica", "B", 11)
                pdf.cell(width, y_gap, cell, border=0)
            elif c == 0:
                # Body row, first column: bold 2-char prefix, then the rest
                # of the SAME word in regular weight, with no gap between.
                prefix, rest = cell[:2], cell[2:]
                pdf.set_font("helvetica", "B", 11)
                pdf.write(y_gap, prefix)
                pdf.set_font("helvetica", "", 11)
                pdf.write(y_gap, rest)
            else:
                pdf.set_font("helvetica", "", 11)
                pdf.cell(width, y_gap, cell, border=0)
            x += width
    return _finish(pdf, path)


def make_airy_borderless_table_pdf(path) -> Path:
    """A dense borderless table with wide row pitch (20pt) that triggers
    pdfplumber's stream strategy phantom-row artifact. The large gap between
    rows causes text-based row clustering to insert entirely-blank rows
    between real ones. This fixture is used to regression-test that those
    phantom rows are filtered out after extraction.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Inventory", new_x="LMARGIN", new_y="NEXT")
    widths = [150, 80, 100]
    y_gap = 20  # Wide pitch triggers phantom rows in stream extraction
    x0, y0 = 40, 70
    rows = [GROUND_TRUTH["airy_borderless_table"]["header"]] + \
        GROUND_TRUTH["airy_borderless_table"]["rows"]
    for r, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if r == 0 else "", 11)
        x = x0
        for width, cell in zip(widths, row):
            pdf.set_xy(x, y0 + r * y_gap)
            pdf.cell(width, y_gap, cell, border=0)
            x += width
    return _finish(pdf, path)


def make_tight_ledger_pdf(path) -> Path:
    """Fix 3 regression fixture (gap-based block segmentation, textlayer
    path): real academic transcripts pack lines a fraction of a point
    apart -- sometimes with bounding boxes that even overlap slightly (see
    a reviewer's measurements on genuine documents in textlayer.py's
    BLOCK_GAP_FACTOR retirement note) -- and separate genuine sections
    with a gap dramatically smaller than the OLD line-height-derived
    threshold (14.4-16pt for a 10pt font) would ever catch. fpdf's own
    multi_cell leading is far too generous to reproduce this, so lines are
    placed by hand with set_xy/cell at a fixed row pitch, exactly like the
    existing borderless-table fixtures already do at a looser pitch.

    Round 4 fix: intra-cluster gaps now ALTERNATE between two close row
    pitches (11.55pt and 11.85pt, yielding measured line-to-line gaps of
    1.55pt and 1.85pt -- the exact texture asserted in the unit test
    test_gap_threshold_tolerates_real_document_gap_texture) instead of
    being bit-identical. A round-3 reviewer found that a perfectly uniform
    fixture makes spread == 0 by construction, which sits the
    self-calibrated threshold exactly on the median regardless of whether
    MIN_GAP_SPREAD is applied -- since _starts_new_block compares with a
    strict ">", a zero-spread cluster never splits either way, so the old
    bit-identical fixture proved nothing about the floor. Real documents
    never produce bit-identical gaps (see the module docstring's measured
    1.85pt/-2.82pt/3.92pt medians on genuine transcripts); alternating two
    close pitches is what makes this fixture -- and the integration test
    built on it -- actually exercise MIN_GAP_SPREAD. Confirmed by hand:
    removing the floor collapses the threshold onto this cluster's median
    (1.55) and both 1.85pt gaps then exceed it, fragmenting the header
    cluster.

    Two clusters of 14 and 30 lines -- same font size throughout, so
    STYLE_SIZE_TOLERANCE contributes nothing and only the gap logic is
    under test -- are separated by one enlarged gap (break_extra=10,
    measured ~11.5pt): bigger than either intra-cluster gap, but smaller
    than the old height*1.6 threshold for this font (16.0pt), so the OLD
    code swallows the whole page into one 44-line block (confirmed by
    hand before this fixture existed). The new gap-self-calibrated
    threshold must split at that one gap while leaving each cluster
    intact.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 10)
    row_h_a, row_h_b = 11.55, 11.85  # alternating pitches -> 1.55pt/1.85pt gaps
    break_extra = 10
    x0, y0 = 40, 60
    n1 = GROUND_TRUTH["tight_ledger"]["header_lines"]
    n2 = GROUND_TRUTH["tight_ledger"]["table_lines"]

    def _row_ys(y_start: float, n: int) -> list[float]:
        ys = [y_start]
        for i in range(1, n):
            ys.append(ys[-1] + (row_h_a if i % 2 else row_h_b))
        return ys

    header_ys = _row_ys(y0, n1)
    for i, y in enumerate(header_ys):
        pdf.set_xy(x0, y)
        pdf.cell(300, 11.5, f"Field {i}: value {i}", border=0)
    y1 = header_ys[-1] + row_h_a + break_extra
    table_ys = _row_ys(y1, n2)
    for i, y in enumerate(table_ys):
        pdf.set_xy(x0, y)
        pdf.cell(300, 11.5, f"Row {i} col-a col-b col-c", border=0)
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


def make_inline_bold_pdf(path) -> Path:
    """A single page with one paragraph containing bolded words mid-flow."""
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 11)
    pdf.set_xy(40, 60)
    # Use write() so text flows on the same line/wraps naturally, not multi_cell
    # which starts a new line each call. Create a long bold run that wraps,
    # so the second line starts with bold text. The buggy bold-check code would
    # break this into multiple blocks.
    pdf.write(14, "This is regular text that comes before ")
    pdf.set_font("helvetica", "B", 11)
    pdf.write(14, "important bold information that continues for a long run to force it to wrap across to a new line and more bold")
    pdf.set_font("helvetica", "", 11)
    pdf.write(14, " and then regular text again.")
    return _finish(pdf, path)


def make_tall_body_pdf(path) -> Path:
    """Fix 2 regression fixture (block-length gate, textlayer path): a
    paragraph set in an oversized font (14pt against an 11pt page
    baseline -- 14/11 = 1.27, comfortably over textlayer.HEADING_SIZE_RATIO)
    but long enough, once wrapped narrow, to run to many lines. Real
    headings are 1-3 lines; this block scores "heading" on size alone and
    must still come out "body" once the length gate lands. The first
    paragraph is plain 11pt body text, present only so the page's median
    font size (the baseline) is unambiguously 11, not skewed by the
    tall paragraph's own word count.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 11)
    body_words = " ".join(f"word{i}" for i in range(100))
    pdf.multi_cell(0, 14, body_words)
    pdf.ln(6)
    pdf.set_font("helvetica", "", 14)
    tall_words = " ".join(f"tall{i}" for i in range(24))
    # A narrow width forces many wraps despite a modest word count -- the
    # point under test is line COUNT, not raw text length.
    pdf.multi_cell(150, 18, tall_words)
    return _finish(pdf, path)


def make_wrapped_heading_pdf(path) -> Path:
    """Fix 2 regression fixture (block-length gate is not too aggressive):
    a heading long enough to wrap across two lines (e.g. a long title set
    narrow, as in a two-column layout) must still be classified "heading".
    The gate only excludes blocks longer than HEADING_MAX_LINES; it must
    not also kill a real multi-line heading.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 18)
    pdf.multi_cell(220, 22, "A Wrapped Heading That Spans Several Lines")
    pdf.ln(6)
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, "This is an ordinary body paragraph that sits at "
                   "the page baseline font size and should not itself be "
                   "read as a heading under any of these rules at all.")
    return _finish(pdf, path)


def _draw_bordered_table(pdf, x0: float, y0: float, widths: list[float],
                         rows: list[list[str]], row_height: float = 20) -> None:
    for r, row in enumerate(rows):
        pdf.set_font("helvetica", "B" if r == 0 else "", 10)
        x = x0
        for width, cell in zip(widths, row):
            pdf.set_xy(x, y0 + r * row_height)
            pdf.cell(width, row_height, cell, border=1)
            x += width


def make_side_by_side_tables_pdf(path) -> Path:
    """Two genuinely side-by-side bordered tables on one page -- see
    GROUND_TRUTH["side_by_side_tables"]'s docstring. Generation confirms:
    both tables' bboxes span y=70..150 (overlap ratio 1.0), left table
    bbox x1=200.0, right table bbox x0=300.0 -- a 100pt gutter.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Side by Side", new_x="LMARGIN", new_y="NEXT")
    truth = GROUND_TRUTH["side_by_side_tables"]
    widths = [40, 60, 60]
    _draw_bordered_table(pdf, 40, 70, widths,
                         [truth["left_header"]] + truth["left_rows"])
    _draw_bordered_table(pdf, 300, 70, widths,
                         [truth["right_header"]] + truth["right_rows"])
    return _finish(pdf, path)


def make_side_by_side_uneven_tables_pdf(path) -> Path:
    """Side-by-side tables with different row counts -- see
    GROUND_TRUTH["side_by_side_uneven_tables"]'s docstring.

    Re-measured: left bbox y = 70..150 (h 80.0, 4 rows x 20pt), right bbox
    y = 70..110 (h 40.0, 2 rows x 20pt), so the shared band is 40.0pt and
    the overlap ratio -- now measured against the TALLER table -- is
    40/80 = 0.500, not the 1.000 it scored while the ratio divided by the
    shorter table's own height. 0.500 is still above
    VERTICAL_OVERLAP_RATIO (0.4), which is the calibration point: a
    legitimately half-length side-by-side member survives while the
    summary-box false positive (0.231, see
    make_summary_box_beside_tall_table_pdf) does not. Gutter 100pt =
    0.1680 of the page width; headers identical.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Side by Side (uneven)", new_x="LMARGIN", new_y="NEXT")
    truth = GROUND_TRUTH["side_by_side_uneven_tables"]
    widths = [40, 60, 60]
    _draw_bordered_table(pdf, 40, 70, widths,
                         [truth["left_header"]] + truth["left_rows"])
    _draw_bordered_table(pdf, 300, 70, widths,
                         [truth["right_header"]] + truth["right_rows"])
    return _finish(pdf, path)


def make_stacked_tables_pdf(path) -> Path:
    """Two bordered tables on one page, clearly stacked (one well above
    the other, real vertical margin, zero vertical overlap) -- see
    GROUND_TRUTH["stacked_tables"]'s docstring. This is the false-positive
    guard for side-by-side detection: ordinary "2 tables on a page" must
    not be merged.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Stacked", new_x="LMARGIN", new_y="NEXT")
    truth = GROUND_TRUTH["stacked_tables"]
    widths = [40, 60, 60]
    _draw_bordered_table(pdf, 40, 70, widths,
                         [truth["top_header"]] + truth["top_rows"])
    _draw_bordered_table(pdf, 40, 220, widths,
                         [truth["bottom_header"]] + truth["bottom_rows"])
    return _finish(pdf, path)


_SEJAJAR_WIDTHS = [26, 150, 28, 30]  # 234pt total, per member
_SEJAJAR_LEFT_X = 40.0
_SEJAJAR_GUTTER = 14.5
_SEJAJAR_RIGHT_X = _SEJAJAR_LEFT_X + sum(_SEJAJAR_WIDTHS) + _SEJAJAR_GUTTER


# --- Welded panels: two side-by-side panels sharing ONE border -----------
#
# The "sejajar" fixtures above leave a gutter between the two halves, so
# lattice returns two tables and `detect_adjacent` links them. A real KHS
# transcript (`example_input/tes.pdf`) draws its halves with NO gutter --
# the left panel's right border IS the right panel's left border -- and
# lattice returns ONE welded grid whose rows are the union of both panels'
# row bands. See ingest/tables.py._split_repeated_panels.
_WELD_LEFT_X = 40.0
_WELD_RIGHT_X = _WELD_LEFT_X + sum(_SEJAJAR_WIDTHS)  # zero gutter: 274.0
_WELD_TOP = 70.0
_WELD_ROW = 20.0


def _draw_panel(pdf, x0: float, y0: float, widths: list[float],
                rows: list[list[str]], heights: list[float]) -> None:
    """`_draw_bordered_table` with a per-row height, so one panel can print
    a two-line row where the other prints two one-line rows."""
    y = y0
    for index, (row, height) in enumerate(zip(rows, heights)):
        pdf.set_font("helvetica", "B" if index == 0 else "", 9)
        x = x0
        for width, cell in zip(widths, row):
            pdf.set_xy(x, y)
            pdf.cell(width, height, cell, border=1)
            x += width
        y += height


def _welded_panels(path, right_heights, spanning_row=None) -> Path:
    truth = GROUND_TRUTH["welded_panels"]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Transkrip Akademik", new_x="LMARGIN", new_y="NEXT")
    left = [truth["header"]] + truth["left_rows"]
    right = [truth["header"]] + truth["right_rows"][:len(right_heights) - 1]
    _draw_panel(pdf, _WELD_LEFT_X, _WELD_TOP, _SEJAJAR_WIDTHS, left,
                [_WELD_ROW] * len(left))
    _draw_panel(pdf, _WELD_RIGHT_X, _WELD_TOP, _SEJAJAR_WIDTHS, right,
                right_heights)
    if spanning_row is not None:
        bottom = _WELD_TOP + _WELD_ROW * len(left)
        pdf.set_font("helvetica", "B", 9)
        pdf.set_xy(_WELD_LEFT_X, bottom)
        pdf.cell(sum(_SEJAJAR_WIDTHS) * 2, _WELD_ROW, spanning_row, border=1)
    return _finish(pdf, path)


def make_welded_panels_pdf(path) -> Path:
    """The defect shape: two panels sharing one border whose rows DISAGREE
    -- the right panel prints its first course over two line-heights while
    the left prints two courses there.

    Generation confirms: one lattice table at bbox (40, 70, 508, 210), 8
    columns, 7 row bands; the right panel's cells are None across the whole
    of band y=110..130, which is the band it never starts a row in. Both
    panels are 234.0pt wide and share the border at x=274.0 -- gutter 0.0,
    so `is_adjacent` can never see this pair.
    """
    return _welded_panels(path, [_WELD_ROW, _WELD_ROW * 2] + [_WELD_ROW] * 4)


def make_welded_panels_even_pdf(path) -> Path:
    """The negative case: the same shared-border layout with both panels on
    ONE row cadence. The grid is welded and its header still repeats, but
    no band is blank in either panel -- the halves really are one grid's
    rows, and splitting them would buy nothing.

    Generation confirms: one lattice table, 8 columns, 7 row bands, every
    band carrying cells on both sides.
    """
    return _welded_panels(path, [_WELD_ROW] * 7)


def make_welded_panels_spanning_row_pdf(path) -> Path:
    """The other negative case: panels that disagree on their rows, but
    with a summary row ruled across the WHOLE width underneath. That cell
    crosses the panel boundary, which means the halves are ruled into each
    other and are one table after all.

    Generation confirms: the same 8-column welded grid as
    make_welded_panels_pdf plus a final band y=210..230 holding one cell
    from x=40 to x=508, straddling the x=274 boundary.
    """
    return _welded_panels(
        path, [_WELD_ROW, _WELD_ROW * 2] + [_WELD_ROW] * 4,
        spanning_row="Jumlah SKS 148 IPK 3,49")


def make_real_sejajar_geometry_pdf(path) -> Path:
    """Synthetic replica of the real "sejajar" document's measured geometry
    -- see GROUND_TRUTH["real_sejajar_geometry"] for the source numbers and
    for why the real PDF itself cannot be committed.

    Generation confirms: left bbox x1 = 274.0, right bbox x0 = 288.5 (a
    14.5pt gutter, matching the real document's 14.50pt, = 0.0244 of the
    595.28pt A4 page width); both members share top y = 70.0; left height
    528.0 (33 rows), right height 512.0 (32 rows), so vertical overlap
    against the taller member is 512/528 = 0.970 -- the real document's
    ratio to three decimals.
    """
    truth = GROUND_TRUTH["real_sejajar_geometry"]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Kartu Hasil Studi", new_x="LMARGIN", new_y="NEXT")
    _draw_bordered_table(pdf, _SEJAJAR_LEFT_X, 70, _SEJAJAR_WIDTHS,
                         [truth["header"]] + truth["left_rows"],
                         row_height=16)
    _draw_bordered_table(pdf, _SEJAJAR_RIGHT_X, 70, _SEJAJAR_WIDTHS,
                         [truth["header"]] + truth["right_rows"],
                         row_height=16)
    return _finish(pdf, path)


def make_summary_box_beside_tall_table_pdf(path) -> Path:
    """F1's adversarial case at the REAL document's gutter: a tall
    4-column grade list with a short, unrelated 2-column summary box beside
    its top -- see GROUND_TRUTH["summary_box_beside_tall_table"].

    Generation confirms: the same 14.5pt gutter as
    make_real_sejajar_geometry_pdf (so the gutter signal passes and cannot
    be what saves this case), a shared top edge y = 70.0, left height 260.0
    (13 rows x 20pt) against right height 60.0 (3 rows x 20pt) -- vertical
    overlap against the taller member 60/260 = 0.231, below
    VERTICAL_OVERLAP_RATIO. The column counts differ too (4 vs 2), so both
    of the non-gutter signals independently reject it.
    """
    truth = GROUND_TRUTH["summary_box_beside_tall_table"]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Transkrip dengan Ringkasan", new_x="LMARGIN", new_y="NEXT")
    _draw_bordered_table(pdf, _SEJAJAR_LEFT_X, 70, _SEJAJAR_WIDTHS,
                         [truth["course_header"]] + truth["course_rows"])
    _draw_bordered_table(pdf, _SEJAJAR_RIGHT_X, 70, [80, 60],
                         [truth["summary_header"]] + truth["summary_rows"])
    return _finish(pdf, path)


def make_grade_legend_beside_courses_pdf(path) -> Path:
    """N2's first adversarial case: a 4-column grade-scale legend beside a
    4-column course list, at the real document's own gutter -- see
    GROUND_TRUTH["grade_legend_beside_courses"].

    Generation confirms: the same 14.5pt gutter as
    make_real_sejajar_geometry_pdf (0.0244 of the 595.28pt A4 width), a
    shared top edge y = 70.0, left height 240.0 (12 rows x 20pt) against
    right height 160.0 (8 rows x 20pt) -- vertical overlap 160/240 = 0.667
    against the taller member, comfortably ABOVE VERTICAL_OVERLAP_RATIO --
    and identical column counts (4 and 4). Every signal except the header
    text passes, which is exactly the point: only comparing the header text
    keeps this apart.
    """
    truth = GROUND_TRUTH["grade_legend_beside_courses"]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Transkrip dengan Skala Nilai", new_x="LMARGIN",
             new_y="NEXT")
    _draw_bordered_table(pdf, _SEJAJAR_LEFT_X, 70, _SEJAJAR_WIDTHS,
                         [truth["course_header"]] + truth["course_rows"])
    _draw_bordered_table(pdf, _SEJAJAR_RIGHT_X, 70, [50, 40, 44, 100],
                         [truth["legend_header"]] + truth["legend_rows"])
    return _finish(pdf, path)


def make_semester_summary_beside_courses_pdf(path) -> Path:
    """N2's second adversarial case: a 4-column per-semester summary beside
    a 4-column course list -- see
    GROUND_TRUTH["semester_summary_beside_courses"].

    Generation confirms: the same 14.5pt gutter, a shared top edge y = 70.0,
    left height 240.0 (12 rows x 20pt) against right height 140.0 (7 rows x
    20pt) -- vertical overlap 140/240 = 0.583 against the taller member,
    above VERTICAL_OVERLAP_RATIO -- and identical column counts (4 and 4).
    """
    truth = GROUND_TRUTH["semester_summary_beside_courses"]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Transkrip dengan Rekap Semester", new_x="LMARGIN",
             new_y="NEXT")
    _draw_bordered_table(pdf, _SEJAJAR_LEFT_X, 70, _SEJAJAR_WIDTHS,
                         [truth["course_header"]] + truth["course_rows"])
    _draw_bordered_table(pdf, _SEJAJAR_RIGHT_X, 70, [60, 40, 44, 44],
                         [truth["summary_header"]] + truth["summary_rows"])
    return _finish(pdf, path)


def make_two_key_value_boxes_pdf(path) -> Path:
    """N2's third adversarial case: two unrelated 2-column key/value boxes
    of identical height, side by side -- see
    GROUND_TRUTH["two_key_value_boxes"].

    Generation confirms: the same 14.5pt gutter, both boxes spanning
    y = 70..150 -- a perfect 1.000 vertical overlap -- and identical column
    counts (2 and 2). Geometry cannot tell this apart from a real sejajar
    pair at all; only the header text can.
    """
    truth = GROUND_TRUTH["two_key_value_boxes"]
    widths = [90, 90]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Dua Kotak", new_x="LMARGIN", new_y="NEXT")
    _draw_bordered_table(pdf, _SEJAJAR_LEFT_X, 70, widths,
                         [truth["left_header"]] + truth["left_rows"])
    _draw_bordered_table(pdf, _SEJAJAR_LEFT_X + sum(widths) + _SEJAJAR_GUTTER,
                         70, widths,
                         [truth["right_header"]] + truth["right_rows"])
    return _finish(pdf, path)


def make_stacked_then_continued_pdf(path, *, same_cols: bool = True) -> Path:
    """N1's regression shape: page 1 holds two VERTICALLY STACKED tables and
    page 2 holds a header-less continuation of the BOTTOM one -- see
    GROUND_TRUTH["stacked_then_continued"] for why each variant fails
    differently.

    `same_cols=True` gives both page-1 tables 4 columns (the wrong parent is
    then accepted silently); `same_cols=False` makes the bottom table
    3-column (the wrong parent is then rejected and the continuation is lost
    altogether).

    Generation confirms: both page-1 tables sit at x0 = 40.0 -- the SAME x0,
    which is what makes "nearest x0" tie -- with the top table spanning
    y = 70..130 and the bottom one y = 320..380 (zero vertical overlap, so
    they are never mistaken for a side-by-side pair and no `adjacent` link
    is set). Page 2's single table sits at x0 = 40.0, bbox top y = 60.0 =
    ratio 0.071 of the 841.89pt A4 page, under PAGE_TOP_RATIO (0.15), so it
    qualifies as a continuation.
    """
    truth = GROUND_TRUTH["stacked_then_continued"]
    wide = [50, 150, 40, 60]
    narrow = [50, 190, 60]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Halaman Satu", new_x="LMARGIN", new_y="NEXT")
    _draw_bordered_table(pdf, 40.0, 70, wide,
                         [truth["course_header"]] + truth["course_rows"])
    if same_cols:
        bottom_widths, bottom = wide, ([truth["activity_header"]]
                                       + truth["activity_rows"])
        page2 = truth["activity_page2"]
    else:
        bottom_widths, bottom = narrow, ([truth["narrow_header"]]
                                         + truth["narrow_rows"])
        page2 = truth["narrow_page2"]
    _draw_bordered_table(pdf, 40.0, 320, bottom_widths, bottom)
    pdf.add_page()
    # No heading and no repeated header row: a plain carry-on of the BOTTOM
    # table.
    _draw_bordered_table(pdf, 40.0, 60, bottom_widths, page2)
    return _finish(pdf, path)


def make_side_by_side_continued_pdf(path) -> Path:
    """Two side-by-side tables on page 1 that BOTH carry on onto page 2 with
    no repeated header -- see GROUND_TRUTH["side_by_side_continued"].

    Generation confirms: page 1's members sit at x0 40.0 / 300.0 sharing the
    y=70..130 band (100pt gutter, overlap 1.0); page 2's two tables sit at
    the same x0 40.0 / 300.0, bbox top y = 60.0 = ratio 0.071 of the
    841.89pt A4 page -- under PAGE_TOP_RATIO (0.15), so both qualify as
    continuations, and their horizontal positions are what identify WHICH
    page-1 member each one continues.
    """
    truth = GROUND_TRUTH["side_by_side_continued"]
    widths = [40, 60, 60]
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 20, "Sejajar Page 1", new_x="LMARGIN", new_y="NEXT")
    _draw_bordered_table(pdf, 40, 70, widths,
                         [truth["header"]] + truth["left_page1"])
    _draw_bordered_table(pdf, 300, 70, widths,
                         [truth["header"]] + truth["right_page1"])
    pdf.add_page()
    # No heading and no repeated header row on page 2, mirroring a real
    # document that simply carries both columns on.
    _draw_bordered_table(pdf, 40, 60, widths, truth["left_page2"])
    _draw_bordered_table(pdf, 300, 60, widths, truth["right_page2"])
    return _finish(pdf, path)


def make_landscape_pdf(path) -> Path:
    """A single page wider than it is tall -- mirrors a real landscape-
    oriented source document (e.g. an ijazah certificate). Used to prove
    to_docx sets the produced section to landscape and swaps page
    width/height, since python-docx's `orientation` property alone is only
    a hint flag and does not itself resize the page.
    """
    pdf = FPDF(orientation="L", unit="pt", format="A4")
    pdf.set_auto_page_break(auto=True, margin=40)
    pdf.add_page()
    truth = GROUND_TRUTH["landscape_page"]
    pdf.set_font("helvetica", "B", 18)
    pdf.cell(0, 24, truth["heading"], new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.multi_cell(0, 14, truth["body"])
    return _finish(pdf, path)


def make_ruled_page_pdf(path) -> Path:
    """A page whose rules are drawn as MANY short strokes, plus one box,
    plus a masthead-style DOUBLE rule drawn one half as a curve and the
    other as a thin filled rect.

    Deliberately fragmented: a real document's lattice arrives as thousands
    of two-point segments, and merge_collinear is the piece most likely to
    regress, so the fixture must exercise it rather than hand it whole
    rules. Also carries one box-shaped rect, which must NOT become a rule.

    The double rule at the bottom mirrors the reference document's masthead
    exactly, and each half arrives through a different pdfplumber
    collection:

      - a flat bezier at y=278, which pdfplumber reports in `page.curves`
        (not `page.lines`), matching the real masthead's upper rule at
        y=175.75. Reading only lines and rects lost this half entirely.
      - a THIN filled rect at y=280, which arrives in `page.rects` and MUST
        be reclassified into a rule via extract_graphics's
        `orientation(...) is not None` branch, matching the real masthead's
        lower rule (measured there as a 1.42pt-tall rect, not a stroke).

    The two sit 2.6pt apart -- comfortably past graphics.AXIS_TOL, as the
    real pair's 2.84pt is -- so they must stay TWO rules, never merge into
    one. Both are well clear of the y=120 stroke rule and the box at
    (340, 120).
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 12)
    pdf.cell(0, 20, "Ruled Page", new_x="LMARGIN", new_y="NEXT")
    pdf.set_line_width(0.6)
    for x in range(60, 300, 4):          # one horizontal rule, 60 strokes
        pdf.line(x, 120, x + 4, 120)
    for y in range(140, 260, 4):         # one vertical rule, 30 strokes
        pdf.line(60, y, 60, y + 4)
    pdf.rect(340, 120, 120, 80)          # a box, not a rule
    # A flat cubic bezier: a genuine `page.curves` object, not a line.
    pdf.bezier([(60, 278), (140, 278), (220, 278), (300, 278)])
    pdf.rect(60, 280, 240, 1.2, style="F")  # a thin filled rect -> a rule
    return _finish(pdf, path)


def make_form_header_table_pdf(path) -> Path:
    """A form header ruled INSIDE the box of the grid below it.

    `tes6` page 1's shape, at a size whose numbers can be checked by
    hand. The band's rows are ruled top and bottom and at the outer
    edges only -- no vertical rule runs between their fields -- so
    pdfplumber's lattice strategy hands each of them back as ONE cell
    spanning the whole table, and every consumer reads a run-together
    line. The fields are left-aligned across all three rows, which is the
    evidence `_band_column_edges` reads.

    PAGE 2 is the counter-case and must NOT split: the same three-row
    spanning band over the same grid, but each row is one label/value
    pair of its own length, so the rows agree on where they start and
    nowhere else -- `tes3` page 2's totals band.
    """
    pdf = _new_pdf()
    xs = (40.0, 120.0, 260.0, 400.0)
    band_h, header_h, row_h = 18.0, 18.0, 16.0

    def _grid(band_rows, field_x):
        pdf.add_page()
        pdf.set_line_width(0.6)
        band_top = 80.0
        grid_top = band_top + band_h * len(band_rows)
        grid = [["Kode", "Nama", "Nilai"],
                ["A1", "Satu", "90"],
                ["A2", "Dua", "85"]]
        ys = [grid_top + index * (header_h if index == 0 else row_h)
              for index in range(len(grid) + 1)]
        bottom = ys[-1]
        # Horizontal rules across the band AND the grid; vertical rules
        # only at the outer edges through the band, full lattice below.
        for index in range(len(band_rows) + 1):
            y = band_top + index * band_h
            pdf.line(xs[0], y, xs[-1], y)
        for y in ys:
            pdf.line(xs[0], y, xs[-1], y)
        for x in xs:
            pdf.line(x, grid_top, x, bottom)
        for x in (xs[0], xs[-1]):
            pdf.line(x, band_top, x, grid_top)

        pdf.set_font("helvetica", "", 9)
        for index, fields in enumerate(band_rows):
            y = band_top + index * band_h + 5
            for x, text in zip([xs[0] + 4] + list(field_x), fields):
                pdf.set_xy(x, y)
                pdf.cell(0, 10, text)
        for r, row in enumerate(grid):
            for c, value in enumerate(row):
                pdf.set_xy(xs[c] + 4, ys[r] + 5)
                pdf.cell(0, 10, value)

    _grid([("Nomor Induk", ": 101007", "Nomor PIN", ": 5420120"),
           ("Jurusan", ": Pertanian", "Nama", ": Joel Denesik"),
           ("Program", ": STRATA 1", "Program Studi", ": Agribisnis")],
          field_x=(150.0, 260.0, 340.0))
    _grid([("Jumlah Bobot Kredit (SKS) : 144",),
           ("Jumlah (Kredit x Angka) : 525.3",),
           ("JUDUL :",)],
          field_x=())
    return _finish(pdf, path)


def make_stroked_lattice_pdf(path) -> Path:
    """A 3x3 table whose grid is drawn as real LINE STROKES.

    Exists because every other table fixture draws its lattice through
    `cell(border=1)`, which fpdf2 emits as one rect per cell -- so ingest
    records boxes, `_cell_border` (which inspects rules only) consumes
    nothing, and the table op's `borders` come out empty. That shape
    cannot exercise rule suppression at all.

    The real documents are the other way round: `dp_tes` page 1 carries 52
    rules of which 50 are cell borders. This fixture reproduces that shape
    at a size whose numbers can be checked by hand -- 4 horizontal strokes
    and 4 vertical, one per grid line, drawn whole rather than fragmented
    (`make_ruled_page_pdf` is the fixture that exercises merge_collinear).

    Text is placed with `set_xy` + `cell` INSIDE the grid so pdfplumber's
    lattice strategy finds a cell for each of the 9 positions; the words
    are then excluded from the prose stream, leaving the page a single
    `role == "table"` block and no `run` ops.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 10)
    pdf.set_line_width(0.6)
    xs = (60.0, 180.0, 300.0, 420.0)
    ys = (100.0, 124.0, 148.0, 172.0)
    for y in ys:
        pdf.line(xs[0], y, xs[-1], y)
    for x in xs:
        pdf.line(x, ys[0], x, ys[-1])
    data = [["Kode", "Nama", "Nilai"],
            ["A1", "Satu", "90"],
            ["A2", "Dua", "85"]]
    for r, row in enumerate(data):
        for c, value in enumerate(row):
            pdf.set_xy(xs[c] + 4, ys[r] + 6)
            pdf.cell(0, 12, value)
    return _finish(pdf, path)


def make_annot_image_pdf(path) -> Path:
    """An image reachable ONLY through an annotation appearance stream.

    Models the real failure exactly: a university seal placed as a /Screen
    annotation, which pikepdf's page-level image walk cannot see. Built by
    making an ordinary image PDF, then moving the image XObject out of page
    resources and into an annotation's appearance stream.
    """
    import pikepdf
    from PIL import Image

    png = Path(path).with_suffix(".fixture.png")
    Image.new("RGB", (64, 48), (200, 40, 40)).save(png)
    staging = Path(path).with_suffix(".staging.pdf")
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 12)
    pdf.cell(0, 20, "Sealed Document", new_x="LMARGIN", new_y="NEXT")
    pdf.image(str(png), x=40, y=90, w=64)
    _finish(pdf, staging)

    with pikepdf.open(staging) as src:
        page = src.pages[0]
        xobjects = page.obj["/Resources"]["/XObject"]
        key = list(xobjects.keys())[0]
        image = xobjects[key]
        del xobjects[key]

        form = pikepdf.Stream(src, b"q 56 0 0 52 0 0 cm /Img Do Q")
        form.Type = pikepdf.Name("/XObject")
        form.Subtype = pikepdf.Name("/Form")
        form.FormType = 1
        form.BBox = pikepdf.Array([0, 0, 56, 52])
        form.Resources = pikepdf.Dictionary(
            XObject=pikepdf.Dictionary(Img=image))

        annot = pikepdf.Dictionary(
            Type=pikepdf.Name("/Annot"),
            Subtype=pikepdf.Name("/Screen"),
            Rect=pikepdf.Array([100, 700, 156, 752]),
            F=4,
            AP=pikepdf.Dictionary(N=form))
        page.obj["/Annots"] = pikepdf.Array([src.make_indirect(annot)])
        src.save(path)
    staging.unlink()
    return Path(path)


def make_rotated_annot_image_pdf(path) -> Path:
    """A /Rotate 90 page carrying an annotation image and a content image
    that occupy the SAME rectangle in unrotated user space.

    The point of the coincidence: pdfplumber reports the content image's
    rectangle in the page's rotated display space, which is the space every
    other bbox in a docpack lives in, so it is free ground truth. An
    annotation `/Rect`, by contrast, is written in UNROTATED user space.
    Set the two to the same rectangle and a correct conversion must produce
    two identical bboxes; a naive flip against the page height produces two
    different ones and nothing else on the page would notice.

    The annotation's image XObject is built by hand rather than moved out of
    page resources, so the content image can stay where it is and still be
    reported.
    """
    import pikepdf
    from PIL import Image

    png = Path(path).with_suffix(".fixture.png")
    Image.new("RGB", (64, 48), (200, 40, 40)).save(png)
    staging = Path(path).with_suffix(".staging.pdf")
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 12)
    pdf.cell(0, 20, "Rotated Seal", new_x="LMARGIN", new_y="NEXT")
    pdf.image(str(png), x=40, y=90, w=56, h=52)
    _finish(pdf, staging)

    with pikepdf.open(staging) as src:
        page = src.pages[0]
        page.obj["/Rotate"] = 90
        height = float(page.obj["/MediaBox"][3])
        # The content image's own rectangle, bottom-up: fpdf placed it
        # top-down at y=90..142 on this mediabox.
        rect = [40, height - 142, 96, height - 90]

        # A 2x2 uncompressed RGB image, built here so that nothing has to be
        # taken out of page resources.
        seal = pikepdf.Stream(src, bytes([0, 160, 0] * 4))
        seal.Type = pikepdf.Name("/XObject")
        seal.Subtype = pikepdf.Name("/Image")
        seal.Width = 2
        seal.Height = 2
        seal.ColorSpace = pikepdf.Name("/DeviceRGB")
        seal.BitsPerComponent = 8

        form = pikepdf.Stream(src, b"q 56 0 0 52 0 0 cm /Img Do Q")
        form.Type = pikepdf.Name("/XObject")
        form.Subtype = pikepdf.Name("/Form")
        form.FormType = 1
        form.BBox = pikepdf.Array([0, 0, 56, 52])
        form.Resources = pikepdf.Dictionary(
            XObject=pikepdf.Dictionary(Img=seal))

        annot = pikepdf.Dictionary(
            Type=pikepdf.Name("/Annot"),
            Subtype=pikepdf.Name("/Screen"),
            Rect=pikepdf.Array(rect),
            F=4,
            AP=pikepdf.Dictionary(N=form))
        page.obj["/Annots"] = pikepdf.Array([src.make_indirect(annot)])
        src.save(path)
    staging.unlink()
    return Path(path)


def make_pattern_image_pdf(path) -> Path:
    """A logo painted through a TILING PATTERN, plus two control rects.

    Models `tes10` exactly. Its crest is not an image the page places: the
    page's `/XObject` dict is empty, its content stream has no `Do` and no
    inline `BI`, and what draws the logo is a plain `re f` whose fill
    colourspace is `/Pattern`. The raster lives in the pattern's OWN
    resource dictionary, one level below anything that walks the page's,
    so every image source missed it and the rect arrived as an invisible
    box -- a university logo absent from every converter's output.

    Three rects, so one fixture pins the whole rule:

    * `/P1`, a PatternType 1 tiling pattern painting a green image. This
      one must become a page IMAGE at the rect's own bbox, and must NOT
      also remain a box.
    * a flat blue rect, the ordinary case that must stay exactly as it is
      today -- a box with its own hex fill.
    * `/P2`, a PatternType 2 SHADING pattern. There is no raster in a
      gradient, so this must keep today's behaviour (an inert box with
      `fill: None`) rather than being guessed at or raising.

    The content stream is appended rather than authored from scratch so
    fpdf2 still supplies the page, its text and its metadata pinning.
    """
    import pikepdf
    from PIL import Image

    png = Path(path).with_suffix(".fixture.png")
    Image.new("RGB", (32, 32), (0, 150, 60)).save(png)
    staging = Path(path).with_suffix(".staging.pdf")
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 12)
    pdf.cell(0, 20, "Patterned Letterhead", new_x="LMARGIN", new_y="NEXT")
    # Placed only so fpdf2 embeds the raster; it is moved into the pattern
    # below and the operator that draws it here is left behind with it.
    pdf.image(str(png), x=40, y=600, w=32, h=32)
    _finish(pdf, staging)

    with pikepdf.open(staging) as src:
        page = src.pages[0]
        xobjects = page.obj["/Resources"]["/XObject"]
        key = list(xobjects.keys())[0]
        image = xobjects[key]
        del xobjects[key]

        # The tiling pattern: its content stream scales the image over the
        # tile, and its /Matrix puts the tile where the rect is.
        tile = pikepdf.Stream(src, b"76 0 0 74 0 0 cm /X1 Do\n")
        tile.Type = pikepdf.Name("/Pattern")
        tile.PatternType = 1
        tile.PaintType = 1
        tile.TilingType = 1
        tile.BBox = pikepdf.Array([0, 0, 76, 74])
        tile.XStep = 76
        tile.YStep = 74
        tile.Matrix = pikepdf.Array([1, 0, 0, 1, 60, 750])
        tile.Resources = pikepdf.Dictionary(
            XObject=pikepdf.Dictionary(X1=image))

        shading = pikepdf.Dictionary(
            Type=pikepdf.Name("/Pattern"),
            PatternType=2,
            Shading=pikepdf.Dictionary(
                ShadingType=2,
                ColorSpace=pikepdf.Name("/DeviceRGB"),
                Coords=pikepdf.Array([300, 700, 360, 700]),
                Function=pikepdf.Dictionary(
                    FunctionType=2, Domain=pikepdf.Array([0, 1]),
                    C0=pikepdf.Array([1, 0, 0]), C1=pikepdf.Array([0, 0, 1]),
                    N=1),
                Extend=pikepdf.Array([True, True])))

        page.obj["/Resources"]["/Pattern"] = pikepdf.Dictionary(
            P1=src.make_indirect(tile), P2=src.make_indirect(shading))
        page.contents_add(pikepdf.Stream(src, (
            # The logo, painted through the tiling pattern.
            b"q /Pattern cs /P1 scn 60 750 76 74 re f Q\n"
            # An ordinary flat fill, which must be untouched by any of this.
            b"q 0 0 1 rg 200 640 50 40 re f Q\n"
            # A gradient, which has no raster to extract.
            b"q /Pattern cs /P2 scn 300 640 60 40 re f Q\n")))
        src.save(path)
    staging.unlink()
    return Path(path)


def make_crossed_image_names_pdf(path) -> Path:
    """Two content images whose RESOURCE order is the reverse of their
    PLACEMENT order.

    `page.get_images()` (pikepdf) walks the resource dictionary; pdfplumber
    lists images in content-stream placement order. Those two orders
    coincide by convention, never by rule, and an equal-count check cannot
    tell them apart -- two images crossed like this pass it and then receive
    each other's rectangles. Pairing on the XObject name is exact.

    Built by swapping the two `/XObject` entries AND the two `Do` operands,
    which together render identically to the unswapped page: the geometry is
    untouched and only the naming is crossed.
    """
    import pikepdf
    from PIL import Image

    top_png = Path(path).with_suffix(".top.png")
    low_png = Path(path).with_suffix(".low.png")
    Image.new("RGB", (64, 48), (200, 40, 40)).save(top_png)
    Image.new("RGB", (100, 20), (40, 40, 200)).save(low_png)
    staging = Path(path).with_suffix(".staging.pdf")
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 12)
    pdf.cell(0, 20, "Two Figures", new_x="LMARGIN", new_y="NEXT")
    pdf.image(str(top_png), x=40, y=90, w=56, h=52)     # -> /I1, placed 1st
    pdf.image(str(low_png), x=40, y=400, w=100, h=20)   # -> /I2, placed 2nd
    _finish(pdf, staging)

    with pikepdf.open(staging) as src:
        page = src.pages[0]
        xobjects = page.obj["/Resources"]["/XObject"]
        first, second = xobjects["/I1"], xobjects["/I2"]
        xobjects["/I1"], xobjects["/I2"] = second, first
        stream = page.obj["/Contents"].read_bytes()
        stream = (stream.replace(b"/I1 Do", b"/IX Do")
                        .replace(b"/I2 Do", b"/I1 Do")
                        .replace(b"/IX Do", b"/I2 Do"))
        page.obj["/Contents"] = src.make_indirect(pikepdf.Stream(src, stream))
        src.save(path)
    staging.unlink()
    return Path(path)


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


def make_boxed_heading_pdf(path) -> Path:
    """A heading with a full-width rule under it, and a box around one
    paragraph -- the two decoration shapes the converter must recognise.

    A second body paragraph, below and outside the box, is included
    purely so `text_column` has the two body blocks it requires to return
    a real column. With only one body block, `text_column` returns None
    and `classify_decorations` never even tests the rule against the
    heading -- the underline path would go completely unexercised by this
    fixture."""
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 16)
    pdf.cell(0, 24, "Annual Statement", new_x="LMARGIN", new_y="NEXT")
    pdf.set_line_width(1.2)
    pdf.line(30, 60, 560, 60)
    pdf.set_font("helvetica", "", 11)
    pdf.set_xy(40, 120)
    pdf.cell(0, 18, "Total payable on receipt", new_x="LMARGIN", new_y="NEXT")
    pdf.set_line_width(0.6)
    pdf.rect(30, 110, 530, 40)
    pdf.set_xy(40, 170)
    pdf.cell(0, 18, "Account: 123456", new_x="LMARGIN", new_y="NEXT")
    return _finish(pdf, path)


def make_photo_placeholder_box_pdf(path) -> Path:
    """Key/value text on the left, an EMPTY stroked rectangle to its
    right -- the photo placeholder shape `example_input/tes2.pdf`
    carries at `[476.22, 192.76, 561.26, 306.14]`.

    The box encloses no text at all, which is exactly why the converter
    used to drop it: decorations attach to blocks, and this one has no
    block to attach to. It also sits clear of the text column, so it
    cannot be rendered anywhere in the flow without a container that
    holds the two side by side.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 11)
    for index, (label, value) in enumerate((("Name", "Alice"),
                                             ("Role", "Engineer"),
                                             ("Team", "Platform"))):
        pdf.set_xy(40, 120 + index * 20)
        pdf.cell(120, 14, label)
        pdf.set_xy(170, 120 + index * 20)
        pdf.cell(10, 14, ":")
        pdf.set_xy(200, 120 + index * 20)
        pdf.cell(120, 14, value)
    pdf.set_line_width(0.6)
    pdf.rect(420, 115, 90, 110)
    return _finish(pdf, path)


def make_boxed_pair_pdf(path) -> Path:
    """Two boxed headings side by side and a portrait photo frame around
    a two-line placeholder -- `example_input/tes5.pdf` page 2's three
    single-block boxes, at their measured geometry:

        box [ 25.5, 160.0, 294.8, 174.2] around 'Prestasi Akademik ...'
        box [297.6, 160.0, 578.3, 174.2] around 'Keterangan Nilai ...'
        box [258.0, 310.0, 331.7, 406.4] around 'Foto / 3x4'

    Each box encloses exactly ONE block, which is the shape the converter
    used to draw as a paragraph border spanning the whole column: the two
    headings came out in one wide frame with a stray divider, and the
    photo frame as a column-wide strip two lines tall.

    The boxed text is 8pt against 10pt body text so ingest's size rule
    keeps each boxed block on its own; the body lines start at x 25.5,
    level with the first box, and a page number ends at x 578.3, level
    with the second, so neither page margin clips a frame.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_line_width(0.57)
    pdf.set_font("helvetica", "B", 8)
    pdf.rect(25.5, 160.0, 269.3, 14.2)
    pdf.text(113.4, 170.0, "Prestasi Akademik / Academic Achievement")
    pdf.rect(297.6, 160.0, 280.7, 14.2)
    pdf.text(405.4, 170.0, "Keterangan Nilai / Degree Information")
    pdf.set_font("helvetica", "", 10)
    for index, (left, right) in enumerate((
            ("Total credits earned 131", "Grade A is 4 points"),
            ("Cumulative index 2.93", "Grade B is 3 points"),
            ("Predicate satisfactory", "Grade C is 2 points"),
            ("Thesis title on record", "Grade D is 1 point"))):
        pdf.text(25.5, 195.0 + 12.0 * index, left)
        pdf.text(405.4, 195.0 + 12.0 * index, right)
    pdf.text(60.0, 290.0, "Approved by the Rector")
    pdf.text(420.0, 290.0, "Pekanbaru, 07 October 2021")
    pdf.set_font("helvetica", "B", 8)
    pdf.rect(258.0, 310.0, 73.7, 96.4)
    pdf.text(287.0, 359.0, "Foto")
    pdf.text(289.0, 368.0, "3x4")
    pdf.set_font("helvetica", "", 10)
    pdf.text(60.0, 430.0, "Dr. Brayan Hammes")
    pdf.text(420.0, 430.0, "Dr. Sierra Wiza")
    # A page number flush with the second box's right edge: the page's
    # right margin is measured from text, and a frame is clamped to the
    # margins, so without this the right-hand frame would lose 30pt.
    pdf.text(578.3 - pdf.get_string_width("Page 1 / 2"), 800.0, "Page 1 / 2")
    return _finish(pdf, path)


def _signature_page(pdf: FPDF, *, boxed: bool) -> None:
    """The shared body of `make_boxed_signature_pdf` and
    `make_boxless_signature_pdf`: eight tightly-set body lines, a thesis
    line, and `tes5` page 2's sign-off, with or without its photo frame.

    The body lines are not decoration. Ingest breaks blocks on a gap
    threshold self-calibrated from the page's own line gaps
    (`textlayer._gap_threshold`), and a page with only the signature on
    it has so few gaps that the 51.5pt signing gap sets the threshold
    itself and never splits: 'Rektor / Rector' and the name below it
    came back as one block. Eight 1.5pt gaps pin the threshold near
    9.5pt, where the signing gap splits and the 2pt gap between a
    label's two lines does not -- which is the texture the real
    transcript page has.
    """
    pdf.set_line_width(0.57)
    pdf.set_font("helvetica", "", 10)
    for index in range(8):
        pdf.text(28.4, 100.0 + 11.5 * index,
                 f"Course {index + 1} of the academic record, 3 credits")
    pdf.text(28.4, 296.0, "Thesis Title : Analysis of radiator failure in a "
                          "diesel engine cooling system")
    pdf.set_font("helvetica", "", 8)
    pdf.text(66.0, 335.0, "Mengetahui / Approved by")
    pdf.text(90.7, 345.0, "Rektor / Rector")
    pdf.text(414.7, 335.0, "Pekanbaru, October 07, 2021")
    pdf.text(439.4, 345.0, "Dekan / Dean")
    if boxed:
        pdf.rect(257.9, 311.8, 73.7, 96.4)
        pdf.set_font("helvetica", "B", 7)
        pdf.text(287.3, 358.5, "Foto")
        pdf.text(288.9, 367.0, "3x4")
    pdf.set_font("helvetica", "B", 8)
    pdf.text(58.5, 404.5, "Dr. Brayan Hammes III, S.S., M.Hum.")
    pdf.text(421.0, 404.5, "Dr. Dr. Sierra Wiza, M.Si.")


def make_boxed_signature_pdf(path) -> Path:
    """A two-column signature block with a portrait photo frame standing
    BETWEEN its columns -- `example_input/tes5.pdf` page 2's sign-off,
    at its measured geometry:

        'Mengetahui / Approved by'      x  66.0   labels y 328.8-346.7
          'Rektor / Rector'             x  90.7   (centred in the block)
        'Pekanbaru, October 07, 2021'   x 414.7
          'Dekan / Dean'                x 439.4
        box [257.9, 311.8, 331.6, 408.2] around 'Foto / 3x4'
        'Dr. Brayan Hammes III, ...'    x  58.5   names  y 398.2-406.2
        'Dr. Dr. Sierra Wiza, M.Si.'    x 421.0

    The box straddles both rows: its top (311.8) is above the labels'
    bottom (346.7) and its bottom (408.2) below the names' top (398.2).
    The IR reads the region as three sections (a two-column band, the
    boxed block alone, a two-column band), and rendered in sequence the
    frame stands between the rows instead of beside them, pushing the
    names its full height down. The converter must draw the three as one
    1x3 row with the frame in the middle cell.

    The thesis line above ends at y 298.1, 13.7pt clear of the box top,
    unlike `tes5` where the previous block's date line overlaps it: the
    fixture exercises the frame's own top gap (a separator) and the
    labels' 17.0pt `space_before` inside their cells, both of which the
    overlap on `tes5` forces to zero.

    The signature text is 8pt against 10pt body text so ingest's size
    rule keeps the blocks apart, and the placeholder is 7pt for the same
    reason: 'Foto' starts only 5.4pt under 'Rektor / Rector', inside the
    page's gap threshold (see `_signature_page`), so at the labels' size
    it would be read as their third line. The names are bold as in the
    source.
    """
    pdf = _new_pdf()
    pdf.add_page()
    _signature_page(pdf, boxed=True)
    return _finish(pdf, path)


def make_boxless_signature_pdf(path) -> Path:
    """`make_boxed_signature_pdf` without the photo frame: the two-column
    signature block `example_input/tes2.pdf` page 2 carries ('Dekan,' /
    'Rektor,' over the names, no box). Nothing straddles the rows, so
    the converter must leave the block on the path it took before the
    boxed frame existed, and never build a 1x3 row.
    """
    pdf = _new_pdf()
    pdf.add_page()
    _signature_page(pdf, boxed=False)
    return _finish(pdf, path)


def _placeholder_signature_page(pdf: FPDF, *, placeholder: bool) -> None:
    """The shared body of `make_placeholder_signature_pdf` and
    `make_placeholderless_signature_pdf`: `tes7` page 1 -- a landscape
    certificate with a centred body, two key/value bands, and a sign-off
    whose two columns have an unboxed photo placeholder between them,
    or nothing.

    The body's eight lines are pitched 12.5pt so the page's own gap
    threshold (`textlayer._gap_threshold`) is a line pitch: the 66.2pt
    signing gap then splits the names from their labels and the 1.5pt
    between a label's two lines does not. The right-hand key/value
    band's first value is the widest thing on the page, ending at x
    770.2 (`tes7`: 767.8), so the page's right margin is measured from
    it and the value column has no room past the column's edge.
    """
    pdf.set_font("helvetica", "", 10)
    for index, text in enumerate((
            "Dengan ini memberikan kepada ,",
            "Hereby confers upon,",
            "Lahir di Pekanbaru, 12 Mei 2000, NIK : 1471000000000000",
            "Born in Pekanbaru on 12 May 2000, Identity Number "
            "1471000000000000",
            "Program Studi Sarjana Teknik Informatika",
            "Study Program : Informatics Engineering",
            "beserta hak dan kewajiban yang melekat pada gelar tersebut.",
            "with rights and responsibilities there to pertaining.")):
        width = pdf.get_string_width(text)
        pdf.text(421.0 - width / 2.0, 165.0 + 12.5 * index, text)
    # Key/value bands with their colons in one column each, as
    # `kv_run_of` needs: labels at x 108.2 / 448.8, colons at 257.3 /
    # 625.9, values at 271.4 / 640.1, `tes7`'s own positions. The
    # right band's first value ends at 770.2, the page's widest point.
    for index, (label, value) in enumerate((
            ("Nomor Induk Mahasiswa", "2011001"),
            ("Student Number", "2011001"),
            ("Tahun Masuk", "2020"),
            ("Year of Admission", "2020"))):
        pdf.text(108.2, 393.5 + 11.3 * index, label)
        pdf.text(257.3, 393.5 + 11.3 * index, ":")
        pdf.text(271.4, 393.5 + 11.3 * index, value)
    for index, (label, value) in enumerate((
            ("Nomor SK & Tanggal Yudisium", "123/SK/R/2024 / 12 Juli 2024"),
            ("Decree Number & Date", "123/SK/R/2024 / 12 Juli 2024"),
            ("Nomor Registrasi Lulusan", "0001"),
            ("Graduate Registration Number", "0001"))):
        pdf.text(448.8, 393.5 + 11.3 * index, label)
        pdf.text(625.9, 393.5 + 11.3 * index, ":")
        pdf.text(640.1, 393.5 + 11.3 * index, value)
    # The sign-off: every line of a signing column centred on that
    # column's centre, 159.7 on the left and 645.3 on the right, as the
    # source's table cells centred them.
    def centred(centre: float, y: float, text: str) -> None:
        pdf.text(centre - pdf.get_string_width(text) / 2.0, y, text)

    pdf.set_font("helvetica", "", 12)
    centred(645.3, 458.0, "Pekanbaru, 12 Agustus 2024")
    if placeholder:
        pdf.text(294.6, 467.1, "${fotomhs}")
    centred(159.7, 471.7, "Rektor")
    centred(645.3, 471.7, "Wakil Rektor")
    pdf.set_font("helvetica", "", 10)
    centred(159.7, 484.0, "Rector")
    centred(645.3, 484.0, "Vice Rector")
    pdf.set_font("helvetica", "", 12)
    centred(159.7, 561.5, "Prof. Dr. Amir")
    centred(159.7, 575.1, "NIDK. 8800000001")
    centred(645.3, 561.5, "Dr. Budi Santoso")
    centred(645.3, 575.1, "NIDN. 0011223344")


def make_placeholder_signature_pdf(path) -> Path:
    """A two-column signature block with an UNBOXED photo placeholder
    standing between its columns -- `example_input/tes7.pdf` page 1's
    sign-off, at its measured geometry on a landscape A4 page:

        'Pekanbaru, 12 Agustus 2024'  x 567.9-722.7  y 448.5-460.5 (12pt)
        '${fotomhs}'                  x 294.6-352.0  y 457.6-469.6 (12pt)
        'Rektor' / 'Wakil Rektor'     x 142.0 / 611.3  y 462.2-474.2
        'Rector' / 'Vice Rector'      x 145.0 / 619.3  y 476.1-486.1 (10pt)
        names, two lines each         x 108.7 / 593.9  y 552.0-577.6

    The date line and the placeholder overlap each other's band by
    2.9pt and are 215.9pt apart, and ingest reads them as ONE block:
    `split_side_by_side` is what takes them apart. The IR then reads
    the band as one column of four items ('Rektor', the date line, the
    placeholder, 'Wakil Rektor'), a two-column row ('Rector' | 'Vice
    Rector') and a two-column row of names, and rendered in sequence
    'Rektor' and 'Rector' stood 34pt apart with the names on a second
    page. The converter must draw the three as one 1x3 row with the
    placeholder in the middle cell.

    Every line of a signing column is centred on that column's centre
    (159.7 on the left, 645.3 on the right; `tes7`'s are within 0.3pt
    of theirs), as the source's table cells centred them.
    """
    pdf = FPDF(orientation="L", unit="pt", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    _placeholder_signature_page(pdf, placeholder=True)
    return _finish(pdf, path)


def make_placeholderless_signature_pdf(path) -> Path:
    """`make_placeholder_signature_pdf` without the '${fotomhs}' line:
    nothing stands between the two signing columns, so the band is not
    a 1x3 frame's, and the converter must leave it on the path it took
    before -- the date line, 'Rektor' and 'Wakil Rektor' as paragraphs
    of a one-column section, then the two short two-column bands.
    """
    pdf = FPDF(orientation="L", unit="pt", format="A4")
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()
    _placeholder_signature_page(pdf, placeholder=False)
    return _finish(pdf, path)


def make_masthead_image_pdf(path) -> Path:
    """A logo-style image sitting well above the page's first text block --
    the shape C3 exists to fix.

    Models the reference document exactly: the image's own top (y=10) sits
    far above the first BLOCK's top (~y=90), and the image carries no text
    of its own so it never becomes a block at all. A margin union taken
    from blocks alone would set the top margin to the first block's top
    (~90pt), and the masthead paragraph emitted above it would then add its
    own height on top of that margin -- pushing the whole page down by the
    image's full extent. The section's top margin must come out at or
    above the image's own top instead.

    Two body paragraphs, so `text_column` has the two body blocks it
    needs to return a real column (not required for the margin assertion
    itself, but keeps this fixture reusable for alignment tests too).
    """
    from PIL import Image

    png = Path(path).with_suffix(".fixture.png")
    Image.new("RGB", (120, 56), (20, 90, 180)).save(png)
    pdf = _new_pdf()
    pdf.add_page()
    pdf.image(str(png), x=200, y=10, w=120, h=56)
    pdf.set_font("helvetica", "B", 16)
    pdf.set_xy(40, 90)
    pdf.cell(0, 24, "Annual Statement", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 11)
    pdf.set_xy(40, 130)
    pdf.cell(0, 18, "First body paragraph for the record.",
             new_x="LMARGIN", new_y="NEXT")
    pdf.set_xy(40, 160)
    pdf.cell(0, 18, "Second body paragraph for the record.",
             new_x="LMARGIN", new_y="NEXT")
    return _finish(pdf, path)


def make_letterhead_image_pdf(path) -> Path:
    """A seal printed BESIDE the institution's name, not above it.

    `tes8.pdf`'s letterhead, reduced: the seal at x 22.8-90.8, y
    57.7-127.2 with 'UNIVERSITAS PASUNDAN' at x 245.7-434.9, y 61.4-76.5
    and its address lines at x 117.6-562.9, y 87.9-121.2 -- the two text
    bands lie entirely inside the seal's, and both start a long way right
    of it. Kept to the same proportions here so the row is read for the
    same reason the real page is: the seal at x=25..95, y=58..127, the
    title and address to its right starting at x=250 and x=120.

    Deliberately NOT a variant of `make_masthead_image_pdf`: that one is
    the opposite shape (image at y=10, first block at y=90, no shared
    band at all) and its own tests pin that the stacked case keeps the
    centred-paragraph path. The two fixtures are the two sides of the
    same gate and must stay separately readable.
    """
    from PIL import Image

    png = Path(path).with_suffix(".fixture.png")
    Image.new("RGB", (140, 140), (200, 40, 40)).save(png)
    pdf = _new_pdf()
    pdf.add_page()
    pdf.image(str(png), x=25, y=58, w=70, h=69)
    pdf.set_font("helvetica", "B", 15)
    pdf.set_xy(250, 61)
    pdf.cell(190, 15, "UNIVERSITAS PASUNDAN")
    pdf.set_font("helvetica", "", 9)
    pdf.set_xy(120, 88)
    pdf.cell(440, 9, "Jl. Tamansari No.6-8, Kota Bandung, Jawa Barat")
    pdf.set_xy(120, 101)
    pdf.cell(440, 9, "Website : www.example.ac.id / Telepon : 022 4205312")
    pdf.set_font("helvetica", "B", 12)
    pdf.set_xy(233, 157)
    pdf.cell(130, 12, "KARTU HASIL STUDI")
    pdf.set_font("helvetica", "", 10)
    pdf.set_xy(20, 200)
    pdf.cell(200, 10, "SEMESTER : 2")
    pdf.set_xy(20, 215)
    pdf.cell(200, 10, "NIM : 182050404")
    return _finish(pdf, path)


def make_key_value_pdf(path) -> Path:
    """Two `label : value` regions whose colons are drawn a hair apart, plus
    a boxed one, plus a wrapped value.

    The reference transcript's shape, reduced: a multi-row block whose
    colons are exactly aligned (its biodata), and two single-row blocks
    whose colons differ by a couple of points (its JUDUL SKRIPSI and
    PREDIKAT), one of them inside a stroked rectangle wider than its text
    and one inside a rectangle only as wide as its content. Both boxes
    share the SAME left edge (x=30), as the reference document's own two
    boxes do (both at bbox[0] = 31.18) -- that shared left edge is what
    lets the two tables' label columns come out the same width in item 8's
    test; two boxes with different left edges would make that column width
    differ for a reason having nothing to do with a shared colon column.

    Text is placed with explicit `set_xy` rather than `cell`, because the
    whole point is to control where the colon lands: fpdf2's `cell` would
    put it wherever the label's width happens to end, which is the one
    thing this fixture must not do.
    """
    pdf = _new_pdf()
    pdf.add_page()
    # A wide heading, purely so its text occupies the x-band between the
    # label column and the colon column: with nothing else on this
    # otherwise-sparse page, that band would read as an empty >=18pt
    # gutter sitting inside the page's middle 60% and `_columns` would
    # split the whole page into two independent reading-order columns,
    # tearing every label away from its own colon and value before either
    # ever reaches one `line` record. The reference transcript never hits
    # this because its letterhead and its grade table already fill that
    # band; this fixture must supply an equivalent on purpose.
    # The heading also sits further left (x=15) than any of this page's
    # stroked boxes (all at x=30), mirroring the reference document's own
    # letterhead, which starts further left than either of ITS boxes. This
    # is what makes `section.left_margin` (the page's own leftmost content)
    # sit at or left of every box's x0, so a boxed table's `w:tblInd` is
    # never clamped to zero by a box that happens to start left of the
    # page's other content -- see the M1 fix-round test below, which needs
    # that to hold for both of the blocks it compares.
    pdf.set_font("helvetica", "B", 14)
    pdf.set_xy(15, 40)
    pdf.cell(0, 20, "TRANSKRIP AKADEMIK UNIVERSITAS CONTOH SEMBILANBELAS")
    pdf.set_font("helvetica", "", 10)
    # Seven rows, mirroring the reference transcript's own biodata block --
    # not just for realism: with only three rows the self-calibrated block
    # gap threshold (`_gap_threshold`) sees roughly as many "small" intra-row
    # gaps as "large" inter-block gaps, so its median lands between the two
    # and the derived threshold ends up bigger than every real section
    # break, merging biodata, JUDUL SKRIPSI and PREDIKAT into ONE block.
    # Seven small gaps outweigh the (three) large ones enough that the
    # median stays low and the real breaks clear the threshold -- confirmed
    # by probing (see the task report).
    for index, (label, value) in enumerate([
            ("Diberikan Kepada", "ADELIA WULANDARI"),
            ("Tempat/Tanggal Lahir", "Sabilambo, 20 September 2002"),
            ("NIM", "202531116"),
            ("Program Pendidikan", "Strata Satu (S1)"),
            ("Program Studi", "Farmasi"),
            ("Fakultas", "Sains dan Teknologi"),
            ("Tanggal Yudisium", "14 Mei 2024")]):
        y = 100 + index * 16
        pdf.set_xy(50, y)
        pdf.cell(0, 12, label)
        pdf.set_xy(200, y)
        pdf.cell(0, 12, ":")
        pdf.set_xy(210, y)
        pdf.cell(0, 12, value)

    # JUDUL SKRIPSI: a wrapped value (a key line plus one continuation with
    # no colon of its own), boxed in a rectangle far wider than its text.
    # 60pt below biodata's last row -- comfortably past the ~14pt
    # self-calibrated threshold above, so this starts a new block.
    judul_y = 268
    pdf.set_xy(50, judul_y)
    pdf.cell(0, 12, "JUDUL SKRIPSI")
    pdf.set_xy(170, judul_y)
    pdf.cell(0, 12, ":")
    pdf.set_xy(180, judul_y)
    pdf.cell(0, 12, "TOKSISITAS AKUT DAN KAPASITAS")
    pdf.set_xy(180, judul_y + 16)
    pdf.cell(0, 12, "ANTIOKSIDAN DEKOKTA KOMBINASI DAUN")
    pdf.set_line_width(0.6)
    pdf.rect(30, judul_y - 8, 530, 40)

    # PREDIKAT: a single-row block whose colon sits a couple of points from
    # JUDUL SKRIPSI's (they must still share one colon column), boxed only
    # as wide as its own content. 50pt below JUDUL SKRIPSI's continuation.
    #
    # Label and colon are BOLD here, value regular -- the reference
    # document's own shape (bold label+colon, plain value, on both boxed
    # regions) and, until the fix-round L4 test, unreachable by this
    # fixture at all: every other key/value line in it is regular weight,
    # so `_apply_font(cells[1]..., colon_font)` -> `None` passed 155 tests
    # green with nothing to catch it.
    predikat_y = 346
    pdf.set_font("helvetica", "B", 10)
    pdf.set_xy(50, predikat_y)
    pdf.cell(0, 12, "PREDIKAT")
    pdf.set_xy(172.2, predikat_y)
    pdf.cell(0, 12, ":")
    pdf.set_font("helvetica", "", 10)
    pdf.set_xy(182.2, predikat_y)
    pdf.cell(0, 12, "SANGAT MEMUASKAN")
    pdf.set_line_width(0.6)
    pdf.rect(30, predikat_y - 8, 270, 20)

    # A third box, purely to exercise the "box encloses more than one
    # block" defence in `to_docx_layout`'s kv wiring. A key/value line
    # REUSES biodata's own colon column (same input x as biodata's rows)
    # rather than sitting alone, because `colon_columns`' "cluster of one
    # is dropped" rule would otherwise drop it and it would never be
    # recognised as key/value at all. That line, and an unrelated stray
    # paragraph below it with no colon, both sit inside one stroked
    # rectangle. If the kv wiring fails to exclude this box from
    # `classify_decorations`'s input once it is claimed as the key/value
    # line's own table border, `classify_decorations` sees a box enclosing
    # TWO blocks, takes its `box_group` branch, and reports a box that WAS
    # drawn as "matched no block" -- the exact false-warning family plan
    # §7 forbids a second instance of (see
    # test_a_key_value_table_emits_no_new_unmatched_box_warning and the
    # mutation-4 check in the task report).
    extra_y = 430
    pdf.set_xy(50, extra_y)
    pdf.cell(0, 12, "Semester")
    pdf.set_xy(200, extra_y)
    pdf.cell(0, 12, ":")
    pdf.set_xy(210, extra_y)
    pdf.cell(0, 12, "Genap 2024")

    # The unrelated stray paragraph -- no colon -- separated from the row
    # above by a large enough gap to land in its own block, but close
    # enough for one rectangle to enclose both.
    stray_y = extra_y + 60
    pdf.set_xy(50, stray_y)
    pdf.cell(0, 12, "Catatan tambahan tidak terkait.")

    pdf.set_line_width(0.6)
    pdf.rect(30, extra_y - 12, 530, 120)

    return _finish(pdf, path)


def make_mixed_columns_pdf(path) -> Path:
    """Full-width heading, two-column body, then full-width ending."""
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 16)
    pdf.set_xy(40, 35)
    pdf.cell(515, 20, "MIXED COLUMN LAYOUT ACCEPTANCE", align="C")

    left_lines = [
        "Left column paragraph 1.",
        "Left column paragraph 2.",
        "Left column paragraph 3.",
        "Left column paragraph 4.",
    ]
    right_lines = [
        "Right column paragraph 1.",
        "Right column paragraph 2.",
        "Right column paragraph 3.",
    ]
    pdf.set_font("helvetica", "", 10)
    for index, text in enumerate(left_lines):
        pdf.set_xy(40, 100 + index * 40)
        pdf.cell(190, 12, text)
    for index, text in enumerate(right_lines):
        pdf.set_xy(365, 100 + index * 40)
        pdf.cell(190, 12, text)

    pdf.set_font("helvetica", "B", 11)
    pdf.set_xy(40, 270)
    pdf.cell(515, 16, "FULL WIDTH ENDING RETURNS AFTER THE TWO COLUMN BODY")
    return _finish(pdf, path)


def make_centered_key_value_pdf(path) -> Path:
    """Key/value rows plus real columns under one spanning heading."""
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "B", 16)
    pdf.set_xy(40, 35)
    pdf.cell(
        515,
        20,
        "CENTERED KEY VALUE DETAILS FOR CONSERVATIVE COLUMN DETECTION",
        align="C",
    )

    pdf.set_font("helvetica", "", 10)
    for y, label, value in (
        (100, "Name", "Alice"),
        (115, "Role", "Engineer"),
    ):
        pdf.set_xy(100, y)
        pdf.cell(60, 12, label)
        pdf.set_xy(180, y)
        pdf.cell(10, 12, ":")
        pdf.set_xy(350, y)
        pdf.cell(100, 12, value)

    for index in range(2):
        y = 160 + index * 15
        pdf.set_xy(40, y)
        pdf.cell(190, 12, f"Left column evidence {index + 1}.")
        pdf.set_xy(365, y)
        pdf.cell(190, 12, f"Right column evidence {index + 1}.")

    pdf.set_font("helvetica", "B", 11)
    pdf.set_xy(40, 230)
    pdf.cell(515, 16, "FULL WIDTH ENDING AFTER KEY VALUE AND COLUMNS")
    return _finish(pdf, path)


def make_row_ruled_panels_pdf(path) -> Path:
    """Two course panels whose ROWS are ruled and whose columns are not,
    sharing one stack of full-width rules and split by a single vertical
    rule -- gelombang3's example2, at a size whose numbers can be checked
    by hand. Under the panels, a two-row label/value block ruled the
    same way (tes12 page 2), which must NOT become a table.

    Lattice needs both directions and finds nothing here; stream lays one
    grid across both panels and cuts "MATAKULIAH" in half. The ruled-rows
    strategy reads each panel on its own: rows from the rules, columns
    from where the rows' words start.
    """
    pdf = _new_pdf()
    pdf.add_page()
    pdf.set_font("helvetica", "", 9)
    pdf.set_line_width(0.5)
    left, mid, right = 40.0, 300.0, 560.0
    ys = [100.0 + 16.0 * i for i in range(6)]
    for y in ys:
        pdf.line(left, y, right, y)
    pdf.line(mid, ys[0], mid, ys[-1])
    panels = [
        (left, [["NO", "KODE", "MATAKULIAH", "SKS"],
                ["1", "TB1101", "AGAMA", "2"],
                ["2", "TB1102", "PANCASILA", "2"],
                ["3", "TB1103", "KOMPUTER DASAR", "3"],
                ["4", "TB1104", "BAHASA INGGRIS", "2"]]),
        (mid, [["NO", "KODE", "MATAKULIAH", "SKS"],
               ["5", "TB2101", "STATISTIK", "2"],
               ["6", "TB2102", "ETIKA PROFESI", "2"],
               ["7", "TB2103", "MANAJEMEN", "3"],
               ["8", "TB2104", "TUGAS AKHIR", "6"]]),
    ]
    offsets = (6.0, 30.0, 80.0, 220.0)
    for x0, rows in panels:
        for r, row in enumerate(rows):
            for value, dx in zip(row, offsets):
                pdf.set_xy(x0 + dx, ys[r] + 3)
                pdf.cell(0, 10, value)
    # The label/value block: three rules, two rows.
    kys = [240.0, 256.0, 272.0]
    for y in kys:
        pdf.line(left, y, 360.0, y)
    for r, (label, value) in enumerate([("Indeks Prestasi", ": 3.43"),
                                        ("Predikat", ": Pujian")]):
        pdf.set_xy(left + 6, kys[r] + 3)
        pdf.cell(0, 10, label)
        pdf.set_xy(left + 120, kys[r] + 3)
        pdf.cell(0, 10, value)
    return _finish(pdf, path)
