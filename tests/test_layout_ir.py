import pytest

from dockit.convert.layout_ir import (
    LayoutColumn,
    LayoutItem,
    LayoutSection,
    PageLayout,
    build_page_layout,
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
