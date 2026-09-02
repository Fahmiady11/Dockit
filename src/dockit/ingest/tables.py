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


def match_continuations(page_tables: list[dict], page_height: float,
                        prev_tables: list[dict]) -> list[tuple[dict, dict]]:
    """Pair this page's tables with the previous page's table each one
    continues. Returns a list of (entry, prev_entry) pairs; `prev_entry`
    items are the caller's own lightweight records and must carry `bbox`,
    `cols` and `id`.

    Two distinct cases, deliberately kept apart:

    - The previous page had ONE table (the overwhelmingly common shape, and
      the one every existing continuation test covers). Behaviour is
      unchanged from the original single-`prev_table` logic: only this
      page's FIRST detected table is even considered, against that one
      table.

    - The previous page had SEVERAL tables, i.e. it was a side-by-side
      ("sejajar") page. Attaching this page's continuation to whichever of
      them happened to be detected last is simply wrong -- on the real
      two-member layout the left member is the one that carries on, and
      pairing by detection order silently welds the left column's rows onto
      the right column's. Members are matched by horizontal position
      instead: each of this page's tables takes the previous page's
      still-unclaimed table whose x0 is nearest its own. A side-by-side
      group keeps its left/right identity across the page break, which is
      exactly the property the pairing needs, and each previous table can
      be claimed only once so two continuations can never collapse onto
      one parent.

    Header text cannot help disambiguate here and is deliberately not
    consulted: a genuine continuation has no repeated header row, so its
    `header` field holds a DATA row until this function's caller overwrites
    it with the parent's -- comparing it against the parent's header would
    reject every real continuation.
    """
    if not page_tables or not prev_tables:
        return []
    if len(prev_tables) == 1:
        prev = prev_tables[0]
        first = page_tables[0]
        if is_continuation(first, page_height, prev["cols"]):
            return [(first, prev)]
        return []

    available = list(prev_tables)
    pairs: list[tuple[dict, dict]] = []
    for entry in sorted(page_tables, key=lambda e: e["bbox"][0]):
        if not available:
            break
        best = min(available,
                   key=lambda prev: abs(prev["bbox"][0] - entry["bbox"][0]))
        if not is_continuation(entry, page_height, best["cols"]):
            continue
        available.remove(best)
        pairs.append((entry, best))
    return pairs


# Side-by-side ("sejajar") detection: two tables on the SAME page,
# positioned left/right of each other -- e.g. a KHS document's two
# half-width grade tables that a human reads as one wider table. This is a
# WITHIN-page relationship, unrelated to (and never confused with) the
# cross-page `continues` field above; it gets its own `adjacent` field on
# the table entry (the id of the table immediately to its LEFT, or None),
# so a chain of 2+ side-by-side tables can be walked left-to-right the same
# way a `continues` chain is walked.
#
# All THREE signals below are required, following is_continuation's
# convention: no single one of them is sufficient, and the docstring names
# which and why. This heuristic is more dangerous than is_continuation or
# the duplicate-header check above: those only affect what a consumer
# should *trust*, while this one changes STRUCTURE -- wrongly merging two
# unrelated tables silently scrambles real content into the wrong columns,
# and the result looks plausible rather than broken. Being conservative
# here matters more than catching every real case.
#
# Measurements below come from the real "sejajar" document in this
# project's sample set, example_dokumen/79d7470c-7a04-456b-8cc7-
# b8a903840ba8.pdf -- a one-page A4 (595.30 x 841.89pt) academic record
# whose course list is laid out as two genuinely side-by-side tables:
#
#   t01  bbox [38.30, 287.75, 282.20, 645.85]  w 243.90  h 358.10  33 rows
#   t02  bbox [296.70, 287.75, 555.20, 634.95]  w 258.50  h 347.20  32 rows
#
# both headed ['No.', 'Mata Kuliah', 'sks', 'Nilai'], t01 numbering its
# rows 1..32 and t02 continuing 33..63. This is the unambiguous target
# case, and every threshold has to fire on it.
#
#   - substantial VERTICAL overlap, measured against the TALLER table:
#     the two tables occupy (most of) the same vertical band, the way two
#     side-by-side columns of one logical layout do. Dividing by the taller
#     table's height is the load-bearing detail. Dividing by the SHORTER
#     one (as this originally did) scores 1.0 for ANY short table that
#     merely sits inside a tall table's vertical band -- e.g. a small
#     2-column "Total SKS / IPK" summary box beside a long grade list,
#     which is a perfectly ordinary layout in exactly these transcript and
#     KHS documents. That merged the summary's two values onto the first
#     course row and blank-padded the rest: plausible-looking garbage.
#     Measured values, all as overlap / taller height:
#       real document above ...................................... 0.970
#       fixture, both members sharing one y-band ................. 1.000
#       fixture, legitimate member with half the rows ............ 0.500
#       short summary box (h 40) beside a tall list (h 358) ...... 0.112
#       two ordinary *stacked* tables on one page ................ 0.000
#     0.4 sits below the legitimate short-member case and well above the
#     summary-box false positive.
#
#   - a real, non-trivial HORIZONTAL gutter between them, with no
#     horizontal overlap, expressed as a fraction of the PAGE WIDTH rather
#     than as raw points. The original 18pt constant was borrowed from
#     textlayer.GUTTER_MIN_WIDTH, which separates a real empty column from
#     kerning noise *in prose*, where inter-column whitespace is wide;
#     table borders sit far closer together, and 18pt rejected the real
#     document above outright. Measured gutters:
#       real document above ................. 14.50pt = 0.0244 of 595.30
#       fixture pair ........................ 100.0pt = 0.1680 of 595.28
#       near-touching tables, 5pt apart ...... 5.00pt = 0.0084 of 595.28
#       touching or horizontally overlapping .. <= 0pt = <= 0
#     0.015 (8.93pt on this A4 page) clears the real document's gutter by
#     1.6x while still rejecting the 5pt near-touch, and scales with the
#     page instead of assuming A4. A page-relative ratio is used because a
#     gutter is a typographic gap that scales with the paper, not a fixed
#     number of points.
#
#   - the two tables have the SAME COLUMN COUNT. Free, and very strong on
#     the target case: the real document's two members carry byte-identical
#     headers, and any genuine "one logical table split into two columns"
#     layout necessarily repeats its column structure. It is the signal
#     that separates a legitimately shorter side-by-side member (same
#     columns, 0.500 overlap) from the summary-box false positive
#     (different columns) when geometry alone cannot. It does cost the
#     detection of side-by-side members with genuinely different column
#     counts; that trade is deliberate, and `--to docx` still merges such a
#     group coherently if a manifest declares one by hand.
VERTICAL_OVERLAP_RATIO = 0.4
ADJACENT_GUTTER_MIN_RATIO = 0.015


def _vertical_overlap_ratio(a_bbox, b_bbox) -> float:
    """Shared vertical extent as a fraction of the TALLER box's own height.

    Dividing by the taller box (not the shorter, not the union) is what
    makes "a short thing parked inside a tall thing's band" score low --
    see the module comment above for why that mattered.
    """
    top = max(a_bbox[1], b_bbox[1])
    bottom = min(a_bbox[3], b_bbox[3])
    overlap = max(0.0, bottom - top)
    tallest = max(a_bbox[3] - a_bbox[1], b_bbox[3] - b_bbox[1])
    if tallest <= 0:
        return 0.0
    return overlap / tallest


def is_adjacent(left: dict, right: dict, page_width: float) -> bool:
    """True when table entry `right` sits immediately to the right of table
    entry `left` on the same page, as one logical table split into two
    columns rather than two unrelated tables.

    All three signals are required, and no two of them are enough -- see
    the module comment above for the measured numbers behind each:
      - vertical overlap >= VERTICAL_OVERLAP_RATIO of the TALLER table's
        height (not the shorter table's: that scored 1.0 for any short box
        parked inside a tall table's band)
      - a real horizontal gutter, >= ADJACENT_GUTTER_MIN_RATIO of the page
        width, with no horizontal overlap
      - identical column counts

    Geometry alone is not enough because the dangerous false positive (a
    small summary box beside a long list) is geometrically indistinguishable
    from a legitimately shorter side-by-side member; the column count is
    what tells them apart. Equally, the column count alone is trivially
    satisfied by coincidence. Entries need `bbox` (the usual pdfplumber
    (x0, top, x1, bottom) 4-tuple) and `header`.
    """
    if not page_width:
        return False
    left_bbox, right_bbox = left["bbox"], right["bbox"]
    gutter = right_bbox[0] - left_bbox[2]
    if gutter <= 0 or (gutter / page_width) < ADJACENT_GUTTER_MIN_RATIO:
        return False
    if len(left["header"]) != len(right["header"]):
        return False
    return _vertical_overlap_ratio(left_bbox, right_bbox) >= VERTICAL_OVERLAP_RATIO


def detect_adjacent(page_tables: list[dict], page_no: int,
                    page_width: float) -> list[str]:
    """Set `adjacent` on entries in `page_tables` (mutated in place) that
    sit side-by-side with an earlier (by x0) entry on the same page, and
    return warnings naming every pair found -- this changes STRUCTURE (see
    module comment above), so it stays disclosed rather than a silent
    change, mirroring this project's warning philosophy for every other
    geometry-based judgment call.

    Pairing walks left-to-right by bbox x0 and links each table to the
    NEAREST table on its right that satisfies is_adjacent, skipping ones
    that do not. Strictly-consecutive pairing (the original rule) looked
    safer but silently missed genuine pairs whenever a third, unrelated
    table's x0 happened to sort between them -- e.g. a left member at
    x0=40, an unrelated box lower down the page at x0=150, and the right
    member at x0=340: both consecutive pairs fail and the real pair is
    never found. Safety comes from is_adjacent's three signals, not from
    the pairing order.

    Each table is claimed at most once as a left neighbour and at most once
    as a right neighbour, and links only ever point leftward in x0 order,
    so the resulting `adjacent` graph is always a set of acyclic
    left-to-right chains with no duplicate targets.
    """
    warnings: list[str] = []
    if len(page_tables) < 2:
        return warnings
    ordered = sorted(page_tables, key=lambda entry: entry["bbox"][0])
    claimed: set[str] = set()
    for index, left in enumerate(ordered):
        for right in ordered[index + 1:]:
            if right["id"] in claimed:
                continue
            if not is_adjacent(left, right, page_width):
                continue
            right["adjacent"] = left["id"]
            claimed.add(right["id"])
            warnings.append(
                f"page {page_no}: table {right['id']} sits side-by-side with "
                f"table {left['id']} -- they will be merged into one wider "
                f"table when converting to docx; verify the columns line up "
                f"as expected")
            break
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
