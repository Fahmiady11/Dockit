import warnings

import pytest

from dockit.convert import docx_layout as dl


def _reference_pdf():
    """`tes.pdf`, wherever the corpus currently keeps it.

    The document moved from `file_input/` to `example_input/` when the
    corpus was reorganised, and three tests here named the old directory
    outright and started failing with NOT_FOUND. Resolved rather than
    hardcoded, in the same preference order `tests/fidelity/pipeline.py`
    uses, so the next move costs nothing.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    for directory in ("example_input",):
        candidate = root / directory / "tes.pdf"
        if candidate.is_file():
            return candidate
    raise AssertionError(
        "tes.pdf is in neither example_input")


def test_apply_page_geometry_repeats_size_and_margins():
    import pytest
    from docx import Document

    section = Document().sections[0]
    dl._apply_page_geometry(section, 612.0, 792.0, (54.0, 55.0, 36.0, 20.0))

    assert section.page_width.pt == pytest.approx(612.0, abs=0.05)
    assert section.page_height.pt == pytest.approx(792.0, abs=0.05)
    assert section.left_margin.pt == pytest.approx(54.0, abs=0.05)
    assert section.right_margin.pt == pytest.approx(55.0, abs=0.05)
    assert section.top_margin.pt == pytest.approx(36.0, abs=0.05)
    assert section.bottom_margin.pt == pytest.approx(20.0, abs=0.05)


def test_word_columns_have_explicit_widths_and_reset_without_stale_children():
    from docx import Document
    from docx.oxml.ns import qn

    section = Document().sections[0]
    dl._set_word_columns(section, (210.0, 220.0), 18.0)

    cols = section._sectPr.xpath("./w:cols")[0]
    assert cols.get(qn("w:num")) == "2"
    assert cols.get(qn("w:equalWidth")) == "0"
    assert cols.get(qn("w:space")) == "360"
    child_columns = cols.findall(qn("w:col"))
    assert [int(col.get(qn("w:w"))) for col in child_columns] == [
        4200,
        4400,
    ]
    assert [int(col.get(qn("w:space"))) for col in child_columns] == [360, 360]

    dl._set_word_columns(section, (448.0,), 0.0)
    assert cols.get(qn("w:num")) == "1"
    assert cols.get(qn("w:equalWidth")) == "1"
    assert cols.get(qn("w:space")) is None
    assert cols.findall(qn("w:col")) == []


def test_native_column_break_is_owned_by_the_returned_paragraph():
    from docx import Document
    from docx.oxml.ns import qn

    document = Document()
    paragraph = dl._add_column_break(document)

    breaks = paragraph._p.xpath(".//w:br")
    assert len(breaks) == 1
    assert breaks[0].get(qn("w:type")) == "column"


def test_side_by_side_tables_are_nested_in_one_two_cell_parent_table(
        side_by_side_tables_pdf, tmp_path):
    """Two tables printed beside each other are PARALLEL content, not
    prose flowing down one column and up the next. Native Word columns
    model the second thing, and modelling the first with them is what
    let the two drift apart: on `tes2` they share a top edge in the
    source (both y=327.9 in the IR) and rendered 16.9pt apart, because
    each column's height is negotiated independently by the renderer.

    A one-row, two-cell borderless parent table pins them instead --
    neither side can move relative to the other, whatever the reader
    substitutes for the font. The mechanism is not new here:
    `_emit_paired_grid` has always built exactly this for signature
    blocks, including rendering into a `_Cell` where the emitters expect
    a document. This generalises the same shape to the side-by-side
    TABLE case.

    Catches: falling back to `_set_word_columns` plus a column break for
    this section, which leaves the two tables as siblings in the body
    rather than nested one per cell."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(side_by_side_tables_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    document = Document(str(out))

    parents = [table for table in document.tables
               if len(table.rows) == 1 and len(table.columns) == 2
               and all(cell.tables for cell in table.rows[0].cells)]
    assert len(parents) == 1, (
        f"expected one 2-cell parent holding the pair, found {len(parents)}")
    parent = parents[0]
    for index, cell in enumerate(parent.rows[0].cells):
        assert len(cell.tables) == 1, (
            f"cell {index} holds {len(cell.tables)} nested tables, expected 1")
    # The parent is a positioning frame, so it must not draw itself.
    assert parent.style is None or "Grid" not in (parent.style.name or "")


def test_an_empty_box_beside_the_text_is_drawn_not_discarded(
        photo_placeholder_box_pdf, tmp_path):
    """`tes2` carries a photo placeholder at
    `[476.22, 192.76, 561.26, 306.14]`: a stroked rectangle with no text
    in it at all. Decorations attach to blocks, so a box enclosing none
    had nothing to attach to and was dropped with "matched no block" --
    the user reported it as the missing picture frame.

    It also sits clear of the text column, so no position in the flow
    can hold it: rendered in sequence it would land BELOW the text it
    belongs beside. It needs the same container the side-by-side tables
    got -- one row, two cells -- with the flow in the left cell and the
    frame in the right.

    Catches: dropping the box (the pre-fix state), and drawing it in
    sequence, which would leave the text and the frame in one column
    instead of two."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(photo_placeholder_box_pdf, tmp_path / "dp")
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
                  tmp_path / "o.docx")
    assert not any("matched no block" in str(w.message) for w in record), (
        [str(w.message) for w in record])

    document = Document(str(out))
    parents = [table for table in document.tables
               if len(table.rows) == 1 and len(table.columns) == 2]
    assert parents, "no two-cell container was emitted for the box"
    frame_cells = [cell for table in parents for cell in table.rows[0].cells
                   if cell.tables and not cell.tables[0].rows[0].cells[0].text]
    assert frame_cells, "no empty framed cell holds the box"


def test_the_column_break_paragraph_takes_no_vertical_space():
    """A `w:br w:type="column"` splits its own paragraph: everything
    before it stays in the old column, and the REMAINDER -- here an empty
    line -- opens the new one. Left at Word's document defaults that
    remainder is a full 1.15x line plus 10pt of `space_after`, so every
    right-hand column started roughly one row lower than its left-hand
    neighbour. Measured on `tes2`, whose two side-by-side transcript
    tables share a top edge in the source (both at y=327.9 in the IR) but
    came out 16.9pt apart in the render.

    Catches: dropping any of the three -- an unzeroed `space_after`, an
    unzeroed `space_before`, or an "auto" line rule that scales with the
    font instead of pinning the line to a single point."""
    from docx import Document
    from docx.enum.text import WD_LINE_SPACING

    document = Document()
    fmt = dl._add_column_break(document).paragraph_format
    assert fmt.space_before.pt == 0
    assert fmt.space_after.pt == 0
    assert fmt.line_spacing_rule == WD_LINE_SPACING.EXACTLY
    assert fmt.line_spacing.pt <= 1.0


def _blocks(*specs):
    return [{"role": role, "bbox": bbox} for role, bbox in specs]


def test_text_column_spans_the_body_blocks():
    blocks = _blocks(("body", [70.0, 10.0, 500.0, 20.0]),
                     ("body", [60.0, 30.0, 520.0, 40.0]),
                     ("heading", [200.0, 0.0, 300.0, 8.0]))
    assert dl.text_column(blocks) == [60.0, 520.0]


def test_text_column_ignores_headings_and_tables():
    blocks = _blocks(("heading", [10.0, 0.0, 590.0, 8.0]),
                     ("table", [5.0, 50.0, 595.0, 90.0]),
                     ("body", [70.0, 10.0, 500.0, 20.0]),
                     ("body", [70.0, 30.0, 480.0, 40.0]))
    assert dl.text_column(blocks) == [70.0, 500.0]


def test_text_column_is_unknown_with_too_few_body_blocks():
    assert dl.text_column(_blocks(("body", [70.0, 10.0, 500.0, 20.0]))) is None
    assert dl.text_column([]) is None


def test_a_centred_single_line_is_recognised_against_the_column():
    """The case that matters: a centred title and a left-aligned one have
    identical line geometry, so only the column can tell them apart."""
    column = [60.0, 540.0]
    assert dl.infer_alignment([[240.0, 10.0, 360.0, 22.0]], column) == "center"


def test_a_left_aligned_single_line_is_not_read_as_centred():
    column = [60.0, 540.0]
    assert dl.infer_alignment([[60.0, 10.0, 300.0, 22.0]], column) == "left"


def test_a_single_line_without_a_column_defaults_to_left():
    """Never guess centre from one line with nothing to measure against."""
    assert dl.infer_alignment([[240.0, 10.0, 360.0, 22.0]], None) == "left"


def test_ragged_right_lines_are_left():
    column = [60.0, 540.0]
    lines = [[60.0, 10.0, 520.0, 22.0],
             [60.0, 24.0, 480.0, 36.0],
             [60.0, 38.0, 300.0, 50.0]]
    assert dl.infer_alignment(lines, column) == "left"


def test_ragged_left_lines_are_right():
    column = [60.0, 540.0]
    lines = [[100.0, 10.0, 540.0, 22.0],
             [220.0, 24.0, 540.0, 36.0],
             [180.0, 38.0, 540.0, 50.0]]
    assert dl.infer_alignment(lines, column) == "right"


def test_full_width_lines_with_a_short_last_are_justified():
    column = [60.0, 540.0]
    lines = [[60.0, 10.0, 540.0, 22.0],
             [60.0, 24.0, 540.0, 36.0],
             [60.0, 38.0, 250.0, 50.0]]
    assert dl.infer_alignment(lines, column) == "justify"


def test_two_line_block_filling_its_column_is_not_justified():
    """`tes11`'s left signature block, at its source coordinates.

    A two-line block offers ONE body line, and a column is measured from
    the text in it -- here the block is the only one in its native
    column, so the column's right edge and the name's are the same
    number by construction. "It fills the column edge to edge" is then
    the column's own definition read back, not a measurement, and the
    block is centred: both lines share an axis to within 0.02pt.
    """
    column = [94.15, 412.26]
    lines = [[94.16, 520.18, 412.26, 534.18],
             [175.45, 536.27, 331.0, 550.27]]
    assert dl.infer_alignment(lines, column, page_center=504.0) == "center"

    # The right signature block of the same document, whose column edge
    # is the page margin rather than its own widest line, was never in
    # doubt -- and still is not.
    assert dl.infer_alignment(
        [[522.87, 520.18, 758.52, 534.18], [562.92, 536.27, 718.48, 550.27]],
        [522.87, 778.75], page_center=504.0) == "center"


def test_two_line_block_flush_in_its_column_is_left_not_justified():
    """The same rule where the block is NOT centred: one body line
    spanning the column says nothing about justification either way, and
    left is what a block anchored to the column's left edge renders as.

    A third line -- two body lines that agree on both edges -- is
    evidence, because the second body line did not set the column and
    had to land on its right edge anyway. That case still justifies; see
    `test_full_width_lines_with_a_short_last_are_justified`.
    """
    column = [60.0, 540.0]
    assert dl.infer_alignment(
        [[60.0, 10.0, 540.0, 22.0], [60.0, 24.0, 250.0, 36.0]],
        column) == "left"


def test_centred_multi_line_block_is_centred():
    column = [60.0, 540.0]
    lines = [[150.0, 10.0, 450.0, 22.0],
             [200.0, 24.0, 400.0, 36.0]]
    assert dl.infer_alignment(lines, column) == "center"


def test_consistently_centred_multiline_block_survives_asymmetric_page_content():
    column = [71.04, 877.81]
    lines = [[190.45, 237.02, 744.95, 249.98],
             [319.06, 251.42, 616.34, 264.38],
             [240.52, 265.82, 694.88, 278.78]]

    assert dl.infer_alignment(
        lines, column, page_center=935.52 / 2.0) == "center"


def test_stable_multiline_centre_away_from_page_centre_is_centred():
    """A block centred on a box this function was never handed.

    This case used to assert "left", on the rule that centring is only
    ever believed when a box vouches for it -- the column's or the
    page's. `tes10` is the document that shows the cost of that rule.
    Its masthead is centred on 304.17, but a crest prints beside it, so
    `_emit_image_row` carves its text out of the page column at the
    crest's right edge and hands `infer_alignment` a cell centred on
    345.81. No box on offer vouches for 304.17, and all six masthead
    lines rendered flush left -- 'DAN TEKNOLOGI' 114pt from where the
    source prints it.

    The shape below is that masthead's, reduced: three lines whose left
    edges step 80, 100, 120 and whose centres do not move at all. There
    is no left-aligned reading of it -- a left-aligned block's lines
    share a left edge, and these share nothing but a centre. See
    `centred_by_measurement` for the corpus calibration that separates
    this shape from the blocks that only look like it.
    """
    column = [50.0, 550.0]
    lines = [[80.0, 20.0, 280.0, 35.0],
             [100.0, 35.0, 260.0, 50.0],
             [120.0, 50.0, 240.0, 65.0]]

    assert dl.infer_alignment(
        lines, column, page_center=300.0) == "center"


def test_a_block_whose_centres_wander_more_than_its_edges_stays_left():
    """The other half of the boundary above, and what still holds it.

    `tes6` page 1 prints a footer legend beside a page number and page 2
    ten biodata values in a column: both have lines whose left edges
    disagree, and both are plain left-aligned runs. What separates them
    from a centred block is that their centres wander FURTHER than their
    edges do (ratios 1.008 and 1.240 against the 0.25 gate), because a
    left-aligned line's centre carries its own length as well as its
    position. Modelled here on the `tes6` page 1 shape.
    """
    column = [50.0, 550.0]
    lines = [[60.0, 20.0, 160.0, 35.0],
             [400.0, 35.0, 540.0, 50.0]]

    assert dl.infer_alignment(
        lines, column, page_center=300.0) == "left"


def test_no_lines_is_left():
    assert dl.infer_alignment([], [60.0, 540.0]) == "left"


def test_justify_wins_over_centre_when_the_last_line_is_itself_centred():
    """Pins the order of the two column-based checks.

    A justified block's full-width lines have margins of ~0 on both sides,
    which the centre test reads as "the margins agree" -- so if centre ran
    first it would swallow every justified block whose short last line
    also happens to sit centred. This is the only shape where the two
    checks disagree, so it is the only shape that pins their order.
    """
    column = [60.0, 540.0]
    lines = [[60.0, 10.0, 540.0, 22.0],
             [60.0, 24.0, 540.0, 36.0],
             [200.0, 38.0, 400.0, 50.0]]   # margins 140 / 140 — centre would match
    assert dl.infer_alignment(lines, column) == "justify"


def test_spacing_is_the_ratio_of_line_pitch_to_font_size():
    lines = [[0.0, 100.0, 10.0, 112.0],
             [0.0, 115.0, 10.0, 127.0],
             [0.0, 130.0, 10.0, 142.0]]
    assert dl.infer_spacing(lines, 12.0) == 1.25


def test_spacing_of_a_single_line_is_one():
    assert dl.infer_spacing([[0.0, 10.0, 10.0, 22.0]], 12.0) == 1.0


def test_spacing_without_a_font_size_is_one():
    lines = [[0.0, 100.0, 10.0, 112.0], [0.0, 115.0, 10.0, 127.0]]
    assert dl.infer_spacing(lines, None) == 1.0
    assert dl.infer_spacing(lines, 0.0) == 1.0


def test_spacing_is_clamped_against_absurd_geometry():
    """Overlapping or wildly separated lines are real in extracted
    geometry; neither should reach Word as a line-spacing multiple."""
    tight = [[0.0, 100.0, 10.0, 112.0], [0.0, 100.5, 10.0, 112.5]]
    wide = [[0.0, 100.0, 10.0, 112.0], [0.0, 700.0, 10.0, 712.0]]
    assert dl.infer_spacing(tight, 12.0) == dl.MIN_SPACING
    assert dl.infer_spacing(wide, 12.0) == dl.MAX_SPACING


def _pitched(tops, x0=72.0, size=12.0):
    """Lines at `tops`, so a block's pitches are exactly the differences."""
    return [{"block": "b1", "bbox": [x0, top, x0 + 100.0, top + size],
             "runs": [{"text": f"line{i}", "words": [[x0, x0 + 100.0]],
                       "font": {"name": "X", "size": size}}]}
            for i, top in enumerate(tops)]


def test_evenly_spaced_lines_stay_one_paragraph():
    lines = _pitched([100.0, 113.8, 127.6, 141.4])
    assert len(dl.paragraph_line_groups(lines, 12.0)) == 1


def test_a_signing_space_inside_a_block_breaks_the_paragraph():
    """`tes10` page 1's LEFT signature column, verbatim: one block whose
    line tops step 13.8, 21.0, 48.4, 13.8 -- a name, a NIP, a blank
    signing space, the next name. A Word paragraph has one line spacing,
    and the median 17.4pt compressed the 48.4pt signing space to nothing,
    lifting 'Dr. Xxxxxxxxxxxx' 31pt up the page. The right-hand column
    arrives as TWO blocks split at its own signing space, so it kept its
    geometry, and the two columns the source prints in lockstep drifted
    apart."""
    lines = _pitched([553.22, 567.02, 588.02, 636.42, 650.22])
    groups = dl.paragraph_line_groups(lines, 12.0)
    assert [len(g) for g in groups] == [2, 1, 2]
    assert [g[0]["bbox"][1] for g in groups] == [553.22, 588.02, 636.42]


def test_ordinary_pitch_variation_does_not_break_a_paragraph():
    """`tes4` page 1's biodata, verbatim: 16.80..19.44pt on a 15.1pt
    font. That is 0.175em of spread -- mixed cap heights and a line with
    no descender -- and the widest such variation in the corpus. It must
    stay one paragraph; the narrowest REAL break in the corpus is
    0.50em."""
    tops = [100.0]
    for pitch in (16.8, 19.44, 16.8, 17.04, 16.8, 16.8):
        tops.append(tops[-1] + pitch)
    assert len(dl.paragraph_line_groups(_pitched(tops, size=15.1), 15.1)) == 1


def test_a_block_with_no_font_size_is_never_broken():
    """The font size is the only scale there is to judge a gap against,
    and `infer_spacing` gives up on the same blocks for the same
    reason."""
    lines = _pitched([100.0, 113.8, 400.0])
    assert len(dl.paragraph_line_groups(lines, None)) == 1
    assert len(dl.paragraph_line_groups(lines, 0.0)) == 1


def test_a_two_line_block_needs_the_pages_pitch_to_be_broken():
    """One pitch cannot look anomalous next to itself. `tes10` page 1's
    '3. Batal Ujian' / '4. Nilai : 100' sit 22.9pt apart where every
    other 12pt block on that page steps 13.8, so the source plainly left
    a gap -- and nothing inside the block says so."""
    lines = _pitched([343.69, 366.59])
    assert len(dl.paragraph_line_groups(lines, 12.0)) == 1
    assert len(dl.paragraph_line_groups(lines, 12.0, 13.8)) == 2
    # The page's own pitch is not a break at that same page's scale.
    ordinary = _pitched([100.0, 113.8])
    assert len(dl.paragraph_line_groups(ordinary, 12.0, 13.8)) == 1


def test_splitting_a_block_is_idempotent():
    lines = _pitched([553.22, 567.02, 588.02, 636.42, 650.22])
    for group in dl.paragraph_line_groups(lines, 12.0):
        assert dl.paragraph_line_groups(group, 12.0) == [group]


def test_the_pages_reference_pitch_is_kept_per_font_size():
    """Pooled over a page, `tes9`'s median pitch is 8.91 -- dragged down
    by side-by-side label/value items the IR has not joined into rows --
    which is under the 12.8pt its body paragraphs are set at and would
    have broken every one of them. Per size, the same page answers
    12.80."""
    blocks = [{"id": "big", "font": {"size": 10.5}},
              {"id": "small", "font": {"size": 10.0}},
              {"id": "nofont", "font": None}]
    lines_by_block = {
        "big": _pitched([100.0, 112.8, 125.6], size=10.5),
        "small": _pitched([200.0, 204.64], size=10.0),
        "nofont": _pitched([300.0, 380.0]),
    }
    assert dl.page_reference_pitches(blocks, lines_by_block) == pytest.approx(
        {10.5: 12.8, 10.0: 4.64})


def test_a_broken_block_becomes_several_real_paragraphs():
    """The split has to reach the document, and each part has to be
    measured over its OWN lines: a part's indent comes from the extent
    it really occupies, not from the whole block's."""
    from docx import Document

    document = Document()
    lines = _pitched([553.22, 567.02, 588.02, 636.42, 650.22])
    block = {"id": "b11", "bbox": [72.0, 553.22, 172.0, 662.22],
             "font": {"size": 12.0}}
    before = len(document.paragraphs)
    last = dl._emit_paragraph(document, block, lines, [72.0, 523.0], None)
    added = document.paragraphs[before:]
    assert len(added) == 3
    assert added[-1]._p is last._p
    assert [p.text.count("\n") + 1 for p in added] == [2, 1, 2]
    # The signing space is carried as measured space, not as line spacing.
    assert added[1].paragraph_format.space_before.pt > 0
    assert added[2].paragraph_format.space_before.pt > 0


def test_line_spacing_value_converts_the_ratio_to_exact_points():
    """`tes4`/ijazah1's actual defect: assigning the bare ratio (1.179,
    say) to `paragraph_format.line_spacing` writes `w:lineRule="auto"`,
    under which Word/LibreOffice scale against the FONT's own natural
    single-line metric -- typically 10-20% taller than its nominal size
    -- not against the size itself. That compounds across every
    paragraph on a page measured this way, and on `tes4` was enough to
    push the signature block onto a second page even though every
    block's own bbox already fit on one at the source's measured pitch.

    `Pt(ratio * font_size)` writes `w:lineRule="exact"` instead, under
    which `w:line` is literal twentieths-of-a-point with no font-metric
    scaling at all -- confirmed by hand-patching the generated docx's
    XML this way and re-rendering it in LibreOffice, which restored the
    one-page layout.

    Catches: returning the bare ratio (the pre-fix behavior) instead of
    a `Pt` length."""
    from docx.shared import Pt
    assert dl.line_spacing_value(1.179, 12.0) == Pt(1.179 * 12.0)


def test_line_spacing_value_keeps_the_ratio_without_a_font_size():
    """No font size means no point value to be exact ABOUT -- the bare
    ratio (still an "auto" multiple) is strictly better than setting no
    line spacing at all, and is what `infer_spacing` itself falls back
    to in the same situation.

    Catches: multiplying by a falsy size (0.0 or None) and getting
    Pt(0.0) instead of a usable multiple."""
    assert dl.line_spacing_value(1.25, None) == 1.25
    assert dl.line_spacing_value(1.25, 0.0) == 1.25


def test_exact_line_lead_is_the_box_s_overhang_above_the_first_line():
    """`tes9`'s two-line paragraphs, measured.

    Two lines of 10.50pt ink at a 12.80pt pitch measure 23.30pt from the
    first line's top to the last line's bottom, and Word sets them in
    two boxes of 12.80: 25.60pt. The 2.30pt difference stands above the
    first line, inside the box.
    """
    from docx.shared import Pt

    rows = [[100.0, 340.04, 500.0, 350.54], [100.0, 352.84, 500.0, 363.34]]
    assert dl.exact_line_lead(Pt(12.8), rows) == pytest.approx(2.30, abs=0.01)

    # A single line whose box is exactly its ink has no lead at all --
    # which is every one-line paragraph in the corpus, because
    # `infer_spacing` has no pitch to measure and answers the ink.
    assert dl.exact_line_lead(Pt(10.5), [[100.0, 10.0, 200.0, 20.5]]) == 0.0


def test_exact_line_lead_is_never_negative_and_needs_an_exact_box():
    """`tes9` prints 'di' beside 'Surabaya' as ONE row whose union bbox
    stands 4.52pt taller than the 11.00pt box it is set in. A paragraph
    cannot begin above the flow it is in, so the lead floors at zero.

    And without a font size `line_spacing_value` answers a bare multiple
    -- `w:lineRule="auto"`, no literal box height -- so there is nothing
    to measure the lead against.
    """
    from docx.shared import Pt

    assert dl.exact_line_lead(Pt(11.0), [[100.0, 217.37, 300.0, 232.89]]) == 0.0
    assert dl.exact_line_lead(1.25, [[100.0, 10.0, 200.0, 40.0]]) == 0.0
    assert dl.exact_line_lead(Pt(12.0), []) == 0.0


def test_a_tables_lead_is_its_first_rows_alone():
    """A paragraph's lines share one box; a table's rows do not.

    `exact_line_lead` over a whole paragraph answers `n * spacing - ink`
    because every one of those lines is inside the one box whose top the
    flow places. A table's rows are separate paragraphs in separate rows,
    each positioned by the row above it, so only the FIRST row's box hangs
    off the table's own top -- and only that row's lead is owed by the gap
    above the table.

    `tes8`'s biodata: four lines of 8.50pt ink at a 13.45pt pitch. Read as
    one paragraph the lead would be 4 * 13.45 - 48.19 == 5.61pt; the first
    row really stands 13.45 - 8.50 == 4.95pt above its own ink, and the
    0.66pt between the two is the three rows below it being counted.
    """
    from docx.shared import Pt

    rows = [{"bbox": [14.96, 196.30, 135.49, 204.80]},
            {"bbox": [14.96, 209.75, 135.49, 218.25]},
            {"bbox": [14.96, 223.23, 135.49, 231.73]},
            {"bbox": [14.96, 235.99, 135.49, 244.49]}]
    assert dl.table_lead(Pt(13.45), rows) == pytest.approx(4.95, abs=0.01)
    assert dl.exact_line_lead(
        Pt(13.45), [row["bbox"] for row in rows]) == pytest.approx(5.61,
                                                                   abs=0.01)
    assert dl.table_lead(Pt(13.45), []) == 0.0


def _cell_box():
    return [100.0, 200.0, 200.0, 220.0]


def test_a_cell_whose_margins_agree_is_centred():
    assert dl.cell_alignment([[145.0, 205.0, 155.0, 215.0]],
                             _cell_box()) == "center"


def test_a_cell_hugging_its_left_edge_is_left_aligned():
    assert dl.cell_alignment([[102.0, 205.0, 150.0, 215.0]],
                             _cell_box()) == "left"


def test_a_single_line_cell_can_still_be_right_aligned():
    """The case `infer_alignment` deliberately refuses, and the reason
    this is a separate function rather than that one widened.

    A block's column is the page's text column, so one short line
    sitting anywhere in it is genuinely ambiguous and guessing "right"
    would be a guess. A cell's box is tight around its content, so both
    margins are measured and meaningful. The reference document settles
    that this is not hypothetical: its `516.5` summary cell is a single
    line with 40.8pt of space to its left and 2.8pt to its right.
    """
    assert dl.cell_alignment([[160.0, 205.0, 197.2, 215.0]],
                             _cell_box()) == "right"


def test_a_cell_with_no_text_extent_is_left_aligned():
    """No glyphs means no alignment to recover. Left is both today's
    rendering and the honest answer."""
    assert dl.cell_alignment([], _cell_box()) == "left"


def test_a_wrapped_cell_reads_from_its_widest_line():
    """Several left-aligned lines have a small left margin and a large
    right one between them, so a wrapped cell still reads left rather
    than being called centred by its union box."""
    lines = [[102.0, 202.0, 190.0, 209.0], [102.0, 211.0, 140.0, 218.0]]
    assert dl.cell_alignment(lines, _cell_box()) == "left"


def test_a_negative_margin_still_resolves_sensibly():
    """Ingest assigns a character to a cell by the character's centre, so a
    glyph straddling a cell edge can push a line's extent slightly outside
    the cell's own bbox, making a margin negative (`min(line[0]) - bbox[0]`
    goes below zero). The margin stays signed rather than clamped or
    made absolute: a line overshooting the left edge by 5pt (margin -5.0)
    against a 3.0pt right margin must still read "left" because -5.0 is
    still the smaller signed value -- an implementation that compared
    absolute margins instead would see 5.0 > 3.0 and wrongly call this
    "right".
    """
    lines = [[95.0, 205.0, 197.0, 215.0]]
    assert dl.cell_alignment(lines, _cell_box()) == "left"


def test_a_negative_right_margin_still_resolves_sensibly():
    """The mirror of the left-overshoot case: a line whose extent
    overshoots the cell's right edge gives a negative signed right
    margin (-5.0) against a 50.0pt left margin. Signed comparison reads
    this as "right" (-5.0 is the smaller value); an absolute-value
    comparison would compare 5.0 against 50.0 and, here, coincidentally
    land on the same answer -- so this is pinned in its own right rather
    than relying on the left-overshoot test to stand in for it."""
    lines = [[150.0, 205.0, 205.0, 215.0]]
    assert dl.cell_alignment(lines, _cell_box()) == "right"


def test_cell_align_tolerance_is_exactly_one_point():
    """Pins the actual value of `CELL_ALIGN_TOL` (1.0), not just "margins
    that already agree exactly are centred": a 0.9pt disagreement is
    still within tolerance, a 1.1pt disagreement is not.

    Both cases have to be TIGHT cells (about 6pt of slack) for the
    fixed tolerance to be what decides them: 0.9 and 1.1pt are 15.3%
    and 18% of that slack, over `CELL_ALIGN_SLACK_FRACTION`, whereas
    with 45pt of margin on each side the same 1.1pt would be 1.2% of
    the slack and centred by that rule -- rightly, since that is
    `tes5`'s 'Nama Matakuliah'."""
    within = [[102.5, 205.0, 196.6, 215.0]]   # left 2.5, right 3.4
    outside = [[102.5, 205.0, 196.4, 215.0]]  # left 2.5, right 3.6
    assert dl.cell_alignment(within, _cell_box()) == "center"
    assert dl.cell_alignment(outside, _cell_box()) == "left"


def test_a_line_slightly_off_centre_in_a_wide_cell_is_still_centred():
    """`tes5`'s header sets its text with `-0.200 Tc` and centres it by
    the unspaced width, so 'Nama Matakuliah' (15 characters) reads
    54.42pt against 57.22pt in a 175.8pt cell -- 2.8pt apart, 2.5% of
    the slack -- and was rendered flush left, 54pt from the source.
    'Subject' is 74.26 against 75.47 (0.8%). Both are centred; the fixed
    1.0pt tolerance alone cannot see it.

    Catches: the pre-fix rule, which read both as "left"."""
    nama = [[176.31, 300.67, 240.42, 309.67]]
    assert dl.cell_alignment(nama, [121.89, 294.8, 297.64, 314.65]) == "center"
    subject = [[371.9, 300.67, 397.92, 309.67]]
    assert dl.cell_alignment(subject, [297.64, 294.8, 473.39, 314.65]) == "center"
    # `tes6` page 2's grade column: 11.23 against 8.84 on every row, a
    # constant 1.2pt offset that used to read "right" -- 8.8pt off once
    # rendered flush right. At 0.119 of the slack it is the largest
    # fraction a centred cell in the corpus needs.
    grade = [[34.36, 161.48, 73.36, 170.48]]
    assert dl.cell_alignment(grade, [23.13, 160.16, 82.2, 171.5]) == "center"


def test_a_left_aligned_body_cell_stays_left():
    """The cells the slack fraction must NOT touch. `tes5`'s course
    names sit at the cell's left edge plus the generator's 2.83pt
    padding with over 100pt of room to the right; and `tes` row 23's
    'UNDANG-UNDANG DAN ETIKA KESEHATAN' is the tightest left cell in
    the corpus -- 2.84 against 4.02 in a 156pt cell, 0.172 of its slack
    -- so it pins the fraction's upper bound: 0.15 must stay below it."""
    name = [[124.72, 317.17, 180.86, 324.17]]
    assert dl.cell_alignment(name, [121.89, 314.65, 297.64, 325.98]) == "left"
    tight = [[328.82, 545.45, 477.87, 552.45]]
    assert dl.cell_alignment(tight, [325.98, 544.25, 481.89, 552.76]) == "left"


def test_two_lines_sharing_only_a_centre_make_the_cell_centred():
    """`tes5`'s bilingual header: 'Kode Matakuliah' (51.67-112.77) over
    'Code' (75.51-91.13) in a cell spanning 45.35-121.89. The union of
    the two lines is the first line, whose margins are 6.32 against
    9.12 -- the `Tc` bias, 2.8pt on 15 characters -- and 18% of the
    slack, so neither margin rule reads it centred. The lines
    themselves do: their left edges are 23.8pt apart, their right edges
    21.6pt apart, their centres 1.10pt apart. Two lines of different
    widths can share only one of those, and it is the alignment.

    Catches: the pre-fix rule, which reduced the two lines to their
    union and read the cell as "left"."""
    lines = [[51.67, 295.71, 112.77, 304.71], [75.51, 306.09, 91.13, 314.09]]
    assert dl.cell_alignment(lines, [45.35, 294.8, 121.89, 314.65]) == "center"
    # 'SKS' over 'Credits', edges 4.52 and 3.72pt apart, centres 0.4.
    lines = [[482.26, 295.71, 495.3, 304.71], [477.74, 306.09, 499.02, 314.09]]
    assert dl.cell_alignment(lines, [473.39, 294.8, 504.57, 314.65]) == "center"


def test_two_lines_sharing_a_left_edge_make_the_cell_left():
    """The mirror: `tes2`'s 'METODEOLOGI PENELITAN SOSIAL' over 'EKONOMI'
    start at the same x (355.75) and end 82pt apart, so their left
    edges alone agree -- and the cell is left-aligned whatever its
    union's margins (2.84 against 9.99) would have said.

    Lines of NEAR-EQUAL width agree on every edge and settle nothing:
    'Nilai' over 'Grade' differ by 2.8pt, so all three spreads are
    within `CELL_LINE_AGREE_TOL` and the margins decide -- 5.66 against
    6.46, centred."""
    lines = [[355.75, 512.7, 470.48, 520.7], [355.75, 522.7, 388.04, 530.7]]
    assert dl.cell_alignment(lines, [352.91, 509.33, 480.47, 532.01]) == "left"
    lines = [[510.23, 295.71, 526.45, 304.71], [508.82, 306.09, 527.86, 314.09]]
    assert dl.cell_alignment(lines, [504.57, 294.8, 532.91, 314.65]) == "center"


def test_horizontal_tolerance_boundary_is_inclusive():
    """A margin difference of EXACTLY `tol` (1.0pt) must still read
    "center" -- the comparison is `<=`, not `<`. left=45.0, right=46.0,
    difference exactly 1.0."""
    lines = [[145.0, 205.0, 154.0, 215.0]]
    assert dl.cell_alignment(lines, _cell_box()) == "center"


def test_cell_alignment_reduces_over_every_line_not_just_the_first():
    """A wrapped cell's widest-left and widest-right lines can be
    different lines entirely, so both `min` (left) and `max` (right) must
    scan every line -- not just `lines[0]`, and not with either reduction
    swapped for its opposite.

    Line 0 alone reads decisively left (margins 40 vs 50). Line 1 alone
    is nearly full-width (margins 5 vs 5). The correct reduction --
    `min` over every left edge, `max` over every right edge -- combines
    them into margins of 5 and 5: centred. Reading only `lines[0]`, or
    swapping either reduction for its opposite (individually or both at
    once), all land on "left" or "right" instead, because each throws
    away exactly the line that makes the true reduction centred.
    """
    lines = [[140.0, 202.0, 150.0, 209.0], [105.0, 211.0, 195.0, 218.0]]
    assert dl.cell_alignment(lines, _cell_box()) == "center"


def test_vertical_tolerance_scales_with_the_font():
    """A lattice cell's box comes from ruling positions, which do not
    centre the text exactly, and this one reference table holds two font
    sizes -- a 9pt header over a 7pt body -- so a fixed number of points
    would be a different fraction of the line in each band. The
    reference document's `Nilai` header reads 2.4pt above against 1.3pt
    below on plainly centred text -- a fixed 1.0pt tolerance would call
    it bottom-aligned, while a quarter of its 9pt font (2.25pt) does not.
    """
    box = [100.0, 200.0, 200.0, 213.7]
    lines = [[140.0, 202.4, 160.0, 212.4]]
    assert dl.cell_vertical(lines, box, 9.0) == "center"
    assert dl.cell_vertical(lines, box, 1.0) == "bottom"


def test_text_in_the_upper_half_of_a_tall_cell_is_top_aligned():
    lines = [[140.0, 202.0, 160.0, 209.0]]
    assert dl.cell_vertical(lines, [100.0, 200.0, 200.0, 240.0], 9.0) == "top"


def test_vertical_tolerance_boundary_is_inclusive():
    """A margin difference of EXACTLY `font_size * CELL_VALIGN_FRACTION`
    must still read "center" -- the comparison is `<=`, not `<`.
    Derived from the constant rather than written out, so the boundary
    stays the real one if the constant is ever retuned again."""
    box = _cell_box()
    tolerance = 9.0 * dl.CELL_VALIGN_FRACTION
    above, below = 5.0, 5.0 - tolerance
    lines = [[140.0, box[1] + above, 160.0, box[3] - below]]
    assert dl.cell_vertical(lines, box, 9.0) == "center"


def test_centred_lattice_text_is_not_read_as_bottom_aligned():
    """`tes2`'s data rows, verbatim: an 8pt line at y 358.96-366.96
    inside a ruled cell at y 350.59-373.27 -- 8.37pt above against
    6.31pt below, the same on every one of the table's 44 rows, on text
    the source plainly centres.

    That 2.06pt difference is 0.257em, which is what the INK box costs:
    it does not reach the font's ascent or descent, so centred text
    always reads as sitting a little low. A quarter-em tolerance sat
    BELOW that bias, so all 132 cells came out `vAlign="bottom"` -- and
    once rows gained a height floor they had slack to sag into, which
    is what made the whole table look bottom-heavy.

    Catches: a tolerance at or under the ink box's own bias."""
    cell = [19.84, 350.59, 39.69, 373.27]
    lines = [[27.78, 358.96, 31.75, 366.96]]
    assert dl.cell_vertical(lines, cell, 8.0) == "center"


def test_genuinely_bottom_aligned_text_still_reads_bottom():
    """The other side of the widened tolerance. Text actually sitting on
    a cell's bottom edge reads 1.83em of difference in these same
    cells -- an order of magnitude past the bias the tolerance now
    absorbs -- and must not be swept into "center" with it."""
    cell = [19.84, 350.59, 39.69, 373.27]
    lines = [[27.78, 365.27, 31.75, 373.27]]
    assert dl.cell_vertical(lines, cell, 8.0) == "bottom"


def test_cell_vertical_reduces_over_every_line_not_just_the_first():
    """`cell_vertical` had no multi-line fixture at all -- the wrapped
    `Mata Kuliah` course-name cells in the reference document are
    exactly this shape (6 of them), so a reduction that silently read
    only the first line would still call them top-aligned for the wrong
    reason.

    Line 0 alone reads decisively top (margins 5 vs 11). Line 1 alone
    would read close to bottom. The correct reduction -- `min` over
    every top edge, `max` over every bottom edge -- combines them into
    margins of 5 and 3: centred (tol 2.25 at font_size=9.0). Reading
    only `lines[0]`, or swapping either reduction for its opposite
    (individually or both at once), all land on "top" or "bottom"
    instead.
    """
    lines = [[140.0, 205.0, 160.0, 209.0], [140.0, 206.0, 160.0, 217.0]]
    assert dl.cell_vertical(lines, _cell_box(), 9.0) == "center"


def test_vertical_alignment_defaults_to_top_when_unmeasurable():
    """No extent, or no font size to scale the tolerance by. Getting
    vertical alignment wrong is more visible than leaving it alone,
    because a mis-set vAlign moves one cell's text against its
    neighbours in the same row."""
    assert dl.cell_vertical([], _cell_box(), 9.0) == "top"
    assert dl.cell_vertical([[140.0, 205.0, 160.0, 215.0]],
                            _cell_box(), None) == "top"


def test_vertical_alignment_treats_a_zero_font_size_as_unknown():
    """`_font_of` can return `{"size": 0.0}` when its source lacks a size
    key (pinned for `_cell_lines` in Task 1); `cell_vertical` must treat
    that the same way -- as unmeasurable, not as a valid zero-width
    tolerance that would call almost anything off-centre "bottom"."""
    lines = [[140.0, 205.0, 160.0, 215.0]]
    assert dl.cell_vertical(lines, _cell_box(), 0.0) == "top"


def test_a_negative_vertical_margin_still_resolves_sensibly():
    """The same straddling-glyph case as horizontal, applied to the top
    edge: a line's extent overshoots the cell's top, producing a signed
    negative "above" margin (-5.0) against a "below" margin of 2.0. -5.0
    is still the smaller signed value, so this reads "top" -- an
    implementation comparing absolute margins instead would see
    abs(-5.0)=5.0 > 2.0 and wrongly call this "bottom"."""
    lines = [[140.0, 195.0, 160.0, 218.0]]
    assert dl.cell_vertical(lines, _cell_box(), 9.0) == "top"


def test_a_negative_bottom_margin_still_resolves_sensibly():
    """The mirror of the top-overshoot case: a line whose extent
    overshoots the cell's bottom edge gives a negative signed "below"
    margin (-5.0) against a 5.0pt "above" margin. Signed comparison
    reads this as "bottom" (above=5.0 is not less than below=-5.0);
    pinned in its own right rather than relying on the top-overshoot
    test to stand in for the untaken branch of the same `if`."""
    lines = [[140.0, 205.0, 160.0, 225.0]]
    assert dl.cell_vertical(lines, _cell_box(), 9.0) == "bottom"


def test_indent_is_measured_from_the_column():
    block = [90.0, 10.0, 500.0, 40.0]
    lines = [[110.0, 10.0, 500.0, 22.0], [90.0, 24.0, 480.0, 36.0]]
    left, first = dl.infer_indent(block, lines, [60.0, 540.0])
    assert left == 30.0
    assert first == 20.0


def test_a_hanging_indent_is_negative_not_clamped():
    """A bullet or a numbered item outdents its first line; that is real
    and Word can express it."""
    block = [90.0, 10.0, 500.0, 40.0]
    lines = [[70.0, 10.0, 500.0, 22.0], [90.0, 24.0, 480.0, 36.0]]
    left, first = dl.infer_indent(block, lines, [60.0, 540.0])
    assert left == 30.0
    assert first == -20.0


def test_indent_without_a_column_is_zero():
    block = [90.0, 10.0, 500.0, 40.0]
    lines = [[90.0, 10.0, 500.0, 22.0]]
    assert dl.infer_indent(block, lines, None) == (0.0, 0.0)


def test_paragraph_indents_left_alignment_keeps_infer_indents_values():
    """C1: `infer_indent`'s numbers are a real left margin only for a
    block anchored to the column's left edge."""
    block = [90.0, 10.0, 500.0, 40.0]
    lines = [[110.0, 10.0, 500.0, 22.0], [90.0, 24.0, 480.0, 36.0]]
    left, right, first = dl.paragraph_indents("left", block, lines, [60.0, 540.0])
    assert (left, right, first) == (30.0, 0.0, 20.0)


def test_paragraph_indents_justify_keeps_infer_indents_values():
    block = [90.0, 10.0, 500.0, 40.0]
    lines = [[110.0, 10.0, 500.0, 22.0], [90.0, 24.0, 480.0, 36.0]]
    left, right, first = dl.paragraph_indents("justify", block, lines, [60.0, 540.0])
    assert (left, right, first) == (30.0, 0.0, 20.0)


def test_paragraph_indents_centre_writes_no_indent_at_all():
    """C1 (whole-branch review): the reference document's regression --
    `infer_indent`'s raw number is HALF of a centred block's centring gap,
    not a margin. Writing it as `w:ind w:left` on top of `w:jc="center"`
    pushed the masthead 98-114pt right of where it belonged. The fix is to
    write no indent at all for a centred block."""
    block = [90.0, 10.0, 500.0, 40.0]
    lines = [[110.0, 10.0, 500.0, 22.0], [90.0, 24.0, 480.0, 36.0]]
    left, right, first = dl.paragraph_indents("center", block, lines, [60.0, 540.0])
    assert (left, right, first) == (0.0, 0.0, 0.0)


def test_centred_by_measurement_reads_centring_off_the_block_alone():
    """`tes10`'s masthead, reduced, and the three shapes nearest it.

    The ratio is `midpoint spread / narrower edge spread`. Over the whole
    corpus only six multi-line blocks have edges that disagree at all,
    and the ratio splits them with nothing between 0.131 and 0.465.
    """
    masthead = [[156.81, 7.51, 451.51, 19.51],
                [255.02, 24.31, 353.32, 36.31],
                [214.30, 38.40, 394.22, 50.40],
                [157.97, 55.55, 480.10, 67.55],
                [140.94, 69.35, 467.28, 81.35],
                [152.82, 83.27, 455.47, 95.27]]
    assert dl.centred_by_measurement(masthead)

    # `tes5` p2: the two lines sit 5.96pt apart on their axis, half a
    # line height and visible. Ratio 0.465 -- not centred.
    assert not dl.centred_by_measurement(
        [[65.98, 328.76, 152.90, 340.76], [90.71, 342.00, 140.09, 354.00]])

    # `tes6` p1's footer legend beside its page number: a left-aligned
    # run whose centres wander further than its edges. Ratio 1.008.
    assert not dl.centred_by_measurement(
        [[60.0, 20.0, 160.0, 32.0], [400.0, 34.0, 540.0, 46.0]])

    # `tes3`'s 'Bandung,' over 'Dekan' IS centred, but on 5.10pt of
    # evidence -- edges that agree within `ALIGN_TOL` are the same edge
    # here, and say nothing about which of them places the block.
    assert not dl.centred_by_measurement(
        [[461.70, 10.0, 471.90, 22.0], [466.80, 24.0, 466.80 + 0.0, 36.0]])

    # One line is never enough: the comparative test needs two.
    assert not dl.centred_by_measurement([[140.94, 69.35, 467.28, 81.35]])


# An ijazah page (custom-report-ai job 7fa6476d), reduced: most lines
# centre on 372-373, a legal footer starts at the left margin and widens
# the text column to 60-704 (centre 382), and a signature block sits right.
IJAZAH_COLUMN = [60.0, 704.0]
IJAZAH_LINES = [
    [217.2, 113, 511.8, 123], [289.1, 130, 456.4, 148],
    [264.3, 159, 478.2, 169], [258.0, 172, 485.0, 182],
    [169.0, 279, 577.0, 289], [196.0, 291, 550.0, 300],
    [179.0, 306, 567.0, 316], [229.0, 318, 517.0, 327],
    [460.0, 397, 569.0, 407], [470.0, 409, 560.0, 418],
    [60.0, 440, 244.0, 448], [60.0, 450, 395.0, 458],
]


def test_page_axis_is_where_most_of_the_page_centred_its_lines():
    axis = dl.page_axis(IJAZAH_LINES, IJAZAH_COLUMN)
    assert axis is not None and 371 <= axis <= 374

    # A left-aligned page: centres scatter with line length, no axis.
    ragged = [[60.0, y, 60.0 + w, y + 10] for y, w in
              zip(range(100, 400, 20), [300, 180, 420, 90, 250, 330, 140,
                                         400, 210, 360, 120, 280, 390, 160, 230])]
    assert dl.page_axis(ragged, [60.0, 500.0]) is None

    # Lines nearly as wide as the column do not vote: a justified page's
    # centres all agree by construction and say nothing about centring.
    justified = [[60.0, y, 499.0, y + 10] for y in range(100, 300, 20)]
    assert dl.page_axis(justified, [60.0, 500.0]) is None


def test_a_line_on_the_page_axis_is_centred_where_the_column_cannot_say():
    axis = dl.page_axis(IJAZAH_LINES, IJAZAH_COLUMN)
    # The student's name: one line, centred on the page's axis but not on
    # the column's (382) nor the page's (421).
    name = [[289.1, 130, 456.4, 148]]
    assert dl.infer_alignment(name, IJAZAH_COLUMN, page_center=421.0) == "left"
    assert dl.infer_alignment(name, IJAZAH_COLUMN, page_center=421.0,
                              axis=axis) == "center"

    # A bilingual block whose majority is on the axis, two lines set a few
    # points off by the source: still centred.
    bilingual = [[233.0, 190, 498.0, 200], [274.0, 203, 421.0, 212],
                 [298.0, 218, 430.0, 228], [222.0, 230, 413.0, 240],
                 [281.0, 246, 447.0, 256], [287.0, 258, 436.0, 268]]
    assert dl.infer_alignment(bilingual, IJAZAH_COLUMN, page_center=421.0,
                              axis=axis) == "center"

    # The footer starts at the margin: not on the axis, stays left.
    footer = [[60.0, 440, 244.0, 448]]
    assert dl.infer_alignment(footer, IJAZAH_COLUMN, page_center=421.0,
                              axis=axis) == "left"


def test_measured_center_is_the_median_not_the_mean():
    """`tes10`'s masthead prints 'FAKULTAS KEDOKTERAN DAN KEDOKTERAN
    HEWAN' 14.87pt right of the axis its other five lines share. The mean
    is dragged 2.48pt off by it; the median lands where five of the six
    lines already are."""
    masthead = [[156.81, 7.51, 451.51, 19.51],
                [255.02, 24.31, 353.32, 36.31],
                [214.30, 38.40, 394.22, 50.40],
                [157.97, 55.55, 480.10, 67.55],
                [140.94, 69.35, 467.28, 81.35],
                [152.82, 83.27, 455.47, 95.27]]
    assert dl.measured_center(masthead) == pytest.approx(304.17, abs=0.01)

    # Two lines 20pt apart are centred on neither of them: no majority
    # agrees with the median, so there is no measurement to honour.
    assert dl.measured_center(
        [[110.0, 10.0, 500.0, 22.0], [90.0, 24.0, 480.0, 36.0]]) is None

    # One line is trivially its own majority -- its centre is not an
    # average of anything, it is where the source put the line.
    assert dl.measured_center([[100.0, 10.0, 300.0, 22.0]]) == 200.0


def test_paragraph_indents_centre_moves_a_block_onto_its_own_axis():
    """`tes10`'s masthead in the cell `_emit_image_row` gives it.

    The cell starts at the crest's right edge, so it centres on 345.81
    while the source centres the masthead on 304.17. Centring in the
    cell would land every line 41.64pt right; the box is trimmed by
    twice that instead, and the axis lands where the source has it.
    """
    masthead = [[156.81, 7.51, 451.51, 19.51],
                [255.02, 24.31, 353.32, 36.31],
                [214.30, 38.40, 394.22, 50.40],
                [157.97, 55.55, 480.10, 67.55],
                [140.94, 69.35, 467.28, 81.35],
                [152.82, 83.27, 455.47, 95.27]]
    cell = [138.72, 552.89]
    left, right, first = dl.paragraph_indents(
        "center", [140.94, 7.51, 480.10, 95.27], masthead, cell)
    assert (left, first) == (0.0, 0.0)
    assert right == pytest.approx(83.27, abs=0.01)
    # The trimmed box centres on the source's axis.
    assert (cell[0] + cell[1] - right) / 2 == pytest.approx(304.17, abs=0.01)
    # And still holds the widest line -- 326.34pt in 330.88pt.
    assert (cell[1] - right) - cell[0] > max(b[2] - b[0] for b in masthead)


def test_paragraph_indents_centre_clamps_the_trim_at_the_widest_line():
    """A narrowed box is a box text can wrap in, and a wrapped line does
    not land better placed, it lands on the next line. Where the axis
    cannot be reached the paragraph goes as far as it can and stops."""
    lines = [[10.0, 10.0, 290.0, 22.0], [40.0, 24.0, 260.0, 36.0]]
    left, right, first = dl.paragraph_indents(
        "center", [10.0, 10.0, 290.0, 36.0], lines, [0.0, 400.0])
    # Axis 150.0 against the column's 200.0 asks for a 100pt trim; the
    # 280pt widest line leaves only 120pt of the 400pt column to give.
    assert right == pytest.approx(100.0, abs=0.01)

    # The clamp bites only where a line overruns the column, which is
    # exactly what `text_column`'s docstring says a centred masthead
    # does. Here the block runs 40pt past the column's left edge, so the
    # 400pt column has 20pt to give against a 100pt trim -- less the
    # `fit_margin` the 380pt widest line keeps, because a box sized to a
    # bbox exactly is not a tight fit but no fit at all.
    lines = [[60.0, 10.0, 440.0, 22.0], [100.0, 24.0, 400.0, 36.0]]
    left, right, first = dl.paragraph_indents(
        "center", [60.0, 10.0, 440.0, 36.0], lines, [100.0, 500.0])
    assert right == pytest.approx(20.0 - dl.fit_margin(380.0), abs=0.01)


def test_fit_margin_grows_with_a_long_line():
    """An ijazah's 808.23pt line wrapped in a box 0.52pt wider than it
    and fits from 1.02pt: the margin is a share of the width, never less
    than `FIT_MARGIN_PT`."""
    assert dl.fit_margin(318.10) == dl.FIT_MARGIN_PT
    assert dl.fit_margin(808.23) == pytest.approx(1.21, abs=0.01)
    assert 1.02 <= dl.fit_margin(808.23)


def test_paragraph_indents_never_narrows_the_box_past_its_widest_line():
    """`tes11`'s left signature block, at its source coordinates.

    The block is alone in its native column, so the measured column IS
    its widest line: 94.15-412.26 against a 318.10pt name. Word's column
    runs half a gutter further (`native_column_widths` widened it for
    exactly this line's sake), and every branch of `paragraph_indents`
    hands that slack straight back as a right indent -- which put the
    line in a box its own measured width, with nothing left for the
    difference between the source's face and the one Word has. Measured
    in LibreOffice: it wraps at 318.10pt and fits from 318.20pt up.
    """
    column = [94.15, 412.26]
    lines = [[94.16, 520.18, 412.26, 534.18],
             [175.45, 536.27, 331.0, 550.27]]
    widest = max(b[2] - b[0] for b in lines)
    for alignment in ("center", "right", "justify"):
        left, right, first = dl.paragraph_indents(
            alignment, [94.16, 520.18, 412.26, 550.27], lines, column,
            slack=55.31)
        box = (column[1] - column[0]) + 55.31 - left - right
        assert box >= widest + dl.FIT_MARGIN_PT - 0.01, alignment

    # Where the box has the room, the indent the alignment asked for is
    # paid in full: nothing but the tight cases moves.
    roomy = [[94.16, 520.18, 300.0, 534.18], [175.45, 536.27, 331.0, 550.27]]
    assert dl.paragraph_indents(
        "right", [94.16, 520.18, 331.0, 550.27], roomy, column,
        slack=55.31)[1] == pytest.approx(55.31 + (412.26 - 331.0), abs=0.01)


def test_fitting_right_indent_gives_up_only_what_the_line_needs():
    column = [0.0, 100.0]
    lines = [[0.0, 0.0, 90.0, 10.0]]
    # 10pt of room beyond the widest line, so a 5pt indent is untouched.
    assert dl.fitting_right_indent(5.0, 0.0, lines, column, 0.0) == 5.0
    # A 20pt indent would leave the line 80pt; it keeps the margin.
    assert dl.fitting_right_indent(20.0, 0.0, lines, column, 0.0) == pytest.approx(
        10.0 - dl.FIT_MARGIN_PT, abs=0.01)
    # Slack widens the box Word lays out, so the indent it can afford
    # grows by the same amount.
    assert dl.fitting_right_indent(40.0, 0.0, lines, column, 25.0) == pytest.approx(
        35.0 - dl.FIT_MARGIN_PT, abs=0.01)
    # A left indent has already taken width out of that box.
    assert dl.fitting_right_indent(40.0, 15.0, lines, column, 25.0) == pytest.approx(
        20.0 - dl.FIT_MARGIN_PT, abs=0.01)
    # Never negative: a block wider than its own column asks for nothing.
    assert dl.fitting_right_indent(
        40.0, 0.0, [[0.0, 0.0, 200.0, 10.0]], column, 0.0) == 0.0


def test_left_indent_absorbs_the_last_hair_but_never_relocates_the_text():
    """`tes11`'s 'Nomor: 001014442012026100021'.

    It is the rightmost thing on the page, so the page's right margin was
    derived from its own right edge and its left-aligned box came out its
    own width exactly -- 584.70 to 778.75 against a 194.05pt line, and
    'Nomor:' wrapped above the number. There is no right indent to clamp,
    so the left one gives up the hair.
    """
    column = [94.15, 778.75]
    lines = [[584.7, 42.61, 778.75, 56.61]]
    left, right, first = dl.paragraph_indents(
        "left", [584.7, 42.61, 778.75, 56.61], lines, column)
    assert right == 0.0
    assert left == pytest.approx(584.7 - 94.15 - dl.FIT_MARGIN_PT, abs=0.01)
    assert (column[1] - column[0]) - left >= (778.75 - 584.7) + dl.FIT_MARGIN_PT

    # A shortfall wider than the margin is not two engines disagreeing,
    # it is a line that does not fit its column -- `tes4`'s does not.
    # Moving the text 12.5pt would trade a wrap for a displacement.
    wide = [[584.7, 42.61, 791.25, 56.61]]
    left, right, first = dl.paragraph_indents(
        "left", [584.7, 42.61, 791.25, 56.61], wide, column)
    assert left == pytest.approx(584.7 - 94.15, abs=0.01)

    # A box with room keeps every point of its measured indent.
    roomy = [[584.7, 42.61, 700.0, 56.61]]
    assert dl.paragraph_indents(
        "left", [584.7, 42.61, 700.0, 56.61], roomy, column)[0] == pytest.approx(
            584.7 - 94.15, abs=0.01)

    # Only where the right indent has nothing left to give: a right
    # indent is a placement claim paid in width, a left one is where the
    # text starts.
    assert dl._absorbed_left_indent(
        100.0, 5.0, [[0.0, 0.0, 90.0, 10.0]], [0.0, 100.0], 0.0) == 100.0


def test_paragraph_indents_centre_leaves_a_column_vouched_block_alone():
    """Within `ALIGN_TOL` the column's axis and the block's are the SAME
    axis, and a centred paragraph that needs no move keeps the property
    it has always had: `w:jc="center"` and not one indent attribute.

    The block's edges agree here, so nothing but the column vouches for
    its centring and the column is taken at its word. A block whose
    edges DISAGREE was read as centred by `centred_by_measurement`,
    which consulted no box at all -- that one is placed on its own axis
    however near the column's it falls.
    """
    lines = [[150.0, 10.0, 452.0, 22.0], [152.0, 24.0, 450.0, 36.0]]
    assert dl.paragraph_indents(
        "center", [150.0, 10.0, 452.0, 36.0], lines, [60.0, 540.0]) == (
            0.0, 0.0, 0.0)


def test_paragraph_indents_right_writes_only_a_right_indent():
    """A right-aligned block's real margin is on the OTHER side --
    `column.x1 - block.x1` -- never the left-edge number."""
    block = [90.0, 10.0, 500.0, 40.0]
    lines = [[110.0, 10.0, 500.0, 22.0], [90.0, 24.0, 480.0, 36.0]]
    left, right, first = dl.paragraph_indents("right", block, lines, [60.0, 540.0])
    assert (left, right, first) == (0.0, 40.0, 0.0)


def test_paragraph_indents_without_a_column_is_all_zero():
    block = [90.0, 10.0, 500.0, 40.0]
    lines = [[90.0, 10.0, 500.0, 22.0]]
    assert dl.paragraph_indents("left", block, lines, None) == (0.0, 0.0, 0.0)
    assert dl.paragraph_indents("center", block, lines, None) == (0.0, 0.0, 0.0)


def test_gap_is_the_vertical_distance_from_the_previous_block():
    prev = {"bbox": [60.0, 10.0, 500.0, 40.0]}
    block = {"bbox": [60.0, 58.0, 500.0, 80.0]}
    assert dl.infer_gaps(prev, block) == 18.0


def test_the_first_block_on_a_page_has_no_gap_before_it():
    assert dl.infer_gaps(None, {"bbox": [60.0, 58.0, 500.0, 80.0]}) == 0.0


def test_an_overlapping_previous_block_gives_no_negative_gap():
    """Extracted bboxes overlap more often than you would think; Word
    cannot take a negative space-before."""
    prev = {"bbox": [60.0, 10.0, 500.0, 60.0]}
    block = {"bbox": [60.0, 58.0, 500.0, 80.0]}
    assert dl.infer_gaps(prev, block) == 0.0


def _h(x0, y, x1, w=0.57):
    return {"bbox": [x0, y, x1, y], "width": w, "dir": "h"}


def _v(x, top, bottom, w=0.57):
    return {"bbox": [x, top, x, bottom], "width": w, "dir": "v"}


def test_a_fully_ruled_cell_gets_four_borders():
    cell = [100.0, 200.0, 200.0, 220.0]
    rules = [_h(50.0, 200.0, 400.0), _h(50.0, 220.0, 400.0),
             _v(100.0, 150.0, 300.0), _v(200.0, 150.0, 300.0)]
    assert dl.match_borders(cell, rules) == {
        "top": 0.57, "bottom": 0.57, "start": 0.57, "end": 0.57}


def test_a_cell_with_no_rules_gets_no_borders():
    cell = [100.0, 200.0, 200.0, 220.0]
    assert dl.match_borders(cell, []) == {
        "top": None, "bottom": None, "start": None, "end": None}


def test_a_rule_elsewhere_on_the_same_axis_is_not_this_cell_s_border():
    """The failure that matters: a rule at the right y but spanning a
    different part of the page belongs to another cell."""
    cell = [100.0, 200.0, 200.0, 220.0]
    rules = [_h(400.0, 200.0, 550.0)]
    assert dl.match_borders(cell, rules)["top"] is None


def test_a_rule_covering_most_of_the_cell_still_counts():
    cell = [100.0, 200.0, 200.0, 220.0]
    rules = [_h(105.0, 200.0, 195.0)]
    assert dl.match_borders(cell, rules)["top"] == 0.57


def test_a_rule_barely_grazing_the_cell_does_not_count():
    cell = [100.0, 200.0, 200.0, 220.0]
    rules = [_h(100.0, 200.0, 120.0)]
    assert dl.match_borders(cell, rules)["top"] is None


def test_the_thickest_matching_rule_wins():
    cell = [100.0, 200.0, 200.0, 220.0]
    rules = [_h(50.0, 200.0, 400.0, 0.5), _h(50.0, 200.4, 400.0, 1.8)]
    assert dl.match_borders(cell, rules)["top"] == 1.8


def test_orientation_is_respected():
    """A vertical rule lying at the cell's top y must not become a top
    border."""
    cell = [100.0, 200.0, 200.0, 220.0]
    rules = [_v(150.0, 200.0, 200.4)]
    assert dl.match_borders(cell, rules)["top"] is None


def test_box_edges_turns_one_box_into_four_rules():
    boxes = [{"bbox": [10.0, 20.0, 110.0, 70.0], "width": 0.75,
              "stroke": True, "fill": None}]
    edges = dl.box_edges(boxes)
    assert len(edges) == 4
    assert sorted(e["dir"] for e in edges) == ["h", "h", "v", "v"]
    assert all(e["width"] == 0.75 for e in edges)


def test_a_lattice_drawn_as_stroked_rects_still_yields_borders():
    """A generator that draws each cell as a stroked rectangle produces
    `boxes`, not `rules`. Without box_edges such a table would come out
    with no borders at all."""
    cell = [10.0, 20.0, 110.0, 70.0]
    boxes = [{"bbox": [10.0, 20.0, 110.0, 70.0], "width": 0.75,
              "stroke": True, "fill": None}]
    got = dl.match_borders(cell, dl.box_edges(boxes))
    assert got == {"top": 0.75, "bottom": 0.75, "start": 0.75, "end": 0.75}


def test_an_unstroked_box_contributes_no_edges():
    boxes = [{"bbox": [10.0, 20.0, 110.0, 70.0], "width": 0.0,
              "stroke": False, "fill": "#eeeeee"}]
    assert dl.box_edges(boxes) == []


def _blk(bid, role, bbox):
    return {"id": bid, "role": role, "bbox": bbox}


def test_a_rule_under_a_heading_becomes_its_underline():
    blocks = [_blk("b1", "heading", [60.0, 100.0, 540.0, 118.0])]
    rules = [_h(60.0, 124.0, 540.0)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], [60.0, 540.0])
    assert deco["b1"]["underline"] == 0.57
    assert warnings == []


def test_a_rule_far_below_a_heading_is_not_its_underline():
    blocks = [_blk("b1", "heading", [60.0, 100.0, 540.0, 118.0])]
    rules = [_h(60.0, 300.0, 540.0)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], [60.0, 540.0])
    assert "b1" not in deco
    assert len(warnings) == 1


def test_a_short_rule_under_a_heading_is_not_an_underline():
    blocks = [_blk("b1", "heading", [60.0, 100.0, 540.0, 118.0])]
    rules = [_h(60.0, 124.0, 150.0)]
    deco, _ = dl.classify_decorations(blocks, rules, [], [60.0, 540.0])
    assert "b1" not in deco


def test_a_rule_as_wide_as_a_centred_heading_is_its_underline():
    """`tes2`'s masthead: "TRANSKRIP AKADEMIK" is centred at
    x 192.71-416.75 and carries a rule at x 195.59-416.69 -- its own
    width, not the text column's. The span gate measured only against
    the COLUMN (0.8 x 554pt = 443pt here), so a 221pt rule was thrown
    away with "matched no block" and the masthead rendered with no line
    under it at all.

    A rule spanning most of the block directly above it, and sitting
    inside that block's own horizontal extent, is that block's
    underline whatever the column is doing.

    Catches: measuring the span against the column alone (the pre-fix
    state), and dropping the containment test, which would let a rule
    of the right length under an unrelated block claim it."""
    blocks = [_blk("b1", "heading", [192.71, 102.46, 416.75, 126.46])]
    rules = [_h(195.59, 126.38, 416.69)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], [19.84, 574.02])
    assert deco["b1"]["underline"] == 0.57
    assert warnings == []


def test_a_heading_underline_survives_a_page_with_no_text_column():
    """`tes2` page 1 holds one body block, two headings and two tables,
    so `text_column` answers None -- correctly, since one block cannot
    establish a column. But the whole underline pass sat inside
    `if column is not None`, so on that page NO rule was ever considered
    and the masthead rule was reported as "matched no block".

    A rule measured against the width of the block ABOVE it needs no
    column at all. Only the column-width test does, and that one simply
    does not apply here.

    Catches: gating the underline pass on the column (the pre-fix
    state), which drops every underline on any page with fewer than two
    body blocks."""
    blocks = [_blk("b1", "heading", [192.71, 102.46, 416.75, 126.46])]
    rules = [_h(195.59, 126.38, 416.69)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], None)
    assert deco["b1"]["underline"] == 0.57
    assert warnings == []


def test_a_block_wide_rule_somewhere_else_horizontally_is_not_an_underline():
    """The containment half of the rule above. A rule long enough to
    pass the block-width test but drawn well to the SIDE of that block
    is not its underline -- without the test it would be adopted purely
    because it happened to end up near in y."""
    blocks = [_blk("b1", "heading", [60.0, 100.0, 200.0, 118.0])]
    rules = [_h(360.0, 124.0, 500.0)]
    deco, _ = dl.classify_decorations(blocks, rules, [], [60.0, 540.0])
    assert "b1" not in deco


def test_a_rule_under_a_body_block_becomes_its_underline():
    """The masthead rule of the reference transcript sits below the
    ADDRESS line, which ingest classifies as `body`, not `heading`.
    Restricting underlines to headings dropped it with a warning and
    left the letterhead with no rule at all -- the user reported it as
    "garis kop hilang".

    Nothing about a rule's meaning depends on the role of the block it
    sits under, so the role test was arbitrary. What actually
    distinguishes a decoration is its geometry: full width, and close
    below the block.
    """
    blocks = [_blk("b1", "body", [164.0, 160.0, 449.0, 170.0])]
    rules = [_h(31.0, 176.0, 587.0)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], [31.0, 587.0])
    assert deco["b1"]["underline"] == 0.57
    assert warnings == []


def test_a_table_block_never_takes_an_underline():
    """Relaxing the role test must not reach the table stub. A table
    draws its own borders from its own cell geometry, and the rules that
    belong to it are consumed before decorations are classified -- one
    that survives is a rule the table did NOT claim, so hanging it off
    the stub would draw a line the source never had, directly under a
    table that already has its own.
    """
    blocks = [_blk("t1", "table", [31.0, 338.0, 587.0, 638.0])]
    rules = [_h(31.0, 638.0, 587.0)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], [31.0, 587.0])
    assert "t1" not in deco
    assert len(warnings) == 1


def test_a_close_pair_of_rules_becomes_one_double_underline():
    """The reference transcript's letterhead rule is a DOUBLE rule: two
    0.57pt strokes 2.84pt apart, spanning the same width. Treating the
    second as a duplicate and discarding it would draw a single line
    where the source has two, so the pair is recorded as one underline
    asking for Word's own `double` border style.
    """
    blocks = [_blk("b1", "body", [164.0, 160.0, 449.0, 170.0])]
    rules = [_h(31.0, 175.75, 587.0), _h(31.0, 178.59, 587.0)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], [31.0, 587.0])
    assert deco["b1"]["underline"] == 0.57
    assert deco["b1"]["underline_double"] is True
    # The pair's outer span, stroke edge to stroke edge: 178.59 + 0.285
    # less 175.75 - 0.285.
    assert deco["b1"]["double_span"] == pytest.approx(3.41, abs=0.01)
    assert warnings == []


def test_a_double_border_is_sized_by_a_third_of_the_pair_s_span():
    """`holdout24`'s masthead rule: a 0.75pt stroke over a 2.25pt one,
    2.25pt apart -- 3.7pt from outer edge to outer edge. Written as
    `double` at the thicker stroke's width (sz 18), LibreOffice drew
    two 2.25pt lines a line's width apart, 6.75pt in all, and the
    masthead cell grew 1.8pt past the logo beside it; the page spilled
    by that much at its foot. A reader draws a double border as three
    equal bands -- line, gap, line -- each `w:sz` wide, so the size
    that reproduces the pair is a third of its span."""
    from docx import Document

    paragraph = Document().add_paragraph("x")
    dl._apply_decorations(paragraph, {"underline": 2.25,
                                      "underline_double": True,
                                      "double_span": 3.7})
    xml = paragraph._p.xml
    assert 'w:val="double"' in xml
    assert 'w:sz="10"' in xml


def test_two_rules_far_apart_under_one_block_are_not_a_double_rule():
    """Two strokes far enough apart are two decorations, not one double
    rule, and only one of them can be a paragraph's bottom border. The
    existing keep-the-thicker behaviour stands, and the receipt still
    reports the discard -- this pins the boundary of the double-rule
    rule so it cannot quietly swallow an unrelated second line.
    """
    blocks = [_blk("b1", "body", [164.0, 160.0, 449.0, 170.0])]
    rules = [_h(31.0, 172.0, 587.0), _h(31.0, 181.0, 587.0, w=1.2)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], [31.0, 587.0])
    assert deco["b1"]["underline"] == 1.2
    assert "underline_double" not in deco["b1"]
    assert len(warnings) == 1


def test_a_double_underline_emits_word_s_own_double_border():
    """Detecting the pair is only half of it -- Word has a `double`
    border value, so the two strokes become one border drawn twice
    rather than one line where the source has two."""
    from docx import Document

    paragraph = Document().add_paragraph("x")
    dl._apply_decorations(paragraph, {"underline": 0.57,
                                      "underline_double": True})
    xml = paragraph._p.xml
    assert "<w:pBdr>" in xml
    assert 'w:val="double"' in xml
    assert 'w:val="single"' not in xml


def test_a_plain_underline_is_still_a_single_border():
    """The double style must be opt-in: every underline that is not a
    detected pair keeps rendering exactly as it did."""
    from docx import Document

    paragraph = Document().add_paragraph("x")
    dl._apply_decorations(paragraph, {"underline": 0.57})
    xml = paragraph._p.xml
    assert 'w:val="single"' in xml
    assert 'w:val="double"' not in xml


def test_an_underline_records_the_rule_s_own_geometry():
    """`tes5` page 1: the rule under 'TRANSKRIP AKADEMIK' spans
    245.4-349.9, the title's own width, and the width alone cannot say
    so. Kept the way `box_bbox` is kept for boxes.

    Catches: the pre-fix record, which carried only the stroke width."""
    blocks = [_blk("b5", "heading", [245.4, 146.7, 349.9, 157.7])]
    rules = [_h(245.4, 155.9, 349.9)]
    deco, _ = dl.classify_decorations(blocks, rules, [], [25.51, 578.27])
    assert deco["b5"]["underline_bbox"] == [245.4, 155.9, 349.9, 155.9]


def test_a_centred_heading_s_underline_indents_the_paragraph_to_the_rule():
    """A paragraph's bottom border spans the paragraph's box, and a
    centred paragraph carries no indents, so a rule narrower than the
    box -- here 20pt clear of the heading's ink at either end, so not
    the text's own (`_rule_is_the_texts_own`) -- rendered 552.7pt wide,
    the full column (25.51-578.27). The indents that shrink the box to
    the rule are the rule's own distance from each column edge:
    225.4 - 25.51 and 578.27 - 369.9.

    `tes5`'s real rule, 245.4-349.9 under a heading whose ink is exactly
    that, is the text's own and goes as a run underline instead -- the
    second half.

    Catches: the pre-fix `_apply_decorations`, which took no `bounds`
    (TypeError here) and never touched an indent, so the border was
    drawn column-wide."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    paragraph = Document().add_paragraph("TRANSKRIP AKADEMIK")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    dl._apply_decorations(
        paragraph,
        {"underline": 0.57, "underline_bbox": [225.4, 155.9, 369.9, 156.9]},
        bounds=(25.51, 578.27), block_bbox=[245.4, 146.7, 349.9, 157.7])
    fmt = paragraph.paragraph_format
    assert fmt.left_indent.pt == pytest.approx(199.89, abs=0.05)  # twips
    assert fmt.right_indent.pt == pytest.approx(208.37, abs=0.05)
    assert paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert "<w:pBdr>" in paragraph._p.xml

    own = Document().add_paragraph("TRANSKRIP AKADEMIK")
    own.alignment = WD_ALIGN_PARAGRAPH.CENTER
    dl._apply_decorations(
        own,
        {"underline": 0.57, "underline_bbox": [245.4, 155.9, 349.9, 156.9]},
        bounds=(25.51, 578.27), block_bbox=[245.4, 146.7, 349.9, 157.7])
    assert own.paragraph_format.left_indent is None
    assert own.paragraph_format.right_indent is None
    assert "<w:pBdr>" not in own._p.xml
    assert all(run.font.underline for run in own.runs)


def test_an_underline_wider_than_the_paragraph_box_leaves_the_indents_alone():
    """A rule that already spans the box -- or overhangs it -- is drawn
    right by the border as it is, and an indent computed from an
    overhanging rule would be negative. `underline_indents` answers
    None and the paragraph keeps whatever indents it had."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    assert dl.underline_indents(
        [20.0, 155.9, 590.0, 156.9], [245.4, 146.7, 349.9, 157.7],
        (25.51, 578.27), 0.0, 0.0, "center") is None
    paragraph = Document().add_paragraph("x")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    dl._apply_decorations(
        paragraph,
        {"underline": 0.57, "underline_bbox": [20.0, 155.9, 590.0, 156.9]},
        bounds=(25.51, 578.27), block_bbox=[245.4, 146.7, 349.9, 157.7])
    fmt = paragraph.paragraph_format
    assert fmt.left_indent is None
    assert fmt.right_indent is None
    assert "<w:pBdr>" in paragraph._p.xml


def test_an_underline_short_of_its_text_does_not_narrow_the_box():
    """`tes2`'s masthead: "TRANSKRIP AKADEMIK" spans 192.71-416.75 and
    its rule 195.59-416.69, 2.88pt short on the left. The text renders
    in a substitute face 272pt wide, and a box narrowed to the 221pt
    rule would wrap the heading. A rule that does not cover its block
    (`UNDERLINE_COVER_TOL`) leaves the indents alone, so that masthead
    renders exactly as it did."""
    assert dl.underline_indents(
        [195.59, 126.38, 416.69, 126.38], [192.71, 102.46, 416.75, 126.46],
        (192.71, 476.09), 0.0, 0.0, "center") is None
    # 0.00pt short at either end (tes5) is inside the tolerance ...
    assert dl.underline_indents(
        [245.4, 155.9, 349.9, 156.9], [245.4, 146.7, 349.9, 157.7],
        (25.51, 578.27), 0.0, 0.0, "center") == (219.89, 228.37)
    # ... and so is a rule the ingest rounded 0.4pt inside the text.
    assert dl.underline_indents(
        [245.8, 155.9, 349.5, 156.9], [245.4, 146.7, 349.9, 157.7],
        (25.51, 578.27), 0.0, 0.0, "center") == (220.29, 228.77)


def test_an_underline_never_moves_a_left_or_right_aligned_paragraph_s_text():
    """A left paragraph's text is placed by its left indent, so only the
    right indent follows the rule; a right-aligned one the mirror. A
    centred paragraph takes both, since its text is placed by the box's
    centre and the rule's centre is where the source put it."""
    rule = [90.0, 150.0, 300.0, 151.0]
    block = [100.0, 140.0, 300.0, 149.0]
    assert dl.underline_indents(rule, block, (50.0, 500.0), 50.0, 0.0,
                                "left") == (50.0, 200.0)
    assert dl.underline_indents(rule, block, (50.0, 500.0), 50.0, 0.0,
                                "justify") == (50.0, 200.0)
    assert dl.underline_indents(rule, block, (50.0, 500.0), 0.0, 200.0,
                                "right") == (40.0, 200.0)
    assert dl.underline_indents(rule, block, (50.0, 500.0), 0.0, 0.0,
                                "center") == (40.0, 200.0)


def test_a_box_is_never_drawn_double():
    """`underline_double` describes the bottom rule only. A block that
    somehow carried both must not get four doubled sides -- the box's
    own four borders are a different decoration with its own width."""
    from docx import Document

    paragraph = Document().add_paragraph("x")
    dl._apply_decorations(paragraph, {"box": 0.75, "underline_double": True})
    xml = paragraph._p.xml
    assert 'w:val="double"' not in xml
    assert xml.count('w:val="single"') == 4


def test_a_box_around_one_block_becomes_that_paragraph_s_border():
    blocks = [_blk("b1", "body", [70.0, 210.0, 500.0, 240.0])]
    boxes = [{"bbox": [60.0, 200.0, 540.0, 250.0], "width": 0.75,
              "stroke": True, "fill": None}]
    deco, warnings = dl.classify_decorations(blocks, [], boxes, [60.0, 540.0])
    assert deco["b1"]["box"] == 0.75
    assert warnings == []


def test_a_box_around_one_block_records_the_box_s_own_geometry():
    """The width alone cannot place a frame: `_emit_boxed_paragraph`
    needs the box's x-extent and height, which are not the block's --
    on `tes5` page 2 the 'Foto / 3x4' block is 15 x 16.5pt inside a
    73.7 x 96.4pt box.

    Catches: the pre-fix record, which carried only the stroke width."""
    blocks = [_blk("b1", "body", [287.3, 352.1, 302.3, 368.6])]
    boxes = [{"bbox": [257.95, 311.81, 331.65, 408.19], "width": 0.57,
              "stroke": True, "fill": None}]
    deco, _ = dl.classify_decorations(blocks, [], boxes, None)
    assert deco["b1"]["box_bbox"] == [257.95, 311.81, 331.65, 408.19]


def test_a_box_around_several_blocks_is_reported_not_applied():
    """Wrapping several paragraphs in a single-cell table is emission's
    job; classification only says which blocks it covers.

    I3 (whole-branch review): a box_group box used to vanish from BOTH
    `decorations` (correctly, since it is not drawn) AND the warning --
    `used_boxes.add(index)` ran before the one-block-vs-many branch, so it
    never reached `leftover_boxes` either. The receipt must name it."""
    blocks = [_blk("b1", "body", [70.0, 210.0, 500.0, 225.0]),
              _blk("b2", "body", [70.0, 228.0, 500.0, 240.0])]
    boxes = [{"bbox": [60.0, 200.0, 540.0, 250.0], "width": 0.75,
              "stroke": True, "fill": None}]
    deco, warnings = dl.classify_decorations(blocks, [], boxes, [60.0, 540.0])
    assert deco["b1"]["box_group"] == ["b1", "b2"]
    assert deco["b2"]["box_group"] == ["b1", "b2"]
    assert len(warnings) == 1
    assert "1 box(es) enclose multiple blocks" in warnings[0]


def test_an_unmatched_box_is_warned_about():
    boxes = [{"bbox": [60.0, 200.0, 540.0, 250.0], "width": 0.75,
              "stroke": True, "fill": None}]
    deco, warnings = dl.classify_decorations([], [], boxes, None)
    assert deco == {}
    assert len(warnings) == 1
    assert "1" in warnings[0]


def test_nothing_to_classify_warns_about_nothing():
    assert dl.classify_decorations([], [], [], None) == ({}, [])


def test_when_two_rules_match_a_heading_the_thicker_is_kept():
    """When two horizontal rules both qualify as a heading's underline,
    keep the thicker one and count the discard."""
    blocks = [_blk("b1", "heading", [60.0, 100.0, 540.0, 118.0])]
    rules = [_h(60.0, 124.0, 540.0, 1.2), _h(60.0, 124.0, 540.0, 0.5)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], [60.0, 540.0])
    assert deco["b1"]["underline"] == 1.2
    assert len(warnings) == 1
    assert "discarded" in warnings[0].lower()


def test_when_two_boxes_enclose_a_block_the_thicker_is_kept():
    """When two stroked boxes both enclose the same single block,
    keep the thicker one and count the discard."""
    blocks = [_blk("b1", "body", [70.0, 210.0, 500.0, 240.0])]
    boxes = [
        {"bbox": [60.0, 200.0, 540.0, 250.0], "width": 1.5,
         "stroke": True, "fill": None},
        {"bbox": [60.0, 200.0, 540.0, 250.0], "width": 0.5,
         "stroke": True, "fill": None}
    ]
    deco, warnings = dl.classify_decorations(blocks, [], boxes, [60.0, 540.0])
    assert deco["b1"]["box"] == 1.5
    assert len(warnings) == 1
    assert "discarded" in warnings[0].lower()


def test_vertical_rules_do_not_count_as_leftover():
    """Vertical rules should be excluded from the leftover count.
    A page with only vertical rules and no matching blocks reports
    zero leftover rules."""
    rules = [_v(100.0, 50.0, 300.0)]
    deco, warnings = dl.classify_decorations([], rules, [], None)
    assert deco == {}
    assert warnings == []


import json
import zipfile
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn

from dockit.errors import DockitError
from dockit.ingest import ingest


def test_docx_layout_is_a_registered_target():
    from dockit.convert import TARGETS
    assert "docx-layout" in TARGETS


def test_a_v1_docpack_is_refused_with_a_repairable_error(text_pdf, tmp_path):
    import pytest
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    manifest_path = tmp_path / "dp" / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["version"] = 1
    manifest_path.write_text(json.dumps(manifest))

    with pytest.raises(DockitError) as caught:
        run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    assert caught.value.code == "BAD_INPUT"
    assert "re-ingest" in caught.value.hint


def test_a_v2_docpack_is_also_refused_pending_per_cell_text_extents(text_pdf, tmp_path):
    """A v2 docpack has every geometry sidecar `require_version(2)` used to
    guard, but not `lines` -- so it must be refused too, exactly like v1.
    §4 is a deliberate user choice (fail loudly rather than render silently
    un-aligned), and nothing short of a v2 manifest exercises it: v1 alone
    fails against a minimum of 2 *and* 3 alike, so a regression back to
    `require_version(2)` would still refuse v1 and pass every other test."""
    import pytest
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    manifest_path = tmp_path / "dp" / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["version"] = 2
    manifest_path.write_text(json.dumps(manifest))

    with pytest.raises(DockitError) as caught:
        run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    assert caught.value.code == "BAD_INPUT"
    assert "re-ingest" in caught.value.hint


def test_a_v3_docpack_is_also_refused_pending_per_word_positions(text_pdf, tmp_path):
    """A v3 docpack has every geometry sidecar `require_version(3)` guarded,
    including per-cell `lines`, but not per-word `words` -- so it must be
    refused too, exactly like v1 and v2. Rejecting rather than degrading is
    a deliberate user choice: a v3 pack cannot express a colon column, so a
    converter that tolerated it would silently emit the very output this
    feature exists to replace. Nothing short of a v3 manifest exercises it --
    v1 fails against a minimum of 1, 2, 3 and 4 alike, so a regression back
    to `require_version(3)` would still refuse v1 and pass every other test.
    """
    import pytest
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    manifest_path = tmp_path / "dp" / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["version"] = 3
    manifest_path.write_text(json.dumps(manifest))

    with pytest.raises(DockitError) as caught:
        run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    assert caught.value.code == "BAD_INPUT"
    assert "re-ingest" in caught.value.hint


def test_every_block_becomes_a_paragraph(text_pdf, tmp_path):
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    written = "\n".join(p.text for p in doc.paragraphs)
    assert "Quarterly Operations Review" in written


def test_output_uses_real_paragraphs_not_a_positioning_grid(text_pdf, tmp_path):
    """The distinction from docx-exact, asserted rather than assumed."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert len(doc.tables) == 0
    assert len(doc.paragraphs) > 1


def test_page_size_comes_from_the_manifest(text_pdf, tmp_path):
    import pytest

    from dockit.convert import run
    from dockit.docpack import DocPack

    pack = ingest(text_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    page = pack["pages_index"][0]
    # approx, not ==: OOXML's <w:pgSz> stores whole twips (1/20 pt), and
    # this fixture's A4 dimensions (595.28 x 841.89) are not twip-aligned,
    # so python-docx's own round-trip through Length.twips necessarily
    # perturbs the value by a fraction of a point. docx_exact's analogous
    # test hits the same artifact and uses the same tolerance (abs=0.5).
    assert doc.sections[0].page_width.pt == pytest.approx(page["width"], abs=0.5)
    assert doc.sections[0].page_height.pt == pytest.approx(page["height"], abs=0.5)


def test_margins_are_not_zero(text_pdf, tmp_path):
    """docx_exact zeroes them because its grid owns absolute position; flow
    needs real margins or Word lays paragraphs against the paper edge."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    section = Document(str(out)).sections[0]
    assert section.left_margin > 0
    assert section.top_margin > 0


def _body_element_order(docx_path):
    """The body's top-level element names, in document order."""
    from docx.oxml.ns import qn

    doc = Document(str(docx_path))
    body = doc.element.body
    return [child.tag.split('}')[-1] for child in body
            if child.tag != qn("w:sectPr")]


def _null_image_bboxes(pack_dir, page=1):
    """Set every image record's bbox to None on one page, as ingest does
    when it cannot establish a position."""
    path = Path(pack_dir) / "pages" / f"{page:04d}.images.json"
    records = json.loads(path.read_text())
    assert records, f"page {page} has no image records to blank"
    for record in records:
        record["bbox"] = None
    path.write_text(json.dumps(records))
    return len(records)


def test_an_image_with_no_position_does_not_crash_the_conversion(image_pdf,
                                                                 tmp_path):
    """`ingest/images.py` records `bbox: None` when it cannot establish an
    image's position -- a documented answer, not a failure. The converter
    subscripted it blindly while deriving margins, so a real user document
    whose second page held such an image died with
    `TypeError: 'NoneType' object is not subscriptable` and produced no
    file at all.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(image_pdf, tmp_path / "dp")
    _null_image_bboxes(tmp_path / "dp")

    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    assert out.is_file(), "no document was produced"


def test_an_unplaced_image_is_still_emitted(image_pdf, tmp_path):
    """Emitted, not dropped. Losing content silently is worse than placing
    it at the end and saying so -- the same trade `_emit_table` makes for
    a table with no cell geometry."""
    import warnings as warnings_mod

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(image_pdf, tmp_path / "dp")
    count = _null_image_bboxes(tmp_path / "dp")

    with warnings_mod.catch_warnings(record=True) as caught:
        warnings_mod.simplefilter("always")
        out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
                  tmp_path / "o.docx")

    xml = zipfile.ZipFile(str(out)).read("word/document.xml").decode()
    assert xml.count("<w:drawing>") == count, (
        f"{xml.count('<w:drawing>')} image(s) emitted for {count} record(s)")
    assert any("has no position" in str(w.message) for w in caught), (
        "the receipt said nothing about an image placed without a position")


def test_an_unplaced_image_does_not_move_the_margins(annot_image_pdf, tmp_path):
    """An image with no position tells us nothing about where the margins
    are, so it must not pull them anywhere.

    Asserted against the margins the BLOCKS alone imply, computed from the
    docpack, rather than by diffing two conversions. A diff only means
    something if the fixture's image happens to be the outermost thing on
    the page -- my first attempt at this test used one where it was not,
    and its own guard caught it asserting nothing. This form holds for any
    fixture.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack

    pack_dir = tmp_path / "dp"
    ingest(annot_image_pdf, pack_dir)
    pack = DocPack.open(pack_dir)
    blocks = pack.page_blocks(1)
    assert blocks, "fixture produced no blocks"
    expected_left = min(b["bbox"][0] for b in blocks)
    expected_top = min(b["bbox"][1] for b in blocks)

    _null_image_bboxes(pack_dir)
    out = run(DocPack.open(pack_dir), "docx-layout", tmp_path / "o.docx")
    section = Document(str(out)).sections[0]

    assert abs(section.left_margin.pt - expected_left) <= 0.05, (
        f"left margin {section.left_margin.pt}pt against the blocks' own "
        f"{expected_left}pt -- the unplaced image pulled it")
    assert abs(section.top_margin.pt - expected_top) <= 0.05, (
        f"top margin {section.top_margin.pt}pt against the blocks' own "
        f"{expected_top}pt -- the unplaced image pulled it")


def test_the_grid_rounds_boundaries_so_error_cannot_accumulate():
    """Rounding each width to its own twip accumulates: six columns of
    26.93pt each round up to 26.95 and the table comes out 0.12pt too
    wide. Rounding the cumulative BOUNDARIES instead keeps every column
    within a twip and makes the total exact.

    Asserted on the total against the measured total, which is the
    property that matters -- a grid wider than the column it sits in
    cannot be honoured, so Word compresses, and it does not compress
    evenly.
    """
    from docx import Document as _Document

    from dockit.convert.docx_layout import _set_grid_widths

    widths = [26.93] * 6
    table = _Document().add_table(rows=1, cols=6)
    table.autofit = False
    _set_grid_widths(table, widths)

    emitted = [int(c.w.twips) for c in table._tbl.tblGrid.gridCol_lst]
    assert sum(emitted) == round(sum(widths) * 20), (
        f"{sum(emitted)} twips emitted for a measured "
        f"{round(sum(widths) * 20)} -- rounding accumulated")
    for index, (got, want) in enumerate(zip(emitted, widths)):
        assert abs(got / 20.0 - want) <= 0.05, (
            f"column {index} is {got / 20.0}pt against a measured {want}")


def test_the_table_declares_the_width_its_grid_adds_up_to():
    """`document.add_table()` leaves `<w:tblW w:type="auto" w:w="0"/>` --
    "work the width out yourself" -- which contradicts an exact grid and
    lets Word recompute every column from content."""
    from docx import Document as _Document
    from docx.oxml.ns import qn

    from dockit.convert.docx_layout import _set_grid_widths

    table = _Document().add_table(rows=1, cols=3)
    table.autofit = False
    _set_grid_widths(table, [17.0, 155.9, 19.85])

    tbl_w = table._tbl.tblPr.find(qn("w:tblW"))
    assert tbl_w is not None, "no w:tblW at all"
    assert tbl_w.get(qn("w:type")) == "dxa", (
        f'w:tblW type is {tbl_w.get(qn("w:type"))!r}, not "dxa" -- an '
        '"auto" width lets Word re-decide the columns')
    grid_total = sum(int(c.w.twips) for c in table._tbl.tblGrid.gridCol_lst)
    assert int(tbl_w.get(qn("w:w"))) == grid_total, (
        f'declared {tbl_w.get(qn("w:w"))} twips against a grid of '
        f'{grid_total}')


def _all_tables(document):
    """Every table in body order, nested ones after the cell that holds
    them, as `document.tables` lists only the top level."""
    from docx.oxml.ns import qn
    from docx.table import Table

    return [Table(tbl, document) for tbl in document.element.body.iter(qn("w:tbl"))]


def test_the_reference_tables_fit_inside_the_text_column(tmp_path):
    """A grid wider than the text column cannot be honoured: Word
    compresses it, unevenly. On the reference transcript the accumulated
    rounding made the transcript table 0.10pt too wide, and Word took the
    whole 0.10pt out of the LEFT half -- the user saw the left side go
    narrow while the right stayed correct.
    """
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(_reference_pdf(), tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    section = doc.sections[0]
    column_twips = round((section.page_width.pt - section.left_margin.pt
                          - section.right_margin.pt) * 20)

    for index, table in enumerate(_all_tables(doc)):
        grid = [int(c.w.twips) for c in table._tbl.tblGrid.gridCol_lst]
        tbl_ind = table._tbl.tblPr.find(qn("w:tblInd"))
        indent = int(tbl_ind.get(qn("w:w"))) if tbl_ind is not None else 0
        assert sum(grid) + indent <= column_twips, (
            f"table {index}: {sum(grid)} twips of grid + {indent} indent "
            f"exceeds the {column_twips} twip text column by "
            f"{(sum(grid) + indent - column_twips) / 20.0:.2f}pt")


def test_the_two_halves_of_the_transcript_table_are_equal(tmp_path):
    """The source draws two side-by-side halves of 277.80pt each. They
    must emit identical, which is what the user asked for after seeing
    the left half squeezed.

    The halves used to arrive as columns 0-5 and 6-11 of one 12-column
    table, because lattice welds two panels that share a border into a
    single grid. Ingest now splits that grid back into the two panels it
    was printed as (ingest/tables.py._split_repeated_panels), so the same
    claim is made where it now lives: two 6-column tables, each 277.80pt
    wide, with identical column grids. The two stand abreast -- they
    share their ruling at x 309 -- so they are the two cells of one
    borderless 1x2 row (`_band_rows`), which is what kept the right
    half beside the left instead of 316pt under it."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(_reference_pdf(), tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    halves = [t for t in _all_tables(doc) if len(t.columns) == 6]
    assert len(halves) == 2, (
        f"expected the transcript's two 6-column halves, got "
        f"{[(len(t.rows), len(t.columns)) for t in doc.tables]}")
    left, right = [[int(c.w.twips) for c in half._tbl.tblGrid.gridCol_lst]
                   for half in halves]
    assert sum(left) == sum(right), (
        f"halves differ: {sum(left)} vs {sum(right)} twips")
    assert left == right, (
        f"halves differ column by column:\n  left  {left}\n  right {right}")
    # 277.80pt, the width the source rules each half at.
    assert sum(left) == 5556, f"half is {sum(left) / 20.0:.2f}pt, not 277.80pt"


def test_no_two_tables_are_ever_adjacent(key_value_pdf, tmp_path):
    """In OOXML two `<w:tbl>` elements with no `<w:p>` between them are
    ONE table: Word fuses them on load and reconciles their separate
    `tblGrid`s into a single column structure.

    This is the defect that made every column-width measurement on this
    branch misleading. The emitted grids were verified against the
    source's own ruling positions to 0.00pt and were right -- and Word
    merged four tables anyway, so the rendered widths were not the ones
    the file described. Asserted on the body's element ORDER, which is
    the only place the adjacency is visible; no per-table property can
    show it.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    order = _body_element_order(out)
    assert order.count("tbl") >= 2, (
        f"fixture emitted {order.count('tbl')} table(s); this test needs "
        "at least two to say anything")
    for index, (first, second) in enumerate(zip(order, order[1:])):
        assert not (first == "tbl" and second == "tbl"), (
            f"tables at body positions {index} and {index + 1} are "
            f"adjacent -- Word will merge them into one. Order: {order}")


def test_a_table_opened_right_after_a_table_is_kept_apart_by_a_paragraph():
    """`holdout03` page 1: the six-row key/value table '1. Mata Ujian …'
    is followed by a 1x2 row '7. Peserta / Jumlah : 40 | orang' that a
    section-level emitter opened with no paragraph between -- its gap
    to the previous section was 0, and only a positive gap wrote a
    separator. LibreOffice fused the two into one five-column table:
    the value cells lost their runs' formatting (set in the document
    default, Caladea 11pt) and every row came out twice as tall. Every
    table this module opens goes through `_add_table`, which puts a
    break-sized paragraph between it and a table standing last in the
    same container -- the body, a cell, a header."""
    from docx import Document
    from docx.oxml.ns import qn

    document = Document()
    first = dl._add_table(document, rows=1, cols=1)
    second = dl._add_table(document, rows=1, cols=1)
    tags = [el.tag.split("}")[1] for el in document.element.body]
    assert tags[:3] == ["tbl", "p", "tbl"]
    between = document.element.body[1]
    spacing = between.find(qn("w:pPr") + "/" + qn("w:spacing"))
    assert spacing.get(qn("w:line")) == "20" and spacing.get(qn("w:lineRule")) == "exact"
    # Inside a cell the same rule holds.
    cell = second.rows[0].cells[0]
    dl._add_table(cell, rows=1, cols=1)
    dl._add_table(cell, rows=1, cols=1)
    inner = [el.tag.split("}")[1] for el in cell._tc if not el.tag.endswith("tcPr")]
    # (python-docx itself closes a cell's table with a paragraph, so the
    # guard finds one already there and adds nothing.)
    assert inner == ["p", "tbl", "p", "tbl", "p"]
    # And nothing is added when a paragraph already stands between.
    document.add_paragraph("x")
    dl._add_table(document, rows=1, cols=1)
    tags = [el.tag.split("}")[1] for el in document.element.body]
    assert tags == ["tbl", "p", "tbl", "p", "tbl", "sectPr"]


def test_the_table_separator_carries_the_sources_own_gap():
    """The separator's height is the measured gap between the two blocks,
    not a constant. On the reference document those gaps are real --
    10.2pt between biodata and the transcript table, 11.3pt before each
    boxed block -- and were being dropped, because a table cannot carry
    `space_before` the way an ordinary paragraph does.
    """
    from docx import Document as _Document
    from docx.shared import Pt

    from dockit.convert.docx_layout import _emit_table_separator

    document = _Document()
    paragraph = _emit_table_separator(document, 10.2)
    fmt = paragraph.paragraph_format
    # Compared in POINTS with a twip's tolerance, not as EMU integers.
    # `w:line` stores whole twips, so 10.2pt round-trips to 204 twips and
    # back to 129540 EMU, while `Pt(10.2)` floors to 129539 -- a 1-EMU
    # difference that says nothing about the behaviour under test. This is
    # the same units trap that cost a round earlier on this branch, where
    # a grid width was read as EMU and divided by 20 as though it were
    # twips.
    assert abs(fmt.line_spacing.pt - 10.2) <= 0.05, (
        f"separator height is {fmt.line_spacing.pt}pt, not the 10.2pt gap")
    assert fmt.space_before == Pt(0), "separator adds space before"
    assert fmt.space_after == Pt(0), "separator adds space after"


def test_a_zero_gap_still_produces_a_visible_separator():
    """Two tables the source draws flush against each other still need a
    paragraph between them, or Word merges them. A zero-height paragraph
    is not something Word reliably keeps, so the height floors at 1pt --
    the separation is a correctness requirement, the gap is only its
    size."""
    from docx import Document as _Document
    from docx.shared import Pt

    from dockit.convert.docx_layout import _emit_table_separator

    paragraph = _emit_table_separator(_Document(), 0.0)
    assert abs(paragraph.paragraph_format.line_spacing.pt - 1.0) <= 0.05


def test_the_gap_above_a_columnar_table_gives_back_its_lead_too(tmp_path):
    """`_emit_columnar_table` sets its cells exactly the way
    `_emit_kv_table` does -- `infer_spacing` through
    `line_spacing_value`, one median pitch for every row -- so its first
    row hangs off the table's top with the same lead above its ink, and
    the separator above it is the only place that can give it back.

    Three rows at a 14.00pt pitch over 11.00pt of ink stand 3.00pt, and a
    38.00pt gap becomes a 35.00pt separator. On `tes5` page 2 the same
    lead put the grade legend's header 2.60pt below where the source
    prints it, and the four rows under it with it.
    """
    from docx.oxml.ns import qn

    head = _fidelity_block("b0", (10, 10, 190, 22), "Legend")
    lines = [_fidelity_line("b0", head["bbox"], head["text"])]
    texts = ["A 4 excellent", "B 3 good", "C 2 fair"]
    for top, text in zip((60.0, 74.0, 88.0), texts):
        lines.append({
            "block": "b1", "bbox": [10.0, top, 150.0, top + 11.0],
            "runs": [{"text": text,
                      "words": [[10.0, 18.0], [40.0, 48.0], [80.0, 150.0]],
                      "font": {"name": "Times New Roman", "size": 10.0}}]})
    body = _fidelity_block("b1", (10, 60, 150, 99), "\n".join(texts))
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 200.0, "height": 300.0,
                    "blocks": [head, body], "lines": lines}])

    rows = [line for line in lines if line["block"] == "b1"]
    spacing = dl.cell_line_spacing(body, rows)
    assert spacing.pt == pytest.approx(14.0, abs=0.05)
    assert dl.table_lead(spacing, rows) == pytest.approx(3.0, abs=0.05)

    body_xml = Document(
        str(dl.to_docx_layout(pack, tmp_path / "columnar.docx"))).element.body
    table = body_xml.find(qn("w:tbl"))
    assert table is not None, "the columnar block did not become a table"
    separator = table.getprevious()
    assert separator is not None and separator.tag == qn("w:p")
    spacing_el = separator.find(qn("w:pPr")).find(qn("w:spacing"))
    assert int(spacing_el.get(qn("w:line"))) / 20 == pytest.approx(35.0,
                                                                   abs=0.1)


def test_the_gap_above_a_key_value_table_gives_back_its_first_rows_lead(
        key_value_pdf, tmp_path):
    """The separator carries the source's gap MINUS the table's own lead.

    `_emit_kv_table` sets every cell at `w:lineRule="exact"`, so the first
    row's ink sits at the foot of a box whose top is the table's top --
    the same debt `_emit_paragraph` gives back through `space_before`, and
    a table has no `space_before` to give it back with.

    This fixture: the heading's ink ends at 57.10 and the biodata's first
    line starts at 101.07, a 43.97pt gap, and the rows are set at 16.00pt
    exact over 10.00pt of ink. 43.97 - 6.00 == 37.97pt, and a separator
    left at the full 43.97 put every row of the table and everything under
    it 6pt down the page.
    """
    from docx import Document
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    body = Document(str(out)).element.body
    table = body.find(qn("w:tbl"))
    assert table is not None, "fixture emitted no key/value table"
    separator = table.getprevious()
    assert separator is not None and separator.tag == qn("w:p"), (
        "the table is not preceded by a separator paragraph")
    spacing = separator.find(qn("w:pPr")).find(qn("w:spacing"))
    assert int(spacing.get(qn("w:line"))) / 20 == pytest.approx(37.97,
                                                                abs=0.1)


def test_the_bottom_margin_is_capped_not_measured():
    """Feedback item 10. `BOTTOM_MARGIN_FLOOR` is a CEILING, applied with
    `min`, so a page with plenty of blank paper at its foot gets slack
    rather than a wall."""
    from dockit.convert.docx_layout import BOTTOM_MARGIN_FLOOR, bottom_margin

    # The reference document's own geometry: 943.95pt page, content
    # ending at 809.82, so 134.13pt of genuinely blank paper.
    assert bottom_margin(943.95, 809.82) == BOTTOM_MARGIN_FLOOR


def test_content_running_near_the_sheet_edge_asks_for_no_bottom_margin():
    """The floor, or nothing. The bottom margin must never be the thing
    that spills the flow, and a gap too small to be the floor cannot be
    made into one without being exactly that.

    This used to keep the source's own smaller gap, on the half of the
    rule that says asking for MORE than the content leaves would wall
    out the very block the cap exists to keep. The other half is
    `tes9`: its content stops 1.01pt above the sheet edge, and handing
    that 1.01pt to the margin left a text area 581.50pt tall for a
    581.49pt content extent -- a hundredth of a point for a flow whose
    boxes are never exactly the source's ink, and its last block went to
    a second page. A 1pt bottom margin is not a margin anyone reads.
    """
    from dockit.convert.docx_layout import BOTTOM_MARGIN_FLOOR, bottom_margin

    assert bottom_margin(842.0, 835.0) == 0.0
    assert bottom_margin(842.0, 842.0) == 0.0
    # And content overrunning the sheet cannot ask for a negative margin.
    assert bottom_margin(842.0, 900.0) == 0.0
    # The boundary itself is past the "nothing" half; what it gets is
    # the floor less the drift room (`BOTTOM_DRIFT_ROOM`, next test).
    from dockit.convert.docx_layout import BOTTOM_DRIFT_ROOM
    assert bottom_margin(842.0, 842.0 - BOTTOM_MARGIN_FLOOR) == BOTTOM_MARGIN_FLOOR - BOTTOM_DRIFT_ROOM


def test_a_gap_barely_past_the_floor_keeps_drift_room():
    """`holdout24`: the foot row of logos ends 22pt above the sheet edge.
    Asking for the 20pt floor left 2pt for a flow that had drifted 1.7pt
    by then, plus the section break's own 1pt paragraph, and the whole
    53pt row went to a second page. A gap within `BOTTOM_DRIFT_ROOM` of
    the floor asks for that much less than the gap, so the flow keeps
    room to drift; `tes9`'s 1pt gap still asks for nothing, and a
    generous gap still gets the floor."""
    from dockit.convert.docx_layout import (BOTTOM_DRIFT_ROOM,
                                            BOTTOM_MARGIN_FLOOR, bottom_margin)

    assert bottom_margin(936.0, 914.0) == 22.0 - BOTTOM_DRIFT_ROOM
    assert bottom_margin(842.0, 822.0) == BOTTOM_MARGIN_FLOOR - BOTTOM_DRIFT_ROOM
    assert bottom_margin(842.0, 842.0 - BOTTOM_MARGIN_FLOOR - BOTTOM_DRIFT_ROOM) == BOTTOM_MARGIN_FLOOR
    assert bottom_margin(842.0, 835.0) == 0.0
    # And anything with room to spare gets the floor, unchanged.
    assert bottom_margin(842.0, 600.0) == BOTTOM_MARGIN_FLOOR


def test_the_text_area_is_taller_than_the_source_content(text_pdf, tmp_path):
    """The property item 10 actually needs, asserted end to end rather
    than through the constant.

    Before this, the text area's height EQUALLED the source's content
    extent by construction -- both margins derived from the same bboxes --
    leaving nothing for Word's own rendering to differ by. The signature
    block on the reference document went to page 2 on 0.02pt of slack.

    Asserted as a strict inequality with real headroom, not `>=`: equality
    is precisely the broken state, and a test that accepted it would pass
    against the code this replaces.
    """
    import json

    from dockit.convert import run
    from dockit.docpack import DocPack

    pack_dir = tmp_path / "dp"
    ingest(text_pdf, pack_dir)
    pack = DocPack.open(pack_dir)

    blocks = pack.page_blocks(1)
    images = pack.page_images(1)
    boxes = [b["bbox"] for b in blocks] + [r["bbox"] for r in images]
    content_top = min(b[1] for b in boxes)
    content_bottom = max(b[3] for b in boxes)
    content_height = content_bottom - content_top

    out = run(pack, "docx-layout", tmp_path / "o.docx")
    section = Document(str(out)).sections[0]
    available = (section.page_height.pt
                 - section.top_margin.pt - section.bottom_margin.pt)

    assert available > content_height, (
        f"text area {available:.2f}pt is not taller than the source's "
        f"{content_height:.2f}pt of content -- no room for Word's own "
        "rendering to differ, which is what spilled the signature block")
    assert section.bottom_margin.pt > 0, (
        "text must not run to the sheet edge")


def test_a_mixed_face_line_keeps_both_faces(inline_bold_pdf, tmp_path):
    """The reason lines.json exists, asserted end to end."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(inline_bold_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    faces = {r.font.bold for p in doc.paragraphs for r in p.runs}
    assert True in faces and False in faces


def test_emit_paragraph_writes_no_indent_for_a_centred_block():
    """C1 end to end: `_emit_paragraph` must write NO `w:ind` at all for a
    centred paragraph -- the measured defect (the reference masthead
    landing 98-114pt right of centre because `infer_indent`'s number, half
    of the centring gap, got written as `w:ind w:left` on top of
    `w:jc="center"`)."""
    from dockit.convert import docx_layout as _dl

    document = Document()
    block = {"bbox": [150.0, 10.0, 450.0, 30.0], "font": {"size": 16.0}}
    lines = [{"bbox": [150.0, 10.0, 450.0, 30.0],
             "runs": [{"text": "TRANSKRIP AKADEMIK", "font": None}]}]
    column = [60.0, 540.0]
    paragraph = _dl._emit_paragraph(document, block, lines, column, None)

    from docx.enum.text import WD_ALIGN_PARAGRAPH
    assert paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER
    p_pr = paragraph._p.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pPr")
    assert p_pr is not None
    assert "w:ind" not in p_pr.xml


def test_a_lattice_table_becomes_a_real_word_table(table_pdf, tmp_path):
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert len(doc.tables) == 1
    assert doc.tables[0].cell(0, 0).text == "Region"


def test_table_cell_margins_are_zeroed(table_pdf, tmp_path):
    """The measured root cause of docx-exact's text loss: Word's default
    108-dxa side margins take 10.8pt from every cell."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "tblCellMar" in xml
    assert 'w:left w:w="0"' in xml or 'w:start w:w="0"' in xml


def test_row_heights_are_not_forced_exact(table_pdf, tmp_path):
    """`hRule="exact"` is what turns an overflow into silent clipping."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert 'w:hRule="exact"' not in xml


def test_row_heights_take_the_sources_own_measured_height_as_a_floor(
        table_pdf, tmp_path):
    """`row_heights` measured every row from the source's own cell
    geometry and then nothing used the answer, so a row's height came
    from its content alone. On a ruled table whose rows are all the same
    height in the source, that renders RAGGED: a row whose code fits one
    line comes out half the height of the row above it, whose code
    wrapped to two. Seen on `tes2`, where rows 4/7/9/11 (short course
    codes) visibly collapsed against their neighbours.

    `atLeast`, never `exact` -- the floor makes a short row match the
    source without capping a tall one, which is the clipping
    `test_row_heights_are_not_forced_exact` exists to forbid. Both
    properties are asserted together here so a later change cannot buy
    one by giving up the other."""
    from docx.enum.table import WD_ROW_HEIGHT_RULE

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    table = doc.tables[0]
    for index, row in enumerate(table.rows):
        assert row.height is not None, f"row {index} has no height floor"
        assert row.height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST, (
            f"row {index} rule is {row.height_rule}, expected AT_LEAST")
        assert row.height.pt > 0


def test_a_ruled_rows_floor_is_its_pitch_less_the_rule_it_is_drawn_with(
        stroked_lattice_pdf, tmp_path):
    """The rule between two rows is drawn OUTSIDE the declared height.

    A lattice cell's bbox runs stroke centre to stroke centre, so the
    stroke is inside `row_heights`' measurement and outside `w:trHeight`:
    a row given the whole pitch renders one stroke taller than the
    source's, every row, with nothing to telescope it away.

    This fixture rules 24.0pt apart at 0.6pt, written at 5 eighths
    (0.625, `border_eighths`), so every row asks for 23.375.
    On `tes6`'s 49 body rows -- 10.49pt apart at 0.57 -- the same 0.6pt a
    row measured 30pt by the table's foot, and put a third page under a
    two-page source.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(stroked_lattice_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    table = Document(str(out)).tables[0]
    assert [row.height.pt for row in table.rows] == pytest.approx([23.375] * 3, abs=0.03)


def test_uniform_inferred_rows_follow_baseline_pitch_exactly():
    """Classification bands are not visual row boundaries.

    The deliberately asymmetric 12/10/8pt inferred bboxes below surround
    anchors on a uniform 10pt pitch. A column-ruled table must render those
    as three equal rows, while leaving its genuine header alone.
    """
    from docx import Document
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_ROW_HEIGHT_RULE

    def inferred_cell(top, bottom, anchor):
        return {"bbox": [0.0, top, 40.0, bottom], "font": None,
                "lines": [[2.0, anchor - 2.0, 20.0, anchor + 2.0]]}

    cells = [
        [inferred_cell(0.0, 10.0, 5.0)],
        [inferred_cell(10.0, 22.0, 15.0)],
        [inferred_cell(22.0, 32.0, 25.0)],
        [inferred_cell(32.0, 40.0, 35.0)],
    ]

    class Pack:
        def table_cells(self, table_id):
            return cells

        def table_rows(self, table_id):
            return [["Header"], ["One"], ["Two"], ["Three"]]

        def table_entry(self, table_id):
            return {"id": table_id, "unruled_rows": True}

    document = Document()
    dl._emit_table(document, Pack(), {"table_id": "t01"}, [])
    table = document.tables[0]
    assert table.rows[0].height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST
    for row in table.rows[1:]:
        assert row.height_rule == WD_ROW_HEIGHT_RULE.EXACTLY
        assert row.height.pt == pytest.approx(10.0, abs=0.05)
        assert row.cells[0].vertical_alignment == WD_ALIGN_VERTICAL.TOP


def test_unevenly_inferred_rows_take_their_own_anchor_pitch():
    """`holdout30`'s transcript: 60 body rows on an 8pt pitch, unruled
    between courses and ruled between semesters. The splitter's bands
    put a semester rule's row at 11pt and the row under it at 5 -- the
    rule lands 0.6pt above a baseline -- and the table's pitches are
    not uniform (sub-total rows), so the uniform path declined and the
    11pt band was asked for as the row's height: +3pt at every semester,
    27pt by the foot, and a second page. Each inferred body row is at
    least the pitch from its own anchor to the next row's; the last
    row, a row holding a two-line cell and rows without an anchor keep
    their measured height; the header keeps its own."""
    from docx import Document
    from docx.enum.table import WD_ROW_HEIGHT_RULE

    def cell(top, bottom, *anchors):
        record = {"bbox": [0.0, top, 40.0, bottom], "font": None}
        if anchors:
            record["lines"] = [[2.0, a - 3.7, 20.0, a + 3.7] for a in anchors]
        return record

    cells = [
        [cell(0.0, 16.0, 8.0)],                # header
        [cell(16.0, 24.0, 19.6)],
        [cell(24.0, 35.0, 27.6)],              # 11pt band, 8pt pitch
        [cell(35.0, 40.0, 35.6)],              # 5pt band, 8pt pitch
        [cell(40.0, 60.0, 43.6, 51.6)],        # two lines: measured
        [cell(60.0, 68.0, 63.6)],              # last: measured
    ]

    class Pack:
        def table_cells(self, table_id):
            return cells

        def table_rows(self, table_id):
            return [["H"], ["a"], ["b"], ["c"], ["d e"], ["f"]]

        def table_entry(self, table_id):
            return {"id": table_id, "unruled_rows": True}

    document = Document()
    dl._emit_table(document, Pack(), {"table_id": "t01"}, [])
    rows = document.tables[0].rows
    heights = [round(row.height.pt, 2) for row in rows]
    # Row 3's next row holds a two-line cell and has no anchor, so it
    # keeps its 5pt band (the content grows it); row 4 keeps its 20.
    assert heights == [16.0, 8.0, 8.0, 5.0, 20.0, 8.0]
    assert dl.anchored_row_heights(cells, dl.row_heights(cells)) == heights
    assert all(row.height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST for row in rows)


def test_ordinary_table_cells_get_exact_line_spacing_not_words_auto_default(
        table_pdf, tmp_path):
    """The `tes2` defect: `_emit_table` zeroed `space_before`/
    `space_after` on every cell but never touched `line_spacing` at all
    -- unlike `_emit_paragraph` and `_emit_kv_table` (both already fixed
    for the same underlying bug, see `line_spacing_value`'s docstring),
    which left every cell at Word's own document-default
    `lineRule="auto"` 1.15x -- worse than either of the other two paths'
    pre-fix bugs, since it isn't even derived from the source's own
    measured pitch. On the real document (49 data rows across a 2-page
    transcript) this alone was enough to spill the table's last rows
    onto an otherwise-empty extra page.

    Catches: leaving `line_spacing` unset, which writes no line-rule
    override at all and falls through to the document default."""
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    table = doc.tables[0]
    checked = 0
    for row in table.rows:
        for cell in row.cells:
            spacing = cell.paragraphs[0]._p.pPr.find(qn("w:spacing"))
            assert spacing is not None, "cell has no <w:spacing> at all"
            assert spacing.get(qn("w:lineRule")) == "exact", (
                f"lineRule is {spacing.get(qn('w:lineRule'))!r}, "
                "expected 'exact'")
            checked += 1
    assert checked > 0


def test_an_empty_cell_matches_its_filled_row_neighbour_s_formatting():
    """The `tes5` defect: a lattice row whose cell has no words at all
    (`_font_of` then reports no font -- the blank 'Subject' column on
    every row of the transcript table) got NEITHER a font on its run nor
    a measured `line_spacing`, so it fell through to Word's own
    document-default `w:sz 22`/Cambria (rendered as NotoSerif on this
    stack) at `w:lineRule="auto"` 1.15x -- taller than every filled
    neighbour in the same row, which measured `w:sz 14`/Calibri at
    `w:lineRule="exact"` `w:line="140"`. Under `AT_LEAST` that ONE
    paragraph then set the height of the WHOLE row: 44 such rows cost a
    page on the real document (row pitch 13.25pt against the source's
    11.34pt).

    Built directly against `_emit_table` with a hand-built pack stub, in
    the same style as the collision/span tests above: one row, a filled
    cell measured at Calibri 7pt / 10pt pitch beside a genuinely empty
    one (`font: None`, `lines: []`, exactly what `ingest/tables.py`
    reports for a blank cell).

    Catches: the empty cell's own `record.get("font")` being `None` and
    used as-is, leaving its run with no `_apply_font` call and its
    `line_spacing` computed from empty `lines`/`None` size -- which is
    exactly the pre-fix state (confirmed by stashing the fix and
    re-running this test against the unmodified module: the empty
    cell's `w:sz` comes back absent and its `w:spacing` comes back
    `w:line="240" w:lineRule="auto"` instead of matching the filled
    cell)."""
    from docx import Document
    from docx.oxml.ns import qn

    filled_font = {"family": "Calibri", "size": 7.0}
    cells = [[
        {"bbox": [0.0, 0.0, 50.0, 10.0], "font": filled_font,
         "lines": [[2.0, 1.0, 40.0, 8.0], [2.0, 11.0, 40.0, 18.0]],
         "line_records": []},
        {"bbox": [50.0, 0.0, 90.0, 10.0], "font": None, "lines": [],
         "line_records": []},
    ]]
    rows = [["Filled", ""]]

    class _FakePack:
        def table_cells(self, table_id):
            return cells

        def table_rows(self, table_id):
            return rows

    document = Document()
    dl._emit_table(document, _FakePack(), {"table_id": "t-empty"}, [])
    table = document.tables[0]
    filled_p = table.rows[0].cells[0].paragraphs[0]
    empty_p = table.rows[0].cells[1].paragraphs[0]

    filled_sz = filled_p.runs[0]._element.find(qn("w:rPr")).find(qn("w:sz"))
    empty_rpr = empty_p.runs[0]._element.find(qn("w:rPr"))
    empty_sz = empty_rpr.find(qn("w:sz")) if empty_rpr is not None else None
    assert empty_sz is not None, "empty cell's run carries no <w:sz> at all"
    assert empty_sz.get(qn("w:val")) == filled_sz.get(qn("w:val"))

    filled_spacing = filled_p._p.pPr.find(qn("w:spacing"))
    empty_spacing = empty_p._p.pPr.find(qn("w:spacing"))
    assert empty_spacing is not None, "empty cell has no <w:spacing> at all"
    assert dict(empty_spacing.attrib) == dict(filled_spacing.attrib)


def test_cell_borders_are_drawn_from_the_source_rules(table_pdf, tmp_path):
    """The one place this target must beat its reference: vertical
    separators derived from vector data, not guessed from structure.

    Mere presence (`count(...) > 0`) would pass even if only a single
    vertical rule survived out of dozens -- exactly the reference tool's
    measured failure (396/395 top/bottom sides against only 29/31
    start/end). On this fully-ruled fixture the four side counts come out
    equal (17 each), so requiring `start`/`end` to be at least half of
    `top` catches a collapse of the vertical sides while still tolerating
    the ordinary asymmetry of a ragged or partially-ruled table."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    top = xml.count("<w:top ")
    start = xml.count("<w:start ")
    end = xml.count("<w:end ")
    assert start > 0
    assert end > 0
    assert start >= top / 2
    assert end >= top / 2


def test_grid_col_widths_track_the_source_not_a_uniform_default(table_pdf, tmp_path):
    """C2 (whole-branch review): `document.add_table` writes a `tblGrid`
    of EQUAL default widths, and with `tblLayout` fixed that grid wins over
    any per-cell `tcW` -- measured on the reference document as every
    column rendering at a uniform ~46.3pt regardless of the source, up to
    9x off a narrow 17pt column. `table_pdf`'s columns are drawn at 120,
    80, 80, 80 -- genuinely unequal -- so a fixed converter's `gridCol`
    values must be unequal too, not collapsed to one repeated number."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    table = Document(str(out)).tables[0]
    grid_cols = table._tbl.tblGrid.gridCol_lst
    widths_pt = [col.w.pt for col in grid_cols]
    assert len(set(round(w, 1) for w in widths_pt)) > 1, (
        f"gridCol widths must vary with the source, got {widths_pt}")
    # The widest drawn column (120pt) must read back noticeably wider than
    # the narrowest (80pt) -- not merely "not all equal" by rounding noise.
    assert max(widths_pt) > min(widths_pt) * 1.2


def test_grid_col_widths_sum_to_the_table_width_despite_a_merged_cell(
        merged_header_table_pdf, tmp_path):
    """The derivation this converter must get right: a per-column width is
    the MIN non-None cell width in that column, not the MAX.

    `merged_header_table_pdf` genuinely contains a merged cell -- its
    header row draws one bordered cell 120pt wide over what the two data
    rows below rule as two separate 60pt columns. Probing pdfplumber
    directly (see the fixture's docstring) confirms this is reported as a
    real merge: row 0's per-cell bboxes come back as
    `[wide(0..120), None, narrow(120..180)]`, so only column 0 ever sees a
    width sample (120) bigger than its true 60pt column width.

    Taking the MAX per column folds that span into column 0 and inflates
    the whole table: emitted widths [120, 60, 60] sum to 240pt against a
    true table width of 180pt (60+60+60, confirmed below from the same
    per-cell bboxes the converter reads) -- 33% too wide, the same shape of
    error the user re-reported on the real transcript table (881.6pt
    emitted against a true 555.6pt). Taking the MIN recovers the table's
    real width exactly: every column has at least one unmerged cell, and a
    merged cell can only ever be wider than the column it is measured
    against, never narrower.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(merged_header_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    cells = pack.table_cells(table_id)
    assert cells is not None, "fixture must be lattice-detected with cell bboxes"
    # Confirm the merge actually survived ingestion: some row must have a
    # None cell sitting next to a non-None one, or this fixture proves
    # nothing (a merge-free table can't discriminate min from max).
    has_merge = any(cell is None for row in cells for cell in row)
    assert has_merge, "fixture must contain a genuine merged (None) cell"

    x0s = [cell["bbox"][0] for row in cells for cell in row if cell is not None]
    x1s = [cell["bbox"][2] for row in cells for cell in row if cell is not None]
    table_width = max(x1s) - min(x0s)

    out = run(pack, "docx-layout", tmp_path / "o.docx")
    table = Document(str(out)).tables[0]
    widths_pt = [col.w.pt for col in table._tbl.tblGrid.gridCol_lst]

    assert abs(sum(widths_pt) - table_width) < 1.0, (
        f"gridCol widths {widths_pt} sum to {sum(widths_pt):.1f}, "
        f"table's true width is {table_width:.1f}")


def test_a_stroked_rect_lattice_produces_no_false_box_warning(table_pdf, tmp_path):
    """I2 follow-up (whole-branch review): a table whose lattice is drawn
    as stroked rects (`table_pdf`'s own shape -- `pdf.cell(..., border=1)`
    per cell) reports its lattice under `graphics["boxes"]`, not `rules`.
    `box_edges` feeds those into the same cell-border matching `_emit_table`
    uses, so every one of those boxes is genuinely drawn, as a cell border
    -- yet `classify_decorations` used to see them unfiltered and report
    "0 rule(s) and 16 box(es) matched no block and were not drawn" for a
    table whose 16 cells were every one of them bordered. The complement
    computed from `table_consumed_box_indices` must exclude all of them, so
    no such warning fires at all."""
    import warnings as warnings_module

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    with warnings_module.catch_warnings(record=True) as caught:
        warnings_module.simplefilter("always")
        run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    box_warnings = [str(entry.message) for entry in caught
                    if "box(es)" in str(entry.message)
                    and "0 box(es)" not in str(entry.message)]
    assert box_warnings == [], (
        f"a fully-bordered stroked-rect lattice must not be reported as "
        f"unmatched boxes, got {box_warnings}")


def test_a_bold_header_cell_keeps_its_face(table_pdf, tmp_path):
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    table = Document(str(out)).tables[0]
    header_runs = [r for p in table.cell(0, 0).paragraphs for r in p.runs]
    body_runs = [r for p in table.cell(1, 0).paragraphs for r in p.runs]
    assert header_runs and header_runs[0].font.bold is True
    assert body_runs and body_runs[0].font.bold is not True


def test_top_margin_covers_a_masthead_image_above_every_block(
        masthead_image_pdf, tmp_path):
    """C3 (whole-branch review): the content union that sets margins used
    to cover BLOCK bboxes only. An annotation-sourced masthead carries no
    text and gets no block record at all, so on the reference document the
    union missed the logo (top 23.84) entirely, the top margin came out at
    the first BLOCK's top (99.85), and the masthead paragraph then added
    its own ~52pt height on top of that margin -- pushing the whole page
    down. `masthead_image_pdf`'s image sits at y=10, its first block at
    y=90; the top margin must land at or above the image, not the block."""
    from docx.shared import Pt

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(masthead_image_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    image_top = pack.page_images(1)[0]["bbox"][1]
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    section = Document(str(out)).sections[0]
    assert section.top_margin <= Pt(image_top) + Pt(0.5)


def test_an_annotation_image_is_placed(annot_image_pdf, tmp_path):
    """The logo that page-level extraction could not even see."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(annot_image_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        names = zf.namelist()
    assert any(n.startswith("word/media/") for n in names)


def _image_row_items(image_bbox, *block_bboxes):
    """One image item and some paragraph items, in reading order."""
    from dockit.convert.layout_ir import LayoutItem

    items = [LayoutItem(kind="image", bbox=tuple(image_bbox),
                        payload={"image": {"name": "logo.png",
                                           "bbox": list(image_bbox)}})]
    for index, bbox in enumerate(block_bboxes, start=1):
        items.append(_ir_item(f"b{index:02d}", bbox))
    return sorted(items, key=lambda item: (item.bbox[1], item.bbox[0]))


def test_a_seal_beside_a_title_is_read_as_one_row():
    """`tes8` page 1's own numbers: the seal at y 57.7-127.2 with the
    title at y 61.4-76.5 and the address block at y 87.9-121.2, both
    starting well right of the seal's x1 of 90.8. Both text blocks share
    the seal's band entirely and neither touches its column, so the three
    are one row and the row starts at the seal's index."""
    items = _image_row_items([22.75, 57.71, 90.8, 127.17],
                             [245.65, 61.39, 434.9, 76.5],
                             [117.62, 87.86, 562.92, 121.17])
    rows = dl._image_rows(items)

    assert list(rows) == [0]
    row = rows[0]
    assert row["image_first"] is True
    assert row["indices"] == (0, 1, 2)
    assert len(row["partners"]) == 2
    assert row["bbox"] == (22.75, 57.71, 562.92, 127.17)


def test_a_logo_stacked_above_a_title_is_not_a_row():
    """`tes.pdf`'s masthead: the logo ends at y 75.84 and the first
    heading starts at y 99.85, 24pt clear of it. Both happen to be
    centred, so x alone would say "two columns"; the empty band is what
    says one is above the other, and it must keep the stacked path."""
    items = _image_row_items([281.12, 23.84, 337.12, 75.84],
                             [104.88, 99.85, 509.51, 111.35])

    assert dl._image_rows(items) == {}


def test_a_page_wide_line_crossing_a_logo_s_band_is_not_beside_it():
    """`tes3` page 1: a document-number line at y 31.5-39.5 shares 5.5pt
    of band with the logo at y 34.0-90.7 -- but it runs x 31.2-586.1,
    straight THROUGH the logo's 275.0-331.7. Nothing is beside anything
    here; the line is over the logo, and both stay in the flow."""
    items = _image_row_items([274.96, 34.02, 331.65, 90.71],
                             [31.18, 31.47, 586.05, 39.47])

    assert dl._image_rows(items) == {}


def test_text_narrowly_clearing_a_logo_is_still_beside_it():
    """`tes10` page 1's university crest, verbatim: it ends at x 138.72
    and the masthead's address block begins at 140.94, so the two clear
    each other by 2.22pt while sharing 100% of the crest's band.

    Disjointness is the whole horizontal test. It used to be the IR's
    `COLUMN_GUTTER_MIN_PT` (12pt), which answers a different question --
    how wide a blank strip divides a text FLOW into two columns -- and a
    logo with text beside it is not two text columns. Under the borrowed
    bar the crest was stacked above the masthead instead of printed
    beside it, pushing the whole page down by its full height."""
    items = _image_row_items([62.6, 10.12, 138.72, 84.37],
                             [140.94, 7.51, 480.1, 123.73])

    rows = dl._image_rows(items)
    assert list(rows) == [0]
    assert rows[0]["image_first"] is True
    assert rows[0]["bbox"] == (62.6, 7.51, 480.1, 123.73)


def test_text_on_both_sides_of_an_image_is_left_alone():
    """A three-cell row is real but unmeasured here, so it is
    deliberately not emitted by this two-cell rule."""
    items = _image_row_items([245.0, 57.71, 315.0, 127.17],
                             [20.0, 61.39, 200.0, 76.5],
                             [360.0, 61.39, 540.0, 76.5])

    assert dl._image_rows(items) == {}


def test_a_band_of_logos_and_text_is_one_row_of_five():
    """`holdout24` page 1's foot: four logos (x 52-105, 111-164, 443-495,
    500-553; y 861-914) with a three-line motto between them (x
    167-441, y 862-897). The anchor-and-partners rule took the
    right-hand logo and the motto as one row and left the other three
    logos to a row of their own, so the band was set twice over and
    spilled the page. Every item stands on one band; the five are one
    row of five columns, and no image row is carved out of it."""
    from dockit.convert.layout_ir import LayoutItem

    def image(x0, x1):
        return LayoutItem(kind="image", bbox=(x0, 861.0, x1, 914.0),
                          payload={"image": {"bbox": [x0, 861.0, x1, 914.0]}})
    logos = [image(443.0, 495.0), image(111.0, 164.0), image(52.0, 105.0),
             image(500.0, 553.0)]
    motto = _ir_item("m", [167.0, 862.0, 441.0, 897.0])
    items = logos + [motto]

    assert dl._image_rows(items) == {}
    rows = dl._band_rows(items)
    assert list(rows) == [0]
    assert rows[0]["columns"] == ((logos[2],), (logos[1],), (motto,),
                                  (logos[0],), (logos[3],))


def test_a_paragraph_touching_one_member_does_not_sink_the_row():
    """Job fc3c8d6b, an ijazah, verbatim: 'DEAN', its QR and its signer
    at x 70-312, a stamp (an annotation whose box is padded up to y 445)
    and the photo in front of it at 390-512, 'RECTOR', its QR and its
    signer at 573-786. The padding overlaps the line above, 'with all
    rights ... / Awarded in Kolaka ...' (x 226-710, y 426-459), by 14pt;
    that paragraph joined the band, spanned every column, and the nine
    items were set one under another onto a second page. It shares a
    band with the stamp alone and lies across members it shares none
    with: the row is the other eight, three columns, and the paragraph
    stays in the flow."""
    from dockit.convert.layout_ir import LayoutItem

    def image(box):
        return LayoutItem(kind="image", bbox=box, payload={"image": {"bbox": list(box)}})
    above = _ir_item("above", [226.0, 426.0, 710.0, 459.0])
    stamp = image((390.0, 445.0, 468.0, 572.0))
    photo = image((446.0, 470.0, 512.0, 559.0))
    dean = _ir_item("dean", [70.0, 473.0, 116.0, 487.0])
    rector = _ir_item("rector", [573.0, 473.0, 640.0, 487.0])
    qr_left = image((71.0, 485.0, 129.0, 536.0))
    qr_right = image((578.0, 485.0, 633.0, 536.0))
    signer_left = _ir_item("signer_left", [70.0, 542.0, 312.0, 568.0])
    signer_right = _ir_item("signer_right", [573.0, 542.0, 786.0, 568.0])
    items = [above, stamp, photo, dean, rector, qr_left, qr_right,
             signer_left, signer_right]

    rows = dl._band_rows(items)

    assert list(rows) == [1]
    assert rows[1]["columns"] == ((dean, qr_left, signer_left),
                                  (stamp, photo),
                                  (rector, qr_right, signer_right))


def test_a_paragraph_across_a_pair_still_keeps_them_in_the_flow():
    """The bridge rule only drops a member that touches ONE other: a
    page-wide line sharing a band with both partners is still no row."""
    left = _ir_item("left", [20.0, 100.0, 200.0, 130.0])
    right = _ir_item("right", [300.0, 100.0, 480.0, 130.0])
    across = _ir_item("across", [10.0, 110.0, 500.0, 140.0])

    assert dl._band_rows([left, right, across]) == {}


def test_images_drawn_over_each_other_are_one_group():
    """The ijazah's stamp and the photo in front of it overlap in x and
    y: one group, set side by side. A picture under them is not."""
    from dockit.convert.layout_ir import LayoutItem

    def image(box):
        return LayoutItem(kind="image", bbox=box, payload={"image": {"bbox": list(box)}})
    stamp = image((390.0, 445.0, 468.0, 572.0))
    photo = image((446.0, 470.0, 512.0, 559.0))
    below = image((400.0, 580.0, 450.0, 620.0))

    assert dl._layered_images([stamp, photo, below], 0) == [0, 1]
    assert dl._layered_images([below, stamp], 0) == [0]


def test_a_legend_table_with_a_signature_stack_beside_it_is_one_row():
    """`tes12` page 2, verbatim: the grade legend is a lattice table at x
    28.4-238.1, y 300.5-430.4, and five paragraphs stand to its right
    inside that band -- 'Bandung, / Ketua Jurusan Keperawatan' (y
    303.2-323.5), 'Direktur' (314.5-323.5), the two names on one line
    (405.2-414.2) and the two NIP lines (416.6-425.6). The IR reads all
    six as one column: the table's band swallows every row, and the
    stack's left edges spread 185pt, so `_is_column` refuses it. Rendered
    in sequence the stack sat UNDER the legend, 130pt low.

    A table beside text is the seal-beside-a-title shape with a table
    where the picture was, and it is read by the same rule."""
    from dockit.convert.layout_ir import LayoutItem

    table = LayoutItem(kind="table", bbox=(28.35, 300.53, 238.11, 430.36),
                       payload={"block": {"id": "t1", "role": "table",
                                          "bbox": [28.35, 300.53, 238.11,
                                                   430.36]}})
    items = sorted([
        table,
        _ir_item("b09", [455.7, 303.2, 564.8, 323.5]),
        _ir_item("b10", [324.1, 314.5, 356.2, 323.5]),
        _ir_item("b11", [272.6, 405.2, 562.5, 414.2]),
        _ir_item("b12", [287.2, 416.6, 393.1, 425.6]),
        _ir_item("b13", [457.3, 416.6, 563.2, 425.6]),
    ], key=lambda item: (item.bbox[1], item.bbox[0]))

    rows = dl._image_rows(items)

    assert list(rows) == [0]
    row = rows[0]
    assert row["image"] is table
    assert row["image_first"] is True
    assert row["indices"] == (0, 1, 2, 3, 4, 5)
    assert row["bbox"] == (28.35, 300.53, 564.8, 430.36)


def test_two_paragraphs_printed_abreast_in_one_flow_are_one_row():
    """`tes12` page 2's 'Direktur' (x 324.1-356.2, y 314.5-323.5) and
    'Bandung, / Ketua Jurusan Keperawatan' (x 455.7-564.8, y 303.2-323.5)
    reach `_render_ir_column` as two consecutive items of ONE column --
    the legend table beside them kept the IR from splitting the row --
    and were emitted one under the other: 'Direktur' a line below the
    band it shares with 'Ketua Jurusan Keperawatan', and everything under
    it a line low with it. The two NIP lines are the same shape.

    The test is `_beside_image`'s: they share a band and clear each other
    in x. Reading order puts the LEFT one second here (the right one
    starts higher), so the row is keyed by the first index and orders
    its cells by x. A pair that merely stacks, or overlaps in x, is left
    in the flow. Height is no bar: a tall pair set one under the other
    costs the page the whole partner's height (`holdout13` page 2's
    two-line names, 25.6pt, spilled the page), and a table row holds a
    tall cell as well as a short one."""
    direktur = _ir_item("b10", [324.1, 314.5, 356.2, 323.5])
    bandung = _ir_item("b09", [455.7, 303.2, 564.8, 323.5])
    names = _ir_item("b11", [272.6, 405.2, 562.5, 414.2])
    nip_left = _ir_item("b12", [287.2, 416.6, 393.1, 425.6])
    nip_right = _ir_item("b13", [457.3, 416.6, 563.2, 425.6])

    rows = dl._band_rows([bandung, direktur, names, nip_left, nip_right])

    assert list(rows) == [0, 3]
    assert rows[0]["columns"] == ((direktur,), (bandung,))
    assert rows[0]["indices"] == (0, 1)
    assert rows[0]["bbox"] == (324.1, 303.2, 564.8, 323.5)
    assert rows[3]["columns"] == ((nip_left,), (nip_right,))

    # Stacked: 'Bandung,' over the names, no shared band.
    assert dl._band_rows([bandung, names]) == {}
    # Overlapping in x: the names line runs under both NIPs.
    assert dl._band_rows([names, nip_right]) == {}
    # Tall is still a row: two 30pt paragraphs abreast.
    tall = [_ir_item("a", [10, 0, 80, 30]), _ir_item("b", [120, 0, 190, 30])]
    assert dl._band_rows(tall)[0]["columns"] == ((tall[0],), (tall[1],))


def test_three_labels_on_one_baseline_are_one_row_of_three():
    """Three signature labels abreast -- 'Mengetahui' | 'Menyetujui' |
    'Mahasiswa' -- in one column: one row of three, partners by x."""
    a = _ir_item("a", [40.0, 700.0, 120.0, 710.0])
    b = _ir_item("b", [240.0, 700.0, 320.0, 710.0])
    c = _ir_item("c", [440.0, 700.0, 520.0, 710.0])
    d = _ir_item("d", [40.0, 760.0, 300.0, 770.0])

    rows = dl._band_rows([b, a, c, d])

    assert list(rows) == [0]
    assert rows[0]["columns"] == ((a,), (b,), (c,))
    assert rows[0]["indices"] == (0, 1, 2)
    assert rows[0]["bbox"] == (40.0, 700.0, 520.0, 710.0)
    # A stack is not a row.
    assert dl._band_rows([a, d]) == {}
    # Indices in `skip` (taken by an image row) never join a row, and the
    # two that remain are a row of their own.
    rows = dl._band_rows([a, b, c], skip={1})
    assert list(rows) == [0] and rows[0]["columns"] == ((a,), (c,))


def test_band_rows_pair_items_out_of_reading_order():
    """`holdout10` page 1's signature grid reaches the column as
    [right title, right name, left title, left name]: the reading order
    finished the right-hand column before starting the left, so no two
    partners are consecutive, and a consecutive-only pairing set all
    four one under the other -- two 50pt signature gaps instead of one,
    and the page spilled. Band-sharing is the whole test: the titles are
    one row (keyed by the first of them), the names another."""
    right_title = _ir_item("r1", [363.7, 437.9, 540.0, 465.5])   # 'Pekanbaru, ... / Ketua ...'
    right_name = _ir_item("r2", [363.7, 516.1, 540.0, 543.7])    # two lines, 27.6pt
    left_title = _ir_item("l1", [60.0, 451.7, 200.0, 465.5])
    left_name = _ir_item("l2", [60.0, 516.1, 250.0, 543.7])

    rows = dl._band_rows([right_title, right_name, left_title, left_name])

    assert list(rows) == [0, 1]
    assert rows[0]["columns"] == ((left_title,), (right_title,))
    assert rows[0]["indices"] == (0, 2)
    assert rows[0]["bbox"] == (60.0, 437.9, 540.0, 465.5)
    assert rows[1]["columns"] == ((left_name,), (right_name,))
    assert rows[1]["indices"] == (1, 3)


def test_band_rows_stack_a_columns_items_in_one_cell():
    """`holdout10` page 1 as ingested: the right-hand signature ('Pekanbaru,
    ... / Ketua Program Studi / ... / Drs. Sim Cummings / NIP') is ONE
    block 104pt tall, and the left-hand one is two blocks, 'Plt.
    Direktur,' and the name 64pt under it, each sharing a band with the
    right block but not with each other. They are one row of two
    columns: the right block alone, the left pair stacked in one cell in
    y order -- the cell flows them, so the name keeps its gap. Items
    that overlap in x stack; columns that overlap in x are no row."""
    right = _ir_item("r", [563.0, 438.0, 760.0, 542.0])
    plt = _ir_item("l1", [206.0, 452.0, 269.0, 464.0])
    name = _ir_item("l2", [146.0, 516.0, 329.0, 542.0])

    rows = dl._band_rows([right, plt, name])

    assert list(rows) == [0]
    assert rows[0]["columns"] == ((plt, name), (right,))
    assert rows[0]["indices"] == (0, 1, 2)
    assert rows[0]["bbox"] == (146.0, 438.0, 760.0, 542.0)


def test_band_rows_measure_a_boxed_block_by_its_box():
    """`holdout30` page 1: 'Pas Photo / 3x4' (text y 62-78) sits in a
    photo frame drawn 34-102 at the page's right, beside 'Nomor:'
    (58-66), '49' (65-76) and the top of the NAMA key/value table
    (75-146). Measured by its text the frame shares a band with nothing
    but 'Nomor:' and '49'; emitted as its own row it pushed the table
    under the frame's foot, 64pt down the page. `extent` hands the
    detector the box, and a band is shared by a whole line's worth of
    overlap (`BAND_OVERLAP_MIN_PT`) as well as by 80% of the shorter:
    the table's top 27pt stands beside the frame. One row: the left
    stack in y order, the frame at the right."""
    from dockit.convert.layout_ir import LayoutItem

    nomor = _ir_item("n", [287.0, 58.0, 313.0, 66.0])
    photo = _ir_item("p", [484.0, 62.0, 518.0, 78.0])
    nr = _ir_item("x", [77.0, 65.0, 89.0, 76.0])
    nama = LayoutItem(kind="table", bbox=(63.0, 75.0, 435.0, 146.0),
                      payload={"block": {"id": "t", "bbox": [63.0, 75.0, 435.0, 146.0]},
                               "source_block_id": "t", "lines": ()})
    box = (470.6, 34.3, 531.0, 102.5)

    def extent(item):
        return box if item is photo else item.bbox

    rows = dl._band_rows([nomor, photo, nr, nama], extent=extent)

    assert list(rows) == [0]
    assert rows[0]["columns"] == ((nomor, nr, nama), (photo,))
    assert rows[0]["bbox"] == (63.0, 34.3, 531.0, 146.0)
    # Without the frame only the caption and '49' share a band.
    bare = dl._band_rows([nomor, photo, nr, nama])
    assert list(bare) == [1] and bare[1]["columns"] == ((nr,), (photo,))


def test_a_photo_frame_beside_a_paragraph_is_one_row_with_it(tmp_path):
    """End to end, `holdout30` page 1's numbers: 'Nomor:' (287-313, y
    58-66), the boxed caption 'Pas Photo 3x4' (text 484-518, y 62-78, in
    a frame 470-531 x 34-102), '49' (77-89, y 65-76) and the NAMA block
    (63-435, y 75-146) whose top 27pt stands beside the FRAME and shares
    no band with the caption's text. The IR keeps all four in one
    column; the frame is the caption's extent, so they are one 1x2 row
    -- the three left items stacked in the left cell, the boxed caption
    in the right -- and NAMA is not pushed under the frame's foot.
    Catches the pre-fix flow, which measured the caption by its text and
    set NAMA a row below, 64pt down the page."""
    from docx.oxml.ns import qn
    from dockit.docpack import DocPack

    nomor = _fidelity_block("n", (287.0, 58.0, 313.0, 66.0), "Nomor:")
    photo = _fidelity_block("p", (484.0, 62.0, 518.0, 78.0), "Pas Photo 3x4")
    nr = _fidelity_block("x", (77.0, 65.0, 89.0, 76.0), "49")
    nama = _fidelity_block("a", (63.0, 75.0, 435.0, 146.0),
                           "NAMA : SRI BADRUL AINI N P M : 20130007 TEMPAT : Medan")
    blocks = [nomor, photo, nr, nama]
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 612.0, "height": 792.0,
                    "blocks": blocks, "lines": lines}])
    pack.write_page_graphics(1, {
        "rules": [],
        "boxes": [{"bbox": [470.6, 34.3, 531.0, 102.5], "width": 0.6,
                   "stroke": True, "fill": None}]})

    document = Document(str(dl.to_docx_layout(
        DocPack.open(tmp_path / "manual-dp"), tmp_path / "frame-row.docx")))

    def ink(cell):  # the boxed caption is a nested table inside its cell
        return "".join(t.text or "" for t in cell._tc.iter(qn("w:t")))

    assert len(document.tables) == 1
    cells = document.tables[0].rows[0].cells
    assert len(cells) == 2
    assert "Nomor:" in ink(cells[0]) and "NAMA" in ink(cells[0])
    assert "Pas Photo" in ink(cells[1])


def test_band_rows_take_two_tables_abreast():
    """`holdout15`'s two key/value tables ('NAMA MAHASISWA / NIM / JENIS
    KELAMIN' left, 'PROGRAM STUDI / SEMESTER' right) share a band and
    were set one under the other. A table is as much a row's partner as
    a paragraph, and so is an image `_image_rows` left behind."""
    from dockit.convert.layout_ir import LayoutItem

    def table(block_id, bbox):
        return LayoutItem(kind="table", bbox=tuple(bbox),
                          payload={"block": {"id": block_id, "bbox": list(bbox)},
                                   "source_block_id": block_id, "lines": ()})
    left = table("t1", [31.0, 100.0, 280.0, 140.0])
    right = table("t2", [300.0, 100.0, 560.0, 128.0])
    image = LayoutItem(kind="image", bbox=(300.0, 100.0, 560.0, 128.0),
                       payload={"image": {}})

    rows = dl._band_rows([left, right])
    assert list(rows) == [0] and rows[0]["columns"] == ((left,), (right,))
    assert dl._band_rows([left, image])[0]["columns"] == ((left,), (image,))


def test_band_rows_take_two_tables_that_touch():
    """`tes.pdf`'s transcript: courses 1-29 in a lattice table at x
    31-309 and 30-57 in another at 309-587 -- the two share their
    ruling at x 309 and stand on one band (y 339-638 and 339-629).
    Touching is not overlapping: set one under the other the right
    table went 316pt down the page and the transcript to a second page,
    which it has done since before every phase this file records."""
    from dockit.convert.layout_ir import LayoutItem

    def table(block_id, bbox):
        return LayoutItem(kind="table", bbox=tuple(bbox),
                          payload={"block": {"id": block_id, "bbox": list(bbox)},
                                   "source_block_id": block_id, "lines": ()})
    left = table("t1", [31.2, 339.0, 309.0, 638.0])
    right = table("t2", [309.0, 339.0, 587.0, 629.0])

    rows = dl._band_rows([left, right])
    assert list(rows) == [0] and rows[0]["columns"] == ((left,), (right,))
    # Overlapping by a hair is still no row.
    assert dl._band_rows([left, table("t3", [308.0, 339.0, 587.0, 629.0])]) == {}


def test_band_rows_seat_a_photo_between_two_signatures():
    """`holdout10` page 1: the graduate's photo (x 407-492, y 439-524)
    stands BETWEEN the two signatures. `_image_rows` leaves text on both
    sides of a picture alone, so the photo reached the flow as a
    trailing item and was set under the signature row -- 85pt the page
    did not have, and a blank page after every page. It is the middle
    column of the row."""
    from dockit.convert.layout_ir import LayoutItem

    right = _ir_item("r", [563.0, 438.0, 760.0, 542.0])
    plt = _ir_item("l1", [206.0, 452.0, 269.0, 464.0])
    name = _ir_item("l2", [146.0, 516.0, 329.0, 542.0])
    photo = LayoutItem(kind="image", bbox=(407.0, 439.0, 492.0, 524.0),
                       payload={"image": {}})

    rows = dl._band_rows([right, plt, name, photo])

    assert list(rows) == [0]
    assert rows[0]["columns"] == ((plt, name), (photo,), (right,))


def test_band_rows_leave_a_band_whose_members_overlap_in_x():
    """Three items on one band where the third runs under the first two
    in x (a page-wide line crossing a pair) is not a row of three, and
    not a row of two either: the flow keeps all three, because a cell
    boundary cannot be drawn through an item."""
    a = _ir_item("a", [40.0, 700.0, 120.0, 710.0])
    b = _ir_item("b", [240.0, 700.0, 320.0, 710.0])
    wide = _ir_item("w", [40.0, 700.0, 400.0, 710.0])
    assert dl._band_rows([a, b, wide]) == {}


def test_three_labels_abreast_render_as_one_row_table_and_reflow(tmp_path):
    """End to end: one borderless 1x3 table, each label in its own cell at
    its own x, the block below it flowing from the row's foot. Catches:
    the pre-fix flow, which paired two and set the third a line under
    them. Cells are real cells: a longer label would wrap inside its
    cell, not overprint its neighbour -- which is why this is a table
    and not a page frame."""
    from docx.oxml.ns import qn

    labels = [("a", (40.0, 700.0, 120.0, 710.0), "Mengetahui"),
              ("b", (240.0, 700.0, 320.0, 710.0), "Menyetujui"),
              ("c", (440.0, 700.0, 520.0, 710.0), "Mahasiswa")]
    below = _fidelity_block("d", (40.0, 760.0, 300.0, 770.0), "Nama Dosen")
    blocks = [_fidelity_block(i, box, text) for i, box, text in labels] + [below]
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 842.0,
                    "blocks": blocks, "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "abreast.docx")))

    assert len(document.tables) == 1
    row = document.tables[0].rows[0]
    assert [cell.text for cell in row.cells] == ["Mengetahui", "Menyetujui", "Mahasiswa"]
    grid = [int(col.get(qn("w:w"))) / 20.0
            for col in document.tables[0]._tbl.tblGrid.findall(qn("w:gridCol"))]
    # Boundaries at the gutter midpoints: (120 + 240) / 2 = 180 and
    # (320 + 440) / 2 = 380, from the page's left margin 40.
    edges = [40.0]
    for width in grid:
        edges.append(edges[-1] + width)
    assert edges[1] == pytest.approx(180.0, abs=0.1)
    assert edges[2] == pytest.approx(380.0, abs=0.1)
    assert document.tables[0]._tbl.tblPr.find(qn("w:tblBorders")) is None
    nama = next(p for p in document.paragraphs if p.text == "Nama Dosen")
    # 760 - 710 less the paragraph's own lead, as any flowing block.
    assert 44.0 <= nama.paragraph_format.space_before.pt <= 50.0


def test_the_pair_path_still_takes_a_pair(tmp_path):
    """Two items abreast are `_paragraph_rows`' (unchanged): one 1x2 row."""
    a = _fidelity_block("a", (287.2, 416.6, 393.1, 425.6), "NIP. 1970")
    b = _fidelity_block("b", (457.3, 416.6, 563.2, 425.6), "NIP. 1971")
    lines = [_fidelity_line(x["id"], x["bbox"], x["text"]) for x in (a, b)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [a, b], "lines": lines}])
    document = Document(str(dl.to_docx_layout(pack, tmp_path / "pair.docx")))
    assert len(document.tables) == 1 and len(document.tables[0].columns) == 2


def test_a_signature_stack_beside_a_legend_table_keeps_its_rows(tmp_path):
    """`tes12` page 2 end to end. The legend and the stack share one
    outer 1x2 frame -- the table in the left cell, the stack in the right
    -- and inside the stack 'Direktur' shares a nested 1x2 row with
    'Bandung, / Ketua Jurusan Keperawatan', the names stand alone, and
    the two NIP lines share another. 'Direktur' starts 11.3pt under the
    band's top, which is its `space_before` in its cell."""
    from docx.oxml.ns import qn

    legend_bbox = [28.35, 300.53, 238.11, 430.36]
    legend = _fidelity_block("t1", legend_bbox, "[table p0001_t01]",
                             role="table", table_id="p0001_t01")
    table = {"id": "p0001_t01", "page": 1, "strategy": "lattice",
             "confidence": 0.9, "bbox": legend_bbox,
             "rows": [["Nilai", "Bobot"], ["A", "4.00"]],
             "cells": [[_cell(28.35, 300.53, 133.23, 365.0),
                        _cell(133.23, 300.53, 238.11, 365.0)],
                       [_cell(28.35, 365.0, 133.23, 430.36),
                        _cell(133.23, 365.0, 238.11, 430.36)]]}
    stack = [
        ("b09", [455.7, 303.2, 564.8, 323.5], "Bandung,\nKetua Jurusan"),
        ("b10", [324.1, 314.5, 356.2, 323.5], "Direktur"),
        ("b11", [272.6, 405.2, 562.5, 414.2], "Dr. Pramita Dr. Ali"),
        ("b12", [287.2, 416.6, 393.1, 425.6], "NIP. 1970"),
        ("b13", [457.3, 416.6, 563.2, 425.6], "NIP. 1971"),
    ]
    blocks = [legend]
    lines = []
    for block_id, bbox, text in stack:
        blocks.append(_fidelity_block(block_id, bbox, text))
        rows = text.split("\n")
        pitch = (bbox[3] - bbox[1]) / len(rows)
        for index, row in enumerate(rows):
            lines.append(_fidelity_line(
                block_id, [bbox[0], bbox[1] + index * pitch, bbox[2],
                           bbox[1] + (index + 1) * pitch], row))
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 595.28, "height": 935.43,
          "blocks": blocks, "lines": lines}],
        [table])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "stack.docx")))

    assert len(document.tables) == 1, "one outer frame, everything nested"
    frame = document.tables[0]
    assert len(frame.rows) == 1 and len(frame.columns) == 2
    legend_cell, stack_cell = frame.rows[0].cells
    assert len(legend_cell.tables) == 1
    # The frame's left cell starts at the page margin (x 28.35 is also
    # the page's leftmost ink here, so the indent is the cell's own 0);
    # pinned so a later origin cannot silently shift the legend.
    indent = legend_cell.tables[0]._tbl.tblPr.find(qn("w:tblInd"))
    assert indent is not None and int(indent.get(qn("w:w"))) == 0
    assert [[cell.text for cell in row.cells]
            for row in legend_cell.tables[0].rows] == [["Nilai", "Bobot"],
                                                       ["A", "4.00"]]
    nested = stack_cell.tables
    assert len(nested) == 2
    assert [cell.text for cell in nested[0].rows[0].cells] == [
        "Direktur", "Bandung,\nKetua Jurusan"]
    assert [cell.text for cell in nested[1].rows[0].cells] == [
        "NIP. 1970", "NIP. 1971"]
    texts = [p.text for p in stack_cell.paragraphs if p.text]
    assert texts == ["Dr. Pramita Dr. Ali"]
    # 11.3pt less the exact line's own lead, which `_emit_paragraph` gives
    # back the same way for every paragraph; the point is the drop is
    # carried in the cell, not lost to a flow that put it under 'Bandung'.
    direktur = nested[0].rows[0].cells[0].paragraphs[0]
    assert direktur.paragraph_format.space_before.pt == pytest.approx(
        314.5 - 303.2, abs=1.5)
    # Nothing in the body flow but the frame and its separator(s).
    body_text = "".join(p.text for p in document.paragraphs)
    assert body_text == ""
    frame_el = frame._tbl
    assert frame_el.tblPr.find(qn("w:tblBorders")) is None


def test_a_rule_across_both_columns_splits_the_section_and_is_kept():
    """`tes12` page 2's course table: a two-column section -- 'Kode MK /
    Nama Mata Kuliah' over three course rows on the left, 'SKS ... Huruf /
    T P' over their numbers on the right -- with three rules the width of
    the page: 147.22 above the header (11.2pt up), 184.07 between header
    and rows, 218.33 under the rows (0.97pt down). Each rule crosses BOTH
    Word columns, and a paragraph border in one column cannot: the header
    rule went to `p0002_b03` as an underline and drew under the right
    column only, the row rule to `p0002_b05` and drew under the left one
    only -- and made that block a paragraph, since an underlined block
    cannot be a grid.

    `band_rules` reads them as the BAND's rules: the one inside splits
    the section at its y (header band, body band), the ones outside
    within `UNDERLINE_MAX_GAP` of an edge attach to that edge, and all
    three come back to be drawn full-width between the sections. A rule
    a line of text crosses, or one that would leave a column empty on
    one side, splits nothing."""
    header_left = _ir_item("b04", [58.6, 161.2, 266.2, 170.2])
    header_right = _ir_item("b03", [349.8, 158.4, 535.6, 181.5])
    body_left = _ir_item("b05", [59.5, 186.5, 323.8, 217.4])
    body_right = _ir_item("b06", [354.9, 186.5, 531.2, 217.4])
    section = _ir_section([header_left, body_left], [header_right, body_right])
    rules = [
        {"bbox": [42.52, 147.22, 555.59, 147.22], "width": 0.0, "dir": "h"},
        {"bbox": [42.52, 184.07, 555.59, 184.07], "width": 1.13, "dir": "h"},
        {"bbox": [42.52, 218.33, 555.59, 218.33], "width": 1.13, "dir": "h"},
        # A rule through the body's text: not a band rule.
        {"bbox": [42.52, 200.0, 555.59, 200.0], "width": 0.5, "dir": "h"},
        # One column wide only: a block's own underline, not the band's.
        {"bbox": [58.6, 171.0, 266.2, 171.0], "width": 0.5, "dir": "h"},
    ]

    sections, before, used = dl.band_rules((section,), rules)

    assert len(sections) == 2
    assert [[item.payload["block"]["id"] for item in column.items]
            for column in sections[0].columns] == [["b04"], ["b03"]]
    assert [[item.payload["block"]["id"] for item in column.items]
            for column in sections[1].columns] == [["b05"], ["b06"]]
    assert sections[0].bbox == (58.6, 158.4, 535.6, 181.5)
    assert sections[1].bbox == (59.5, 186.5, 531.2, 217.4)
    assert {index: [rule["bbox"][1] for rule in rules]
            for index, rules in before.items()} == {
        0: [147.22], 1: [184.07], 2: [218.33]}
    assert [rule["bbox"][1] for rule in used] == [147.22, 184.07, 218.33]


def test_a_band_rule_closer_to_a_neighbour_stays_that_neighbours(tmp_path):
    """The 12pt reach is not a claim on every rule near a two-column
    section: a rule 3pt under a one-column paragraph and 9pt above the
    band is that paragraph's underline, and stays out of `band_rules`."""
    above = _ir_item("b01", [58.6, 120.0, 535.6, 140.0])
    header_left = _ir_item("b04", [58.6, 152.0, 266.2, 161.0])
    header_right = _ir_item("b03", [349.8, 152.0, 535.6, 161.0])
    body_left = _ir_item("b05", [59.5, 186.5, 323.8, 217.4])
    body_right = _ir_item("b06", [354.9, 186.5, 531.2, 217.4])
    sections = (_ir_section([above]),
                _ir_section([header_left, body_left],
                            [header_right, body_right]))
    rule = {"bbox": [42.52, 143.0, 555.59, 143.0], "width": 0.5, "dir": "h"}

    new_sections, before, used = dl.band_rules(sections, [rule])

    assert new_sections == sections
    assert before == {} and used == []


def test_band_rules_are_drawn_full_width_between_the_sections(tmp_path):
    """`tes12` page 2's course table end to end. The header band is a
    short two-column band and goes in its 1x2 frame; the body stays in
    native columns and, no longer underlined, becomes the grid it is;
    and the three rules are three full-width paragraphs whose bottom
    border spans the rule's own extent, each at the rule's own y --
    `space_before` from where the flow stood to a 1pt line whose foot
    is the rule."""
    from docx.oxml.ns import qn

    header_left = _fidelity_block("b04", (58.6, 161.2, 266.2, 170.2),
                                  "Kode MK Nama Mata Kuliah")
    header_right = _fidelity_block("b03", (349.8, 158.4, 535.6, 170.2),
                                   "SKS Nilai Huruf")
    body_left = _fidelity_block(
        "b05", (59.5, 186.5, 323.8, 217.4),
        "WAT105 KEWIRAUSAHAAN\nWAT322 Keperawatan\nWAT415 Karya")
    body_right = _fidelity_block("b06", (354.9, 186.5, 531.2, 217.4),
                                 "2 3.25 B+\n3 3.51 A-\n3 3.75 A")
    blocks = [header_right, header_left, body_left, body_right]
    lines = []
    for block in (header_left, header_right):
        lines.append(_fidelity_line(block["id"], block["bbox"], block["text"]))
    for block, xs in ((body_left, [[59.53, 90.26], [121.89, 189.11]]),
                      (body_right, [[354.9, 360.0], [400.0, 420.0],
                                    [500.0, 510.0]])):
        rows = block["text"].split("\n")
        for index, row in enumerate(rows):
            top = 186.5 + index * 10.3
            lines.append({"block": block["id"],
                          "bbox": [block["bbox"][0], top, block["bbox"][2],
                                   top + 8.0],
                          "runs": [{"text": row, "words": xs,
                                    "font": {"name": "NotoSans",
                                             "size": 8.0}}]})
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 595.28, "height": 935.43,
          "blocks": blocks, "lines": lines}],
    )
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [42.52, 147.22, 555.59, 147.22], "width": 0.0, "dir": "h"},
        {"bbox": [42.52, 184.07, 555.59, 184.07], "width": 1.13, "dir": "h"},
        {"bbox": [42.52, 218.33, 555.59, 218.33], "width": 1.13, "dir": "h"},
    ], "boxes": []})

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "band.docx")))

    body = document.element.body
    bordered = [p for p in body.iter(qn("w:p"))
                if p.find(qn("w:pPr")) is not None
                and p.find(qn("w:pPr")).find(qn("w:pBdr")) is not None]
    assert len(bordered) == 3, "one full-width paragraph per band rule"
    for paragraph in bordered:
        p_pr = paragraph.find(qn("w:pPr"))
        bottom = p_pr.find(qn("w:pBdr")).find(qn("w:bottom"))
        assert bottom is not None and bottom.get(qn("w:val")) == "single"
        ind = p_pr.find(qn("w:ind"))
        # Spans 42.52..555.59 on a page whose margins are the ink's own
        # 42.52 and 555.59 here: no indent either side.
        assert ind is None or (int(ind.get(qn("w:left")) or 0) == 0
                               and int(ind.get(qn("w:right")) or 0) == 0)
    sizes = [int(p.find(qn("w:pPr")).find(qn("w:pBdr")).find(qn("w:bottom"))
                 .get(qn("w:sz"))) for p in bordered]
    assert sizes == [2, 9, 9]
    # The header band is a 1x2 frame; the body's two grids are tables of
    # their own, so the document holds three tables.
    assert len(document.tables) == 3
    frame = document.tables[0]
    assert [cell.text for cell in frame.rows[0].cells] == [
        "Kode MK Nama Mata Kuliah", "SKS Nilai Huruf"]
    grid = document.tables[1]
    assert len(grid.rows) == 3 and len(grid.columns) == 2
    assert grid.cell(0, 0).text == "WAT105"
    # No block carries an underline any more: every pBdr is a band rule.
    assert all(p.find(qn("w:pPr")).find(qn("w:spacing")) is not None
               for p in bordered)


def test_two_names_on_one_line_are_split_into_two_blocks():
    """`tes12` page 2's names: ingest read 'Dr. Pramita Iriana S.Kp.,
    M.Biomed' and 'Dr. Ali Hamzah S.Kp., MNS' -- one baseline, 50.2pt
    apart where the line's own word gaps are 2.5 -- as ONE line of one
    block, and the paragraph that rebuilt it put the second name where
    twenty spaces of the reader's face landed, and could give neither
    name the underline the source rules under each (two rules at y
    412.5, each 46% of the joined block's width: neither spans it).

    `split_wide_gap_blocks` cuts such a block at its gap into `__partN`
    blocks with their own lines, so they reach the IR as two items
    printed abreast (`_paragraph_rows`) and `classify_decorations` as
    two blocks each rule spans. The gate is deliberately narrow -- one
    line, no colon, a gap of at least `WIDE_GAP_SPLIT_EM` of the font
    size, and at least `WIDE_GAP_SPLIT_WORDS` words on each side --
    because a `label : value` line with a wide gap is a key/value
    row (`tes7`), and 'Born on   June 03, 1999' (`tes9`) is a phrase
    and its value, not two blocks."""
    line = {"block": "b11", "bbox": [272.62, 405.23, 562.55, 414.23],
            "runs": [{"text": "Dr. Pramita Iriana S.Kp., M.Biomed Dr. Ali "
                              "Hamzah S.Kp., MNS",
                      "words": [[272.62, 284.01], [286.48, 316.79],
                                [319.25, 341.21], [343.68, 364.83],
                                [367.3, 407.7], [457.92, 469.32],
                                [471.78, 481.94], [484.41, 516.87],
                                [519.34, 540.49], [542.96, 562.55]],
                      "font": {"name": "SegoeUI", "family": "Segoe UI",
                               "size": 9.0}}]}
    block = {"id": "b11", "role": "body", "bbox": line["bbox"],
             "text": line["runs"][0]["text"], "font": {"size": 9.0}}
    born = {"block": "b8", "bbox": [10.0, 10.0, 120.0, 19.0],
            "runs": [{"text": "Born on June 03, 1999",
                      "words": [[10.0, 25.0], [27.0, 35.0], [92.0, 105.0],
                                [107.0, 114.0], [116.0, 120.0]],
                      "font": {"size": 8.0}}]}
    born_block = {"id": "b8", "role": "body", "bbox": born["bbox"],
                  "text": born["runs"][0]["text"], "font": {"size": 8.0}}
    kv = {"block": "b18", "bbox": [10.0, 30.0, 200.0, 40.0],
          "runs": [{"text": "Nomor Induk Mahasiswa yang : ${nim} dan lagi",
                    "words": [[10.0, 30.0], [32.0, 50.0], [52.0, 80.0],
                              [82.0, 95.0], [97.0, 100.0], [140.0, 160.0],
                              [162.0, 175.0], [177.0, 200.0]],
                    "font": {"size": 10.0}}]}
    kv_block = {"id": "b18", "role": "body", "bbox": kv["bbox"],
                "text": kv["runs"][0]["text"], "font": {"size": 10.0}}

    blocks, lines = dl.split_wide_gap_blocks(
        [born_block, kv_block, block], [born, kv, line])

    assert [b["id"] for b in blocks] == ["b8", "b18", "b11__part1",
                                         "b11__part2"]
    left, right = blocks[2], blocks[3]
    assert left["bbox"] == [272.62, 405.23, 407.7, 414.23]
    assert right["bbox"] == [457.92, 405.23, 562.55, 414.23]
    assert left["text"] == "Dr. Pramita Iriana S.Kp., M.Biomed"
    assert right["text"] == "Dr. Ali Hamzah S.Kp., MNS"
    assert [l["block"] for l in lines] == ["b8", "b18", "b11__part1",
                                           "b11__part2"]
    assert lines[3]["runs"][0]["text"] == "Dr. Ali Hamzah S.Kp., MNS"
    assert lines[3]["runs"][0]["words"][0] == [457.92, 469.32]
    assert lines[3]["bbox"] == [457.92, 405.23, 562.55, 414.23]
    # The originals are untouched.
    assert line["runs"][0]["text"].startswith("Dr. Pramita")
    assert block["id"] == "b11"


def test_a_line_beside_a_blocks_lines_is_cut_out_as_its_own_block():
    """`tes6` page 1's footer note as ingested: one block of three lines,
    '*) NH : Nilai Huruf' (x 25.5-98.6, y 797.3-806.3), 'Halaman/ Page :
    1/2' (x 496.1-568.0, y 800.7-809.7) and 'NA : Nilai Angka' (x
    36.9-101.1, y 808.6-817.6). The page number is BESIDE the two note
    lines -- it shares a band with each and clears both in x -- yet as
    the block's middle line it made the paragraph three lines tall
    where the source has two rows, and the third line spilled the page.
    A line that stands beside its neighbours rather than under them is
    a block of its own (`__beside1`); the note keeps its two lines and
    its box shrinks to them. Lines that stack stay: a block whose lines
    are half beside each other is `columnar_groups`' shape, not this."""
    def line(block, bbox, text):
        return {"block": block, "bbox": list(bbox),
                "runs": [{"text": text, "words": [[bbox[0], bbox[2]]],
                          "font": {"name": "Times-Roman", "size": 9.0}}]}

    nh = line("b04", (25.5, 797.3, 98.6, 806.3), "*) NH : Nilai Huruf")
    hal = line("b04", (496.1, 800.7, 568.0, 809.7), "Halaman/ Page : 1/2")
    na = line("b04", (36.9, 808.6, 101.1, 817.6), "NA : Nilai Angka")
    block = {"id": "b04", "role": "body", "bbox": [25.5, 797.3, 568.0, 817.6],
             "text": "*) NH : Nilai Huruf\nHalaman/ Page : 1/2\nNA : Nilai Angka",
             "font": {"size": 9.0}}
    other = {"id": "b01", "role": "body", "bbox": [25.0, 100.0, 300.0, 109.0],
             "text": "Nama", "font": {"size": 9.0}}
    other_line = line("b01", (25.0, 100.0, 300.0, 109.0), "Nama")

    blocks, lines = dl.split_beside_lines([other, block], [other_line, nh, hal, na])

    assert [b["id"] for b in blocks] == ["b01", "b04", "b04__beside1"]
    note, page_no = blocks[1], blocks[2]
    assert note["bbox"] == [25.5, 797.3, 101.1, 817.6]
    assert note["text"] == "*) NH : Nilai Huruf\nNA : Nilai Angka"
    assert page_no["bbox"] == [496.1, 800.7, 568.0, 809.7]
    assert page_no["text"] == "Halaman/ Page : 1/2"
    # The kept block's lines stay consecutive (the IR cuts a block whose
    # lines are not), the beside line after them.
    assert [l["block"] for l in lines] == ["b01", "b04", "b04", "b04__beside1"]
    # The originals are untouched.
    assert block["id"] == "b04" and hal["block"] == "b04"

    # A block of stacked lines is left alone, and so is one whose lines
    # are half beside each other (a two-column key/value block).
    stacked = [line("s", (10, 0, 100, 9), "a"), line("s", (10, 10, 100, 19), "b")]
    sb = {"id": "s", "role": "body", "bbox": [10, 0, 100, 19], "text": "a\nb"}
    assert dl.split_beside_lines([sb], stacked) == ([sb], stacked)
    grid = [line("g", (10, 0, 100, 9), "Nama : A"), line("g", (200, 0, 300, 9), "NIM : 1"),
            line("g", (10, 10, 100, 19), "Kelas : B"), line("g", (200, 10, 300, 19), "Prodi : C")]
    gb = {"id": "g", "role": "body", "bbox": [10, 0, 300, 19], "text": "x"}
    assert dl.split_beside_lines([gb], grid) == ([gb], grid)


def test_split_names_are_paired_abreast_and_each_underlined(tmp_path):
    """The same line end to end, with the source's two rules: two
    paragraphs in one 1x2 row, each carrying its rule as an underline."""
    from docx.oxml.ns import qn

    text = "Dr. Pramita Iriana S.Kp., M.Biomed Dr. Ali Hamzah S.Kp., MNS"
    line = {"block": "b11", "bbox": [272.62, 405.23, 562.55, 414.23],
            "runs": [{"text": text,
                      "words": [[272.62, 284.01], [286.48, 316.79],
                                [319.25, 341.21], [343.68, 364.83],
                                [367.3, 407.7], [457.92, 469.32],
                                [471.78, 481.94], [484.41, 516.87],
                                [519.34, 540.49], [542.96, 562.55]],
                      "font": {"name": "Segoe UI", "size": 9.0}}]}
    block = _fidelity_block("b11", line["bbox"], text)
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 595.28, "height": 935.43,
          "blocks": [block], "lines": [line]}],
    )
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [272.62, 412.5, 407.7, 413.02], "width": 0.0, "dir": "h"},
        {"bbox": [457.92, 412.5, 562.55, 413.02], "width": 0.0, "dir": "h"},
    ], "boxes": []})

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "names.docx")))

    assert len(document.tables) == 1
    cells = document.tables[0].rows[0].cells
    assert [cell.text for cell in cells] == [
        "Dr. Pramita Iriana S.Kp., M.Biomed", "Dr. Ali Hamzah S.Kp., MNS"]
    for cell in cells:
        # Each rule is exactly its name's width: a run underline, which
        # follows the text -- see `_rule_is_the_texts_own`.
        assert all(run.font.underline for run in cell.paragraphs[0].runs), \
            cell.text


def test_a_rule_the_width_of_a_lines_own_ink_is_a_run_underline(tmp_path):
    """`tes12` page 2's names again. A `w:pBdr` bottom border spans the
    paragraph's BOX, so `_apply_decorations` indents the box to the
    rule's extent -- and a rule that is exactly the text's own width
    makes a box exactly as wide as its widest line, which any wider face
    wraps: 'Dr. Pramita Iriana S.Kp., M.Biomed' broke at 'M.Biomed' in
    Noto Sans. A rule that starts and ends where a one-line block's ink
    does, within `ALIGN_TOL` at both ends, is the text's own underline,
    and `w:u` follows the text at whatever width the reader sets it. No
    border, no indent: the paragraph keeps the box its alignment gave it.

    A rule wider than the ink -- the masthead rule of `tes2`, 221pt under
    a 224pt heading's column -- is still a border."""
    from docx.oxml.ns import qn

    text = "Dr. Pramita Iriana S.Kp., M.Biomed"
    line = {"block": "b1", "bbox": [272.62, 405.23, 407.7, 414.23],
            "runs": [{"text": text,
                      "words": [[272.62, 284.01], [286.48, 316.79],
                                [319.25, 341.21], [343.68, 364.83],
                                [367.3, 407.7]],
                      "font": {"name": "Segoe UI", "size": 9.0}}]}
    block = _fidelity_block("b1", line["bbox"], text)
    wide = _fidelity_block("b2", (100.0, 500.0, 300.0, 512.0), "Masthead")
    wide_line = _fidelity_line("b2", wide["bbox"], "Masthead")
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 595.28, "height": 935.43,
          "blocks": [block, wide], "lines": [line, wide_line]}],
    )
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [272.62, 412.5, 407.7, 413.02], "width": 0.0, "dir": "h"},
        {"bbox": [60.0, 514.0, 340.0, 514.0], "width": 0.75, "dir": "h"},
    ], "boxes": []})

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "u.docx")))

    name = next(p for p in document.paragraphs if p.text == text)
    assert name._p.pPr.find(qn("w:pBdr")) is None
    assert all(run.font.underline for run in name.runs)
    # No indent to the rule: the box is the alignment's own -- here run
    # into the margin, since this line's ink sets the page's right edge
    # (`page_edge_right_indent`).
    right = name.paragraph_format.right_indent
    assert right is None or right.pt < 0
    masthead = next(p for p in document.paragraphs if p.text == "Masthead")
    assert masthead._p.pPr.find(qn("w:pBdr")) is not None
    assert not any(run.font.underline for run in masthead.runs)


def test_a_paragraph_row_at_the_page_edge_takes_the_margin_as_room(tmp_path):
    """`tes12` page 2's 'Direktur' | 'Bandung, / Ketua Jurusan
    Keperawatan' row. The right partner is centred in its cell, and its
    box is trimmed symmetrically about its axis (`_centre_indents`) --
    so the room the box has is twice the SHORTER distance from the axis
    to a cell edge. With the boundary at the partner's own x0 and the
    cell ending at the page margin, which the source's ink defines, both
    distances are half the ink and the box IS the ink: 'Ketua Jurusan
    Keperawatan' wrapped in every face but the source's.

    Two things `_emit_paragraph_row` does that a nested-table frame
    cannot: the boundary goes at the gutter's midpoint (the row holds
    paragraphs, which carry their own indent -- the rule
    `_emit_image_row` gives), and when a partner's ink reaches the
    column's right edge the frame runs on into the page's right margin
    -- the same `overhang` a key/value table takes for a value column
    that ends at the edge. Nothing stands in the margin; the axis stays
    where the source put it; the wider box costs nothing that fits."""
    from docx.oxml.ns import qn

    direktur = _fidelity_block("b10", (324.1, 314.5, 356.2, 323.5),
                               "Direktur")
    bandung = _fidelity_block("b09", (455.7, 303.2, 564.8, 323.5),
                              "Bandung,\nKetua Jurusan Keperawatan")
    lines = [_fidelity_line("b10", direktur["bbox"], "Direktur"),
             _fidelity_line("b09", [490.2, 303.2, 530.3, 313.2], "Bandung,"),
             _fidelity_line("b09", [455.7, 314.5, 564.8, 323.5],
                            "Ketua Jurusan Keperawatan")]
    legend = _fidelity_block("t1", [28.35, 300.53, 238.11, 430.36],
                             "[table p0001_t01]", role="table",
                             table_id="p0001_t01")
    table = {"id": "p0001_t01", "page": 1, "strategy": "lattice",
             "confidence": 0.9, "bbox": legend["bbox"],
             "rows": [["Nilai", "Bobot"], ["A", "4.00"]],
             "cells": [[_cell(28.35, 300.53, 133.23, 365.0),
                        _cell(133.23, 300.53, 238.11, 365.0)],
                       [_cell(28.35, 365.0, 133.23, 430.36),
                        _cell(133.23, 365.0, 238.11, 430.36)]]}
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 595.28, "height": 935.43,
          "blocks": [legend, bandung, direktur], "lines": lines}],
        [table])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "row.docx")))

    outer = document.tables[0]
    stack = outer.rows[0].cells[1]
    row = stack.tables[0]
    grid = [int(col.get(qn("w:w"))) / 20.0
            for col in row._tbl.tblGrid.findall(qn("w:gridCol"))]
    # The stack cell starts at the legend's edge, 238.11. The boundary
    # is the gutter's midpoint, (356.2 + 455.7) / 2 = 405.95; the right
    # cell runs to the page's edge, 595.28, not the margin at 564.8.
    assert 238.11 + grid[0] == pytest.approx(405.95, abs=0.1)
    assert 238.11 + sum(grid) == pytest.approx(595.28, abs=0.1)
    right = row.rows[0].cells[1].paragraphs[0]
    fmt = right.paragraph_format
    # Centred on the source axis 510.25 inside 405.95..595.28: the
    # nearer edge is 85.03 off, so the box is 425.22..595.28 -- a left
    # indent of 19.27 and no right indent -- 170pt for 109pt of ink.
    assert right.alignment is not None
    assert fmt.left_indent.pt == pytest.approx(19.27, abs=0.1)
    assert fmt.right_indent is None


def test_a_left_paragraph_ending_at_the_page_edge_may_run_into_the_margin(
        tmp_path):
    """`tes12`'s 'Hal 1 dari 2': a left-aligned line at x 504.5-549.9 on
    a page whose right margin IS that 549.9, since the margin is the
    ink's own extent. A left-aligned paragraph takes no right indent
    (`paragraph_indents`), so its box ran to the margin -- exactly its
    own width -- and wrapped '2' onto a second line in every face but
    the source's, and once pushed the footer onto a page of its own.

    The right edge carries no layout information for a left-aligned
    paragraph, and past the column's edge lies the page's right margin,
    where nothing stands: the paragraph gets it as a NEGATIVE right
    indent, the `overhang` a key/value table's value column already
    takes. Only when the ink reaches the edge, only in the page's own
    flow (a cell's text must stay in its cell), and never in a native
    left column, whose "overhang" is the half gutter its Word column
    already holds.

    The line is the page's FOOTER since furniture left the flow
    (`edge_zone_blocks`), and the footer paragraph takes the same
    room by the same rule (`_furniture_paragraph`)."""
    footer = _fidelity_block("b10", (504.5, 895.6, 549.9, 904.6),
                             "Hal 1 dari 2")
    body = _fidelity_block("b01", (39.7, 100.0, 300.0, 109.0),
                           "Nama : Dinda")
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"])
             for b in (body, footer)]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 595.28, "height": 935.43,
          "blocks": [body, footer], "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "hal.docx")))

    hal = next(p for p in document.sections[0].footer.paragraphs
               if _furniture_text(p) == "Hal 1 dari 2")
    fmt = hal.paragraph_format
    assert fmt.left_indent.pt == pytest.approx(504.5 - 39.7, abs=0.05)
    # The page's right margin is 595.28 - 549.9 = 45.38, and the box
    # runs that far past the column.
    assert fmt.right_indent.pt == pytest.approx(-(595.28 - 549.9), abs=0.05)
    body_p = next(p for p in document.paragraphs if p.text == "Nama : Dinda")
    assert body_p.paragraph_format.right_indent is None


def test_a_left_paragraph_at_the_right_native_columns_edge_takes_the_margin(
        tmp_path):
    """`holdout12` page 1's signature section, native two columns:
    'Dekan, / Dean, / Charles Gonzalez NIDN.' at the left and 'Rektor, /
    Rector, / Dr Karla Bennett, S.T, M.Si, M.M NIDN. 0410087407' at the
    right, the name's ink ending at x 771.5 -- the page's ink edge, and
    so the right column's edge. Set in the source's own face the name is
    the column's exact width, and LibreOffice broke 'M.M' onto a line
    of its own; the NIDN went a line low and the page spilled.

    Past the LAST native column's edge lies the page's right margin,
    exactly as past the page's own flow, so the paragraph takes it as a
    negative right indent (`page_edge_right_indent`). The left column
    keeps its box: past its edge is the gutter, and its slack is already
    in its Word column."""
    left = [("l1", (148.0, 448.0, 185.0, 459.0), "Dekan,"),
            ("l2", (148.0, 460.0, 175.0, 471.0), "Dean,"),
            ("l3", (148.0, 528.0, 249.0, 550.0), "Charles Gonzalez\nNIDN.")]
    right = [("r1", (580.0, 448.0, 618.0, 459.0), "Rektor,"),
             ("r2", (580.0, 460.0, 612.0, 469.0), "Rector,"),
             ("r3", (580.0, 526.0, 771.5, 549.0),
              "Dr Karla Bennett, S.T, M.Si, M.M\nNIDN. 0410087407")]
    blocks = [_fidelity_block(i, box, text) for i, box, text in left + right]
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"])
             for b in blocks if "\n" not in b["text"]]
    # The two-line names: the name line to the block's edge, the NIDN
    # line shorter, so the block reads as left-aligned, not centred.
    lines += [_fidelity_line("l3", (148.0, 528.0, 249.0, 539.0), "Charles Gonzalez"),
              _fidelity_line("l3", (148.0, 539.0, 180.0, 550.0), "NIDN."),
              _fidelity_line("r3", (580.0, 526.0, 771.5, 537.5),
                             "Dr Karla Bennett, S.T, M.Si, M.M"),
              _fidelity_line("r3", (580.0, 537.5, 680.0, 549.0), "NIDN. 0410087407")]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 841.89, "height": 595.28,
                    "blocks": blocks, "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "cols.docx")))

    cols = [s for s in document.sections
            if s._sectPr.xpath("./w:cols/@w:num") == ["2"]]
    assert cols, "the signature block must be a native two-column section"
    karla = next(p for p in document.paragraphs if p.text.startswith("Dr Karla"))
    assert karla.paragraph_format.right_indent is not None
    assert karla.paragraph_format.right_indent.pt == pytest.approx(
        -(841.89 - 771.5), abs=0.05)
    charles = next(p for p in document.paragraphs if p.text.startswith("Charles"))
    assert charles.paragraph_format.right_indent is None


def test_background_images_are_the_ones_the_text_is_printed_over():
    """`holdout24` page 1: a 960x540 watermark at x -175..785, y 127-667
    on a 595x936 page, with the biodata table and the marks table
    printed OVER it. Set inline it stood 540pt tall in the flow and
    pushed everything under it onto a second page. An image the page
    printed text over -- a block lies wholly inside it -- or that runs
    past the page's edge is a background, not a figure in the flow. A
    logo beside a masthead, and a photo beside a signature, are not."""
    watermark = {"name": "w.png", "bbox": [-175.4, 126.95, 784.6, 666.95]}
    logo = {"name": "l.png", "bbox": [53.3, 32.4, 137.4, 113.1]}
    photo = {"name": "p.png", "bbox": [407.0, 439.0, 492.0, 524.0]}
    blocks = [{"id": "a", "bbox": [150.0, 40.0, 500.0, 60.0]},
              {"id": "b", "bbox": [60.0, 161.0, 400.0, 190.0]},
              {"id": "c", "bbox": [60.0, 225.0, 540.0, 300.0]}]

    background = dl.background_images([watermark, logo, photo], blocks, 595.0, 936.0)

    assert background == [watermark]
    # Inside the page but printed under a block: still a background.
    letterhead = {"name": "bg.png", "bbox": [0.0, 0.0, 595.0, 936.0]}
    assert dl.background_images([letterhead], blocks, 595.0, 936.0) == [letterhead]
    # A picture nothing is printed over and that the page contains is not.
    assert dl.background_images([logo, photo], blocks, 595.0, 936.0) == []


def test_a_background_image_is_anchored_behind_the_text_and_moves_nothing(
        tmp_path):
    """End to end: the watermark is drawn as an anchored picture behind
    the text at its own page position (`wp:anchor`, `behindDoc`,
    `wrapNone`), never as an inline picture in the flow, and the
    paragraphs printed over it keep the gaps the source gave them."""
    from docx.oxml.ns import qn
    from dockit.docpack import DocPack

    top = _fidelity_block("a", (60.0, 100.0, 300.0, 112.0), "DAFTAR NILAI")
    over = _fidelity_block("b", (60.0, 225.0, 500.0, 237.0), "Berdasarkan indikator")
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in (top, over)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.0, "height": 936.0,
                    "blocks": [top, over], "lines": lines}])
    pack.write_page_images(1, [{"name": "w.png", "src": "image",
                                "bbox": [-175.4, 126.95, 784.6, 666.95]}])
    pack.write_image("w.png", _one_pixel_png())

    document = Document(str(dl.to_docx_layout(
        DocPack.open(tmp_path / "manual-dp"), tmp_path / "wm.docx")))

    body = document.element.body
    assert body.findall(".//" + qn("wp:inline")) == []
    anchors = body.findall(".//" + qn("wp:anchor"))
    assert len(anchors) == 1
    anchor = anchors[0]
    assert anchor.get("behindDoc") == "1"
    assert anchor.find(qn("wp:wrapNone")) is not None
    assert anchor.find(qn("wp:positionV")).get("relativeFrom") == "page"
    assert int(anchor.find(qn("wp:positionV") + "/" + qn("wp:posOffset")).text) == int(126.95 * 12700)
    assert anchor.findall(".//" + qn("pic:pic"))
    berdasarkan = next(p for p in document.paragraphs if p.text == "Berdasarkan indikator")
    # 225 - 112 less the paragraph's own lead: the watermark added nothing.
    assert 100.0 <= berdasarkan.paragraph_format.space_before.pt <= 113.0


def _one_pixel_png() -> bytes:
    import base64
    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
        "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


def test_a_seal_beside_a_title_renders_in_one_two_cell_row(
        letterhead_image_pdf, tmp_path):
    """The `tes8` letterhead end to end: the seal must reach the document
    in the same table row as the name it was printed beside, not as a
    centred paragraph stacked above it."""
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(letterhead_image_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    document = Document(str(out))

    rows = [table.rows[0] for table in document.tables
            if len(table.rows) == 1 and len(table.columns) == 2
            and table.rows[0].cells[0]._tc.findall(".//" + qn("w:drawing"))]
    assert len(rows) == 1
    image_cell, text_cell = rows[0].cells
    assert "UNIVERSITAS PASUNDAN" in text_cell.text
    assert "Jl. Tamansari" in text_cell.text
    assert not image_cell.text.strip()
    # The picture is in the cell and nowhere else: no stray copy left in
    # the body flow, and none of the page's later text dragged into the row.
    assert len(document.element.body.findall(".//" + qn("w:drawing"))) == 1
    assert "KARTU HASIL STUDI" not in text_cell.text


def test_a_seal_s_cell_is_cut_to_the_seal_s_own_column(
        letterhead_image_pdf, tmp_path):
    """The logo cell is the logo's own width, not the width of whatever
    the leftmost text partner starts at.

    The fixture's seal spans x 25-95 and its address block starts at
    x 120, so the boundary used to land at 120 and declare a 70pt picture
    a 95pt column -- a third wider than the thing in it, with the same
    width taken off the text beside it. Real Word showed exactly that:
    a fat empty logo column and an address that wrapped. The boundary
    belongs at the seal's own right edge; the 25pt of blank the page left
    between them is reproduced by the text's own indent inside its cell.
    """
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(letterhead_image_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    document = Document(str(out))

    table = next(t for t in document.tables
                 if len(t.rows) == 1 and len(t.columns) == 2
                 and t.rows[0].cells[0]._tc.findall(".//" + qn("w:drawing")))
    grid = [int(col.get(qn("w:w"))) / 20.0
            for col in table._tbl.tblGrid.findall(qn("w:gridCol"))]
    picture = table.rows[0].cells[0]._tc.findall(
        ".//" + qn("wp:extent"))[0]
    drawn = int(picture.get("cx")) / 12700.0
    indent = table.rows[0].cells[0].paragraphs[-1].paragraph_format.left_indent

    # The cell holds the picture and the drop to its x0, and nothing else:
    # every point of the 25pt gutter went to the text cell.
    assert grid[0] == pytest.approx(drawn + indent.pt, abs=0.1)
    # And the text still starts where the page put it, carried by its own
    # indent measured from the cell rather than by the cell boundary.
    detail = table.rows[0].cells[1].paragraphs[0]
    assert detail.paragraph_format.left_indent.pt > 0


def test_a_frame_s_cells_declare_the_grid_s_own_widths(
        letterhead_image_pdf, tmp_path):
    """Every `tc` in a borderless frame carries the grid column's width.

    `document.add_table` leaves python-docx's default EVEN split on each
    `tc`, which contradicts the measured grid. LibreOffice takes the grid
    and renders correctly either way; Word reconciles the ROW, so a seal
    beside an institution's name came out of real Word as a 50/50 split.
    Same defect, and the same remedy, as the grid converter's own
    `align_cell_widths_to_grid`."""
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(letterhead_image_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    document = Document(str(out))

    table = next(t for t in document.tables
                 if len(t.rows) == 1 and len(t.columns) == 2
                 and t.rows[0].cells[0]._tc.findall(".//" + qn("w:drawing")))
    grid = [int(col.get(qn("w:w")))
            for col in table._tbl.tblGrid.findall(qn("w:gridCol"))]
    declared = [int(tc.tcPr.find(qn("w:tcW")).get(qn("w:w")))
                for tc in table._tbl.tr_lst[0].tc_lst]

    assert declared == grid
    assert grid[0] != grid[1]


def test_a_seal_in_a_row_declares_no_spacing_around_its_picture(
        letterhead_image_pdf, masthead_image_pdf, tmp_path):
    """`wp:inline` gets explicit zero `dist*`, but only where it matters.

    The schema's default is zero and python-docx omits the attributes;
    LibreOffice reads an absent one as 0.3cm (8.5pt) and slid the seal
    that far right of where the page drew it, and past the right edge of
    a cell cut to the seal's own column, which clipped it. A flow image
    is CENTRED, where an equal inset either side cancels, so it is left
    exactly as it was rather than churned."""
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(letterhead_image_pdf, tmp_path / "dp")
    document = Document(str(run(DocPack.open(tmp_path / "dp"), "docx-layout",
                                tmp_path / "o.docx")))
    inline = document.element.body.findall(".//" + qn("wp:inline"))
    assert len(inline) == 1
    assert [inline[0].get(name) for name in
            ("distT", "distB", "distL", "distR")] == ["0"] * 4

    ingest(masthead_image_pdf, tmp_path / "dp2")
    stacked = Document(str(run(DocPack.open(tmp_path / "dp2"), "docx-layout",
                               tmp_path / "o2.docx")))
    flow = stacked.element.body.findall(".//" + qn("wp:inline"))
    assert len(flow) == 1
    assert flow[0].get("distL") is None


def test_a_masthead_stacked_above_its_title_keeps_its_own_paragraph(
        masthead_image_pdf, tmp_path):
    """The negative of the row rule, at the document level. `tes`/`tes3`
    print a logo ABOVE a centred title with clear air between them; that
    has always rendered as its own centred paragraph and must keep doing
    so -- a side-by-side frame here would put the title beside a logo the
    page never stood it beside."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(masthead_image_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    document = Document(str(out))

    # `document.paragraphs` is body-level only: a picture pulled into a
    # cell would not appear here at all.
    holders = [p for p in document.paragraphs
               if p._element.findall(".//" + qn("w:drawing"))]
    assert len(holders) == 1
    assert holders[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert holders[0].paragraph_format.left_indent in (None, 0)


def test_an_image_is_sized_from_its_bbox(annot_image_pdf, tmp_path):
    from docx import Document
    from docx.shared import Pt

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(annot_image_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    record = pack.page_images(1)[0]
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    shapes = Document(str(out)).inline_shapes
    assert len(shapes) == 1
    expected = record["bbox"][2] - record["bbox"][0]
    assert abs(shapes[0].width - Pt(expected)) < Pt(1)


def test_an_image_paragraph_carries_none_of_words_default_spacing(
        annot_image_pdf, tmp_path):
    """An image is sized from its bbox, and its PARAGRAPH has to be too.

    Word's document default is `<w:spacing w:after="200" w:line="276"
    w:lineRule="auto"/>` -- 10pt after every paragraph and a 1.15x line --
    and a paragraph that writes no `pPr` inherits both. `_emit_paragraph`,
    `_emit_table_separator`, `_emit_kv_table` and `_add_section` all keep
    that default out; the picture's own paragraph was the one place left
    taking it, and an inline picture's line is the PICTURE, so the 1.15
    scaled the image's whole height rather than a font's.

    `tes8`'s seal is 69.46pt tall in a row declared at 69.45pt: the row
    grew to hold 1.15 * 69.46 + 10, and the letterhead rule, the title and
    every one of the 13 transcript rows under it moved ~13.5pt down the
    page with it.
    """
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Pt

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(annot_image_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    document = Document(str(out))
    holders = [paragraph for paragraph in document.paragraphs
               if paragraph._element.findall(".//" + qn("w:drawing"))]
    assert holders, "no paragraph holds the picture"
    for paragraph in holders:
        fmt = paragraph.paragraph_format
        assert fmt.space_before == Pt(0), "picture adds space before"
        assert fmt.space_after == Pt(0), "picture adds Word's 10pt after"
        assert fmt.line_spacing == 1.0, (
            f"picture's line is {fmt.line_spacing}, not its own height")


def test_a_heading_rule_becomes_a_paragraph_bottom_border(boxed_heading_pdf,
                                                          tmp_path):
    """Strengthened past mere presence: this project has been burned by
    OOXML child order twice already (Task 6's review), so the one test
    touching `pBdr` must see the underline and the box as the distinct
    shapes they are, not just confirm that some `pBdr` exists somewhere."""
    import re

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(boxed_heading_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()

    borders = re.findall(r"<w:pBdr>(.*?)</w:pBdr>", xml, re.S)
    assert len(borders) == 1, (
        "expected the underline as the only pBdr; the box is a one-cell "
        "table now (see test_a_box_around_one_block_is_drawn_at_the_box_s_"
        f"geometry), got {len(borders)}")

    def side_names(inner: str) -> list[str]:
        return re.findall(r"<w:(top|left|bottom|right)\b", inner)

    assert side_names(borders[0]) == ["bottom"], (
        "the heading's rule must become a pBdr whose ONLY child is "
        f"bottom, got {side_names(borders[0])}")

    # The box around 'Total payable on receipt' is drawn as cell borders
    # on a one-cell table, in CT_TcBorders schema order.
    cell_borders = re.findall(r"<w:tcBorders>(.*?)</w:tcBorders>", xml, re.S)
    assert len(cell_borders) == 1, (
        f"expected the box as one cell's borders, got {len(cell_borders)}")
    assert re.findall(r"<w:(top|start|bottom|end)\b", cell_borders[0]) == [
        "top", "start", "bottom", "end"]


def _cell_widths_disagreeing_with_the_grid(document):
    """`(table index, cell index, tcW pt, grid pt)` for every cell whose
    `w:tcW` is not the grid columns it spans, over every table, nested
    ones included. Word lays a fixed table out by the cells' own widths
    and reconciles them against the grid; LibreOffice takes the grid.
    A stale `tcW` -- python-docx's even split, left standing after the
    grid was rewritten -- renders right in one and wrong in the other."""
    from docx.oxml.ns import qn

    out = []
    for t_index, tbl in enumerate(document.element.body.iter(qn("w:tbl"))):
        grid = [int(g.get(qn("w:w"))) for g in tbl.find(qn("w:tblGrid"))]
        for tr in tbl.findall(qn("w:tr")):
            at = 0
            for c_index, tc in enumerate(tr.findall(qn("w:tc"))):
                tc_pr = tc.find(qn("w:tcPr"))
                span = tc_pr.find(qn("w:gridSpan")) if tc_pr is not None else None
                n = int(span.get(qn("w:val"))) if span is not None else 1
                width = sum(grid[at:at + n]); at += n
                tcw = tc_pr.find(qn("w:tcW")) if tc_pr is not None else None
                if tcw is not None and tcw.get(qn("w:type")) == "dxa":
                    if abs(int(tcw.get(qn("w:w"))) - width) > 2:
                        out.append((t_index, c_index, int(tcw.get(qn("w:w"))) / 20, width / 20))
    return out


def test_a_frame_beside_the_flow_gives_its_cells_the_grid_s_widths(tmp_path):
    """`tes2` page 1 in Word: the biodata and the title stand in the left
    cell of a 1x2 row whose right cell holds the photo frame -- grid
    456.4 / 97.8pt -- but both cells still carried python-docx's even
    split, 277.1pt each. LibreOffice lays a fixed table out by the grid
    and rendered it right; Word lays it out by the cells' own widths,
    so the title wrapped to four lines and the biodata's values were
    cut at the cell's edge. Every cell's `tcW` is the grid's, in every
    frame this file opens (`align_cell_widths_to_grid`)."""
    from dockit.docpack import DocPack

    title = _fidelity_block("t", (172.0, 60.0, 420.0, 80.0), "TRANSKRIP AKADEMIK",
                            role="heading")
    kv = _fidelity_block("k", (40.0, 100.0, 330.0, 136.0),
                         "Nama : Joel Denesik\nNIM : 1754201043\nFakultas : Pertanian")
    lines = [_fidelity_line("t", title["bbox"], title["text"])]
    for i, text in enumerate(kv["text"].split("\n")):
        lines.append(_fidelity_line("k", (40.0, 100.0 + 12.0 * i, 330.0, 112.0 + 12.0 * i), text))
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 841.89,
                    "blocks": [title, kv], "lines": lines}])
    pack.write_page_graphics(1, {
        "rules": [],
        "boxes": [{"bbox": [456.0, 70.0, 541.0, 183.0], "width": 0.6,
                   "stroke": True, "fill": None}]})

    document = Document(str(dl.to_docx_layout(
        DocPack.open(tmp_path / "manual-dp"), tmp_path / "beside.docx")))

    assert len(document.tables) >= 1
    assert _cell_widths_disagreeing_with_the_grid(document) == []


def test_a_box_around_one_block_is_drawn_at_the_box_s_geometry(
        boxed_pair_pdf, tmp_path):
    """`tes5` page 2 has three stroked boxes that each enclose exactly one
    block: two headings side by side (boxes x 25.5-294.8 and
    297.6-578.3, 14.2pt tall) and a 73.7 x 96.4pt portrait frame around
    'Foto / 3x4'. Drawn as `w:pBdr`, a box spans whatever column its
    paragraph is in: the two headings rendered as one wide frame with a
    stray divider, and the photo frame as a column-wide strip two lines
    tall (measured on the rendered PDF: 556pt wide, 19.6pt tall).

    Each is now a one-cell table at the box's own geometry -- the box's
    width, indented to the box's x0, at least the box's height, the text
    vertically centred, the stroke on the cell borders. The two headings
    are a short two-column band, so each frame sits in its own cell of
    the 1x2 parent, whose boundary must move out to the second BOX's
    left edge (297.6) rather than the second heading's text (405.4), or
    the right-hand frame would be clamped to the cell.

    Catches: the pre-fix state -- no one-cell tables at all, three
    `w:pBdr` elements instead; a boundary at the text's x0 (the right
    frame comes out 172.9pt wide instead of 280.7); a row height taken
    from the text rather than the box."""
    from docx import Document
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_ROW_HEIGHT_RULE
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(boxed_pair_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    document = Document(str(out))
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "<w:pBdr>" not in xml, "a single-block box must not be a pBdr"

    def grid(table):
        return [round(col.w.pt, 1) for col in table._tbl.tblGrid.gridCol_lst]

    def indent(table):
        element = table._tbl.tblPr.find(qn("w:tblInd"))
        return int(element.get(qn("w:w"))) / 20.0

    def frames(tables):
        for table in tables:
            cell = table.rows[0].cells[0]
            if (len(table.rows) == 1 and len(table.columns) == 1
                    and cell._tc.tcPr is not None
                    and cell._tc.tcPr.find(qn("w:tcBorders")) is not None):
                yield table
            for row in table.rows:
                for cell in row.cells:
                    yield from frames(cell.tables)

    by_text = {frame.rows[0].cells[0].text: frame
               for frame in frames(document.tables)}
    assert set(by_text) == {"Prestasi Akademik / Academic Achievement",
                            "Keterangan Nilai / Degree Information",
                            "Foto\n3x4"}, sorted(by_text)

    # The two headings: one 1x2 parent, boundary at the second box's x0
    # (297.6 - 25.5 = 272.1 from the margin), a frame the box's width in
    # each cell, each indented 0 from its own cell.
    parents = [table for table in document.tables
               if len(table.rows) == 1 and len(table.columns) == 2
               and all(cell.tables for cell in table.rows[0].cells)]
    assert len(parents) == 1
    assert grid(parents[0]) == [272.1, 280.7]
    left, right = (by_text["Prestasi Akademik / Academic Achievement"],
                   by_text["Keterangan Nilai / Degree Information"])
    assert grid(left) == [269.3] and indent(left) == 0.0
    assert grid(right) == [280.7] and indent(right) == 0.0
    for frame in (left, right):
        assert frame.rows[0].height.pt == 14.2
        assert frame.rows[0].height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST
        cell = frame.rows[0].cells[0]
        assert cell.vertical_alignment == WD_ALIGN_VERTICAL.CENTER
        borders = cell._tc.tcPr.find(qn("w:tcBorders"))
        assert [child.tag.split("}")[1] for child in borders] == [
            "top", "start", "bottom", "end"]
    # The heading keeps its own inset inside the box: 113.4 - 25.5.
    left_paragraph = left.rows[0].cells[0].paragraphs[0]
    assert abs(left_paragraph.paragraph_format.left_indent.pt - 87.9) < 0.1

    # The portrait frame: the box's width and height, at the box's x.
    photo = by_text["Foto\n3x4"]
    assert grid(photo) == [73.7]
    assert indent(photo) == 232.5
    assert photo.rows[0].height.pt == 96.4
    assert photo.rows[0].height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST
    assert (photo.rows[0].cells[0].vertical_alignment
            == WD_ALIGN_VERTICAL.CENTER)


def _signature_frame_tables(document):
    """Every 1x3 signature frame: a one-row, three-column parent whose
    row is `cantSplit` (`_open_column_frame`). A key/value table is
    three columns too, but its rows carry no `cantSplit`; and the
    middle cell holds a nested table only when the source drew a box,
    so that is not what tells a frame apart.
    """
    from docx.oxml.ns import qn

    return [table for table in document.tables
            if len(table.rows) == 1 and len(table.columns) == 3
            and table.rows[0]._tr.trPr is not None
            and table.rows[0]._tr.trPr.find(qn("w:cantSplit")) is not None]


def test_a_boxed_signature_block_is_one_row_with_the_frame_in_the_middle(
        boxed_signature_pdf, tmp_path):
    """`tes5` page 2 signs off in two centred columns with a 73.7 x
    96.4pt photo frame standing BETWEEN them, the frame's top above the
    labels' bottom and its bottom below the names' top. The IR reads
    three sections -- (labels | labels), the boxed 'Foto / 3x4' alone,
    (name | name) -- and rendered one after another the frame stood
    between the rows: on the rendered PDF the names sat 135.6pt under
    'Rektor / Rector' against 59.5pt in the source.

    The three now go in ONE borderless 1x3 row: the boundaries at the
    box's own x0 and x1 (257.9 and 331.6, so a grid of 229.5 | 73.7 |
    188.1 from a 28.4pt margin), the left and right cells each holding
    their label paragraph and name paragraph, the middle cell the
    one-cell frame at the box's width and height with no indent, the
    row at least the box's height. The row is preceded by a separator
    for the gap from the thesis line to the box top (311.8 - 298.05),
    and each label carries `space_before` from the box top down to its
    own top (328.65 - 311.8) so it sits where the source has it; the
    frame itself starts at the row top.

    Catches: the pre-fix rendering -- no 1x3 table at all (two 1x2
    frames with the photo frame between them as a table of its own).
    """
    from docx import Document
    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.oxml.ns import qn
    from docx.shared import Emu

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(boxed_signature_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    box = pack.page_graphics(1)["boxes"][0]["bbox"]
    assert [round(v, 1) for v in box] == [257.9, 311.8, 331.6, 408.2]
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    document = Document(str(out))
    left_margin = document.sections[0].left_margin.pt
    right_edge = (document.sections[0].page_width.pt
                  - document.sections[0].right_margin.pt)

    frames = _signature_frame_tables(document)
    assert len(frames) == 1, [len(t.columns) for t in document.tables]
    frame = frames[0]
    row = frame.rows[0]
    assert frame._tbl.tblPr.find(qn("w:tblBorders")) is None
    assert row._tr.trPr.find(qn("w:cantSplit")) is not None
    grid = [col.w.pt for col in frame._tbl.tblGrid.gridCol_lst]
    assert grid == pytest.approx(
        [box[0] - left_margin, 73.7, right_edge - box[2]], abs=0.1)
    assert grid == pytest.approx([229.5, 73.7, 188.1], abs=0.1)
    assert row.height.pt == pytest.approx(96.4, abs=0.05)
    assert row.height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST

    left, middle, right = row.cells
    assert [p.text for p in left.paragraphs] == [
        "Mengetahui / Approved by\nRektor / Rector",
        "Dr. Brayan Hammes III, S.S., M.Hum."]
    assert [p.text for p in right.paragraphs] == [
        "Pekanbaru, October 07, 2021\nDekan / Dean",
        "Dr. Dr. Sierra Wiza, M.Si."]
    assert not left.tables and not right.tables

    photo = middle.tables[0]
    assert photo.rows[0].cells[0].text == "Foto\n3x4"
    assert [round(col.w.pt, 1) for col in photo._tbl.tblGrid.gridCol_lst] == [
        73.7]
    indent = photo._tbl.tblPr.find(qn("w:tblInd"))
    assert int(indent.get(qn("w:w"))) == 0
    assert photo.rows[0].height.pt == pytest.approx(96.4, abs=0.05)
    borders = photo.rows[0].cells[0]._tc.tcPr.find(qn("w:tcBorders"))
    assert [child.tag.split("}")[1] for child in borders] == [
        "top", "start", "bottom", "end"]
    # The frame starts at the row top: nothing but the nested table and
    # the 1pt paragraph a cell must end with.
    assert [p.text for p in middle.paragraphs] == [""]
    assert middle.paragraphs[0].paragraph_format.line_spacing == Emu(12700)

    # The separator ahead of the row spans the thesis line's bottom to
    # the box top, and the labels drop from the row top to their own.
    body = document.element.body
    before = frame._tbl.getprevious()
    assert before.tag == qn("w:p")
    spacing = before.find(qn("w:pPr")).find(qn("w:spacing"))
    assert int(spacing.get(qn("w:line"))) / 20.0 == pytest.approx(
        311.8 - 298.05, abs=0.1)
    for cell in (left, right):
        label = cell.paragraphs[0].paragraph_format.space_before.pt
        # Less its own `exact_line_lead`: the label's BOX stands 2.0pt
        # above its first line's ink, so the drop from the row top to
        # that ink is the box's drop plus the lead.
        assert label == pytest.approx(328.65 - 311.8 - 2.0, abs=0.1)
    assert body.index(before) == body.index(frame._tbl) - 1


def test_a_boxed_signature_s_names_keep_the_source_gap_under_their_labels(
        boxed_signature_pdf, tmp_path):
    """What the 1x3 row is FOR: the name's distance below its label is
    the source's own 51.5pt (398.2 - 346.7), carried by the name
    paragraph's `space_before` through `infer_gaps` in the same cell as
    its label, so the photo frame beside them cannot push it down.
    (Rendered through LibreOffice, `make_boxed_signature_pdf` puts
    'Brayan' 70.0pt under 'Mengetahui' against 69.5 in the source.)

    Catches: the pre-fix rendering, where each name is the first
    paragraph of a separate 1x2 frame with `space_before` 0 and the
    photo frame's whole height stands between it and its label.
    """
    from docx import Document

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(boxed_signature_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    lines = {line["block"]: line for line in pack.page_lines(1)}
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    document = Document(str(out))

    def paragraph_holding(text):
        for table in document.tables:
            for cell in table.rows[0].cells:
                for index, paragraph in enumerate(cell.paragraphs):
                    if paragraph.text == text:
                        return cell, index, paragraph
        raise AssertionError(f"{text!r} not found in any table cell")

    for label, name in (("Mengetahui / Approved by\nRektor / Rector",
                         "Dr. Brayan Hammes III, S.S., M.Hum."),
                        ("Pekanbaru, October 07, 2021\nDekan / Dean",
                         "Dr. Dr. Sierra Wiza, M.Si.")):
        label_cell, label_index, _ = paragraph_holding(label)
        name_cell, name_index, name_paragraph = paragraph_holding(name)
        assert name_cell._tc is label_cell._tc, (
            "the name must share a cell with its label")
        assert name_index == label_index + 1
        assert name_paragraph.paragraph_format.space_before.pt == (
            pytest.approx(398.2 - 346.7, abs=0.15))


def test_a_signature_date_may_start_one_line_above_the_other_label():
    """The transcript's right signer starts with a date one line above
    ``DIREKTUR``, while both left/right label stacks end on the same
    baseline.  They still form one signature row around the photo frame.
    """
    from types import SimpleNamespace

    from dockit.convert.docx_layout import _aligned_signature_rows

    labels = [SimpleNamespace(bbox=(60.0, 610.0, 235.0, 629.0)),
              SimpleNamespace(bbox=(410.0, 598.0, 475.0, 629.0))]
    details = [SimpleNamespace(bbox=(90.0, 705.0, 210.0, 724.0)),
               SimpleNamespace(bbox=(380.0, 705.0, 500.0, 724.0))]
    assert _aligned_signature_rows(labels, details)


def test_a_signature_block_without_a_box_takes_its_old_path(
        boxless_signature_pdf, tmp_path):
    """`tes2` page 2's 'Dekan, / Rektor,' pair has no photo frame, and
    the 1x3 row exists only for a box straddling both rows. The same
    page as `make_boxed_signature_pdf` minus the box is two short
    two-column bands (28.4 - 346.7 and 398.2 - 406.2 are each under
    `SHORT_SECTION_MAX_HEIGHT_PT`), each its own 1x2 frame with the
    labels and the names in separate tables, as before the boxed frame
    existed. Passes on the pre-fix code -- this is the behaviour being
    preserved, pinned the way
    `test_a_tall_two_column_section_keeps_native_word_columns` pins the
    far side of its threshold, so a future 'frame every signature'
    cannot pass silently. (`tes2` itself measured: 'Dekan,' and
    'Rektor,' at x 154.2 / 415.6, y 398.4 before and after the change.)
    """
    from docx import Document

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(boxless_signature_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    document = Document(str(out))

    assert _signature_frame_tables(document) == []
    pairs = [table for table in document.tables
             if len(table.rows) == 1 and len(table.columns) == 2]
    assert [[cell.text for cell in table.rows[0].cells] for table in pairs] == [
        ["Mengetahui / Approved by\nRektor / Rector",
         "Pekanbaru, October 07, 2021\nDekan / Dean"],
        ["Dr. Brayan Hammes III, S.S., M.Hum.",
         "Dr. Dr. Sierra Wiza, M.Si."]]


def test_an_unboxed_placeholder_between_two_signing_columns_makes_one_row(
        placeholder_signature_pdf, tmp_path):
    """`tes7` page 1 signs off like `tes5` page 2, but the photo frame is
    a template placeholder, '${fotomhs}', with no box: one 12pt line at
    x 294.6-352.0 between 'Rektor' (x 141.9-177.3) and 'Wakil Rektor'
    (x 611.2-678.8), the right column starting a line earlier with the
    city and date. Ingest reads the date line and the placeholder as
    ONE block (their bands overlap by 2.9pt), and the IR reads the band
    as one column of items, a two-column row ('Rector' | 'Vice Rector')
    and a two-column row of names. Rendered in sequence, 'Rektor' and
    'Rector' were 34pt apart (source 13.4) and both names fell to page
    2 (source: y 552.9 on page 1, 3 output pages for 2).

    The band now goes in ONE borderless 1x3 row, the same frame the
    boxed case uses: the left cell holds 'Rektor', 'Rector' and the
    name, the right cell the date line, 'Wakil Rektor', 'Vice Rector'
    and the name, the middle cell the placeholder as a paragraph -- no
    nested table anywhere. The cell edges are what `infer_alignment`
    reads the source's centring by: each outer cell is symmetric about
    its column's centre (159.7 / 645.3), so the left cell runs from the
    108.2pt margin to 211.2 and the right from 520.4 to the 770.2 edge,
    the middle cell taking the 309.2 between, and every outer
    paragraph is CENTER. The placeholder is indented to its own x0
    (294.6 - 211.2) and dropped to its own top (457.6 - 448.5); 'Rektor'
    drops 13.7 from the row top, the date line 0, and each name sits
    65.9 under its second label. The row is at least the band's 129.1
    and a 19.0pt separator carries the gap from the key/value band.

    Catches: the pre-fix rendering -- no 1x3 frame at all (the band's
    items as paragraphs of a one-column section, then two 1x2 frames).
    """
    from docx import Document
    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(placeholder_signature_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    blocks = {block["text"]: block for block in pack.page_blocks(1)}
    assert "Pekanbaru, 12 Agustus 2024\n${fotomhs}" in blocks, (
        "the fixture must hand the date line and the placeholder over "
        "as one block, the shape tes7 ingests to")
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    document = Document(str(out))
    left_margin = document.sections[0].left_margin.pt
    right_edge = (document.sections[0].page_width.pt
                  - document.sections[0].right_margin.pt)
    assert left_margin == pytest.approx(108.2, abs=0.05)
    assert right_edge == pytest.approx(770.18, abs=0.05)

    frames = _signature_frame_tables(document)
    assert len(frames) == 1, [len(t.columns) for t in document.tables]
    frame = frames[0]
    row = frame.rows[0]
    assert frame._tbl.tblPr.find(qn("w:tblBorders")) is None
    left, middle, right = row.cells
    assert not any(cell.tables for cell in row.cells)

    left_centre = (blocks["Prof. Dr. Amir\nNIDK. 8800000001"]["bbox"][0]
                   + blocks["Prof. Dr. Amir\nNIDK. 8800000001"]["bbox"][2]) / 2
    right_centre = (blocks["Dr. Budi Santoso\nNIDN. 0011223344"]["bbox"][0]
                    + blocks["Dr. Budi Santoso\nNIDN. 0011223344"]["bbox"][2]) / 2
    assert (left_centre, right_centre) == pytest.approx((159.7, 645.3), abs=0.05)
    grid = [col.w.pt for col in frame._tbl.tblGrid.gridCol_lst]
    left_edge = 2 * left_centre - left_margin
    right_start = 2 * right_centre - right_edge
    assert grid == pytest.approx(
        [left_edge - left_margin, right_start - left_edge,
         right_edge - right_start], abs=0.1)
    assert grid == pytest.approx([103.0, 309.2, 249.8], abs=0.1)
    assert row.height.pt == pytest.approx(577.58 - 448.48, abs=0.1)
    assert row.height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST

    assert [p.text for p in left.paragraphs] == [
        "Rektor", "Rector", "Prof. Dr. Amir\nNIDK. 8800000001"]
    assert [p.text for p in right.paragraphs] == [
        "Pekanbaru, 12 Agustus 2024", "Wakil Rektor", "Vice Rector",
        "Dr. Budi Santoso\nNIDN. 0011223344"]
    assert [p.text for p in middle.paragraphs] == ["${fotomhs}"]
    for cell in (left, right):
        assert [p.alignment for p in cell.paragraphs] == (
            [WD_ALIGN_PARAGRAPH.CENTER] * len(cell.paragraphs))
        assert all(p.paragraph_format.left_indent is None
                   for p in cell.paragraphs)

    placeholder = middle.paragraphs[0].paragraph_format
    assert placeholder.left_indent.pt == pytest.approx(294.6 - left_edge, abs=0.1)
    assert placeholder.space_before.pt == pytest.approx(457.58 - 448.48, abs=0.1)
    assert left.paragraphs[0].paragraph_format.space_before.pt == (
        pytest.approx(462.18 - 448.48, abs=0.1))
    assert not right.paragraphs[0].paragraph_format.space_before
    for cell in (left, right):
        name = cell.paragraphs[-1].paragraph_format.space_before.pt
        # Less the name paragraph's own `exact_line_lead`: it is two
        # lines set in a box 1.61pt taller than its ink, and that part
        # of the gap its own box already occupies.
        assert name == pytest.approx(551.98 - 486.07 - 1.61, abs=0.1)

    body = document.element.body
    before = frame._tbl.getprevious()
    assert before.tag == qn("w:p")
    spacing = before.find(qn("w:pPr")).find(qn("w:spacing"))
    assert int(spacing.get(qn("w:line"))) / 20.0 == pytest.approx(
        448.48 - 429.47, abs=0.1)
    assert body.index(before) == body.index(frame._tbl) - 1


def test_a_placeholder_signature_at_the_page_bottom_drops_the_bottom_margin(
        placeholder_signature_pdf, tmp_path):
    """The names end 17.7pt above the 595.3pt page's bottom edge, and a
    bottom margin measured from them (`bottom_margin`: 17.7) walls the
    129.1pt row off the page by the fractions LibreOffice adds to every
    line above -- on `tes7` the key/value band ends 0.8pt low, and the
    whole `cantSplit` row moved to page 2. The frame joins the paired
    grid's rule: a signature block within `PAIRED_GRID_GAP_MIN_PT` of
    the page bottom gets no bottom margin, its row being at least the
    band's own height already. (Rendered through LibreOffice: one
    page, 'Prof.' 91.0pt under 'Rektor' against 89.8 in the source;
    `tes7` 3 pages to 2, the source's count.)

    Catches: the pre-fix margin, 17.7pt on every section of the page.
    """
    from docx import Document

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(placeholder_signature_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    names = max(block["bbox"][3] for block in pack.page_blocks(1))
    assert names == pytest.approx(577.58, abs=0.05)
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    document = Document(str(out))

    assert [section.bottom_margin.pt for section in document.sections] == (
        [0.0] * len(document.sections))


def test_a_signature_band_with_nothing_between_its_columns_takes_its_old_path(
        placeholderless_signature_pdf, tmp_path):
    """The same page as `make_placeholder_signature_pdf` without the
    '${fotomhs}' line: no item stands between the two signing columns,
    so the 1x3 row has nothing to put in its middle cell and must not
    be built. The band stays on the path it took before: the date line
    joins the key/value band's right column in the IR, and 'Rektor' |
    'Wakil Rektor' and 'Rector' | 'Vice Rector' are each a short
    two-column band in a 1x2 frame of its own. Passes on the pre-fix
    code -- the behaviour being preserved, pinned the way
    `test_a_signature_block_without_a_box_takes_its_old_path` pins the
    boxed gate's far side.
    """
    from docx import Document

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(placeholderless_signature_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    document = Document(str(out))

    assert _signature_frame_tables(document) == []
    pairs = [table for table in document.tables
             if len(table.rows) == 1 and len(table.columns) == 2]
    assert [[cell.text for cell in table.rows[0].cells] for table in pairs] == [
        ["Rektor", "Wakil Rektor"],
        ["Rector", "Vice Rector"]]


def test_unmatched_graphics_are_reported_not_drawn(ruled_page_pdf, tmp_path):
    """A decoration the converter cannot place must be COUNTED in the
    receipt, never approximated onto the nearest block.

    `ruled_page_pdf` draws rules and a box that enclose no text block at
    all, so every one of them is unmatched and the warning must say so
    with a non-zero count.

    I1 (whole-branch review): the bespoke `warnings=` list parameter is
    gone -- `to_docx_layout` now discloses this the way every sibling
    converter does, through stdlib `warnings.warn`, which is what
    `cli._cmd_convert` already captures into the JSON receipt for every
    target. Asserted here the same way `catch_warnings` is used in
    production, not through a parameter unique to this one function."""
    import warnings as warnings_module

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(ruled_page_pdf, tmp_path / "dp")
    with warnings_module.catch_warnings(record=True) as caught:
        warnings_module.simplefilter("always")
        run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    messages = [str(entry.message) for entry in caught]
    assert messages, "unmatched graphics must produce a warning"
    assert any("matched no block" in m for m in messages)
    assert not any("0 rule(s) and 0 box(es)" in m for m in messages)


def test_every_page_image_is_placed_exactly_once(image_pdf, tmp_path):
    """Spec §11: images are placed inline in reading order, not just the
    masthead exception. Every record `page_images` lists must reach the
    document exactly once -- a chart or photo in the body of a report
    must never silently vanish because it failed the masthead gate."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(image_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    shapes = Document(str(out)).inline_shapes
    assert len(pack.page_images(1)) == 1
    assert len(shapes) == len(pack.page_images(1))


def test_a_mid_page_image_on_a_headingless_page_stays_in_reading_order(
        image_pdf, tmp_path):
    """`image_pdf` has no heading at all -- only a body paragraph
    ("Figure 1") followed, well below it, by a content image. Falling
    back to the page height when a page has no heading would pull that
    image to the very top, ahead of the text it actually follows; it must
    stay in reading order instead."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(image_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert xml.index("Figure 1") < xml.index("<w:drawing")


def _cell(x0, top, x1, bottom):
    return {"bbox": [x0, top, x1, bottom], "font": None}


def _grid_2x2():
    """Two plain columns, two plain rows, 10pt x 5pt cells."""
    return [[_cell(0, 0, 10, 5), _cell(10, 0, 20, 5)],
            [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10)]]


def test_column_widths_take_the_narrowest_cell_per_column():
    """A merged cell is wider than its column by construction, so the
    narrowest cell in a column is the one that measures it."""
    cells = [[_cell(0, 0, 20, 5), None],
             [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10)]]
    assert dl.column_widths(cells) == [10.0, 10.0]


def test_row_heights_take_the_shortest_cell_per_row():
    cells = [[_cell(0, 0, 10, 10), _cell(10, 0, 20, 5)],
             [_cell(0, 10, 10, 15), _cell(10, 5, 20, 15)]]
    assert dl.row_heights(cells) == [5.0, 5.0]


def test_a_rows_rule_width_is_the_widest_stroke_it_is_drawn_with():
    """`row_heights` measures centre to centre, and the stroke lives
    inside that measurement while `w:trHeight` puts it outside -- so what
    a row must give back is the width of the line actually drawn.

    The widest of the row's own top and bottom, because two adjacent
    cells' rules collapse into one line. Zero for a row the source rules
    on neither side, which is every row of an inferred body.
    """
    cells = [[_cell(0, 0, 10, 10), _cell(10, 0, 20, 10)],
             [_cell(0, 10, 10, 20), _cell(10, 10, 20, 20)]]
    rules = [{"bbox": [0, 0, 20, 0], "width": 0.57, "dir": "h"},
             {"bbox": [0, 10, 20, 10], "width": 2.5, "dir": "h"},
             {"bbox": [0, 20, 20, 20], "width": 0.57, "dir": "h"}]
    assert dl.row_rule_widths(cells, rules) == [2.5, 2.5]
    assert dl.row_rule_widths(cells, []) == [0.0, 0.0]


def test_a_rows_rule_width_is_what_the_border_is_written_at():
    """`holdout01`'s attendance sheet rules its 24.8pt rows at 0.1pt;
    the cell border is written at `w:sz` 2 -- 0.25pt, the least Word
    draws -- and a row asked for 24.8 less 0.1 rendered 25.05, +0.27 a
    row, 26 rows, and the last row went to a third page. What a row
    gives back is the stroke as WRITTEN (`border_eighths`), not as
    measured."""
    cells = [[_cell(0, 0, 10, 10), _cell(10, 0, 20, 10)],
             [_cell(0, 10, 10, 20), _cell(10, 10, 20, 20)]]
    rules = [{"bbox": [0, 0, 20, 0], "width": 0.1, "dir": "h"},
             {"bbox": [0, 10, 20, 10], "width": 0.0, "dir": "h"},
             {"bbox": [0, 20, 20, 20], "width": 0.1, "dir": "h"}]
    # A 0.0-wide hairline is a rule too, and costs what it is written at.
    assert dl.row_rule_widths(cells, rules) == [0.25, 0.25]
    assert dl.border_eighths(0.1) == 2
    assert dl.border_eighths(0.57) == 5


def test_a_plain_grid_has_no_spans():
    spans, warnings = dl.cell_spans(_grid_2x2())
    assert spans == [[(1, 1), (1, 1)], [(1, 1), (1, 1)]]
    assert warnings == []


def test_a_column_span_is_detected():
    cells = [[_cell(0, 0, 20, 5), None],
             [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10)]]
    spans, warnings = dl.cell_spans(cells)
    assert spans[0][0] == (2, 1)
    assert spans[0][1] is None
    assert spans[1] == [(1, 1), (1, 1)]
    assert warnings == []


def test_a_row_span_is_detected():
    cells = [[_cell(0, 0, 10, 10), _cell(10, 0, 20, 5)],
             [None, _cell(10, 5, 20, 10)]]
    spans, warnings = dl.cell_spans(cells)
    assert spans[0][0] == (1, 2)
    assert spans[1][0] is None
    assert warnings == []


def test_a_span_covering_a_real_cell_merges_nothing_and_warns():
    """The safety invariant, tested from the dangerous side. The wide cell
    claims both columns, but the second column holds real content on the
    same row -- merging would destroy it."""
    cells = [[_cell(0, 0, 20, 5), _cell(10, 0, 20, 5)],
             [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10)]]
    spans, warnings = dl.cell_spans(cells)
    assert all(s in (None, (1, 1)) for row in spans for s in row)
    assert len(warnings) == 1
    assert "merged over" in warnings[0]


def test_an_uncovered_none_is_tolerated():
    """The reference document's row-33 shape: a two-column table whose
    right-hand half simply ends, leaving None positions no span covers.
    A symmetric equality check would refuse to merge the whole table; the
    subset check must let the real span through.

    Column 1 must hold a cell in at least one row -- otherwise it has no
    measurable width, its boundary interval is degenerate, and every cell
    touching that coordinate appears to span into it."""
    cells = [[_cell(0, 0, 20, 5), None],                      # spans both columns
             [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10)],     # gives col 1 its width
             [_cell(0, 10, 10, 15), None]]                    # None nothing covers
    spans, warnings = dl.cell_spans(cells)
    assert spans[0][0] == (2, 1)
    assert spans[1] == [(1, 1), (1, 1)]
    assert spans[2][0] == (1, 1)
    assert warnings == []


def test_a_wholly_empty_column_is_not_spanned_into():
    """A column with no cell in any row has zero measured width -- its
    boundary interval is degenerate ([x, x]) and would otherwise be trivially
    contained inside any neighbouring cell's tolerance window, making that
    cell look like it spans into a column it never touches."""
    cells = [[_cell(0, 0, 10, 5), None],
             [_cell(0, 5, 10, 10), None]]
    spans, warnings = dl.cell_spans(cells)
    assert spans[0][0] == (1, 1)
    assert spans[1][0] == (1, 1)
    assert warnings == []


def test_an_empty_grid_is_handled():
    assert dl.cell_spans([]) == ([], [])


def test_a_column_span_becomes_gridspan(spanned_table_pdf, tmp_path):
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "<w:gridSpan " in xml


def test_a_row_span_becomes_vmerge(spanned_table_pdf, tmp_path):
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert 'w:vMerge w:val="restart"' in xml


def test_a_merged_cell_keeps_its_text_exactly_once(spanned_table_pdf, tmp_path):
    """Merging combines cells; the text must land on the merged result and
    must not be duplicated into the positions it swallowed.

    Checked against the raw XML, not against `table.rows`/`.cells`:
    python-docx's own `_Row.cells` FANS a merged cell out to one entry per
    grid position it covers -- for a horizontal `gridSpan` and for a
    vertical `vMerge` continuation alike -- so counting over `.cells`
    reports the same cell's text more than once even when the underlying
    XML holds it exactly once. Verified directly and independent of this
    converter: a bare python-docx table with two columns merged and set to
    "Score" reports `['', 'Score', 'Score']` from `row.cells`. Counting
    `<w:t>` occurrences in the XML is what actually distinguishes "written
    once" from "written twice".

    I3 (fix round 2, whole-branch review): `xml.count(">Score<") == 1`
    alone passes even with merging disabled entirely -- it pins only "not
    duplicated", not "landed on the merged result". Also isolate the `tc`
    carrying `<w:gridSpan w:val="2"/>` and assert ITS text is "Score", so a
    regression that wrote the text once into the wrong cell (rather than
    the spanning one) would fail here too.
    """
    import re

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert xml.count(">Score<") == 1
    tcs = re.findall(r"<w:tc>.*?</w:tc>", xml, re.DOTALL)
    gridspan_tcs = [tc for tc in tcs if "<w:gridSpan " in tc]
    assert gridspan_tcs and all(">Score<" in tc for tc in gridspan_tcs)


def test_a_plain_table_gains_no_spans(table_pdf, tmp_path):
    """A table with no merged cells must emit no gridSpan and no vMerge --
    otherwise the detection is inventing structure."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "<w:gridSpan " not in xml
    assert "<w:vMerge" not in xml


def test_borders_survive_a_merge(spanned_table_pdf, tmp_path):
    """Merging combines cells; the merged cells must still carry their own
    border and their own (correctly summed) width.

    I2 (fix round 2, whole-branch review): the border half of this test does
    NOT pin the merge/write ordering -- it only pins that borders exist on
    the merged cells at all. Verified three ways that the border-only
    assertion is inert to ordering: it passes on a flat, unmerged table too
    (borders are unconditional); a bare python-docx repro that writes
    borders to a cell before merging still keeps SOME `tcBorders` on the
    survivor; and moving this codebase's merge loop to run AFTER the write
    loop (a real experiment, then reverted) leaves this assertion green
    while corrupting the `gridSpan` cell's own width.

    The WIDTH assertion is what actually catches a swapped order:
    `CT_Tc._swallow_next_tc` sums the swallowed cell's `tcW` into the
    survivor's (`_add_width_of`), so merging AFTER cell widths have already
    been written adds the swallowed cell's stale pre-merge default into the
    total. Verified directly by making that exact swap in
    `_emit_table` and reverting it: the "Score" `tc`'s `tcW` came back
    `3733` (2400 + a stale 1333 picked up from the swallowed neighbour)
    instead of the correct `2400` (the sum of the two 1200pt `gridCol`s it
    spans) -- while `tcBorders` stayed present throughout, exactly
    confirming the border assertion's blindness to this regression. This
    test now pins BOTH: borders exist on the merged cells, and the
    `gridSpan`'d cell's width equals the schema-correct sum of the
    `gridCol`s it covers.
    """
    import re

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    tcs = re.findall(r"<w:tc>.*?</w:tc>", xml, re.DOTALL)
    vmerge_tcs = [tc for tc in tcs if 'w:vMerge w:val="restart"' in tc]
    gridspan_tcs = [tc for tc in tcs if "<w:gridSpan " in tc]
    assert vmerge_tcs and all("<w:tcBorders>" in tc for tc in vmerge_tcs)
    assert gridspan_tcs and all("<w:tcBorders>" in tc for tc in gridspan_tcs)
    # The fixture's "Score" cell spans two 1200dxa gridCols (see
    # test_grid_col_widths_sum_to_the_table_width_despite_a_merged_cell for
    # the shared column-width derivation) -- 2400 is the ONLY correct sum;
    # a swapped merge/write order inflates it with a swallowed cell's stale
    # default width instead.
    assert all('<w:tcW w:type="dxa" w:w="2400"/>' in tc for tc in gridspan_tcs)


def test_a_span_violation_merges_nothing_at_the_emission_layer(
        spanned_table_pdf, tmp_path, monkeypatch):
    """spec sect5's safety invariant -- an intrusion means NO merges for the
    whole table, not just skipping the offending span -- is pinned at the
    pure layer by Task 1's `cell_spans` tests. This pins the same guarantee
    at the emission layer: monkeypatch `cell_spans` to return exactly the
    shape a real invariant violation returns (`_plain()` -- every
    record-holding position collapsed to `(1, 1)`, every `None` position
    still `None` -- NOT a partial grid with only the offending span
    removed) plus a warning, and confirm the emitted table gains no merges
    at all, that a warning is actually raised, and that it names the table.
    """
    import pytest

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    manifest = pack.manifest()
    page_no = manifest["pages_index"][0]["n"]
    table_id = next(b["table_id"] for b in pack.page_blocks(page_no)
                    if b.get("role") == "table")

    def _fake_cell_spans(cells, tol=dl.SPAN_TOL):
        plain = [[None if cell is None else (1, 1) for cell in row]
                 for row in cells]
        return plain, ["docx-layout: table span detection would have "
                       "merged over 1 cell(s) holding content; no cells "
                       "merged"]

    monkeypatch.setattr(dl, "cell_spans", _fake_cell_spans)

    with pytest.warns(UserWarning) as caught:
        out = run(pack, "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "<w:gridSpan " not in xml
    assert "w:vMerge" not in xml
    messages = [str(w.message) for w in caught]
    assert any(table_id in m for m in messages)

    # Positive control: the same fixture, same table, converted again with
    # `cell_spans` left unpatched. Without this, the assertions above
    # cannot tell "the guard suppressed real merges" from "this fixture
    # never had any merges to begin with" -- both look identical (no
    # gridSpan, no vMerge). Confirming merges DO appear here is what makes
    # the monkeypatched run above an actual guard test rather than a
    # no-op.
    monkeypatch.undo()
    out2 = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o2.docx")
    with __import__("zipfile").ZipFile(out2) as zf:
        xml2 = zf.read("word/document.xml").decode()
    assert "<w:gridSpan " in xml2
    assert "w:vMerge" in xml2


def test_two_spans_claiming_the_same_position_merge_nothing_and_warn(tmp_path):
    """I1 (fix round 2, whole-branch review): `cell_spans`' own invariant is
    `covered ∩ holds_cell == ∅` -- it does NOT forbid two DIFFERENT owners'
    covered sets from overlapping EACH OTHER. On this hand-built 2x4 grid,
    "TALL" (row 0, col 3) spans two ROWS and "WIDE" (row 1, col 2) spans two
    COLUMNS, and both claim grid position (1, 3) -- yet `cell_spans` itself
    reports NO warning at all, because neither span covers a position that
    itself holds a record (both claims land on (1, 3), which is `None`).
    Confirmed directly against the real, unmodified `cell_spans` below, not
    assumed.

    Left unguarded, `cell.merge()` resolves the second merge's target
    through `_tc_above` and produces a non-rectangular, oversized region:
    a real cell ("a2") gets swallowed, "a2" and "WIDE"'s text get
    concatenated with no separator, and "TALL"'s own `tc` is detached from
    the tree by the second merge before the write loop ever reaches it --
    so "TALL" vanishes with no warning at all. `_emit_table`'s own merge
    loop must catch this collision itself, since `cell_spans` structurally
    cannot: it only ever sees one span at a time.

    Calls `_emit_table` directly against a hand-built pack stub -- no PDF
    fixture needed, and per the review, this shape (two spans separated by
    less than `2 * SPAN_TOL`) could not be produced from a real PDF anyway.
    """
    import re
    import zipfile

    import pytest
    from docx import Document

    cells = [
        [_cell(0, 0, 10, 5), _cell(10, 0, 20, 5),
         _cell(20, 0, 30, 5), _cell(30, 0, 40, 10)],
        [_cell(0, 5, 10, 10), _cell(10, 5, 20, 10),
         _cell(20, 5, 40, 10), None],
    ]
    rows = [["a0", "a1", "a2", "TALL"], ["b0", "b1", "WIDE", ""]]

    # Confirm the premise against the real, unmodified cell_spans: a
    # genuine collision its own safety check does not catch.
    spans, span_warnings = dl.cell_spans(cells)
    assert spans[0][3] == (1, 2)   # TALL: rowspan 2
    assert spans[1][2] == (2, 1)   # WIDE: colspan 2
    assert span_warnings == []     # cell_spans itself sees no problem here

    class _FakePack:
        def table_cells(self, table_id):
            return cells

        def table_rows(self, table_id):
            return rows

    document = Document()
    block = {"table_id": "t-collision", "role": "table"}
    with pytest.warns(UserWarning, match="t-collision"):
        dl._emit_table(document, _FakePack(), block, [])

    out = tmp_path / "collision.docx"
    document.save(str(out))
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "<w:gridSpan " not in xml
    assert "w:vMerge" not in xml
    # Nothing lost, nothing concatenated: every one of the 7 real cells
    # shows up exactly once, "TALL" included -- the unguarded merge loop
    # silently vanished it entirely.
    texts = ("a0", "a1", "a2", "TALL", "b0", "b1", "WIDE")
    for text in texts:
        assert xml.count(f">{text}<") == 1
    # And the collision is reported at the right granularity: one <w:tc>
    # per grid position, not fewer -- 4 cols x 2 rows -- with no cell
    # holding more than one of the seven texts. This is the assertion that
    # actually catches the corruption a per-substring count alone misses:
    # in the unguarded reproduction, "a2", "TALL" and "WIDE" each still
    # appear exactly once in the whole document, but all three as SEPARATE
    # runs inside the SAME single `<w:tc>` (the oversized, non-rectangular
    # merge) -- a per-substring count cannot see that, but this can.
    tcs = re.findall(r"<w:tc>.*?</w:tc>", xml, re.DOTALL)
    assert len(tcs) == 8
    for tc in tcs:
        present = [t for t in texts if f">{t}<" in tc]
        assert len(present) <= 1, (
            f"more than one cell's text landed in a single <w:tc>: {present}")


def test_a_vertical_merge_gives_its_continuation_cell_borders_and_width(
        spanned_table_pdf, tmp_path):
    """Word resolves a vertically merged region's rules from more than the
    `vMerge="restart"` owner -- the BOTTOM rule specifically comes from the
    LAST `<w:tc>` in the chain (confirmed on the reference document: before
    this existed, all 32 continuation `tc`s carried no `tcBorders` at all,
    so every merged region rendered with no bottom rule). Whether the
    per-row START/END rules are read the same way -- from each row's own
    `tc`, not only the restart cell's -- was never settled against a real
    renderer, so the continuation gets the owner's start and end
    regardless: correct under the per-row reading, inert (same values the
    owner already carries) under the restart-cell one. It must never get a
    top -- that would draw a rule through the middle of the merged entry --
    and its width must match the owner's, not python-docx's own stale
    per-cell default.

    Isolates the continuation `tc` specifically -- the one carrying a bare
    `<w:vMerge/>` ("continue"), never `<w:vMerge w:val="restart"/>` (the
    owner) -- since asserting on the owner's own tc, or on the document as
    a whole, would not distinguish "the right cell has the border" from
    "some cell somewhere does".
    """
    import re

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    with __import__("zipfile").ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    tcs = re.findall(r"<w:tc>.*?</w:tc>", xml, re.DOTALL)
    continuation_tcs = [tc for tc in tcs if "<w:vMerge/>" in tc]
    restart_tcs = [tc for tc in tcs if 'w:vMerge w:val="restart"' in tc]
    assert len(continuation_tcs) == 1 and len(restart_tcs) == 1
    cont_tc, owner_tc = continuation_tcs[0], restart_tcs[0]
    assert "<w:start " in cont_tc
    assert "<w:end " in cont_tc
    assert "<w:bottom " in cont_tc
    assert "<w:top " not in cont_tc
    # The width must match the OWNER's, not python-docx's own stale
    # per-cell default (~926 dxa) -- inert under the fixed `tblGrid`
    # layout, but wrong, and it is exactly the stale-default problem
    # `_set_grid_widths` exists to eliminate for ordinary cells.
    owner_width = re.search(r'<w:tcW w:type="dxa" w:w="(\d+)"/>', owner_tc).group(1)
    cont_width = re.search(r'<w:tcW w:type="dxa" w:w="(\d+)"/>', cont_tc).group(1)
    assert cont_width == owner_width
    assert cont_width != "926"


def test_a_three_row_vertical_merge_bottoms_only_the_last_continuation(tmp_path):
    """The continuation-cell fix-up must not draw a bottom through the
    middle of a merged entry: only the LAST row of a chain longer than two
    rows may carry `bottom`; every intermediate continuation gets the
    owner's start/end (per the test above) but no bottom and no top. The
    reference document's own vMerge groups are all exactly 2 rows deep, so
    this shape -- and the `last_row` logic that handles it -- was
    previously unexercised by any test or real data; mutating `last_row` to
    `r + 1` in `_emit_table` left the whole suite green before this test
    existed.

    Built directly against `_emit_table` with a hand-built pack stub (the
    collision test above shows the same `_FakePack` pattern) rather than a
    PDF fixture, since no real lattice PDF has been found to produce a
    genuine 3-row-deep span.
    """
    import re
    import zipfile

    from docx import Document

    cells = [
        [_cell(0, 0, 10, 15), _cell(10, 0, 20, 5)],
        [None, _cell(10, 5, 20, 10)],
        [None, _cell(10, 10, 20, 15)],
        [_cell(0, 15, 10, 20), _cell(10, 15, 20, 20)],
    ]
    rows = [["TALL", "B0"], ["", "B1"], ["", "B2"], ["C0", "C1"]]

    spans, span_warnings = dl.cell_spans(cells)
    assert spans[0][0] == (1, 3)   # TALL: rowspan 3, no colspan
    assert span_warnings == []

    class _FakePack:
        def table_cells(self, table_id):
            return cells

        def table_rows(self, table_id):
            return rows

    # Real border rules, generated from each record's own bbox as a
    # stroked box (matching how a lattice-of-rects source table's borders
    # reach `_emit_table` for real) -- without these, `match_borders`
    # would return all-None sides and this test could not tell a border
    # being written from one silently being skipped.
    boxes = [{"bbox": rec["bbox"], "stroke": True, "width": 1.0}
             for row in cells for rec in row if rec is not None]
    rules = dl.box_edges(boxes)

    document = Document()
    block = {"table_id": "t-three-row", "role": "table"}
    dl._emit_table(document, _FakePack(), block, rules)

    out = tmp_path / "three_row.docx"
    document.save(str(out))
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    tcs = re.findall(r"<w:tc>.*?</w:tc>", xml, re.DOTALL)
    continuation_tcs = [tc for tc in tcs if "<w:vMerge/>" in tc]
    assert len(continuation_tcs) == 2  # rows 1 and 2 continue the chain
    with_bottom = [tc for tc in continuation_tcs if "<w:bottom " in tc]
    without_bottom = [tc for tc in continuation_tcs if "<w:bottom " not in tc]
    assert len(with_bottom) == 1        # only the LAST continuation
    assert len(without_bottom) == 1     # the intermediate one gets none
    # Both continuations still get start/end (the per-row reading), and
    # neither ever gets a top.
    for tc in continuation_tcs:
        assert "<w:start " in tc
        assert "<w:end " in tc
        assert "<w:top " not in tc


def test_a_row_and_column_spanned_cell_still_bottoms_its_continuation(tmp_path):
    """A cell that is both row- AND column-spanned resolves to a
    continuation `tc` that itself carries `gridSpan` (from the horizontal
    swallow) AND `vMerge` continue -- `tc_at_grid_offset` must still find
    it. The reference document has no cell spanning both directions at
    once, and `spanned_table_pdf`'s two spans are on separate cells, so
    this shape was previously unexercised by any test or real data.
    """
    import re
    import zipfile

    from docx import Document

    cells = [
        [_cell(0, 0, 20, 10), None, _cell(20, 0, 30, 5)],
        [None, None, _cell(20, 5, 30, 10)],
        [_cell(0, 10, 10, 15), _cell(10, 10, 20, 15), _cell(20, 10, 30, 15)],
    ]
    rows = [["BIG", "", "C"], ["", "", "D"], ["E0", "E1", "E2"]]

    spans, span_warnings = dl.cell_spans(cells)
    assert spans[0][0] == (2, 2)   # BIG: colspan 2 AND rowspan 2
    assert span_warnings == []

    class _FakePack:
        def table_cells(self, table_id):
            return cells

        def table_rows(self, table_id):
            return rows

    # Real border rules, generated from each record's own bbox as a
    # stroked box -- see the three-row test above for why this matters.
    boxes = [{"bbox": rec["bbox"], "stroke": True, "width": 1.0}
             for row in cells for rec in row if rec is not None]
    rules = dl.box_edges(boxes)

    document = Document()
    block = {"table_id": "t-row-and-col", "role": "table"}
    dl._emit_table(document, _FakePack(), block, rules)

    out = tmp_path / "row_and_col.docx"
    document.save(str(out))
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    tcs = re.findall(r"<w:tc>.*?</w:tc>", xml, re.DOTALL)
    continuation_tcs = [tc for tc in tcs
                        if "<w:vMerge/>" in tc and "<w:gridSpan " in tc]
    assert len(continuation_tcs) == 1
    tc = continuation_tcs[0]
    assert "<w:start " in tc
    assert "<w:end " in tc
    assert "<w:bottom " in tc
    assert "<w:top " not in tc


def test_a_centred_cell_emits_a_centred_paragraph(centred_table_pdf, tmp_path):
    """End to end: ingest a real PDF, convert it, and read the emitted
    XML. `w:jc` inside a table cell is the whole point of this feature,
    and no unit test on the pure layer can show it arrived.

    `table_pdf` (the brief's original fixture) cannot carry this test:
    every `pdf.cell()` call across the `table_pdf` family is drawn with
    no `align` argument, so fpdf2's own default (left) means NONE of them
    ever produce a genuinely centred cell -- confirmed by inspection of
    `cell_alignment`'s verdict on every one of `table_pdf`'s 16 records,
    all "left". `centred_table_pdf` draws one column with `align="C"` so
    there is a real centred cell to round-trip.
    """
    import zipfile

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(centred_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    assert "<w:tbl>" in xml
    # Specifically `w:jc`, not any `w:val="center"` in the document: a
    # `w:vAlign w:val="center"` from the vertical call would also satisfy
    # a bare substring check, making it blind to a horizontal-alignment
    # regression -- confirmed by mutation (hardcoding the horizontal
    # branch to "left" left the weaker assertion green).
    assert '<w:jc w:val="center"' in xml


def test_every_cell_gets_an_explicit_vertical_alignment(table_pdf, tmp_path):
    """`w:vAlign` is written for every cell holding a record, so a cell's
    vertical position is stated rather than inherited from whatever Word
    defaults to.

    Counted inside `<w:tbl>` only, mirroring its horizontal twin
    (`test_every_cell_gets_an_explicit_horizontal_alignment`) for the same
    reason: a heading paragraph above the table gets its own inferred
    `w:jc` but no `w:vAlign`, so this fixture's count happens to agree
    document-wide, but scoping it the same way as the horizontal test
    keeps that agreement from being an accident this test relies on.
    """
    import re
    import zipfile

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    records = sum(1 for row in pack.table_cells(table_id)
                  for c in row if c is not None)
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    tbl = re.search(r"<w:tbl>.*?</w:tbl>", xml, re.DOTALL).group()
    assert len(re.findall(r"<w:vAlign ", tbl)) == records


def test_every_cell_gets_an_explicit_horizontal_alignment(table_pdf, tmp_path):
    """`w:jc` is written for every cell holding a record, mirroring the
    vertical count above -- python-docx does not omit the element for a
    "left" verdict any more than it omits `w:vAlign` for "top" (confirmed
    directly: `paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT` still
    serializes `<w:jc w:val="left"/>`), so skipping the write when the
    computed alignment is "left" would silently drop the explicit value
    for however many cells read that way and let Word's own style default
    stand instead -- a real regression with no other test noticing.

    Counted inside `<w:tbl>` only, not the whole document: a heading
    paragraph above the table (`table_pdf`'s "Regional Totals") gets its
    own inferred alignment and its own `w:jc`, which is correct behaviour
    but not a cell record, so counting the whole document overcounts by
    one against `records` -- confirmed by measuring 17 document-wide
    against 16 inside the table for this fixture's 16 cell records.
    """
    import re
    import zipfile

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    table_id = pack.manifest()["tables"][0]["id"]
    records = sum(1 for row in pack.table_cells(table_id)
                  for c in row if c is not None)
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    tbl = re.search(r"<w:tbl>.*?</w:tbl>", xml, re.DOTALL).group()
    assert len(re.findall(r"<w:jc ", tbl)) == records


def test_alignment_survives_a_merge(spanned_table_pdf, tmp_path):
    """A merged cell takes the alignment of the record that owns it, and
    its bbox is already the union of what it covers, so the margins
    compare against the right (merged) box with no special case.

    Pinned on both merge shapes `spanned_table_pdf` produces:

    - `Score`, the `gridSpan` owner (two columns unioned): `left` / `center`.
    - `Item`, the `vMerge` owner (two rows unioned, height 40 against
      ~10pt text placed near the union's true centre): `left` / `center`.

    `Item` is the one that actually distinguishes "the right box" from a
    plausible wrong one: were `cell_vertical` given a single un-merged
    row's bbox (height 20) instead of the true 40pt union, its text would
    sit BELOW that narrower box's bottom edge -- `above` would end up
    larger than `below`, and the verdict would flip from `center` to
    `bottom`. `Score`'s own margins do not happen to discriminate this
    (either box still reads `left`), which is why `Item` -- not `Score`
    -- is the cell this test leans on for that claim.
    """
    import re
    import zipfile

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(spanned_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    tcs = re.findall(r"<w:tc>.*?</w:tc>", xml, re.DOTALL)
    spanned = [tc for tc in tcs if "<w:gridSpan " in tc]
    assert spanned
    assert all("<w:vAlign " in tc for tc in spanned)

    score_tc = next(tc for tc in tcs
                     if "<w:gridSpan " in tc and ">Score<" in tc)
    assert '<w:jc w:val="left"' in score_tc
    assert '<w:vAlign w:val="center"' in score_tc

    item_tc = next(tc for tc in tcs
                    if 'w:vMerge w:val="restart"' in tc and ">Item<" in tc)
    assert '<w:jc w:val="left"' in item_tc
    assert '<w:vAlign w:val="center"' in item_tc
    assert '<w:vAlign w:val="bottom"' not in item_tc


def test_alignment_targets_the_right_cell(centred_table_pdf, tmp_path):
    """Position, not presence: a count or a bare substring proves an
    alignment value exists somewhere in the document, never that it
    landed on the cell whose record produced it. Writing both alignments
    to the wrong `_Cell` -- for instance `rows_list[r].cells[(c + 1) %
    n_cols]` instead of `rows_list[r].cells[c]` -- leaves every other test
    in this file green, since every real cell still gets *an* alignment,
    just from its neighbour's record; on the reference document that
    mutation shifts every column's alignment one column sideways.

    `centred_table_pdf` draws exactly one centred column (0) beside one
    left column (1), so this walks `<w:tr>` then `<w:tc>` in document
    order -- never a whole-document regex -- and pins each grid position
    to the value its own column must carry, both rows.
    """
    import re
    import zipfile

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(centred_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    tbl = re.search(r"<w:tbl>.*?</w:tbl>", xml, re.DOTALL).group()
    trs = re.findall(r"<w:tr>.*?</w:tr>", tbl, re.DOTALL)
    assert len(trs) == 2
    for tr in trs:
        tcs = re.findall(r"<w:tc>.*?</w:tc>", tr, re.DOTALL)
        assert len(tcs) == 2
        centred_cell, left_cell = tcs
        assert '<w:jc w:val="center"' in centred_cell
        assert '<w:jc w:val="center"' not in left_cell
        assert '<w:jc w:val="left"' in left_cell


def test_vertical_alignment_targets_the_right_cell(
        top_and_centred_table_pdf, tmp_path):
    """The vertical twin of `test_alignment_targets_the_right_cell` above.
    Presence or count -- what every existing `w:vAlign` assertion in this
    file checks -- proves an emitted value exists somewhere, never that
    it is the RIGHT value on the RIGHT cell: a `w:vAlign w:val="center"`
    written for every cell would satisfy a count, and hardcoding "top" for
    every cell would satisfy a bare `"<w:vAlign " in tc` presence check.

    Verified by hand against the three mutations this test must defeat:

    - `cell_vertical(lines, record["bbox"], size)` mutated to pass `None`
      for `size` -- every cell falls back to "top" (the unmeasurable-font
      branch), so the "center" cell below would read "top" and this test
      goes red.
    - `_CELL_V_ALIGN` with its values swapped (`{"top": "CENTER", "center":
      "TOP"}`) -- the two cells' emitted values trade places, and this
      test's "not the other value" assertions catch the swap even though
      every cell still carries *a* `w:vAlign`.
    - the vertical call given a bbox that is not the cell's own -- changes
      the above/below margins computed against the wrong box, which for
      this fixture's tall first row flips at least one verdict.

    `top_and_centred_table_pdf` draws a real 80pt-tall row against ~11pt
    text, with column 0's text hard against the top edge and column 1's
    text placed at the row's true vertical centre -- see the fixture's
    own docstring for why neither `centred_table_pdf` (fpdf2 centres
    every cell it draws) nor `spanned_table_pdf` (every one of its cells
    measures out to "center", by construction) can express this. This
    walks `<w:tbl>` -> `<w:tr>` -> `<w:tc>` in document order and pins
    each grid position in the first row to the vertical value its own
    text placement must carry.
    """
    import re
    import zipfile

    from dockit.convert import run
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(top_and_centred_table_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout",
              tmp_path / "o.docx")
    with zipfile.ZipFile(out) as zf:
        xml = zf.read("word/document.xml").decode()
    tbl = re.search(r"<w:tbl>.*?</w:tbl>", xml, re.DOTALL).group()
    trs = re.findall(r"<w:tr>.*?</w:tr>", tbl, re.DOTALL)
    assert len(trs) == 2
    tcs = re.findall(r"<w:tc>.*?</w:tc>", trs[0], re.DOTALL)
    assert len(tcs) == 2
    top_cell, centred_cell = tcs
    assert '<w:vAlign w:val="top"' in top_cell
    assert '<w:vAlign w:val="center"' not in top_cell
    assert '<w:vAlign w:val="center"' in centred_cell
    assert '<w:vAlign w:val="top"' not in centred_cell


def _line(*runs):
    """A line record from (text, [[x0, x1], ...]) pairs."""
    return {"block": "b1",
            "bbox": [runs[0][1][0][0], 100.0, runs[-1][1][-1][1], 112.0],
            "runs": [{"text": t, "words": w, "font": {"name": "X", "size": 10}}
                     for t, w in runs]}


def test_the_colon_x_comes_from_the_word_at_the_colons_index():
    from dockit.convert.docx_layout import line_colon_x

    line = _line(("PREDIKAT : SANGAT MEMUASKAN",
                  [[34.02, 86.21], [114.92, 117.52],
                   [128.98, 170.0], [172.5, 220.0]]))
    assert line_colon_x(line) == 114.92


def _colon_led_line(top, text, words):
    """One line of `tes6` page 2's biodata VALUE block, verbatim from the
    docpack (`p0002_b01`)."""
    return {"block": "b1",
            "bbox": [words[0][0], top, words[-1][1], top + 9.0],
            "runs": [{"text": text, "words": [list(w) for w in words],
                      "font": {"name": "Carlito", "size": 9.0}}]}


def _tes6_value_block_lines():
    return [
        _colon_led_line(24.00, "617/Faperta/AGI/Ad/2021",
                        [[474.27, 569.76]]),
        _colon_led_line(35.34, ": Mr. Joel Denesik PhD",
                        [[280.63, 283.13], [285.38, 298.38], [300.88, 315.63],
                         [317.63, 347.37], [349.37, 365.37]]),
        _colon_led_line(46.67, ": 1754201043",
                        [[280.63, 283.13], [285.38, 330.38]]),
        _colon_led_line(58.01, ": Eleanoraberg, 2 April 1993",
                        [[280.63, 283.13], [285.38, 335.86], [337.86, 342.61],
                         [344.61, 363.86], [365.86, 383.86]]),
        _colon_led_line(69.35, ":", [[280.63, 283.13]]),
        _colon_led_line(80.69, ": Efektivitas Penyuluhan Gizi",
                        [[280.63, 283.13], [286.30, 325.55], [327.55, 370.30],
                         [372.30, 388.04]]),
        _colon_led_line(92.03, "Terhadap Penurunan Berat",
                        [[286.30, 320.53], [322.53, 361.28], [363.28, 383.02]]),
        _colon_led_line(103.37, "Teknologi Indo Global",
                        [[286.30, 323.55], [325.55, 342.30], [344.30, 369.04]]),
        _colon_led_line(116.12, ": 29 Juni 2021",
                        [[280.63, 283.13], [285.38, 294.63], [296.63, 311.88],
                         [313.88, 331.88]]),
        _colon_led_line(127.46, ": Memuaskan",
                        [[280.63, 283.13], [285.38, 329.37]]),
    ]


TES6_VALUE_BLOCK_BBOX = [280.63, 24.0, 569.76, 136.46]
TES6_VALUE_COLUMN = [280.63, 569.78]


def test_a_colon_led_block_measures_its_value_column():
    """`tes6` page 2 prints the biodata's values as their own block: the
    colon is each line's FIRST token, so `line_colon_x` correctly refuses
    the block (no label, no key/value row) and it stays one paragraph.

    The column is the MINIMUM over the rows that can measure it -- 'Mr.',
    '1754201043', 'Eleanoraberg,', '29' and 'Memuaskan' all start at
    285.38, 'Efektivitas' at 286.30 -- the same minimum `_emit_kv_table`
    takes over its own rows.

    Catches: against the stashed source, `value_column_x` does not exist
    (AttributeError)."""
    lines = _tes6_value_block_lines()
    assert dl.line_colon_x(lines[1]) is None
    assert dl.value_column_x(lines) == 285.38


def test_an_ordinary_paragraph_has_no_value_column():
    """The guard the feature lives or dies by. One sentence beginning
    with a colon is a sentence; a block must be MOSTLY value lines."""
    lines = [
        _colon_led_line(100.0, ": lihat catatan di bawah",
                        [[70.0, 73.0], [75.0, 95.0], [97.0, 140.0],
                         [142.0, 150.0], [152.0, 180.0]]),
        _colon_led_line(112.0, "Prose yang tidak ada hubungannya",
                        [[70.0, 100.0], [102.0, 130.0], [132.0, 160.0],
                         [162.0, 190.0], [192.0, 240.0]]),
        _colon_led_line(124.0, "dengan kolom mana pun di halaman",
                        [[70.0, 100.0], [102.0, 130.0], [132.0, 160.0],
                         [162.0, 190.0], [192.0, 240.0]]),
    ]
    assert dl.value_column_x(lines) is None


def test_a_labelled_key_value_block_has_no_value_column():
    """A `label : value` grid is `kv_run_of`'s, and it reaches
    `_emit_kv_table`, never `_emit_paragraph`. No line of it leads with a
    colon, so this path declines it even when it is handed one."""
    lines = [_line(("Nama Mahasiswa : Mr. Joel Denesik PhD",
                    [[25.51, 70.0], [72.0, 105.0], [114.92, 117.52],
                     [120.0, 135.0], [137.0, 150.0], [152.0, 190.0],
                     [192.0, 210.0]]))]
    assert dl.line_colon_x(lines[0]) == 114.92
    assert dl.value_column_x(lines) is None


def test_a_wrapped_value_s_continuation_lines_get_a_hanging_tab():
    """The two continuation lines of the thesis title -- the only lines
    of `p0002_b01` with no colon of their own, both set at 286.30 -- are
    the ones that take a tab to the value column. The first line, the
    document number out at 474.27, is not one of them: `first_line_indent`
    already places it, and it is 188pt clear of the column.

    The stop is 4.75pt: the value column at 285.38 measured from the
    native right column's left edge at 280.63.

    Catches: against the stashed source this raises AttributeError; the
    rendered PDF put 'Terhadap' and 'Teknologi' at x 280.70 with the
    colons, 4.75pt left of 'Efektivitas' at 285.45 (measured with
    pdftotext -bbox on the corpus render before and after)."""
    lines = _tes6_value_block_lines()
    hanging = dl.hanging_value_lines("left", TES6_VALUE_BLOCK_BBOX, lines,
                                     TES6_VALUE_COLUMN)
    assert hanging == (4.75, {6, 7})


def test_a_centred_block_takes_no_hanging_tab():
    """A tab measures from the left edge, which is the one thing a
    centred or right-aligned paragraph is not placed by."""
    lines = _tes6_value_block_lines()
    for alignment in ("center", "right"):
        assert dl.hanging_value_lines(alignment, TES6_VALUE_BLOCK_BBOX, lines,
                                      TES6_VALUE_COLUMN) is None


def test_a_line_away_from_the_value_column_takes_no_hanging_tab():
    """Only a line ALREADY at the value column is hung on it. A line the
    source set somewhere else keeps where the source set it -- otherwise
    a tab would drag it across the page."""
    lines = _tes6_value_block_lines()[:6] + [
        _colon_led_line(92.03, "Terhadap Penurunan",
                        [[420.0, 455.0], [457.0, 495.0]])]
    assert dl.hanging_value_lines("left", TES6_VALUE_BLOCK_BBOX, lines,
                                  TES6_VALUE_COLUMN) is None


def test_the_emitted_paragraph_carries_the_stop_and_the_tab():
    """End of the wire: one `w:tabs` stop at the value column, and a tab
    run before each continuation line -- and before no other line."""
    from docx import Document as _Document
    from docx.oxml.ns import qn

    document = _Document()
    lines = _tes6_value_block_lines()
    block = {"id": "b1", "bbox": TES6_VALUE_BLOCK_BBOX, "role": "body",
             "text": "\n".join(line["runs"][0]["text"] for line in lines),
             "font": {"name": "Carlito", "size": 9.0}}
    paragraph = dl._emit_paragraph(document, block, lines,
                                   TES6_VALUE_COLUMN, None)
    stops = paragraph.paragraph_format.tab_stops
    assert [round(stop.position.pt, 2) for stop in stops] == [4.75]
    texts = [run.text for run in paragraph.runs]
    assert texts.count("\t") == 2
    assert texts[texts.index("\t") + 1].startswith("Terhadap")


def test_an_ordinary_paragraph_emits_no_tab_stop():
    """The feature is inert on prose: no `w:tabs`, no tab run."""
    from docx import Document as _Document

    document = _Document()
    lines = [_line(("Prose biasa tanpa kolom apa pun",
                    [[70.0, 100.0], [102.0, 130.0], [132.0, 160.0],
                     [162.0, 190.0], [192.0, 240.0]]))]
    block = {"id": "b1", "bbox": [70.0, 100.0, 240.0, 112.0], "role": "body",
             "text": "Prose biasa tanpa kolom apa pun",
             "font": {"name": "Carlito", "size": 9.0}}
    paragraph = dl._emit_paragraph(document, block, lines, [70.0, 500.0], None)
    assert list(paragraph.paragraph_format.tab_stops) == []
    assert "\t" not in "".join(run.text for run in paragraph.runs)


def test_a_font_change_mid_sentence_keeps_the_spaces_around_it():
    """A line is split into runs at every font change, and the space that
    separated the two words either side of it is stored in neither run.
    `tes2` page 2 came out "Media ElektronikFlipbook DiaryTerhadap" where
    the source has 2.22pt -- its own word gap -- on both sides.

    Catches: reading the separator off the text (there is none to read)
    instead of off the recorded positions."""
    from dockit.convert.docx_layout import run_lead_spaces

    line = {"runs": [
        {"text": "Melalui Media Elektronik",
         "words": [[254.42, 287.75], [289.97, 317.82], [320.04, 367.15]]},
        {"text": "Flipbook Diary",
         "words": [[369.37, 408.26], [410.37, 434.09]]},
        {"text": "Terhadap Penurunan Berat",
         "words": [[436.31, 480.88], [483.10, 534.31], [536.53, 561.56]]}]}
    assert run_lead_spaces(line) == ["", " ", " "]


def test_a_font_change_inside_a_word_gets_no_space():
    """Highlighting one letter splits a run mid-word. The tenths of a
    point that leaves is letter spacing, not a space, and inserting one
    would break the word in half."""
    from dockit.convert.docx_layout import run_lead_spaces

    line = {"runs": [
        {"text": "one two three",
         "words": [[10.0, 25.0], [27.2, 42.0], [44.2, 60.0]]},
        {"text": "X", "words": [[60.3, 66.0]]},
        {"text": "four five",
         "words": [[68.2, 84.0], [86.2, 100.0]]}]}
    assert run_lead_spaces(line) == ["", "", " "]


def test_no_separators_are_invented_when_the_geometry_is_untrustworthy():
    """One run whose `text` and `words` disagree makes every gap on the
    line unmeasurable, so the answer is no separators rather than some."""
    from dockit.convert.docx_layout import run_lead_spaces

    line = {"runs": [
        {"text": "one two three", "words": [[10.0, 25.0], [27.2, 42.0]]},
        {"text": "four", "words": [[68.2, 84.0]]}]}
    assert run_lead_spaces(line) == ["", ""]


def test_a_split_value_keeps_its_own_spacing_across_runs_and_wide_gaps():
    """The value side of `tes2`'s skripsi row spans three runs and the
    keterangan row has a wide gap inside one. Both used to be rebuilt as
    one " " per gap, welding the italic phrase to its neighbours and
    flattening the separation between the two graded entries.

    Catches: a leading separator surviving onto a side's FIRST piece,
    which would indent the cell's text by a space."""
    from dockit.convert.docx_layout import split_at_colon

    skripsi = {"runs": [
        {"text": "Judul Skripsi : Efektivitas Penyuluhan Gizi Melalui"
                 " Media Elektronik",
         "words": [[36.85, 62.94], [65.16, 96.37], [121.89, 124.63],
                   [127.56, 175.64], [177.86, 233.16], [235.38, 252.20],
                   [254.42, 287.75], [289.97, 317.82], [320.04, 367.15]],
         "font": {"name": "A"}},
        {"text": "Flipbook Diary",
         "words": [[369.37, 408.26], [410.37, 434.09]],
         "font": {"name": "B"}},
        {"text": "Terhadap Penurunan Berat",
         "words": [[436.31, 480.88], [483.10, 534.31], [536.53, 561.56]],
         "font": {"name": "A"}}]}
    label, value, _font = split_at_colon(skripsi)
    assert [piece["text"] for piece in label] == ["Judul Skripsi"]
    assert "".join(piece["text"] for piece in value) == (
        "Efektivitas Penyuluhan Gizi Melalui Media Elektronik"
        " Flipbook Diary Terhadap Penurunan Berat")

    keterangan = {"runs": [
        {"text": "Keterangan :A : Coba (4) B : Coba 2 (3)",
         "words": [[36.85, 90.45], [121.89, 133.48], [135.70, 138.44],
                   [140.66, 164.59], [166.81, 178.94], [187.83, 194.24],
                   [196.46, 199.20], [201.42, 225.35], [227.57, 233.04],
                   [235.26, 247.39]],
         "font": {"name": "A"}}]}
    _label, value, _font = split_at_colon(keterangan)
    assert "".join(piece["text"] for piece in value) == (
        "A : Coba (4)    B : Coba 2 (3)")


def test_a_deliberately_wide_gap_survives_as_more_than_one_space():
    """`tes2` page 2's summary line is laid out as two halves. Extraction
    writes one space per gap however wide it is, so "Total Mutu" arrived
    touching "131.00".

    The count is stated in the run's OWN spaces -- 12.29pt against a
    median gap of 2.22pt is five, floored -- rather than in points, so it
    still reads as separation once a wider substitute font renders it.

    Catches: reading the gap against an absolute width, and rounding up
    (5.5 rounds to 6, which over-draws a gap the wider font is already
    over-drawing)."""
    from dockit.convert.docx_layout import expand_wide_gaps

    run = {"text": "Jumlah SKS yang Lulus : 131.00 Total Mutu : 384",
           "words": [[36.85, 71.59], [73.81, 91.76], [93.98, 116.31],
                     [118.54, 143.21], [145.43, 148.17], [150.39, 180.47],
                     [192.76, 216.71], [218.94, 242.56], [244.79, 247.53],
                     [249.75, 266.15]]}
    assert expand_wide_gaps(run) == (
        "Jumlah SKS yang Lulus : 131.00     Total Mutu : 384")


def test_an_evenly_spaced_run_is_returned_untouched():
    """Ordinary prose must come out character-identical -- the rule fires
    on separation, not on the variation a justified line produces."""
    from dockit.convert.docx_layout import expand_wide_gaps

    run = {"text": "one two three four five",
           "words": [[10.0, 25.0], [27.4, 42.0], [44.1, 62.0],
                     [64.3, 80.0], [82.1, 96.0]]}
    assert expand_wide_gaps(run) == "one two three four five"


def test_a_run_too_short_to_have_a_median_gap_is_untouched():
    """Two gaps cannot establish what this run's normal gap is: with one
    of them wide, the median IS the wide one half the time. Below three
    gaps the answer is no measurement rather than a guess."""
    from dockit.convert.docx_layout import expand_wide_gaps

    run = {"text": "A B C", "words": [[10.0, 20.0], [50.0, 60.0],
                                      [62.2, 70.0]]}
    assert expand_wide_gaps(run) == "A B C"


def test_a_run_whose_text_and_words_disagree_is_untouched():
    """Same rule `_tokens_with_x` follows: a misaligned index reports one
    token's position for another, so the only safe answer is none."""
    from dockit.convert.docx_layout import expand_wide_gaps

    run = {"text": "one two three four five",
           "words": [[10.0, 25.0], [27.4, 42.0]]}
    assert expand_wide_gaps(run) == "one two three four five"


def test_kv_run_finds_the_rows_inside_a_mixed_block():
    """`tes2` page 2's block holds four different things in five lines:
    a summary line whose colon sits at 145.43 (genuinely NOT aligned
    with the others in the source), two key/value rows whose colons
    share 121.89, the second row's wrapped continuation, and a date
    pushed far right.

    The old `kv_column_of` answered None for the whole block, because it
    required EVERY key line to share one column -- so the two rows that
    DO line up were rendered as flowed prose, with their colons wherever
    the text happened to put them.

    A run is the contiguous slice that belongs to one colon column,
    continuations included. Everything outside it stays prose.

    Catches: swallowing the summary line (its colon is 23.5pt away), and
    swallowing the trailing date -- which has no colon at all and would
    otherwise read as a continuation, since it does start to the right
    of the value column."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    summary = _line(("Jumlah SKS yang Lulus : 131.00 Total Mutu : 384",
                     [[36.85, 71.59], [73.81, 91.76], [93.98, 116.31],
                      [118.54, 143.21], [145.43, 148.17], [150.39, 180.47],
                      [192.76, 216.71], [218.94, 242.56], [244.79, 247.53],
                      [249.75, 266.15]]))
    keterangan = _line(("Keterangan :A : Coba (4)",
                        [[36.85, 90.45], [121.89, 133.48], [135.70, 138.44],
                         [140.66, 164.59], [166.81, 178.94]]))
    judul = _line(("Judul Skripsi : Efektivitas Berat",
                   [[36.85, 62.94], [65.16, 96.37], [121.89, 124.63],
                    [127.56, 177.86], [536.53, 561.56]]))
    wrap = _line(("Badan pada Palembang",
                  [[127.56, 160.0], [162.0, 180.0], [182.0, 553.52]]))
    date = _line(("Pekanbaru,07 Oktober 2021",
                  [[368.23, 430.0], [432.0, 470.0], [472.0, 496.34]]))
    lines = [summary, keterangan, judul, wrap, date]

    columns = colon_columns({"b1": lines})
    assert [c["x"] for c in columns] == [121.89]
    run = kv_run_of(lines, columns)
    assert run is not None
    column, start, stop = run
    assert column["x"] == 121.89
    assert (start, stop) == (1, 4)


def test_kv_run_is_none_when_no_line_joins_a_column():
    """Prose with a stray colon must stay prose. `colon_columns` already
    refuses to build a column from one line, so there is nothing for a
    run to attach to."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    prose = _line(("the ratio was 3 : 1 last year",
                   [[36.85, 60.0], [62.0, 90.0], [92.0, 110.0],
                    [112.0, 118.0], [121.89, 124.63], [127.0, 133.0],
                    [135.0, 170.0], [172.0, 200.0]]))
    columns = colon_columns({"b1": [prose]})
    assert kv_run_of([prose], columns) is None


def test_a_colon_glued_to_its_value_is_still_the_label_colon():
    """`tes2` page 2, verbatim: extraction emits "Keterangan :A : Coba
    (4) ..." -- the label's colon and the value's first word arrive as
    ONE token, ":A", because the 2.93pt between them did not become a
    space. Testing `token == ":"` skipped it and took the NEXT bare
    colon, the one INSIDE the value at x=135.70, so this line reported a
    colon column 13.8pt away from "Judul Skripsi"'s. In the source both
    labels' colons sit at exactly 121.890118, which is the alignment the
    user asked for.

    A glued token's x0 IS the colon's x0, so nothing is estimated here.

    Catches: matching the bare token only."""
    from dockit.convert.docx_layout import line_colon_x

    line = _line(("Keterangan :A : Coba (4)",
                  [[36.85, 90.45], [121.89, 133.48], [135.70, 138.44],
                   [140.66, 164.59], [166.81, 178.94]]))
    assert line_colon_x(line) == 121.89


def test_a_glued_colon_reports_no_value_x_rather_than_guessing_one():
    """The value's own x is NOT recoverable from a glued token: ":A"
    carries one x0, the colon's. Answering with it would put the value
    column on top of the colon, and answering with the token's x1 would
    put it past the value's first character.

    None is the honest answer, and it costs nothing:
    `_emit_kv_table` takes the MINIMUM value x over the block's rows, so
    one row declining still leaves the column set by the rows that can
    measure it."""
    from dockit.convert.docx_layout import line_value_x

    glued = _line(("Keterangan :A : Coba",
                   [[36.85, 90.45], [121.89, 133.48], [135.70, 138.44],
                    [140.66, 164.59]]))
    assert line_value_x(glued) is None

    spaced = _line(("Judul Skripsi : Efektivitas",
                    [[36.85, 62.94], [65.16, 96.37], [121.89, 124.63],
                     [127.56, 177.86]]))
    assert line_value_x(spaced) == 127.56


def test_split_at_colon_moves_a_glued_remainder_to_the_value():
    """The colon is emitted as its own column, so a value glued to it
    must still reach the value side -- dropping the remainder would lose
    the "A" out of "A : Coba (4)" entirely."""
    from dockit.convert.docx_layout import split_at_colon

    line = _line(("Keterangan :A : Coba",
                  [[36.85, 90.45], [121.89, 133.48], [135.70, 138.44],
                   [140.66, 164.59]]))
    label, value, colon_font = split_at_colon(line)
    assert "".join(part["text"] for part in label).strip() == "Keterangan"
    assert "".join(part["text"] for part in value).strip() == "A : Coba"
    assert colon_font is not None


def test_a_colon_inside_the_value_does_not_move_the_column():
    """Only the FIRST colon counts. A value containing one -- a time, a
    ratio -- must not be mistaken for the column."""
    from dockit.convert.docx_layout import line_colon_x

    line = _line(("Waktu : pukul 09:30 WIB",
                  [[34.0, 70.0], [80.0, 82.6], [90.0, 120.0],
                   [125.0, 160.0], [165.0, 190.0]]))
    assert line_colon_x(line) == 80.0


def test_a_line_whose_first_token_is_the_colon_has_no_label():
    """No label means no key/value row, so no column membership."""
    from dockit.convert.docx_layout import line_colon_x

    line = _line((": orphaned", [[34.0, 36.6], [40.0, 90.0]]))
    assert line_colon_x(line) is None


def test_a_colon_embedded_in_a_token_is_not_the_column():
    """`09:30` CONTAINS a colon character but is not itself a `":"` token,
    so it must not be mistaken for the label/value separator. Only an
    exact `":"` token marks a column; a substring match would treat this
    label-with-no-real-colon line as if it had one."""
    from dockit.convert.docx_layout import line_colon_x

    line = _line(("Waktu 09:30 WIB",
                  [[34.0, 60.0], [65.0, 90.0], [95.0, 120.0]]))
    assert line_colon_x(line) is None


def test_a_line_with_no_colon_reports_none():
    from dockit.convert.docx_layout import line_colon_x

    assert line_colon_x(_line(("plain text", [[34.0, 60.0], [62.0, 90.0]]))) is None


def test_a_run_whose_text_and_words_disagree_is_declined_not_guessed():
    """A misaligned index would report another token's x, which is worse
    than reporting nothing. Reachable from a hand-built or older docpack."""
    from dockit.convert.docx_layout import line_colon_x

    line = _line(("A : B", [[34.0, 40.0], [50.0, 52.6]]))  # 3 tokens, 2 extents
    assert line_colon_x(line) is None


def test_the_colon_is_found_across_a_face_change():
    """`JUDUL SKRIPSI :` is bold and its title is not, so the colon sits in
    run 0 and the value in run 1. The scan must cross runs."""
    from dockit.convert.docx_layout import line_colon_x, line_value_x

    line = _line(("JUDUL SKRIPSI :",
                  [[34.02, 71.0], [73.5, 107.65], [112.74, 115.34]]),
                 ("TOKSISITAS AKUT", [[126.80, 200.0], [202.5, 240.0]]))
    assert line_colon_x(line) == 112.74
    assert line_value_x(line) == 126.80


def test_the_value_x_is_the_token_after_the_colon():
    from dockit.convert.docx_layout import line_value_x

    line = _line(("NIM : 202531116",
                  [[53.86, 77.36], [205.62, 208.25], [212.60, 260.0]]))
    assert line_value_x(line) == 212.60


def test_a_colon_with_nothing_after_it_has_no_value_x():
    from dockit.convert.docx_layout import line_value_x

    assert line_value_x(_line(("Label :", [[34.0, 60.0], [65.0, 67.6]]))) is None


def test_seven_identical_colons_form_one_column_at_their_own_x():
    """The reference transcript's biodata: colon x identical on all seven
    rows, so the median displaces nothing."""
    from dockit.convert.docx_layout import colon_columns

    lines = [_line((f"Label{i} : Value{i}",
                    [[53.86, 100.0], [205.62, 208.25], [212.60, 300.0]]))
             for i in range(7)]
    columns = colon_columns({"b1": lines})
    assert len(columns) == 1
    assert columns[0]["x"] == 205.62
    assert columns[0]["count"] == 7


def test_two_colons_two_points_apart_form_one_column_at_the_median():
    """JUDUL SKRIPSI at 112.74 and PREDIKAT at 114.92 -- 2.18pt apart, the
    whole of feedback item 8. The median displaces each by 1.09 rather than
    one of them by the full 2.18."""
    from dockit.convert.docx_layout import colon_columns

    skripsi = _line(("JUDUL SKRIPSI : X",
                     [[34.02, 71.0], [73.5, 107.65], [112.74, 115.34],
                      [126.80, 200.0]]))
    predikat = _line(("PREDIKAT : Y",
                      [[34.02, 86.21], [114.92, 117.52], [128.98, 200.0]]))
    columns = colon_columns({"b8": [skripsi], "b9": [predikat]})
    assert len(columns) == 1
    assert columns[0]["x"] == 113.83
    assert sorted(columns[0]["blocks"]) == ["b8", "b9"]


def test_two_distant_colons_stay_two_columns():
    """Biodata's 205.62 and the skripsi pair's ~113 are 92.88pt apart."""
    from dockit.convert.docx_layout import colon_columns

    near = [_line(("A : 1", [[34.0, 50.0], [112.74, 115.34], [126.8, 200.0]])),
            _line(("B : 2", [[34.0, 50.0], [114.92, 117.52], [128.9, 200.0]]))]
    far = [_line(("C : 3", [[53.9, 100.0], [205.62, 208.25], [212.6, 300.0]])),
           _line(("D : 4", [[53.9, 100.0], [205.62, 208.25], [212.6, 300.0]]))]
    columns = colon_columns({"b1": near, "b2": far})
    assert len(columns) == 2
    assert sorted(round(c["x"], 2) for c in columns) == [113.83, 205.62]


def test_a_single_colon_line_is_not_a_column():
    """One `label : value` line does not establish a columnar layout, and
    converting it alone would turn an ordinary sentence into a table."""
    from dockit.convert.docx_layout import colon_columns

    assert colon_columns({"b1": [_line(("A : 1",
        [[34.0, 50.0], [60.0, 62.6], [70.0, 120.0]]))]}) == []


def test_two_dangling_colons_do_not_make_a_column():
    """`tes10` page 1, verbatim. An ordinary three-line prose paragraph
    ends '... Ujian Seminar Proposal Mahasiswa :' with its colon at
    246.57, and an unrelated sentence two blocks down ends 'Oleh dosen
    penguji yang terdiri atas :' at 249.56. Nothing relates them but
    2.99pt, a hair inside the tolerance.

    Neither line has anything beside its colon, so neither is a
    `label : value` pair and the pair is not a column. Under the old
    count-only rule it was one, which tore the last line off its
    paragraph into a one-row grid and lost the colon entirely."""
    from dockit.convert.docx_layout import colon_columns

    prose = _line(("Ujian Seminar Proposal Mahasiswa :",
                   [[72.0, 108.3], [110.8, 158.9], [161.4, 214.6],
                    [217.1, 244.1], [246.57, 249.2]]))
    other = _line(("Oleh dosen penguji yang terdiri atas :",
                   [[75.0, 96.7], [99.2, 130.0], [132.5, 168.3],
                    [170.8, 195.0], [197.5, 226.0], [228.5, 247.1],
                    [249.56, 252.2]]))
    assert colon_columns({"b2": [prose], "b4": [other]}) == []


def test_a_dangling_colon_joins_a_column_a_real_pair_earns():
    """The other half of the rule. `tes10`'s 'Nama :' and 'NIM :' carry
    no value at all and still belong in the grid: their colons sit at
    exactly the 163.00 of 'Judul Penelitian : "xxxxxxxx"', which is the
    two-sided line that earns the column for all three."""
    from dockit.convert.docx_layout import colon_columns

    nama = _line(("Nama :", [[72.35, 101.4], [163.0, 165.6]]))
    nim = _line(("NIM :", [[72.35, 95.0], [163.0, 165.6]]))
    judul = _line(('Judul Penelitian : "xxxxxxxx"',
                   [[72.35, 103.4], [105.9, 160.5], [163.0, 165.6],
                    [193.9, 251.6]]))
    columns = colon_columns({"b3": [nama, nim], "b4": [judul]})
    assert len(columns) == 1
    assert columns[0]["x"] == 163.0
    assert columns[0]["count"] == 3
    assert columns[0]["blocks"] == ["b3", "b4"]


def test_a_value_glued_to_its_colon_still_earns_its_column():
    """`line_has_value` must not be spelled `line_value_x(line) is not
    None`. `tes2` page 2's 'Keterangan :A' fused the colon and the value
    into ONE token, so there is no measurable value x -- but there is
    plainly a value, and the column is real."""
    from dockit.convert.docx_layout import colon_columns, line_has_value

    glued = _line(("Keterangan :A", [[34.0, 90.0], [112.74, 118.0]]))
    assert line_has_value(glued) is True
    bare = _line(("Keterangan :", [[34.0, 90.0], [114.92, 117.5]]))
    assert line_has_value(bare) is False
    assert len(colon_columns({"b1": [glued], "b2": [bare]})) == 1


def test_a_value_less_key_value_block_still_prints_its_colons():
    """`tes10`'s 'Nama :' / 'NIM :' block has no value on any row, so
    every row's `line_value_x` is None. Defaulting the value column to
    the colon's own x made the colon cell ZERO points wide -- and a
    zero-wide cell does not clip its text, it never shows it. Both
    colons vanished from the render while the block's alignment looked
    perfect."""
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Pt

    from dockit.convert.docx_layout import _emit_kv_table

    document = Document()
    block = {"id": "b3", "bbox": [72.35, 183.03, 166.32, 208.83],
             "font": {"size": 12.0}}
    lines = [_line(("Nama :", [[72.35, 101.4], [163.0, 165.62]])),
             _line(("NIM :", [[72.35, 95.0], [163.0, 165.62]]))]
    lines[0]["bbox"] = [72.35, 183.03, 166.32, 195.03]
    lines[1]["bbox"] = [72.35, 196.83, 166.32, 208.83]
    _emit_kv_table(document, block, lines, 163.0, None, 72.0,
                   column_right_pt=523.5)

    table = document.tables[0]
    assert [c.text for c in table.rows[0].cells] == ["Nama", ":", ""]
    assert [c.text for c in table.rows[1].cells] == ["NIM", ":", ""]
    grid = table._tbl.xpath("./w:tblGrid/w:gridCol")
    colon_width = int(grid[1].get(qn("w:w")))
    assert colon_width > 0, (
        "the colon column is zero twips wide, so neither colon renders")
    assert colon_width >= Pt(1).twips


def test_key_value_rows_keep_the_source_s_row_pitch():
    """`holdout23`'s revision sheet: 'Judul : ……' at y 283.4 with a
    dotted continuation at 304.1, 'Bahasa dan Tata Tulis : ……' at 330.8
    with its own at 351.5, and so on -- rows 47.4pt apart whose lines
    sit at 1.5 pitches. Set at the block's one line pitch the rows came
    out 12pt short each, and the sheet's foot rose 35pt. Each row is at
    least as tall as the source's: the next key line's top less its own
    (the last row its own extent), on `w:trHeight` `atLeast`, so a
    reader's slightly taller line still grows the row."""
    from docx import Document
    from docx.enum.table import WD_ROW_HEIGHT_RULE

    from dockit.convert.docx_layout import _emit_kv_table

    document = Document()
    block = {"id": "b1", "bbox": [56.8, 283.4, 537.3, 363.5],
             "font": {"size": 12.0}}
    dots = "……………………"
    lines = [_line(("Judul :", [[56.8, 82.0], [86.0, 88.6]]), (dots, [[177.3, 537.3]])),
             _line((dots, [[177.3, 537.3]])),
             _line(("Bahasa :", [[56.8, 96.0], [100.0, 102.6]]), (dots, [[177.3, 536.5]])),
             _line((dots, [[177.3, 537.3]]))]
    for line, (top, bottom) in zip(lines, [(283.4, 295.4), (304.1, 316.1),
                                           (330.8, 342.8), (351.5, 363.5)]):
        line["bbox"][1], line["bbox"][3] = top, bottom
    _emit_kv_table(document, block, lines, 100.0, None, 56.8,
                   column_right_pt=538.0)

    rows = document.tables[0].rows
    assert len(rows) == 2
    assert rows[0].height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST
    assert rows[0].height.pt == pytest.approx(330.8 - 283.4, abs=0.1)
    assert rows[1].height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST
    assert rows[1].height.pt == pytest.approx(363.5 - 330.8, abs=0.1)
    # The cells are set at a line's natural pitch, not the 20.7pt the
    # dotted continuation stands under its key line: an exact 20.7pt
    # line puts the key line's ink 8.7pt under the row's top. The
    # continuation is its own paragraph and carries the rest of its
    # pitch as `space_before`.
    value = rows[0].cells[2]
    spacing = value.paragraphs[0].paragraph_format.line_spacing.pt
    assert spacing <= 12.0 * 1.3 + 0.01
    assert len(value.paragraphs) == 2
    assert value.paragraphs[1].paragraph_format.space_before.pt == pytest.approx(
        (304.1 - 283.4) - spacing, abs=0.1)


def test_cluster_membership_is_tested_against_the_clusters_first_member():
    """Four colons stepping 2.5pt apart span 7.5pt in total. Tested against
    the PREVIOUS member each, they would chain into one 7.5pt-wide cluster,
    which a 3.0pt tolerance must not permit. Asserted on the members'
    spread, which is the property the tolerance is supposed to bound --
    not on the cluster count, which a wrong implementation can also get
    right by accident."""
    from dockit.convert.docx_layout import KV_COLON_TOL, colon_columns

    lines = [_line((f"L{i} : V{i}",
                    [[34.0, 50.0], [100.0 + 2.5 * i, 102.6 + 2.5 * i],
                     [200.0, 260.0]]))
             for i in range(4)]
    columns = colon_columns({"b1": lines})
    assert columns, "four colon lines produced no column at all"
    for cluster in columns:
        spread = max(cluster["xs"]) - min(cluster["xs"])
        assert spread <= KV_COLON_TOL, (
            f"cluster at {cluster['x']} spans {spread}pt, over the "
            f"{KV_COLON_TOL}pt tolerance: membership chained off the "
            f"previous member instead of the first")


def test_a_run_stops_at_a_line_that_does_not_belong():
    """A block mixing columnar and non-columnar lines converts only the
    columnar part; the prose line ends the run rather than cancelling it."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    good = _line(("A : 1", [[34.0, 50.0], [112.74, 115.34], [126.8, 200.0]]))
    other = _line(("B : 2", [[34.0, 50.0], [114.92, 117.52], [128.9, 200.0]]))
    columns = colon_columns({"b1": [good], "b2": [other]})

    prose = _line(("just a sentence", [[34.0, 60.0], [62.0, 90.0], [92.0, 140.0]]))
    assert kv_run_of([good, prose], columns)[1:] == (0, 1)
    assert kv_run_of([good], columns)[1:] == (0, 1)


def test_a_run_does_not_span_two_different_columns():
    """Two lines each land in a genuine column, but not the SAME one. One
    grid cannot hold both, so the run keeps whichever is longer -- here
    each is one line, so the first."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    near = [_line(("A : 1", [[34.0, 50.0], [112.74, 115.34], [126.8, 200.0]])),
            _line(("B : 2", [[34.0, 50.0], [114.92, 117.52], [128.9, 200.0]]))]
    far = [_line(("C : 3", [[53.9, 100.0], [205.62, 208.25], [212.6, 300.0]])),
           _line(("D : 4", [[53.9, 100.0], [205.62, 208.25], [212.6, 300.0]]))]
    columns = colon_columns({"b1": near, "b2": far})
    assert len(columns) == 2

    column, start, stop = kv_run_of([near[0], far[0]], columns)
    assert (start, stop) == (0, 1)
    assert column["x"] == columns[0]["x"]


def test_a_continuation_line_stays_inside_the_run():
    """The wrapped thesis title has no colon and starts at the value x --
    that is a continuation, not a violation."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    key = _line(("JUDUL SKRIPSI : TOKSISITAS",
                 [[34.02, 71.0], [73.5, 107.65], [112.74, 115.34],
                  [126.80, 200.0]]))
    other = _line(("PREDIKAT : Y",
                   [[34.02, 86.21], [114.92, 117.52], [128.98, 200.0]]))
    columns = colon_columns({"b8": [key], "b9": [other]})
    wrap = _line(("PEPAYA JEPANG", [[126.80, 180.0], [182.5, 240.0]]))
    assert kv_run_of([key, wrap], columns)[1:] == (0, 2)


def test_a_line_left_of_the_value_column_is_not_a_continuation():
    """A no-colon line starting at the LABEL margin whose words run
    across the colon column is a different paragraph that happens to
    follow, not a row of the grid: 'prose' spans x 82-140 over a colon
    at 113.8, which no label cell could hold."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    key = _line(("A : 1", [[34.02, 60.0], [112.74, 115.34], [126.80, 200.0]]))
    other = _line(("B : 2", [[34.02, 60.0], [114.92, 117.52], [128.98, 200.0]]))
    columns = colon_columns({"b1": [key], "b2": [other]})
    at_label_margin = _line(("more prose", [[34.02, 80.0], [82.0, 140.0]]))
    assert kv_run_of([key, at_label_margin], columns)[1:] == (0, 1)


# --- Bilingual key/value rows (tes5) --------------------------------------
#
# `example_input/tes5.pdf` page 1, block p0001_b08, token x0-x1 as
# ingested: each Indonesian label sits over its italic English
# translation, the colon on the first line only, the translated value
# (when there is one) starting at the value x of the row above.
#
#     y197.7  Nama 36.9-56.1 | : 141.7-143.9 | Mr. Joel Denesik PhD 150.2-218.8
#     y209.0  Name 36.9-56.3
#     y265.7  Fakultas 36.9-63.7 | : 141.7 | Fakultas Pertanian 150.2-210.3
#     y277.0  Faculty 36.9-60.2 | FACULTY OF AGRICULTURE 150.2-237.5
#
# The right-hand block p0001_b09 has the same shape at label x 294.8,
# colon x 391.2, value x 399.7 ('Tanggal Lulus : 29 Juni 2021' over
# 'Date of Graduation  June 29, 2021').

def _tes5_italic(text, words):
    return {"text": text, "words": words,
            "font": {"name": "calibrii", "family": "calibrii", "size": 8.0,
                     "italic": True}}


def _tes5_lines():
    nama = _line(("Nama : Mr. Joel Denesik PhD",
                  [[36.9, 56.1], [141.7, 143.9], [150.2, 161.9],
                   [163.7, 176.3], [178.1, 203.8], [205.6, 218.8]]))
    name = _line(("Name", [[36.9, 56.3]]))
    name["runs"] = [_tes5_italic("Name", [[36.9, 56.3]])]
    fakultas = _line(("Fakultas : Fakultas Pertanian",
                      [[36.9, 63.7], [141.7, 143.9], [150.2, 177.1],
                       [178.9, 210.3]]))
    faculty = _line(("Faculty FACULTY OF AGRICULTURE",
                     [[36.9, 60.2], [150.2, 179.0], [180.8, 189.7],
                      [191.5, 237.5]]))
    faculty["runs"] = [_tes5_italic("Faculty FACULTY OF AGRICULTURE",
                                    [[36.9, 60.2], [150.2, 179.0],
                                     [180.8, 189.7], [191.5, 237.5]])]
    return nama, name, fakultas, faculty


def test_a_translation_under_its_label_continues_the_run():
    """'Name' has no colon and starts at the LABEL x, not the value x,
    and it ends 85pt short of the colon column: a second line of the
    label cell. The run must carry on through it to the next key line.

    Catches: ending the run at the first colonless line that does not
    start at the value x, which left tes5's biodata as one grid row
    followed by prose."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    nama, name, fakultas, faculty = _tes5_lines()
    columns = colon_columns({"b1": [nama, fakultas]})
    assert [c["x"] for c in columns] == [141.7]
    assert kv_run_of([nama, name, fakultas, faculty], columns)[1:] == (0, 4)


def test_a_translation_row_with_a_value_half_continues_the_run():
    """'Faculty  FACULTY OF AGRICULTURE': a label word ending at 60.2
    and value words from 150.2, the value x of the row above. Every word
    is in one cell or the other, so the row is dealt, not refused."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    nama, name, fakultas, faculty = _tes5_lines()
    columns = colon_columns({"b1": [nama, fakultas]})
    assert kv_run_of([fakultas, faculty], columns)[1:] == (0, 2)


def test_a_line_at_neither_x_still_ends_the_run():
    """tes2 page 2's date 'Pekanbaru,07 Oktober 2021' starts at x 368.2,
    neither the label x (36.85) nor the value x (127.56). The label rule
    must not loosen this: the date stays out of the grid."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    keterangan = _line(("Keterangan :A : Coba (4)",
                        [[36.85, 90.45], [121.89, 133.48], [135.70, 138.44],
                         [140.66, 164.59], [166.81, 178.94]]))
    judul = _line(("Judul Skripsi : Efektivitas Berat",
                   [[36.85, 62.94], [65.16, 96.37], [121.89, 124.63],
                    [127.56, 177.86], [536.53, 561.56]]))
    date = _line(("Pekanbaru,07 Oktober 2021",
                  [[368.23, 430.0], [432.0, 470.0], [472.0, 496.34]]))
    columns = colon_columns({"b1": [keterangan, judul]})
    assert kv_run_of([keterangan, judul, date], columns)[1:] == (0, 2)


def test_a_label_margin_line_crossing_the_colon_column_ends_the_run():
    """Starting at the label x is not enough: a word that runs across
    the colon column could not have been set in the label cell. Same
    geometry as tes5's row, with a sentence in place of the translation.

    Passes pre-fix too (the old rule refused every label-x line); it
    pins the guard on the new one."""
    from dockit.convert.docx_layout import colon_columns, kv_run_of

    nama, _name, fakultas, _faculty = _tes5_lines()
    columns = colon_columns({"b1": [nama, fakultas]})
    sentence = _line(("Catatan tambahan untuk mahasiswa ini",
                      [[36.9, 66.0], [68.0, 110.0], [112.0, 138.0],
                       [140.0, 190.0], [192.0, 205.0]]))
    assert kv_run_of([nama, sentence, fakultas], columns)[1:] == (0, 1)


def test_kv_rows_name_the_cell_each_continuation_belongs_to():
    """A continuation at the key line's own x is the LABEL cell's next
    line; one at the value x is the VALUE cell's."""
    from dockit.convert.docx_layout import _kv_rows

    nama, name, fakultas, faculty = _tes5_lines()
    wrap = _line(("PhD, SP", [[150.2, 170.0], [172.0, 185.0]]))
    rows = _kv_rows([nama, wrap, name, fakultas, faculty])
    assert [(k is nama, [(c, l is wrap or l is name) for c, l in conts])
            for k, conts in rows][0] == (True, [("value", True),
                                                ("label", True)])
    assert [c for c, _ in rows[1][1]] == ["label"]


def test_a_translation_row_splits_at_the_value_x_keeping_its_font():
    """'Faculty' goes left, 'FACULTY OF AGRICULTURE' right, both in the
    italic run's own font, and the right side does not start with the
    wide gap that separated the halves."""
    from dockit.convert.docx_layout import split_at_x

    _nama, _name, _fakultas, faculty = _tes5_lines()
    left, right = split_at_x(faculty, 150.2)
    assert [r["text"] for r in left] == ["Faculty"]
    assert [r["text"] for r in right] == ["FACULTY OF AGRICULTURE"]
    italic = faculty["runs"][0]["font"]
    assert all(r["font"] is italic for r in left + right)


def test_a_bilingual_row_is_emitted_into_the_cells_above_it():
    """The emitter's side of the same rows: 'Name' becomes the label
    cell's second line and the value cell keeps one line; 'Faculty'
    becomes a label second line AND 'FACULTY OF AGRICULTURE' the value
    cell's second line, italic on both.

    Catches (pre-fix): `_kv_rows` put every continuation in the value
    cell, so 'Name' rendered under 'Mr. Joel Denesik PhD' and the
    whole 'Faculty FACULTY OF AGRICULTURE' line under 'Fakultas
    Pertanian'."""
    from docx import Document

    from dockit.convert.docx_layout import _emit_kv_table

    nama, name, fakultas, faculty = _tes5_lines()
    lines = [nama, name, fakultas, faculty]
    block = {"id": "b1", "bbox": [36.9, 100.0, 237.5, 148.0],
             "font": {"name": "Calibri", "size": 8.0}}
    document = Document()
    _emit_kv_table(document, block, lines, 141.7, None, 25.5, 240.6, True)
    table = document.tables[0]
    assert len(table.rows) == 2
    first, second = table.rows
    assert first.cells[0].text == "Nama\nName"
    assert first.cells[2].text == "Mr. Joel Denesik PhD"
    assert second.cells[0].text == "Fakultas\nFaculty"
    assert second.cells[2].text == "Fakultas Pertanian\nFACULTY OF AGRICULTURE"
    translated = second.cells[2].paragraphs[0].runs[-1]
    assert translated.text == "FACULTY OF AGRICULTURE"
    assert translated.font.name == "calibrii"
    assert translated.font.italic is True
    assert first.cells[0].paragraphs[0].runs[-1].font.italic is True
    assert first.cells[2].paragraphs[0].runs[-1].font.italic is None


def test_the_runs_split_at_the_colon_keeping_each_sides_fonts():
    from dockit.convert.docx_layout import split_at_colon

    line = _line(("JUDUL SKRIPSI :",
                  [[34.02, 71.0], [73.5, 107.65], [112.74, 115.34]]),
                 ("TOKSISITAS AKUT", [[126.80, 200.0], [202.5, 240.0]]))
    label, value, colon_font = split_at_colon(line)
    assert "".join(r["text"] for r in label).strip() == "JUDUL SKRIPSI"
    assert "".join(r["text"] for r in value).strip() == "TOKSISITAS AKUT"
    assert colon_font is line["runs"][0]["font"]


def test_the_colon_is_dropped_from_both_sides_of_the_split():
    """It is emitted as the middle column's own text, so carrying it in
    either side would print it twice."""
    from dockit.convert.docx_layout import split_at_colon

    line = _line(("PREDIKAT : SANGAT",
                  [[34.02, 86.21], [114.92, 117.52], [128.98, 190.0]]))
    label, value, _ = split_at_colon(line)
    assert label and value, "a stub returning empty sides passes the colon checks vacuously"
    assert "".join(r["text"] for r in label).strip() == "PREDIKAT"
    assert "".join(r["text"] for r in value).strip() == "SANGAT"
    assert ":" not in "".join(r["text"] for r in label)
    assert ":" not in "".join(r["text"] for r in value)


def test_a_split_inside_one_run_keeps_that_runs_font_on_both_sides():
    """Biodata and PREDIKAT put label, colon and value in ONE run, so both
    sides must inherit that run's font rather than losing it."""
    from dockit.convert.docx_layout import split_at_colon

    line = _line(("Fakultas : Sains dan Teknologi",
                  [[53.86, 92.50], [205.62, 208.25], [212.60, 250.0],
                   [252.0, 275.0], [277.0, 340.0]]))
    label, value, colon_font = split_at_colon(line)
    font = line["runs"][0]["font"]
    assert all(r["font"] is font for r in label)
    assert all(r["font"] is font for r in value)
    assert colon_font is font


# --- Task 3: key/value blocks emitted as three-column tables -------------
#
# `key_value_pdf` (tests/fixtures.py) draws a 7-row biodata block whose
# colons all sit at one x, plus two single-row blocks (JUDUL SKRIPSI,
# PREDIKAT) whose colons sit 2.2pt apart in the source but form ONE shared
# column, one of them boxed far wider than its text and the other boxed
# only as wide as its content -- both boxes sharing the same left edge, as
# the reference document's own two boxes do. Probed via ingest before any
# assertion was written (see the task report for the printed colon x
# values, block bboxes and box bboxes this produced): block p0001_b02
# (biodata) forms its own colon_columns cluster at x=202.83, count=7;
# p0001_b03 (JUDUL SKRIPSI) and p0001_b04 (PREDIKAT) share one cluster at
# x=173.93 (median of 172.83 and 175.03), count=2 -- exactly the "shared
# column" shape item 8 needs. Document order puts biodata's table first,
# then JUDUL SKRIPSI's (boxed wide), then PREDIKAT's (boxed to content).
#
# Fix round 1 added a fourth block (p0001_b05, "Semester" -- reuses
# biodata's own colon cluster so colon_columns' "cluster of one is
# dropped" rule cannot drop it) plus a fifth, unrelated stray paragraph
# (p0001_b06, no colon at all) directly below it, both enclosed by a THIRD
# stroked box. That box therefore encloses two blocks, which is what
# actually exercises `to_docx_layout`'s `kv_box_indices` exclusion guard
# (see test_a_key_value_table_emits_no_new_unmatched_box_warning) -- the
# original two boxes each enclosed exactly one block, so the guard's
# removal was unobservable on this fixture until this addition. The
# "Semester" block becomes doc.tables[3]; the stray paragraph stays a
# plain paragraph (kv_run_of correctly refuses it, no colon at all).

def test_a_key_value_block_becomes_a_three_column_table(key_value_pdf, tmp_path):
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert doc.tables, "no table emitted"
    biodata = doc.tables[0]
    assert len(biodata.columns) == 3
    assert len(biodata.rows) == 7, "the fixture's biodata block has 7 rows"


def test_the_label_colon_and_value_land_in_their_own_cells(key_value_pdf, tmp_path):
    """Walked by grid position, not searched for. A whole-document search
    for ':' would be satisfied by the label cell carrying `NIM :`, which is
    exactly the bug this test exists to catch."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    row = doc.tables[0].rows[2]  # NIM is biodata's third row in this fixture
    assert row.cells[0].text.strip() == "NIM"
    assert row.cells[1].text.strip() == ":"
    assert row.cells[2].text.strip() == "202531116"
    assert ":" not in row.cells[0].text
    assert ":" not in row.cells[2].text


def test_the_colon_column_has_one_x_across_every_row(key_value_pdf, tmp_path):
    """Item 3's "the colons should be level".

    Read off the grid, because under `tblLayout` fixed the grid is what
    Word lays out to. One `tblGrid` per table means one colon x for every
    row *by construction* -- so the thing that can actually break this is a
    per-cell `tcW` disagreeing with the grid and overriding it. That is
    what gets asserted. `_emit_kv_table` writes no `tcW` at all, so the
    expected state is absence; asserting `tcPr.tcW.w == grid[0]` would
    raise `AttributeError` on a correct implementation.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    table = doc.tables[0]
    grid = [int(c.w) for c in table._tbl.tblGrid.gridCol_lst]
    assert len(grid) == 3, f"expected a 3-column grid, got {grid}"
    assert grid[0] > 0, "the label column has no width"
    for row_index, row in enumerate(table.rows):
        for col_index in range(3):
            tc_pr = row.cells[col_index]._tc.tcPr
            if tc_pr is None:
                continue
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                continue
            assert int(tc_w.get(qn("w:w"))) == grid[col_index], (
                f"row {row_index} col {col_index} overrides the grid: "
                f"{tc_w.get(qn('w:w'))} against {grid[col_index]}")


def test_the_unboxed_biodata_table_takes_its_own_measured_column_widths(
        key_value_pdf, tmp_path):
    """Fix round 1, Finding 4: only the two BOXED tables' widths were ever
    pinned to a number (`test_the_two_boxed_tables_take_their_boxes_widths`)
    -- biodata's own grid, the box-less `left`/`right` computation in
    `_emit_kv_table`, had no numeric check at all, only its shape (3x7) and
    cell text. Biodata is item 3 of the user's own feedback -- the colon
    column they actually asked for -- so it gets one here too.

    Expected widths are derived from the docpack's OWN measured geometry
    (colon_columns/kv_run_of/line_value_x on the ingested lines), not
    from literals chosen by hand: a hand-picked expectation would drift
    from whatever the fixture actually produces and pin nothing real, the
    same trap `centred_table_pdf` fell into for vertical alignment.

    The LABEL and COLON columns are pinned exactly -- together they are
    what puts the colon where the source puts it, which is the alignment
    the user asked for and the thing this test exists to protect.

    The VALUE column is pinned as a FLOOR, not an equality. Its measured
    width is only where the longest value happened to end; the source
    imposes no right-hand limit on a value at all. Reproducing that end
    as a hard cell width made the column wrap the moment a substituted
    font ran one point wider than the embedded subset it replaced --
    which is the normal case, and on `tes2` pushed a whole table onto
    another page. `_emit_kv_table` therefore extends an unboxed value
    column to the text column's own right edge; it must still never come
    out NARROWER than the text it was measured around.
    """
    from dockit.convert import run
    from dockit.convert.docx_layout import colon_columns, kv_run_of, line_value_x
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    blocks = pack.page_blocks(1)
    lines_by_block: dict[str, list[dict]] = {}
    for line in pack.page_lines(1):
        lines_by_block.setdefault(line["block"], []).append(line)
    columns = colon_columns(lines_by_block)

    # The first block (in document order) that resolves to a colon column
    # is biodata -- the same block `to_docx_layout` emits first, i.e.
    # `doc.tables[0]`. Found by the module's own recognition logic rather
    # than assumed by block id, so a fixture reshuffle cannot silently
    # point this test at the wrong block.
    biodata_block = biodata_lines = match = None
    for block in blocks:
        if block.get("role") == "table":
            continue
        lines = lines_by_block.get(block["id"], [])
        candidate = kv_run_of(lines, columns)
        if candidate is not None:
            column, start, stop = candidate
            biodata_block = block
            biodata_lines = lines[start:stop]
            match = column
            break
    assert biodata_block is not None, "no key/value block recognised at all"

    colon_x = match["x"]
    left = min(l["bbox"][0] for l in biodata_lines)
    right = max(l["bbox"][2] for l in biodata_lines)
    value_x = min(x for x in (line_value_x(l) for l in biodata_lines)
                  if x is not None)
    expected = [colon_x - left, value_x - colon_x, right - value_x]

    out = run(pack, "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    table = doc.tables[0]
    assert len(table.rows) == 7, "expected biodata's own 7-row table first"
    actual = [int(c.w) / 12700.0 for c in table._tbl.tblGrid.gridCol_lst]
    for index in (0, 1):
        got, want = actual[index], expected[index]
        assert abs(got - want) <= 0.1, (
            f"column {index}: {got}pt against measured {want}pt "
            f"(all columns: {actual} vs {expected})")
    assert actual[2] >= expected[2] - 0.1, (
        f"value column {actual[2]}pt is narrower than the {expected[2]}pt "
        f"of text it was measured around (all columns: {actual})")


def test_two_blocks_sharing_a_colon_column_emit_the_same_colon_x(key_value_pdf,
                                                                 tmp_path):
    """Item 8. The two lower blocks' colons differ in the source and must
    agree in the output."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert len(doc.tables) >= 3
    label_widths = [int(t._tbl.tblGrid.gridCol_lst[0].w)
                    for t in doc.tables[1:3]]
    assert label_widths[0] == label_widths[1], (
        f"colon columns disagree: {label_widths}")


def test_a_wrapped_value_stays_in_its_value_cell(key_value_pdf, tmp_path):
    """Item 6: a long value belongs beside its label, not below it. One
    cell holding both lines is what puts the continuation at the value
    column's left edge instead of the label margin."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    wrapped = [t for t in doc.tables
               if any("\n" in r.cells[2].text or len(r.cells[2].text) > 40
                      for r in t.rows)]
    assert wrapped, "no table carries a wrapped value"
    for table in wrapped:
        for row in table.rows:
            assert ":" not in row.cells[2].text


def test_a_boxed_key_value_block_gets_a_table_border_not_a_paragraph_border(
        key_value_pdf, tmp_path):
    """Item 5. A paragraph border spans the text column and can be neither
    the source box's width nor a content width; a table border is exactly
    as wide as its grid."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    xml = zipfile.ZipFile(str(out)).read("word/document.xml").decode()
    assert "<w:pBdr>" not in xml, "a paragraph border survived"
    doc = Document(str(out))
    boxed = doc.tables[1]
    last = len(boxed.rows) - 1
    for r, row in enumerate(boxed.rows):
        for c in range(3):
            tc_pr = row.cells[c]._tc.tcPr
            assert tc_pr is not None
            borders = tc_pr.find(qn("w:tcBorders"))
            drawn = ({child.tag.split("}")[1] for child in borders}
                     if borders is not None else set())
            # The box is one frame: only the cells on the grid's outer
            # edge draw that edge, and nothing is drawn between label,
            # colon and value (a divider the source never had).
            expected = set()
            if r == 0:
                expected.add("top")
            if r == last:
                expected.add("bottom")
            if c == 0:
                expected.add("start")
            if c == 2:
                expected.add("end")
            assert drawn == expected, (r, c, drawn, expected)


def test_a_grid_table_stands_at_its_own_x_not_the_section_margin(
        table_pdf, tmp_path):
    """`_emit_table` wrote no `tblInd`, so a grid rendered at the section's
    left margin. That coincides with the table's own x0 only while the
    table is the leftmost thing on the page; on holdout19 a masthead image
    sets the margin at 2.85pt and the transcript, measured from 42.8,
    rendered 40pt left of the source with its first column on the paper's
    edge. The indent is the table's x0 from the column origin, the same
    number `_emit_kv_table` already writes."""
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    section = doc.sections[0]
    grid = next(t for t in doc.tables
                if len(t.columns) == entry["cols"])
    tbl_ind = grid._tbl.tblPr.find(qn("w:tblInd"))
    assert tbl_ind is not None, "grid table carries no tblInd"
    want = entry["bbox"][0] - section.left_margin.pt
    assert abs(int(tbl_ind.get(qn("w:w"))) / 20.0 - want) <= 0.1


def test_a_left_aligned_cell_keeps_the_source_s_inset_from_its_rule():
    """With `tblCellMar` zeroed, a left-aligned cell's text sat flush on
    its rule. The inset is the ink's distance from the edge the text is
    aligned to, smallest over the lines; the unaligned edge gets none;
    centred text gets none; and it never takes more than leaves the
    widest line `FIT_MARGIN_PT` of the cell."""
    bbox = [70.9, 0.0, 212.6, 20.0]
    lines = [[76.4, 1.0, 190.0, 9.0], [76.4, 10.0, 150.0, 18.0]]
    assert dl._cell_insets(lines, bbox, "left") == (5.5, 0.0)
    assert dl._cell_insets(lines, bbox, "center") == (0.0, 0.0)
    right = [[100.0, 1.0, 208.1, 9.0]]
    assert dl._cell_insets(right, bbox, "right") == (0.0, 4.5)
    # The cap: a 2pt inset on a 139.4pt line in a 141.7pt cell keeps
    # only what leaves the line FIT_MARGIN_PT (0.5) of room -- 1.8; a line
    # that fills the cell gets none.
    close = [[72.9, 1.0, 212.3, 9.0]]
    assert dl._cell_insets(close, bbox, "left") == (1.8, 0.0)
    tight = [[71.0, 1.0, 212.5, 9.0]]
    assert dl._cell_insets(tight, bbox, "left") == (0.0, 0.0)
    assert dl._cell_insets([], bbox, "left") == (0.0, 0.0)


def test_the_two_boxed_tables_take_their_boxes_widths(key_value_pdf, tmp_path):
    """Item 5's actual content: one full-width, one content-width.

    python-docx's `gridCol.w` is not raw twips despite `ST_TwipsMeasure`
    parsing the XML attribute -- `CT_TblGridCol.w` returns a `Twips`
    instance, and `Twips` is a `Length` subclass whose `int()` is always
    EMU (see docx/shared.py: `Length.__new__` stores the EMU count, and
    `Twips.__new__` converts its twips argument to EMU before calling it).
    So `int(gridCol.w)` is EMU, 635 per twip / 12700 per point, not twips.
    Dividing that sum by 20 (the twips-per-point ratio) would be off by a
    factor of 635 -- confirmed by running it: the reference box's 555.59pt
    comes back as roughly 352780pt instead. Points are recovered by
    dividing the EMU sum by 12700 instead.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    boxes = pack.page_graphics(1)["boxes"]
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert len(doc.tables) >= 3, (
        "fewer than 3 tables -- the zip below would pass vacuously")
    for table, box in zip(doc.tables[1:3],
                          sorted(boxes, key=lambda b: b["bbox"][1])):
        emu = sum(int(c.w) for c in table._tbl.tblGrid.gridCol_lst)
        expected = box["bbox"][2] - box["bbox"][0]
        assert abs(emu / 12700.0 - expected) <= 0.1, (
            f"{emu} EMU = {emu / 12700.0}pt against box width {expected}")


def test_a_key_value_table_emits_no_new_unmatched_box_warning(key_value_pdf,
                                                              tmp_path):
    """A box drawn as a table border must be marked consumed, or the
    receipt warns that a box it DID draw "matched no block". The converter
    already emits one false warning of this family for the letterhead
    rule's second stroke; this must not add a second.

    `key_value_pdf`'s third box encloses TWO blocks: a key/value line
    ('Semester : Genap 2024', reusing biodata's colon column) and a stray
    paragraph. Under `kv_box_for` that box is NOT the key/value line's
    own -- a box around several blocks is `classify_decorations`'s
    `box_group`, recorded and not drawn -- so the receipt must say so
    ("1 box(es) enclose multiple blocks") and must NOT count it, or the
    two single-block boxes that ARE drawn, as "matched no block". The
    'Semester' table itself is borderless; 'JUDUL SKRIPSI' keeps its
    border.

    Catches: pre-`kv_box_for`, the third box was claimed for the
    'Semester' table (its cells carried `w:tcBorders`) and no box_group
    warning was raised -- observed by running against the stashed source.
    """
    import warnings as warnings_mod

    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    with warnings_mod.catch_warnings(record=True) as caught:
        warnings_mod.simplefilter("always")
        out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    box_messages = [str(w.message) for w in caught
                    if "box(es)" in str(w.message)]
    assert len(box_messages) == 1, box_messages
    assert "0 box(es) matched no block" in box_messages[0]
    assert "1 box(es) enclose multiple blocks" in box_messages[0]

    doc = Document(str(out))

    def bordered(table):
        return any(cell._tc.tcPr is not None
                   and cell._tc.tcPr.find(qn("w:tcBorders")) is not None
                   for row in table.rows for cell in row.cells)

    by_text = {table.rows[0].cells[0].text.strip(): table for table in doc.tables}
    assert bordered(by_text["JUDUL SKRIPSI"])
    assert bordered(by_text["PREDIKAT"])
    assert not bordered(by_text["Semester"])


def test_kv_box_for_takes_only_a_box_that_encloses_the_block_alone():
    """`tes6` page 2: the page frame 22.7..572.6 x 34.0..347.2 encloses
    the 'Ditetapkan di' key/value block at 345.8..470.5 x 218.2..249.8
    AND six other blocks, so it is nobody's box. A frame around that
    block alone is."""
    kv = {"id": "kv", "bbox": [345.8, 218.2, 470.5, 249.8]}
    other = {"id": "other", "bbox": [31.2, 240.8, 82.4, 249.8]}
    frame = {"bbox": [22.7, 34.0, 572.6, 347.2], "stroke": True, "width": 0.6}
    own = {"bbox": [340.0, 214.0, 480.0, 254.0], "stroke": True, "width": 0.6}
    unstroked = {"bbox": [340.0, 214.0, 480.0, 254.0], "stroke": False}
    assert dl.kv_box_for(kv, [kv, other], [frame]) is None
    assert dl.kv_box_for(kv, [kv, other], [unstroked, own]) == (1, own)
    assert dl.kv_box_for(kv, [kv, other], [frame, own]) == (1, own)
    assert dl.kv_box_for(kv, [kv], [frame]) == (0, frame)


def test_a_key_value_block_inside_the_page_frame_is_borderless(tmp_path):
    """`tes6` page 2, reduced to the frame, the 'Ditetapkan di' block and
    'Ketua Jurusan' beside it. Before `kv_box_for` the frame -- the only
    stroked box on the page -- became the block's box and its three
    columns were drawn with cell borders the source never had (measured
    on the rendered PDF: six strokes around 'Ditetapkan', none in the
    source). Now the table is borderless and its grid starts at the
    label's own x, 345.8."""
    from docx.oxml.ns import qn

    from dockit.docpack import DocPack

    kv = _fidelity_block("kv", (345.8, 218.2, 470.5, 249.8),
                         "Ditetapkan di : Pekanbaru\nTanggal : 7 Oktober 2021")
    other = _fidelity_block("other", (31.2, 240.8, 82.4, 249.8), "Ketua Jurusan")
    lines = [
        {"block": "kv", "bbox": [345.8, 218.2, 449.0, 227.2],
         "runs": [{"text": "Ditetapkan di : Pekanbaru",
                   "words": [[345.8, 385.3], [387.0, 394.0], [402.7, 405.5],
                             [411.0, 449.0]],
                   "font": {"name": "Carlito", "size": 9.0}}]},
        {"block": "kv", "bbox": [345.8, 229.5, 470.5, 238.5],
         "runs": [{"text": "Tanggal : 7 Oktober 2021",
                   "words": [[345.8, 375.0], [402.7, 405.5], [411.0, 415.5],
                             [417.8, 448.0], [450.0, 470.5]],
                   "font": {"name": "Carlito", "size": 9.0}}]},
        _fidelity_line("other", other["bbox"], other["text"]),
    ]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.3, "height": 841.9,
                    "blocks": [kv, other], "lines": lines}])
    pack.write_page_graphics(1, {
        "rules": [],
        "boxes": [{"bbox": [22.7, 34.0, 572.6, 347.2], "width": 0.6,
                   "stroke": True, "fill": None}]})

    document = Document(str(dl.to_docx_layout(
        DocPack.open(tmp_path / "manual-dp"), tmp_path / "frame.docx")))

    grids = [table for table in document.tables
             if any("Ditetapkan" in cell.text for row in table.rows
                    for cell in row.cells)]
    assert len(grids) == 1, "the block must be a key/value table"
    table = grids[0]
    assert all(cell._tc.tcPr is None
               or cell._tc.tcPr.find(qn("w:tcBorders")) is None
               for row in table.rows for cell in row.cells)
    assert "<w:tblBorders" not in table._tbl.xml


def test_a_block_with_no_colon_column_is_still_a_paragraph(text_pdf, tmp_path):
    """The feature must be inert on a document that has no key/value
    layout. `text_pdf` has none, so its output must be unchanged."""
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(text_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    assert not doc.tables
    assert "Quarterly Operations Review" in "\n".join(
        p.text for p in doc.paragraphs)


def test_a_page_with_no_word_geometry_recognises_nothing(key_value_pdf, tmp_path):
    """Spec §9's OCR risk, made reachable without an OCR engine: strip
    `words` from the lines sidecar and the feature must go quiet rather
    than crash or guess. This is the state every scanned page is in, so
    the behaviour needs pinning even though no scan fixture exercises it.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    path = tmp_path / "dp" / "pages" / "0001.lines.json"
    lines = json.loads(path.read_text())
    for line in lines:
        for run_spec in line["runs"]:
            run_spec.pop("words", None)
    path.write_text(json.dumps(lines))

    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    # The two boxes the key/value tables would have claimed still enclose
    # one block each, so `_emit_boxed_paragraph` draws them as one-cell
    # frames around the fallback paragraphs; a three-column table is what
    # recognition would have produced.
    assert not [table for table in doc.tables if len(table.columns) != 1], (
        "recognised a key/value block with no word geometry")
    cell_paragraphs = [paragraph for table in doc.tables
                       for paragraph in table.rows[0].cells[0].paragraphs]
    assert "ADELIA WULANDARI" in "\n".join(
        p.text for p in list(doc.paragraphs) + cell_paragraphs), (
        "content was dropped rather than falling back to a paragraph")


# --- Task 4: acceptance on the real reference document --------------------
#
# `file_input/tes.pdf` is the actual document the whole feature was designed
# against (spec 2026-09-07-key-value-blocks-design.md §§2-6), now committed
# to the repo. Measured independently of the plan/spec's own figures on this
# branch at commit d330d95: 4 tables, in document order biodata (7x3), the
# unrelated MK table (34x12, untouched by this feature), JUDUL SKRIPSI
# (1x3), PREDIKAT (1x3) -- exactly the three new tables success criteria 1
# and 2 call for, plus the one table that predates this feature. This test
# does not assert exact grid twips: those depend on ingest's own float
# measurements of the source PDF and would make this test a second copy of
# the acceptance script (see the task-4 report for that measurement, and for
# why the spec's own 555.59pt/208.99pt figures differ from the emitted
# 555.55pt/209.00pt by a twip or two of rounding, not a defect). What is
# pinned here is the shape a recognition regression would silently change:
# the table count, each table's row/column count, and -- item 8's own
# criterion -- that the two boxed tables' first columns (which run from the
# table's own left edge up to the shared colon x) report the same width as
# each other.
def test_the_reference_document_recognises_all_three_key_value_regions(tmp_path):
    from pathlib import Path

    from dockit.convert import run
    from dockit.docpack import DocPack

    reference_pdf = _reference_pdf()
    ingest(reference_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))

    # The transcript's grade table arrives as the two 6-column panels it
    # was printed as -- 31 courses on the left, 26 plus two summary rows
    # on the right, each over its own two header rows. It used to be one
    # 34-row 12-column table: lattice welds panels that share a border,
    # and the union of both panels' row bands invented rows that are in
    # neither printed list. See ingest/tables.py._split_repeated_panels.
    # The two transcript halves are the cells of one 1x2 row.
    shapes = [(len(t.rows), len(t.columns)) for t in _all_tables(doc)]
    assert shapes == [(7, 3), (1, 2), (33, 6), (30, 6), (1, 3), (1, 3)], (
        f"unexpected table shapes: {shapes}")

    judul_skripsi, predikat = _all_tables(doc)[4], _all_tables(doc)[5]
    judul_first_col = judul_skripsi._tbl.tblGrid.gridCol_lst[0].w
    predikat_first_col = predikat._tbl.tblGrid.gridCol_lst[0].w
    assert judul_first_col == predikat_first_col, (
        "JUDUL SKRIPSI and PREDIKAT do not share a colon-column x: "
        f"{judul_first_col} != {predikat_first_col}")


# --- Final review fix round: M1, L3, L4 -----------------------------------
#
# `key_value_pdf`'s heading now sits at x=15, left of every stroked box on
# the page (all at x=30) -- otherwise a boxed table's `w:tblInd` (computed
# as `left - section.left_margin`, clamped at zero) would be clamped for
# any box whose x0 sits left of the page's text-derived margin, masking
# the M1 fix for exactly the pair the test below needs to compare cleanly.
# PREDIKAT's label and colon are now bold (value stays regular), which is
# what makes L4's test possible: every other key/value line in this
# fixture is regular weight.

def test_two_blocks_sharing_a_colon_column_land_at_the_same_absolute_x(
        key_value_pdf, tmp_path):
    """Final review finding M1.

    Biodata (no box, so `left` is its own text x0) and the fixture's
    "Semester" row (boxed, so `left` is the box's x0) share ONE
    `colon_columns` cluster in the source -- both colons sit at 202.83 --
    but the two blocks have DIFFERENT `left` values. Before `w:tblInd` was
    emitted, every table rendered flush with `section.left_margin`
    regardless of `left`, so these two colons landed 22.85pt apart despite
    the recognition layer correctly putting both blocks in one column.

    A width-only assertion cannot see this: `_set_grid_widths` measures
    each column relative to its OWN table's `left`, so two tables can
    report identical-looking relative widths while their absolute
    positions on the page disagree completely. What has to be checked is
    the colon's ABSOLUTE x -- `tblInd + first column width` -- which is
    exactly the distinction fourteen existing width-only assertions on
    this branch could not make.
    """
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    left_margin_pt = doc.sections[0].left_margin.pt

    biodata, semester = doc.tables[0], doc.tables[3]
    assert biodata.rows[0].cells[0].text.strip() == "Diberikan Kepada"
    assert semester.rows[0].cells[0].text.strip() == "Semester"

    def absolute_colon_x(table) -> float:
        tbl_ind = table._tbl.tblPr.find(qn("w:tblInd"))
        indent_tw = int(tbl_ind.get(qn("w:w"))) if tbl_ind is not None else 0
        first_col_tw = int(table._tbl.tblGrid.gridCol_lst[0].get(qn("w:w")))
        return left_margin_pt + (indent_tw + first_col_tw) / 20.0

    biodata_x = absolute_colon_x(biodata)
    semester_x = absolute_colon_x(semester)
    assert abs(biodata_x - semester_x) <= 0.1, (
        f"colons at {biodata_x}pt and {semester_x}pt disagree despite "
        "sharing one source colon column")


def test_every_key_value_cell_pins_its_own_spacing(key_value_pdf, tmp_path):
    """A cell paragraph that emits no `pPr` inherits Word's document
    default, `<w:spacing w:after="200" w:line="276" w:lineRule="auto"/>`
    -- 10pt after every paragraph and 1.15x line spacing. That rendered
    the reference document's biodata rows at roughly 23.8pt against a
    source pitch of 14.15pt, which the user reported as the rows being
    too far apart.

    Asserted on EVERY cell of every row, including the colon column, and
    on the presence of all three properties. A row is only as tight as
    its loosest cell: leaving `space_after` on the colon or value cell
    alone would hold the whole row open no matter what the label cell
    says, so an assertion that sampled one column per row would pass
    against a half-fixed emitter.
    """
    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))

    kv_tables = [t for t in doc.tables if len(t.columns) == 3]
    assert kv_tables, "no key/value table emitted"
    for table_index, table in enumerate(kv_tables):
        for row_index, row in enumerate(table.rows):
            for col_index in range(3):
                where = f"table {table_index} row {row_index} col {col_index}"
                para = row.cells[col_index].paragraphs[0]
                p_pr = para._p.pPr
                assert p_pr is not None, f"{where}: no pPr at all"
                spacing = p_pr.find(qn("w:spacing"))
                assert spacing is not None, f"{where}: no w:spacing"
                assert spacing.get(qn("w:after")) == "0", (
                    f"{where}: space_after is "
                    f"{spacing.get(qn('w:after'))}, not 0 -- Word's 200 "
                    "twip default adds 10pt to the row")
                assert spacing.get(qn("w:before")) == "0", (
                    f"{where}: space_before is "
                    f"{spacing.get(qn('w:before'))}, not 0")
                assert spacing.get(qn("w:line")) is not None, (
                    f"{where}: no w:line, so Word's 1.15x default stands")


def test_the_biodata_rows_take_the_sources_own_line_pitch(key_value_pdf,
                                                          tmp_path):
    """The spacing pinned above must be the SOURCE's pitch, not merely
    some value. Computed from the docpack's own line tops and font size
    rather than a literal, so the test measures the same thing the
    emitter does and cannot drift from the fixture.

    Asserts `lineRule="exact"`, not `"auto"`: under `"auto"` Word and
    LibreOffice scale against the font's own natural single-line metric
    (typically 10-20% taller than its nominal size), so a multiple
    computed from `measured_pitch / font_size` renders taller than
    `measured_pitch` -- confirmed on `tes4`/ijazah1, where this pushed a
    whole trailing block onto a second page even though every source
    bbox fit on one (see `line_spacing_value`'s docstring). Under
    `"exact"`, `w:line` is in twentieths of a point, so `Pt(measured_pitch)`
    is `round(pitch * 20)` -- literal points, not scaled at all.
    """
    import statistics

    from docx.oxml.ns import qn

    from dockit.convert import run
    from dockit.docpack import DocPack

    pack_dir = tmp_path / "dp"
    ingest(key_value_pdf, pack_dir)
    pack = DocPack.open(pack_dir)

    blocks = {b["id"]: b for b in pack.page_blocks(1)}
    by_block: dict[str, list[dict]] = {}
    for line in pack.page_lines(1):
        by_block.setdefault(line["block"], []).append(line)

    biodata_id, biodata_lines = max(by_block.items(), key=lambda kv: len(kv[1]))
    assert len(biodata_lines) >= 3, (
        f"expected the biodata block to be the many-lined one, got "
        f"{len(biodata_lines)} lines")
    tops = sorted(line["bbox"][1] for line in biodata_lines)
    pitch = statistics.median(
        [tops[i] - tops[i - 1] for i in range(1, len(tops))])
    size = float((blocks[biodata_id].get("font") or {})["size"])
    ratio = round(pitch / size, 3)
    expected = round(ratio * size * 20)

    out = run(pack, "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    biodata = next(t for t in doc.tables
                   if len(t.columns) == 3 and len(t.rows) == len(biodata_lines))
    for row_index, row in enumerate(biodata.rows):
        for col_index in range(3):
            spacing = row.cells[col_index].paragraphs[0]._p.pPr.find(
                qn("w:spacing"))
            assert spacing.get(qn("w:lineRule")) == "exact", (
                f"row {row_index} col {col_index}: lineRule is "
                f"{spacing.get(qn('w:lineRule'))!r}, expected 'exact'")
            assert int(spacing.get(qn("w:line"))) == expected, (
                f"row {row_index} col {col_index}: w:line is "
                f"{spacing.get(qn('w:line'))}, expected {expected} "
                f"(source pitch {pitch}pt over font {size}pt)")


def test_a_left_edge_inside_the_page_margin_clamps_the_indent_to_zero():
    """`max(0.0, indent_pt)` in `_set_table_indent`, which the scoped
    re-review of finding M1 found untested -- removing the clamp left the
    whole 213-test targeted suite green.

    This is not a defensive branch: it is reached on the reference
    document itself, and understanding why matters. `to_docx_layout`
    derives the section margin from blocks and IMAGES only -- boxes are
    not in that union -- so a stroked box drawn a fraction left of every
    block on the page yields `left < section.left_margin` and a negative
    difference. On `file_input/tes.pdf` the two boxed regions sit at
    x0 31.18 against a 31.20pt margin, so their indent computes to
    -0.02pt and clamps. Their emitted `tblInd` of 0 is this clamp firing,
    NOT the two values coinciding.

    Asserted as a direct unit call rather than through a fixture: a PDF
    whose box sits left of every block AND whose colons still cluster is
    a lot of machinery to arrange for one `max()`, and the arrangement
    would be the thing under test rather than the clamp.
    """
    from docx import Document as _Document
    from docx.oxml.ns import qn

    from dockit.convert.docx_layout import _set_table_indent

    for indent_pt in (-0.02, -22.66, -0.0001):
        table = _Document().add_table(rows=1, cols=1)
        _set_table_indent(table, indent_pt)
        tbl_ind = table._tbl.tblPr.find(qn("w:tblInd"))
        assert tbl_ind is not None, (
            f"no w:tblInd emitted for {indent_pt}pt")
        assert int(tbl_ind.get(qn("w:w"))) == 0, (
            f"{indent_pt}pt emitted {tbl_ind.get(qn('w:w'))} twips; a "
            "negative tblInd is not what a left edge inside the margin "
            "means, and Word does not treat one consistently")

    # And the clamp must not swallow a real positive indent.
    table = _Document().add_table(rows=1, cols=1)
    _set_table_indent(table, 22.65)
    tbl_ind = table._tbl.tblPr.find(qn("w:tblInd"))
    assert int(tbl_ind.get(qn("w:w"))) == 453, (
        f"22.65pt should emit 453 twips, got {tbl_ind.get(qn('w:w'))}")


def test_the_boxed_labels_own_left_indent_is_emitted(key_value_pdf, tmp_path):
    """Final review finding L3. Mutation `if inset > 0:` -> `if False:`
    left 155 tests green: nothing pinned the label cell's own `w:ind`, the
    inset `_emit_kv_table`'s own docstring argues for at length -- without
    it a boxed block's label text would sit flush against the border the
    source draws to its left. Expected inset is measured from the
    docpack's own geometry (the label block's x0 minus its enclosing box's
    x0), not a literal, for the same reason Finding 4's biodata-width test
    used measured geometry.
    """
    from dockit.convert import run
    from dockit.convert.docx_layout import _encloses
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    blocks = pack.page_blocks(1)
    lines_by_block: dict[str, list[dict]] = {}
    for line in pack.page_lines(1):
        lines_by_block.setdefault(line["block"], []).append(line)
    graphics = pack.page_graphics(1)

    target_block = None
    for candidate in blocks:
        lines = lines_by_block.get(candidate["id"], [])
        if any("JUDUL SKRIPSI" in (run_spec.get("text") or "")
               for line in lines for run_spec in line.get("runs") or []):
            target_block = candidate
            break
    assert target_block is not None, "JUDUL SKRIPSI block not found in docpack"
    box = next(b for b in graphics["boxes"]
              if b.get("stroke") and _encloses(b["bbox"], target_block["bbox"]))
    expected_inset = target_block["bbox"][0] - box["bbox"][0]
    assert expected_inset > 0, "fixture no longer exercises a positive inset"

    out = run(pack, "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))
    judul_skripsi = doc.tables[1]
    assert judul_skripsi.rows[0].cells[0].text.strip() == "JUDUL SKRIPSI"
    left_indent = judul_skripsi.rows[0].cells[0].paragraphs[0].paragraph_format.left_indent
    actual_inset = left_indent.pt if left_indent is not None else 0.0
    assert abs(actual_inset - expected_inset) <= 0.1, (
        f"label indent {actual_inset}pt against measured {expected_inset}pt")


def test_the_emitted_colons_bold_state_matches_their_source_label(
        key_value_pdf, tmp_path):
    """Final review finding L4. Mutation
    (`_apply_font(cells[1].paragraphs[0].add_run(":"), colon_font)` ->
    `..., None`) left 155 tests green because every key/value line in this
    fixture was regular weight -- `split_at_colon`'s `colon_font` was
    unit-tested, but nothing pinned that `_emit_kv_table` actually passes
    it through to the emitted colon run. PREDIKAT's label and colon are
    now bold in the fixture specifically to make this observable, both
    ways: PREDIKAT's colon must carry bold, and biodata's -- regular
    weight throughout -- must not.
    """
    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(key_value_pdf, tmp_path / "dp")
    out = run(DocPack.open(tmp_path / "dp"), "docx-layout", tmp_path / "o.docx")
    doc = Document(str(out))

    predikat = doc.tables[2]
    assert predikat.rows[0].cells[0].text.strip() == "PREDIKAT"
    bold_colon_run = predikat.rows[0].cells[1].paragraphs[0].runs[0]
    assert bold_colon_run.text == ":"
    assert bold_colon_run.font.bold is True, (
        "PREDIKAT's colon should carry the label's bold weight")

    biodata = doc.tables[0]
    assert biodata.rows[0].cells[0].text.strip() == "Diberikan Kepada"
    plain_colon_run = biodata.rows[0].cells[1].paragraphs[0].runs[0]
    assert plain_colon_run.text == ":"
    assert not plain_colon_run.font.bold, (
        "biodata's colon should stay regular weight, not inherit PREDIKAT's bold")


def _fidelity_line(block_id, bbox, text):
    words = text.split()
    step = (bbox[2] - bbox[0]) / max(1, len(words))
    return {
        "block": block_id,
        "bbox": list(bbox),
        "runs": [{
            "text": text,
            "words": [[bbox[0] + i * step, bbox[0] + (i + 1) * step]
                      for i in range(len(words))],
            "font": {"name": "Times New Roman", "size": 10.0},
        }],
    }


def _fidelity_block(block_id, bbox, text, role="body", **extra):
    return {"id": block_id, "bbox": list(bbox), "text": text, "role": role,
            "font": {"name": "Times New Roman", "size": 10.0}, **extra}


def _manual_fidelity_pack(tmp_path, pages, tables=()):
    from dockit.docpack import DOCPACK_VERSION, DocPack

    pack = DocPack.create(tmp_path / "manual-dp")
    page_index = []
    for page in pages:
        number = page["n"]
        blocks = page.get("blocks", [])
        pack.write_page(number, "\n".join(b.get("text", "") for b in blocks), blocks)
        pack.write_page_lines(number, page.get("lines", []))
        page_index.append({"n": number,
                           "width": page.get("width", 200.0),
                           "height": page.get("height", 140.0),
                           "ocr_conf": page.get("ocr_conf"),
                           "est_tokens": 0})
    table_index = []
    for table in tables:
        pack.write_table(table["id"], table["rows"])
        if table.get("cells") is not None:
            pack.write_table_cells(table["id"], table["cells"])
        table_index.append({k: v for k, v in table.items()
                            if k not in {"rows", "cells"}})
    pack.write_manifest({"version": DOCPACK_VERSION, "source": "manual.pdf",
                         "sha256": "manual", "pages": len(pages), "kind": "pdf",
                         "ocr": any(p.get("ocr_conf") is not None for p in pages),
                         "toc": [], "pages_index": page_index,
                         "tables": table_index, "warnings": []})
    return pack


def _two_column_page(number=1, *, ocr_conf=None):
    boxes = [(10, 0, 85, 30), (115, 0, 190, 30)]
    blocks = [_fidelity_block(f"p{number}b{i}", box,
                              f"page {number} column {i}")
              for i, box in enumerate(boxes)]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    return {"n": number, "blocks": blocks, "lines": lines,
            "ocr_conf": ocr_conf}


def _stream_table_spec(*, rows=None, bbox=True, cells=True):
    table = {"id": "p0001_t01", "page": 1, "strategy": "stream",
             "confidence": 0.6,
             "rows": rows or [["A", "B"], ["1", "2"]],
             "cells": ([[_cell(20, 40, 100, 60), _cell(100, 40, 180, 60)],
                        [_cell(20, 60, 100, 80), _cell(100, 60, 180, 80)]]
                       if cells else None)}
    if bbox:
        table["bbox"] = [20, 40, 180, 80]
    return table


def test_one_two_one_layout_uses_continuous_sections_and_native_columns(tmp_path):
    from docx.enum.section import WD_SECTION
    from docx.oxml.ns import qn

    boxes = [(10, 0, 190, 15), (10, 30, 85, 45), (115, 30, 190, 45),
             (10, 50, 85, 65), (115, 50, 190, 65), (10, 80, 190, 95)]
    blocks = [_fidelity_block(f"b{i}", box, f"text {i}")
              for i, box in enumerate(boxes)]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(tmp_path, [{"n": 1, "blocks": blocks,
                                             "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "one-two-one.docx")))

    assert len(document.sections) == 3
    assert [section.start_type for section in document.sections[1:]] == [
        WD_SECTION.CONTINUOUS, WD_SECTION.CONTINUOUS]
    assert [section._sectPr.xpath("./w:cols")[0].get(qn("w:num"))
            for section in document.sections] == ["1", "2", "1"]
    breaks = document.element.body.xpath(".//w:br")
    assert [br.get(qn("w:type")) for br in breaks].count("column") == 1


def test_short_paired_columns_use_one_unsplittable_borderless_table(tmp_path):
    from docx.oxml.ns import qn

    boxes = [
        (240.52, 399.50, 694.86, 431.66),
        (71.04, 455.18, 126.15, 470.30),
        (676.56, 456.62, 740.56, 471.74),
        (71.04, 539.42, 306.37, 571.58),
        (676.56, 540.86, 877.81, 572.78),
    ]
    texts = ["closing text", "DEKAN", "REKTOR", "dean name\nNIP 1",
             "rector name\nNIP 2"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 935.52, "height": 609.60,
          "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "signatures.docx")))

    assert len(document.sections) == 1
    assert len(document.tables) == 1
    table = document.tables[0]
    assert len(table.rows) == 1
    assert [cell.text for cell in table.rows[0].cells] == [
        "DEKAN\ndean name\nNIP 1", "REKTOR\nrector name\nNIP 2"]
    widths = [column.w.pt for column in table._tbl.tblGrid.gridCol_lst]
    assert widths[0] == pytest.approx(widths[1], abs=0.05)
    assert table._tbl.tblPr.find(qn("w:tblBorders")) is None
    assert not table._tbl.xpath(".//w:tcBorders")
    assert table.rows[0]._tr.trPr.find(qn("w:cantSplit")) is not None
    label_spaces = [cell.paragraphs[0].paragraph_format.space_before.pt or 0.0
                    for cell in table.rows[0].cells]
    detail_spaces = [cell.paragraphs[1].paragraph_format.space_before.pt or 0.0
                     for cell in table.rows[0].cells]
    assert label_spaces[0] == pytest.approx(label_spaces[1], abs=0.05)
    assert detail_spaces[0] == pytest.approx(detail_spaces[1], abs=0.05)
    right_detail_indent = table.rows[0].cells[1].paragraphs[1].paragraph_format.left_indent
    raw_right_indent = 676.56 - (71.04 + (877.81 - 71.04) / 2.0)
    assert right_detail_indent.pt == pytest.approx(
        raw_right_indent - 12.0, abs=0.05)
    assert not document.element.body.xpath(".//w:br[@w:type='column']")
    assert [paragraph.text for paragraph in document.paragraphs] == ["closing text"]
    assert document.sections[0].bottom_margin.pt == pytest.approx(0.0, abs=0.05)


def test_two_column_prose_with_two_paragraphs_each_stays_native_columns(tmp_path):
    from docx.oxml.ns import qn

    boxes = [
        (10, 90, 85, 105),
        (115, 90, 190, 105),
        (10, 140, 85, 155),
        (115, 140, 190, 155),
    ]
    blocks = [_fidelity_block(f"b{i}", box, f"paragraph {i}")
              for i, box in enumerate(boxes)]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 200, "height": 180,
          "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "prose.docx")))

    assert not document.tables
    cols = document.sections[0]._sectPr.xpath("./w:cols")[0]
    assert cols.get(qn("w:num")) == "2"


def test_a_short_two_column_band_goes_in_a_borderless_parent_table(tmp_path):
    """`tes5` page 1's top band: two label lines beside two label lines.

    Real geometry, 17.0pt tall: 'Nomor Pokok Perguruan Tinggi : 101007'
    over 'University Identification Number' at x 36.9, and 'Nomor Pokok
    Program Studi : 54201' over 'Department Identification Number' at
    x 413.9. Under `SHORT_SECTION_MAX_HEIGHT_PT` this is a 1x2 frame with
    its boundary at the right column's own left edge, not a native
    two-column section that Word would balance. Catches: the pre-fix
    collapse -- there the band is one Word column with NO table and the
    four blocks are four flowed paragraphs.
    """
    from docx.oxml.ns import qn

    boxes = [
        (36.9, 34.2, 184.6, 43.2),
        (413.9, 34.2, 547.3, 43.2),
        (36.9, 43.2, 142.2, 51.2),
        (413.9, 43.2, 526.1, 51.2),
    ]
    texts = ["Nomor Pokok Perguruan Tinggi : 101007",
             "Nomor Pokok Program Studi : 54201",
             "University Identification Number",
             "Department Identification Number"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 595.3, "height": 841.9,
          "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "short.docx")))

    assert len(document.sections) == 1
    cols = document.sections[0]._sectPr.xpath("./w:cols")[0]
    assert cols.get(qn("w:num")) == "1"
    assert not document.element.body.xpath(".//w:br[@w:type='column']")
    assert len(document.tables) == 1
    table = document.tables[0]
    assert len(table.rows) == 1
    assert [cell.text for cell in table.rows[0].cells] == [
        "Nomor Pokok Perguruan Tinggi : 101007\n"
        "University Identification Number",
        "Nomor Pokok Program Studi : 54201\n"
        "Department Identification Number"]
    assert table._tbl.tblPr.find(qn("w:tblBorders")) is None
    assert not table._tbl.xpath(".//w:tcBorders")
    assert table.rows[0]._tr.trPr.find(qn("w:cantSplit")) is not None
    left_margin = document.sections[0].left_margin.pt
    widths = [column.w.pt for column in table._tbl.tblGrid.gridCol_lst]
    assert widths[0] == pytest.approx(413.9 - left_margin, abs=0.05)
    assert [paragraph.text for paragraph in document.paragraphs] == []


def test_a_tall_two_column_section_keeps_native_word_columns(tmp_path):
    """The frame is for short bands only; tall prose still flows.

    Two 60pt paragraphs side by side, a 60pt section, well above
    `SHORT_SECTION_MAX_HEIGHT_PT`. Pins the other side of the threshold
    so a future 'just frame everything' cannot pass silently: native
    columns, a column break, no table. Passes on the pre-fix code too --
    this is the behaviour being preserved, not a defect being fixed.
    """
    from docx.oxml.ns import qn

    boxes = [(10, 0, 85, 60), (115, 0, 190, 60)]
    blocks = [_fidelity_block(f"b{i}", box, f"column {i}")
              for i, box in enumerate(boxes)]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 200, "height": 180,
          "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "tall.docx")))

    assert not document.tables
    cols = document.sections[0]._sectPr.xpath("./w:cols")[0]
    assert cols.get(qn("w:num")) == "2"
    breaks = document.element.body.xpath(".//w:br[@w:type='column']")
    assert len(breaks) == 1


def test_a_columnar_grid_in_a_native_left_column_takes_the_columns_slack(
        tmp_path):
    """The left Word column is wider than its measured lines by `slack`
    (`native_column_widths`), and a paragraph set in it hands that back
    only where its alignment needs the measured edge. A columnar grid
    took NONE of it: `_emit_columnar_table` ran its last column out to
    `render_bounds[1]`, which in a native left column IS the block's
    widest line -- a cell exactly as wide as its own ink, and on `tes12`
    page 1 'PRAKTEK KLINIK KEPERAWATAN MEDIKAL BEDAH II' (193.16pt in a
    193.15pt box, in the source's own NotoSans) wrapped at 'II', put
    every row under it a line off its marks, and pushed 'Hal 1 dari 2'
    onto a third page.

    Here the grid's widest line ends at 190 and the right column starts
    at 250, so the Word column runs to the gutter's midpoint, 220. The
    table's last edge is that 220, not 190.
    """
    from docx.oxml.ns import qn

    tops = (0.0, 15.0, 30.0, 45.0)
    codes = ("K10", "K11", "K12", "K13")
    names = ("Karakter", "Informatika", "Agama", "Pancasila")
    lines = []
    for top, code, name in zip(tops, codes, names):
        lines.append({
            "block": "grid", "bbox": [10.0, top, 190.0, top + 11.0],
            "runs": [{"text": f"{code} {name}",
                      "words": [[10.0, 40.0], [70.0, 190.0]],
                      "font": {"name": "Times New Roman", "size": 10.0}}]})
    grid = _fidelity_block("grid", (10, 0, 190, 56),
                           "\n".join(f"{c} {n}" for c, n in zip(codes, names)))
    prose = _fidelity_block("prose", (250, 0, 390, 56),
                            "one\ntwo\nthree\nfour")
    for top, word in zip(tops, ("one", "two", "three", "four")):
        lines.append(_fidelity_line("prose", [250.0, top, 390.0, top + 11.0],
                                    word))
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 400, "height": 300,
          "blocks": [grid, prose], "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "grid.docx")))

    cols = document.sections[0]._sectPr.xpath("./w:cols")[0]
    assert cols.get(qn("w:num")) == "2"
    assert len(document.tables) == 1
    table = document.tables[0]
    assert [cell.text for cell in table.rows[3].cells] == ["K13", "Pancasila"]
    grid_pt = [int(col.get(qn("w:w"))) / 20.0
               for col in table._tbl.tblGrid.findall(qn("w:gridCol"))]
    assert 10.0 + sum(grid_pt) == pytest.approx(220.0, abs=0.05)


def test_every_face_the_document_uses_is_declared_with_its_class(tmp_path):
    """`word/fontTable.xml` names each face the runs use, with the class
    a reader substitutes by and the substitute `webfonts` would pick.

    A run's `w:rFonts` is a NAME; what a reader without that face does
    with it is decided from the font table, and python-docx's template
    table knows only its own eight faces. `tes12` is set in Segoe UI,
    which no Linux box has: with no entry, LibreOffice set all 71 runs
    in Noto SERIF, 9.6%% wider than the source's ink word for word,
    where Liberation Sans is 2.7%% -- and wrapped 'Hal 1 dari 2',
    both NIP lines and a name onto second lines. `w:family` is the
    field LibreOffice reads (measured: `swiss` alone moved every run to
    Noto Sans); `w:altName` is the one Word reads when the face is
    missing. Both are written; a face the template already declares is
    left as it is.
    """
    from lxml import etree

    blocks = []
    lines = []
    for index, (family, text) in enumerate(
            (("Segoe UI", "Direktur"), ("Courier New", "NIP 1"),
             ("Times New Roman", "Rektor"))):
        top = 10.0 + 20.0 * index
        font = {"name": family, "family": family, "size": 10.0}
        block = _fidelity_block(f"b{index}", (10, top, 190, top + 12),
                                text, font=font)
        line = _fidelity_line(block["id"], block["bbox"], text)
        line["runs"][0]["font"] = font
        blocks.append(block)
        lines.append(line)
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 200, "height": 300,
          "blocks": blocks, "lines": lines}],
    )

    out = dl.to_docx_layout(pack, tmp_path / "faces.docx")

    with zipfile.ZipFile(out) as archive:
        table = etree.fromstring(archive.read("word/fontTable.xml"))
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    fonts = {font.get(qn("w:name")): font
             for font in table.findall("w:font", ns)}
    assert len(fonts) == len(table.findall("w:font", ns)), "duplicate entry"

    segoe = fonts["Segoe UI"]
    assert segoe.find("w:family", ns).get(qn("w:val")) == "swiss"
    assert segoe.find("w:pitch", ns).get(qn("w:val")) == "variable"
    assert segoe.find("w:altName", ns).get(qn("w:val")) == "Selawik"

    courier = fonts["Courier New"]
    assert courier.find("w:family", ns).get(qn("w:val")) == "modern"
    assert courier.find("w:pitch", ns).get(qn("w:val")) == "fixed"
    assert courier.find("w:altName", ns).get(qn("w:val")) == "Courier"

    # The template declares Times New Roman itself (by panose, with the
    # family left `auto`); it is not rewritten.
    times = fonts["Times New Roman"]
    assert times.find("w:altName", ns) is None
    assert times.find("w:panose1", ns) is not None


def test_signature_only_page_keeps_source_page_geometry_and_one_column(tmp_path):
    from docx.oxml.ns import qn

    boxes = [
        (71.04, 455.18, 126.15, 470.30),
        (676.56, 456.62, 740.56, 471.74),
        (71.04, 539.42, 306.37, 571.58),
        (676.56, 540.86, 877.81, 572.78),
    ]
    texts = ["DEKAN", "REKTOR", "dean name\nNIP 1", "rector name\nNIP 2"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 935.52, "height": 609.60,
          "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(
        pack, tmp_path / "signature-only.docx")))

    section = document.sections[0]
    assert section.page_width.pt == pytest.approx(935.52, abs=0.05)
    assert section.page_height.pt == pytest.approx(609.60, abs=0.05)
    assert section.left_margin.pt == pytest.approx(71.04, abs=0.05)
    assert section.right_margin.pt == pytest.approx(57.71, abs=0.05)
    assert section.top_margin.pt == pytest.approx(455.18, abs=0.05)
    assert section._sectPr.xpath("./w:cols")[0].get(qn("w:num")) == "1"


def test_paired_grid_after_native_columns_starts_one_column_section(tmp_path):
    from docx.enum.section import WD_SECTION
    from docx.oxml.ns import qn

    boxes = [
        (200, 100, 400, 130),
        (500, 100, 650, 130),
        (71.04, 455.18, 126.15, 470.30),
        (676.56, 456.62, 740.56, 471.74),
        (71.04, 539.42, 306.37, 571.58),
        (676.56, 540.86, 877.81, 572.78),
    ]
    texts = ["left body", "right body", "DEKAN", "REKTOR",
             "dean name\nNIP 1", "rector name\nNIP 2"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 935.52, "height": 609.60,
          "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(
        pack, tmp_path / "columns-then-signature.docx")))

    assert len(document.tables) == 1
    assert len(document.sections) == 2
    assert document.sections[1].start_type == WD_SECTION.CONTINUOUS
    assert [section._sectPr.xpath("./w:cols")[0].get(qn("w:num"))
            for section in document.sections] == ["2", "1"]


def test_paired_grid_keeps_normal_bottom_margin_when_page_has_room(tmp_path):
    boxes = [
        (240, 250, 695, 270),
        (70, 320, 125, 335),
        (675, 320, 740, 335),
        (70, 400, 305, 430),
        (675, 400, 875, 430),
    ]
    texts = ["closing text", "DEKAN", "REKTOR", "dean name\nNIP 1",
             "rector name\nNIP 2"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 935.52, "height": 609.60,
          "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(
        pack, tmp_path / "signature-with-room.docx")))

    assert len(document.tables) == 1
    assert document.sections[0].bottom_margin.pt == pytest.approx(20.0, abs=0.05)
    assert [paragraph.text for paragraph in document.paragraphs] == [
        "closing text", ""]
    assert document.paragraphs[-1].paragraph_format.line_spacing.pt == pytest.approx(
        50.0, abs=0.05)


def test_inset_columns_use_margin_anchored_widths_and_matching_paragraph_indents(tmp_path):
    from docx.oxml.ns import qn

    boxes = [(10, 10, 590, 25), (60, 50, 260, 80), (340, 50, 540, 80),
             (390, 85, 510, 100), (10, 110, 590, 125)]
    texts = ["full width heading", "left inset column", "right column anchor",
             "right inset column", "full width ending"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(tmp_path, [{"n": 1, "width": 600, "height": 300,
                                            "blocks": blocks, "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "inset.docx")))

    assert len(document.sections) == 3
    section = document.sections[1]
    assert section.left_margin.pt == 10
    assert section.right_margin.pt == 10
    cols = section._sectPr.xpath("./w:cols")[0]
    # The outer edges are the margins (10 and 590); the inner boundary
    # is the gutter's midpoint, 300 -- see `native_column_widths`. Left
    # 10..300 = 290pt, gutter 300..340 = 40pt, right 340..590 = 250pt.
    assert cols.get(qn("w:space")) == "800"
    assert [col.get(qn("w:w")) for col in cols.findall(qn("w:col"))] == [
        "5800", "5000"]
    left = next(p for p in document.paragraphs if p.text == "left inset column")
    right = next(p for p in document.paragraphs if p.text == "right inset column")
    anchor = next(p for p in document.paragraphs if p.text == "right column anchor")
    assert left.paragraph_format.left_indent.pt == 50
    assert right.paragraph_format.left_indent.pt == 50
    assert anchor.paragraph_format.left_indent is None


def test_native_column_widths_split_the_gutter_and_report_the_left_slack():
    """`tes6` page 2: labels end at 132.3, values start at 280.6, page
    text area 23.1..586.7. The left Word column reaches the gutter's
    midpoint 206.45 and the gutter shrinks to the other half, so the
    right column still starts at 280.6."""
    widths, gutter, slack = dl.native_column_widths(
        [(23.1, 132.3), (280.6, 586.7)])
    assert widths == pytest.approx((183.35, 306.1), abs=0.01)
    assert gutter == pytest.approx(74.15, abs=0.01)
    assert slack == pytest.approx(74.15, abs=0.01)
    # Touching columns: nothing to give.
    assert dl.native_column_widths([(0.0, 100.0), (100.0, 200.0)])[2] == 0.0


def test_paragraph_indents_give_the_column_slack_back_only_where_the_right_edge_places_text():
    """A left-aligned line never reaches the column's right edge, so a
    wider Word column changes nothing for it and it takes no right
    indent -- which is exactly what stops a line the measured column's
    full width from wrapping. Right, centred and justified paragraphs
    are placed BY that edge and take the slack back."""
    block = [90.0, 10.0, 500.0, 40.0]
    lines = [[90.0, 10.0, 500.0, 22.0], [90.0, 24.0, 480.0, 36.0]]
    column = [60.0, 540.0]
    assert dl.paragraph_indents("left", block, lines, column, slack=74.15) == (
        30.0, 0.0, 0.0)
    assert dl.paragraph_indents("justify", block, lines, column, slack=74.15) == (
        30.0, 74.15, 0.0)
    assert dl.paragraph_indents("right", block, lines, column, slack=74.15) == (
        0.0, 114.15, 0.0)
    assert dl.paragraph_indents("center", block, lines, column, slack=74.15) == (
        0.0, 74.15, 0.0)
    # No slack: the answers are unchanged from before the parameter existed.
    assert dl.paragraph_indents("center", block, lines, column) == (0.0, 0.0, 0.0)


def test_two_line_signature_blocks_in_native_columns_keep_their_lines(tmp_path):
    """`tes11`'s two signature blocks, reduced to their own section.

    Both are centred on their own axis and each is alone in its column,
    so each column's right edge is that block's widest line. The left
    one is the tight case: its box must still hold the name, and both
    lines must stay centred on the source's axis rather than one of them
    sliding to an edge.
    """
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    boxes = [(94.16, 520.18, 412.26, 550.27), (522.87, 520.18, 758.52, 550.27)]
    texts = ["Prof. PHILIPHI DE ROZARI, S.Si., M.Si., M.Sc., Ph.D.\n"
             "NIP. 197411142000021001",
             "Prof. Dr. Ir. JEFRI S. BALE, ST., M.Eng.\n"
             "NIP. 197904212005011002"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [
        _fidelity_line("b0", (94.16, 520.18, 412.26, 534.18),
                       "Prof. PHILIPHI DE ROZARI, S.Si., M.Si., M.Sc., Ph.D."),
        _fidelity_line("b0", (175.45, 536.27, 331.0, 550.27),
                       "NIP. 197411142000021001"),
        _fidelity_line("b1", (522.87, 520.18, 758.52, 534.18),
                       "Prof. Dr. Ir. JEFRI S. BALE, ST., M.Eng."),
        _fidelity_line("b1", (562.92, 536.27, 718.48, 550.27),
                       "NIP. 197904212005011002"),
    ]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 1008.0, "height": 612.0,
                    "blocks": blocks, "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "sig.docx")))

    names = {p.text.split("\n")[0][:12]: p for p in document.paragraphs
             if p.text.startswith("Prof.")}
    assert len(names) == 2
    for paragraph in names.values():
        # Not justified: one body line spanning its column is the
        # column's own measurement, and stretching it is what wrapped
        # 'Ph.D.' onto a line of its own.
        assert paragraph.alignment == WD_ALIGN_PARAGRAPH.CENTER
        fmt = paragraph.paragraph_format
        assert (fmt.right_indent or Pt(0)).pt >= 0

    left_block = names["Prof. PHILIP"]
    fmt = left_block.paragraph_format
    section = document.sections[-1]
    word_column = section._sectPr.xpath("./w:cols/w:col")[0]
    column_pt = int(word_column.get(qn("w:w"))) / 20.0
    box = column_pt - (fmt.left_indent or Pt(0)).pt - (fmt.right_indent or Pt(0)).pt
    # The clamp bites exactly here, so the margin is what is left; the
    # 0.1 absorbs the twips the indent is rounded to on the way out.
    assert box >= (412.26 - 94.16) + dl.FIT_MARGIN_PT - 0.1


def test_left_native_column_line_of_the_column_s_full_width_gets_no_right_indent(tmp_path):
    """`tes6` page 2, reduced: the label column's widest line ends at
    132.3 and the value column starts at 280.6. Before, the left Word
    column was exactly the labels' width, and 'Praktek Kerja Lapangan
    di' -- 106.8pt behind a 2.4pt indent in a 109.15pt column -- wrapped
    at 'di' (measured: 'di' fell from y 62.5 to 73.9 and every label
    below it drifted a row off its value). Now the column takes half
    the gutter and the left-aligned label paragraph carries no right
    indent, while a justified block in the same column gives the slack
    back so it still fills the measured column, not the wider one."""
    from docx.oxml.ns import qn

    boxes = [(25.5, 35.3, 132.3, 89.7), (280.6, 24.0, 569.8, 136.5),
             (25.5, 100.0, 132.3, 134.0)]
    texts = ["Nama Mahasiswa\nPraktek Kerja Lapangan di",
             "617/Faperta\n: Mr. Joel Denesik PhD",
             "justified one\njustified two\nshort"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [
        _fidelity_line("b0", (25.5, 35.3, 90.0, 46.6), "Nama Mahasiswa"),
        _fidelity_line("b0", (25.5, 78.4, 132.3, 89.7), "Praktek Kerja Lapangan di"),
        _fidelity_line("b1", (280.6, 24.0, 569.8, 136.5),
                       "617/Faperta : Mr. Joel Denesik PhD"),
        _fidelity_line("b2", (25.5, 100.0, 132.3, 111.3), "justified one"),
        _fidelity_line("b2", (25.5, 111.3, 132.3, 122.6), "justified two"),
        _fidelity_line("b2", (25.5, 122.6, 80.0, 134.0), "short"),
    ]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.3, "height": 841.9,
                    "blocks": blocks, "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "labels.docx")))

    cols = document.sections[0]._sectPr.xpath("./w:cols")[0]
    widths = [int(col.get(qn("w:w"))) / 20.0 for col in cols.findall(qn("w:col"))]
    # Left column 25.5 .. (132.3 + 280.6) / 2 = 206.45; gutter to 280.6.
    assert widths[0] == pytest.approx(206.45 - 25.5, abs=0.05)
    assert int(cols.get(qn("w:space"))) / 20.0 == pytest.approx(74.15, abs=0.05)
    labels = next(p for p in document.paragraphs if p.text.startswith("Nama"))
    assert labels.paragraph_format.right_indent is None
    justified = next(p for p in document.paragraphs
                     if p.text.startswith("justified"))
    # The slack, less the `FIT_MARGIN_PT` its widest line keeps. Giving
    # back every point of it would hand the wrap this column was widened
    # to prevent straight back to the justified block -- see
    # `fitting_right_indent`.
    assert justified.paragraph_format.right_indent.pt == pytest.approx(
        74.15 - dl.FIT_MARGIN_PT, abs=0.05)


def test_each_internal_section_repeats_page_size_and_margins(tmp_path):
    page = _two_column_page()
    footer = _fidelity_block("footer", (10, 50, 190, 70), "footer")
    page["blocks"].append(footer)
    page["lines"].append(_fidelity_line("footer", footer["bbox"], "footer"))
    pack = _manual_fidelity_pack(tmp_path, [page])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "geometry.docx")))

    assert len(document.sections) == 2
    for section in document.sections:
        assert section.page_width.pt == pytest.approx(200.0, abs=0.05)
        assert section.page_height.pt == pytest.approx(140.0, abs=0.05)
        assert section.left_margin.pt == pytest.approx(10.0, abs=0.05)
        assert section.right_margin.pt == pytest.approx(10.0, abs=0.05)


def test_every_section_breaks_paragraph_is_sized_including_a_page_break(
        tmp_path):
    """`_add_section` sizes the paragraph a break is carried by. A PAGE
    break is carried by one too, and reached `document.add_section`
    directly -- so every docpack page after the first ended its flow with
    an unsized paragraph taking Word's default 11pt at 1.15 lines plus
    10pt after: 22.65pt of blank paper at the foot of the page it breaks,
    which nothing in the source asked for.

    Asserted on the FILE, not on a render: LibreOffice does not honour
    that default for a break paragraph, so this one shows in the document
    rather than in this renderer's output -- the same split
    `_add_section`'s own docstring records.
    """
    from docx.oxml.ns import qn

    pack = _manual_fidelity_pack(
        tmp_path, [_two_column_page(1), _two_column_page(2)])
    document = Document(str(dl.to_docx_layout(pack, tmp_path / "breaks.docx")))

    carriers = [p for p in document.element.body.findall(qn("w:p"))
                if p.find(qn("w:pPr")) is not None
                and p.find(qn("w:pPr")).find(qn("w:sectPr")) is not None]
    assert carriers, "no section break is carried by a paragraph"
    for carrier in carriers:
        spacing = carrier.find(qn("w:pPr")).find(qn("w:spacing"))
        assert spacing is not None, "a break paragraph carries no spacing"
        assert spacing.get(qn("w:after")) == "0"
        assert spacing.get(qn("w:lineRule")) == "exact"
        assert int(spacing.get(qn("w:line"))) == 20


def test_accepted_stream_table_is_real_word_table_and_text_occurs_once(tmp_path):
    lines = [_fidelity_line("b1", (25, 44, 175, 54), "A B"),
             _fidelity_line("b1", (25, 64, 175, 74), "1 2")]
    block = _fidelity_block("b1", (20, 40, 180, 80), "A B\n1 2")
    pack = _manual_fidelity_pack(tmp_path,
                                 [{"n": 1, "blocks": [block], "lines": lines}],
                                 [_stream_table_spec()])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "stream.docx")))

    assert len(document.tables) == 1
    assert [[cell.text for cell in row.cells]
            for row in document.tables[0].rows] == [["A", "B"], ["1", "2"]]
    body_text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert all(value not in body_text for value in ("A", "B", "1", "2"))


def test_rejected_stream_table_stays_in_paragraphs_and_warns(tmp_path):
    lines = [_fidelity_line("b1", (25, 44, 175, 54), "A B"),
             _fidelity_line("b1", (25, 64, 175, 74), "1 2")]
    block = _fidelity_block("b1", (20, 40, 180, 80), "A B\n1 2")
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "blocks": [block], "lines": lines}],
        [_stream_table_spec(rows=[["wrong", "text"], ["x", "y"]])])

    with pytest.warns(UserWarning, match="p0001_t01 rejected"):
        out = dl.to_docx_layout(pack, tmp_path / "rejected.docx")
    document = Document(str(out))

    assert document.tables == []
    assert "A B\n1 2" in "\n".join(p.text for p in document.paragraphs)


def test_old_v4_stream_table_without_optional_geometry_stays_prose(tmp_path):
    lines = [_fidelity_line("b1", (20, 40, 180, 55), "legacy stream text")]
    block = _fidelity_block("b1", (20, 40, 180, 55), "legacy stream text")
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "blocks": [block], "lines": lines}],
        [_stream_table_spec(bbox=False, cells=False)])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "old-v4.docx")))

    assert document.tables == []
    assert "legacy stream text" in "\n".join(p.text for p in document.paragraphs)


def test_ocr_page_uses_single_column_retains_text_and_warns(tmp_path):
    from docx.oxml.ns import qn

    blocks = [_fidelity_block("ocr1", (10, 0, 85, 30), "left OCR text"),
              _fidelity_block("ocr2", (115, 0, 190, 30), "right OCR text")]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "blocks": blocks, "lines": [], "ocr_conf": 0.82}])

    with pytest.warns(UserWarning, match="page 1.*single-column OCR fallback"):
        out = dl.to_docx_layout(pack, tmp_path / "ocr.docx")
    document = Document(str(out))

    cols = document.sections[0]._sectPr.xpath("./w:cols")[0]
    assert cols.get(qn("w:num")) == "1"
    # The two blocks stand abreast, so they are one 1x2 row (`_band_rows`)
    # inside the single native column; the text is retained either way.
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    text += "\n".join(cell.text for table in document.tables
                      for row in table.rows for cell in row.cells)
    assert "left OCR text" in text and "right OCR text" in text


def test_lattice_only_page_is_not_mislabeled_as_ocr(tmp_path):
    block = _fidelity_block("tblock", (20, 40, 180, 80), "", role="table",
                            table_id="p0001_t01")
    table = _stream_table_spec()
    table["strategy"] = "lattice"
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "blocks": [block], "lines": [], "ocr_conf": None}],
        [table])

    with warnings.catch_warnings(record=True) as caught:
        document = Document(str(dl.to_docx_layout(pack, tmp_path / "lattice.docx")))

    assert len(document.tables) == 1
    assert not any("OCR fallback" in str(item.message) for item in caught)


def test_mixed_document_enhances_digital_page_only_and_starts_new_page(tmp_path):
    from docx.enum.section import WD_SECTION
    from docx.oxml.ns import qn

    digital = _two_column_page(1)
    ocr_blocks = [_fidelity_block("ocr-left", (10, 0, 85, 30), "ocr left"),
                  _fidelity_block("ocr-right", (115, 0, 190, 30), "ocr right")]
    ocr = {"n": 2, "blocks": ocr_blocks, "lines": [], "ocr_conf": 0.75}
    pack = _manual_fidelity_pack(tmp_path, [digital, ocr])

    with pytest.warns(UserWarning, match="page 2.*single-column OCR fallback"):
        out = dl.to_docx_layout(pack, tmp_path / "mixed.docx")
    document = Document(str(out))

    assert len(document.sections) == 2
    assert document.sections[1].start_type == WD_SECTION.NEW_PAGE
    assert document.sections[0]._sectPr.xpath("./w:cols")[0].get(qn("w:num")) == "2"
    assert document.sections[1]._sectPr.xpath("./w:cols")[0].get(qn("w:num")) == "1"


def test_single_column_alignment_uses_word_text_area_not_content_extent(tmp_path):
    heading = _fidelity_block("heading", (10, 0, 60, 15), "heading")
    left = _fidelity_block("left", (10, 30, 85, 60), "left body")
    right = _fidelity_block("right", (115, 30, 190, 60), "right body")
    blocks = [heading, left, right]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "blocks": blocks, "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "alignment.docx")))
    paragraph = next(p for p in document.paragraphs if p.text == "heading")

    from docx.enum.text import WD_ALIGN_PARAGRAPH
    assert paragraph.alignment == WD_ALIGN_PARAGRAPH.LEFT


def test_single_line_page_centred_text_is_editably_centred_without_indent(tmp_path):
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    boxes = [
        (380.43, 175.82, 558.64, 190.94),
        (71.04, 210.00, 306.37, 225.12),
        (240.52, 399.50, 694.86, 431.66),
        (71.04, 455.18, 126.15, 470.30),
        (676.56, 456.62, 740.56, 471.74),
        (71.04, 539.42, 306.37, 571.58),
        (676.56, 540.86, 877.81, 572.78),
    ]
    texts = ["Dengan ini menyatakan bahwa", "left anchored", "closing text",
             "DEKAN", "REKTOR", "dean name", "rector name"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 935.52, "height": 609.60,
          "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "centred.docx")))

    centred = next(p for p in document.paragraphs
                   if p.text == "Dengan ini menyatakan bahwa")
    anchored = next(p for p in document.paragraphs if p.text == "left anchored")
    assert centred.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert centred.paragraph_format.left_indent is None
    assert centred.paragraph_format.right_indent is None
    assert anchored.alignment == WD_ALIGN_PARAGRAPH.LEFT


def test_right_column_key_value_table_is_indented_from_column_origin(tmp_path):
    left = _fidelity_block("left", (10, 30, 85, 60), "left body")
    right = _fidelity_block(
        "right", (115, 30, 190, 60), "Name : Alice\nRole : Engineer")
    lines = [
        _fidelity_line("left", (10, 30, 85, 60), "left body"),
        _fidelity_line("right", (115, 30, 190, 42), "Name : Alice"),
        _fidelity_line("right", (115, 46, 190, 58), "Role : Engineer"),
    ]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "blocks": [left, right], "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "kv-column.docx")))

    from docx.oxml.ns import qn
    assert len(document.tables) == 1
    indent = document.tables[0]._tbl.tblPr.find(qn("w:tblInd"))
    assert indent is not None
    assert int(indent.get(qn("w:w"))) == 0


def test_a_value_column_ending_at_its_column_s_edge_takes_the_room_past_it(
        placeholder_signature_pdf, tmp_path):
    """`tes7` page 1's right-hand key/value band: '${noskyudisium} /
    ${tglskyudisium}' ends at x 767.79, and the page's right margin is
    measured from the widest line on the page -- this one -- so the
    native right column ends at 767.8 and the value column, extended
    to the column's edge and clamped to it, is exactly the measured
    127.7pt. Set in Liberation Sans at 9pt the value is 138.1pt and
    wrapped after '/ $', pushing the four rows under it 10.7pt down.
    The column's edge is not a limit the source drew; it is this text.

    A value at its column's edge now takes the room that really lies
    past it: the page's right margin for the last column (the grid runs
    to the paper's edge, 841.9 - 640.1 = 201.8), the left column's half
    of the gutter for the first (`native_column_widths`: the gutter
    310.3-448.8 gives it 69.2, so 379.6 - 271.4 = 108.2). Rendered on
    `tes7`, '${tglskyudisium}' follows its '/' on one line at x 713.0
    (source 707.2), the rows under it back at their source y.

    Catches: the pre-fix grids -- 130.1 and 38.9, the values' own
    measured widths.
    """
    from docx import Document

    from dockit.convert import run
    from dockit.docpack import DocPack

    ingest(placeholder_signature_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    lines = pack.page_lines(1)
    blocks = {block["id"]: block for block in pack.page_blocks(1)}
    left_band = blocks[next(line["block"] for line in lines
                            if line["runs"][0]["text"].startswith("Nomor Induk"))]
    right_band = blocks[next(line["block"] for line in lines
                             if line["runs"][0]["text"].startswith("Nomor SK"))]
    page_right = max(block["bbox"][2] for block in blocks.values())
    assert right_band["bbox"][2] == page_right == pytest.approx(770.18, abs=0.05)
    out = run(pack, "docx-layout", tmp_path / "o.docx")
    document = Document(str(out))
    width = document.sections[0].page_width.pt

    tables = {table.rows[0].cells[0].text: table for table in document.tables
              if len(table.columns) == 3 and len(table.rows) == 4}
    left = tables["Nomor Induk Mahasiswa"]
    right = tables["Nomor SK & Tanggal Yudisium"]
    left_grid = [col.w.pt for col in left._tbl.tblGrid.gridCol_lst]
    right_grid = [col.w.pt for col in right._tbl.tblGrid.gridCol_lst]

    gutter_middle = (left_band["bbox"][2] + right_band["bbox"][0]) / 2.0
    assert left_grid[2] == pytest.approx(gutter_middle - 271.4, abs=0.1)
    assert left_grid[2] == pytest.approx(108.2, abs=0.1)
    assert right_grid[2] == pytest.approx(width - 640.1, abs=0.1)
    assert right_grid[2] == pytest.approx(201.8, abs=0.1)
    assert left_grid[:2] == pytest.approx([257.3 - 108.2, 271.4 - 257.3], abs=0.1)
    assert right_grid[:2] == pytest.approx([625.9 - 448.8, 640.1 - 625.9], abs=0.1)


def test_a_value_column_short_of_its_column_s_edge_keeps_its_grid(tmp_path):
    """The control for the test above: a value that ends 10pt short of
    the column's right edge (a wider line below sets the page's margin
    at 190 on a 240pt page) is extended to that edge as before and no
    further -- the 50pt of paper past the margin is not its. (`tes2`
    page 2's key/value grids, measured before and after: identical.)
    Passes on the pre-fix code.
    """
    left = _fidelity_block("left", (10, 30, 85, 60), "left body")
    right = _fidelity_block(
        "right", (115, 30, 180, 60), "Name : Alice\nRole : Engineer")
    footer = _fidelity_block("footer", (10, 100, 190, 110), "a wider footer line")
    lines = [
        _fidelity_line("left", (10, 30, 85, 60), "left body"),
        _fidelity_line("right", (115, 30, 180, 42), "Name : Alice"),
        _fidelity_line("right", (115, 46, 180, 58), "Role : Engineer"),
        _fidelity_line("footer", (10, 100, 190, 110), "a wider footer line"),
    ]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 240.0, "blocks": [left, right, footer],
                    "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "kv-short.docx")))

    assert document.sections[0].page_width.pt == pytest.approx(240.0)
    assert len(document.tables) == 1
    grid = [col.w.pt for col in document.tables[0]._tbl.tblGrid.gridCol_lst]
    assert sum(grid) == pytest.approx(190 - 115, abs=0.1)


def test_first_paragraphs_preserve_section_and_column_vertical_offsets(tmp_path):
    """The left column's 85pt is a SPACER paragraph ahead of 'left body',
    not its `space_before`: LibreOffice hoists the first paragraph of a
    native two-column section's space-before onto the section, so it
    moved both columns (probe: left 20 / right 40 rendered 20 / 60) and
    at the top of a new page dropped it (`tes6` page 2, 'Nama Mahasiswa'
    a row above its value). The right column's first paragraph is not
    the section's first and keeps its `space_before`.

    Catches: pre-fix, 'left body' carried `space_before` 85 and no
    spacer preceded it (observed by running against the stashed source).
    """
    heading = _fidelity_block("heading", (10, 0, 190, 15), "heading")
    left = _fidelity_block("left", (10, 100, 85, 130), "left body")
    right = _fidelity_block("right", (115, 110, 190, 140), "right body")
    blocks = [heading, left, right]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "height": 180, "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "vertical.docx")))
    paragraphs = list(document.paragraphs)
    by_text = {p.text: i for i, p in enumerate(paragraphs) if p.text}

    left_body = paragraphs[by_text["left body"]]
    assert left_body.paragraph_format.space_before.pt == 0.0
    spacer = paragraphs[by_text["left body"] - 1]
    assert spacer.text == ""
    assert spacer.paragraph_format.line_spacing.pt == pytest.approx(85.0, abs=0.05)
    assert spacer.paragraph_format.space_before.pt == 0.0
    assert paragraphs[by_text["right body"]].paragraph_format.space_before.pt == (
        pytest.approx(95.0, abs=0.05))


def test_a_short_band_s_lower_column_keeps_its_offset_from_the_band_top(tmp_path):
    """A 1x2 frame flows both cells from the BAND's top. `tes2` page 2's
    'Dekan,' (top 336.9) and 'Rektor,' (top 337.1) are the real shape,
    scaled up here to 8pt so the reading is unambiguous: the right
    cell's first paragraph carries the 8pt as `space_before`, which a
    table cell honours; the left cell's carries 0.

    Each paragraph's 9pt of ink sits in a 10pt exact line box, so its
    box starts 1pt above its ink. The frame stands that 1pt above the
    band (`_short_band_lead`), so the left cell flows from exactly where
    its box begins -- `space_before` 0, ink on the band's top -- and the
    right cell's `space_before` is the full 8pt between the two boxes.
    Before the frame took the lead, the left cell's would-be -1 was
    clamped to 0 and its ink sat 1pt low, and the right's was 7.

    Catches: pre-fix, each cell flowed from its OWN column's top, so the
    right paragraph's `space_before` was 0 and the offset was lost
    (observed by running against the stashed source).
    """
    boxes = [(36.9, 34.2, 184.6, 43.2), (413.9, 42.2, 547.3, 51.2)]
    texts = ["Dekan,", "Rektor,"]
    blocks = [_fidelity_block(f"b{i}", box, text)
              for i, (box, text) in enumerate(zip(boxes, texts))]
    lines = [_fidelity_line(block["id"], block["bbox"], block["text"])
             for block in blocks]
    pack = _manual_fidelity_pack(
        tmp_path,
        [{"n": 1, "width": 595.3, "height": 841.9,
          "blocks": blocks, "lines": lines}],
    )

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "band.docx")))

    assert len(document.tables) == 1
    row = document.tables[0].rows[0]
    left_fmt = row.cells[0].paragraphs[0].paragraph_format
    right_fmt = row.cells[1].paragraphs[0].paragraph_format
    assert row.cells[0].paragraphs[0].text == "Dekan,"
    assert row.cells[1].paragraphs[0].text == "Rektor,"
    assert left_fmt.space_before.pt == 0.0
    assert right_fmt.space_before.pt == pytest.approx(8.0, abs=0.05)


def test_raw_mixed_columns_pdf_becomes_three_native_word_sections(
        mixed_columns_pdf, tmp_path):
    from docx.oxml.ns import qn

    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(mixed_columns_pdf, tmp_path / "dp")
    document = Document(str(dl.to_docx_layout(
        DocPack.open(tmp_path / "dp"), tmp_path / "mixed-columns.docx")))

    assert [
        section._sectPr.xpath("./w:cols")[0].get(qn("w:num"))
        for section in document.sections
    ] == ["1", "2", "1"]
    assert len([
        br for br in document.element.body.xpath(".//w:br")
        if br.get(qn("w:type")) == "column"
    ]) == 1
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "MIXED COLUMN LAYOUT ACCEPTANCE" in text
    assert "FULL WIDTH ENDING RETURNS AFTER THE TWO COLUMN BODY" in text


def _tes3_summary_lines():
    """The four full-width rows of `tes3` page 2's table, as measured
    (x0 of the table's first column is 34.02; the colon column is at
    201.26 on every row; the source's in-run word gap is 1.84pt).
    Each cell is one line of one Metropolis-SemiBold run."""
    def line(top, text, words):
        return {"bbox": [words[0][0], top, words[-1][1], top + 8.0],
                "runs": [{"text": text, "words": words,
                          "font": {"name": "Metropolis-SemiBold",
                                   "size": 6.5}}]}
    return [
        line(97.0, "Jumlah Bobot Kredit (SKS) : 144",
             [[34.02, 56.83], [58.67, 78.17], [80.01, 99.36],
              [101.2, 118.67], [201.26, 203.06], [204.9, 215.78]]),
        line(108.5, "Jumlah (Kredit x Angka) : 525.3 Yudisium :",
             [[34.02, 56.83], [58.67, 80.46], [82.3, 85.94],
              [87.78, 110.65], [201.26, 203.06], [204.9, 222.46],
              [380.87, 410.0], [467.72, 469.52]]),
        line(120.5, "Indeks Prestasi Kumulatif (IPK) : 3,65",
             [[34.02, 54.72], [56.56, 81.72], [83.56, 113.9],
              [115.74, 131.08], [201.26, 203.06], [204.9, 218.74]]),
    ]


def test_table_cell_text_carries_the_source_word_spacing():
    """`tes3` page 2's summary rows are laid out by whitespace: three
    labels of different lengths, and one colon column at x=201.26 for
    all of them. The CSV keeps one space per gap, so the colons came out
    glued after each label and "Yudisium :" collapsed onto "525.3".

    Each colon's run of spaces is measured against its own line's gap,
    the same way `expand_wide_gaps` does it for a paragraph, so the three
    counts differ (44, 49 and 38) by exactly the labels' width
    difference. One space stays one space everywhere else.

    The counts are pinned rather than merely "more than one" because
    they are what carries the column: 44 spaces after a label ending at
    x=118.67 and 38 after one ending at 131.08 put both colons at the
    same place only while both are measured against the same 1.84pt
    gap."""
    from dockit.convert.docx_layout import cell_text_from_lines

    lines = _tes3_summary_lines()
    cell = [31.18, 95.24, 583.94, 106.63]
    out = cell_text_from_lines("Jumlah Bobot Kredit (SKS) : 144", cell, lines)
    assert out == "Jumlah Bobot Kredit (SKS)" + " " * 44 + ": 144"

    cell = [31.18, 106.63, 583.94, 118.53]
    out = cell_text_from_lines(
        "Jumlah (Kredit x Angka) : 525.3 Yudisium :", cell, lines)
    assert out == ("Jumlah (Kredit x Angka)" + " " * 49 + ": 525.3"
                   + " " * 86 + "Yudisium" + " " * 31 + ":")

    cell = [31.18, 118.53, 583.94, 130.96]
    out = cell_text_from_lines(
        "Indeks Prestasi Kumulatif (IPK) : 3,65", cell, lines)
    assert out == "Indeks Prestasi Kumulatif (IPK)" + " " * 38 + ": 3,65"


def test_table_cell_text_keeps_the_csv_when_the_lines_say_other_words():
    """The line records and the lattice's cell assignment are two
    different readings of the same page. Whenever they disagree on the
    WORDS, the words the CSV has are kept and only that cell goes
    without its spacing -- the geometry may move a space, never a word.

    Also the answer for a cell no line lands in (an older docpack, an
    empty cell), and for a cell whose line sits in a neighbour."""
    from dockit.convert.docx_layout import cell_text_from_lines

    lines = _tes3_summary_lines()
    cell = [31.18, 95.24, 583.94, 106.63]
    # Same cell, different words in the CSV: untouched.
    assert cell_text_from_lines(
        "Jumlah Bobot Kredit (SKS) : 145", cell, lines) == (
        "Jumlah Bobot Kredit (SKS) : 145")
    # No line at all.
    assert cell_text_from_lines("Kredit", [198.43, 42.52, 226.77, 59.52],
                                lines) == "Kredit"
    assert cell_text_from_lines("Kredit", [198.43, 42.52, 226.77, 59.52],
                                []) == "Kredit"


def test_emit_table_writes_the_cell_with_its_source_spacing(tmp_path):
    """The whole path: a cell record carrying `line_records` (what
    ingest now stores beside `lines`) reaches the Word cell with the
    colon column restated as spaces, and a record without them -- every
    docpack ingested before the field existed -- still writes the CSV
    text unchanged.

    Catches: `_emit_table` writing `rows[r][c]` as-is -- the Word cell
    read "Jumlah Bobot Kredit (SKS) : 144" with one space each side of
    the colon."""
    from docx import Document

    lines = _tes3_summary_lines()
    cells = [
        [{"bbox": [31.18, 95.24, 583.94, 106.63], "font": None,
          "line_records": [lines[0]]}],
        [{"bbox": [31.18, 106.63, 583.94, 118.53], "font": None}],
    ]
    rows = [["Jumlah Bobot Kredit (SKS) : 144"],
            ["Jumlah (Kredit x Angka) : 525.3 Yudisium :"]]

    class _FakePack:
        def table_cells(self, table_id):
            return cells

        def table_rows(self, table_id):
            return rows

    document = Document()
    dl._emit_table(document, _FakePack(), {"table_id": "t01"}, [])
    table = document.tables[0]
    assert table.cell(0, 0).text == (
        "Jumlah Bobot Kredit (SKS)" + " " * 44 + ": 144")
    assert table.cell(1, 0).text == (
        "Jumlah (Kredit x Angka) : 525.3 Yudisium :")


def _tes5_header_cell():
    """`tes5` page 1's 'Kode Matakuliah' / 'Code' header cell, as the
    docpack records it: one cell font (the bold 9pt of its first line)
    and two line records whose runs carry their own faces."""
    bold = {"name": "calibrib", "size": 9.0, "family": "Calibri",
            "bold": True, "italic": False, "color": "#000000"}
    italic = {"name": "calibrii", "size": 8.0, "family": "Calibri",
              "bold": False, "italic": True, "color": "#000000"}
    return {
        "bbox": [45.35, 294.8, 121.89, 314.65],
        "font": bold,
        "lines": [[51.67, 295.71, 112.77, 304.71],
                  [75.51, 306.09, 91.13, 314.09]],
        "line_records": [
            {"bbox": [51.67, 295.71, 112.77, 304.71],
             "runs": [{"text": "Kode Matakuliah", "font": bold,
                       "words": [[51.67, 70.2], [71.83, 112.77]]}]},
            {"bbox": [75.51, 306.09, 91.13, 314.09],
             "runs": [{"text": "Code", "font": italic,
                       "words": [[75.51, 91.13]]}]},
        ],
    }


def test_cell_pieces_keep_each_run_s_own_font():
    """One piece per run, each with the font its own line record
    carries, lines kept apart; the pieces spell exactly what
    `cell_text_from_lines` returns once joined by one space."""
    cell = _tes5_header_cell()
    pieces = dl.cell_pieces_from_lines(
        "Kode Matakuliah Code", cell["bbox"], cell["line_records"])
    assert [[(text, font["name"]) for text, font in line]
            for line in pieces] == [[("Kode Matakuliah", "calibrib")],
                                    [("Code", "calibrii")]]
    assert dl.cell_text_from_lines(
        "Kode Matakuliah Code", cell["bbox"], cell["line_records"]) == (
        "Kode Matakuliah Code")
    # Same guards as the text: other words, or no line inside, is None.
    assert dl.cell_pieces_from_lines(
        "Kode Matakuliah Kode", cell["bbox"], cell["line_records"]) is None
    assert dl.cell_pieces_from_lines(
        "Kode Matakuliah Code", [500.0, 294.8, 560.0, 314.65],
        cell["line_records"]) is None
    assert dl.cell_pieces_from_lines("Kode Matakuliah Code", cell["bbox"],
                                     []) is None


def test_emit_table_writes_a_header_cell_s_runs_in_their_own_fonts():
    """`tes5`'s header sets 'Kode Matakuliah' bold over 'Code' italic in
    one cell, and one run in the cell's one recorded font made both
    bold -- every English line of the header came out bold, upright.
    The runs come from the line records, each in its own face, with a
    single space between the lines; a cell with no line records (every
    docpack ingested before the field existed) still writes one run in
    the cell's font.

    Catches: the pre-fix emitter, which wrote the whole cell as one
    bold run -- 'Code' carried `w:b`, never `w:i`."""
    from docx import Document

    header = _tes5_header_cell()
    body_font = {"name": "Calibri", "size": 7.0, "family": "Calibri",
                 "bold": False, "italic": False, "color": "#000000"}
    cells = [
        [header],
        [{"bbox": [45.35, 314.65, 121.89, 325.98], "font": body_font,
          "lines": [[71.4, 317.17, 95.84, 324.17]]}],
    ]
    rows = [["Kode Matakuliah Code"], ["MKU001"]]

    class _FakePack:
        def table_cells(self, table_id):
            return cells

        def table_rows(self, table_id):
            return rows

    document = Document()
    dl._emit_table(document, _FakePack(), {"table_id": "t01"}, [])
    table = document.tables[0]
    runs = table.cell(0, 0).paragraphs[0].runs
    assert [(run.text, run.bold, run.italic) for run in runs] == [
        ("Kode Matakuliah", True, False), (" Code", False, True)]
    assert [run.font.size.pt for run in runs] == [9.0, 8.0]
    assert table.cell(0, 0).text == "Kode Matakuliah Code"
    old = table.cell(1, 0).paragraphs[0].runs
    assert [(run.text, run.bold, run.italic) for run in old] == [
        ("MKU001", False, False)]


# ---------------------------------------------------------------------------
# Columnar prose: a borderless grid the source set as a paragraph
# ---------------------------------------------------------------------------
#
# `tes5` page 2's grade scale, block p0002_b07 [361.0, 186.3, 529.9,
# 226.2], under the boxed heading 'Keterangan Nilai / Degree
# Information': four lines in three columns, every cell centred on its
# column (centres 378.4, 449.3, 520.2), nothing ruled. Token x0-x1 from
# the docpack.

_TES5_GRID_FONT = {"name": "Calibri", "size": 8.0, "family": "Calibri",
                   "bold": False, "italic": False, "color": "#000000"}
_TES5_GRID_ITALIC = {"name": "calibrii", "size": 8.0, "family": "calibrii",
                     "bold": False, "italic": True, "color": "#000000"}


def _tes5_grid_lines(block="b7"):
    def line(top, text, words, font):
        return {"block": block, "bbox": [words[0][0], top, words[-1][1], top + 8.0],
                "runs": [{"text": text, "words": words, "font": font}]}
    return [
        line(186.32, "Nilai Huruf Bobot Nilai Level",
             [[360.97, 375.5], [377.3, 395.9], [431.3, 451.0],
              [452.8, 467.3], [511.8, 528.5]], _TES5_GRID_FONT),
        line(197.7, "Grade Point Level",
             [[368.5, 388.4], [440.9, 457.7], [511.9, 528.4]],
             _TES5_GRID_ITALIC),
        line(208.3, "A 4 Coba",
             [[376.1, 380.7], [447.3, 451.3], [510.5, 527.0]], _TES5_GRID_FONT),
        line(218.2, "B 3 Coba 2",
             [[376.2, 380.6], [447.3, 451.3], [507.6, 524.1], [525.9, 529.93]],
             _TES5_GRID_FONT),
    ]


def test_the_grade_scale_block_separates_into_three_columns():
    """The two gutters are 35.4 and 44.5pt on the widest line and no word
    on any of the four lines crosses either; the word gaps inside a
    group are 1.8pt. Three groups, at the extents of the words in them.

    Catches: the pre-fix module, which has no such gate at all -- the
    block went to `_emit_paragraph` as four lines of prose."""
    groups = dl.columnar_groups(_tes5_grid_lines())
    assert groups is not None
    assert [(round(a, 2), round(b, 2)) for a, b in groups] == [
        (360.97, 395.9), (431.3, 467.3), (507.6, 529.93)]


def test_a_key_value_block_with_a_colon_on_every_line_is_not_columnar():
    """`tes` page 1's biodata: seven 'label : value' lines whose colons
    share x 114.9, so the label-to-colon gap is a clean 45pt gutter down
    every line and each line has words either side of it. Geometrically
    that is two columns; a colon on more than half the lines says
    key/value, which owns it."""
    lines = [
        _line(("Diberikan Kepada : ADELIA WULANDARI",
               [[34.0, 62.0], [64.0, 96.0], [114.9, 117.5], [125.0, 160.0],
                [162.0, 190.0]])),
        _line(("Tempat Lahir : KOLAKA",
               [[34.0, 58.0], [60.0, 80.0], [114.9, 117.5], [125.0, 160.0]])),
        _line(("NIM : 19110",
               [[34.0, 50.0], [114.9, 117.5], [125.0, 150.0]])),
    ]
    assert dl.columnar_groups(lines) is None
    # Take the colons away and the same geometry IS a grid: the refusal
    # is the colon rule, not an accident of the numbers.
    for line in lines:
        run = line["runs"][0]
        run["text"] = run["text"].replace(":", "x")
    assert dl.columnar_groups(lines) is not None


def test_a_single_wide_gap_line_is_not_columnar():
    """`tes2` page 2's 'Jumlah SKS yang Lulus : 131.00     Total Mutu :
    384' -- one line with a 12.3pt gap and a colon each side of it. One
    line is not a grid, however it is spaced; nor are two."""
    summary = _line(("Jumlah SKS yang Lulus : 131.00 Total Mutu : 384",
                     [[36.9, 66.0], [68.2, 84.0], [86.2, 104.0], [106.2, 128.0],
                      [130.2, 132.4], [134.6, 158.0], [170.3, 192.0],
                      [194.2, 214.0], [216.2, 218.4], [220.6, 236.0]]))
    assert dl.columnar_groups([summary]) is None
    assert dl.columnar_groups([summary, summary]) is None


def test_a_centred_heading_stack_is_not_columnar():
    """Three centred lines of different word counts: the gaps on one line
    are crossed by the words of the next, so the union of the lines'
    words merges into one span and there is no gutter to find."""
    lines = [
        _line(("UNIVERSITAS RIAU", [[100.0, 140.0], [180.0, 220.0]])),
        _line(("FAKULTAS ILMU PERTANIAN",
               [[90.0, 110.0], [130.0, 170.0], [200.0, 230.0]])),
        _line(("TRANSKRIP", [[140.0, 180.0]])),
    ]
    assert dl.columnar_groups(lines) is None


def test_a_block_whose_lines_sit_in_one_column_each_is_not_columnar():
    """`tes6` page 1's footer: '*) NH : Nilai Huruf' on the left and
    'Halaman/ Page : 1/2' at the right margin, a 395pt clean gap between
    them -- but each line lives in ONE of the two groups. Columns are
    something every line is dealt across."""
    lines = [
        _line(("*) NH : Nilai Huruf",
               [[20.0, 28.0], [30.0, 40.0], [42.0, 44.0], [46.0, 62.0], [64.0, 84.0]])),
        _line(("Halaman/ Page : 1/2",
               [[480.0, 512.0], [514.0, 532.0], [534.0, 536.0], [538.0, 550.0]])),
        _line(("Pekanbaru", [[20.0, 60.0]])),
    ]
    assert dl.columnar_groups(lines) is None


def test_a_line_is_dealt_into_n_cells_at_the_gutter_midpoints():
    """'B 3 Coba 2' at the boundaries 413.6 and 487.4: three pieces, the
    space between 'Coba' and '2' kept inside the last, no piece starting
    with the gutter's worth of spaces. `split_at_x` is the two-way case
    and answers exactly as before.

    Catches: the pre-fix module, which has no `split_at_xs`."""
    last = _tes5_grid_lines()[-1]
    groups = dl.split_at_xs(last, [413.6, 487.4])
    assert [[r["text"] for r in g] for g in groups] == [["B"], ["3"], ["Coba 2"]]
    assert all(r["font"] is last["runs"][0]["font"] for g in groups for r in g)
    left, right = dl.split_at_x(last, 487.4)
    assert [r["text"] for r in left] == ["B 3"]
    assert [r["text"] for r in right] == ["Coba 2"]


def _tes5_grid_pack(tmp_path):
    heading = _fidelity_block("b5", (25.5, 165.5, 578.3, 172.5),
                              "Keterangan Nilai / Degree Information")
    grid = {"id": "b7", "bbox": [360.97, 186.32, 529.93, 226.21],
            "role": "body", "font": _TES5_GRID_FONT,
            "text": "Nilai Huruf Bobot Nilai Level\nGrade Point Level\n"
                    "A 4 Coba\nB 3 Coba 2"}
    lines = [_fidelity_line("b5", heading["bbox"], heading["text"])]
    lines += _tes5_grid_lines("b7")
    return _manual_fidelity_pack(tmp_path, [{
        "n": 1, "width": 595.28, "height": 841.89,
        "blocks": [heading, grid], "lines": lines}])


def test_a_columnar_block_becomes_a_borderless_table_of_centred_cells(tmp_path):
    """The emitter's side: one row per line, one column per group, no
    borders, every cell centred on its column with its box indented to
    be symmetric about the column's own centre. The outer columns run
    to the render bounds (25.5 and 578.3 here, the page's own margins),
    so the first column is 25.5-413.6 about a centre of 378.4: the box
    is 343.3-413.6, inset 317.8pt on the left and not at all on the
    right. The italic translation row keeps its face.

    Catches: the pre-fix converter, which emitted no table at all --
    the block was one paragraph of four right-aligned lines."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn

    pack = _tes5_grid_pack(tmp_path)
    document = Document(str(dl.to_docx_layout(pack, tmp_path / "grid.docx")))

    assert len(document.tables) == 1
    table = document.tables[0]
    assert len(table.rows) == 4 and len(table.columns) == 3
    assert [[cell.text for cell in row.cells] for row in table.rows] == [
        ["Nilai Huruf", "Bobot Nilai", "Level"],
        ["Grade", "Point", "Level"],
        ["A", "4", "Coba"],
        ["B", "3", "Coba 2"],
    ]
    assert table._tbl.tblPr.find(qn("w:tblBorders")) is None
    for row in table.rows:
        for cell in row.cells:
            assert cell._tc.tcPr.find(qn("w:tcBorders")) is None
            assert cell.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    grid_pt = [int(col.get(qn("w:w"))) / 20.0
               for col in table._tbl.tblGrid.findall(qn("w:gridCol"))]
    edges = [25.5]
    for width in grid_pt:
        edges.append(edges[-1] + width)
    # Boundaries at the gutter midpoints: (395.9 + 431.3) / 2 and
    # (467.3 + 507.6) / 2, each within the twip they are rounded to.
    assert [abs(edge - expected) <= 0.05 for edge, expected in
            zip(edges, [25.5, 413.6, 487.45, 578.3])] == [True] * 4
    fmt = table.cell(0, 0).paragraphs[0].paragraph_format
    # Box symmetric about 378.4 inside 25.5-413.6: 413.6 - 378.4 = 35.2
    # each side, so 343.3 to 413.6 -- 317.8 in from the cell's left.
    assert round(fmt.left_indent.pt, 1) == 317.8
    assert fmt.right_indent is None
    # The last column, 487.5-578.3 about 518.8: 31.3 each side, so the
    # box is 487.5-550.1 and ends 28.2 short of the cell's right edge.
    fmt = table.cell(3, 2).paragraphs[0].paragraph_format
    assert fmt.left_indent is None
    assert round(fmt.right_indent.pt, 1) == 28.2
    grade = table.cell(1, 0).paragraphs[0].runs
    assert [(run.text, run.italic) for run in grade] == [("Grade", True)]
    assert table.cell(0, 0).paragraphs[0].runs[0].italic is not True


def test_a_key_value_grid_with_translation_rows_stays_key_value(tmp_path):
    """A bilingual biodata block -- 'Nama : Mr. Joel' over 'Name  Mr.
    Joel', 'Fakultas : Pertanian' over 'Faculty  Agriculture' -- has a
    colon on exactly half its lines and a clean label-to-value gutter
    down all four, so the columnar gate would take it as two columns.
    `kv_run_of` owns it, and the emitted table is the key/value one:
    three columns with the colon in its own cell and the translation
    dealt into the cells above it."""
    def line(top, text, words, font=_TES5_GRID_FONT):
        return {"block": "kv", "bbox": [words[0][0], top, words[-1][1], top + 8.0],
                "runs": [{"text": text, "words": words, "font": font}]}
    lines = [
        line(67.3, "Nama : Mr. Joel", [[36.9, 56.1], [141.7, 143.9],
                                       [150.2, 161.9], [163.7, 176.3]]),
        line(78.6, "Name Mr. Joel", [[36.9, 56.3], [150.2, 161.9],
                                     [163.7, 176.3]], _TES5_GRID_ITALIC),
        line(90.0, "Fakultas : Pertanian", [[36.9, 63.7], [141.7, 143.9],
                                            [150.2, 190.0]]),
        line(101.3, "Faculty Agriculture", [[36.9, 60.2], [150.2, 200.0]],
             _TES5_GRID_ITALIC),
    ]
    assert dl.columnar_groups(lines) is not None
    block = {"id": "kv", "bbox": [36.9, 67.3, 200.0, 109.3], "role": "body",
             "font": _TES5_GRID_FONT,
             "text": "Nama : Mr. Joel\nName Mr. Joel\nFakultas : Pertanian\n"
                     "Faculty Agriculture"}
    pack = _manual_fidelity_pack(tmp_path, [{
        "n": 1, "width": 595.28, "height": 841.89,
        "blocks": [block], "lines": lines}])
    document = Document(str(dl.to_docx_layout(pack, tmp_path / "kv.docx")))

    assert len(document.tables) == 1
    table = document.tables[0]
    assert [cell.text for cell in table.rows[0].cells] == [
        "Nama\nName", ":", "Mr. Joel\nMr. Joel"]


def _ir_item(block_id, bbox, text="x"):
    from dockit.convert.layout_ir import LayoutItem

    return LayoutItem(kind="paragraph", bbox=tuple(bbox),
                      payload={"block": {"id": block_id, "bbox": list(bbox),
                                         "text": text},
                               "source_block_id": block_id, "lines": ()})


def _ir_section(*columns):
    from dockit.convert.layout_ir import LayoutColumn, LayoutSection

    cols = []
    for items in columns:
        cols.append(LayoutColumn(
            bbox=(min(i.bbox[0] for i in items), min(i.bbox[1] for i in items),
                  max(i.bbox[2] for i in items), max(i.bbox[3] for i in items)),
            items=tuple(items)))
    return LayoutSection(
        bbox=(min(c.bbox[0] for c in cols), min(c.bbox[1] for c in cols),
              max(c.bbox[2] for c in cols), max(c.bbox[3] for c in cols)),
        columns=tuple(cols))


def _tes6_page2_ir():
    """`tes6` page 2's IR and blocks, as `build_page_layout` produces them
    (printed from the docpack: four sections inside the frame, the footer
    outside it)."""
    b01 = _ir_item("p0002_b01", [280.6, 24.0, 569.8, 136.5])
    b02 = _ir_item("p0002_b02", [25.5, 35.3, 132.3, 89.7])
    b03 = _ir_item("p0002_b03", [25.5, 116.1, 113.5, 136.5])
    b04 = _ir_item("p0002_b04", [23.1, 148.8, 277.8, 194.2])
    b05 = _ir_item("p0002_b05", [345.8, 218.2, 470.5, 249.8])
    b06 = _ir_item("p0002_b06", [31.2, 240.8, 82.4, 249.8])
    b07 = _ir_item("p0002_b07", [31.2, 314.6, 126.4, 334.9])
    b08 = _ir_item("p0002_b08", [399.7, 314.6, 539.2, 334.9])
    b09 = _ir_item("p0002_b09", [496.1, 800.7, 568.0, 809.7])
    sections = [_ir_section([b02, b03], [b01]), _ir_section([b04]),
                _ir_section([b06], [b05]), _ir_section([b07], [b08]),
                _ir_section([b09])]
    blocks = [item.payload["block"]
              for item in (b01, b02, b03, b04, b05, b06, b07, b08, b09)]
    return blocks, sections


TES6_FRAME = {"bbox": [22.68, 34.02, 572.6, 347.25], "width": 0.57,
              "stroke": True, "fill": None}


def test_a_frame_around_whole_sections_is_found():
    """`tes6` page 2's page frame encloses seven of the page's nine
    blocks: everything in IR sections 0..3. The footer is outside it, and
    the document number overhangs its top edge by 10.0pt of its own
    112.5pt height -- 91% of the block is inside, which is what
    `_mostly_inside` is for.

    Catches: against the stashed source `page_frame_box` does not exist
    (AttributeError), and the frame was drawn nowhere -- the rendered
    tes6 output PDF carried no rectangle at 22.7, 34.0, 572.6, 347.2."""
    blocks, sections = _tes6_page2_ir()
    assert dl.page_frame_box([TES6_FRAME], blocks, sections) == (0, TES6_FRAME)


def test_a_box_around_part_of_a_section_is_not_a_frame():
    """The gate, stated as the shape it refuses. `make_key_value_pdf`'s
    third rectangle [30, 418, 560, 538] holds its 'Semester' row and one
    stray paragraph -- items 5 and 6 of a SIX-item section whose other
    four (masthead, biodata, JUDUL SKRIPSI, PREDIKAT) sit outside it
    entirely. Wrapping that is not a frame around anything; it stays a
    `box_group`, warned about and not drawn, which is what
    test_a_key_value_table_emits_no_new_unmatched_box_warning pins."""
    items = [_ir_item("b1", [17.8, 43.1, 465.8, 57.1]),
             _ir_item("b2", [52.8, 101.1, 353.5, 207.1]),
             _ir_item("b3", [52.8, 269.1, 390.6, 295.1]),
             _ir_item("b4", [52.8, 347.1, 293.4, 357.1]),
             _ir_item("b5", [52.8, 431.1, 267.9, 441.1]),
             _ir_item("b6", [52.8, 491.1, 191.8, 501.1])]
    sections = [_ir_section(items)]
    blocks = [item.payload["block"] for item in items]
    box = {"bbox": [30.0, 418.0, 560.0, 538.0], "width": 0.6,
           "stroke": True, "fill": None}
    assert dl.page_frame_box([box], blocks, sections) is None


def test_a_box_around_one_block_is_not_a_frame():
    """One block inside a box is the `box_bbox` decoration
    `_emit_boxed_paragraph` already draws, and it must keep that path."""
    items = [_ir_item("b1", [60.0, 210.0, 500.0, 225.0])]
    sections = [_ir_section(items)]
    blocks = [item.payload["block"] for item in items]
    box = {"bbox": [50.0, 200.0, 520.0, 240.0], "width": 0.6,
           "stroke": True, "fill": None}
    assert dl.page_frame_box([box], blocks, sections) is None


def test_a_box_skipping_a_section_is_not_a_frame():
    """The sections a frame holds must be consecutive: a box that
    encloses the first and third of three, with a section of its own in
    between that it does not enclose, frames nothing."""
    inside_a = _ir_item("b1", [60.0, 100.0, 500.0, 120.0])
    outside = _ir_item("b2", [60.0, 200.0, 500.0, 220.0])
    inside_b = _ir_item("b3", [60.0, 300.0, 500.0, 320.0])
    sections = [_ir_section([inside_a]), _ir_section([outside]),
                _ir_section([inside_b])]
    blocks = [item.payload["block"] for item in (inside_a, outside, inside_b)]
    box = {"bbox": [50.0, 90.0, 520.0, 330.0], "width": 0.6,
           "stroke": True, "fill": None}
    # The middle section IS enclosed here, so the frame holds all three:
    assert dl.page_frame_box([box], blocks, sections) == (0, box)
    # Move it out of the box horizontally and the run is broken.
    outside.payload["block"]["bbox"] = [530.0, 200.0, 590.0, 220.0]
    assert dl.page_frame_box([box], blocks, sections) is None


def test_an_unstroked_or_filled_box_is_not_a_frame():
    blocks, sections = _tes6_page2_ir()
    unstroked = {**TES6_FRAME, "stroke": False}
    shaded = {**TES6_FRAME, "fill": "#eeeeee"}
    assert dl.page_frame_box([unstroked], blocks, sections) is None
    assert dl.page_frame_box([shaded], blocks, sections) is None


def _anchors(document):
    """Every anchored drawing in the document, as
    ``(x_pt, y_pt, w_pt, h_pt)``."""
    from docx.oxml.ns import qn

    found = []
    wp = ("{http://schemas.openxmlformats.org/drawingml/2006/"
          "wordprocessingDrawing}")
    for anchor in document.element.body.iter(f"{wp}anchor"):
        h = anchor.find(f"{wp}positionH/{wp}posOffset")
        v = anchor.find(f"{wp}positionV/{wp}posOffset")
        extent = anchor.find(f"{wp}extent")
        found.append((round(int(h.text) / 12700.0, 2),
                      round(int(v.text) / 12700.0, 2),
                      round(int(extent.get("cx")) / 12700.0, 2),
                      round(int(extent.get("cy")) / 12700.0, 2)))
    assert qn  # the import is what registers the w: prefix
    return found


def test_the_page_frame_and_an_empty_placeholder_are_drawn_at_their_own_geometry(
        tmp_path):
    """`tes6` page 2, reduced: the page frame around two bands, and the
    empty photo placeholder standing between the columns of the lower
    one. Neither can be held by the flow -- the frame is around a run of
    sections, one of which is a native two-column Word section, and OOXML
    has no way to put a section inside a table cell; the placeholder
    stands between two columns, not beside a single-column section, so
    `_box_beside_section` declines it. Both are drawn as anchored
    rectangles at the page coordinates the source gives them.

    Catches: against the stashed source the output carries no anchored
    drawing at all and the receipt reported the placeholder as a rule
    that "matched no block and was not drawn" -- and the rendered tes6
    PDF had neither rectangle (pdfplumber: 8 lines, 0 rects, 0 curves on
    the page; after: the same 8 lines plus the two frames at
    [22.7, 33.95, 572.6, 347.2] and [255.1, 243.75, 306.1, 311.8])."""
    from dockit.docpack import DocPack

    top_left = _fidelity_block("b1", (31.2, 240.8, 82.4, 249.8),
                               "Ketua Jurusan")
    top_right = _fidelity_block("b2", (345.8, 240.8, 470.5, 249.8),
                                "Ditetapkan di Pekanbaru")
    low_left = _fidelity_block("b3", (31.2, 314.6, 126.4, 334.9),
                               "Dr. Sierra Wiza")
    low_right = _fidelity_block("b4", (399.7, 314.6, 539.2, 334.9),
                                "Dr. Brayan Hammes")
    blocks = [top_left, top_right, low_left, low_right]
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.3, "height": 841.9,
                    "blocks": blocks, "lines": lines}])
    pack.write_page_graphics(1, {
        "rules": [],
        "boxes": [{"bbox": [22.68, 34.02, 572.6, 347.25], "width": 0.57,
                   "stroke": True, "fill": None},
                  {"bbox": [255.12, 243.78, 306.14, 311.81], "width": 0.57,
                   "stroke": True, "fill": None}]})

    document = Document(str(dl.to_docx_layout(
        DocPack.open(tmp_path / "manual-dp"), tmp_path / "frames.docx")))

    assert _anchors(document) == [(22.68, 34.02, 549.92, 313.23),
                                  (255.12, 243.78, 51.02, 68.03)]


def _anchor_frames_of(document):
    """Every anchored drawing as ``(relativeFrom, offset_pt)`` vertically."""
    wp = ("{http://schemas.openxmlformats.org/drawingml/2006/"
          "wordprocessingDrawing}")
    found = []
    for anchor in document.element.body.iter(f"{wp}anchor"):
        position = anchor.find(f"{wp}positionV")
        found.append((position.get("relativeFrom"),
                      round(int(position.find(f"{wp}posOffset").text)
                            / 12700.0, 2)))
    return found


def test_tes9_s_two_label_value_pairs_share_one_row(tmp_path):
    """`tes9`'s certificate, row B verbatim: 'diterima tahun' : '1940'
    beside 'dengan Nomor Induk Mahasiswa' : '1029384711', each label
    with its English translation under it.

    Ingest groups lines into a block by vertical gap and font size alone,
    so each label and the value beside it arrive as TWO lines of one
    block 4.64pt apart -- no line pitch at all. Emitted as two lines the
    row became six stacked ones: 'diterima tahun' / '1940' / 'enrolled',
    then 'dengan Nomor Induk Mahasiswa' / '1029384711' / 'with Student
    Registration Number'.

    The IR was never wrong about this: an item's bbox is the union of
    its lines either way, so both halves were already read as two
    columns of one section. Only the rendering of each block's own lines
    had to be fixed.

    The second pair's label is several words on purpose: it is what
    makes the label wider than its own column's left neighbour, and it
    is the shape the value's tab stop has to clear."""
    from dockit.docpack import DocPack

    left_pair = _fidelity_block("b10", (211.65, 250.05, 328.09, 265.19),
                                "diterima tahun\n1940")
    right_pair = _fidelity_block("b11", (388.7, 250.05, 630.19, 265.19),
                                 "dengan Nomor Induk Mahasiswa\n1029384711")
    left_note = _fidelity_block("b12", (210.9, 261.76, 247.18, 269.76),
                                "enrolled")
    right_note = _fidelity_block("b13", (387.95, 261.76, 532.05, 269.76),
                                 "with Student Registration Number")
    blocks = [left_pair, right_pair, left_note, right_note]
    lines = [
        _fidelity_line("b10", [211.65, 250.05, 288.14, 260.05],
                       "diterima tahun"),
        _fidelity_line("b10", [303.7, 254.69, 328.09, 265.19], "1940"),
        _fidelity_line("b11", [388.7, 250.05, 557.46, 260.05],
                       "dengan Nomor Induk Mahasiswa"),
        _fidelity_line("b11", [572.95, 254.69, 630.19, 265.19], "1029384711"),
        _fidelity_line("b12", list(left_note["bbox"]), "enrolled"),
        _fidelity_line("b13", list(right_note["bbox"]),
                       "with Student Registration Number"),
    ]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 842.0, "height": 595.5,
                    "blocks": blocks, "lines": lines}])

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        document = Document(str(dl.to_docx_layout(
            DocPack.open(tmp_path / "manual-dp"), tmp_path / "tes9row.docx")))

    assert len(document.tables) == 1, "the two pairs must share one row"
    left, right = document.tables[0].rows[0].cells
    assert [p.text for p in left.paragraphs] == [
        "diterima tahun\t1940", "enrolled"]
    assert [p.text for p in right.paragraphs] == [
        "dengan Nomor Induk Mahasiswa\t1029384711",
        "with Student Registration Number"]
    # The value is placed by a tab stop at its own x, not by spaces: the
    # gap is 15.5pt and the face that would set those spaces is a
    # substitute whose widths are not the source's.
    assert left.paragraphs[0].paragraph_format.tab_stops[0].position.pt > 0


def test_a_date_across_the_page_from_a_placeholder_is_not_one_row():
    """The other side of the rule. `tes7` page 1's date line and photo
    placeholder are one block whose two lines share 2.9pt of band --
    but they are 218.87pt apart, 18.2 times the font size, at opposite
    ends of the page. `tes6` page 1's footer legend and page number are
    394.97 and 397.47pt apart (44.2em) and overlap their bands MORE
    tightly than any of tes9's rows. Both must stay stacked."""
    def at(x0, top, x1, bottom):
        return {"bbox": [x0, top, x1, bottom], "runs": []}

    tes7 = [at(570.9, 449.4, 719.7, 461.4), at(294.6, 458.5, 352.0, 470.5)]
    assert len(dl.side_by_side_rows(tes7, 12.0)) == 2
    tes6 = [at(31.2, 349.5, 121.9, 358.5), at(519.4, 350.1, 572.6, 359.1)]
    assert len(dl.side_by_side_rows(tes6, 9.0)) == 2


def test_a_label_and_the_value_beside_it_are_one_row():
    def at(x0, top, x1, bottom):
        return {"bbox": [x0, top, x1, bottom], "runs": []}

    # `tes9`: 'di' | 'Surabaya', 31.98pt apart on an 11pt font.
    pair = [at(424.2, 217.37, 434.77, 228.37), at(466.75, 222.39, 516.55, 232.89)]
    assert len(dl.side_by_side_rows(pair, 11.0)) == 1
    # Without a font size the gap has no scale, so nothing is joined.
    assert len(dl.side_by_side_rows(pair, None)) == 2
    # A line to the LEFT of the one before it is not joined: a tab stop
    # cannot move text backwards.
    backwards = [at(466.75, 222.39, 516.55, 232.89),
                 at(424.2, 217.37, 434.77, 228.37)]
    assert len(dl.side_by_side_rows(backwards, 11.0)) == 2


def test_a_box_beside_the_flow_hangs_off_the_paragraph_it_stands_beside(
        tmp_path):
    """`tes10` page 1's three evaluation checkboxes, reduced.

    A page-positioned rectangle and a reflowed document do not agree for
    long: the boxes were drawn exactly where the source draws them
    (314.98, 328.83, 342.63) while the list items they belong to
    rendered 7.0-7.4pt lower, so every box sat most of a line above its
    own item -- which read as items 1 and 2's boxes crowding together
    and item 3 having none at all.

    Each box now hangs off the paragraph whose band it overlaps most, so
    the two drift together. The offset is measured from the top of that
    paragraph's BOX, which is above its first line by its own
    `space_before` -- that is what `relativeFrom="paragraph"` means, and
    measuring from the first line instead put the first two boxes a
    further 10.31pt up the page."""
    from dockit.docpack import DocPack

    intro = _fidelity_block("b1", (107.95, 293.78, 292.5, 305.78),
                            "Dengan hasil evaluasi sebagai berikut:")
    items = _fidelity_block("b2", (90.0, 316.09, 243.54, 341.89),
                            "1. Disetujui dengan Perbaikan,\n"
                            "2. Disetujui tanpa Perbaikan,")
    last = _fidelity_block("b3", (90.0, 343.69, 162.9, 355.69),
                           "3. Batal Ujian")
    blocks = [intro, items, last]
    lines = [_fidelity_line(intro["id"], intro["bbox"], intro["text"]),
             _fidelity_line(items["id"], [90.0, 316.09, 243.54, 328.09],
                            "1. Disetujui dengan Perbaikan,"),
             _fidelity_line(items["id"], [90.0, 329.89, 234.86, 341.89],
                            "2. Disetujui tanpa Perbaikan,"),
             _fidelity_line(last["id"], last["bbox"], last["text"])]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.5, "height": 842.0,
                    "blocks": blocks, "lines": lines}])
    pack.write_page_graphics(1, {
        "rules": [],
        "boxes": [{"bbox": [258.0, 314.98, 269.62, 324.73], "width": 2.0,
                   "stroke": True, "fill": "#ffffff"},
                  {"bbox": [258.02, 328.83, 269.65, 338.58], "width": 2.0,
                   "stroke": True, "fill": "#ffffff"},
                  {"bbox": [257.97, 342.63, 269.6, 352.38], "width": 2.0,
                   "stroke": True, "fill": "#ffffff"}]})

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        document = Document(str(dl.to_docx_layout(
            DocPack.open(tmp_path / "manual-dp"), tmp_path / "boxes.docx")))

    frames = _anchor_frames_of(document)
    assert len(frames) == 3, "every box must still be drawn"
    assert {kind for kind, _ in frames} == {"paragraph"}
    # Boxes 1 and 2 share the two-line item paragraph, whose box starts
    # its own space-before above line one -- 8.51pt, which is the
    # source's 10.31pt gap less the 1.80pt of `exact_line_lead` the
    # paragraph's own box already occupies above its first line. Box 3
    # belongs to the single-line paragraph below, whose box is exactly
    # its ink: no lead, and the full 1.80pt gap.
    assert frames == [("paragraph", round(314.98 - (316.09 - 8.51), 2)),
                      ("paragraph", round(328.83 - (316.09 - 8.51), 2)),
                      ("paragraph", round(342.63 - (343.69 - 1.8), 2))]


def test_a_scattered_box_group_is_still_only_reported(tmp_path):
    """The fallback, end to end: a box around two blocks that are part of
    a longer section is not drawn, and the receipt still says so.

    This one passes before AND after -- deliberately. It pins the
    behaviour the new gate must leave alone, which is the same thing
    test_a_box_around_several_blocks_is_reported_not_applied pins at the
    classification level and
    test_a_key_value_table_emits_no_new_unmatched_box_warning pins on the
    `make_key_value_pdf` fixture; both still pass unchanged, because the
    gate is narrower than "any box_group"."""
    import warnings as warnings_mod

    from dockit.docpack import DocPack

    blocks = [_fidelity_block("b1", (52.8, 43.1, 465.8, 57.1), "Masthead"),
              _fidelity_block("b2", (52.8, 101.1, 353.5, 115.1), "Biodata"),
              _fidelity_block("b3", (52.8, 431.1, 267.9, 441.1), "Semester"),
              _fidelity_block("b4", (52.8, 491.1, 191.8, 501.1), "Catatan")]
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.3, "height": 841.9,
                    "blocks": blocks, "lines": lines}])
    pack.write_page_graphics(1, {
        "rules": [],
        "boxes": [{"bbox": [30.0, 418.0, 560.0, 538.0], "width": 0.6,
                   "stroke": True, "fill": None}]})

    with warnings_mod.catch_warnings(record=True) as caught:
        warnings_mod.simplefilter("always")
        document = Document(str(dl.to_docx_layout(
            DocPack.open(tmp_path / "manual-dp"), tmp_path / "group.docx")))

    assert _anchors(document) == []
    assert any("enclose multiple blocks" in str(w.message) for w in caught)


def test_a_tier_three_run_is_fitted_to_its_source_ink(tmp_path, monkeypatch):
    """'Hal 1 dari 2' is 45.44pt of Segoe UI ink; set in DejaVu Sans (the
    fallback this test pins) it would be ~54pt. The run carries `w:w`
    and `w:spacing` that bring it back to 45.44."""
    from docx.oxml.ns import qn

    dejavu = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not dejavu.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    monkeypatch.setattr(dl, "_plan_fonts", lambda pack: {"Segoe UI": dl.fonts_embed.Plan(3, "DejaVu Sans", {"regular": dejavu})})
    line = {"block": "b1", "bbox": [504.5, 895.6, 549.94, 904.6],
            "runs": [{"text": "Hal 1 dari 2",
                      "words": [[504.5, 518.0], [520.0, 524.0], [526.0, 540.0], [542.0, 549.94]],
                      "font": {"name": "Segoe UI", "family": "Segoe UI", "size": 9.0}}]}
    block = _fidelity_block("b1", line["bbox"], "Hal 1 dari 2",
                            font={"family": "Segoe UI", "size": 9.0})
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [block], "lines": [line]}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "fit.docx")))

    run = next(p for p in document.paragraphs if p.text == "Hal 1 dari 2").runs[0]
    r_pr = run._r.rPr
    w = r_pr.find(qn("w:w"))
    assert w is not None and 70 <= int(w.get(qn("w:val"))) <= 95
    assert r_pr.find(qn("w:spacing")) is not None


def test_an_own_face_run_within_tolerance_is_not_fitted(tmp_path, monkeypatch):
    """A tier-1/2 run is set in the source's own face (or its metric
    clone), so its advances already match the ink to within the noise
    of bbox against advance width: no `w:w`. Here the ink is what DejaVu
    Sans sets 'Hal 1 dari 2' at, within `OWN_FACE_FIT_TOLERANCE`."""
    dejavu = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not dejavu.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    monkeypatch.setattr(dl, "_plan_fonts", lambda pack: {"Segoe UI": dl.fonts_embed.Plan(2, "Selawik", {"regular": dejavu})})
    natural = dl.fonts_embed.text_width("Hal 1 dari 2", 9.0, dejavu)
    block = _fidelity_block("b1", (10, 10, 10 + natural * 1.02, 19), "Hal 1 dari 2",
                            font={"family": "Segoe UI", "size": 9.0})
    line = _fidelity_line("b1", block["bbox"], "Hal 1 dari 2")
    line["runs"][0]["font"] = {"family": "Segoe UI", "size": 9.0}
    pack = _manual_fidelity_pack(tmp_path, [{"n": 1, "blocks": [block], "lines": [line]}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "nofit.docx")))

    run = next(p for p in document.paragraphs if p.text == "Hal 1 dari 2").runs[0]
    assert run._r.rPr is None or run._r.rPr.find(qn("w:w")) is None


def test_an_own_face_run_the_source_condensed_is_fitted(tmp_path, monkeypatch):
    """`holdout24`'s masthead: 'KEMENTERIAN PENDIDIKAN TINGGI, SAINS, DAN
    TEKNOLOGI' is 346pt of Liberation Serif Bold 14pt ink -- the
    generator set the line at ~75% horizontal scale -- while the face
    itself sets it at ~460pt. Embedded as its own face (tier 2) the run
    was not fitted at all, so it ran a quarter wider than the source
    and wrapped 'TEKNOLOGI' onto a second line in the masthead cell.
    A run whose ink is farther than `OWN_FACE_FIT_TOLERANCE` from its
    own face's setting is fitted like a tier-3 one."""
    dejavu = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not dejavu.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    monkeypatch.setattr(dl, "_plan_fonts", lambda pack: {"DejaVu Sans": dl.fonts_embed.Plan(2, "DejaVu Sans", {"regular": dejavu})})
    text = "KEMENTERIAN PENDIDIKAN TINGGI"
    natural = dl.fonts_embed.text_width(text, 14.0, dejavu)
    ink = natural * 0.75
    words = text.split()
    step = ink / len(words)
    line = {"block": "b1", "bbox": [50.0, 30.0, 50.0 + ink, 44.0],
            "runs": [{"text": text,
                      "words": [[50.0 + i * step, 50.0 + (i + 0.9) * step]
                                for i in range(len(words))],
                      "font": {"name": "DejaVuSans", "family": "DejaVu Sans", "size": 14.0}}]}
    block = _fidelity_block("b1", line["bbox"], text,
                            font={"family": "DejaVu Sans", "size": 14.0})
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.0, "height": 842.0,
                    "blocks": [block], "lines": [line]}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "condensed.docx")))

    run = next(p for p in document.paragraphs if p.text == text).runs[0]
    w = run._r.rPr.find(qn("w:w"))
    assert w is not None and 70 <= int(w.get(qn("w:val"))) <= 80


def test_a_tier_three_document_names_the_fallback_it_was_fitted_against(tmp_path, monkeypatch):
    """End to end, the tier-3 naming rule (spec §3.2): the file is
    embedded under the FALLBACK's name, the run is renamed to it, and the
    fit measured against it is on the run -- so Word does not set an
    installed Segoe UI at the scale computed for DejaVu Sans."""
    import zipfile

    from lxml import etree

    dejavu = _dejavu_or_skip()
    monkeypatch.setattr(dl, "_plan_fonts", lambda pack: {
        "Segoe UI": dl.fonts_embed.Plan(3, "DejaVu Sans", {"regular": dejavu})})
    line = {"block": "b1", "bbox": [504.5, 895.6, 549.94, 904.6],
            "runs": [{"text": "Hal 1 dari 2",
                      "words": [[504.5, 518.0], [520.0, 524.0], [526.0, 540.0], [542.0, 549.94]],
                      "font": {"name": "Segoe UI", "family": "Segoe UI", "size": 9.0}}]}
    block = _fidelity_block("b1", line["bbox"], "Hal 1 dari 2",
                            font={"family": "Segoe UI", "size": 9.0})
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [block], "lines": [line]}])

    out = dl.to_docx_layout(pack, tmp_path / "t3name.docx")

    run = next(p for p in Document(str(out)).paragraphs if p.text == "Hal 1 dari 2").runs[0]
    assert run.font.name == "DejaVu Sans"
    assert run._r.rPr.find(qn("w:w")) is not None
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(out) as z:
        table = etree.fromstring(z.read("word/fontTable.xml"))
        assert table.find("w:font[@w:name='DejaVu Sans']/w:embedRegular", ns) is not None
        assert table.find("w:font[@w:name='Segoe UI']/w:embedRegular", ns) is None


def test_the_plan_keeps_only_the_cuts_the_lines_use_and_regular(tmp_path, monkeypatch):
    """A cut no run names is 0.3-0.7 MB nobody sets: tes9's six families
    at four cuts each made a 3.8 MB docx from a 23 KB pdf."""
    files = {"regular": Path("R.ttf"), "bold": Path("B.ttf"),
             "italic": Path("I.ttf"), "bolditalic": Path("BI.ttf")}
    monkeypatch.setattr(dl.fonts_embed, "plan_for",
                        lambda family, pack, vendor_dir: dl.fonts_embed.Plan(2, family, files))
    block = _fidelity_block("b1", (10, 10, 100, 19), "x y",
                            font={"family": "Calibri", "size": 9.0})
    line = _fidelity_line("b1", block["bbox"], "x y")
    line["runs"] = [{"text": "x", "words": [[10, 50]],
                     "font": {"family": "Calibri", "size": 9.0, "italic": True}},
                    {"text": "y", "words": [[60, 100]],
                     "font": {"family": "Garamond", "size": 9.0, "bold": True}}]
    pack = _manual_fidelity_pack(tmp_path, [{"n": 1, "blocks": [block], "lines": [line]}])

    plans = dl._plan_fonts(pack)

    assert set(plans["Calibri"].files) == {"regular", "italic"}
    assert set(plans["Garamond"].files) == {"regular", "bold"}


def test_split_pieces_carry_their_ink_width():
    line = {"block": "b", "bbox": [0, 0, 100, 10],
            "runs": [{"text": "A B C D", "words": [[0, 5], [10, 15], [50, 55], [60, 70]],
                      "font": {"size": 8.0}}]}
    left, right = dl.split_at_x(line, 30.0)
    assert left[0]["ink"] == pytest.approx(15.0)
    assert right[0]["ink"] == pytest.approx(20.0)


def _tier_three_pack(tmp_path, monkeypatch, run, files):
    """A one-line pack whose family the test pins to a tier-3 plan
    holding `files`; returns the emitted run's `rPr` (or None)."""
    monkeypatch.setattr(dl, "_plan_fonts",
                        lambda pack: {"Segoe UI": dl.fonts_embed.Plan(3, "DejaVu Sans", files)})
    line = {"block": "b1", "bbox": [run["words"][0][0], 10, run["words"][-1][1], 19],
            "runs": [run]}
    block = _fidelity_block("b1", line["bbox"], run["text"],
                            font={"family": "Segoe UI", "size": 9.0})
    pack = _manual_fidelity_pack(tmp_path, [{"n": 1, "blocks": [block], "lines": [line]}])
    document = Document(str(dl.to_docx_layout(pack, tmp_path / "t3.docx")))
    paragraph = next(p for p in document.paragraphs if p.text.strip())
    return paragraph.runs[0]._r.rPr


def _dejavu_or_skip(cut="DejaVuSans.ttf"):
    path = Path("/usr/share/fonts/truetype/dejavu") / cut
    if not path.is_file():
        pytest.skip(f"{cut} not installed")
    return path


def test_a_paragraph_run_is_fitted_on_the_string_it_emits(tmp_path, monkeypatch):
    """Reviewer's reproduction: 'a b c d' whose last gap is 3.5pt -- wide
    against the run's own 1pt median, so `expand_wide_gaps` emits
    'a b c   d', but under the guard (2.5 DejaVu spaces at 9pt is 7.15pt).
    The fit must be of the emitted string: 71% for the raw one, 59% for
    the expanded, and the run is set in the expanded one."""
    dejavu = _dejavu_or_skip()
    run = {"text": "a b c d", "words": [[0, 4], [5, 9], [10, 14], [17.5, 21.5]],
           "font": {"family": "Segoe UI", "size": 9.0}}
    r_pr = _tier_three_pack(tmp_path, monkeypatch, run, {"regular": dejavu})

    emitted = dl.expand_wide_gaps(run)
    assert emitted == "a b c   d"
    expected = dl.fonts_embed.width_fit(emitted, 9.0, 21.5, dejavu)
    assert expected is not None
    assert int(r_pr.find(qn("w:w")).get(qn("w:val"))) == expected[0]
    assert expected[0] != dl.fonts_embed.width_fit("a b c d", 9.0, 21.5, dejavu)[0]


def test_a_bold_tier_three_run_is_measured_with_the_bold_cut(tmp_path, monkeypatch):
    regular = _dejavu_or_skip()
    bold = _dejavu_or_skip("DejaVuSans-Bold.ttf")
    run = {"text": "Hal 1 dari 2",
           "words": [[504.5, 518.0], [520.0, 524.0], [526.0, 540.0], [542.0, 549.94]],
           "font": {"family": "Segoe UI", "size": 9.0, "bold": True}}
    r_pr = _tier_three_pack(tmp_path, monkeypatch, run, {"regular": regular, "bold": bold})

    with_bold = dl.fonts_embed.width_fit("Hal 1 dari 2", 9.0, 45.44, bold)[0]
    with_regular = dl.fonts_embed.width_fit("Hal 1 dari 2", 9.0, 45.44, regular)[0]
    assert with_bold != with_regular
    assert int(r_pr.find(qn("w:w")).get(qn("w:val"))) == with_bold


def test_a_run_with_a_wide_gap_is_not_fitted(tmp_path, monkeypatch):
    """tes12's 'T P' (37.6pt between two 9pt words) would be scaled
    371% to fill its gap; the guard refuses a gap of 2.5 fallback spaces
    (7.15pt in DejaVu Sans at 9pt) or more."""
    dejavu = _dejavu_or_skip()
    run = {"text": "T P", "words": [[10.0, 15.8], [53.4, 57.4]],
           "font": {"family": "Segoe UI", "size": 9.0}}
    r_pr = _tier_three_pack(tmp_path, monkeypatch, run, {"regular": dejavu})
    assert r_pr is None or r_pr.find(qn("w:w")) is None


def test_a_run_whose_words_disagree_with_its_text_is_not_fitted(tmp_path, monkeypatch):
    dejavu = _dejavu_or_skip()
    run = {"text": "Hal 1 dari 2", "words": [[10.0, 30.0], [32.0, 55.0]],
           "font": {"family": "Segoe UI", "size": 9.0}}
    r_pr = _tier_three_pack(tmp_path, monkeypatch, run, {"regular": dejavu})
    assert r_pr is None or r_pr.find(qn("w:w")) is None


def _furniture_text(paragraph) -> str:
    """A header/footer paragraph's visible text, page-number fields
    included: `Paragraph.text` reads only the direct `w:r` children, and
    a `w:fldSimple` keeps its cached result in a run of its own."""
    from docx.oxml.ns import qn
    return "".join(t.text or "" for t in paragraph._p.iter(qn("w:t")))


def test_edge_zone_blocks_split_a_page_into_body_header_and_footer():
    """The bottom zone of a 935.43pt page starts at 879.3. The straddling
    block ends 12.6 above 'Hal', the table in the zone stands 12.4 from
    both footer lines: every gap clears `FURNITURE_GAP`, so the zone
    alone decides."""
    body = _fidelity_block("body", (59.5, 396.2, 531.2, 872.4), "rows")
    hal = _fidelity_block("hal", (504.5, 895.6, 549.9, 904.6), "Hal 1 dari 2")
    powered = _fidelity_block("pw", (2.8, 933.4, 19.0, 934.4), "Powered by TCPDF")
    header = _fidelity_block("hdr", (200.0, 10.0, 400.0, 20.0), "UNIVERSITAS")
    straddle = _fidelity_block("s", (59.5, 860.0, 531.2, 883.0), "half in")
    table = _fidelity_block("t1", (30.0, 917.0, 200.0, 921.0), "[table t1]",
                            role="table", table_id="t1")

    body_blocks, head, foot = dl.edge_zone_blocks(
        [powered, header, body, hal, straddle, table], 935.43)

    assert [b["id"] for b in body_blocks] == ["body", "s", "t1"]
    assert [b["id"] for b in head] == ["hdr"]
    assert [b["id"] for b in foot] == ["hal", "pw"]


def test_a_heading_in_the_zone_is_never_furniture():
    """`text_pdf`: fpdf2's default margin puts an 18pt heading at
    y 31.5-49.5 of A4's 50.5pt zone."""
    heading = _fidelity_block("h", (31.2, 31.5, 278.3, 49.5), "Quarterly",
                              role="heading")
    body = _fidelity_block("b", (31.2, 100.0, 564.1, 120.0), "text")

    body_blocks, head, foot = dl.edge_zone_blocks([heading, body], 841.89)

    assert [b["id"] for b in body_blocks] == ["h", "b"]
    assert head == [] and foot == []


def test_a_candidate_sharing_a_band_with_a_body_block_stays_body():
    """`tes5` page 1's 2x2 top band: the first row (34.2-43.2) is wholly
    in the zone, the second (43.2-51.2) straddles it. Their spans
    touch, so the first row stays with the second."""
    boxes = [(36.9, 34.2, 184.6, 43.2), (413.9, 34.2, 547.3, 43.2),
             (36.9, 43.2, 142.2, 51.2), (413.9, 43.2, 526.1, 51.2)]
    blocks = [_fidelity_block(f"b{i}", box, "label") for i, box in enumerate(boxes)]
    below = _fidelity_block("body", (36.9, 200.0, 547.3, 210.0), "isi")

    body_blocks, head, foot = dl.edge_zone_blocks(blocks + [below], 841.9)

    assert [b["id"] for b in body_blocks] == ["b0", "b1", "b2", "b3", "body"]
    assert head == [] and foot == []


def test_a_candidate_within_the_gap_of_a_body_block_stays_body():
    """`tes9`: a signature's name ends at 560.6 on a 595.3pt page and
    its 'NIDN.' line starts 4.1 lower, inside the zone (from 559.6);
    the line stays with its name. A block a full gap below both is
    still furniture -- and one that would have been cut off from the
    name is pulled down with the line it stands 1.8pt under (the
    fixpoint); 'Powered by TCPDF' stands 12.3 below that and stays."""
    name = _fidelity_block("name", (147.6, 550.0, 200.0, 560.6), "Nama")
    nidn = _fidelity_block("nidn", (147.6, 564.7, 178.9, 575.2), "NIDN.")
    under = _fidelity_block("under", (147.6, 577.0, 178.9, 581.0), "sub")
    powered = _fidelity_block("pw", (2.8, 593.3, 19.0, 594.3), "Powered by TCPDF")

    body_blocks, head, foot = dl.edge_zone_blocks(
        [name, nidn, under, powered], 595.3)

    assert [b["id"] for b in body_blocks] == ["name", "nidn", "under"]
    assert [b["id"] for b in foot] == ["pw"]

    # The same split whatever order the blocks arrive in.
    assert dl.edge_zone_blocks([powered, under, nidn, name], 595.3)[2] == [powered]

    # 12pt exactly is cut off; a hair less is not.
    far = _fidelity_block("far", (147.6, 572.6, 178.9, 580.0), "far")
    assert [b["id"] for b in dl.edge_zone_blocks([name, far], 595.3)[2]] == ["far"]
    near = _fidelity_block("near", (147.6, 572.5, 178.9, 580.0), "near")
    assert dl.edge_zone_blocks([name, near], 595.3)[2] == []


def test_a_line_beside_an_image_stays_body():
    """A letterhead: the address line at y 30-42 is wholly in A4's zone
    and 58pt clear of the body text, but it shares its span with the
    logo at y 20-60 -- the page's images are body for the demotion, and
    an image is never furniture."""
    line = _fidelity_block("addr", (120.0, 30.0, 400.0, 42.0), "Jl. Raya No. 1")
    body = _fidelity_block("body", (59.5, 100.0, 531.2, 110.0), "isi")

    with_logo = dl.edge_zone_blocks([line, body], 841.89, [[40.0, 20.0, 100.0, 60.0]])
    assert [b["id"] for b in with_logo[0]] == ["addr", "body"] and with_logo[1] == []
    # Without the logo, the same line is the header.
    assert [b["id"] for b in dl.edge_zone_blocks([line, body], 841.89)[1]] == ["addr"]


def test_a_page_with_no_body_has_no_furniture():
    """`annot_image_pdf`: 'Sealed Document' at y 32.4-44.4 is the page's
    only text, and there is nothing for it to be the header of."""
    only = _fidelity_block("only", (31.2, 32.4, 126.6, 44.4), "Sealed Document")
    assert dl.edge_zone_blocks([only], 841.89) == ([only], [], [])


def test_a_numbered_footer_becomes_page_fields():
    assert dl._page_number_runs("Hal 1 dari 2") == [
        ("Hal ", None), ("1", "PAGE"), (" dari ", None), ("2", "NUMPAGES")]
    assert dl._page_number_runs("Halaman 3 / 10") == [
        ("Halaman ", None), ("3", "PAGE"), (" / ", None), ("10", "NUMPAGES")]
    assert dl._page_number_runs("Page 2 of 2") == [
        ("Page ", None), ("2", "PAGE"), (" of ", None), ("2", "NUMPAGES")]
    # `tes6`'s bilingual footer: the prefix runs up to the first digit.
    assert dl._page_number_runs("Halaman/ Page : 2/2") == [
        ("Halaman/ Page : ", None), ("2", "PAGE"), ("/", None), ("2", "NUMPAGES")]
    assert dl._page_number_runs("Dicetak 01/01/2026") is None
    assert dl._page_number_runs("Halal 1/2") is None
    assert dl._page_number_runs("Powered by TCPDF") is None
    assert dl._page_number_runs("Hal 1") is None


def test_the_footer_leaves_the_body_and_lands_in_the_section_footer(tmp_path):
    """`tes12` page 1: 'Hal 1 dari 2' and the 1pt 'Powered by TCPDF' line
    are the page's furniture. The body flows without them, the section's
    footer holds them at their own x and distance from the page's foot,
    and the body's bottom margin keeps the flow above the footer."""
    from docx.oxml.ns import qn

    body = _fidelity_block("body", (59.5, 396.2, 531.2, 405.2), "KURINS10 Pendidikan")
    hal = _fidelity_block("hal", (504.5, 895.6, 549.94, 904.6), "Hal 1 dari 2")
    powered = _fidelity_block("pw", (2.8, 933.4, 19.0, 934.4), "Powered by TCPDF")
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in (body, hal, powered)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [body, hal, powered], "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "footer.docx")))

    texts = [p.text for p in document.paragraphs]
    assert "Hal 1 dari 2" not in texts and "Powered by TCPDF" not in texts
    section = document.sections[0]
    assert section.footer.is_linked_to_previous is False
    footer_paragraphs = [p for p in section.footer.paragraphs]
    assert [_furniture_text(p) for p in footer_paragraphs] == [
        "Hal 1 dari 2", "Powered by TCPDF"]
    hal_p = footer_paragraphs[0]
    # x: the page's left margin is the ink's own leftmost, 2.8 here.
    assert hal_p.paragraph_format.left_indent.pt == pytest.approx(504.5 - 2.8, abs=0.05)
    fields = hal_p._p.findall(".//" + qn("w:fldSimple"))
    assert [f.get(qn("w:instr")).strip() for f in fields] == ["PAGE", "NUMPAGES"]
    assert section.footer_distance.pt == pytest.approx(935.43 - 934.4, abs=0.05)
    # The body's bottom margin reaches the footer's top, so the flow
    # cannot run into it; the body is not walled off above its content.
    assert section.bottom_margin.pt >= 935.43 - 895.6 - 0.05
    body_p = next(p for p in document.paragraphs if p.text == "KURINS10 Pendidikan")
    assert body_p.paragraph_format.space_before.pt < 300


def test_a_repeated_header_lands_in_the_section_header(tmp_path):
    header = _fidelity_block("hdr", (200.0, 10.0, 400.0, 20.0), "UNIVERSITAS")
    body = _fidelity_block("body", (59.5, 100.0, 531.2, 110.0), "isi")
    lines = [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in (header, body)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 842.0,
                    "blocks": [header, body], "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "header.docx")))

    section = document.sections[0]
    assert section.header.is_linked_to_previous is False
    assert [p.text for p in section.header.paragraphs] == ["UNIVERSITAS"]
    assert section.header_distance.pt <= 10.0 + 0.05
    assert section.top_margin.pt >= 20.0 - 0.05
    assert "UNIVERSITAS" not in [p.text for p in document.paragraphs]


def test_every_section_of_a_page_carries_the_same_footer(tmp_path):
    """A page with a native two-column band produces several Word
    sections; a reader may take a page's footer from any of them, so all
    of them carry it, unlinked."""
    hal = _fidelity_block("hal", (504.5, 895.6, 549.94, 904.6), "Hal 1 dari 2")
    left = _fidelity_block("l", (40.0, 100.0, 250.0, 400.0), "kiri\n" * 10)
    right = _fidelity_block("r", (300.0, 100.0, 540.0, 400.0), "kanan\n" * 10)
    below = _fidelity_block("b", (40.0, 450.0, 540.0, 460.0), "bawah")
    lines = []
    for block in (left, right):
        for i in range(10):
            lines.append(_fidelity_line(
                block["id"],
                [block["bbox"][0], 100.0 + 30 * i, block["bbox"][2], 110.0 + 30 * i],
                "kiri" if block is left else "kanan"))
    lines += [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in (below, hal)]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [left, right, below, hal], "lines": lines}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "multi.docx")))

    assert len(document.sections) >= 2
    first = document.sections[0]
    for section in document.sections:
        assert section.footer.is_linked_to_previous is False
        assert [_furniture_text(p) for p in section.footer.paragraphs] == ["Hal 1 dari 2"]
        # And the same geometry: a per-section drift of the distance or
        # the margin would move the footer between the page's sections.
        assert section.footer_distance.pt == pytest.approx(first.footer_distance.pt)
        assert section.bottom_margin.pt == pytest.approx(first.bottom_margin.pt)


def test_a_page_without_furniture_does_not_inherit_the_previous_page_s(tmp_path):
    """`tes3`: page 1 carries a header line, page 2 none. A new Word
    section inherits the previous section's header unless it holds a
    definition of its own, so page 2 gets an empty one, and so does
    every page after it: once a document has a header, no page may be
    left to inherit."""
    header = _fidelity_block("hdr", (200.0, 10.0, 400.0, 20.0), "UNIVERSITAS")
    body1 = _fidelity_block("b1", (59.5, 100.0, 531.2, 110.0), "isi satu")
    body2 = _fidelity_block("b2", (59.5, 100.0, 531.2, 110.0), "isi dua")
    body3 = _fidelity_block("b3", (59.5, 100.0, 531.2, 110.0), "isi tiga")
    pages = [{"n": n, "width": 595.28, "height": 842.0, "blocks": blocks,
              "lines": [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]}
             for n, blocks in ((1, [header, body1]), (2, [body2]), (3, [body3]))]
    pack = _manual_fidelity_pack(tmp_path, pages)

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "inherit.docx")))

    first, second, third = document.sections
    assert [p.text for p in first.header.paragraphs] == ["UNIVERSITAS"]
    assert second.header.is_linked_to_previous is False
    assert [p.text for p in second.header.paragraphs if p.text] == []
    assert [p.text for p in third.header.paragraphs if p.text] == []
    # No footer anywhere: nothing was written for one.
    assert all(s.footer.is_linked_to_previous for s in document.sections)


def test_a_tier_three_footer_line_is_fitted_like_a_body_run(tmp_path, monkeypatch):
    """`tes12`'s 'Hal 1 dari 2' as the page's footer: each piece of the
    page-number line -- text and field alike -- carries the ONE fit of
    the whole run, and the paragraph takes the page's right margin as
    the body paragraph did (`page_edge_right_indent`)."""
    from docx.oxml.ns import qn

    dejavu = _dejavu_or_skip()
    monkeypatch.setattr(dl, "_plan_fonts", lambda pack: {
        "Segoe UI": dl.fonts_embed.Plan(3, "DejaVu Sans", {"regular": dejavu})})
    line = {"block": "hal", "bbox": [504.5, 895.6, 549.94, 904.6],
            "runs": [{"text": "Hal 1 dari 2",
                      "words": [[504.5, 518.0], [520.0, 524.0], [526.0, 540.0], [542.0, 549.94]],
                      "font": {"name": "Segoe UI", "family": "Segoe UI", "size": 9.0}}]}
    hal = _fidelity_block("hal", line["bbox"], "Hal 1 dari 2",
                          font={"family": "Segoe UI", "size": 9.0})
    body = _fidelity_block("body", (39.7, 100.0, 300.0, 109.0), "Nama : Dinda")
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [body, hal],
                    "lines": [_fidelity_line("body", body["bbox"], body["text"]), line]}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "fitfoot.docx")))

    footer = document.sections[0].footer.paragraphs[0]
    assert _furniture_text(footer) == "Hal 1 dari 2"
    scales = [int(r.find(qn("w:rPr")).find(qn("w:w")).get(qn("w:val")))
              for r in footer._p.iter(qn("w:r"))]
    assert len(scales) == 4 and len(set(scales)) == 1 and 70 <= scales[0] <= 95
    assert footer.paragraph_format.right_indent.pt == pytest.approx(
        -(595.28 - 549.94), abs=0.05)


def test_a_furniture_block_without_line_records_keeps_its_text(tmp_path):
    """An OCR'd page carries no line records. Its footer block must not
    be emitted as an empty paragraph: the block's own text and font
    stand in, as they do for a body paragraph."""
    body = _fidelity_block("body", (59.5, 100.0, 531.2, 110.0), "isi")
    hal = _fidelity_block("hal", (504.5, 895.6, 549.94, 904.6), "Hal 1 dari 2")
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43, "ocr_conf": 0.9,
                    "blocks": [body, hal], "lines": []}])

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        document = Document(str(dl.to_docx_layout(pack, tmp_path / "ocr.docx")))

    assert [p.text for p in document.paragraphs if p.text] == ["isi"]
    footer = document.sections[0].footer
    assert footer.is_linked_to_previous is False
    assert [_furniture_text(p) for p in footer.paragraphs] == ["Hal 1 dari 2"]


def test_a_header_line_with_a_font_change_keeps_its_space(tmp_path):
    """A letterhead line split into a bold run and a regular one: the
    space between them is stored nowhere but the word positions, and
    `run_lead_spaces` restores it in the flow. The header takes the
    same path, so it does not read 'UNIVERSITASNEGERI SURABAYA'."""
    header = _fidelity_block("hdr", (150.0, 10.0, 460.0, 20.0),
                             "UNIVERSITAS NEGERI SURABAYA JAWA TIMUR")
    line = {"block": "hdr", "bbox": [150.0, 10.0, 460.0, 20.0], "runs": [
        {"text": "UNIVERSITAS", "words": [[150.0, 230.0]],
         "font": {"name": "Times New Roman", "size": 10.0, "bold": True}},
        {"text": "NEGERI SURABAYA JAWA TIMUR",
         "words": [[233.0, 280.0], [283.0, 350.0], [353.0, 400.0], [403.0, 460.0]],
         "font": {"name": "Times New Roman", "size": 10.0, "bold": False}}]}
    body = _fidelity_block("body", (59.5, 100.0, 531.2, 110.0), "isi")
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 842.0,
                    "blocks": [header, body],
                    "lines": [line, _fidelity_line("body", body["bbox"], "isi")]}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "lead.docx")))

    paragraph = document.sections[0].header.paragraphs[0]
    assert _furniture_text(paragraph) == "UNIVERSITAS NEGERI SURABAYA JAWA TIMUR"
    assert [r.font.bold for r in paragraph.runs] == [True, False]


def test_an_empty_furniture_definition_costs_the_page_nothing(tmp_path):
    """Page 1 carries 'Hal 1 dari 2'; page 2 has no footer and its 61
    nine-point lines reach y 909 of 935.43. Page 2's empty footer
    definition -- there so it does not inherit page 1's -- must not
    cost the page anything: the paragraph is sized as a section break's
    (exact 1pt, no space) and the footer distance is 0 on EVERY section
    of the page, so the next furniture-less page inherits nothing
    either. With page 1's 30.85pt distance and a `Footer`-styled
    paragraph, LibreOffice pushed two lines onto a third page."""
    from docx.oxml.ns import qn

    font = {"family": "Segoe UI", "size": 9.0}
    body1 = _fidelity_block("p1body", (59.5, 100.0, 531.2, 109.0), "isi satu", font=font)
    hal = _fidelity_block("p1hal", (504.5, 895.6, 549.94, 904.6), "Hal 1 dari 2", font=font)
    blocks2 = [_fidelity_block(f"p2b{i:02d}", (59.5, 60.0 + 14.0 * i, 300.0, 69.0 + 14.0 * i),
                               f"baris {i}", font=font) for i in range(61)]
    assert blocks2[-1]["bbox"][3] == pytest.approx(909.0)
    pages = [{"n": n, "width": 595.28, "height": 935.43, "blocks": blocks,
              "lines": [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]}
             for n, blocks in ((1, [body1, hal]), (2, blocks2), (3, [body1]))]
    pack = _manual_fidelity_pack(tmp_path, pages)

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "inherit.docx")))

    first, *rest = document.sections
    assert first.footer_distance.pt == pytest.approx(935.43 - 904.6, abs=0.05)
    assert rest
    for section in rest:
        assert section.footer.is_linked_to_previous is False
        assert section.footer_distance.pt == 0
        paragraphs = section.footer.paragraphs
        assert [p.text for p in paragraphs] == [""]
        fmt = paragraphs[0].paragraph_format
        assert fmt.line_spacing.pt == pytest.approx(1.0)
        assert fmt.space_before.pt == 0 and fmt.space_after.pt == 0
        spacing = paragraphs[0]._p.find(qn("w:pPr")).find(qn("w:spacing"))
        assert spacing.get(qn("w:lineRule")) == "exact"
    # The empty definition sits under the page's own margin: nothing
    # was added to it for a footer the page does not have.
    assert rest[0].bottom_margin.pt == pytest.approx(dl.bottom_margin(935.43, 909.0), abs=0.05)


def test_two_furniture_blocks_on_one_baseline_sit_abreast(tmp_path):
    """A report footer: 'Dicetak ...' at the left and 'Hal 1 dari 2' at
    the right, one baseline. Two paragraphs would stack them on two
    lines; they go into ONE borderless 1x2 row -- the body's own row
    container -- with the page fields in the right cell, and the
    bottom margin floor is the band's top, not a stacked sum."""
    from docx.oxml.ns import qn

    font = {"family": "Segoe UI", "size": 9.0}
    body = _fidelity_block("body", (59.5, 100.0, 531.2, 109.0), "isi satu", font=font)
    body2 = _fidelity_block("body2", (59.5, 860.0, 531.2, 869.0), "isi akhir", font=font)
    left = _fidelity_block("dicetak", (59.5, 895.6, 160.0, 904.6), "Dicetak 01/01/2026", font=font)
    hal = _fidelity_block("hal", (504.5, 895.6, 549.94, 904.6), "Hal 1 dari 2", font=font)
    blocks = [body, body2, left, hal]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43, "blocks": blocks,
                    "lines": [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "abreast.docx")))

    section = document.sections[0]
    footer = section.footer
    assert footer.is_linked_to_previous is False
    assert [p.text for p in footer.paragraphs if p.text] == []
    assert len(footer.tables) == 1
    row = footer.tables[0].rows[0]
    assert len(row.cells) == 2
    texts = [[_furniture_text(p) for p in cell.paragraphs] for cell in row.cells]
    assert texts == [["Dicetak 01/01/2026"], ["Hal 1 dari 2"]]
    fields = row.cells[1]._tc.findall(".//" + qn("w:fldSimple"))
    assert [f.get(qn("w:instr")).strip() for f in fields] == ["PAGE", "NUMPAGES"]
    assert row.cells[0]._tc.findall(".//" + qn("w:fldSimple")) == []
    # The frame is the body's: borderless, fixed, cells at the gutter's
    # midpoint; each partner keeps its own x as an indent from its cell.
    assert footer.tables[0].style is None or footer.tables[0].style.name == "Normal Table"
    left_cell, right_cell = row.cells
    hal_fmt = right_cell.paragraphs[0].paragraph_format
    boundary = (160.0 + 504.5) / 2.0
    assert hal_fmt.left_indent.pt == pytest.approx(504.5 - boundary, abs=0.1)
    assert left_cell.paragraphs[0].paragraph_format.left_indent is None
    # The part ends in a paragraph after the table, as Word writes one,
    # sized as a break: the row's foot is that 1pt above the footer's,
    # and the distance accounts for it. One line high: the floor is the
    # band's top, not a stacked sum.
    trailing = footer._element[-1]
    assert trailing.tag == qn("w:p")
    assert footer.paragraphs[-1].paragraph_format.line_spacing.pt == pytest.approx(1.0)
    assert section.footer_distance.pt == pytest.approx(935.43 - 904.6 - 1.0, abs=0.05)
    assert section.bottom_margin.pt >= 935.43 - 895.6 - 0.05
    assert section.bottom_margin.pt < 935.43 - 895.6 + 1.0


def test_a_rule_under_a_header_line_becomes_its_border(tmp_path):
    """A letterhead line with a 1pt rule 2pt under it and no logo: the
    line is the section header, and the rule goes with it as the same
    bottom `w:pBdr` a body paragraph would carry -- not dropped with a
    'matched no block' warning, and not drawn a second time in the
    body."""
    from docx.oxml.ns import qn

    font = {"family": "Times New Roman", "size": 12.0}
    header = _fidelity_block("hdr", (100.0, 20.0, 495.0, 32.0), "UNIVERSITAS NEGERI", font=font)
    body = _fidelity_block("body", (59.5, 100.0, 531.2, 112.0), "isi", font=font)
    blocks = [header, body]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 841.89, "blocks": blocks,
                    "lines": [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]}])
    pack.write_page_graphics(1, {"rules": [{"bbox": [59.5, 34.0, 531.2, 34.0],
                                            "width": 1.0, "dir": "h"}], "boxes": []})

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        document = Document(str(dl.to_docx_layout(pack, tmp_path / "rule.docx")))

    assert not [w for w in caught if "matched no block" in str(w.message)]
    section = document.sections[0]
    assert [p.text for p in section.header.paragraphs] == ["UNIVERSITAS NEGERI"]
    p_pr = section.header.paragraphs[0]._p.find(qn("w:pPr"))
    borders = p_pr.find(qn("w:pBdr"))
    assert borders is not None
    bottom = borders.find(qn("w:bottom"))
    assert bottom is not None and bottom.get(qn("w:sz")) == "8"
    assert [c.tag for c in borders] == [qn("w:bottom")]
    # The body holds the one paragraph it had, and no rule of its own.
    assert [p.text for p in document.paragraphs if p.text] == ["isi"]
    assert not [p for p in document.paragraphs
                if p._p.find(qn("w:pPr")) is not None
                and p._p.find(qn("w:pPr")).find(qn("w:pBdr")) is not None]


def test_a_rule_under_an_abreast_footer_block_borders_its_cell(tmp_path):
    """The decorated case of the abreast row: a rule 2pt under the
    left block of the row lands on that cell's paragraph as its bottom
    border, and on nothing else."""
    from docx.oxml.ns import qn

    font = {"family": "Segoe UI", "size": 9.0}
    body = _fidelity_block("body", (59.5, 100.0, 531.2, 109.0), "isi satu", font=font)
    left = _fidelity_block("dicetak", (59.5, 895.6, 160.0, 904.6), "Dicetak 01/01/2026", font=font)
    hal = _fidelity_block("hal", (504.5, 895.6, 549.94, 904.6), "Hal 1 dari 2", font=font)
    blocks = [body, left, hal]
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43, "blocks": blocks,
                    "lines": [_fidelity_line(b["id"], b["bbox"], b["text"]) for b in blocks]}])
    # Wider than the left block's ink by more than `ALIGN_TOL` at each
    # end, so it is a border and not the text's own `w:u` underline.
    pack.write_page_graphics(1, {"rules": [{"bbox": [50.0, 906.6, 170.0, 906.6],
                                            "width": 0.5, "dir": "h"}], "boxes": []})

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        document = Document(str(dl.to_docx_layout(pack, tmp_path / "rowrule.docx")))

    assert not [w for w in caught if "matched no block" in str(w.message)]
    row = document.sections[0].footer.tables[0].rows[0]
    left_p, right_p = row.cells[0].paragraphs[0], row.cells[1].paragraphs[0]
    assert left_p._p.find(qn("w:pPr")).find(qn("w:pBdr")) is not None
    assert right_p._p.find(qn("w:pPr")).find(qn("w:pBdr")) is None


def _rule(x0, top, x1, bottom=None, width=0.0):
    return {"bbox": [x0, top, x1, top + 0.48 if bottom is None else bottom],
            "width": width, "dir": "h"}


def test_a_filled_bar_over_a_point_tall_is_a_thick_rule():
    """Job a1d5fcd8's letterhead: the ingest reports a painted bar with
    width 0 and its thickness in the bbox. A hairline-sized one keeps the
    hairline the tables were calibrated on."""
    assert dl._rule_width(_rule(38.0, 96.6, 550.0, 98.88)) == 2.28
    assert dl._rule_width(_rule(38.0, 102.48, 550.0, 103.2)) == 0.0
    assert dl._rule_width(_rule(38.0, 102.48, 550.0, 103.2, width=0.75)) == 0.75


def test_a_thin_second_stroke_beyond_the_underline_gap_completes_a_double_rule():
    """a1d5fcd8: a 2.3pt bar 8.6pt under the block and a 0.7pt line 5.9pt
    further down, whose top is 14.5pt from the block -- past
    UNDERLINE_MAX_GAP, and top-to-top past DOUBLE_RULE_MAX_GAP -- yet
    stroke edge to stroke edge only 3.6pt apart: one double rule. Before,
    the thin one was 'matched no block' and the pair drew as one line."""
    blocks = [_blk("kop", "body", [169.0, 59.0, 472.0, 88.0])]
    rules = [_rule(38.0, 96.6, 550.0, 98.88), _rule(38.0, 102.48, 550.0, 103.2)]
    deco, warnings = dl.classify_decorations(blocks, rules, [], [44.0, 570.0])
    assert deco["kop"]["underline_double"] is True
    assert deco["kop"]["underline"] == 2.28
    assert deco["kop"]["double_span"] == 6.6
    assert deco["kop"]["underline_bbox"] == [38.0, 96.6, 550.0, 103.2]
    assert warnings == []


def _lihs_summary_lines():
    """Job 4be8866f's SKS/AM/IP summary: 'SKS' centred over the 'Beban'
    and 'Lulus' columns, 'AM' and 'IP' 14pt apart -- under the block
    gutter -- and a header row of two words."""
    font = {"name": "F1", "size": 9.0}

    def line(top, text, words):
        return {"block": "b06", "bbox": [words[0][0], top, words[-1][1], top + 9.0],
                "runs": [{"text": text, "words": words, "font": font}]}
    return [
        line(465.0, "SKS AM IP", [[155.06, 175.4], [207.58, 221.6], [232.4, 241.13]]),
        line(477.0, "Beban Lulus", [[122.06, 150.1], [169.0, 192.2]]),
        line(489.0, "Semester 20 20 80 4",
             [[52.77, 94.7], [122.06, 132.96], [169.0, 179.77], [207.58, 217.6], [232.4, 237.1]]),
        line(501.0, "Kumult. 20 20 80 4",
             [[52.77, 86.0], [122.06, 132.96], [169.0, 179.77], [207.58, 217.6], [232.4, 237.1]]),
        line(513.0, "SKS yad 24", [[52.77, 72.0], [75.0, 91.0], [122.06, 132.96]]),
    ]


def test_a_grid_with_a_spanning_header_and_two_narrow_columns_is_columnar():
    """Columns come from the fullest rows, so the header 'SKS' bridging
    'Beban'/'Lulus' no longer fuses them; 'AM'/'IP' split on the gap every
    fullest row leaves; the header words widen their columns."""
    groups = dl.columnar_groups(_lihs_summary_lines())
    assert groups is not None
    assert [(round(a, 2), round(b, 2)) for a, b in groups] == [
        (52.77, 94.7), (122.06, 150.1), (169.0, 192.2), (207.58, 221.6), (232.4, 241.13)]
    assert dl._columnar_place((155.06, 175.4), groups, dl.COLUMNAR_GUTTER_MIN_PT) == ("span", 1, 2)
    assert dl._columnar_place((122.06, 150.1), groups, dl.COLUMNAR_GUTTER_MIN_PT) == ("cell", 1)
    assert dl._columnar_place((232.4, 237.1), groups, dl.COLUMNAR_GUTTER_MIN_PT) == ("cell", 4)


def test_the_grade_scale_grid_is_unchanged_by_the_header_rules():
    """The `tes5` grid has no header row narrower than its body: the
    fullest-rows rule and the member rule must answer exactly what the
    all-lines rule did."""
    groups = dl.columnar_groups(_tes5_grid_lines())
    assert [(round(a, 2), round(b, 2)) for a, b in groups] == [
        (360.97, 395.9), (431.3, 467.3), (507.6, 529.93)]
