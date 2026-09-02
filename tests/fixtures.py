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
        # -- regression fixture for the row/cell_bbox alignment hazard: the
        # blank-row filter in tables.extract_tables shifts row indices in
        # the CSV, and the per-cell bbox list must be filtered by the exact
        # same mask (by index) or text and bbox silently misalign.
        "header": ["Item", "Qty", "Price"],
        "row1": ["Widget", "3", "10.00"],
        "row2": ["Gadget", "1", "45.00"],
    },
    "side_by_side_tables": {
        # Two genuinely side-by-side ("sejajar") bordered tables, same row
        # count -- the KHS-reference case: a doubled header, rows paired by
        # index. Coordinates are deliberately known/measured (see
        # make_side_by_side_tables_pdf's docstring): both tables share the
        # same y0/y1 band (overlap ratio 1.0) with a 100pt horizontal
        # gutter between them (well over ADJACENT_GUTTER_MIN_WIDTH=18pt).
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
    GROUND_TRUTH["side_by_side_uneven_tables"]'s docstring. The right
    table's shorter vertical span still sits entirely inside the left
    table's, so the overlap ratio (measured against the SHORTER table's
    own height) is still 1.0.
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
