import pdfplumber

from dockit.docpack import DocPack
from dockit.ingest import ingest
from dockit.ingest import detect
from dockit.ingest import textlayer
from tests import fixtures


def test_digital_pdf_is_classified_and_unpacked(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert manifest["kind"] == "digital"
    assert manifest["pages"] == 2
    assert manifest["ocr"] is None
    pack = DocPack.open(tmp_path / "dp")
    assert fixtures.GROUND_TRUTH["text"]["heading"] in pack.page_md(1)
    assert fixtures.GROUND_TRUTH["text"]["page2_heading"] in pack.page_md(2)


def test_headings_are_detected_by_relative_font_size(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    headings = [b for b in blocks if b["role"] == "heading"]
    assert [b["text"] for b in headings] == [
        fixtures.GROUND_TRUTH["text"]["heading"]]


def test_manifest_index_matches_the_pages(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    index = manifest["pages_index"]
    assert [p["n"] for p in index] == [1, 2]
    assert all(p["chars"] > 0 and p["est_tokens"] > 0 for p in index)
    assert index[0]["heading"] == fixtures.GROUND_TRUTH["text"]["heading"]
    # est_tokens_full is exactly the sum of the per-page estimates. Note we do
    # NOT assert the manifest is smaller than the document here: this fixture is
    # two short pages (~60 tokens), and a manifest carrying per-page structure
    # for them is legitimately larger. The compression claim is a property of
    # real documents and is proved at 42 pages by
    # test_manifest_stays_far_smaller_than_the_document in tests/test_docpack.py.
    assert manifest["totals"]["est_tokens_full"] == sum(
        p["est_tokens"] for p in index)


def test_two_column_pages_keep_reading_order(twocol_pdf, tmp_path):
    ingest(twocol_pdf, tmp_path / "dp")
    raw = DocPack.open(tmp_path / "dp").page_md(1)
    # multi_cell wraps, so a sentence can straddle a newline. Collapse
    # whitespace before asserting order, or the substrings never match.
    text = " ".join(raw.split())
    assert text.index("Left column sentence number 1") < text.index(
        "Right column sentence number 1")
    # The load-bearing assertion: the LAST sentence of the left column still
    # precedes the FIRST of the right, so the page was genuinely split into
    # columns rather than read line-by-line straight across the gutter.
    assert text.index("Left column sentence number 8") < text.index(
        "Right column sentence number 1")


def test_mixed_column_page_preserves_spanning_and_column_blocks(
        mixed_columns_pdf, tmp_path):
    ingest(mixed_columns_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    blocks = pack.page_blocks(1)

    assert [block["text"] for block in blocks] == [
        "MIXED COLUMN LAYOUT ACCEPTANCE",
        "Left column paragraph 1.",
        "Left column paragraph 2.",
        "Left column paragraph 3.",
        "Left column paragraph 4.",
        "Right column paragraph 1.",
        "Right column paragraph 2.",
        "Right column paragraph 3.",
        "FULL WIDTH ENDING RETURNS AFTER THE TWO COLUMN BODY",
    ]
    assert all(
        not ("Left column" in block["text"] and "Right column" in block["text"])
        for block in blocks
    )


def _word(x0, x1, top, text, bottom=None):
    return {"x0": x0, "x1": x1, "top": top,
            "bottom": bottom if bottom is not None else top + 10, "text": text}


def test_a_four_point_value_shift_stays_on_its_bilingual_label_row():
    lines = textlayer._lines([
        _word(50, 120, 100, "Nama"),
        _word(185, 188, 104, ":"),
        _word(195, 240, 104, "Value"),
        _word(50, 120, 112, "Name"),
    ])
    assert [[word["text"] for word in line] for line in lines] == [
        ["Nama", ":", "Value"], ["Name"]]


def test_a_gutter_explained_by_every_row_s_own_colon_is_dismissed():
    """The `tes7` defect, isolated: every row's label ends at x=90 and its
    colon starts at x=110 (labels are left-aligned so every colon lines
    up), leaving a page-wide empty band there that `_columns`'s naive
    whole-page scan would otherwise take for THE column split -- tearing
    a label away from its own value while gluing it to the NEXT label
    over. `_gutter_is_key_value_artifact` is what stops that: every row
    straddling the band is a label/colon pair, so it is dismissed.

    Catches: not checking every row (checking only the first would miss
    a later row that breaks the pattern)."""
    lines = [
        [_word(10, 90, 100, "Label1"), _word(110, 115, 100, ":"),
         _word(118, 160, 100, "Val1")],
        [_word(10, 90, 115, "Label2"), _word(110, 115, 115, ":"),
         _word(118, 160, 115, "Val2")],
    ]
    assert textlayer._gutter_is_key_value_artifact((90, 110), lines)


def test_a_tight_real_split_at_the_same_band_is_not_dismissed():
    """A row with a genuine, unrelated second column at the SAME width as
    the candidate band (not a colon relationship) means the band is a
    real column edge for that row, so the whole gutter must survive.

    Catches: dismissing on majority vote among crossings rather than
    requiring every one to be a colon pair."""
    lines = [
        [_word(10, 90, 100, "Label1"), _word(110, 115, 100, ":"),
         _word(118, 160, 100, "Val1")],
        [_word(10, 90, 300, "LeftReal"), _word(110, 160, 300, "RightReal")],
    ]
    assert not textlayer._gutter_is_key_value_artifact((90, 110), lines)


def test_two_value_colons_on_one_line_do_not_hide_the_column_gutter():
    """A transcript may vertically centre both values between bilingual
    labels, leaving ``: left value    : right value`` on one baseline.
    The second colon begins the other column; it is not the only
    label/value separator on the line and must not suppress the gutter.
    """
    line = [
        _word(185, 188, 100, ":"),
        _word(195, 220, 100, "Left"),
        _word(425, 428, 100, ":"),
        _word(435, 470, 100, "Right"),
    ]
    assert not textlayer._is_single_key_value_gap(line, line[2], line[3])
    assert not textlayer._is_single_key_value_gap(line, line[1], line[2])


def test_one_value_colon_still_marks_a_key_value_gap():
    line = [_word(40, 90, 100, "Label"), _word(110, 113, 100, ":"),
            _word(120, 160, 100, "Value")]
    assert textlayer._is_single_key_value_gap(line, line[0], line[1])


def test_a_wide_gap_that_merely_contains_the_band_does_not_count():
    """`tes7`'s signature line ("Rektor ... Wakil Rektor") also has words
    on both sides of the label/colon band, but 434pt apart -- the band is
    a small slice of one big blank region that row doesn't itself observe
    as a boundary, so it must not read as a real column vote. Without the
    tightness check this line would look identical to
    test_a_tight_real_split_at_the_same_band_is_not_dismissed and wrongly
    keep the artifact gutter alive.

    Catches: comparing only whether words exist on both sides of the
    band, ignoring how far apart they actually are."""
    lines = [
        [_word(10, 90, 100, "Label1"), _word(110, 115, 100, ":"),
         _word(118, 160, 100, "Val1")],
        [_word(10, 90, 115, "Label2"), _word(110, 115, 115, ":"),
         _word(118, 160, 115, "Val2")],
        [_word(10, 50, 300, "Left"), _word(300, 340, 300, "Right")],
    ]
    assert textlayer._gutter_is_key_value_artifact((90, 110), lines)


def test_a_translation_row_under_its_key_value_row_is_that_row_s_evidence():
    """`tes5` page 1, isolated: a bilingual form prints each `label :
    value` row with its translation directly under it, at the same x
    positions but with no colon. The band between the labels and their
    colons is page-wide and the translation row straddles it tightly, so
    under the every-crossing-is-a-colon-pair rule the band was called a
    real column edge and the page split there -- gluing the right-hand
    labels onto the left-hand column. A colonless row whose right-hand
    text starts where the value of the key/value row above it starts is
    that row's twin and the same evidence.

    Catches: the pre-fix rule (returns False on the translation row)."""
    lines = [
        [_word(10, 90, 100, "Label1"), _word(110, 115, 100, ":"),
         _word(118, 160, 100, "Val1")],
        [_word(10, 90, 115, "Translation1"), _word(118, 160, 115, "VAL1")],
    ]
    assert textlayer._gutter_is_key_value_artifact((90, 110), lines)


def test_a_colonless_row_not_aligned_to_the_value_above_keeps_the_band_real():
    """The twin rule needs the alignment: a colonless row whose right-hand
    text starts somewhere else is a genuine crossing, and the band
    survives as a real column edge.

    Catches: accepting any colonless row after a key/value row."""
    lines = [
        [_word(10, 90, 100, "Label1"), _word(110, 115, 100, ":"),
         _word(118, 160, 100, "Val1")],
        [_word(10, 90, 115, "LeftReal"), _word(130, 160, 115, "RightReal")],
    ]
    assert not textlayer._gutter_is_key_value_artifact((90, 110), lines)


def test_a_colonless_row_with_no_key_value_row_above_keeps_the_band_real():
    """Alignment alone is not enough either: the row above must be a
    key/value crossing of this band, or the colonless row has nothing to
    be the twin of.

    Catches: carrying the value x across a row that is not key/value."""
    lines = [
        [_word(10, 90, 100, "Label1"), _word(110, 115, 100, ":"),
         _word(118, 160, 100, "Val1")],
        [_word(10, 50, 115, "Short"), _word(118, 160, 115, "Other")],
        [_word(10, 90, 130, "LeftReal"), _word(118, 160, 130, "RightReal")],
    ]
    # Line 2 is a loose crossing (gap 68 against a 20pt band) so it is
    # not evidence itself, but it ends the key/value row's reach.
    assert not textlayer._gutter_is_key_value_artifact((90, 110), lines)


def test_a_bilingual_biodata_band_splits_into_its_two_key_value_columns(
        tmp_path):
    """`tes5` page 1 end to end. A centred title crosses the real gutter
    between the two biodata columns (so the page-wide scan cannot see
    it), while the band between the right-hand labels and their colons
    IS page-wide. Ingest produced ONE block 'Name : Alice Smith PhD
    Department' ... holding the left-hand pairs and the right-hand
    labels, and a second block holding the right-hand values alone.

    Two mechanisms are pinned at once, because the page needs both:
    - the label/colon band is dismissed as a key/value artifact even
      though its translation rows carry no colon
      (`_gutter_is_key_value_artifact`), so the page falls through to
      `_mixed_column_groups`;
    - there, the last two left-hand rows ('Faculty : Agriculture' and
      its translation) are longer than the shortest left-hand row, so
      they do not clear the UNION of the two-column gaps; they join the
      left column because they clear the gaps' CORE and sit directly
      under the column's previous row (`_continues_column`).

    Catches: the pre-fix state, where the blocks come out as
    ['TRANSCRIPT TITLE', 'Name : Alice Smith PhD Department : ...
    Program Studi', ...] -- the right-hand labels fused onto the left
    column; and, with only the first mechanism, a fourth block 'Faculty
    : Agriculture\nFakultas AGRICULTURE' emitted as spanning text."""
    from fpdf import FPDF

    pdf = FPDF(unit="pt", format=(600, 400))
    pdf.add_page()
    pdf.set_font("Courier", size=10)
    pdf.text(250, 60, "TRANSCRIPT TITLE")
    rows = [
        (100, [(40, "Name"), (140, ":"), (150, "Alice Smith PhD"),
               (300, "Department"), (400, ":"), (410, "Agribusiness")]),
        (112, [(40, "Nama"), (150, "ALICE"),
               (300, "Program Studi"), (410, "AGRIBUSINESS")]),
        (124, [(40, "Student Number"), (140, ":"), (150, "12345"),
               (300, "Level"), (400, ":"), (410, "Bachelor")]),
        (136, [(40, "Nomor Induk"), (150, "12345"),
               (300, "Jenjang"), (410, "BACHELOR")]),
        (148, [(40, "Faculty"), (140, ":"), (150, "Agriculture")]),
        (160, [(40, "Fakultas"), (150, "AGRICULTURE")]),
    ]
    for y, words in rows:
        for x, text in words:
            pdf.text(x, y, text)
    source = tmp_path / "bilingual-biodata.pdf"
    pdf.output(source)

    with pdfplumber.open(source) as document:
        blocks = textlayer.extract_blocks(document.pages[0], 1)

    assert [block["text"] for block in blocks] == [
        "TRANSCRIPT TITLE",
        "Name : Alice Smith PhD\nNama ALICE\nStudent Number : 12345\n"
        "Nomor Induk 12345\nFaculty : Agriculture\nFakultas AGRICULTURE",
        "Department : Agribusiness\nProgram Studi AGRIBUSINESS\n"
        "Level : Bachelor\nJenjang BACHELOR",
    ]


def _mixed_page(extra_line):
    """A mixed page whose two-column gaps do not stack: three rows with
    the gap x 240-300 and two with x 120-300, so the support band is x
    121-300 but its best-supported core is x 241-300. `extra_line` is
    one more left-only line whose fate the test asks about."""
    words = [_word(250, 350, 20, "TITLE")]
    for top in (100, 112, 124):
        words += [_word(40, 240, top, "Left"), _word(300, 500, top, "Right")]
    for top in (136, 148):
        words += [_word(40, 120, top, "Short"), _word(300, 500, top, "Right")]
    return words + extra_line


def test_a_left_only_row_directly_under_its_column_continues_it():
    """'Faculty : Agriculture' on the `tes5` shape: x1 200 does not clear
    the union band (121) but clears the core (241), and it sits 2pt
    under the column's previous row.

    Catches: testing one-sided rows against the union band only (the
    pre-fix rule: the row becomes spanning text)."""
    groups = textlayer._mixed_column_groups(
        _mixed_page([_word(40, 200, 160, "Continues")]), 600.0)
    assert groups is not None
    spanning, left, _right = groups
    assert "Continues" in [word["text"] for word in left]
    assert "Continues" not in [word["text"] for word in spanning]


def test_a_left_only_row_far_below_its_column_does_not_continue_it():
    """The `tes7` guard: the same row 42pt below the column's last line
    (four line heights) is not that column's continuation, however well
    it clears the core. It was spanning before and stays spanning.

    Catches: applying the core test without the adjacency gate, which on
    `tes7` page 1 moved '${university_city}, ${tglijasah}' into the right
    column and pushed 'Rektor' from +23.8pt to +28.6pt off its source
    y."""
    groups = textlayer._mixed_column_groups(
        _mixed_page([_word(40, 200, 200, "Stray")]), 600.0)
    assert groups is not None
    spanning, left, _right = groups
    assert "Stray" in [word["text"] for word in spanning]
    assert "Stray" not in [word["text"] for word in left]


def test_a_band_no_row_straddles_is_not_dismissed():
    """Nothing to learn from a page where no line even reaches across the
    candidate band -- it must not be dismissed on silence.

    Catches: treating an empty `saw_crossing` as `True` by default."""
    lines = [[_word(200, 300, 100, "Somewhere")]]
    assert not textlayer._gutter_is_key_value_artifact((90, 110), lines)


def test_key_value_rows_stay_intact_when_real_columns_establish_gutter(
        centered_key_value_pdf, tmp_path):
    ingest(centered_key_value_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)

    assert [block["text"] for block in blocks] == [
        "CENTERED KEY VALUE DETAILS FOR CONSERVATIVE COLUMN DETECTION",
        "Name : Alice\nRole : Engineer",
        "Left column evidence 1.\nLeft column evidence 2.",
        "Right column evidence 1.\nRight column evidence 2.",
        "FULL WIDTH ENDING AFTER KEY VALUE AND COLUMNS",
    ]


def test_tight_same_font_columns_do_not_merge_across_spanning_lines(tmp_path):
    from fpdf import FPDF

    pdf = FPDF(unit="pt", format=(600, 300))
    pdf.add_page()
    pdf.set_font("Courier", size=10)
    heading = "FULL WIDTH HEADING " + "across " * 9
    middle = "FULL WIDTH MIDDLE " + "across " * 9
    ending = "FULL WIDTH ENDING " + "across " * 9
    for y, text in [(90, heading), (110, middle), (130, ending)]:
        pdf.text(50, y, text.rstrip())
    for y, suffix in [(100, "before"), (120, "after")]:
        pdf.text(60, y, f"Left column {suffix} boundary")
        pdf.text(340, y, f"Right column {suffix} boundary")
    source = tmp_path / "tight-mixed.pdf"
    pdf.output(source)

    with pdfplumber.open(source) as document:
        blocks, lines = textlayer.extract_blocks_with_lines(document.pages[0], 1)

    assert [block["text"] for block in blocks] == [
        heading.rstrip(), "Left column before boundary",
        "Right column before boundary", middle.rstrip(),
        "Left column after boundary", "Right column after boundary",
        ending.rstrip(),
    ]
    assert len(lines) == 7
    assert [line["block"] for line in lines] == [block["id"] for block in blocks]


def test_page_range_limits_the_work(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp", pages="1")
    assert manifest["pages"] == 1


def test_toc_is_built_from_headings(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert [entry["text"] for entry in manifest["toc"]] == [
        fixtures.GROUND_TRUTH["text"]["heading"],
        fixtures.GROUND_TRUTH["text"]["page2_heading"]]


def test_inline_bold_does_not_fragment_a_paragraph(inline_bold_pdf, tmp_path):
    """Bolded words mid-paragraph should not trigger block breaks.

    Regression test: an earlier version split blocks on bold-state changes,
    causing inline bold text to fragment a paragraph into multiple blocks.
    """
    ingest(inline_bold_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    body_blocks = [b for b in blocks if b["role"] == "body"]
    assert len(body_blocks) == 1, f"Expected 1 body block, got {len(body_blocks)}"
    # Verify the block contains both regular and bold text by checking that
    # the entire paragraph is present, including both regular and bold runs.
    block_text = body_blocks[0]["text"]
    assert "regular text" in block_text  # regular text that bookends the paragraph
    assert "bold information" in block_text  # the bold section in the middle


# --- where one word ends and the next begins (textlayer.WORD_GAP_EM) -------
#
# pdfplumber's own word gap is a flat 3pt regardless of type size, which is
# only ever right for one size. Small body type sets a real space narrower
# than that, so two words weld into one and nothing downstream can tell
# they were ever separate. WORD_GAP_EM measures the gap in ems instead.
# The two tests below pin both edges of that threshold: it must be small
# enough to see a real space at 8.5pt type, and large enough that ordinary
# glyph placement inside a word is never mistaken for one.


def test_a_real_space_narrower_than_3pt_still_separates_two_words(tmp_path):
    """Regression (tes8): 'Beban SKS Maks Sem. yang akan Datang 24' came out
    as '...Datang24'.

    The source sets that space by moving the text cursor, not by drawing a
    space glyph, so all pdfplumber has to go on is the 2.8pt gap it leaves
    -- under its 3pt default, hence one word. The gap is real: poppler's
    `pdftotext -bbox` reads the two as separate words, and the page renders
    with a visible space. This fixture reproduces the shape exactly:
    Helvetica at 8.5pt, whose own space advance is 2.363pt, with the two
    words placed 2.8pt apart.
    """
    from fpdf import FPDF

    pdf = FPDF(unit="pt", format=(300, 120))
    pdf.add_page()
    pdf.set_font("Helvetica", size=8.5)
    left = 20.0
    pdf.text(left, 40, "Datang")
    gap_start = left + pdf.get_string_width("Datang")
    assert pdf.get_string_width(" ") < 3.0, "sanity: the real space is under 3pt"
    pdf.text(gap_start + 2.8, 40, "24")
    source = tmp_path / "narrow-space.pdf"
    pdf.output(source)

    with pdfplumber.open(source) as document:
        blocks = textlayer.extract_blocks(document.pages[0], 1)
        _, lines = textlayer.extract_blocks_with_lines(document.pages[0], 1)

    assert [block["text"] for block in blocks] == ["Datang 24"]
    # The split has to reach the per-word geometry too, not just the text:
    # that is what the layout converters lay ink down from.
    assert [run["words"] for run in lines[0]["runs"]] == [
        [[20.0, 47.4], [50.2, 59.65]]
    ]


def test_placement_gaps_inside_one_word_do_not_split_it(tmp_path):
    """The other edge of WORD_GAP_EM: a gap far narrower than the font's own
    space is not a space, and must not start a new word.

    Both cases are taken from the corpus. tes3 abuts a colon against its
    value with a 0.068em hairline (':FIKes/Transkrip/...'), which renders as
    no space at all. tes7 places display type letter by letter, leaving
    ~0.04em between glyphs inside a single word -- at 24pt those gaps are a
    whole point wide, so a threshold that judged them in points rather than
    ems would shatter the word into letters.
    """
    from fpdf import FPDF

    pdf = FPDF(unit="pt", format=(400, 160))
    pdf.add_page()
    pdf.set_font("Helvetica", size=8.5)
    x = 20.0
    pdf.text(x, 40, ":")
    pdf.text(x + pdf.get_string_width(":") + 0.58, 40, "FIKes/Transkrip/2025")
    pdf.set_font("Helvetica", size=24)
    x = 20.0
    for letter in "Rector":
        pdf.text(x, 100, letter)
        x += pdf.get_string_width(letter) + 0.9
    source = tmp_path / "hairline-gaps.pdf"
    pdf.output(source)

    with pdfplumber.open(source) as document:
        blocks = textlayer.extract_blocks(document.pages[0], 1)

    assert [block["text"] for block in blocks] == [
        ":FIKes/Transkrip/2025", "Rector"]


# --- page_kind boundary: sparse text is not, by itself, a scan -------------
#
# Regression coverage for Task 6: page_kind used to treat MIN_CHARS_DIGITAL
# as an absolute floor, so a page with an embedded image and a short caption
# (few characters) was misclassified "scanned" even though its text layer
# was perfectly readable. The fix only calls a sparse-text page "scanned"
# when a raster image also covers most of the page.


def test_image_with_caption_page_classifies_as_digital(image_pdf, tmp_path):
    """A figure page (small embedded image + an 8-char 'Figure 1' caption)
    is genuinely digital: the image is incidental, not page-covering, and the
    caption is real extractable text, not an OCR artifact."""
    with pdfplumber.open(image_pdf) as pdf:
        assert detect.page_kind(pdf.pages[0]) == "digital"

    manifest = ingest(image_pdf, tmp_path / "dp")  # defaults: ocr="auto"
    assert manifest["kind"] == "digital"
    pack = DocPack.open(tmp_path / "dp")
    assert "Figure 1" in pack.page_md(1)


def test_full_page_scan_still_classifies_as_scanned(scanned_pdf):
    """Must not regress: a full-page raster with no text layer at all is
    still 'scanned'. This is what makes OCR fire in Task 7."""
    with pdfplumber.open(scanned_pdf) as pdf:
        assert detect.page_kind(pdf.pages[0]) == "scanned"


class _FakePage:
    """Minimal stand-in for a pdfplumber Page, exposing only what
    detect.page_kind reads (chars, images, width, height). Cheaper than
    building a real stamped-scan PDF fixture just to pin this boundary."""

    def __init__(self, num_chars, images, width, height):
        self.chars = [{}] * num_chars
        self.images = images
        self.width = width
        self.height = height


def test_tall_long_paragraph_is_never_a_heading(tall_body_pdf, tmp_path):
    """Fix 2, textlayer path: a paragraph set at 14pt against an 11pt page
    baseline (14/11 = 1.27 clears HEADING_SIZE_RATIO) but wrapped across
    many lines must stay "body". Real headings run 1-3 lines; this block
    scores as a heading on size alone, and the length gate is what stops
    it -- see roles.HEADING_MAX_LINES.
    """
    ingest(tall_body_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    tall_block = next(b for b in blocks if "tall0" in b["text"])
    assert tall_block["font"]["size"] == 14.0  # sanity: size alone would score "heading"
    assert tall_block["role"] == "body"


def test_wrapped_two_line_heading_still_classified_as_heading(
        wrapped_heading_pdf, tmp_path):
    """Fix 2 must not be too aggressive: a real heading that wraps across
    two lines (e.g. a long title set narrow, as in a two-column layout)
    is still within HEADING_MAX_LINES and must still read "heading".
    """
    ingest(wrapped_heading_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    heading_block = next(b for b in blocks if "Wrapped Heading" in b["text"])
    assert heading_block["text"].count("\n") + 1 > 1  # sanity: genuinely wraps
    assert heading_block["role"] == "heading"


def test_multiline_heading_renders_as_one_markdown_heading_and_single_line_toc(
        wrapped_heading_pdf, tmp_path):
    """Finding E: a heading block whose raw text spans multiple physical
    lines (pdfplumber correctly grouped them into one block, joined with
    real '\\n' separators -- see _make_block) must still render as ONE
    coherent markdown heading, and must contribute a single-line string to
    the manifest's toc and pages_index[n]["heading"]. Before the fix,
    blocks_to_markdown emitted f"## {block['text']}" verbatim: the
    embedded newline broke out of the "## " prefix and the second (and any
    further) line fell out as an orphaned bare paragraph, while the toc/
    heading-index entries carried the raw "\\n" through to consumers that
    assume one line per entry.

    wrapped_heading_pdf (tests/fixtures.py) already produces exactly this
    condition -- a real heading wrapping across two physical lines -- so
    it is reused here rather than building a new fixture.
    """
    manifest = ingest(wrapped_heading_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    blocks = pack.page_blocks(1)
    heading_block = next(b for b in blocks if "Wrapped Heading" in b["text"])
    assert heading_block["text"].count("\n") >= 1  # sanity: still genuinely multi-line at the source

    md = pack.page_md(1)
    heading_lines = [line for line in md.splitlines() if line.startswith("## ")]
    assert len(heading_lines) == 1, "must render as exactly one markdown heading line"
    rendered_heading = heading_lines[0]
    # No orphaned line: every word from the raw (multi-line) block text
    # must appear as part of that single rendered heading line, not as a
    # separate bare paragraph below it.
    for word in heading_block["text"].split():
        assert word in rendered_heading, (
            f"{word!r} from the heading fell out of the rendered '## ' line -- "
            "it likely rendered as an orphaned paragraph instead")
    assert "\n" not in rendered_heading

    toc_entry = next(e for e in manifest["toc"] if e["page"] == 1)
    assert "\n" not in toc_entry["text"]

    page_entry = next(p for p in manifest["pages_index"] if p["n"] == 1)
    assert "\n" not in page_entry["heading"]


def test_gap_threshold_tolerates_real_document_gap_texture():
    """Fix 3 regression, unit level: these are the literal measured gaps
    (rounded to 2dp) from a real academic transcript's page-1 header
    cluster (see textlayer.py's BLOCK_GAP_FACTOR retirement note) --
    fifteen 1.55pt gaps and thirty-four 1.85pt gaps, two ordinary line
    pitches within the SAME visual block (not noise, not a break), plus a
    couple of still-unremarkable 2.9pt and 4.0pt gaps, followed by the
    document's very next real gap: a genuine 13.1pt section break.

    Because the 1.85pt pitch is an outright majority of this cluster, its
    raw median absolute deviation is EXACTLY zero -- this is the "uniform
    table" case this task warns about, arising here not from a contrived
    all-identical list but from ordinary real-document repetition. Without
    MIN_GAP_SPREAD, the threshold collapses onto the median (1.85) itself,
    so the unremarkable 2.9pt and 4.0pt gaps would spuriously exceed it
    and split -- confirmed by hand: dropping the floor took one real
    transcript's page-1 block count from 3 to 47 and shattered this
    repo's own tight_ledger fixture's 14-line header cluster into
    fragments.
    """
    cluster = [1.55] * 15 + [1.85] * 34 + [2.9, 2.9, 4.0]
    threshold = textlayer._gap_threshold(cluster + [13.1])
    assert all(gap <= threshold for gap in cluster), (
        f"threshold {threshold} split an ordinary, non-break cluster gap")
    assert 13.1 > threshold, "the real section break must still split"


def test_a_gap_of_many_line_heights_always_breaks_a_block():
    """`holdout15` page 2's left column: three key/value lines at 156-195,
    then 'Catatan:' at 539 and 'Powered by TCPDF' at 840 -- gaps of 5, 4,
    344 and 291pt. With exactly `MIN_GAPS_FOR_SPREAD` gaps the
    self-calibrated rule runs, and with half of them huge its median is
    148 and its spread 143, so the threshold (722pt) clears every gap on
    the page: 'Catatan:' 344pt below 'JENIS KELAMIN' joined its block, a
    393pt block the flow then set as one paragraph, and the page after
    it started 415pt low. The statistic is a texture test between
    neighbouring lines; a gap of `MAX_GAP_LINE_HEIGHTS` line heights is
    a break whatever the page's texture says."""
    def line(top, bottom):
        return [{"top": top, "bottom": bottom, "size": 10.0, "text": "x",
                 "x0": 12.0, "x1": 200.0}]

    jenis, catatan = line(185.0, 195.0), line(539.0, 549.0)
    gaps = [5.0, 4.0, 344.0, 291.0]
    limit = textlayer._gap_threshold(gaps, [10.0] * 5)
    assert limit > 344.0, "the premise: the statistic alone would not split"
    assert textlayer._starts_new_block(catatan, jenis, limit)
    # An ordinary paragraph gap under the same limit still does not.
    assert not textlayer._starts_new_block(line(200.0, 210.0), jenis, limit)


def test_tight_leading_table_no_longer_collapses_into_one_block(
        tight_ledger_pdf, tmp_path):
    """Fix 3 regression, textlayer path: a page with two tightly-leaded
    clusters of lines (same font size throughout, so STYLE_SIZE_TOLERANCE
    contributes nothing) separated by one real section-break gap that is
    nonetheless smaller than the old height-derived threshold. The old
    BLOCK_GAP_FACTOR-based logic swallowed the whole 44-line page into a
    single block (confirmed by hand before this fixture existed); the new
    gap-self-calibrated threshold must split on the section break.

    Both directions are asserted: the split must happen (no
    under-segmentation -- this is the whole point of the fix) AND each
    tight cluster must stay intact as one block (no over-segmentation --
    the opposite failure mode this task explicitly warns is just as
    damaging).
    """
    ingest(tight_ledger_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    n1 = fixtures.GROUND_TRUTH["tight_ledger"]["header_lines"]
    n2 = fixtures.GROUND_TRUTH["tight_ledger"]["table_lines"]

    assert len(blocks) >= 2, (
        f"expected the section break to split the page, got {len(blocks)} "
        f"block(s) -- under-segmentation regressed")
    largest = max(b["text"].count("\n") + 1 for b in blocks)
    assert largest < n1 + n2, (
        f"largest block has {largest} lines out of {n1 + n2} total -- "
        f"the page did not split at all")

    header_block = next(b for b in blocks if "Field 0:" in b["text"])
    assert header_block["text"].count("\n") + 1 == n1, (
        "header cluster fragmented -- over-segmentation regressed")
    table_block = next(b for b in blocks if "Row 0 " in b["text"])
    assert table_block["text"].count("\n") + 1 == n2, (
        "table cluster fragmented -- over-segmentation regressed")


class _FakeTextPage:
    """Minimal stand-in for a pdfplumber Page exposing only what
    textlayer.extract_blocks reads (extract_words, width, chars). Driving
    extract_blocks with hand-built word dicts is cheaper and more precise
    here than authoring a real PDF fixture: it pins the title's and
    address's top/bottom coordinates exactly, so the ~200pt gap under
    test is exact rather than at the mercy of a font's rendered metrics.
    `chars` defaults to empty -- these tests don't exercise colour, and an
    empty char list makes _assign_colors a no-op (every block's colour
    comes back None).
    """

    def __init__(self, words, width=595.0, chars=None):
        self._words = words
        self.width = width
        self.chars = chars if chars is not None else []

    def extract_words(self, extra_attrs=None, **kwargs):
        # **kwargs so a tolerance setting (x_tolerance_ratio, and anything
        # added later) reaches a real Page without this double having to
        # reimplement it: the words are handed in already segmented, so
        # there is nothing here for a tolerance to act on.
        return self._words


def test_cover_page_with_one_huge_gap_still_splits(tmp_path):
    """Fix 4 regression: a two-line cover page -- a title, then an
    address block ~200pt below it -- must still split into two blocks.

    This is the concrete harm from the round-3 self-calibrating gap
    threshold: with only one gap in the column, median(gaps) == the gap
    itself and MAD floors to MIN_GAP_SPREAD, so
    threshold = gap + BLOCK_GAP_MAD_FACTOR * MIN_GAP_SPREAD is always
    bigger than the gap -- the column could never split, regardless of
    how large the real gap is (verified by hand for gaps of 5, 20, 50,
    100, and 300pt). The old, retired height-based rule split this exact
    shape of page correctly; the self-calibrated rule regressed it.
    """
    # Both lines share one font size so STYLE_SIZE_TOLERANCE contributes
    # nothing (mirrors the tight_ledger fixture's same discipline) --
    # only the gap logic is under test here, not the size-change rule.
    title = {"text": "Cover Title", "x0": 50.0, "x1": 200.0,
              "top": 40.0, "bottom": 54.0,
              "fontname": "Helvetica", "size": 12.0}
    address = {"text": "123 Main St, Springfield", "x0": 50.0, "x1": 260.0,
               "top": 240.0, "bottom": 253.0,
               "fontname": "Helvetica", "size": 12.0}
    gap = address["top"] - title["bottom"]
    assert 150.0 <= gap <= 250.0, f"sanity: gap {gap} out of the intended range"

    blocks = textlayer.extract_blocks(_FakeTextPage([title, address]), page_no=1)

    assert len(blocks) == 2, (
        f"expected the ~{gap}pt gap to split title from address, got "
        f"{len(blocks)} block(s) -- the too-few-gaps regression is back")
    assert blocks[0]["text"] == "Cover Title"
    assert blocks[1]["text"] == "123 Main St, Springfield"


# --- table/prose de-duplication: extract_blocks(table_bboxes=...) ----------
#
# tables.extract_tables and extract_blocks used to read the same words on a
# page with zero coordination, so a table's cell text also ended up
# duplicated inside a giant body block. The fix: any word whose center
# falls inside a given table bbox is excluded from block-building, and one
# role=="table" stub block stands in for it instead, positioned by the
# table's own bbox so reading order is preserved.


def test_extract_blocks_drops_table_words_and_emits_positioned_stub():
    """A table sitting between a heading and a later paragraph must: (a)
    contribute none of its own words to any prose block, (b) still show up
    as exactly one role=="table" block, and (c) sit in its true reading
    position (between the heading and the paragraph), not just be appended
    at the end -- otherwise a page with a table followed by more prose
    would read out of order.
    """
    heading = {"text": "Report", "x0": 50.0, "x1": 150.0,
              "top": 20.0, "bottom": 34.0,
              "fontname": "Helvetica-Bold", "size": 18.0}
    # A word that would sit "inside" the table's bbox -- must never survive
    # into any block's text, even though nothing here builds a real table
    # from it (table_bboxes is supplied directly, as ingest/__init__.py
    # would supply it from tables.extract_tables).
    table_word = {"text": "TABLEDATA", "x0": 60.0, "x1": 140.0,
                 "top": 100.0, "bottom": 112.0,
                 "fontname": "Helvetica", "size": 10.0}
    prose = {"text": "Conclusion", "x0": 50.0, "x1": 150.0,
             "top": 300.0, "bottom": 312.0,
             "fontname": "Helvetica", "size": 10.0}
    table_bboxes = [{"id": "p0001_t01", "bbox": [40.0, 80.0, 200.0, 150.0]}]

    blocks = textlayer.extract_blocks(
        _FakeTextPage([heading, table_word, prose]), page_no=1,
        table_bboxes=table_bboxes)

    assert [b["role"] for b in blocks] == ["heading", "table", "body"], (
        "table stub must sit between the heading and the paragraph by "
        "reading position, not be appended at the end")
    assert blocks[0]["text"] == "Report"
    assert blocks[2]["text"] == "Conclusion"
    for block in blocks:
        assert "TABLEDATA" not in block["text"], (
            "the table's own word leaked into a block's text")
    assert blocks[1]["bbox"] == [40.0, 80.0, 200.0, 150.0]
    assert [b["id"] for b in blocks] == ["p0001_b01", "p0001_b02", "p0001_b03"]
    assert [b["order"] for b in blocks] == [0, 1, 2]


def test_extract_blocks_without_table_bboxes_is_unaffected():
    """table_bboxes defaults to None, so every existing caller (e.g. the
    two positional-arg call this repo's own tests and ingest/__init__.py's
    OCR-never-fires-tables edge cases used before this fix) keeps working
    unchanged."""
    heading = {"text": "Report", "x0": 50.0, "x1": 150.0,
              "top": 20.0, "bottom": 34.0,
              "fontname": "Helvetica-Bold", "size": 18.0}
    # A second, smaller-font word establishes a body-size baseline the
    # heading can actually score against -- with only one word on the
    # page, body_size == its own size and it can never clear
    # HEADING_SIZE_RATIO against itself.
    prose = {"text": "Conclusion", "x0": 50.0, "x1": 150.0,
             "top": 300.0, "bottom": 312.0,
             "fontname": "Helvetica", "size": 10.0}
    blocks = textlayer.extract_blocks(_FakeTextPage([heading, prose]), page_no=1)
    assert len(blocks) == 2
    assert blocks[0]["role"] == "heading"
    assert blocks[0]["text"] == "Report"
    assert blocks[1]["role"] == "body"


def test_blocks_to_markdown_renders_table_stub_as_short_reference():
    """A role=='table' block must render its short reference text -- never
    a '## ' heading line, and never (by construction, since the stub's own
    text never holds cell data) any of the table's raw content.
    """
    blocks = [
        {"role": "heading", "text": "Report", "id": "p0001_b01"},
        {"role": "table",
         "text": "[table p0001_t01 -- see tables/p0001_t01.csv]",
         "id": "p0001_b02"},
        {"role": "body", "text": "Conclusion", "id": "p0001_b03"},
    ]
    md = textlayer.blocks_to_markdown(blocks)
    assert "## Report" in md
    assert "[table p0001_t01 -- see tables/p0001_t01.csv]" in md
    assert "## [table" not in md
    assert "Conclusion" in md


def test_full_page_image_with_a_stamped_page_number_is_scanned():
    """A page that looks like a real scan: a full-page raster image with
    only a handful of characters on it (e.g. a page number a scanner
    stamped on). Unlike the caption case above, the image dominates the
    page here, so this is 'scanned'."""
    page = _FakePage(
        num_chars=3,  # e.g. a stamped page number, well under MIN_CHARS_DIGITAL
        images=[{"x0": 0, "x1": 595, "top": 0, "bottom": 842}],
        width=595,
        height=842,
    )
    assert detect.page_kind(page) == "scanned"


def test_block_font_carries_family_weight_slant_and_colour(
        heading_prose_table_pdf, tmp_path):
    """The raw `name`/`size` keep their meaning; the derived facts are
    added beside them so a converter never has to parse a font name."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(heading_prose_table_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    text_blocks = [b for b in blocks if b["role"] != "table"]
    assert text_blocks, "fixture should have at least one text block"

    for block in text_blocks:
        font = block["font"]
        # Existing contract, unchanged.
        assert set(("name", "size")) <= set(font)
        # New, additive.
        assert isinstance(font["family"], str)
        assert isinstance(font["bold"], bool)
        assert isinstance(font["italic"], bool)
        # No subset prefix survives into `family` -- Word would substitute.
        assert "+" not in font["family"]
        assert font["color"] is None or font["color"].startswith("#")


def test_block_font_family_strips_the_subset_prefix_from_a_real_document():
    """Pinned against this repo's own example document, whose text layer
    uses LiberationSerif with a 'BAAAAA+'/'CAAAAA+' subset prefix."""
    import pathlib
    from dockit.ingest import fonts
    import pdfplumber

    src = pathlib.Path("example_dokumen/79d7470c-7a04-456b-8cc7-b8a903840ba8.pdf")
    if not src.is_file():
        import pytest
        pytest.skip("real example document not present")
    with pdfplumber.open(src) as pdf:
        names = {w["fontname"] for w
                 in pdf.pages[0].extract_words(extra_attrs=["fontname"])}
    families = {fonts.describe(n)["family"] for n in names}
    assert families == {"LiberationSerif"}


def test_every_block_shares_the_same_six_font_keys_including_table_stubs(
        heading_prose_table_pdf, tmp_path):
    """A page's blocks.json must not mix `font` shapes by role: a table
    stub stands in for a region whose font was genuinely never measured,
    so it reports the same six keys as a text block, with the three
    unmeasurable ones as `None` -- never three keys on one role and six
    on another, which would be a latent trap for any consumer (e.g.
    docx_exact._stub_region) that reads a block's font without checking
    its role first.
    """
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(heading_prose_table_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)
    assert any(b["role"] == "table" for b in blocks), (
        "fixture should have at least one table stub block")

    expected_keys = {"name", "size", "family", "bold", "italic", "color"}
    for block in blocks:
        assert set(block["font"]) == expected_keys, (
            f"block {block['id']!r} (role={block['role']!r}) font keys "
            f"{sorted(block['font'])} != {sorted(expected_keys)}")
        if block["role"] == "table":
            assert block["font"]["name"] == ""
            assert block["font"]["size"] == 0.0
            assert block["font"]["family"] is None
            assert block["font"]["bold"] is None
            assert block["font"]["italic"] is None


def test_table_only_page_still_gets_its_stub_colours_assigned(
        table_only_pdf, tmp_path):
    """Fix-round regression: extract_blocks(table_bboxes=...) has two exit
    paths that build table-stub blocks -- the early `if not words:` branch
    (every word on the page belongs to a table, so none are left for
    prose) and the general path below it. Both must call _assign_colors
    on the stubs before returning, not just the general one: page.chars
    still holds real, measurable colour inside the table's bbox even when
    the page has no prose at all, and a stub's `color` must not stay
    unresolved for the sole reason that the page happened to have no
    non-table words.
    """
    from dockit.ingest import ingest
    from dockit.docpack import DocPack

    ingest(table_only_pdf, tmp_path / "dp")
    blocks = DocPack.open(tmp_path / "dp").page_blocks(1)

    assert blocks, "table-only page should still produce stub block(s)"
    assert all(b["role"] == "table" for b in blocks), (
        "a table-only page must have no non-table words at all -- "
        "otherwise this test isn't exercising the `if not words:` branch")

    for block in blocks:
        font = block["font"]
        assert font["family"] is None
        assert font["bold"] is None
        assert font["italic"] is None
        # The one key this test exists for: colour must be resolved from
        # page.chars even on this early-return path, not left unknown.
        assert font["color"] == "#000000"


def test_a_line_record_carries_the_baseline_its_text_matrix_names(
        text_pdf, tmp_path):
    """A line's bbox runs from `baseline + Descent` up one font size,
    and `Descent` is whatever the PDF's font descriptor says (0.20em on
    `tes3`, 0.44 on `tes11`), so the bbox alone cannot say where the
    glyphs sit on it. `fonts.baseline_in` reads the text matrix's `f`,
    which IS the baseline, and the record carries it -- for the prose
    lines here and for a cell's `line_records` (the same builder).

    Checked against pdfplumber directly: every recorded baseline is the
    page height minus the `f` of a char centred in that line."""
    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    lines = pack.page_lines(1)
    assert lines
    with pdfplumber.open(str(text_pdf)) as pdf:
        page = pdf.pages[0]
        for line in lines:
            x0, top, x1, bottom = line["bbox"]
            assert top < line["baseline"] <= bottom
            inside = [char for char in page.chars
                      if x0 <= (char["x0"] + char["x1"]) / 2 <= x1
                      and top <= (char["top"] + char["bottom"]) / 2 <= bottom]
            assert inside
            expected = sorted(page.height - char["matrix"][5]
                              for char in inside)[len(inside) // 2]
            assert abs(line["baseline"] - expected) < 0.02


def test_a_rotated_or_matrixless_char_yields_no_baseline():
    """Only an upright text matrix names a baseline this way; sheared
    text and a char without a matrix (a hand-built pack) leave the
    record without one, and the consumer falls back to the bbox."""
    from dockit.ingest import fonts

    upright = {"x0": 10, "x1": 20, "top": 100, "bottom": 112, "y1": 700,
               "matrix": (12, 0, 0, 12, 10, 690.5)}
    assert fonts.baseline_in([upright], [0, 95, 30, 115]) == 109.5
    sheared = {**upright, "matrix": (12, 3, -3, 12, 10, 690.5)}
    assert fonts.baseline_in([sheared], [0, 95, 30, 115]) is None
    assert fonts.baseline_in([{k: v for k, v in upright.items()
                               if k != "matrix"}], [0, 95, 30, 115]) is None
    assert fonts.baseline_in([upright], [0, 0, 30, 50]) is None


def test_a_bold_flip_with_a_clear_gap_starts_a_block():
    """4be8866f: 'CATATAN PERKEMBANGAN PRESTASI PER SEMESTER' (bold) 30pt
    under 'NIP. ...' (regular) in a column whose gap statistics put the
    threshold at 72pt. A style flip across more than
    BOLD_FLIP_GAP_LINE_HEIGHTS line heights is a break; the same flip one
    leading down (a bold label over its value) is not."""
    def line(top, fontname):
        return [{"top": top, "bottom": top + 10.0, "size": 9.0, "text": "x",
                 "x0": 174.0, "x1": 440.0, "fontname": fontname}]

    nip = line(556.0, "ABCDEF+Arial")
    title = line(596.0, "ABCDEF+Arial-Bold")
    assert textlayer._starts_new_block(title, nip, 72.0)
    assert not textlayer._starts_new_block(line(568.0, "ABCDEF+Arial-Bold"), nip, 72.0)
    assert not textlayer._starts_new_block(line(596.0, "ABCDEF+Arial"), nip, 72.0)
