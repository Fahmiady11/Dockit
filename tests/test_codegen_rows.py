from dockit.codegen import rows


def _run(x, y, w, h=15.12, text="x"):
    return {"op": "run", "x": x, "y": y, "w": w, "h": h, "text": text,
            "family": "helvetica", "style": "", "size": 15.12,
            "color": "#000000", "align": "L"}


def test_tolerance_is_four_tenths_of_the_median_line_height():
    """ijazah1 page 1: heights min 13.92, median 15.12, max 29.41.
    0.4 * 15.12 = 6.048 -> 6.05, which sits between the 1.5pt intra-row
    jitter and the 15.6pt smallest inter-row gap.
    Catches: a mean instead of a median (the 29.41 display line would drag
    a mean up past the 15.6pt gap and merge two real rows)."""
    ops = [_run(0, 0, 10, h) for h in (13.92, 15.12, 15.12, 15.12, 29.41)]
    assert rows.tolerance(ops) == 6.05


def test_tolerance_is_clamped_at_the_floor_and_the_cap():
    """A page of tiny type must not get a sub-point tolerance, and a page of
    display type must not get one so wide it merges distinct rows.
    Catches: an unclamped 0.4*median."""
    assert rows.tolerance([_run(0, 0, 10, 1.0)]) == rows.TOL_FLOOR
    assert rows.tolerance([_run(0, 0, 10, 90.0)]) == rows.TOL_CAP


def test_tolerance_of_no_runs_is_the_floor():
    assert rows.tolerance([]) == rows.TOL_FLOOR


def test_two_runs_within_the_tolerance_are_one_row():
    """The real DEKAN/REKTOR pair: y 455.2 and 456.6, 1.4pt apart, at
    x 71.0 and 676.6. They are one visual row with two cells.
    Catches: grouping by exact y equality, which would stack them."""
    built = rows.group([_run(676.62, 456.6, 64.0, text="REKTOR"),
                        _run(71.04, 455.2, 55.2, text="DEKAN")], tol=6.05)
    assert len(built) == 1
    assert [c["text"] for c in built[0]["cells"]] == ["DEKAN", "REKTOR"]


def test_runs_beyond_the_tolerance_are_separate_rows():
    """15.6pt is the smallest real inter-row gap on ijazah1; it must split.
    Catches: a tolerance wide enough to merge consecutive body lines."""
    built = rows.group([_run(0, 100.0, 10, text="a"),
                        _run(0, 115.6, 10, text="b")], tol=6.05)
    assert [c["cells"][0]["text"] for c in built] == ["a", "b"]


def test_cells_within_a_row_are_ordered_left_to_right():
    """Catches: preserving input order, which would emit a Cell chain in the
    wrong order and put REKTOR before DEKAN."""
    built = rows.group([_run(300, 50, 10, text="mid"),
                        _run(600, 51, 10, text="right"),
                        _run(10, 50.5, 10, text="left")], tol=6.05)
    assert [c["text"] for c in built[0]["cells"]] == ["left", "mid", "right"]


def test_row_top_and_bottom_span_all_its_cells():
    """A chain row's height is the tallest cell's extent, not the first's.
    Catches: taking top/bottom from cells[0]."""
    built = rows.group([_run(0, 100.0, 10, h=12.0), _run(200, 101.0, 10, h=20.0)],
                       tol=6.05)
    assert built[0]["top"] == 100.0
    assert built[0]["bottom"] == 121.0


def test_gap_before_is_measured_from_the_previous_rows_bottom():
    """Row 1 spans 100.0-115.12; row 2 starts at 140.0. Gap = 24.88.
    Catches: measuring top-to-top (which would give 40.0 and double-count
    the first row's own height)."""
    built = rows.group([_run(0, 100.0, 10), _run(0, 140.0, 10)], tol=6.05)
    assert built[1]["gap_before"] == 24.88


def test_the_first_rows_gap_before_is_zero():
    """The caller positions the first row from the top margin, not from a Ln.
    Catches: a None that would crash the emitter's formatting."""
    built = rows.group([_run(0, 53.58, 10)], tol=6.05)
    assert built[0]["gap_before"] == 0.0


def test_a_sub_epsilon_gap_is_flattened_to_zero():
    """Measurement jitter must not become a visible Ln(0.4).
    Catches: emitting every computed gap verbatim."""
    built = rows.group([_run(0, 100.0, 10, h=15.0), _run(0, 115.4, 10)], tol=6.05)
    assert built[1]["gap_before"] == 0.0


def test_an_overlapping_row_carries_a_negative_gap():
    """Overlapping rows occur in real documents, and `Ln()` CAN move up:
    both TCPDF and FPDF implement it as `$this->y += $h`.

    This test used to assert the opposite, on the belief that a negative
    was unusable. Flattening it to zero made the flow bank every overlap
    as height it never gives back. `tes9`'s certificate prints a label
    and the taller value beside it as two rows whose boxes cross, six
    times on one page: 23.97pt of overlap, which pushed a one-page
    certificate onto a second page. Generated with the negative gaps,
    the same file renders on one page with every line within 1.6pt of
    its source position.

    Catches: re-flattening, and dropping a real overlap as noise."""
    built = rows.group([_run(0, 100.0, 10, h=30.0), _run(0, 110.0, 10)], tol=6.05)
    assert built[1]["gap_before"] == -20.0


def test_a_hairline_overlap_is_still_noise():
    """The epsilon is applied to the gap's MAGNITUDE, so sub-point
    crossing -- the same measurement noise a sub-point gap is -- does not
    become a visible Ln() either."""
    built = rows.group([_run(0, 100.0, 10, h=15.0), _run(0, 114.5, 10)],
                       tol=6.05)
    assert built[1]["gap_before"] == 0.0


def test_resolve_align_passes_a_block_alignment_through():
    """A multi-cell row keeps whatever the block-level inference said.
    Catches: an override that fires on chain rows and re-centres a
    two-column signature line."""
    row = {"top": 455.2, "bottom": 470.0,
           "cells": [_run(71.04, 455.2, 55.2), _run(676.62, 456.6, 64.0)],
           "gap_before": 0.0}
    assert rows.resolve_align(row, "left", [71.04, 877.81]) == "left"


def test_resolve_align_promotes_a_lone_right_hugging_run_to_right():
    """infer_alignment needs two lines to report 'right', so the single-line
    'Nomor: 001055542112025100011' (x 603.12-784.96 against a column ending
    at 877.81) comes back 'left'. Its right edge is 92.85pt short of the
    column, so this row is NOT promoted -- see the next test for one that is.
    Catches: an override with no distance check, which would call every
    single-line row right-aligned."""
    row = {"top": 53.58, "bottom": 67.5,
           "cells": [_run(603.12, 53.58, 181.84)], "gap_before": 0.0}
    assert rows.resolve_align(row, "left", [71.04, 877.81]) == "left"


def test_resolve_align_promotes_a_run_flush_with_the_column_right_edge():
    """Right edge 875.0 is 2.81pt short of the column's 877.81 -- inside
    EDGE_TOL, the side-bearing slack a genuinely flush line can show -- and
    the left edge is far inside it, so this is right-aligned.
    Catches: never promoting, leaving right-aligned content emitted as 'L'."""
    row = {"top": 53.58, "bottom": 67.5,
           "cells": [_run(700.0, 53.58, 175.0)], "gap_before": 0.0}
    assert rows.resolve_align(row, "left", [71.04, 877.81]) == "right"


def test_resolve_align_does_not_promote_when_the_block_says_center():
    """A centred line can also end near the column edge; the block-level
    inference already had the whole block's evidence and wins.
    Catches: an override that outranks a positive inference."""
    row = {"top": 53.58, "bottom": 67.5,
           "cells": [_run(700.0, 53.58, 175.0)], "gap_before": 0.0}
    assert rows.resolve_align(row, "center", [71.04, 877.81]) == "center"


def test_resolve_align_without_a_column_returns_the_block_alignment():
    """A single-block page has no measurable column; nothing to promote against.
    Catches: a None-column crash."""
    row = {"top": 0.0, "bottom": 15.0, "cells": [_run(700.0, 0.0, 175.0)],
           "gap_before": 0.0}
    assert rows.resolve_align(row, "left", None) == "left"


def test_a_line_filling_its_own_column_is_not_centred():
    """tes3 page 1's top line runs 31.18-586.05 against a column measured
    at 31.18-586.05 -- because that line's own block is one of the two body
    blocks `text_column` measured the column FROM. `infer_alignment` calls
    it centred on the strength of two margins of zero, which is circular.

    In template mode that verdict made its two runs -- the national diploma
    number at the left margin and the transcript number at the right -- each
    re-centre inside its own measured box, and the left one started at
    x=112.35pt, 81pt inside the margin the source set it at.

    Catches: leaving the circular verdict in place, which centres every
    full-width line's runs inside their own boxes."""
    column = [31.18, 586.05]
    assert rows.resolve_full_width(
        [[31.18, 31.47, 586.05, 39.47]], "center", column, 6.0) == "left"


def test_a_line_reaching_only_one_column_edge_stays_centred():
    """The demotion needs BOTH edges. A line flush left but short of the
    right edge has one real margin and one zero one, which is evidence
    about the line rather than about the column.

    Catches: widening the rule to "touches an edge", which would demote
    every centred block that happens to start at the margin."""
    column = [31.18, 586.05]
    assert rows.resolve_full_width(
        [[31.18, 31.47, 480.0, 39.47]], "center", column, 6.0) == "center"


def test_resolve_full_width_narrows_center_and_nothing_else():
    """It only ever takes "center" away. A block `infer_alignment` called
    left, right or justify reached that verdict on evidence this function
    is not in a position to second-guess, and a page with no measurable
    column has nothing to be flush WITH.

    Catches: a rule that rewrites a justified block -- which is the same
    full-width shape -- into a left-aligned one, or a None-column crash."""
    box = [[31.18, 31.47, 586.05, 39.47]]
    column = [31.18, 586.05]
    assert rows.resolve_full_width(box, "justify", column, 6.0) == "justify"
    assert rows.resolve_full_width(box, "right", column, 6.0) == "right"
    assert rows.resolve_full_width(box, "left", column, 6.0) == "left"
    assert rows.resolve_full_width(box, "center", None, 6.0) == "center"
    assert rows.resolve_full_width([], "center", column, 6.0) == "center"


def test_group_on_the_real_reference_page_finds_the_signature_chain_rows():
    """End-to-end against the real docpack: ijazah1 page 1 has 23 runs which
    must collapse to 20 rows -- three of them chain rows (DEKAN/REKTOR, the
    two names, the two NIPs), the rest single-cell.
    Catches: any tolerance that merges body lines or splits the pairs."""
    from dockit.docpack import DocPack
    from dockit.codegen import common
    ir = common.build_ir(DocPack.open("testing-ingest"), mode="absolute")
    runs = [o for o in ir["pages"][0]["ops"] if o["op"] == "run"]
    assert len(runs) == 23
    built = rows.group(runs, tol=rows.tolerance(runs))
    assert len(built) == 20
    assert sum(1 for r in built if len(r["cells"]) == 2) == 3
