"""Pure intermediate layout model for flow-oriented converters."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import re
from typing import Any, Literal, Sequence


BBox = tuple[float, float, float, float]
STREAM_TOKEN_COVERAGE = 0.90
GEOMETRY_TOLERANCE_PT = 1.0
COLUMN_GUTTER_MIN_PT = 12.0
COLUMN_BOUNDARY_TOLERANCE_PT = 6.0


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
    for row_index, row in enumerate(cells):
        for column_index, cell in enumerate(row):
            if cell is None:
                value = rows[row_index][column_index]
                if value is not None and str(value).strip():
                    return None, "non-empty cell is missing geometry"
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
    if table_tokens != page_tokens:
        return None, "table/page token mismatch would lose text"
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


def _items_bbox(items: Sequence[LayoutItem]) -> BBox:
    return (
        min(item.bbox[0] for item in items),
        min(item.bbox[1] for item in items),
        max(item.bbox[2] for item in items),
        max(item.bbox[3] for item in items),
    )


def split_side_by_side(item: LayoutItem) -> tuple[LayoutItem, ...]:
    """`item` cut into `__partN` items wherever two consecutive lines sit
    BESIDE each other -- horizontally disjoint and overlapping each
    other's line band -- or `(item,)` when none do.

    Ingest groups lines into a block by vertical gap and font size alone
    (`textlayer._starts_new_block`), so two lines that share a band but
    not a column can arrive as one paragraph. On `tes7` page 1 the date
    line '${university_city}, ${tglijasah}' at x 570.9-719.7, y
    449.4-461.4 and the photo placeholder '${fotomhs}' at x 294.6-352.0,
    y 458.5-470.5 are one block, 'p0001_b26', 218.9pt apart with 2.9pt
    of band in common. No paragraph has two lines that overlap each
    other's band, so that is the evidence, and nothing weaker: lines
    merely disjoint horizontally (a right-aligned date over a
    left-aligned salutation) stay one paragraph.

    The parts follow `build_page_layout`'s own convention for a block a
    stream table cuts -- `<id>__partN`, each with its own bbox and
    lines, the block's other fields untouched -- so every consumer
    already treats them as pieces of a block: no key/value grid, no
    box, no decoration of their own (`_render_ir_column`,
    `_boxed_item_deco`).

    `build_page_layout` does not apply this to every block: `tes6` page
    1's footer '*) NH : Nilai Huruf' / 'Halaman/ Page : 1/2' / 'NA :
    Nilai Angka' has the same shape (the page number overlaps both
    legend lines' bands), and reading it as three paragraphs re-flows a
    footer that renders where it should. A consumer that needs the
    lines apart -- the signature gate, for the placeholder between two
    signing columns -- asks for the split.
    """
    if item.kind != "paragraph":
        return (item,)
    lines = tuple(item.payload.get("lines", ()))
    indices = tuple(item.line_indices)
    if len(lines) < 2 or len(indices) != len(lines):
        return (item,)
    groups: list[list[int]] = [[0]]
    for position in range(1, len(lines)):
        previous = _bbox(lines[position - 1])
        current = _bbox(lines[position])
        disjoint = current[0] >= previous[2] or current[2] <= previous[0]
        same_band = current[1] < previous[3] and previous[1] < current[3]
        if disjoint and same_band:
            groups.append([position])
        else:
            groups[-1].append(position)
    if len(groups) == 1:
        return (item,)
    block = item.payload["block"]
    parts: list[LayoutItem] = []
    for part, group in enumerate(groups, start=1):
        group_lines = tuple(lines[position] for position in group)
        bbox = _union_bbox(group_lines)
        part_block = dict(block)
        part_block["id"] = f"{block['id']}__part{part}"
        part_block["bbox"] = list(bbox)
        parts.append(
            LayoutItem(
                kind="paragraph",
                bbox=bbox,
                payload={**item.payload, "block": part_block,
                         "lines": group_lines},
                line_indices=tuple(indices[position] for position in group),
            )
        )
    return tuple(parts)


def _group_rows(items: Sequence[LayoutItem]) -> list[tuple[LayoutItem, ...]]:
    rows: list[list[LayoutItem]] = []
    row_tops: list[float] = []
    row_bottoms: list[float] = []
    for item in sorted(items, key=_item_sort_key):
        if rows and item.bbox[1] < row_bottoms[-1] and item.bbox[3] > row_tops[-1]:
            rows[-1].append(item)
            row_tops[-1] = min(row_tops[-1], item.bbox[1])
            row_bottoms[-1] = max(row_bottoms[-1], item.bbox[3])
        else:
            rows.append([item])
            row_tops.append(item.bbox[1])
            row_bottoms.append(item.bbox[3])
    return [tuple(sorted(row, key=lambda item: item.bbox[0])) for row in rows]


def _is_column(group: Sequence[LayoutItem]) -> bool:
    """Do these side-by-side-clustered items actually stack in one column?

    This replaces a blanket `COLUMN_WIDTH_RATIO_MAX = 2.0` cap on the two
    groups' width ratio.  That cap was there to stop a row like `tes7`
    page 1 -- the label 'Rektor' at x 141.9-177.3 beside a group whose
    bbox is 294.6-719.7 -- from being called two columns: ratio 12.03,
    rejected.  But the cap rejects by the wrong evidence.  A key/value
    region IS legitimately lopsided: on `tes6` page 2 the labels occupy
    106.8pt against 289.2pt of values (ratio 2.71) and on `tes5` page 1
    it is 320.6pt against 53.8pt (ratio 5.96).  Both were thrown away.

    What is actually wrong with the `tes7` row is not its proportions but
    that its right-hand group is not a column at all: it holds a banner
    starting at x=294.6 and a second label starting at x=611.2, 316.6pt
    apart, one overlapping the other's line band.  A column's items share
    a left edge -- that is the same evidence `_inside_column` and
    `_compatible_columns` already use to decide column membership -- so
    require it here, at the same `COLUMN_BOUNDARY_TOLERANCE_PT`.  The
    `tes7` row still fails (316.6 > 6.0); both key/value pairs pass,
    whatever their widths.
    """
    lefts = [item.bbox[0] for item in group]
    return max(lefts) - min(lefts) <= COLUMN_BOUNDARY_TOLERANCE_PT


def _classify_row(
    row: Sequence[LayoutItem],
) -> tuple[tuple[LayoutItem, ...], ...]:
    groups: list[list[LayoutItem]] = []
    group_right = 0.0
    for item in sorted(row, key=lambda candidate: candidate.bbox[0]):
        if groups and item.bbox[0] - group_right >= COLUMN_GUTTER_MIN_PT:
            groups.append([item])
            group_right = item.bbox[2]
        elif groups:
            groups[-1].append(item)
            group_right = max(group_right, item.bbox[2])
        else:
            groups.append([item])
            group_right = item.bbox[2]

    if len(groups) != 2:
        return (tuple(sorted(row, key=_item_sort_key)),)
    if not all(_is_column(group) for group in groups):
        return (tuple(sorted(row, key=_item_sort_key)),)
    return tuple(tuple(group) for group in groups)


def _compatible_columns(
    existing: Sequence[BBox], candidate: Sequence[BBox]
) -> bool:
    """Rows share columns when each column retains a left or right anchor."""
    return all(
        min(abs(old_box[0] - new_box[0]), abs(old_box[2] - new_box[2]))
        <= COLUMN_BOUNDARY_TOLERANCE_PT
        for old_box, new_box in zip(existing, candidate)
    )


def _inside_column(item: LayoutItem, column: BBox) -> bool:
    return (
        item.bbox[0] >= column[0] - COLUMN_BOUNDARY_TOLERANCE_PT
        and item.bbox[2] <= column[2] + COLUMN_BOUNDARY_TOLERANCE_PT
    )


def _new_section_builder(columns: Sequence[Sequence[LayoutItem]]) -> dict[str, Any]:
    materialized = [list(column) for column in columns]
    return {
        "columns": materialized,
        "column_boxes": [_items_bbox(column) for column in materialized],
    }


def _append_two_column_row(
    builder: dict[str, Any], columns: Sequence[Sequence[LayoutItem]]
) -> None:
    for index, column in enumerate(columns):
        builder["columns"][index].extend(column)
        builder["column_boxes"][index] = _items_bbox(builder["columns"][index])


def _builder_section(builder: dict[str, Any]) -> LayoutSection:
    """Close one builder into a section.

    A two-column builder used to be collapsed back to one column when the
    band was shorter than `MIN_TWO_COLUMN_HEIGHT_PT = 24.0`.  That floor
    was protecting against the renderer, not against a mis-read: the only
    container the docx writer had for two columns was a native Word
    newspaper section, and Word/LibreOffice BALANCE a short continuous
    two-column section, redistributing items by height instead of
    honouring the column break.  Measured on `tes5` page 1 with the floor
    simply removed: 'Department Identification Number' jumped from y=58.0
    to y=42.0, landing in a different line band from its left-hand twin
    'University Identification Number' at y=50.0 (source: both at y=43.2),
    and on page 2 'Keterangan Nilai / Degree Information' moved in the
    text stream entirely.  Collapsing at least kept the reading order.

    The geometry was never in doubt, so the IR now reports what it read
    and the choice of container moves to the writer:
    `docx_layout.SHORT_SECTION_MAX_HEIGHT_PT` keeps the same 24.0pt line
    and routes anything under it into a borderless 1x2 table, where
    nothing can be balanced.
    """
    columns: list[list[LayoutItem]] = builder["columns"]
    all_items = [item for column in columns for item in column]
    section_bbox = _items_bbox(all_items)
    if len(columns) == 2:
        column_boxes = [_items_bbox(column) for column in columns]
        gutter = max(0.0, column_boxes[1][0] - column_boxes[0][2])
        return LayoutSection(
            bbox=section_bbox,
            columns=tuple(
                LayoutColumn(
                    bbox=column_box,
                    items=tuple(sorted(column, key=_item_sort_key)),
                )
                for column_box, column in zip(column_boxes, columns)
            ),
            gutter=gutter,
        )
    ordered = tuple(sorted(all_items, key=_item_sort_key))
    return LayoutSection(
        bbox=section_bbox,
        columns=(LayoutColumn(bbox=section_bbox, items=ordered),),
    )


def _detect_sections(
    items: Sequence[LayoutItem], page_bbox: BBox
) -> tuple[LayoutSection, ...]:
    if not items:
        return (LayoutSection(page_bbox, (LayoutColumn(page_bbox, ()),)),)

    builders: list[dict[str, Any]] = []
    for row in _group_rows(items):
        row_columns = _classify_row(row)
        if not builders:
            builders.append(_new_section_builder(row_columns))
            continue

        active = builders[-1]
        active_columns: list[list[LayoutItem]] = active["columns"]
        if len(active_columns) == 2 and len(row_columns) == 2:
            row_boxes = [_items_bbox(column) for column in row_columns]
            if _compatible_columns(active["column_boxes"], row_boxes):
                _append_two_column_row(active, row_columns)
            else:
                builders.append(_new_section_builder(row_columns))
            continue

        if len(active_columns) == 2 and len(row_columns) == 1:
            target = None
            for index, column_box in enumerate(active["column_boxes"]):
                if all(_inside_column(item, column_box) for item in row_columns[0]):
                    target = index
                    break
            if target is not None:
                active_columns[target].extend(row_columns[0])
                active["column_boxes"][target] = _items_bbox(active_columns[target])
            else:
                builders.append(_new_section_builder(row_columns))
            continue

        if len(active_columns) == 1 and len(row_columns) == 1:
            active_columns[0].extend(row_columns[0])
            active["column_boxes"][0] = _items_bbox(active_columns[0])
            continue

        builders.append(_new_section_builder(row_columns))

    return tuple(_builder_section(builder) for builder in builders)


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

    image_items: list[LayoutItem] = []
    for image in images:
        if image.get("bbox") is not None:
            image_items.append(
                LayoutItem(kind="image", bbox=_bbox(image), payload={"image": image})
            )

    if infer_layout:
        items.extend(image_items)
        items.sort(key=_item_sort_key)
    else:
        # OCR block order is authoritative; only images need positioning.
        for image_item in sorted(image_items, key=_item_sort_key):
            position = next(
                (index for index, item in enumerate(items)
                 if _item_sort_key(item) > _item_sort_key(image_item)),
                len(items),
            )
            items.insert(position, image_item)
    page_bbox = (0.0, 0.0, float(width), float(height))
    sections = (
        _detect_sections(items, page_bbox)
        if infer_layout
        else (LayoutSection(page_bbox, (LayoutColumn(page_bbox, tuple(items)),)),)
    )
    layout = PageLayout(
        page=page,
        width=float(width),
        height=float(height),
        sections=sections,
        fallback_reason=None if infer_layout else "layout inference disabled",
    )
    validate_line_ownership(layout, len(lines))
    return layout, tuple(warning_messages)
