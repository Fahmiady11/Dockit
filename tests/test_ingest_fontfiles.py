import io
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


def test_a_full_font_cmap_does_not_overflow_the_bmp_subtable():
    """Reproduces, without a TCPDF file, the crash a controller
    spot-check found on `example_input/tes12.pdf`: `fontfiles.extract`
    raised `OverflowError: unsigned short is greater than maximum` from
    fontTools' `cmap_format_4.compile` while rebuilding a cmap for
    tes12's embedded fonts.

    Diagnosing tes12 directly (not committed to this repo -- it is a
    local corpus sample, not a fixture) showed why: TCPDF embeds the
    WHOLE font program, and its `/ToUnicode` there is a blanket identity
    map over all 65536 possible CIDs, while its `/CIDToGIDMap` sends the
    vast majority of them to glyph 0 (`.notdef`) with only a few hundred
    real glyphs scattered across the range (measured on tes12's
    PlayfairDisplay-Bold: 65045 of 65536 CIDs mapped to glyph 0, 492
    distinct real glyphs scattered through the rest). A long CONSTANT
    run is not the monotonically-increasing-by-one run format 4's
    idDelta encoding optimises for, so nearly every codepoint falls back
    to its own glyphIndexArray entry -- tens of thousands of them --
    which overflows format 4's 16-bit fields outright.

    Built here from DejaVuSans alone, with that same shape: almost every
    BMP codepoint forced onto glyph 0, a scatter of distinct real glyphs
    breaking up the run, and three real characters ('K', 'é', an EN
    DASH) given their own correct glyphs to confirm the fix does not
    just avoid crashing but keeps those glyphs right.
    """
    font_path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not font_path.is_file():
        pytest.skip("DejaVuSans.ttf not installed")

    reference = TTFont(str(font_path))
    order = reference.getGlyphOrder()
    real_cmap = reference.getBestCmap()

    # Almost every BMP CID collapses onto glyph 0 -- the constant run
    # that defeats format 4 -- with a real, distinct glyph scattered in
    # every 137th slot so the run is fragmented rather than one clean
    # block (tes12's own CIDToGIDMap is scattered the same way).
    cid_to_gid = {cid: 0 for cid in range(0x20, 0x10000)}
    for i, cp in enumerate(range(0x20, 0x10000, 137)):
        cid_to_gid[cp] = (i % (len(order) - 1)) + 1
    expected_gid = {}
    for char in ("K", "é", "–"):  # 'K', 'é', EN DASH
        gid = order.index(real_cmap[ord(char)])
        cid_to_gid[ord(char)] = gid
        expected_gid[char] = gid
    # TCPDF's own ToUnicode here: identity over the whole CID range.
    cid_to_text = {cid: chr(cid) for cid in range(0x20, 0x10000)}

    font = fontfiles._rebuild_cmap(font_path.read_bytes(), cid_to_text, cid_to_gid)

    assert font is not None
    font.save(io.BytesIO())  # must not raise (OverflowError or struct.error)
    cmap = font.getBestCmap()
    for char, gid in expected_gid.items():
        assert ord(char) in cmap, char
        assert order.index(cmap[ord(char)]) == gid, char


def test_a_stem_collision_keeps_both_faces_with_a_warning(tmp_path):
    """Two embedded faces that `ingest.fonts.describe()` reports as the
    exact same family/bold/italic must not silently collapse to one
    manifest record -- before this fix, `if stem in stems: continue`
    dropped the SECOND face's file and record with nothing in the
    manifest or warnings to show it ever existed.

    Built by embedding the SAME source font file under two different
    fpdf2 font keys: fpdf2 derives `/BaseFont` from the font's own
    internal name table, not from the key it was registered under, so
    both faces end up with the literal same `/BaseFont`
    ("MPDFAA+DejaVuSansBook") and `describe()` to the identical
    family/style -- while still being two separate `FontFile2` streams
    (different text was set in each, so their subsets differ in size), a
    genuine collision rather than a dedup-by-identity no-op.
    """
    from fpdf import FPDF

    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not font.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    pdf = FPDF()
    pdf.add_font("DejaVuA", "", str(font))
    pdf.add_font("DejaVuB", "", str(font))
    pdf.add_page()
    pdf.set_font("DejaVuA", size=12)
    pdf.cell(0, 10, "Hello A")
    pdf.set_font("DejaVuB", size=12)
    pdf.cell(0, 10, "Hello B, a longer and different run of text")
    src = tmp_path / "collision.pdf"
    pdf.output(str(src))

    pack = DocPack.create(tmp_path / "dp")
    warnings: list[str] = []
    records = fontfiles.extract(src, pack, warnings=warnings)

    assert len(records) == 2
    assert [r["family"] for r in records] == ["DejaVuSansBook", "DejaVuSansBook"]
    assert records[0]["file"] == "fonts/DejaVuSansBook.ttf"
    assert records[1]["file"] == "fonts/DejaVuSansBook-2.ttf"
    assert (pack.root / records[0]["file"]).is_file()
    assert (pack.root / records[1]["file"]).is_file()
    assert warnings == [
        "fonts: two faces describe as DejaVuSansBook "
        "(bold=False, italic=False); the second is kept as DejaVuSansBook-2"]


def test_a_corrupted_face_is_isolated_from_the_rest_of_the_document(monkeypatch, tmp_path):
    """A corrupted stream on ONE face must not cost every other face in
    the same PDF -- before this fix, an exception from any of
    `stream.get_data()`, `_to_unicode_map()`'s `.get_data()`, or
    `_cid_to_gid_map()`'s `.get_data()` propagated straight out of
    `extract()`'s for-loop, through the outer `try/except` in `ingest()`
    that logs "fonts: extraction skipped", losing every face's record
    for the WHOLE document over one bad face.

    Simulated by monkeypatching `_to_unicode_map` to raise on its first
    call -- a stand-in for a corrupted ToUnicode stream on whichever
    face `_font_programs` happens to reach first; the assertions below
    do not depend on which of the two that is.
    """
    from fpdf import FPDF

    sans = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    serif = Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")
    if not (sans.is_file() and serif.is_file()):
        pytest.skip("DejaVuSans.ttf / DejaVuSerif.ttf not installed")
    pdf = FPDF()
    pdf.add_font("Sans", "", str(sans))
    pdf.add_font("Serif", "", str(serif))
    pdf.add_page()
    pdf.set_font("Sans", size=12)
    pdf.cell(0, 10, "sans face")
    pdf.set_font("Serif", size=12)
    pdf.cell(0, 10, "serif face")
    src = tmp_path / "two_faces.pdf"
    pdf.output(str(src))

    real_to_unicode_map = fontfiles._to_unicode_map
    calls = {"n": 0}

    def flaky(stream):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("simulated corrupted ToUnicode stream")
        return real_to_unicode_map(stream)

    monkeypatch.setattr(fontfiles, "_to_unicode_map", flaky)

    pack = DocPack.create(tmp_path / "dp")
    warnings: list[str] = []
    records = fontfiles.extract(src, pack, warnings=warnings)

    assert calls["n"] == 2  # both faces were attempted, not just the first
    assert len(records) == 1  # the OTHER face still made it through
    assert len(warnings) == 1
    assert warnings[0].startswith("fonts: ")
    assert "skipped (ValueError:" in warnings[0]
