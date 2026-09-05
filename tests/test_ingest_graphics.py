from dockit.ingest import graphics


def test_orientation_reads_a_hairline_as_horizontal():
    assert graphics.orientation([31.18, 178.59, 586.77, 180.01]) == "h"


def test_orientation_reads_a_zero_width_stroke_as_vertical():
    assert graphics.orientation([31.18, 579.69, 31.18, 605.20]) == "v"


def test_orientation_rejects_a_block_shaped_rect():
    assert graphics.orientation([10.0, 10.0, 90.0, 90.0]) is None


def test_orientation_rejects_a_degenerate_point():
    assert graphics.orientation([10.0, 10.0, 10.0, 10.0]) is None


def test_touching_segments_merge_into_one_rule():
    segments = [{"bbox": [10.0, 50.0, 40.0, 50.5], "width": 0.57},
                {"bbox": [40.0, 50.0, 70.0, 50.5], "width": 0.57}]
    rules = graphics.merge_collinear(segments)
    assert len(rules) == 1
    assert rules[0]["bbox"] == [10.0, 50.0, 70.0, 50.5]
    assert rules[0]["dir"] == "h"


def test_a_rule_drawn_as_many_short_strokes_collapses():
    segments = [{"bbox": [float(x), 50.0, float(x + 2), 50.4], "width": 0.5}
                for x in range(10, 210, 2)]
    rules = graphics.merge_collinear(segments)
    assert len(rules) == 1
    assert rules[0]["bbox"][0] == 10.0
    assert rules[0]["bbox"][2] == 210.0


def test_segments_far_apart_on_one_axis_stay_separate():
    segments = [{"bbox": [10.0, 50.0, 40.0, 50.5], "width": 0.57},
                {"bbox": [200.0, 50.0, 240.0, 50.5], "width": 0.57}]
    assert len(graphics.merge_collinear(segments)) == 2


def test_parallel_rules_on_different_axes_stay_separate():
    segments = [{"bbox": [10.0, 50.0, 90.0, 50.5], "width": 0.57},
                {"bbox": [10.0, 62.0, 90.0, 62.5], "width": 0.57}]
    assert len(graphics.merge_collinear(segments)) == 2


def test_a_merged_run_reports_the_thickest_stroke_in_it():
    segments = [{"bbox": [10.0, 50.0, 40.0, 50.5], "width": 0.57},
                {"bbox": [40.0, 50.0, 70.0, 50.5], "width": 1.42}]
    assert graphics.merge_collinear(segments)[0]["width"] == 1.42


def test_diagonal_segments_are_dropped():
    segments = [{"bbox": [10.0, 10.0, 200.0, 180.0], "width": 0.5}]
    assert graphics.merge_collinear(segments) == []


def test_axis_grouping_does_not_chain_across_the_page():
    """Lane membership is judged against the lane's FIRST member, so a
    ladder of segments each just inside the tolerance cannot drift into one
    lane spanning far more than the tolerance."""
    segments = [{"bbox": [10.0, 50.0 + i * 0.9, 90.0, 50.4 + i * 0.9],
                 "width": 0.5} for i in range(6)]
    rules = graphics.merge_collinear(segments)
    assert len(rules) > 1


def test_empty_input_gives_no_rules():
    assert graphics.merge_collinear([]) == []
