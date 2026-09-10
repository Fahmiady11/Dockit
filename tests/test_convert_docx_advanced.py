"""to_docx: continuation merging, repeated headers, per-page orientation,
and side-by-side ("sejajar") table merging -- see docstrings for the
requirement each test locks down.
"""

import warnings

import pytest
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn

from dockit import convert
from dockit.convert import docx as docx_mod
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
    # The merge is disclosed (item 7), so it must be captured here -- an
    # uncaptured warning would leak into the suite's output and mask a
    # genuinely new one later.
    with pytest.warns(UserWarning, match="marked side-by-side"):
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
    with pytest.warns(UserWarning, match="marked side-by-side"):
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


def test_side_by_side_merge_is_disclosed_as_a_warning(
    side_by_side_tables_pdf, tmp_path
):
    """Item 7: merging a side-by-side group changes the table structure the
    caller asked to convert, so the converter has to say so. `convert` runs
    standalone on docpacks this process never ingested, so ingest's own
    disclosure of `adjacent` is not reachable from here."""
    ingest(side_by_side_tables_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    with pytest.warns(UserWarning, match="side-by-side") as record:
        convert.to_docx(pack, tmp_path / "o.docx")
    message = str(record[0].message)
    assert "p0001_t01" in message and "p0001_t02" in message
    assert "merged" in message and "6 columns" in message


def test_unmerged_single_table_conversion_warns_about_nothing(
    table_pdf, tmp_path
):
    """The disclosure above must be signal, not noise: an ordinary document
    with no side-by-side group and no malformed links warns not at all."""
    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        convert.to_docx(pack, tmp_path / "o.docx")
    assert [str(w.message) for w in record] == []


def test_stacked_previous_page_continuation_lands_in_the_right_word_table(
    stacked_then_continued_same_cols_pdf, tmp_path
):
    """N1 through the Word output: page 1 has two stacked 4-column tables
    and page 2 continues the BOTTOM one, so the activity rows must appear in
    the ACTIVITY table and the course table must be left alone.

    Attaching the continuation to the previous page's nearest-x0 table put
    page 2's rows into the course table (which then also inherited the
    wrong header) and left the activity table missing its own rows -- with
    zero warnings, because both tables were still reachable.
    """
    ingest(stacked_then_continued_same_cols_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        out = convert.to_docx(pack, tmp_path / "o.docx")
    assert [str(w.message) for w in record] == []
    truth = fixtures.GROUND_TRUTH["stacked_then_continued"]

    document = Document(str(out))
    assert len(document.tables) == 2
    rendered = [[[c.text for c in row.cells] for row in table.rows]
                for table in document.tables]
    assert rendered[0] == [truth["course_header"]] + truth["course_rows"]
    assert rendered[1] == ([truth["activity_header"]]
                           + truth["activity_rows"] + truth["activity_page2"])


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


def test_summary_box_beside_tall_table_stays_two_word_tables(
    summary_box_beside_tall_table_pdf, tmp_path
):
    """F1's adversarial case end to end: a short unrelated summary box
    beside a tall grade list, at the REAL document's 14.5pt gutter, must
    stay two Word tables. Merging produced a plausible-looking 13x6 table
    with `144`/`3.55` permanently attached to course row 1."""
    ingest(summary_box_beside_tall_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    truth = fixtures.GROUND_TRUTH["summary_box_beside_tall_table"]

    assert len(document.tables) == 2
    courses, summary = document.tables
    assert [c.text for c in courses.rows[0].cells] == truth["course_header"]
    assert len(courses.rows) == 1 + len(truth["course_rows"])
    assert [c.text for c in summary.rows[0].cells] == truth["summary_header"]
    assert [[c.text for c in r.cells] for r in summary.rows[1:]] == \
        truth["summary_rows"]


def test_real_sejajar_geometry_merges_into_one_doubled_table(
    real_sejajar_geometry_pdf, tmp_path
):
    """The feature's real target document (replicated geometry -- see
    GROUND_TRUTH["real_sejajar_geometry"]): ONE Word table, 4+4 columns,
    doubled header, and the left member's rows 1..32 and the right
    member's 33..63 landing in their own column halves."""
    ingest(real_sejajar_geometry_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    with pytest.warns(UserWarning, match="marked side-by-side"):
        out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    truth = fixtures.GROUND_TRUTH["real_sejajar_geometry"]

    assert len(document.tables) == 1
    table = document.tables[0]
    assert len(table.columns) == 8
    assert [c.text for c in table.rows[0].cells] == truth["header"] * 2
    body = [[c.text for c in row.cells] for row in table.rows[1:]]
    assert len(body) == len(truth["left_rows"])  # 32, the taller member
    for i, row in enumerate(body):
        assert row[:4] == truth["left_rows"][i]
        expected_right = (truth["right_rows"][i]
                          if i < len(truth["right_rows"]) else ["", "", "", ""])
        assert row[4:] == expected_right
    # Row numbering stays in the correct half throughout.
    assert body[0][0] == "1" and body[0][4] == "33"
    assert body[30][0] == "31" and body[30][4] == "63"
    assert body[31][0] == "32" and body[31][4] == ""


def test_both_side_by_side_members_keep_their_continuations(
    side_by_side_continued_pdf, tmp_path
):
    """F2 variant A end to end: A|B side-by-side on page 1, C continuing A
    and D continuing B on page 2. The converter used to scan forward from a
    head and stop at the first table that did not chain back -- the
    side-by-side sibling sits between a head and its own continuation, so
    the scan stopped there and half the rows vanished with no warning."""
    ingest(side_by_side_continued_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        out = convert.to_docx(pack, tmp_path / "o.docx")
    # The merge itself is disclosed (item 7), but nothing must be reported
    # as unplaceable or looping -- that was this test's original point, and
    # `simplefilter("error")` can no longer express it now that the healthy
    # path warns too.
    messages = [str(w.message) for w in record]
    assert not any("not reachable" in m or "loops back" in m
                   for m in messages), messages
    assert any("side-by-side" in m for m in messages), messages
    document = Document(str(out))
    truth = fixtures.GROUND_TRUTH["side_by_side_continued"]

    assert len(document.tables) == 1
    table = document.tables[0]
    assert len(table.columns) == 6
    assert [c.text for c in table.rows[0].cells] == truth["header"] * 2
    body = [[c.text for c in row.cells] for row in table.rows[1:]]
    left = truth["left_page1"] + truth["left_page2"]
    right = truth["right_page1"] + truth["right_page2"]
    assert body == [l + r for l, r in zip(left, right)]


def _write_pack(root, tables, rows_by_id):
    pack = DocPack.create(root)
    for table_id, rows in rows_by_id.items():
        pack.write_table(table_id, rows)
    pages = sorted({entry["page"] for entry in tables})
    for page in pages:
        pack.write_page(page, "", [])
    pack.write_manifest(pack.build_manifest(
        source="synthetic.pdf", sha256="0" * 64, kind="digital", ocr=False,
        toc=[], tables=tables,
        pages=[{"n": p, "width": 595.0, "height": 842.0, "est_tokens": 0}
               for p in pages]))
    return DocPack.open(root)


def _entry(table_id, page, header, **extra):
    entry = {"id": table_id, "page": page, "row_count": 0,
             "cols": len(header), "header": header, "strategy": "lattice",
             "confidence": 0.9, "continues": None, "adjacent": None}
    entry.update(extra)
    return entry


HDR = ["No", "MK"]


def test_orphaned_continuation_warns_instead_of_vanishing(tmp_path):
    """F2 variant B: a manifest whose `continues` links contradict its
    `adjacent` links (page 2's left table pointed at page 1's RIGHT member,
    and page 2's right table at nothing). The converter cannot reconstruct
    the intent, but it must say which tables it could not place rather than
    dropping their rows in silence."""
    tables = [
        _entry("p1_A", 1, HDR),
        _entry("p1_B", 1, HDR, adjacent="p1_A"),
        _entry("p2_C", 2, HDR, continues="p1_B"),
        _entry("p2_D", 2, HDR, adjacent="p2_C"),
    ]
    pack = _write_pack(tmp_path / "dp", tables, {
        "p1_A": [HDR, ["1", "L1"]], "p1_B": [HDR, ["1", "R1"]],
        "p2_C": [["2", "L2"]], "p2_D": [["2", "R2"]]})
    # Captures every warning rather than matching one: this manifest also
    # has a legitimate side-by-side group whose merge is disclosed, and
    # pytest re-emits warnings a `match=` filter doesn't select, leaking
    # them into the suite's output. Presence of the one under test is
    # asserted by the searching `next()` below, which raises if absent.
    with pytest.warns(UserWarning) as record:
        convert.to_docx(pack, tmp_path / "o.docx")
    # Searched, not indexed: this manifest also has a legitimate
    # side-by-side group, whose merge is itself disclosed (item 7), so the
    # unreachability warning is not necessarily the first one recorded.
    unreachable = next(m for m in (str(w.message) for w in record)
                       if "not reachable" in m)
    assert "p2_D" in unreachable


def test_cyclic_chain_warns_instead_of_looping_forever():
    """F4: a link map in which a chain loops back used to spin the walk
    forever, with the member list growing without bound. The manifest is
    read from disk and agents edit docpacks, so a malformed one must warn
    and stop, never hang. Exercised on the walk directly because that is
    the unit that used to hang."""
    a = _entry("t_A", 1, HDR)
    b = _entry("t_B", 1, HDR, adjacent="t_A")
    # Mutually-referential: A's right neighbour is B and B's is A.
    links = {"t_A": b, "t_B": a}
    with pytest.warns(UserWarning, match="loops back") as record:
        chain = docx_mod._walk_chain(a, links, "adjacent")
    assert [entry["id"] for entry in chain] == ["t_A", "t_B"]
    assert "t_A" in str(record[0].message)


def test_reachable_self_referential_continues_warns_and_terminates(tmp_path):
    """F4 through the real entry point: a `continues` self-loop on a
    side-by-side member IS reachable from a head, so to_docx itself must
    warn and finish rather than hang."""
    tables = [
        _entry("t_A", 1, HDR),
        _entry("t_B", 1, HDR, adjacent="t_A", continues="t_B"),
    ]
    pack = _write_pack(tmp_path / "dp", tables, {
        "t_A": [HDR, ["1", "A1"]], "t_B": [HDR, ["1", "B1"]]})
    # Captures everything (the side-by-side merge is disclosed too, and a
    # `match=` filter would re-emit it into the suite's output), so the
    # loop warning is asserted explicitly instead.
    with pytest.warns(UserWarning) as record:
        out = convert.to_docx(pack, tmp_path / "o.docx")
    assert any("loops back" in str(w.message) for w in record)
    # Both tables were still placed -- nothing silently dropped as well.
    assert not any("not reachable" in str(w.message) for w in record)
    table = Document(str(out)).tables[0]
    assert len(table.columns) == 4
    # t_B declares itself a continuation, so table_with_header reads all of
    # its CSV rows as data -- self-contradictory, but every row survives and
    # the walk terminates, which is all this case can promise.
    assert [c.text for c in table.rows[0].cells] == HDR + HDR
    assert "B1" in {c.text for row in table.rows for c in row.cells}


def test_duplicate_adjacent_target_warns_instead_of_dropping(tmp_path):
    """F4, second shape: two entries claiming the same left neighbour used
    to have one of them silently overwritten by a dict comprehension. The
    survivor is used, and the loser is named in a warning."""
    tables = [
        _entry("t_A", 1, HDR),
        _entry("t_B", 1, HDR, adjacent="t_A"),
        _entry("t_C", 1, HDR, adjacent="t_A"),
    ]
    pack = _write_pack(tmp_path / "dp", tables, {
        "t_A": [HDR, ["1", "A1"]], "t_B": [HDR, ["1", "B1"]],
        "t_C": [HDR, ["1", "C1"]]})
    with pytest.warns(UserWarning) as record:
        convert.to_docx(pack, tmp_path / "o.docx")
    messages = [str(w.message) for w in record]
    assert any("both claim table t_A" in m for m in messages), messages
    # And the one that lost the race is reported as unplaced, not dropped
    # without a word.
    assert any("not reachable" in m and "t_C" in m for m in messages), messages


def test_over_wide_member_row_does_not_shift_the_right_member(tmp_path):
    """F6: a member's data row wider than its own header used to push every
    right-hand member's cell one column across and lose the last one off
    the end of the Word table. Each member's rows are normalised to its
    header width before horizontal concatenation.

    N7: the overflow cell genuinely cannot be placed (the group's column
    layout is fixed by its members' headers), but dropping it in silence
    contradicts this converter's own disclose-every-drop rule -- the same
    change that widened `add_table` exists precisely so ragged rows do not
    lose data quietly. So the truncation is named, with the lost cell's
    content, and the placement of every other cell is unchanged.
    """
    tables = [
        _entry("t_A", 1, HDR),
        _entry("t_B", 1, HDR, adjacent="t_A"),
    ]
    pack = _write_pack(tmp_path / "dp", tables, {
        # The middle row carries a stray third cell.
        "t_A": [HDR, ["1", "L1"], ["2", "L2", "junk"], ["3", "L3"]],
        "t_B": [HDR, ["1", "R1"], ["2", "R2"], ["3", "R3"]]})
    # Captures everything: the side-by-side merge is disclosed too, and a
    # `match=` filter re-emits what it doesn't select. The truncation
    # warning's presence is asserted by the searching `next()` below.
    with pytest.warns(UserWarning) as record:
        out = convert.to_docx(pack, tmp_path / "o.docx")
    truncation = next(m for m in (str(w.message) for w in record)
                      if "wider than" in m)
    assert "t_A" in truncation and "'junk'" in truncation
    assert "2-column header" in truncation

    table = Document(str(out)).tables[0]
    assert len(table.columns) == 4
    body = [[c.text for c in row.cells] for row in table.rows[1:]]
    assert body == [["1", "L1", "1", "R1"],
                    ["2", "L2", "2", "R2"],
                    ["3", "L3", "3", "R3"]]


def test_ragged_rows_that_only_run_short_are_padded_without_a_warning(
    tmp_path
):
    """The other half of N7's rule: padding a row that ran SHORT is a
    faithful rendering, not data loss, so it must not warn -- only
    truncation does. Otherwise every uneven side-by-side group (the common
    case) would carry a data-loss warning that is not true."""
    tables = [
        _entry("t_A", 1, HDR),
        _entry("t_B", 1, HDR, adjacent="t_A"),
    ]
    pack = _write_pack(tmp_path / "dp", tables, {
        "t_A": [HDR, ["1", "L1"], ["2"], ["3", "L3"]],
        "t_B": [HDR, ["1", "R1"], ["2", "R2"], ["3", "R3"]]})
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        out = convert.to_docx(pack, tmp_path / "o.docx")
    assert not any("wider than" in str(w.message) for w in record)

    body = [[c.text for c in row.cells]
            for row in Document(str(out)).tables[0].rows[1:]]
    assert body[1] == ["2", "", "2", "R2"]


def test_docx_paragraph_runs_carry_the_source_font(heading_prose_table_pdf,
                                                    tmp_path):
    """Before this, `convert/docx.py` never read font information at all
    -- grep for "font" in it returned nothing -- so every converted
    document rendered in Word's default face regardless of the source."""
    from docx import Document
    from dockit import convert
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(heading_prose_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    blocks = [b for b in pack.page_blocks(1) if b["role"] != "table"]
    expected = {b["font"]["family"] for b in blocks if b["font"]["family"]}
    assert expected, "fixture should have a measurable font family"

    out = convert.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    seen = {run.font.name for p in document.paragraphs for run in p.runs
            if run.font.name}
    assert seen and seen <= expected
    # A subset-prefixed name would name a font no system has.
    assert not any("+" in name for name in seen)


def test_docx_table_cells_carry_the_table_font(table_pdf,
                                               tmp_path):
    """Header row renders in the header font, body rows in the body font."""
    from docx import Document
    from dockit import convert
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]

    out = convert.to_docx(pack, tmp_path / "o.docx")
    table = Document(str(out)).tables[0]

    def one_run(cell):
        return cell.paragraphs[0].runs[0]

    assert one_run(table.rows[0].cells[0]).font.bold is True
    assert one_run(table.rows[0].cells[0]).font.name == \
        entry["header_font"]["family"]
    assert one_run(table.rows[1].cells[0]).font.bold is False
    assert one_run(table.rows[1].cells[0]).font.name == entry["font"]["family"]


def test_docx_font_is_left_alone_when_the_source_reports_unknown(scanned_pdf,
                                                                  tmp_path):
    """An OCR'd page reports family/weight as None (unknown). The converter
    must then set nothing and let Word's default stand, rather than writing
    a guessed value that looks measured.

    `.size` is asserted too, and that is the point of this docstring's
    "nothing": an OCR block's `size` is NOT unknown-as-None, it is a
    glyph-height estimate (ingest/ocr.py is explicit that it "varies with
    ascenders and descenders"). Measured on this very fixture it reports
    8.40 for body text whose digital source says 11.0 -- 24% too small,
    and indistinguishable, once written into the .docx, from a real
    measurement. The plan's Done-when #4 and the spec's non-goals both
    rule it out, so the converter must skip it exactly as it skips the
    unknown family."""
    from docx import Document
    from dockit import convert
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(scanned_pdf, tmp_path / "dp", ocr="force", lang="eng")
    pack = DocPack.open(tmp_path / "dp")
    # The estimate really is present on the docpack -- this test would be
    # vacuous if ingest simply stopped reporting a size.
    sizes = [b["font"]["size"] for b in pack.page_blocks(1) if b.get("font")]
    assert any(s for s in sizes), "OCR blocks should still carry their estimate"
    out = convert.to_docx(pack, tmp_path / "o.docx")
    for paragraph in Document(str(out)).paragraphs:
        for run in paragraph.runs:
            assert run.font.name is None
            assert run.font.bold is None
            assert run.font.italic is None
            assert run.font.size is None


def test_docx_exact_also_skips_an_ocr_glyph_height_estimate(scanned_pdf,
                                                            tmp_path):
    """The two converters must agree on scanned input.

    `docx-exact` applied the OCR size before font enrichment existed, so
    fixing only `to_docx` would have left one converter writing 8.4pt
    where the other writes nothing. Both now route the size through
    fonts.size_is_estimated.
    """
    from docx import Document
    from dockit import convert
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(scanned_pdf, tmp_path / "dp", ocr="force", lang="eng")
    pack = DocPack.open(tmp_path / "dp")
    out = convert.run(pack, "docx-exact", tmp_path / "o.docx")
    document = Document(str(out))
    runs = [run for table in document.tables for row in table.rows
            for cell in row.cells for paragraph in cell.paragraphs
            for run in paragraph.runs]
    assert runs, "the grid table should carry the page's text"
    for run in runs:
        assert run.font.size is None
        assert run.font.bold is None
        assert run.font.italic is None
    # `run.font.name` is deliberately NOT asserted here: docx_exact falls
    # back to the raw `name` when `family` is unknown (for docpacks
    # written before font enrichment), so an OCR block still writes the
    # literal sentinel "ocr" as a font name. That is a pre-existing
    # divergence from docx.py, triaged as carry-over, and is a separate
    # question from the glyph-height estimate this test pins.


def test_apply_font_survives_a_hand_edited_non_string_colour():
    """`_apply_font` used to catch only ValueError around the colour
    conversion. The manifest is read off disk and is explicitly expected
    to be hand-edited (see this module's _link_map/_walk_chain
    docstrings), so `color` is not guaranteed to be a "#rrggbb" string:
    an integer raises AttributeError on `.lstrip` and a list raises
    TypeError -- neither a ValueError, so either killed the whole
    conversion over one cosmetic field."""
    from docx import Document
    from dockit.convert.docx import _apply_font

    for bad in (255, ["#00ff00"], {"r": 1}, object()):
        run = Document().add_paragraph().add_run("x")
        _apply_font(run, {"family": "Helvetica", "color": bad})
        assert run.font.name == "Helvetica"   # the rest still applied
        assert run.font.color.rgb is None     # the bad colour was skipped


def _write_prose_and_table_pack(root, *, blocks, entry_extra, rows):
    """One page: whatever `blocks` says plus one table entry.
    `_entry`'s defaults (`strategy="lattice"`) are overridden through
    `entry_extra`.
    """
    pack = DocPack.create(root)
    pack.write_page(1, "", blocks)
    pack.write_table("p0001_t01", rows)
    entry = _entry("p0001_t01", 1, rows[0], row_count=len(rows), **entry_extra)
    pack.write_manifest(pack.build_manifest(
        source="synthetic.pdf", sha256="0" * 64, kind="digital", ocr=False,
        toc=[], tables=[entry],
        pages=[{"n": 1, "width": 595.0, "height": 842.0, "est_tokens": 0}]))
    return DocPack.open(root)


def _prose_block(text):
    return {"id": "p0001_b01", "page": 1, "bbox": [40.0, 40.0, 300.0, 60.0],
            "role": "body", "order": 0, "text": text,
            "font": {"name": "Times", "size": 12.0, "family": "Times",
                      "bold": False, "italic": False, "color": "#000000"}}


def _table_stub_block():
    return {"id": "p0001_b01", "page": 1, "bbox": [40.0, 40.0, 300.0, 60.0],
            "role": "table", "order": 0,
            "text": "[table p0001_t01 -- see tables/p0001_t01.csv]",
            "font": {"name": "", "size": 0.0, "family": None,
                      "bold": None, "italic": None, "color": None}}


def test_a_low_token_reality_table_is_skipped_not_garbled(tmp_path):
    """The `tes4`/ijazah1 defect, isolated: a STREAM-strategy table
    flagged `low_token_reality` means its own cells are not page words
    at all (see ingest/tables.py) -- on the real document this rendered
    "DEKAN" as six columns reading "DEK A N", confirmed directly against
    the table's own CSV. `to_docx` had no gate at all for this flag
    (codegen/common.py already did, for the same reason), so it drew
    the garbage grid unconditionally.

    A real table-stub block is present here (so the OTHER, independent
    gate -- no-stub-means-already-in-prose -- stays quiet), isolating
    `suspect` as the only reason this table gets skipped.

    Catches: rendering the table regardless of `suspect`, which would
    still produce a `DEK A N`-shaped Word table here."""
    pack = _write_prose_and_table_pack(
        tmp_path / "dp", blocks=[_table_stub_block()],
        entry_extra={"strategy": "stream", "suspect": "low_token_reality"},
        rows=[["DEK A N", "", "", "", "", "REKTOR"]])
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        out = docx_mod.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    assert document.tables == []
    assert "DEK A N" not in [p.text for p in document.paragraphs]
    assert any("low_token_reality" in str(w.message) for w in record)


def test_a_stub_less_table_is_skipped_to_avoid_duplicating_its_own_text(
        tmp_path):
    """A table with no stub block means ingest never excluded its text
    from prose (see ingest/__init__.py) -- rendering both the prose
    block AND the table duplicates the same words on the page. This is
    the SECOND, independent reason `tes4`/ijazah1's table needed
    skipping (`codegen/common.py`'s `skip_tables`), checked here even
    without a `suspect` flag.

    Catches: rendering the table because it lacks `suspect`, ignoring
    that its text is already an ordinary paragraph on the same page."""
    pack = _write_prose_and_table_pack(
        tmp_path / "dp", blocks=[_prose_block("Some real prose here")],
        entry_extra={"strategy": "stream"},
        rows=[["Some", "real", "prose", "here"]])
    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        out = docx_mod.to_docx(pack, tmp_path / "o.docx")
    document = Document(str(out))
    assert document.tables == []
    assert "Some real prose here" in [p.text for p in document.paragraphs]
    assert any("already in the page text stream" in str(w.message)
               for w in record)
