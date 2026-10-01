"""F5g W3 (H14): a numbered legend set as justified paragraphs with a
hanging indent -> one `teks_multi` (`align: "J"`, `inden_gantung`).

Line by line, such a legend came out as one `teks` per source line: the
justified lines lost their stretch and an item's continuation lines were
loose lines, re-measured each on its own. Here a run of source lines is one
paragraph group only when the engine will wrap it back into the very same
lines -- otherwise the lines stay `teks`, exactly as before:

* every line is one chunk of one face (family, style, size) and colour;
* an item opens with a list mark (`1.`, `2)`, `a.`, `-`, `•`) at the group's
  left edge X; its other lines start at X + d, the same d for the whole
  group, HANG_MM[0] <= d <= HANG_MM[1];
* the lines stand on one pitch (baseline to baseline, within PITCH_TOL_PT);
* at least one line ends an item's non-last line: those all reach the same
  right edge R (within EDGE_TOL_PT) -- justified (`J`); the group's width is
  R - X;
* `fit.wrap`, the greedy fill the engine's `teks_multi` line breaker uses, at
  the recipe's core face, breaks every item into the same number of lines
  the source has (first line in R - X, the rest in R - X - d) -- at the run's
  size, or at the smallest size up to MAX_GROW times it (0.1pt steps, the
  recipe's own precision) that does: a source face wider than its core
  substitute (holdout14: DejaVu Sans for Helvetica) breaks a line earlier.

Only text above or beside a table, on a page without one, or on an extra
page is grouped -- never the penutup, whose elements stand at fixed offsets
from each other and would not move for a paragraph the engine wraps longer.
"""

import re

from .. import fit
from . import text, units

LIST_MARK = re.compile(r"^(\(?\d{1,2}[.)]|[a-zA-Z][.)]|[-•–])$")
HANG_MM = (1.5, 15.0)
PITCH_TOL_PT = 0.6
EDGE_TOL_PT = 2.0
LEFT_TOL_PT = 1.5
MAX_GROW = 1.25
HANG_ROOM_MM = 2 * 1.000125      # PdfSpecValidator: inden_gantung < w - 2 x cMargin


def hang_fits(indent_mm: float, w_mm: float) -> bool:
    """The engine refuses an indent that leaves no room for the text."""
    return indent_mm < w_mm - HANG_ROOM_MM


def _line(chunk: list[dict]) -> dict | None:
    """One source line as a paragraph candidate, or None (several faces)."""
    first = chunk[0]
    face = (first["family"], first["style"], round(float(first["size"]), 2), text.colour_of(first))
    if any((r["family"], r["style"], round(float(r["size"]), 2), text.colour_of(r)) != face for r in chunk):
        return None
    words = " ".join(r["text"].strip() for r in chunk if r["text"].strip())
    last = chunk[-1]
    return {"runs": chunk, "face": face, "text": words, "x0": float(first["x"]),
            "x1": float(last["x"]) + text.ink(last), "baseline": float(text._baseline(first)),
            "mark": bool(LIST_MARK.match(words.split(" ")[0])) if words else False}


def _wrap_size(items: list[list[dict]], x: float, right: float, hang: float) -> float | None:
    """The size (pt, 0.1 steps from the run's own) at which the engine breaks
    every item into its source lines, or None."""
    size = round(float(items[0][0]["face"][2]), 1)
    for step in range(int(round(size * (MAX_GROW - 1) / 0.1)) + 1):
        trial = round(size + 0.1 * step, 1)
        if _wraps_back(items, x, right, hang, trial):
            return trial
    return None


def _wraps_back(items: list[list[dict]], x: float, right: float, hang: float, size: float) -> bool:
    family, style, _, _ = items[0][0]["face"]
    # the engine wraps at w - 2 cMargin, and w is the source width plus 2 cMargin
    first_room, next_room = right - x, right - x - hang
    for item in items:
        words = " ".join(line["text"] for line in item)
        if not fit.measurable(words):
            return False
        lines = fit.wrap(words, family, style, size, first_room)
        if len(lines) > 1:
            rest = " ".join(lines[1:])
            lines = lines[:1] + fit.wrap(rest, family, style, size, next_room)
        if len(lines) != len(item):
            return False
    return True


def _group(lines: list[dict], start: int) -> tuple[list[list[dict]], int] | None:
    """The paragraph group opening at `lines[start]`, as items of lines, and
    the index after it -- or None."""
    head = lines[start]
    if head is None or not head["mark"]:
        return None
    items: list[list[dict]] = [[head]]
    pitch = hang = None
    i = start + 1
    while i < len(lines) and lines[i] is not None:
        line, prev = lines[i], lines[i - 1]
        if line["face"] != head["face"]:
            break
        step = line["baseline"] - prev["baseline"]
        if pitch is None:
            pitch = step
        if abs(step - pitch) > PITCH_TOL_PT or step <= 0:
            break
        if line["mark"] and abs(line["x0"] - head["x0"]) <= LEFT_TOL_PT:
            items.append([line])
        else:
            d = line["x0"] - head["x0"]
            if hang is None and HANG_MM[0] * units.PT_PER_MM <= d <= HANG_MM[1] * units.PT_PER_MM:
                hang = d
            if hang is None or abs(d - hang) > LEFT_TOL_PT:
                break
            items[-1].append(line)
        i += 1
    if pitch is None or hang is None:
        return None
    return items, i


def detect(runs: list[dict], *, page: int, warnings: list[str]) -> tuple[list[dict], set[int]]:
    """`teks_multi` elements for the hanging-indent paragraph groups among
    `runs`, and the `id()`s of the runs they consumed."""
    lines = []
    for line in text.lines_of([r for r in runs if text.visible(r)]):
        pieces = text.chunks(line)
        lines.append(_line(pieces[0]) if len(pieces) == 1 else None)
    out: list[dict] = []
    consumed: set[int] = set()
    i = 0
    while i < len(lines):
        found = _group(lines, i)
        if found is None:
            i += 1
            continue
        items, after = found
        x = items[0][0]["x0"]
        hang = next(line["x0"] for item in items for line in item[1:]) - x
        ends = [line["x1"] for item in items for line in item[:-1]]
        if not ends or max(ends) - min(ends) > EDGE_TOL_PT:
            i += 1
            continue
        right = max(ends)
        size = _wrap_size(items, x, right, hang)
        if size is None:
            warnings.append(f"page {page}: paragraf bernomor di y {units.mm(items[0][0]['baseline'])}mm "
                            "dibungkus mesin berbeda dari sumber; tetap teks per baris")
            i = after
            continue
        family, style, _, colour = items[0][0]["face"]
        face, warning = units.font(family, style, size)
        if warning:
            warnings.append(warning)
        pitch = items[0][1]["baseline"] - items[0][0]["baseline"] if len(items[0]) > 1 else \
            items[1][0]["baseline"] - items[0][0]["baseline"]
        h = round(units.mm_exact(pitch), 2)
        literal, warning = units.literal("\n".join(" ".join(line["text"] for line in item) for item in items))
        if warning:
            warnings.append(warning)
        w_mm = round(units.mm(right - x) + 2 * units.CMARGIN_MM, 1)
        indent = round(units.mm_exact(hang), 1)
        if not hang_fits(indent, w_mm):
            warnings.append(f"page {page}: paragraf bernomor di y {units.mm(items[0][0]['baseline'])}mm: "
                            f"inden gantung {indent}mm tidak muat di lebar {w_mm}mm; tetap teks per baris")
            i = after
            continue
        element = {"tipe": "teks_multi", "id": f"p{page}_paragraf{len(out) + 1}",
                   "x": max(units.mm(x) - units.CMARGIN_MM, 0.0),
                   "y": max(units.cell_top(items[0][0]["baseline"], h, size), 0.0),
                   "w": w_mm, "h": h, "font": face,
                   "align": "J", "inden_gantung": indent}
        tint = units.colour(colour)
        if tint:
            element["warna"] = tint
        element["isi"] = literal
        out.append(element)
        consumed |= {id(r) for item in items for line in item for r in line["runs"]}
        i = after
    return out, consumed
