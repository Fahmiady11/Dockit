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

# Continuation detection: a page's first table is treated as continuing the
# previous page's last table when both (a) its column count matches and (b)
# its bbox sits within this fraction of the page height from the top -- i.e.
# there is little or no content above it, consistent with a table that simply
# carries on from the prior page with no repeated header.
#
# Measured on a real two-page academic transcript (doc2, "Transkrip
# Akademik - 1674201165.pdf"): the genuine continuation's table bbox top was
# y=56.69 on a 941.10pt-tall page -- ratio 0.060, and literally nothing
# (empty crop) above it. The same document's page-1 table, which is NOT a
# continuation, starts at y=227.9 (ratio 0.242) below a multi-line header
# block. 0.15 sits with real margin between the two observed values: well
# above the genuine continuation's 0.060, well below the unrelated table's
# 0.242.
PAGE_TOP_RATIO = 0.15


def is_continuation(entry: dict, page_height: float, prev_cols: int) -> bool:
    """True when `entry` (a page's first detected table) looks like it
    continues the previous page's last table.

    Both signals are required -- column count alone is too easy to satisfy
    by coincidence:
      - same column count as the table it would continue
      - positioned near the top of its page (see PAGE_TOP_RATIO)

    If this later proves too eager (unrelated same-width tables near a page
    top get merged) or too shy (genuine continuations start a bit lower, or
    a header block sits between the notional top and the table), the fix is
    to add a third signal rather than re-tune this ratio -- e.g. comparing
    the continuation candidate's column *widths* against the table it would
    continue, not just its count.
    """
    if not page_height:
        return False
    cols = len(entry["header"])
    if cols != prev_cols:
        return False
    top = entry["bbox"][1]
    return (top / page_height) <= PAGE_TOP_RATIO


# Side-by-side ("sejajar") detection: two tables on the SAME page,
# positioned left/right of each other -- e.g. a KHS document's two
# half-width grade tables that a human reads as one wider table. This is a
# WITHIN-page relationship, unrelated to (and never confused with) the
# cross-page `continues` field above; it gets its own `adjacent` field on
# the table entry (the id of the table immediately to its LEFT, or None),
# so a chain of 2+ side-by-side tables can be walked left-to-right the same
# way a `continues` chain is walked.
#
# Both signals below are required. This heuristic is more dangerous than
# is_continuation or the duplicate-header check above: those only affect
# what a consumer should *trust*, while this one changes STRUCTURE --
# wrongly merging two unrelated tables would silently scramble real
# content into the wrong columns. Being conservative here matters more
# than catching every real case.
#
#   - substantial VERTICAL overlap: the two tables occupy (most of) the
#     same vertical band on the page, the way two side-by-side columns of
#     one logical layout would. Measured on a fixture built with two
#     tables sharing the same y0/y1 (tests/fixtures.py
#     make_side_by_side_tables_pdf): overlap ratio 1.0. An ordinary pair of
#     *stacked* tables on one page (ingest/tables.py's other normal case --
#     ​one table, then real vertical margin, then another) measures 0.0.
#     0.5 sits with wide margin between those two measured values, and
#     tolerates a shorter member (e.g. a group's tables ending up with a
#     different row count) as long as its own vertical span sits mostly
#     inside the taller member's -- the ratio is overlap divided by the
#     SHORTER table's own height, not the union, precisely so a shorter
#     side-by-side partner isn't penalized for being shorter.
#   - a real, non-trivial HORIZONTAL gutter between them, with no
#     horizontal overlap: reuses the scale of ingest/textlayer.py's
#     GUTTER_MIN_WIDTH (18pt) -- that constant already draws the line
#     between "a real empty column" and ordinary text-kerning-level noise
#     for gutters in prose; the same scale applies here. The fixture built
#     for this heuristic measures a 100pt real-world gutter between two
#     genuinely side-by-side tables, comfortably clearing this.
VERTICAL_OVERLAP_RATIO = 0.5
ADJACENT_GUTTER_MIN_WIDTH = 18.0


def _vertical_overlap_ratio(a_bbox, b_bbox) -> float:
    top = max(a_bbox[1], b_bbox[1])
    bottom = min(a_bbox[3], b_bbox[3])
    overlap = max(0.0, bottom - top)
    shortest = min(a_bbox[3] - a_bbox[1], b_bbox[3] - b_bbox[1])
    if shortest <= 0:
        return 0.0
    return overlap / shortest


def is_adjacent(left_bbox, right_bbox) -> bool:
    """True when `right_bbox` sits immediately to the right of `left_bbox`
    on the same page: substantial vertical overlap (see
    VERTICAL_OVERLAP_RATIO), no horizontal overlap, and a real gutter
    between them (see ADJACENT_GUTTER_MIN_WIDTH). `left_bbox`/`right_bbox`
    are the usual pdfplumber (x0, top, x1, bottom) 4-tuples; the caller is
    responsible for having already sorted candidates left-to-right by x0.
    """
    gutter = right_bbox[0] - left_bbox[2]
    if gutter < ADJACENT_GUTTER_MIN_WIDTH:
        return False
    return _vertical_overlap_ratio(left_bbox, right_bbox) >= VERTICAL_OVERLAP_RATIO


def detect_adjacent(page_tables: list[dict], page_no: int) -> list[str]:
    """Set `adjacent` on entries in `page_tables` (mutated in place) that
    sit side-by-side with an earlier (by x0) entry on the same page, and
    return warnings naming every pair found -- this changes STRUCTURE (see
    module comment above), so it stays disclosed rather than a silent
    change, mirroring this project's warning philosophy for every other
    geometry-based judgment call.

    Only consecutive neighbours (sorted left-to-right by bbox x0) are ever
    linked, so an unrelated third table -- e.g. one stacked below a genuine
    side-by-side pair -- cannot chain onto it by accident.
    """
    warnings: list[str] = []
    if len(page_tables) < 2:
        return warnings
    ordered = sorted(page_tables, key=lambda entry: entry["bbox"][0])
    for left, right in zip(ordered, ordered[1:]):
        if not is_adjacent(left["bbox"], right["bbox"]):
            continue
        right["adjacent"] = left["id"]
        warnings.append(
            f"page {page_no}: table {right['id']} sits side-by-side with "
            f"table {left['id']} -- they will be merged into one wider "
            f"table when converting to docx; verify the columns line up "
            f"as expected")
    return warnings


def _clean(rows) -> list[list[str]]:
    return [[(cell or "").replace("\n", " ").strip() for cell in row]
            for row in rows]


def _duplicate_header_values(header) -> list[str]:
    """Return the distinct non-empty values that appear more than once in
    `header`, in first-seen order. Empty-string cells are common in real
    headers (merged sub-header columns) and must never count as
    duplicates -- only a repeated *non-empty* name is a real signal that
    the table is, e.g., two side-by-side tables merged into one."""
    seen: set[str] = set()
    dupes: list[str] = []
    for value in header:
        if not value:
            continue
        if value in seen and value not in dupes:
            dupes.append(value)
        seen.add(value)
    return dupes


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
            cleaned = _clean(table.extract())
            keep_mask = [any(row) for row in cleaned]  # Discard entirely-blank rows
            rows = [row for row, keep in zip(cleaned, keep_mask) if keep]
            cell_bbox = None
            table_rows = getattr(table, "rows", None)
            if strategy == "lattice" and table_rows is not None:
                # table.rows[i].cells[j] is a (x0, top, x1, bottom) 4-tuple or
                # None, in the same row/column order as table.extract() --
                # this is the alignment hazard: the blank-row filter above
                # shifts row indices in `rows`, so the identical keep_mask
                # (by index, derived from the SAME `cleaned` rows) must be
                # applied here too, or text and bbox silently misalign (text
                # for row N ends up paired with the bbox of a different
                # physical row).
                # Only captured for lattice: stream-strategy tables are
                # already project-wide distrusted structurally (see module
                # docstring), so their cell bboxes are never populated.
                # `getattr(..., None)` also tolerates test doubles (e.g.
                # _FakeTable in test_ingest_tables.py) that stand in for
                # pdfplumber's real Table but don't model `.rows` -- those
                # simply get no cell_bbox, same as an older docpack shape.
                bbox_rows = [[list(cell) if cell is not None else None
                             for cell in row.cells] for row in table_rows]
                cell_bbox = [br for br, keep in zip(bbox_rows, keep_mask) if keep]
            ok, reason = _usable(rows)
            if ok:
                candidates.append((table, rows, cell_bbox))
            elif reason is not None and reason.startswith("fill ratio"):
                # Only the fill-ratio rejection is worth a warning: that
                # candidate had a plausible table shape (>= MIN_ROWS rows,
                # >= MIN_COLS cols) and only failed on sparseness, which is
                # genuinely worth telling the agent to go check. Too-few-rows
                # and too-few-columns rejections never had a plausible table
                # shape to begin with -- on ordinary prose, pdfplumber's
                # stream heuristic false-triggers on this constantly (e.g.
                # aligned text lines mistaken for a 1-column "table"), and
                # warning about every one of those is noise, not signal.
                warnings.append(
                    f"page {page_no}: {strategy} candidate table rejected "
                    f"({reason})")
        if candidates:
            for index, (table, rows, cell_bbox) in enumerate(candidates, start=1):
                table_id = f"p{page_no:04d}_t{index:02d}"
                header = rows[0]
                entry = {
                    "id": table_id,
                    "page": page_no,
                    "rows": rows,
                    "header": header,
                    "strategy": strategy,
                    "confidence": confidence,
                    "bbox": [round(v, 2) for v in table.bbox],
                }
                if cell_bbox is not None:
                    entry["cell_bbox"] = [
                        [[round(float(v), 2) for v in cell] if cell is not None
                         else None for cell in row]
                        for row in cell_bbox]
                dupes = _duplicate_header_values(header)
                if dupes:
                    entry["suspect"] = "duplicate_header"
                    warnings.append(
                        f"page {page_no}: table {table_id} header contains "
                        f"duplicate column name(s) ({', '.join(dupes)}) -- "
                        "this table may be two side-by-side tables merged "
                        "into one; read the page directly rather than "
                        "trusting its row/column structure")
                found.append(entry)
            break  # lattice results win outright; never mix strategies
    return found, warnings
