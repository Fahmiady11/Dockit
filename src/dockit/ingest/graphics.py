"""A page's stroked paths, reduced to the rules and boxes a converter needs.

`pdfplumber` reports every stroke operator separately: a real document's
table lattice arrives as thousands of two-point segments, not as the
dozens of rules a reader sees. `merge_collinear` puts them back together.

That merge is the highest-risk logic in the geometry-capture work (see the
docx-layout design, section 6), so it is a pure function -- plain dicts in,
plain dicts out, no pdfplumber, no I/O -- and carries the isolated-unit-test
discipline `docx_exact.build_grid` and `textlayer._gap_threshold` already
established, for the same reason: it is novel, it is geometric, and a silent
error in it would be expensive and invisible.
"""

from . import fonts

# A path this thin in one axis is a rule; anything thicker is a box. A real
# document's "thick" rule under a masthead measured 1.42pt, and a table's
# hairlines 0.0-0.57pt, so 3.0 sits clear of both without swallowing the
# short side of a genuinely box-shaped rect.
THICK_MAX = 3.0

# Two parallel strokes whose axis coordinates differ by less than this are
# the same rule drawn twice (or drawn with sub-point jitter), not two rules.
AXIS_TOL = 1.0

# Two collinear strokes whose extents come this close are one rule with a
# gap in it, not two rules. Kept larger than AXIS_TOL because a lattice's
# segments frequently stop a point short of each other at a cell corner.
JOIN_TOL = 2.0


def orientation(bbox: list[float], thick_max: float = THICK_MAX) -> str | None:
    """"h", "v", or None for a path that is neither.

    Judged by aspect, not by exact equality: a rule drawn as a filled rect
    has real thickness (1.42pt on the sample document) and would fail an
    `x0 == x1` test, while a zero-width stroked line has none. Both must
    read as rules. A path that is thin in neither axis is a box, and one
    thin in both is a degenerate point; both return None.
    """
    x0, top, x1, bottom = bbox
    width, height = x1 - x0, bottom - top
    if height <= thick_max and width > height:
        return "h"
    if width <= thick_max and height > width:
        return "v"
    return None


def merge_collinear(segments: list[dict], axis_tol: float = AXIS_TOL,
                    join_tol: float = JOIN_TOL) -> list[dict]:
    """Stroke segments -> the rules they actually draw.

    Each input segment is ``{"bbox": [x0, top, x1, bottom], "width": w}``
    where `width` is STROKE THICKNESS, not extent -- pdfplumber calls that
    `linewidth` and uses `width` for the horizontal extent, so the caller
    converts before reaching here and this function never sees a raw
    pdfplumber dict.

    Segments are bucketed by direction, then grouped into lanes sharing an
    axis coordinate, then merged along that axis wherever their extents
    touch. A merged rule reports the thickest stroke in the run: a table
    border drawn once hairline and once heavy is heavy.
    """
    buckets: dict[str, list[dict]] = {"h": [], "v": []}
    for segment in segments:
        direction = orientation(segment["bbox"], THICK_MAX)
        if direction is not None:
            buckets[direction].append(segment)

    rules: list[dict] = []
    for direction, items in buckets.items():
        rules.extend(_merge_axis(items, direction, axis_tol, join_tol))
    rules.sort(key=lambda r: (r["dir"], r["bbox"][1], r["bbox"][0]))
    return rules


def _axis_of(segment: dict, direction: str) -> float:
    x0, top, x1, bottom = segment["bbox"]
    return (top + bottom) / 2.0 if direction == "h" else (x0 + x1) / 2.0


def _span_of(segment: dict, direction: str) -> tuple[float, float]:
    x0, top, x1, bottom = segment["bbox"]
    return (x0, x1) if direction == "h" else (top, bottom)


def _merge_axis(segments: list[dict], direction: str, axis_tol: float,
                join_tol: float) -> list[dict]:
    if not segments:
        return []
    out: list[dict] = []
    ordered = sorted(segments, key=lambda s: _axis_of(s, direction))
    lane = [ordered[0]]
    # Membership is judged against the lane's FIRST member, never its last.
    # Chaining off the last lets a ladder of segments each just inside the
    # tolerance drift into a single lane spanning the whole page, which
    # would merge genuinely distinct rules. Comparing to the first bounds
    # every lane's width at axis_tol.
    lane_axis = _axis_of(ordered[0], direction)
    for segment in ordered[1:]:
        if _axis_of(segment, direction) - lane_axis <= axis_tol:
            lane.append(segment)
        else:
            out.extend(_merge_lane(lane, direction, join_tol))
            lane = [segment]
            lane_axis = _axis_of(segment, direction)
    out.extend(_merge_lane(lane, direction, join_tol))
    return out


def _merge_lane(lane: list[dict], direction: str,
                join_tol: float) -> list[dict]:
    out: list[dict] = []
    run: list[dict] | None = None
    run_end = 0.0
    for segment in sorted(lane, key=lambda s: _span_of(s, direction)):
        start, end = _span_of(segment, direction)
        if run is None:
            run, run_end = [segment], end
        elif start <= run_end + join_tol:
            run.append(segment)
            run_end = max(run_end, end)
        else:
            out.append(_finish(run, direction))
            run, run_end = [segment], end
    if run is not None:
        out.append(_finish(run, direction))
    return out


def _finish(run: list[dict], direction: str) -> dict:
    boxes = [s["bbox"] for s in run]
    return {"bbox": [round(min(b[0] for b in boxes), 2),
                     round(min(b[1] for b in boxes), 2),
                     round(max(b[2] for b in boxes), 2),
                     round(max(b[3] for b in boxes), 2)],
            "width": round(max(float(s.get("width") or 0.0) for s in run), 2),
            "dir": direction}


# How close the four sides of a rule-drawn rectangle must come to closing it
# before `rules_to_boxes` calls it a box. `tes6` page 2's photo frame closes
# EXACTLY -- its two h-rules span 255.12..306.14 and its two v-rules stand at
# those same two x, spanning 243.78..311.81 against h-rules at exactly those
# two y -- so the tolerance exists only to absorb sub-point stroke jitter, not
# to reach for a corner that misses. Kept tight on purpose: the shape this
# must never promote is a table's outer boundary, whose corners close exactly
# too (`tes6`'s own IPK table closes to 0.00), and what tells the two apart is
# the interior test below, not the tolerance.
RULE_BOX_TOL = 0.5


def rules_to_boxes(rules: list[dict], tol: float = RULE_BOX_TOL,
                   thick_max: float = THICK_MAX) -> tuple[list[dict], list[dict]]:
    """``(promoted_boxes, remaining_rules)``.

    A box is not always a rect primitive. `tes6` page 2 draws its empty
    photo placeholder as FOUR separate strokes -- h [255.12, 243.78 ->
    306.14], h at y 311.81, v [255.12, 243.78 -> 311.81], v at x 306.14
    -- which `extract_graphics` reported as four entries in `rules` and
    nothing at all in `boxes`. Every consumer that draws a box looks at
    `boxes` (`kv_box_for`, `classify_decorations`, `_box_beside_section`),
    so the frame was invisible to all of them and came out of the
    converter as "4 rule(s) ... matched no block and were not drawn".

    Promotion requires a CLOSED rectangle: exactly two h-rules and two
    v-rules whose ends meet within `tol` on all four corners, each side
    at least `thick_max` long so a pair of rules a point apart is never
    read as a box.

    And it requires the rectangle to be EMPTY of other rules. That is
    the whole defence against the shape this would otherwise wreck: a
    table's outer boundary is also four rules closing a rectangle, and
    promoting it would take the table's own top, bottom, left and right
    borders out of `rules` where `match_borders` looks for them. A
    table has ruling INSIDE it -- `tes6`'s IPK table has four interior
    h-rules -- and any rule crossing the candidate's interior disqualifies
    it. A genuinely empty one-cell table ruled on all four sides is
    promoted, and loses nothing by it: `_emit_table` matches cell borders
    against ``rules + box_edges(boxes)``, so the same four edges are
    still there to be matched.

    The four rules are returned OUT of `remaining_rules`: they are the
    box now, and leaving them behind would draw the frame twice and
    report it twice.
    """
    hs = [(i, r) for i, r in enumerate(rules) if r["dir"] == "h"]
    vs = [(i, r) for i, r in enumerate(rules) if r["dir"] == "v"]
    promoted: list[dict] = []
    used: set[int] = set()
    for a, (top_i, top_r) in enumerate(hs):
        for bottom_i, bottom_r in hs[a + 1:]:
            if top_i in used or bottom_i in used:
                continue
            y0 = (top_r["bbox"][1] + top_r["bbox"][3]) / 2.0
            y1 = (bottom_r["bbox"][1] + bottom_r["bbox"][3]) / 2.0
            if y1 - y0 < thick_max:
                continue
            for c, (left_i, left_r) in enumerate(vs):
                for right_i, right_r in vs[c + 1:]:
                    if used & {top_i, bottom_i, left_i, right_i}:
                        continue
                    x0 = (left_r["bbox"][0] + left_r["bbox"][2]) / 2.0
                    x1 = (right_r["bbox"][0] + right_r["bbox"][2]) / 2.0
                    if x1 - x0 < thick_max:
                        continue
                    sides = (top_r, bottom_r, left_r, right_r)
                    if any(abs(h["bbox"][0] - x0) > tol
                           or abs(h["bbox"][2] - x1) > tol
                           for h in (top_r, bottom_r)):
                        continue
                    if any(abs(v["bbox"][1] - y0) > tol
                           or abs(v["bbox"][3] - y1) > tol
                           for v in (left_r, right_r)):
                        continue
                    taken = {top_i, bottom_i, left_i, right_i}
                    if any(_intrudes(rule, x0, y0, x1, y1, tol)
                           for i, rule in enumerate(rules) if i not in taken):
                        continue
                    used |= taken
                    promoted.append({
                        "bbox": [round(x0, 2), round(y0, 2),
                                 round(x1, 2), round(y1, 2)],
                        "width": round(max(float(s.get("width") or 0.0)
                                           for s in sides), 2),
                        "stroke": True,
                        "fill": None,
                    })
    return (promoted,
            [r for i, r in enumerate(rules) if i not in used])


def _intrudes(rule: dict, x0: float, y0: float, x1: float, y1: float,
              tol: float) -> bool:
    """`rule` reaches INSIDE the rectangle, rather than lying outside it
    or running along one of its edges."""
    rx0, rtop, rx1, rbottom = rule["bbox"]
    return (rx1 > x0 + tol and rx0 < x1 - tol
            and rbottom > y0 + tol and rtop < y1 - tol)


# A pathological page (a map, a chart, a traced signature) can carry tens of
# thousands of segments whose merge is real work for no benefit. Over the
# cap, capture is skipped and the page is reported rather than the ingest
# failing -- the established ingest convention for document-shaped
# surprises is to warn, not to raise.
MAX_SEGMENTS = 20000


def closed_box(item: dict, tol: float = RULE_BOX_TOL,
               thick_max: float = THICK_MAX) -> list[float] | None:
    """F5g TP-10: the TOP-DOWN bbox of a curve that is really a closed,
    axis-aligned rectangle, or None.

    pdfminer reports `re` and a clean `m l l l h` as a rect, but a path that
    repeats a point -- `holdout05`'s photo frame is `m l l l l l h` (its last
    corner drawn twice) -- arrives as a CURVE, which this module judged by its
    bbox alone: thin in neither axis, so dropped, and the frame was missing
    from every converter. Promoted here only when the path is one subpath of
    straight segments (`m`, `l`, `h`; any bezier is a real curve), its points
    with consecutive repeats dropped and the closing point folded onto the
    first are exactly four corners, every side runs along x or y (within
    `tol`), and both sides are longer than `thick_max` (a thinner one is a rule
    and keeps today's path as a segment). A diagonal, a polygon of more
    corners, an open path or a test double without `path`/`pts` is None. Closed
    means a `h`, a last point back on the first, or a fill-only path (a fill
    closes its subpath itself); a stroked `m l l l` is a bracket, not a box.
    """
    path, pts = item.get("path"), item.get("pts")
    if not path or not pts or any(segment[0] not in ("m", "l", "h") for segment in path):
        return None
    first, last = pts[0], pts[-1]
    closed = (any(segment[0] == "h" for segment in path)
              or (abs(float(first[0]) - float(last[0])) <= tol and abs(float(first[1]) - float(last[1])) <= tol)
              or (bool(item.get("fill")) and not item.get("stroke")))
    if not closed:
        return None
    if sum(1 for segment in path if segment[0] == "m") != 1:
        return None
    corners: list[tuple[float, float]] = []
    for x, y in pts:
        point = (float(x), float(y))
        if corners and abs(point[0] - corners[-1][0]) <= tol and abs(point[1] - corners[-1][1]) <= tol:
            continue
        corners.append(point)
    if (len(corners) > 1 and abs(corners[0][0] - corners[-1][0]) <= tol
            and abs(corners[0][1] - corners[-1][1]) <= tol):
        corners.pop()
    # a point in the middle of a side is not a corner (holdout05's path starts
    # half way along its bottom edge)
    changed = True
    while changed and len(corners) > 4:
        changed = False
        for i, point in enumerate(corners):
            before, after = corners[i - 1], corners[(i + 1) % len(corners)]
            if ((abs(before[0] - point[0]) <= tol and abs(after[0] - point[0]) <= tol)
                    or (abs(before[1] - point[1]) <= tol and abs(after[1] - point[1]) <= tol)):
                del corners[i]
                changed = True
                break
    if len(corners) != 4:
        return None
    for a, b in zip(corners, corners[1:] + corners[:1]):
        if abs(a[0] - b[0]) > tol and abs(a[1] - b[1]) > tol:
            return None
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    if max(xs) - min(xs) <= thick_max or max(ys) - min(ys) <= thick_max:
        return None
    # the four corners are the four distinct corners of their bbox (a degenerate
    # "L" that doubles back on itself is not a rectangle)
    for bx in (min(xs), max(xs)):
        for by in (min(ys), max(ys)):
            if sum(1 for x, y in corners if abs(x - bx) <= tol and abs(y - by) <= tol) != 1:
                return None
    return [min(xs), min(ys), max(xs), max(ys)]


def _bbox(item: dict) -> list[float]:
    """A pdfplumber path object's TOP-DOWN bbox.

    `top`/`bottom` deliberately, never `y0`/`y1`: pdfplumber carries both
    coordinate spaces on the same object and every other consumer in this
    codebase assumes top-down, so reading the bottom-up pair here would
    flip every rule on the page with nothing to catch it.
    """
    return [float(item["x0"]), float(item["top"]),
            float(item["x1"]), float(item["bottom"])]


def _segment(item: dict) -> dict:
    return {"bbox": _bbox(item),
            "width": float(item.get("linewidth") or 0.0)}


def pattern_fill_name(item: dict) -> str | None:
    """The /Pattern resource key a filled path names, or None.

    A path painted with `/Pattern cs /P1 scn ... f` has no colour: its
    fill is a *pattern*, and pdfplumber says so by putting the bare
    resource NAME in `non_stroking_color` -- the string `'P1'` where
    every flat fill is a tuple of numbers (1 gray, 3 RGB, 4 CMYK). That
    string is the only signal in pdfplumber's object model that a shape
    is pattern-filled, and it is why `fonts.color_to_hex` returns None
    for it: there is no colour to report.

    Returned with the leading slash pikepdf keys resources by, so the
    caller can look it up in `/Resources/Pattern` directly. None for
    anything that is not a pattern name, which is every ordinary rect --
    this must never mistake a flat colour for a pattern.
    """
    if not item.get("fill"):
        return None
    raw = item.get("non_stroking_color")
    # A one-element sequence holding the name is the other shape
    # pdfplumber has been seen to use; a longer one is a real colour.
    if isinstance(raw, (list, tuple)) and len(raw) == 1:
        raw = raw[0]
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("ascii")
        except UnicodeDecodeError:
            return None
    if not isinstance(raw, str):
        return None
    name = raw.strip().lstrip("/")
    return "/" + name if name else None


def extract_graphics(page, page_no: int,
                     pattern_images: object = ()) -> tuple[dict, list[str]]:
    """One page's rules and boxes, plus any warnings.

    `page.curves` is read alongside `page.lines` because a straight rule is
    not always emitted as a line operator: the reference document's masthead
    is a DOUBLE rule whose upper half is a flat bezier (a curve object at
    y=175.75) and whose lower half is a thin filled rect 2.84pt below it.
    Reading only lines and rects captured the lower half and silently lost
    the upper one. A curve needs no special case -- `orientation` judges it
    by aspect exactly like everything else, and a genuinely curved path is
    thin in neither axis and so is dropped.

    `getattr` guards each collection because the test doubles that stand in
    for a real pdfplumber Page elsewhere in this codebase do not model
    them -- the same tolerance `tables.extract_tables` applies to
    `page.chars` and `table.rows`.

    `pattern_images` is the set of /Pattern resource keys that
    `images.extract_images` has already turned into page IMAGES for this
    page (a tiling pattern whose own resources paint a raster logo --
    see `images._tiling_pattern_image`). A rect naming one of them is
    that image now, so it is dropped here rather than kept as the inert
    colourless box it would otherwise become: keeping both would offer
    every consumer that reads `boxes` -- `kv_box_for`,
    `classify_decorations`, `_box_beside_section` -- a phantom frame
    sitting exactly on top of a picture. Every OTHER pattern-filled rect
    (a shading pattern, a tiling pattern with no single image in it, one
    whose image would not decode) is absent from this set and keeps
    today's behaviour untouched: a box with `fill: None`.
    """
    consumed = frozenset(pattern_images or ())
    raw_lines = list(getattr(page, "lines", None) or [])
    raw_curves = list(getattr(page, "curves", None) or [])
    raw_rects = list(getattr(page, "rects", None) or [])
    total = len(raw_lines) + len(raw_curves) + len(raw_rects)
    if total > MAX_SEGMENTS:
        return ({"rules": [], "boxes": []},
                [f"page {page_no}: {total} vector segments exceeds the "
                 f"{MAX_SEGMENTS} cap; graphics capture skipped, so table "
                 f"borders will be absent from layout-aware conversions of "
                 f"this page"])

    segments = [_segment(item) for item in raw_lines]
    boxes = []
    for item in raw_curves:
        # F5g TP-10: a closed axis-aligned path pdfminer reports as a curve is a box
        if consumed and pattern_fill_name(item) in consumed:
            continue
        corners = closed_box(item)
        if corners is None:
            segments.append(_segment(item))
            continue
        boxes.append({
            "bbox": [round(v, 2) for v in corners],
            "width": round(float(item.get("linewidth") or 0.0), 2),
            "stroke": bool(item.get("stroke")),
            "fill": (fonts.color_to_hex(item.get("non_stroking_color"))
                     if item.get("fill") else None),
        })
    for item in raw_rects:
        if consumed and pattern_fill_name(item) in consumed:
            continue
        bbox = _bbox(item)
        if orientation(bbox, THICK_MAX) is not None:
            # A rule drawn as a thin filled rect rather than a stroke. Real
            # documents do this for the heavy line under a masthead.
            segments.append(_segment(item))
            continue
        boxes.append({
            "bbox": [round(v, 2) for v in bbox],
            "width": round(float(item.get("linewidth") or 0.0), 2),
            "stroke": bool(item.get("stroke")),
            "fill": (fonts.color_to_hex(item.get("non_stroking_color"))
                     if item.get("fill") else None),
        })
    # A box drawn as four strokes is a box, not four stray rules -- see
    # `rules_to_boxes`. Promoted after the merge, so a side assembled from
    # several segments is one rule by the time its corners are tested.
    promoted, rules = rules_to_boxes(merge_collinear(segments))
    boxes.extend(promoted)
    boxes.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
    return {"rules": rules, "boxes": boxes}, []
