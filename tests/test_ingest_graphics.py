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


import json

from dockit.ingest import ingest


def test_ingest_writes_a_graphics_sidecar(ruled_page_pdf, tmp_path):
    ingest(ruled_page_pdf, tmp_path / "dp")
    path = tmp_path / "dp" / "pages" / "0001.graphics.json"
    assert path.is_file()


def test_fragmented_strokes_become_whole_rules(ruled_page_pdf, tmp_path):
    ingest(ruled_page_pdf, tmp_path / "dp")
    data = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())
    horizontals = [r for r in data["rules"] if r["dir"] == "h"]
    verticals = [r for r in data["rules"] if r["dir"] == "v"]
    # 60 strokes in, one rule out; 30 strokes in, one rule out. The box's
    # own four sides are not strokes, so they do not appear here. Two more
    # distinct horizontal rules also appear -- the masthead-style double
    # rule at y=278/280, one half a curve and one half a thin filled rect
    # (see test_a_double_rule_keeps_both_halves); both are picked out here
    # by their tops being well below the stroke rule's y=120.
    assert len(horizontals) == 3
    assert len(verticals) == 1
    stroke_rule = next(r for r in horizontals if r["bbox"][1] < 200)
    assert stroke_rule["bbox"][2] - stroke_rule["bbox"][0] > 200


def test_a_box_is_recorded_as_a_box_not_a_rule(ruled_page_pdf, tmp_path):
    ingest(ruled_page_pdf, tmp_path / "dp")
    data = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())
    assert len(data["boxes"]) == 1
    x0, top, x1, bottom = data["boxes"][0]["bbox"]
    assert round(x1 - x0) == 120
    assert round(bottom - top) == 80


def test_a_thin_filled_rect_becomes_a_rule_not_a_box(ruled_page_pdf, tmp_path):
    """A rule drawn as a thin filled rect (not a stroke) arrives via
    page.rects, not page.lines -- exactly like the real target document's
    heavy rule under its masthead, measured there as a 1.42pt-tall rect.
    extract_graphics's `orientation(bbox, THICK_MAX) is not None` branch
    over page.rects exists to reclassify it into `rules` rather than
    leaving it, wrongly, in `boxes`."""
    ingest(ruled_page_pdf, tmp_path / "dp")
    data = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())
    # `> 279` and not `> 200`: the curve half of the double rule sits at
    # y=278 and would otherwise be picked up here instead of the rect.
    thin_rule = next(r for r in data["rules"]
                     if r["dir"] == "h" and r["bbox"][1] > 279)
    assert thin_rule["bbox"][2] - thin_rule["bbox"][0] > 200
    assert thin_rule["bbox"][3] - thin_rule["bbox"][1] < graphics.THICK_MAX
    # The genuinely box-shaped rect must still land in boxes, and the thin
    # rect must not have leaked into boxes alongside it.
    assert len(data["boxes"]) == 1
    x0, top, x1, bottom = data["boxes"][0]["bbox"]
    assert round(x1 - x0) == 120
    assert round(bottom - top) == 80


def test_a_double_rule_keeps_both_halves(ruled_page_pdf, tmp_path):
    """A masthead's double rule is drawn one half as a curve and one half as
    a thin filled rect -- three pdfplumber collections, two rules.

    The reference document does exactly this: a flat stroked curve at
    y=175.75 sitting 2.84pt above a thin rect at y=178.59-180.01. Reading
    only `page.lines` and `page.rects` captured the lower half and lost the
    upper one silently, turning a double rule into a single one. The fixture
    puts the same pair at y=278 (curve) and y=280 (rect).
    """
    ingest(ruled_page_pdf, tmp_path / "dp")
    data = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())
    pair = sorted((r for r in data["rules"]
                   if r["dir"] == "h" and r["bbox"][1] > 260),
                  key=lambda r: r["bbox"][1])
    # TWO rules, not one: they must neither be dropped nor merged together.
    assert len(pair) == 2
    upper, lower = pair
    assert round(upper["bbox"][1]) == 278      # the curve
    assert round(lower["bbox"][1]) == 280      # the thin filled rect
    # Both are full-width rules, not fragments.
    assert all(r["bbox"][2] - r["bbox"][0] > 200 for r in pair)


def test_graphics_uses_top_down_coordinates(ruled_page_pdf, tmp_path):
    """A rule near the top of the page must have a small `top`, not a large
    one -- pdfplumber exposes both spaces on the same object and writing the
    bottom-up pair would silently flip every page."""
    ingest(ruled_page_pdf, tmp_path / "dp")
    data = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())
    horizontal = [r for r in data["rules"] if r["dir"] == "h"][0]
    assert horizontal["bbox"][1] < 200


def test_over_the_segment_cap_warns_and_skips(ruled_page_pdf, tmp_path,
                                              monkeypatch):
    from dockit.ingest import graphics
    monkeypatch.setattr(graphics, "MAX_SEGMENTS", 5)
    manifest = ingest(ruled_page_pdf, tmp_path / "dp")
    data = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())
    assert data == {"rules": [], "boxes": []}
    assert any("vector segments exceeds" in w for w in manifest["warnings"])


def test_a_page_with_no_vectors_still_gets_a_sidecar(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    data = json.loads(
        (tmp_path / "dp" / "pages" / "0001.graphics.json").read_text())
    assert data == {"rules": [], "boxes": []}
