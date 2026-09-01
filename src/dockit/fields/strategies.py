"""The six ways a field can be located without a model."""

import re

from ..errors import DockitError

KINDS = frozenset({"regex", "anchor", "table_cell", "table_with_header",
                   "bbox", "page_label"})

CONFIDENCE = {"regex": 0.97, "anchor_same_block": 0.92, "anchor_neighbour": 0.82,
              "table_cell": 0.9, "table_with_header": 0.9, "bbox": 0.75,
              "page_label": 0.7}
_ROW_OVERLAP = 4.0  # points of vertical overlap that count as the same line


class Context:
    """Everything the strategies may look at: blocks and tables, nothing else."""

    def __init__(self, pack):
        self.pack = pack
        manifest = pack.manifest()
        self.blocks = [b for page in manifest["pages_index"]
                       for b in pack.page_blocks(page["n"])]
        self.tables = manifest.get("tables", [])
        self._pages = {p["n"]: None for p in manifest["pages_index"]}

    def page_text(self, n: int) -> str:
        if self._pages.get(n) is None:
            self._pages[n] = self.pack.page_md(n)
        return self._pages[n]

    def all_text(self) -> str:
        return "\n".join(self.page_text(n) for n in sorted(self._pages))

    def block_for_offset(self, needle: str):
        for block in self.blocks:
            if needle in block["text"]:
                return block
        return None


def _pages_in_scope(ctx, page_hint):
    numbers = sorted(ctx._pages)
    if page_hint in (None, "any"):
        return numbers
    if page_hint == "last":
        return numbers[-1:]
    if page_hint == "first":
        return numbers[:1]
    return [int(page_hint)]


def _regex(spec, ctx):
    pattern = re.compile(spec["regex"], re.MULTILINE)
    for n in _pages_in_scope(ctx, spec.get("page")):
        match = pattern.search(ctx.page_text(n))
        if match:
            value = match.group(1) if match.groups() else match.group(0)
            return value.strip(), CONFIDENCE["regex"], n
    return None


def _anchor(spec, ctx):
    label = spec["anchor"]
    direction = spec.get("dir", "right")
    scope = set(_pages_in_scope(ctx, spec.get("page")))
    lowered = label.lower()

    for block in ctx.blocks:
        if block["page"] not in scope or lowered not in block["text"].lower():
            continue
        for line in block["text"].splitlines():
            if lowered not in line.lower():
                continue
            tail = line[line.lower().index(lowered) + len(label):]
            tail = tail.lstrip(" :\t-")
            if tail and direction == "right":
                return tail.strip(), CONFIDENCE["anchor_same_block"], block["page"]
        neighbour = _neighbour(block, direction, ctx)
        if neighbour:
            return (neighbour["text"].strip(),
                    CONFIDENCE["anchor_neighbour"], block["page"])
    return None


def _neighbour(anchor_block, direction, ctx):
    x0, top, x1, bottom = anchor_block["bbox"]
    same_page = [b for b in ctx.blocks
                 if b["page"] == anchor_block["page"] and b is not anchor_block]
    if direction == "right":
        candidates = [b for b in same_page
                      if b["bbox"][0] >= x1 - 1
                      and b["bbox"][1] < bottom - _ROW_OVERLAP
                      and b["bbox"][3] > top + _ROW_OVERLAP]
        return min(candidates, key=lambda b: b["bbox"][0], default=None)
    if direction == "below":
        candidates = [b for b in same_page if b["bbox"][1] >= bottom - 1]
        return min(candidates, key=lambda b: b["bbox"][1], default=None)
    if direction == "left":
        candidates = [b for b in same_page if b["bbox"][2] <= x0 + 1]
        return max(candidates, key=lambda b: b["bbox"][2], default=None)
    candidates = [b for b in same_page if b["bbox"][3] <= top + 1]
    return max(candidates, key=lambda b: b["bbox"][3], default=None)


def _table_with_header(spec, ctx):
    """Every row of the matching table, continuations included.

    Ingest copies a continuation table's real header onto its manifest
    entry, so a header search matches the original *and* each of its
    continuations. Returning at the first match would therefore hand back
    only the first page's slice of a multi-page table while reporting
    complete success. Instead, walk forward from the match and absorb the
    chain of tables that reference it -- directly or transitively, so a
    table split over three or more pages is handled too. A continuation's
    CSV holds only data rows (docpack.table_with_header), so its rows are
    appended verbatim, with no header row to skip.
    """
    wanted = [h.lower() for h in spec["table_with_header"]]
    for index, entry in enumerate(ctx.tables):
        header = [h.lower() for h in entry["header"]]
        if not all(w in header for w in wanted):
            continue
        rows = [list(row) for row in ctx.pack.table_rows(entry["id"])]
        chain = {entry["id"]}
        for later in ctx.tables[index + 1:]:
            # Continuations follow their parent immediately in page order;
            # the first table that does not chain back ends the run.
            if later.get("continues") not in chain:
                break
            chain.add(later["id"])
            rows.extend(list(row) for row in ctx.pack.table_rows(later["id"]))
        return rows, CONFIDENCE["table_with_header"], entry["page"]
    return None


def _table_cell(spec, ctx):
    rule = spec["table_cell"]
    needle = rule.get("row_contains", "").lower()
    column = rule.get("col", -1)
    for entry in ctx.tables:
        for row in ctx.pack.table_rows(entry["id"]):
            if any(needle in cell.lower() for cell in row):
                try:
                    return row[column].strip(), CONFIDENCE["table_cell"], entry["page"]
                except IndexError:
                    continue
    return None


def _bbox(spec, ctx):
    x0, top, x1, bottom = spec["bbox"]
    page = int(spec.get("page", 1))
    inside = [b for b in ctx.blocks
              if b["page"] == page
              and b["bbox"][0] >= x0 - 2 and b["bbox"][1] >= top - 2
              and b["bbox"][2] <= x1 + 2 and b["bbox"][3] <= bottom + 2]
    if not inside:
        return None
    text = " ".join(b["text"] for b in sorted(inside, key=lambda b: b["order"]))
    return text.strip(), CONFIDENCE["bbox"], page


def _page_label(spec, ctx):
    label = spec["page_label"].lower()
    for entry in ctx.pack.manifest().get("toc", []):
        if label in entry["text"].lower():
            return entry["text"], CONFIDENCE["page_label"], entry["page"]
    return None


_DISPATCH = {"regex": _regex, "anchor": _anchor, "table_cell": _table_cell,
             "table_with_header": _table_with_header, "bbox": _bbox,
             "page_label": _page_label}


def apply(spec: dict, ctx):
    """Return (value, confidence, page) or None. Raises on an unknown kind."""
    kind = next((k for k in spec if k in KINDS), None)
    if kind is None:
        raise DockitError("BAD_INPUT", f"no known strategy in {sorted(spec)}",
                          hint=f"use one of {', '.join(sorted(KINDS))}")
    return _DISPATCH[kind](spec, ctx)
