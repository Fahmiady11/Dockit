"""pdfplumber words -> lines -> blocks, with column-aware reading order."""

import statistics

from .roles import HEADING_MAX_LINES

LINE_TOLERANCE = 3.0      # points of vertical wobble still counted one line
BLOCK_GAP_FACTOR = 1.6    # a gap this many line-heights apart starts a block
HEADING_SIZE_RATIO = 1.15
GUTTER_MIN_WIDTH = 18.0   # points of empty vertical band that marks a column
STYLE_SIZE_TOLERANCE = 0.5  # points of font-size change that starts a block


def _columns(words, page_width: float) -> list[list[dict]]:
    """Split words into columns when a clear vertical gutter exists."""
    if not words:
        return []
    occupied = [False] * (int(page_width) + 1)
    for word in words:
        for x in range(int(word["x0"]), min(int(word["x1"]) + 1, len(occupied))):
            occupied[x] = True
    gutters, run_start = [], None
    for x, filled in enumerate(occupied):
        if not filled and run_start is None:
            run_start = x
        elif filled and run_start is not None:
            if x - run_start >= GUTTER_MIN_WIDTH:
                gutters.append((run_start, x))
            run_start = None
    inner = [g for g in gutters if g[0] > page_width * 0.2 and g[1] < page_width * 0.8]
    if not inner:
        return [words]
    split_at = max(inner, key=lambda g: g[1] - g[0])[0]
    left = [w for w in words if w["x0"] < split_at]
    right = [w for w in words if w["x0"] >= split_at]
    return [c for c in (left, right) if c]


def _lines(words) -> list[list[dict]]:
    lines, current = [], []
    for word in sorted(words, key=lambda w: (round(w["top"], 1), w["x0"])):
        if current and abs(word["top"] - current[0]["top"]) > LINE_TOLERANCE:
            lines.append(sorted(current, key=lambda w: w["x0"]))
            current = []
        current.append(word)
    if current:
        lines.append(sorted(current, key=lambda w: w["x0"]))
    return lines


def _line_size(line) -> float:
    return statistics.median([float(w.get("size") or 0.0) for w in line] or [0.0])


def _starts_new_block(line, previous, gap_limit: float) -> bool:
    """A block breaks on a vertical gap OR on a font-size change.

    Gap alone is not enough. A heading sitting one leading above its body
    text falls inside gap_limit, so the two merge into one block and the
    heading's size is then lost to the median in _make_block -- which is
    exactly how a heading silently becomes body text. Splitting on size
    keeps every block homogeneous, so its size means something.
    """
    if line[0]["top"] - previous[0]["bottom"] > gap_limit:
        return True
    size_now = _line_size(line)
    size_prev = _line_size(previous)
    return abs(size_now - size_prev) > STYLE_SIZE_TOLERANCE


def extract_blocks(page, page_no: int) -> list[dict]:
    words = page.extract_words(extra_attrs=["fontname", "size"])
    if not words:
        return []
    body_size = statistics.median([float(w.get("size") or 0.0) for w in words]) or 1.0

    blocks, order = [], 0
    for column in _columns(words, float(page.width)):
        lines = _lines(column)
        heights = [ln[0]["bottom"] - ln[0]["top"] for ln in lines] or [12.0]
        gap_limit = statistics.median(heights) * BLOCK_GAP_FACTOR
        group: list[list[dict]] = []
        for line in lines:
            if group and _starts_new_block(line, group[-1], gap_limit):
                blocks.append(_make_block(group, page_no, order, body_size))
                order += 1
                group = []
            group.append(line)
        if group:
            blocks.append(_make_block(group, page_no, order, body_size))
            order += 1
    return blocks


def _make_block(group, page_no: int, order: int, body_size: float) -> dict:
    words = [w for line in group for w in line]
    # Blocks are style-homogeneous (see _starts_new_block), so the first
    # line's size speaks for the block. Taking a median across every word
    # would let a long body run outvote the line that defines the block.
    # Note: consecutive-line size checks allow up to STYLE_SIZE_TOLERANCE
    # drift per line, so a long block may drift past group[0]'s size, but
    # the first line still anchors its semantic role (heading vs body).
    size = _line_size(group[0])
    name = words[0].get("fontname") or ""
    bold = "bold" in name.lower()
    # A block spanning more than HEADING_MAX_LINES lines is never a heading,
    # regardless of its measured size -- see roles.py. Real headings run
    # 1-3 lines; a longer block is prose, and on real documents this rule
    # catches short table-adjacent lines that the size score alone
    # over-classifies as headings.
    role = "heading" if (len(group) <= HEADING_MAX_LINES and
                         (size >= body_size * HEADING_SIZE_RATIO
                          or (bold and size > body_size))) else "body"
    return {
        "id": f"p{page_no:04d}_b{order + 1:02d}",
        "page": page_no,
        "bbox": [round(min(w["x0"] for w in words), 2),
                 round(min(w["top"] for w in words), 2),
                 round(max(w["x1"] for w in words), 2),
                 round(max(w["bottom"] for w in words), 2)],
        "role": role,
        "text": "\n".join(" ".join(w["text"] for w in line) for line in group),
        "font": {"name": name, "size": round(size, 2)},
        "order": order,
    }


def blocks_to_markdown(blocks: list[dict]) -> str:
    parts = []
    for block in blocks:
        if block["role"] == "heading":
            parts.append(f"## {block['text']}")
        elif block["role"] == "figure":
            parts.append(f"![{block['text'] or 'figure'}]({block['id']})")
        else:
            parts.append(block["text"])
    return "\n\n".join(parts) + "\n"
