from dockit.codegen import geometry


def test_portrait_page_keeps_its_recorded_size():
    orient, width, height, warning = geometry.page_setup(
        {"n": 1, "width": 595.28, "height": 841.89})
    assert (orient, width, height, warning) == ("P", 595.28, 841.89, None)


def test_landscape_is_detected_from_the_recorded_size():
    orient, width, height, warning = geometry.page_setup(
        {"n": 1, "width": 935.52, "height": 609.6})
    assert (orient, width, height, warning) == ("L", 935.52, 609.6, None)


def test_a_square_page_reads_as_portrait():
    """Only a strictly wider page is landscape; equal sides stay 'P' so a
    square page does not flip orientation on a rounding artefact."""
    orient, _, _, warning = geometry.page_setup(
        {"n": 1, "width": 500.0, "height": 500.0})
    assert orient == "P"
    assert warning is None


def test_a_page_without_dimensions_falls_back_to_a4_and_warns():
    """A hand-built docpack (see tests/test_codegen_tcpdf.py's
    build_manifest call) records no width/height. That must degrade, not
    raise -- codegen always leaves a runnable .php behind."""
    orient, width, height, warning = geometry.page_setup({"n": 3})
    assert (orient, width, height) == ("P", 595.28, 841.89)
    assert warning == "page 3: no recorded page size; assumed A4 portrait"


def test_a_zero_dimension_is_treated_as_absent():
    _, width, height, warning = geometry.page_setup(
        {"n": 1, "width": 0, "height": 841.89})
    assert (width, height) == (595.28, 841.89)
    assert warning is not None


def test_a_malformed_dimension_is_treated_as_absent():
    """A non-numeric width degrades rather than raising."""
    orient, width, height, warning = geometry.page_setup(
        {"n": 1, "width": "unknown", "height": 100})
    assert (orient, width, height) == ("P", 595.28, 841.89)
    assert warning == "page 1: no recorded page size; assumed A4 portrait"


def test_to_rect_converts_top_down_bbox_to_x_y_w_h():
    assert geometry.to_rect([10.111, 20.222, 30.333, 40.444]) == (
        10.11, 20.22, 20.22, 20.22)


def test_rgb_parses_a_hex_colour():
    assert geometry.rgb("#ff8000") == (255, 128, 0)


def test_rgb_defaults_to_black_for_anything_unparseable():
    assert geometry.rgb(None) == (0, 0, 0)
    assert geometry.rgb("") == (0, 0, 0)
    assert geometry.rgb("nope") == (0, 0, 0)
    assert geometry.rgb("#zzzzzz") == (0, 0, 0)


def test_order_ops_puts_graphics_before_content():
    """A filled box sorted purely by y would paint over every run above
    it, so background and content are separate layers rather than one
    sort."""
    ops = [
        {"op": "run", "x": 40.0, "y": 50.0, "text": "top"},
        {"op": "box", "x": 0.0, "y": 400.0, "stroke": False, "fill": "#eeeeee"},
        {"op": "run", "x": 40.0, "y": 420.0, "text": "over the box"},
    ]
    assert [op["op"] for op in geometry.order_ops(ops)] == ["box", "run", "run"]


def test_order_ops_puts_boxes_before_rules():
    ops = [
        {"op": "rule", "x": 0.0, "y": 10.0},
        {"op": "box", "x": 0.0, "y": 500.0},
    ]
    assert [op["op"] for op in geometry.order_ops(ops)] == ["box", "rule"]


def test_order_ops_sorts_a_table_into_document_position():
    """Defect 9: build_ir appended every text op then every table op, so a
    table between two paragraphs emitted after both."""
    ops = [
        {"op": "run", "x": 40.0, "y": 700.0, "text": "after"},
        {"op": "run", "x": 40.0, "y": 100.0, "text": "before"},
        {"op": "table", "x": 40.0, "y": 300.0, "rows": [["a"]]},
    ]
    assert [op.get("text", op["op"]) for op in geometry.order_ops(ops)] == [
        "before", "table", "after"]


def test_order_ops_keeps_a_jittered_row_left_to_right():
    """Runs on one visual line differ by sub-point amounts. Rounding the
    sort key keeps them in reading order instead of interleaving by
    jitter."""
    ops = [
        {"op": "run", "x": 300.0, "y": 100.04, "text": "second"},
        {"op": "run", "x": 40.0, "y": 100.0, "text": "first"},
    ]
    assert [op["text"] for op in geometry.order_ops(ops)] == ["first", "second"]
