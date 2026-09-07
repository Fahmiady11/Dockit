"""Pure intermediate layout model for flow-oriented converters."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import re
from typing import Any, Literal, Sequence


BBox = tuple[float, float, float, float]
STREAM_TOKEN_COVERAGE = 0.90
GEOMETRY_TOLERANCE_PT = 1.0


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


def _valid_bbox(value: Any) -> BBox | None:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        bbox = tuple(float(part) for part in value)
    except (TypeError, ValueError):
        return None
    if bbox[0] >= bbox[2] or bbox[1] >= bbox[3]:
        return None
    return bbox  # type: ignore[return-value]


def _line_text(line: dict[str, Any]) -> str:
    return " ".join(str(run.get("text", "")) for run in line.get("runs", ()))


def normalize_tokens(text: str) -> Counter[str]:
    """Return case-folded Unicode word-token multiplicities."""
    return Counter(re.findall(r"\w+", text.casefold(), flags=re.UNICODE))


def _distinct_bands(values: Sequence[float]) -> int:
    bands: list[float] = []
    for value in sorted(values):
        if not bands or abs(value - bands[-1]) > GEOMETRY_TOLERANCE_PT:
            bands.append(value)
    return len(bands)


def accept_stream_table(
    table: dict[str, Any], lines: Sequence[dict[str, Any]]
) -> tuple[tuple[int, ...] | None, str | None]:
    """Return consumed line indexes, or a bounded rejection reason."""
    table_bbox = _valid_bbox(table.get("bbox"))
    if table_bbox is None:
        return None, "missing or invalid table bbox"

    rows = table.get("rows")
    if not isinstance(rows, list) or len(rows) < 2:
        return None, "table needs at least two rows and columns"
    widths = [len(row) for row in rows if isinstance(row, list)]
    if len(widths) != len(rows) or not widths or min(widths) < 2:
        return None, "table needs at least two rows and columns"
    if len(set(widths)) != 1:
        return None, "table rows are not rectangular"
    row_count = sum(any(str(value).strip() for value in row) for row in rows)
    column_count = sum(
        any(str(rows[row_index][column]).strip() for row_index in range(len(rows)))
        for column in range(widths[0])
    )
    if row_count < 2 or column_count < 2:
        return None, "table needs at least two non-empty rows and columns"

    cells = table.get("cells")
    if (
        not isinstance(cells, list)
        or len(cells) != len(rows)
        or any(not isinstance(row, list) or len(row) != widths[0] for row in cells)
    ):
        return None, "table row/cell dimensions disagree"

    x_bands: list[float] = []
    y_bands: list[float] = []
    for row in cells:
        for cell in row:
            if cell is None:
                continue
            if not isinstance(cell, dict):
                return None, "missing or invalid cell bbox"
            cell_bbox = _valid_bbox(cell.get("bbox"))
            if cell_bbox is None:
                return None, "missing or invalid cell bbox"
            if (
                cell_bbox[0] < table_bbox[0] - GEOMETRY_TOLERANCE_PT
                or cell_bbox[1] < table_bbox[1] - GEOMETRY_TOLERANCE_PT
                or cell_bbox[2] > table_bbox[2] + GEOMETRY_TOLERANCE_PT
                or cell_bbox[3] > table_bbox[3] + GEOMETRY_TOLERANCE_PT
            ):
                return None, "cell lies outside table bbox"
            x_bands.append(cell_bbox[0])
            y_bands.append(cell_bbox[1])
    if _distinct_bands(x_bands) < 2 or _distinct_bands(y_bands) < 2:
        return None, "cell geometry lacks row or column bands"

    selected: list[int] = []
    for index, line in enumerate(lines):
        line_bbox = _valid_bbox(line.get("bbox"))
        if line_bbox is None:
            continue
        center_x = (line_bbox[0] + line_bbox[2]) / 2.0
        center_y = (line_bbox[1] + line_bbox[3]) / 2.0
        if (
            table_bbox[0] <= center_x <= table_bbox[2]
            and table_bbox[1] <= center_y <= table_bbox[3]
        ):
            selected.append(index)

    table_tokens = normalize_tokens(
        " ".join(str(value) for row in rows for value in row if value is not None)
    )
    page_tokens = normalize_tokens(" ".join(_line_text(lines[index]) for index in selected))
    if not table_tokens or not page_tokens:
        return None, "table/page token coverage below threshold"
    matched = table_tokens & page_tokens
    table_coverage = sum(matched.values()) / sum(table_tokens.values())
    page_coverage = sum(matched.values()) / sum(page_tokens.values())
    if min(table_coverage, page_coverage) < STREAM_TOKEN_COVERAGE:
        return None, "table/page token coverage below threshold"
    return tuple(selected), None


def _consecutive_groups(indexes: Sequence[int]) -> list[tuple[int, ...]]:
    groups: list[list[int]] = []
    for index in indexes:
        if not groups or index != groups[-1][-1] + 1:
            groups.append([index])
        else:
            groups[-1].append(index)
    return [tuple(group) for group in groups]


def _union_bbox(lines: Sequence[dict[str, Any]]) -> BBox:
    boxes = [_bbox(line) for line in lines]
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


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
    lines_by_block: dict[str, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for index, line in enumerate(lines):
        lines_by_block[str(line.get("block", ""))].append((index, line))

    consumed: set[int] = set()
    table_items: list[LayoutItem] = []
    warning_messages: list[str] = []
    candidates = sorted(
        stream_tables,
        key=lambda table: (
            (_valid_bbox(table.get("bbox")) or (0.0, float("inf"), 0.0, 0.0))[1],
            (_valid_bbox(table.get("bbox")) or (float("inf"), 0.0, 0.0, 0.0))[0],
            str(table.get("id", "")),
        ),
    )
    if infer_layout:
        for table in candidates:
            indexes, reason = accept_stream_table(table, lines)
            if indexes is not None and consumed.intersection(indexes):
                indexes = None
                reason = "source lines overlap an accepted stream table"
            if indexes is None:
                warning_messages.append(
                    f"docx-layout: page {page} stream table "
                    f"{table.get('id', '<unknown>')} rejected: {reason}"
                )
                continue
            consumed.update(indexes)
            table_bbox = _bbox(table)
            table_block = {
                "id": f"stream-{table['id']}",
                "role": "table",
                "table_id": table["id"],
                "bbox": list(table["bbox"]),
            }
            table_items.append(
                LayoutItem(
                    kind="table",
                    bbox=table_bbox,
                    payload={"table": table, "block": table_block},
                    line_indices=indexes,
                )
            )

    items: list[LayoutItem] = []
    for block in blocks:
        if block.get("role") == "table":
            items.append(
                LayoutItem(kind="table", bbox=_bbox(block), payload={"block": block})
            )
            continue

        source_lines = lines_by_block.get(str(block.get("id", "")), [])
        remaining = [index for index, _ in source_lines if index not in consumed]
        groups = _consecutive_groups(remaining)
        if not source_lines:
            groups = [()]
        for part, group in enumerate(groups, start=1):
            group_lines = tuple(lines[index] for index in group)
            item_block = block
            item_bbox = _bbox(block)
            if group:
                item_bbox = _union_bbox(group_lines)
                if len(groups) > 1 or len(group) != len(source_lines):
                    item_block = dict(block)
                    item_block["id"] = f"{block['id']}__part{part}"
                    item_block["bbox"] = list(item_bbox)
            items.append(
                LayoutItem(
                    kind="paragraph",
                    bbox=item_bbox,
                    payload={
                        "block": item_block,
                        "source_block_id": block.get("id"),
                        "lines": group_lines,
                    },
                    line_indices=group,
                )
            )

    items.extend(table_items)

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
    return layout, tuple(warning_messages)
