from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from dockit.docpack import DocPack
from dockit.ingest import fontfiles, ingest


@pytest.fixture
def truetype_pdf(tmp_path):
    """A PDF with one embedded TrueType subset, made with fpdf2 from a
    system font -- the same shape TCPDF writes (Identity-H, ToUnicode)."""
    from fpdf import FPDF

    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not font.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    pdf = FPDF()
    pdf.add_font("DejaVu", "", str(font))
    pdf.add_page()
    pdf.set_font("DejaVu", size=12)
    pdf.cell(0, 10, "Hal 1 dari 2 -- ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz 0123456789")
    out = tmp_path / "tt.pdf"
    pdf.output(str(out))
    return out


def test_an_embedded_truetype_subset_is_written_with_a_usable_cmap(truetype_pdf, tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    records = fontfiles.extract(truetype_pdf, pack)

    assert len(records) == 1
    record = records[0]
    # fpdf2's subset embeds the raw BaseFont as "MPDFAA+DejaVuSansBook" --
    # no "-" or "," for ingest.fonts.split_style to key on, so the whole
    # subset-stripped name survives as the family (ingest.fonts.describe's
    # documented behaviour for a name with no recognised separator). The
    # exact spelling is a fact about `describe`, not the behaviour under
    # test here; the stem below is derived from whatever it returns, same
    # as fontfiles.extract does.
    assert record["family"] == "DejaVuSansBook"
    assert record["file"] == "fonts/DejaVuSansBook.ttf"
    assert record["bold"] is False and record["italic"] is False
    assert record["fs_type"] == 0
    assert record["ascii_coverage"] >= 0.5
    font = TTFont(str(pack.font_path("DejaVuSansBook")))
    cmap = font.getBestCmap()
    for char in "Hal 1 dari 2":
        assert ord(char) in cmap, char
    assert font["hmtx"][cmap[ord("H")]][0] > 0


def test_extract_records_reach_the_manifest_through_ingest(truetype_pdf, tmp_path):
    ingest(truetype_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    fonts = pack.fonts()
    assert [f["family"] for f in fonts] == ["DejaVuSansBook"]
    assert (pack.root / fonts[0]["file"]).is_file()


def test_a_pdf_without_embedded_programs_records_nothing(tmp_path):
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", size=12)   # core font: no FontFile at all
    pdf.cell(0, 10, "core font only")
    src = tmp_path / "core.pdf"
    pdf.output(str(src))
    pack = DocPack.create(tmp_path / "dp")
    assert fontfiles.extract(src, pack) == []
    assert pack.fonts() == []


def test_an_older_pack_answers_no_fonts(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_manifest({"version": 4, "source": "x.pdf", "sha256": "x",
                         "pages": 0, "kind": "pdf", "ocr": None, "toc": [],
                         "pages_index": [], "tables": [], "warnings": []})
    assert pack.fonts() == []
