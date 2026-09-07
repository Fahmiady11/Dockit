"""Pure intermediate layout model for flow-oriented converters."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Literal, Sequence


BBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class LayoutItem:
    kind: Literal["paragraph", "table", "image"]
    bbox: BBox
    payload: dict[str, Any]
    line_indices: tuple[int, ...] = ()


@dataclass(frozen=True)
class LayoutColumn:
    bbox: BBox
    items: tuple[LayoutItem, ...]


@dataclass(frozen=True)
class LayoutSection:
    bbox: BBox
    columns: tuple[LayoutColumn, ...]
    gutter: float = 0.0


@dataclass(frozen=True)
class PageLayout:
    page: int
    width: float
    height: float
    sections: tuple[LayoutSection, ...]
    fallback_reason: str | None = None


def _bbox(record: dict[str, Any]) -> BBox:
    values = record["bbox"]
    return tuple(float(value) for value in values)  # type: ignore[return-value]


def _item_sort_key(item: LayoutItem) -> tuple[float, float, str]:
    return item.bbox[1], item.bbox[0], item.kind


def validate_line_ownership(layout: PageLayout, line_count: int) -> None:
    """Assert that each source line is owned exactly once."""
    owned = Counter(
        index
        for section in layout.sections
        for column in section.columns
        for item in column.items
        for index in item.line_indices
    )
    missing = [index for index in range(line_count) if owned[index] == 0]
    duplicate = [index for index, count in owned.items() if count > 1]
    assert not missing, f"missing source line ownership: {missing}"
    assert not duplicate, f"duplicate source line ownership: {duplicate}"


def build_page_layout(
    *,
    page: int,
    width: float,
    height: float,
    blocks: Sequence[dict[str, Any]],
    lines: Sequence[dict[str, Any]],
    images: Sequence[dict[str, Any]] = (),
    stream_tables: Sequence[dict[str, Any]] = (),
    infer_layout: bool = True,
) -> tuple[PageLayout, tuple[str, ...]]:
    """Build and validate one page's transient layout."""
    del stream_tables  # Stream inference is added by the next implementation task.

    lines_by_block: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for index, line in enumerate(lines):
        lines_by_block[str(line.get("block", ""))].append((index, line))

    items: list[LayoutItem] = []
    for block in blocks:
        if block.get("role") == "table":
            items.append(
                LayoutItem(kind="table", bbox=_bbox(block), payload={"block": block})
            )
            continue

        owned_lines = lines_by_block.get(str(block.get("id", "")), [])
        items.append(
            LayoutItem(
                kind="paragraph",
                bbox=_bbox(block),
                payload={
                    "block": block,
                    "source_block_id": block.get("id"),
                    "lines": tuple(line for _, line in owned_lines),
                },
                line_indices=tuple(index for index, _ in owned_lines),
            )
        )

    for image in images:
        if image.get("bbox") is not None:
            items.append(
                LayoutItem(kind="image", bbox=_bbox(image), payload={"image": image})
            )

    items.sort(key=_item_sort_key)
    page_bbox = (0.0, 0.0, float(width), float(height))
    column = LayoutColumn(bbox=page_bbox, items=tuple(items))
    section = LayoutSection(bbox=page_bbox, columns=(column,))
    layout = PageLayout(
        page=page,
        width=float(width),
        height=float(height),
        sections=(section,),
        fallback_reason=None if infer_layout else "layout inference disabled",
    )
    validate_line_ownership(layout, len(lines))
    return layout, ()
