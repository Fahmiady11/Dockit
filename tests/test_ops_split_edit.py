import pytest
from pypdf import PdfReader

from dockit.errors import DockitError
from dockit.ops import edit, split


def test_split_by_ranges_writes_one_file_per_range(text_pdf, tmp_path):
    parts, warnings = split.split(text_pdf, tmp_path / "parts", ranges="1,2")
    assert [p.name for p in parts] == ["part-001.pdf", "part-002.pdf"]
    assert all(len(PdfReader(str(p)).pages) == 1 for p in parts)
    assert warnings == []


def test_split_every_n_pages(text_pdf, tmp_path):
    parts, warnings = split.split(text_pdf, tmp_path / "parts", every=1)
    assert len(parts) == 2
    assert warnings == []


def test_split_range_covering_both_pages_yields_one_file(text_pdf, tmp_path):
    parts, warnings = split.split(text_pdf, tmp_path / "parts", ranges="1-2")
    assert len(parts) == 1
    assert len(PdfReader(str(parts[0])).pages) == 2
    assert warnings == []


def test_split_requires_a_mode(text_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        split.split(text_pdf, tmp_path / "parts")
    assert caught.value.code == "BAD_INPUT"


def test_split_rejects_two_modes_at_once(text_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        split.split(text_pdf, tmp_path / "parts", ranges="1", every=1)
    assert caught.value.code == "BAD_INPUT"


def test_split_at_bookmarks_without_bookmarks_is_rejected(text_pdf, tmp_path):
    # fpdf2 (our fixture generator) never writes an outline, so every
    # synthetic fixture in this suite has zero bookmarks. That means only
    # this error path is exercisable here -- the happy path (splitting at
    # real bookmark boundaries) is not testable against fixtures that
    # structurally cannot produce one.
    with pytest.raises(DockitError) as caught:
        split.split(text_pdf, tmp_path / "parts", at_bookmarks=True)
    assert caught.value.code == "BAD_INPUT"


def test_split_at_blank_separates_around_a_genuinely_blank_page(
        blank_gap_pdf, tmp_path):
    # A real 3-page layout (content, blank, content) rather than a
    # trivially all-empty document, so this exercises the blank-detection
    # threshold against actual extracted text, not just an edge case of 0.
    parts, warnings = split.split(blank_gap_pdf, tmp_path / "parts", at_blank=True)
    assert len(parts) == 2
    assert all(len(PdfReader(str(p)).pages) == 1 for p in parts)
    assert "Section One" in PdfReader(str(parts[0])).pages[0].extract_text()
    assert "Section Two" in PdfReader(str(parts[1])).pages[0].extract_text()
    # The genuinely blank middle page (page 2, 1-indexed) is reported as
    # a boundary that was excluded, so this is no longer a silent decision.
    assert len(warnings) == 1
    assert "page 2" in warnings[0]
    assert "blank" in warnings[0]
    assert "excluded" in warnings[0]


def test_split_at_blank_does_not_discard_a_short_but_nonblank_page(
        near_blank_gap_pdf, tmp_path):
    # Reviewer repro: middle page has only "Page 3" (6 chars) -- short, but
    # not actually blank. It must show up somewhere in the output, not
    # vanish silently, and since no page is truly empty, no page should be
    # treated as a split boundary at all.
    parts, warnings = split.split(
        near_blank_gap_pdf, tmp_path / "parts", at_blank=True)
    all_text = "".join(
        page.extract_text() for p in parts for page in PdfReader(str(p)).pages)
    assert "Page 3" in all_text
    assert "Section One" in all_text
    assert "Section Two" in all_text
    assert warnings == []


def test_merge_concatenates_in_order(text_pdf, table_pdf, tmp_path):
    out = edit.merge([text_pdf, table_pdf], tmp_path / "m.pdf")
    assert len(PdfReader(str(out)).pages) == 3


def test_merge_requires_at_least_one_source(tmp_path):
    with pytest.raises(DockitError) as caught:
        edit.merge([], tmp_path / "m.pdf")
    assert caught.value.code == "BAD_INPUT"


def test_insert_places_the_file_at_the_given_position(text_pdf, table_pdf, tmp_path):
    out = edit.insert(text_pdf, tmp_path / "i.pdf", file=table_pdf, at=2)
    reader = PdfReader(str(out))
    assert len(reader.pages) == 3
    assert "Regional Totals" in reader.pages[1].extract_text()


def test_insert_at_one_puts_the_file_first(text_pdf, table_pdf, tmp_path):
    out = edit.insert(text_pdf, tmp_path / "i.pdf", file=table_pdf, at=1)
    assert "Regional Totals" in PdfReader(str(out)).pages[0].extract_text()


def test_insert_beyond_the_end_is_rejected(text_pdf, table_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        edit.insert(text_pdf, tmp_path / "i.pdf", file=table_pdf, at=99)
    assert caught.value.code == "BAD_INPUT"
