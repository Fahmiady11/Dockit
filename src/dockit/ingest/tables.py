"""Table detection: ruled tables first, then whitespace-aligned ones.

Which strategy fired is recorded, because stream results are markedly less
trustworthy and the agent needs to know when to go read the page instead.
"""

_LATTICE = {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
_STREAM = {"vertical_strategy": "text", "horizontal_strategy": "text",
           "intersection_tolerance": 5}

MIN_ROWS = 2
MIN_COLS = 2

_FILL_RATIO = 0.5


def _clean(rows) -> list[list[str]]:
    return [[(cell or "").replace("\n", " ").strip() for cell in row]
            for row in rows]


def _usable(rows) -> tuple[bool, str | None]:
    """Return (ok, reason). reason is None when ok, else a short human
    explanation with the observed numbers, for the caller to turn into a
    warning."""
    n_rows = len(rows)
    n_cols = len(rows[0]) if rows else 0
    if n_rows < MIN_ROWS:
        return False, f"too few rows (got {n_rows}, need >= {MIN_ROWS})"
    if n_cols < MIN_COLS:
        return False, f"too few columns (got {n_cols}, need >= {MIN_COLS})"
    filled = sum(1 for row in rows for cell in row if cell)
    total = n_rows * n_cols
    ratio = filled / total if total else 0.0
    if ratio < _FILL_RATIO:
        return False, (f"fill ratio {ratio:.2f} below threshold "
                        f"{_FILL_RATIO:.2f} ({filled}/{total} cells filled)")
    return True, None


def extract_tables(page, page_no: int) -> tuple[list[dict], list[str]]:
    found: list[dict] = []
    warnings: list[str] = []
    for strategy, settings, confidence in (("lattice", _LATTICE, 0.9),
                                           ("stream", _STREAM, 0.6)):
        try:
            raw = page.find_tables(table_settings=settings)
        except Exception as exc:
            detail = str(exc)
            if len(detail) > 200:
                detail = detail[:200] + "..."
            warnings.append(
                f"page {page_no}: {strategy} table detection raised "
                f"{type(exc).__name__}: {detail}")
            continue
        candidates = []
        for table in raw:
            rows = _clean(table.extract())
            rows = [r for r in rows if any(r)]  # Discard entirely-blank rows
            ok, reason = _usable(rows)
            if ok:
                candidates.append((table, rows))
            else:
                warnings.append(
                    f"page {page_no}: {strategy} candidate table rejected "
                    f"({reason})")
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
    return found, warnings
