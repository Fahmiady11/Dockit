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


def _rule(bbox, direction, width=0.57):
    return {"bbox": list(bbox), "width": width, "dir": direction}


def test_four_rules_closing_a_rectangle_become_one_box():
    """`tes6` page 2 draws its empty photo placeholder as four strokes,
    not as a rect: h [255.12, 243.78 -> 306.14], h at y 311.81, and the
    two verticals standing at those x over that same y span. Nothing in
    the converter looks for a box in `rules`, so the frame was invisible
    to every consumer and the receipt reported "4 rule(s) ... matched no
    block and were not drawn".

    Catches: against the stashed source this raises AttributeError --
    `rules_to_boxes` does not exist, and the same four rules came back
    from `extract_graphics` as four rules with `boxes` empty (corpus
    survey against the pre-fix tree: tes6 p2, 18 rules, 1 box)."""
    rules = [_rule([255.12, 243.78, 306.14, 243.78], "h"),
             _rule([255.12, 311.81, 306.14, 311.81], "h"),
             _rule([255.12, 243.78, 255.12, 311.81], "v"),
             _rule([306.14, 243.78, 306.14, 311.81], "v")]
    boxes, left = graphics.rules_to_boxes(rules)
    assert left == []
    assert boxes == [{"bbox": [255.12, 243.78, 306.14, 311.81],
                      "width": 0.57, "stroke": True, "fill": None}]


def test_a_table_grid_s_outer_boundary_is_not_promoted_to_a_box():
    """The shape promotion must never take, at the SAME tolerance: a
    table's outer boundary closes exactly as well as a photo frame does,
    and promoting it would take the table's own four outside borders out
    of `rules`, where `match_borders` looks for them.

    `tes6` page 2's IPK table, verbatim: five h-rules 25.51..277.8 at
    11.34pt steps and three v-rules over 148.82..194.17. Its outer four
    close to 0.00 -- what refuses them is the ruling INSIDE.

    Catches: with `_intrudes` stubbed to return False this promoted
    [25.51, 148.82, 277.8, 194.17] and gave back 4 rules instead of 8."""
    rules = [_rule([25.51, y, 277.8, y], "h")
             for y in (148.82, 160.16, 171.5, 182.83, 194.17)]
    rules += [_rule([x, 148.82, x, 194.17], "v") for x in (25.51, 82.2, 277.8)]
    boxes, left = graphics.rules_to_boxes(rules)
    assert boxes == []
    assert len(left) == len(rules)


def test_a_rectangle_whose_corners_miss_is_not_promoted():
    """Closing is measured at all four corners: a vertical that stops
    2pt short of the horizontal it should meet draws an open shape, and
    an open shape is rules."""
    rules = [_rule([255.12, 243.78, 306.14, 243.78], "h"),
             _rule([255.12, 311.81, 306.14, 311.81], "h"),
             _rule([255.12, 243.78, 255.12, 309.81], "v"),
             _rule([306.14, 243.78, 306.14, 311.81], "v")]
    assert graphics.rules_to_boxes(rules) == ([], rules)


def test_two_rules_a_point_apart_are_not_a_box():
    """A promoted box must be box-shaped. Two h-rules 1pt apart between
    two 1pt verticals close a rectangle, and it is a thick rule, not a
    frame -- `THICK_MAX` is the same line `orientation` draws."""
    rules = [_rule([100.0, 50.0, 140.0, 50.0], "h"),
             _rule([100.0, 51.0, 140.0, 51.0], "h"),
             _rule([100.0, 50.0, 100.0, 51.0], "v"),
             _rule([140.0, 50.0, 140.0, 51.0], "v")]
    assert graphics.rules_to_boxes(rules)[0] == []


def test_a_promoted_box_leaves_unrelated_rules_alone():
    """Only the four sides are consumed. An underline elsewhere on the
    page is still a rule afterwards."""
    rules = [_rule([255.12, 243.78, 306.14, 243.78], "h"),
             _rule([255.12, 311.81, 306.14, 311.81], "h"),
             _rule([255.12, 243.78, 255.12, 311.81], "v"),
             _rule([306.14, 243.78, 306.14, 311.81], "v"),
             _rule([31.18, 178.59, 586.77, 178.59], "h")]
    boxes, left = graphics.rules_to_boxes(rules)
    assert len(boxes) == 1
    assert left == [_rule([31.18, 178.59, 586.77, 178.59], "h")]


def test_a_pattern_name_is_read_out_of_a_fill():
    """pdfplumber's only signal that a fill is a pattern: the bare resource
    name where a colour would be. Returned slash-prefixed, the way pikepdf
    keys `/Resources/Pattern`."""
    assert graphics.pattern_fill_name(
        {"fill": True, "non_stroking_color": "P1"}) == "/P1"


def test_a_pattern_name_survives_the_shapes_pdfplumber_wraps_it_in():
    """A one-element sequence and bytes are the other forms seen; a name
    already carrying its slash must not grow a second one."""
    assert graphics.pattern_fill_name(
        {"fill": True, "non_stroking_color": ["P1"]}) == "/P1"
    assert graphics.pattern_fill_name(
        {"fill": True, "non_stroking_color": b"P1"}) == "/P1"
    assert graphics.pattern_fill_name(
        {"fill": True, "non_stroking_color": "/P1"}) == "/P1"


def test_a_flat_colour_is_never_mistaken_for_a_pattern():
    """The load-bearing negative: every ordinary rect goes through here,
    and one false positive would delete a real box and invent an image."""
    for colour in ((0.0, 0.0, 1.0), (0.5,), (0.1, 0.2, 0.3, 0.4), [1, 1, 1],
                   None, ()):
        assert graphics.pattern_fill_name(
            {"fill": True, "non_stroking_color": colour}) is None


def test_an_unfilled_rect_names_no_pattern():
    """A stroke-only rect has no fill to be a pattern, whatever its
    non-stroking colour happens to say."""
    assert graphics.pattern_fill_name(
        {"fill": False, "non_stroking_color": "P1"}) is None


def test_extract_graphics_keeps_a_pattern_rect_when_no_image_was_taken():
    """The default. A pattern nobody could extract an image from stays a
    box exactly as it did before any of this existed."""
    page = _FakePage(rects=[{"x0": 60.0, "top": 20.0, "x1": 136.0,
                             "bottom": 94.0, "fill": True, "stroke": False,
                             "linewidth": 0.0, "non_stroking_color": "P1"}])
    result, _ = graphics.extract_graphics(page, 1)
    assert [b["bbox"] for b in result["boxes"]] == [[60.0, 20.0, 136.0, 94.0]]
    assert result["boxes"][0]["fill"] is None


def test_extract_graphics_drops_a_rect_whose_pattern_became_an_image():
    """Told the key was consumed, the box goes: it is the image now."""
    page = _FakePage(rects=[{"x0": 60.0, "top": 20.0, "x1": 136.0,
                             "bottom": 94.0, "fill": True, "stroke": False,
                             "linewidth": 0.0, "non_stroking_color": "P1"},
                            {"x0": 200.0, "top": 20.0, "x1": 250.0,
                             "bottom": 60.0, "fill": True, "stroke": False,
                             "linewidth": 0.0,
                             "non_stroking_color": (0.0, 0.0, 1.0)}])
    result, _ = graphics.extract_graphics(page, 1, pattern_images={"/P1"})
    assert [b["bbox"] for b in result["boxes"]] == [[200.0, 20.0, 250.0, 60.0]]


def test_a_consumed_key_does_not_drop_a_rect_using_a_different_pattern():
    """Skipping is per pattern NAME, not "any pattern": a page can carry a
    logo and a gradient at once."""
    page = _FakePage(rects=[{"x0": 300.0, "top": 20.0, "x1": 360.0,
                             "bottom": 60.0, "fill": True, "stroke": False,
                             "linewidth": 0.0, "non_stroking_color": "P2"}])
    result, _ = graphics.extract_graphics(page, 1, pattern_images={"/P1"})
    assert [b["bbox"] for b in result["boxes"]] == [[300.0, 20.0, 360.0, 60.0]]


class _FakePage:
    """The minimal pdfplumber page `extract_graphics` reads, matching the
    `getattr` tolerance it already extends to test doubles."""

    def __init__(self, rects=(), lines=(), curves=()):
        self.rects = list(rects)
        self.lines = list(lines)
        self.curves = list(curves)
