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


# A pathological page (a map, a chart, a traced signature) can carry tens of
# thousands of segments whose merge is real work for no benefit. Over the
# cap, capture is skipped and the page is reported rather than the ingest
# failing -- the established ingest convention for document-shaped
# surprises is to warn, not to raise.
MAX_SEGMENTS = 20000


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


def extract_graphics(page, page_no: int) -> tuple[dict, list[str]]:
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
    """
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

    segments = [_segment(item) for item in raw_lines + raw_curves]
    boxes = []
    for item in raw_rects:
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
    boxes.sort(key=lambda b: (b["bbox"][1], b["bbox"][0]))
    return {"rules": merge_collinear(segments), "boxes": boxes}, []
