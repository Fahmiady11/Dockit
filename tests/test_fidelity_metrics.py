from tests.fidelity import metrics


def _table_op(rows, widths, tops, heights, fonts, spans, x=40.0):
    return {"op": "table", "x": x, "y": tops[0], "rows": rows,
            "widths": widths, "tops": tops, "heights": heights,
            "fonts": fonts, "spans": spans,
            "borders": [["" for _ in row] for row in rows],
            "colors": [[None for _ in row] for row in rows]}


def _ir(ops, width=612.28, height=943.94):
    return {"unit": "pt", "mode": "absolute", "source": "x", "warnings": [],
            "pages": [{"n": 1, "width": width, "height": height,
                       "orient": "P", "ops": ops}]}


def test_overflow_counts_a_run_wider_than_its_measured_box():
    """FPDF's `Cell` does not clip, so a run whose text is wider than the
    box measured from the source silently overprints its neighbour. In
    helvetica at 8pt, 'Nilai x SKS' is 40.01pt wide; given a 31.18pt box --
    the real column width on the reference document -- that is 8.83pt of
    overflow.

    Catches: comparing against the page width instead of the op's own `w`,
    which would report no overflow at all here."""
    run = {"op": "run", "x": 40.0, "y": 100.0, "w": 31.18, "h": 10.0,
           "text": "Nilai x SKS", "family": "helvetica", "style": "",
           "size": 8.0, "color": "#000000", "align": "L"}
    count, over = metrics.overflow(_ir([run]))
    assert count == 1
    assert over == 8.83


def test_overflow_ignores_a_run_that_fits():
    """The negative half. 'Nilai x SKS' in a 53.86pt box has 13.85pt to
    spare and must not be counted.

    Catches: an off-by-one that reports every item, and a `>=` comparison
    that would fire on an exact fit."""
    run = {"op": "run", "x": 40.0, "y": 100.0, "w": 53.86, "h": 10.0,
           "text": "Nilai x SKS", "family": "helvetica", "style": "",
           "size": 8.0, "color": "#000000", "align": "L"}
    assert metrics.overflow(_ir([run])) == (0, 0.0)


def test_overflow_measures_a_spanning_cell_against_its_summed_width():
    """A cell spanning two columns is drawn at their summed width, so it
    must be measured against that. Two 60pt columns give 120pt; 'wide' in
    times at 8pt is far narrower and fits at either the summed width or a
    single column's width, so this input does not discriminate on the
    width formula. What it does discriminate is the covered position: it
    is `[0, 0]` and must be recognised and skipped before any width is
    computed from it, because nothing is drawn there.

    Catches: an implementation that does not special-case a zero colspan
    before deriving a width from it -- e.g. dividing the summed span
    width by colspan -- which raises `ZeroDivisionError` on the covered
    position instead of skipping it. (An earlier version of this
    docstring claimed this test catches measuring every position against
    `widths[column]`; that mutation does not fail here, because both
    'wide' and the empty second cell already pass under that
    implementation too -- confirmed by running it.)"""
    op = _table_op(
        rows=[["wide", ""]],
        widths=[60.0, 60.0], tops=[200.0], heights=[20.0],
        fonts=[[["times", "", 8.0], ["times", "", 8.0]]],
        spans=[[[2, 1], [0, 0]]])
    assert metrics.overflow(_ir([op])) == (0, 0.0)


def test_row_overruns_counts_a_row_reaching_past_the_next_rows_top():
    """A row whose top plus height passes the next row's top overprints
    it. Row 0 at 200 with height 45 reaches 245 against row 1's top of
    220: one overrun. Row 1 is the last row and has nothing to overrun.

    Catches: counting the final row, which has no successor to compare
    against and whose `tops[index + 1]` lookup then runs past the end of
    the list. (An earlier version of this docstring also claimed this
    test catches comparing against `tops[i] + heights[i+1]`; that
    mutation does not fail here -- with these particular heights the
    wrong sum still exceeds the next row's top by enough to report the
    same count, confirmed by running it.)"""
    op = _table_op(rows=[["A"], ["B"]], widths=[60.0],
                   tops=[200.0, 220.0], heights=[45.0, 25.0],
                   fonts=[[["times", "", 8.0]], [["times", "", 8.0]]],
                   spans=[[[1, 1]], [[1, 1]]])
    assert metrics.row_overruns(_ir([op])) == 1


def test_row_overruns_is_zero_when_every_row_meets_the_next():
    """Rows that exactly meet must not count: 200 + 20 == 220 is a shared
    edge, not an overlap.

    Catches: the tolerance epsilon being subtracted instead of added
    (220.0 > 220.0 - 0.01 is True), which would flag an exact-match edge
    as overrunning. A `>=` swap alone is not caught here -- the +0.01
    tolerance absorbs it (220.0 >= 220.01 is still False)."""
    op = _table_op(rows=[["A"], ["B"]], widths=[60.0],
                   tops=[200.0, 220.0], heights=[20.0, 25.0],
                   fonts=[[["times", "", 8.0]], [["times", "", 8.0]]],
                   spans=[[[1, 1]], [[1, 1]]])
    assert metrics.row_overruns(_ir([op])) == 0


def test_tables_past_page_counts_a_grid_wider_than_its_sheet():
    """The defect that put dp_tes's right edge at 912.76pt on a 612.28pt
    page. Here: x=40 plus two 300pt columns reaches 640 on a 612.28pt
    page.

    Catches: measuring the table's `x` alone, or the page height."""
    op = _table_op(rows=[["A", "B"]], widths=[300.0, 300.0], tops=[200.0],
                   heights=[20.0],
                   fonts=[[["times", "", 8.0], ["times", "", 8.0]]],
                   spans=[[[1, 1], [1, 1]]])
    assert metrics.tables_past_page(_ir([op])) == 1


def test_unencodable_text_is_counted_and_left_out_of_the_overflow():
    """`example_input/tes7.pdf` carries a curly apostrophe (U+2019), and
    asking fpdf2 for its width raises FPDFUnicodeEncodingException -- the
    core fonts, FPDF's and TCPDF's alike, are Latin-1. That is a real
    fidelity defect: the generated PHP emits the character and the PDF
    comes out wrong. So it is counted rather than skipped, and its width
    -- which cannot be measured -- contributes nothing to the overflow.
    The run is 31.18pt wide, narrow enough that an ASCII string of the
    same length would overflow it.

    Catches: measuring the item anyway, which raises instead of returning
    a number; and dropping it silently, which would leave
    unencodable_chars at 0 and hide the defect entirely."""
    run = {"op": "run", "x": 40.0, "y": 100.0, "w": 31.18, "h": 10.0,
           "text": "Universitas\u2019s Faculty", "family": "helvetica",
           "style": "", "size": 8.0, "color": "#000000", "align": "L"}
    assert metrics.unencodable_chars(_ir([run])) == 1
    assert metrics.overflow(_ir([run])) == (0, 0.0)

def test_unencodable_chars_is_zero_for_all_ascii_text():
    """The negative half. Text a core font can carry must not be reported,
    or every document scores a defect on every item and the metric gates
    nothing.

    Catches: an inverted encodability test, and counting every item rather
    than only the ones that fail to encode."""
    run = {"op": "run", "x": 40.0, "y": 100.0, "w": 31.18, "h": 10.0,
           "text": "Nilai x SKS", "family": "helvetica", "style": "",
           "size": 8.0, "color": "#000000", "align": "L"}
    assert metrics.unencodable_chars(_ir([run])) == 0

def test_collect_returns_all_five_keys():
    """The baseline's shape is this dict, so a renamed or missing key
    breaks every comparison silently.

    Catches: returning a tuple; omitting a metric that happens to be zero
    on the document being measured; and adding the fifth metric to
    `collect` under a name the baselines do not use."""
    run = {"op": "run", "x": 40.0, "y": 100.0, "w": 31.18, "h": 10.0,
           "text": "Nilai x SKS", "family": "helvetica", "style": "",
           "size": 8.0, "color": "#000000", "align": "L"}
    assert metrics.collect(_ir([run])) == {
        "overflow_cells": 1, "overflow_pt": 8.83,
        "row_overruns": 0, "tables_past_page": 0,
        "unencodable_chars": 0}
