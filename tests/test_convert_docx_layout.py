from dockit.convert import docx_layout as dl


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


def test_centred_multi_line_block_is_centred():
    column = [60.0, 540.0]
    lines = [[150.0, 10.0, 450.0, 22.0],
             [200.0, 24.0, 400.0, 36.0]]
    assert dl.infer_alignment(lines, column) == "center"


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
