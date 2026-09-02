"""to_docx: continuation merging, repeated headers, per-page orientation,
and side-by-side ("sejajar") table merging -- see docstrings for the
requirement each test locks down.
"""

import pytest
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn

from dockit import convert
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def _has_repeat_header(table) -> bool:
    tr_pr = table.rows[0]._tr.find(qn("w:trPr"))
    return tr_pr is not None and tr_pr.find(qn("w:tblHeader")) is not None


def test_continuation_table_merges_into_one_word_table(
    continued_table_pdf, tmp_path
):
    """A table that continues onto the next page (tracked via `continues`)
    must become ONE Word table with the full combined row count, not two
    separate Word tables."""
    ingest(continued_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    truth = fixtures.GROUND_TRUTH["continued_table"]

    assert len(document.tables) == 1
    table = document.tables[0]
    expected_rows = 1 + len(truth["page1_rows"]) + len(truth["page2_rows"])
    assert len(table.rows) == expected_rows
    assert [c.text for c in table.rows[0].cells] == truth["header"]
    body = [[c.text for c in row.cells] for row in table.rows[1:]]
    assert body == truth["page1_rows"] + truth["page2_rows"]


def test_table_header_row_repeats_on_every_page(table_pdf, tmp_path):
    """Every Word table's first row gets the native <w:tblHeader/> element
    so it repeats on every page the table spans in Word."""
    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    assert len(document.tables) == 1
    assert _has_repeat_header(document.tables[0])


def test_continuation_merged_table_also_repeats_header(
    continued_table_pdf, tmp_path
):
    ingest(continued_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    assert _has_repeat_header(document.tables[0])


def test_landscape_page_gets_landscape_section_after_reload(
    landscape_pdf, tmp_path
):
    """A page wider than tall must produce a section with LANDSCAPE
    orientation and page_width > page_height -- verified on the file
    reloaded from disk, since python-docx section properties can behave
    differently before/after a save/reload round-trip."""
    ingest(landscape_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")

    document = Document(str(out))
    section = document.sections[0]
    assert section.orientation == WD_ORIENT.LANDSCAPE
    assert section.page_width > section.page_height

    page = pack.manifest()["pages_index"][0]
    assert section.page_width.pt == pytest.approx(page["width"], abs=0.5)
    assert section.page_height.pt == pytest.approx(page["height"], abs=0.5)


def test_portrait_page_stays_portrait(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    section = document.sections[0]
    assert section.orientation == WD_ORIENT.PORTRAIT
    assert section.page_width < section.page_height


def test_side_by_side_tables_merge_into_one_doubled_word_table(
    side_by_side_tables_pdf, tmp_path
):
    """Two tables detected side-by-side on the same page must become ONE
    Word table: doubled columns, doubled header, rows paired by index."""
    ingest(side_by_side_tables_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    truth = fixtures.GROUND_TRUTH["side_by_side_tables"]

    assert len(document.tables) == 1
    table = document.tables[0]
    assert len(table.columns) == len(truth["left_header"]) + len(truth["right_header"])
    header = [c.text for c in table.rows[0].cells]
    assert header == truth["left_header"] + truth["right_header"]
    body = [[c.text for c in row.cells] for row in table.rows[1:]]
    expected = [l + r for l, r in zip(truth["left_rows"], truth["right_rows"])]
    assert body == expected
    assert _has_repeat_header(table)


def test_side_by_side_uneven_row_counts_pad_without_dropping_data(
    side_by_side_uneven_tables_pdf, tmp_path
):
    """A shorter side-by-side member must be padded with empty cells for
    the extra rows, never crash and never drop the taller member's data."""
    ingest(side_by_side_uneven_tables_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    truth = fixtures.GROUND_TRUTH["side_by_side_uneven_tables"]

    table = document.tables[0]
    body = [[c.text for c in row.cells] for row in table.rows[1:]]
    assert len(body) == len(truth["left_rows"])
    assert body[0] == truth["left_rows"][0] + truth["right_rows"][0]
    # The right table only had one data row -- the rest are padded, not
    # dropped: the left table's own extra rows are still present in full.
    for i in range(1, len(truth["left_rows"])):
        assert body[i] == truth["left_rows"][i] + ["", "", ""]


def test_stacked_tables_stay_two_separate_word_tables(
    stacked_tables_pdf, tmp_path
):
    """Negative case: two ordinary stacked tables on one page (not
    side-by-side) must stay two separate Word tables."""
    ingest(stacked_tables_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    truth = fixtures.GROUND_TRUTH["stacked_tables"]

    assert len(document.tables) == 2
    assert [c.text for c in document.tables[0].rows[0].cells] == truth["top_header"]
    assert [c.text for c in document.tables[1].rows[0].cells] == truth["bottom_header"]
