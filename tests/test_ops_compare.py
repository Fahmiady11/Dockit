import json

import pytest

from dockit.errors import DockitError
from dockit.ops import compare
from tests import fixtures


@pytest.fixture
def edited_pdf(tmp_path):
    """Same as the text fixture, but page 2's heading is changed."""
    from fpdf import FPDF

    pdf = FPDF(orientation="P", unit="pt", format="A4")
    # NOTE: fpdf2 2.8.8's set_creation_date(None) raises TypeError despite its
    # docstring ("current time if None given") -- see fixtures._new_pdf's
    # comment. This fixture is a throwaway tmp_path PDF used only within a
    # single test's comparison, so no date pinning is needed; just skip it.
    truth = fixtures.GROUND_TRUTH["text"]
    for heading, body in ((truth["heading"],
                           truth["body_starts"] + " performance for the period"
                           " under review, covering throughput, error rates and"
                           " staffing across all regional units."),
                          ("Appendix B - Revised",
                           "Supporting detail and methodology notes.")):
        pdf.add_page()
        pdf.set_font("helvetica", "B", 18)
        pdf.cell(0, 24, heading, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 11)
        pdf.multi_cell(0, 14, body)
    out = tmp_path / "edited.pdf"
    pdf.output(str(out))
    return out


def test_identical_documents_report_no_changes(text_pdf, tmp_path):
    result = compare.compare(text_pdf, text_pdf, tmp_path / "diff")
    assert result["changed"] == []
    assert list((tmp_path / "diff").glob("*_side.png")) == []


def test_only_the_changed_page_is_reported(text_pdf, edited_pdf, tmp_path):
    result = compare.compare(text_pdf, edited_pdf, tmp_path / "diff")
    assert result["changed"] == [2]
    assert result["pages"] == 2


def test_only_the_changed_page_gets_an_image(text_pdf, edited_pdf, tmp_path):
    compare.compare(text_pdf, edited_pdf, tmp_path / "diff")
    images = sorted(p.name for p in (tmp_path / "diff").glob("*_side.png"))
    assert images == ["p0002_side.png"]


def test_report_json_names_the_textual_change(text_pdf, edited_pdf, tmp_path):
    compare.compare(text_pdf, edited_pdf, tmp_path / "diff")
    report = json.loads((tmp_path / "diff" / "report.json").read_text())
    detail = next(d for d in report["details"] if d["page"] == 2)
    assert any("Appendix B" in line for line in detail["text_diff"])


def test_text_only_mode_writes_no_images(text_pdf, edited_pdf, tmp_path):
    compare.compare(text_pdf, edited_pdf, tmp_path / "diff", mode="text")
    assert list((tmp_path / "diff").glob("*.png")) == []


def test_differing_page_counts_are_reported_not_crashed(text_pdf, table_pdf, tmp_path):
    result = compare.compare(text_pdf, table_pdf, tmp_path / "diff")
    assert result["pages"] == 2
    assert 2 in result["changed"]
    assert any(d.get("only_in") for d in result["details"])


def test_unknown_mode_is_rejected(text_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        compare.compare(text_pdf, text_pdf, tmp_path / "diff", mode="vibes")
    assert caught.value.code == "BAD_INPUT"


def test_a_page_that_cannot_be_rasterised_is_reported_never_left_out(text_pdf, tmp_path, monkeypatch):
    """cra final-review I1: pdftoppm failing on one page of either PDF gave no
    detail, and the gate read the missing page as passed. The page now carries
    an `error` (the DockitError code) and counts as changed."""
    from dockit.ingest import raster
    real = raster.render_page_image

    def flaky(path, n, dpi=100):
        if n == 2:
            raise DockitError("MISSING_BACKEND", "pdftoppm failed on page 2")
        return real(path, n, dpi=dpi)
    monkeypatch.setattr(raster, "render_page_image", flaky)
    result = compare.compare(text_pdf, text_pdf, tmp_path / "diff", mode="visual")
    assert 2 in result["changed"]
    errors = [d for d in result["details"] if d["page"] == 2]
    assert errors == [{"page": 2, "error": "MISSING_BACKEND"}]
    assert all("error" not in d for d in result["details"] if d["page"] != 2)
