"""Table detection: ruled tables first, then whitespace-aligned ones.

Which strategy fired is recorded, because stream results are markedly less
trustworthy and the agent needs to know when to go read the page instead.
"""

_LATTICE = {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
_STREAM = {"vertical_strategy": "text", "horizontal_strategy": "text",
           "intersection_tolerance": 5}

MIN_ROWS = 2
MIN_COLS = 2


def _clean(rows) -> list[list[str]]:
    return [[(cell or "").replace("\n", " ").strip() for cell in row]
            for row in rows]


def _usable(rows) -> bool:
    if len(rows) < MIN_ROWS or len(rows[0]) < MIN_COLS:
        return False
    filled = sum(1 for row in rows for cell in row if cell)
    return filled >= len(rows) * len(rows[0]) * 0.5


def extract_tables(page, page_no: int) -> list[dict]:
    found: list[dict] = []
    for strategy, settings, confidence in (("lattice", _LATTICE, 0.9),
                                           ("stream", _STREAM, 0.6)):
        try:
            raw = page.find_tables(table_settings=settings)
        except Exception:
            continue
        candidates = []
        for table in raw:
            rows = _clean(table.extract())
            if _usable(rows):
                candidates.append((table, rows))
        if candidates:
            for index, (table, rows) in enumerate(candidates, start=1):
                found.append({
                    "id": f"p{page_no:04d}_t{index:02d}",
                    "page": page_no,
                    "rows": rows,
                    "header": rows[0],
                    "strategy": strategy,
                    "confidence": confidence,
                    "bbox": [round(v, 2) for v in table.bbox],
                })
            break  # lattice results win outright; never mix strategies
    return found
