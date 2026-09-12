import pytest

from dockit.convert.layout_ir import (
    LayoutColumn,
    LayoutItem,
    LayoutSection,
    PageLayout,
    accept_stream_table,
    build_page_layout,
    split_side_by_side,
    validate_line_ownership,
)


def _block(block_id, bbox, role="body", **extra):
    return {"id": block_id, "bbox": list(bbox), "role": role, **extra}


def _line(block_id, bbox, text):
    return {
        "block": block_id,
        "bbox": list(bbox),
        "runs": [{"text": text, "font": {"name": "Times", "size": 10.0}}],
    }


def _items(layout):
    return [
        item
        for section in layout.sections
        for column in section.columns
        for item in column.items
    ]


def test_one_column_layout_preserves_order_and_owns_every_line_once():
    blocks = [
        _block("b1", (20, 20, 180, 40)),
        _block("b2", (20, 60, 180, 80)),
    ]
    lines = [
        _line("b1", (20, 20, 180, 30), "first"),
        _line("b1", (20, 31, 180, 40), "second"),
        _line("b2", (20, 60, 180, 70), "third"),
    ]

    layout, warnings = build_page_layout(
        page=1, width=200, height=300, blocks=blocks, lines=lines
    )

    assert warnings == ()
    assert layout.fallback_reason is None
    assert len(layout.sections) == 1
    assert len(layout.sections[0].columns) == 1
    assert [item.kind for item in _items(layout)] == ["paragraph", "paragraph"]
    assert [item.line_indices for item in _items(layout)] == [(0, 1), (2,)]
    assert [item.payload["lines"] for item in _items(layout)] == [
        (lines[0], lines[1]),
        (lines[2],),
    ]


def test_lattice_table_block_is_a_table_item_without_prose_ownership():
    block = _block(
        "table-block", (20, 40, 180, 100), role="table", table_id="p0001_t01"
    )

    layout, _ = build_page_layout(
        page=1, width=200, height=300, blocks=[block], lines=[]
    )

    item = _items(layout)[0]
    assert item.kind == "table"
    assert item.payload["block"] is block
    assert item.line_indices == ()


def test_positioned_images_are_items_but_do_not_own_text_lines():
    line = _line("b1", (20, 80, 180, 90), "body")
    image = {"name": "p0001_i01.png", "bbox": [70, 20, 130, 60]}

    layout, _ = build_page_layout(
        page=1,
        width=200,
        height=300,
        blocks=[_block("b1", (20, 80, 180, 90))],
        lines=[line],
        images=[image, {"name": "unplaced.png", "bbox": None}],
    )

    items = _items(layout)
    assert [item.kind for item in items] == ["image", "paragraph"]
    assert items[0].payload["image"] is image
    assert items[0].line_indices == ()
    assert items[1].line_indices == (0,)


@pytest.mark.parametrize("with_images", [False, True])
def test_ocr_fallback_preserves_source_block_order_when_placing_images(with_images):
    blocks = [_block("left1", (10, 10, 85, 20)),
              _block("left2", (10, 40, 85, 50)),
              _block("right1", (115, 10, 190, 20))]
    lines = [_line(block["id"], block["bbox"], block["id"]) for block in blocks]
    images = ([{"name": "between.png", "bbox": [20, 25, 80, 35]}]
              if with_images else [])

    layout, warnings = build_page_layout(
        page=1, width=200, height=300, blocks=blocks, lines=lines,
        images=images, infer_layout=False,
    )

    items = _items(layout)
    assert [item.payload["block"]["id"] for item in items
            if item.kind == "paragraph"] == ["left1", "left2", "right1"]
    assert [index for item in items for index in item.line_indices] == [0, 1, 2]
    assert len(layout.sections) == len(layout.sections[0].columns) == 1
    assert warnings == ()
    if with_images:
        assert [item.kind for item in items] == [
            "paragraph", "image", "paragraph", "paragraph"]
        assert items[1].payload["image"]["name"] == "between.png"


def test_disabled_inference_returns_searchable_single_column_fallback():
    line = _line("b1", (20, 20, 180, 30), "ocr text")

    layout, warnings = build_page_layout(
        page=1,
        width=200,
        height=300,
        blocks=[_block("b1", (20, 20, 180, 30))],
        lines=[line],
        infer_layout=False,
    )

    assert warnings == ()
    assert layout.fallback_reason == "layout inference disabled"
    assert len(layout.sections) == 1
    assert len(layout.sections[0].columns) == 1
    assert _items(layout)[0].payload["lines"] == (line,)


def _layout_with_line_indexes(*indexes):
    item = LayoutItem(
        kind="paragraph",
        bbox=(0, 0, 10, 10),
        payload={"block": {"id": "b1"}, "lines": ()},
        line_indices=tuple(indexes),
    )
    column = LayoutColumn(bbox=(0, 0, 100, 100), items=(item,))
    section = LayoutSection(bbox=(0, 0, 100, 100), columns=(column,))
    return PageLayout(page=1, width=100, height=100, sections=(section,))


def test_validate_line_ownership_rejects_a_missing_line():
    with pytest.raises(AssertionError, match="missing"):
        validate_line_ownership(_layout_with_line_indexes(0), line_count=2)


def test_validate_line_ownership_rejects_a_duplicate_line():
    with pytest.raises(AssertionError, match="duplicate"):
        validate_line_ownership(_layout_with_line_indexes(0, 0), line_count=1)


def _cell(bbox):
    return {"bbox": list(bbox), "font": {"name": "Times", "size": 10.0}}


def _stream_table(**overrides):
    record = {
        "id": "p0001_t01",
        "strategy": "stream",
        "bbox": [20, 40, 180, 80],
        "rows": [["A", "B"], ["1", "2"]],
        "cells": [
            [_cell((20, 40, 100, 60)), _cell((100, 40, 180, 60))],
            [_cell((20, 60, 100, 80)), _cell((100, 60, 180, 80))],
        ],
    }
    record.update(overrides)
    return record


def _table_lines(block_id="b1"):
    return [
        _line(block_id, (25, 44, 175, 54), "A B"),
        _line(block_id, (25, 64, 175, 74), "1 2"),
    ]


def test_valid_stream_table_consumes_matching_lines_once():
    indexes, reason = accept_stream_table(_stream_table(), _table_lines())

    assert indexes == (0, 1)
    assert reason is None


def test_repeated_tokens_are_compared_as_a_multiset():
    table = _stream_table(rows=[["A", "A"], ["B", "C"]])
    lines = [
        _line("b1", (25, 44, 175, 54), "A B"),
        _line("b1", (25, 64, 175, 74), "C"),
    ]

    indexes, reason = accept_stream_table(table, lines)

    assert indexes is None
    assert reason == "table/page token coverage below threshold"


def test_stream_table_rejects_near_match_that_would_drop_a_source_token():
    rows = [["a", "b", "c", "d", "e"], ["f", "g", "h", "i", "j"]]
    cells = [
        [
            _cell((column * 20, row * 10, (column + 1) * 20, (row + 1) * 10))
            for column in range(5)
        ]
        for row in range(2)
    ]
    table = _stream_table(bbox=[0, 0, 100, 20], rows=rows, cells=cells)
    lines = [
        _line("b1", (1, 1, 99, 9), "a b c d e OMITTED"),
        _line("b1", (1, 11, 99, 19), "f g h i j"),
    ]

    indexes, reason = accept_stream_table(table, lines)

    assert indexes is None
    assert reason == "table/page token mismatch would lose text"


def test_stream_table_rejects_missing_bbox():
    table = _stream_table()
    del table["bbox"]

    indexes, reason = accept_stream_table(table, _table_lines())

    assert indexes is None
    assert reason == "missing or invalid table bbox"


def test_stream_table_rejects_one_row_or_one_column():
    one_row = _stream_table(
        rows=[["A", "B"]], cells=[[_cell((20, 40, 100, 80)), _cell((100, 40, 180, 80))]]
    )
    one_column = _stream_table(
        rows=[["A"], ["1"]],
        cells=[[_cell((20, 40, 180, 60))], [_cell((20, 60, 180, 80))]],
    )

    assert accept_stream_table(one_row, _table_lines())[0] is None
    assert accept_stream_table(one_column, _table_lines())[0] is None


def test_stream_table_rejects_dimension_mismatch():
    table = _stream_table(cells=[[_cell((20, 40, 100, 60))]])

    indexes, reason = accept_stream_table(table, _table_lines())

    assert indexes is None
    assert reason == "table row/cell dimensions disagree"


def test_stream_table_rejects_nonempty_cell_without_geometry():
    table = _stream_table()
    table["cells"][0][1] = None

    indexes, reason = accept_stream_table(table, _table_lines())

    assert indexes is None
    assert reason == "non-empty cell is missing geometry"


def test_stream_table_rejects_cells_outside_bbox():
    table = _stream_table()
    table["cells"][1][1] = _cell((100, 60, 190, 80))

    indexes, reason = accept_stream_table(table, _table_lines())

    assert indexes is None
    assert reason == "cell lies outside table bbox"


def test_stream_table_rejects_text_below_threshold():
    lines = [
        _line("b1", (25, 44, 175, 54), "unrelated words"),
        _line("b1", (25, 64, 175, 74), "remain prose"),
    ]

    indexes, reason = accept_stream_table(_stream_table(), lines)

    assert indexes is None
    assert reason == "table/page token coverage below threshold"


def test_rejected_stream_table_leaves_all_lines_in_paragraphs():
    lines = _table_lines()
    layout, warnings = build_page_layout(
        page=1,
        width=200,
        height=120,
        blocks=[_block("b1", (20, 40, 180, 80))],
        lines=lines,
        stream_tables=[_stream_table(rows=[["wrong", "text"], ["x", "y"]])],
    )

    assert [item.kind for item in _items(layout)] == ["paragraph"]
    assert _items(layout)[0].line_indices == (0, 1)
    assert warnings == (
        "docx-layout: page 1 stream table p0001_t01 rejected: "
        "table/page token coverage below threshold",
    )


def test_mixed_block_splits_before_and_after_accepted_table():
    before = _line("b1", (20, 20, 180, 30), "before")
    inside = _table_lines()
    after = _line("b1", (20, 90, 180, 100), "after")
    lines = [before, *inside, after]

    layout, warnings = build_page_layout(
        page=1,
        width=200,
        height=120,
        blocks=[_block("b1", (20, 20, 180, 100))],
        lines=lines,
        stream_tables=[_stream_table()],
    )

    assert warnings == ()
    items = _items(layout)
    assert [item.kind for item in items] == ["paragraph", "table", "paragraph"]
    assert [item.line_indices for item in items] == [(0,), (1, 2), (3,)]
    assert items[0].bbox == (20.0, 20.0, 180.0, 30.0)
    assert items[2].bbox == (20.0, 90.0, 180.0, 100.0)
    assert items[0].payload["lines"][0]["runs"] == before["runs"]
    assert items[2].payload["lines"][0]["runs"] == after["runs"]
    assert items[1].payload["block"] == {
        "id": "stream-p0001_t01",
        "role": "table",
        "table_id": "p0001_t01",
        "bbox": [20, 40, 180, 80],
    }


def _layout_for_boxes(*boxes, width=200, height=140):
    blocks = []
    lines = []
    for index, bbox in enumerate(boxes):
        block_id = f"b{index}"
        blocks.append(_block(block_id, bbox))
        lines.append(_line(block_id, bbox, block_id))
    return build_page_layout(
        page=1, width=width, height=height, blocks=blocks, lines=lines
    )[0]


def test_full_width_then_two_columns_then_full_width_makes_three_sections():
    layout = _layout_for_boxes(
        (10, 0, 190, 15),
        (10, 30, 85, 45),
        (115, 30, 190, 45),
        (10, 50, 85, 65),
        (115, 50, 190, 65),
        (10, 80, 190, 95),
    )

    assert [len(section.columns) for section in layout.sections] == [1, 2, 1]
    assert [item.payload["source_block_id"] for item in layout.sections[1].columns[0].items] == [
        "b1",
        "b3",
    ]
    assert [item.payload["source_block_id"] for item in layout.sections[1].columns[1].items] == [
        "b2",
        "b4",
    ]
    assert layout.sections[1].gutter == 30.0


def test_compatible_two_column_rows_merge():
    layout = _layout_for_boxes(
        (10, 0, 85, 15),
        (115, 0, 190, 15),
        (12, 20, 84, 35),
        (116, 20, 188, 35),
    )

    assert len(layout.sections) == 1
    assert len(layout.sections[0].columns) == 2
    assert [len(column.items) for column in layout.sections[0].columns] == [2, 2]


def test_two_column_labels_merge_with_wider_text_at_the_same_origins():
    layout = _layout_for_boxes(
        (71.04, 455.18, 126.15, 470.30),
        (676.56, 456.62, 740.56, 471.74),
        (71.04, 539.42, 306.37, 571.58),
        (676.56, 540.86, 877.81, 572.78),
        width=935.52,
        height=609.60,
    )

    assert len(layout.sections) == 1
    assert len(layout.sections[0].columns) == 2
    assert [len(column.items) for column in layout.sections[0].columns] == [2, 2]


def test_a_row_inside_one_existing_column_keeps_the_two_column_section():
    layout = _layout_for_boxes(
        (10, 0, 85, 15),
        (115, 0, 190, 15),
        (12, 20, 80, 32),
    )

    assert len(layout.sections) == 1
    assert len(layout.sections[0].columns) == 2
    assert [len(column.items) for column in layout.sections[0].columns] == [2, 1]


def test_incompatible_column_boundaries_split_sections():
    layout = _layout_for_boxes(
        (10, 0, 80, 24),
        (120, 0, 190, 24),
        (25, 30, 85, 54),
        (105, 30, 180, 54),
    )

    assert [len(section.columns) for section in layout.sections] == [2, 2]


def test_a_gutter_spanning_row_closes_two_columns():
    layout = _layout_for_boxes(
        (10, 0, 85, 24),
        (115, 0, 190, 24),
        (10, 30, 190, 45),
    )

    assert [len(section.columns) for section in layout.sections] == [2, 1]


def test_three_apparent_columns_fall_back_to_one():
    layout = _layout_for_boxes(
        (0, 0, 50, 30),
        (75, 0, 125, 30),
        (150, 0, 200, 30),
    )

    assert len(layout.sections) == 1
    assert len(layout.sections[0].columns) == 1
    assert len(layout.sections[0].columns[0].items) == 3


def test_short_two_column_band_stays_two_columns():
    """The IR reports a short band's two columns; the writer picks the frame.

    Replaces `test_short_two_column_band_folds_to_one`, which pinned
    `MIN_TWO_COLUMN_HEIGHT_PT = 24.0` collapsing any band under 24pt to
    one column. That floor guarded the renderer (Word balances a short
    native-column section), not the reading; the same 24.0pt line now
    lives in `docx_layout.SHORT_SECTION_MAX_HEIGHT_PT` and chooses a
    1x2 table instead. Catches: the collapse coming back -- on the
    pre-fix code this layout has one column, not two.
    """
    layout = _layout_for_boxes((10, 0, 85, 20), (115, 0, 190, 20))

    assert len(layout.sections) == 1
    assert len(layout.sections[0].columns) == 2
    assert layout.sections[0].gutter == 30.0


@pytest.mark.parametrize(
    ("right_x0", "expected_columns"),
    [(97.0, 2), (96.99, 1)],
)
def test_gutter_threshold_is_inclusive(right_x0, expected_columns):
    layout = _layout_for_boxes((10, 0, 85, 30), (right_x0, 0, 190, 30))

    assert len(layout.sections[0].columns) == expected_columns


@pytest.mark.parametrize(
    ("left_box", "right_box", "page"),
    [
        # tes6 p2: labels 106.8pt wide beside values 289.2pt wide, 2.71:1.
        ((25.5, 35.3, 132.3, 136.5), (280.6, 24.0, 569.8, 136.5),
         (595.3, 841.9)),
        # tes5 p1: labels 320.6pt wide beside values 53.8pt wide, 5.96:1.
        ((36.9, 197.7, 357.5, 285.0), (391.2, 197.7, 445.0, 262.4),
         (595.3, 841.9)),
    ],
)
def test_a_lopsided_label_value_row_is_two_columns(left_box, right_box, page):
    """A key/value region's two columns are unequal by nature.

    Real geometry from the two documents that stacked. Replaces
    `test_width_ratio_threshold_is_inclusive`, which pinned
    `COLUMN_WIDTH_RATIO_MAX = 2.0`. Catches: the ratio cap coming back --
    on the pre-fix code both layouts have one column, not two.
    """
    layout = _layout_for_boxes(left_box, right_box, width=page[0],
                               height=page[1])

    assert len(layout.sections) == 1
    assert len(layout.sections[0].columns) == 2
    assert [item.payload["source_block_id"]
            for column in layout.sections[0].columns
            for item in column.items] == ["b0", "b1"]


def test_a_group_whose_items_do_not_share_a_left_edge_is_not_a_column():
    """What the ratio cap was really protecting, kept rejected.

    `tes7` page 1: the label 'Rektor' at x 141.9-177.3 shares a line band
    with a banner spanning x 294.6-719.7 AND with 'Wakil Rektor' at x
    611.2-678.8 below the banner's right end. The gutter rule clusters
    banner and second label into one right-hand group, which the old cap
    rejected only because that group was 12.03 times wider than 'Rektor'.
    The group is not a column: its items start 316.6pt apart. Catches:
    accepting the split -- with `_is_column` removed this layout has two
    columns, and 'Wakil Rektor' lands in a column with the banner.
    """
    layout = _layout_for_boxes(
        (141.9, 463.1, 177.3, 475.1),
        (294.6, 449.4, 719.7, 470.5),
        (611.2, 463.1, 678.8, 475.1),
        width=841.9, height=595.3,
    )

    assert len(layout.sections) == 1
    assert len(layout.sections[0].columns) == 1
    assert [item.payload["source_block_id"]
            for item in layout.sections[0].columns[0].items] == [
        "b1", "b0", "b2"]


def _paragraph_item(block_id, line_boxes, texts=None):
    texts = texts or [f"line {index}" for index in range(len(line_boxes))]
    lines = tuple(_line(block_id, box, text) for box, text in zip(line_boxes, texts))
    bbox = (min(b[0] for b in line_boxes), min(b[1] for b in line_boxes),
            max(b[2] for b in line_boxes), max(b[3] for b in line_boxes))
    return LayoutItem(
        kind="paragraph", bbox=bbox,
        payload={"block": _block(block_id, bbox, text="\n".join(texts)),
                 "source_block_id": block_id, "lines": lines},
        line_indices=tuple(range(10, 10 + len(line_boxes))),
    )


def test_two_lines_beside_each_other_split_into_parts():
    """`tes7` page 1's 'p0001_b26': the date line at x 570.9-719.7, y
    449.4-461.4 and the placeholder at x 294.6-352.0, y 458.5-470.5 --
    horizontally disjoint, and each inside the other's band by 2.9pt --
    are one ingest block. They come apart as `__part1` / `__part2`,
    each with its own bbox, lines and line indices, the block's other
    fields carried over.
    """
    item = _paragraph_item(
        "p0001_b26",
        [(570.9, 449.4, 719.7, 461.4), (294.6, 458.5, 352.0, 470.5)],
        ["${university_city}, ${tglijasah}", "${fotomhs}"])

    parts = split_side_by_side(item)

    assert [part.payload["block"]["id"] for part in parts] == [
        "p0001_b26__part1", "p0001_b26__part2"]
    assert [part.bbox for part in parts] == [
        (570.9, 449.4, 719.7, 461.4), (294.6, 458.5, 352.0, 470.5)]
    assert [part.payload["block"]["bbox"] for part in parts] == [
        [570.9, 449.4, 719.7, 461.4], [294.6, 458.5, 352.0, 470.5]]
    assert [part.line_indices for part in parts] == [(10,), (11,)]
    assert [part.payload["lines"] for part in parts] == [
        (item.payload["lines"][0],), (item.payload["lines"][1],)]
    assert all(part.payload["source_block_id"] == "p0001_b26" for part in parts)
    assert all(part.payload["block"]["role"] == "body" for part in parts)


def test_stacked_or_merely_disjoint_lines_stay_one_item():
    """The evidence is BOTH conditions. Two lines one under the other
    (a paragraph) overlap horizontally; a right-aligned line over a
    left-aligned one (`tes6` page 2's 'p0002_b01', x 474.3-569.8 then
    280.6-365.4, 2.3pt apart vertically) is disjoint but not in the
    same band. Neither splits, and the item comes back as itself.
    """
    stacked = _paragraph_item(
        "b1", [(20.0, 20.0, 180.0, 30.0), (20.0, 31.0, 150.0, 41.0)])
    disjoint = _paragraph_item(
        "b2", [(474.3, 24.0, 569.8, 33.0), (280.6, 35.3, 365.4, 44.3)])

    assert split_side_by_side(stacked) == (stacked,)
    assert split_side_by_side(disjoint) == (disjoint,)
    assert split_side_by_side(stacked)[0] is stacked


def test_a_side_by_side_run_splits_at_every_seam():
    """`tes6` page 1's footer: '*) NH : Nilai Huruf' (x 25.5-98.6, y
    797.3-806.3), 'Halaman/ Page : 1/2' (x 496.1-568.0, y 800.7-809.7),
    'NA : Nilai Angka' (x 36.9-101.1, y 808.6-817.6). Each neighbour
    pair is beside the other, so three parts -- the third line is not
    rejoined to the first across the page number between them.
    """
    item = _paragraph_item("p0001_b03", [
        (25.5, 797.3, 98.6, 806.3), (496.1, 800.7, 568.0, 809.7),
        (36.9, 808.6, 101.1, 817.6)])

    parts = split_side_by_side(item)

    assert [part.payload["block"]["id"] for part in parts] == [
        "p0001_b03__part1", "p0001_b03__part2", "p0001_b03__part3"]
    assert [part.line_indices for part in parts] == [(10,), (11,), (12,)]


def test_split_side_by_side_leaves_tables_and_lineless_items_alone():
    table = LayoutItem(kind="table", bbox=(0, 0, 10, 10),
                       payload={"block": _block("t1", (0, 0, 10, 10))})
    lineless = LayoutItem(kind="paragraph", bbox=(0, 0, 10, 10),
                          payload={"block": _block("b1", (0, 0, 10, 10)),
                                   "lines": ()})

    assert split_side_by_side(table) == (table,)
    assert split_side_by_side(lineless) == (lineless,)

