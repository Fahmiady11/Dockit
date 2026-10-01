"""A course table's source geometry -> `tabel_mk@2` (F4b amendment 2026-09-27, spec §14.5 A).

`tabel.detect` (ruled tables) and `tabel_runs.detect` (unruled ones) both
build a `tabel_mk@1` element first, exactly as before, and hand this module
what they measured on the source (`Facts`): the column edges of every
block, the header cells with their text lines, every course row with its
cell lines, per page, and the page's vector rules. `upgrade()` reads the
rules the amendment names off that geometry:

- A1 a rule under >= 60% of the course boundaries -> `garis.baris: per_mk`;
- A2 every side of every zone (header top/bottom/sides/inner verticals,
  body verticals/sides/bottom) is present when rules cover >= 80% of it
  within 0.6mm; the combination maps to the `garis_tabel` enum, or to the
  nearest value that draws LESS, with a `garis_tidak_persis` warning;
- A3a column/header alignment from where the text sits in its cell (a v1
  field: an alignment-only difference is written into the returned `@1`
  element instead of forcing `@2`, per §14.2 item 6);
- A3b header (and body) vertical alignment from where the text stack sits;
- A3c a header cell spanning >= 2 columns over a lower header row ->
  `header_induk`; a column with no parent is a rowspan cell; a parent
  spanning < 2 columns, overlapping another, or beyond MAKS_INDUK entries
  is dropped (with a warning) rather than sent to a validator that rejects
  it, and `h_header_induk` is clamped to what the validator accepts;
- A3d every header line of a cell is kept (ID, and EN when italic or
  smaller); a source line break stays `\\n` when the joined line would fit;
  a parent header set entirely in italics is promoted from EN to ID too;
- A5 a continuation page without the header -> `header_lanjutan: false`;
- A6 EN colour from the EN runs, never a default blue; the field itself is
  written only when it differs from the name column's own colour, since
  that is what the engine already falls back to;
- A7 two blocks: rows level on >= 90% of pairs -> `susunan.baris: sejajar`,
  else `mandiri` with `geser_y` on whichever block's header sits lower by
  > 1mm (dropped, with a warning, when it would push the header past
  `batas_y`); a column whose text is not black -> `warna_kolom`.

The component is the lowest that is enough (§14.2 item 6): the element
stays `tabel_mk@1` unless the source needs at least one of the above with
a value `@1` cannot show. Every threshold is a named constant.

`upgrade()` does not mutate `element` or `facts`: the unruled path works on
its own copy of the geometry (`_zone` moves header bounds in place), and
the returned dict never aliases `element`'s own nested `batas_y`/`isi`.
"""

import copy
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field

from . import units

LINE_TOL_MM = 0.6        # A1/A2: a rule this close to a side is on it
COVER_SHARE = 0.8        # A2: rules covering this share of a side draw it
PER_MK_SHARE = 0.6       # A1: rules under this share of course boundaries -> per_mk
ALIGN_EDGE_MM = 1.5      # A3a: text within this of a cell edge sits on it (FPDF's 1mm inset + ink)
ALIGN_CENTRE_MM = 1.0    # A3a: text centre this close to the cell centre is centred
ALIGN_SHARE = 0.7        # A3a: share of rows that decide an alignment
VALIGN_TOL_MM = 0.8      # A3b: stack centre this close to the cell centre -> M
EN_SMALLER_PT = 0.5      # A3d: a line this much smaller than the ID line is its EN line
SEJAJAR_TOL_MM = 0.6     # A7: left/right rows level within this ...
SEJAJAR_SHARE = 0.9      # ... on this share of pairs
GESER_MM = 1.0           # A7: a block's header this much lower gets geser_y
BREAK_SLACK_MM = 1.0     # batas_y above a measured break, so rounding keeps it (tabel.BREAK_SLACK_MM)
EDGE_TOL_PT = 1.5        # a cell edge this close is the same edge (tabel.EDGE_TOL_PT); item 10:
                         # two blocks' frames ending this close end level (susunan.bawah rata)
BLACK_MAX = 24           # C/§14.10 38: every channel <= 24/255 is black
V1_ID_DY_MM = 0.3        # @1 header: ID line at y + 0.3 ...
V1_EN_DY_MM = 3.8        # ... EN line at y + 3.8
V1_POS_TOL_MM = 0.8      # a source header this far off @1's fixed spots needs @2
HEADER_POS_SLACK_MM = 1.0  # further slack atop V1_POS_TOL_MM (a font-size-driven fraction of a mm
                           # of drift in either line should not by itself force @2)
HEADER_PAD_MM = 0.3      # PdfSpecTabelMk2::INSET_HEADER
HEADER_LINE = 0.4        # PdfSpecTabelMk2::LINE_FAKTOR (mm per pt)
TEBAL_SLACK_PT = 2.0     # garis(): a rule this many points outside the table's own box still
                         # counts toward the sampled line width (float/measurement slack)
ROW_GROUP_FACTOR = 0.5   # header_texts: header lines whose tops are within this fraction of the
                         # line's own size sit on the same visual row
JOIN_INSET_MM = 2.0      # _joined: the cell's own left+right ink inset the joined line must fit in
SAME_LINE_PT = 0.5       # _zone: a rule within this many points of top/bottom is that same rule
                         # (float slack, not a real distance)
H_INDUK_MARGIN_MM = 1.0  # h_header_induk is clamped to [this, h_header - this] -- the validator
                         # rejects 0 and anything >= h_header
MAKS_INDUK = 6           # PdfSpecValidator::MAKS_INDUK -- header_induk entries beyond this,
                         # entries spanning < 2 columns, and overlapping entries are dropped
BLUE = "#0066ff"


@dataclass
class Line:
    """One text line of a cell, in points (page-top origin)."""
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    italic: bool = False
    colour: str | None = None


@dataclass
class HeadCell:
    """A header cell: columns `dari..sampai` of its block, `level` penuh
    (rowspan or single-row header), anak (under a parent) or induk."""
    dari: int
    sampai: int
    x0: float
    x1: float
    top: float
    bottom: float
    lines: list[Line]
    level: str = "penuh"


@dataclass
class Course:
    top: float
    bottom: float
    cells: list[list[Line]]      # per column: its ID lines (EN lines of the name column too)
    en: list[Line] = field(default_factory=list)   # the name column's EN lines


@dataclass
class BlockPage:
    page: int
    cols: list[tuple[float, float]]           # column (x0, x1) edges, pt
    header_top: float | None                  # None: no header on this page
    header_bottom: float | None
    courses: list[Course]
    cells: list[HeadCell] = field(default_factory=list)   # head page only
    exact: bool = True        # G-D3: every lattice row of this block on this page is one course
    frame_bottom: float | None = None   # G-D4: where the block's own cells end (framed empty
                                        # cells included); None: at its last course

    @property
    def frame_end(self) -> float:
        return self.frame_bottom if self.frame_bottom is not None else self.body_bottom

    @property
    def x0(self) -> float:
        return self.cols[0][0]

    @property
    def x1(self) -> float:
        return self.cols[-1][1]

    @property
    def body_top(self) -> float:
        if self.header_bottom is not None:
            return self.header_bottom
        return min(c.top for c in self.courses) if self.courses else 0.0

    @property
    def body_bottom(self) -> float:
        return max((c.bottom for c in self.courses), default=self.body_top)


@dataclass
class Facts:
    pages: list[list[BlockPage]]            # per table page, per block
    rules: dict[int, list[dict]]            # page -> rule ops (pt)
    name: int | None = None                 # the name column, when there is one
    notes: list[str] = field(default_factory=list)
    aligns: list[str] | None = None         # unruled: column alignment from the text spreads
    unruled: bool = False                   # column edges are the recipe's, not the source's
    exact_rows: bool = True                 # every Course is one course (not a block of rows)
    page_limit_mm: float | None = None      # the lowest batas_y the paper allows (tabel_mk@1's)
    content_below: dict[int, float] = field(default_factory=dict)   # page -> top (mm) of the
                                            # page's highest text under the table (page line, footer)
    faces: list | None = None               # F5d: per column, the recipe face of its body lines when
                                            # the source set that column in another face than the
                                            # table's (`font_isi` before fitting); None where the same
    footer_starts: list[tuple[int, float]] = field(default_factory=list)   # F5f: (dari, text left
                                            # pt) of the last block's tabel_mk@2 footer cells


_mm = units.mm_exact


def _hex6(colour) -> str | None:
    """A colour value as a lowercase '#rrggbb' string ('#rgb' expanded);
    None for anything that is not a parsable hex colour (including that
    it is not even a string)."""
    if not isinstance(colour, str):
        return None
    text = colour.strip().lower()
    if re.fullmatch(r"#[0-9a-f]{3}", text):
        text = "#" + "".join(ch * 2 for ch in text[1:])
    return text if re.fullmatch(r"#[0-9a-f]{6}", text) else None


def is_black(colour: str | None) -> bool:
    """Whether `colour` reads as black: unset, unparsable (nothing to draw
    with, so treated the same as unset), or every channel <= BLACK_MAX
    (C/§14.10 38). 3-digit hex is expanded first, so '#fff' (white) is not
    mistaken for black the way an unparsed compare would."""
    hexed = _hex6(colour)
    if hexed is None:
        return True
    return all(int(hexed[i:i + 2], 16) <= BLACK_MAX for i in (1, 3, 5))


def _norm_colour(colour) -> str | None:
    """A colour normalised once for every A6/A7 comparison: lowercase
    '#rrggbb', or None for unset/unparsable/black alike -- the recipe's
    own "no colour written = black" convention, so two colours can always
    be compared with plain `==`."""
    hexed = _hex6(colour)
    return None if hexed is None or is_black(hexed) else hexed


# ---------- A1 / A2: lines ----------

def strokes(graphic: list[dict]) -> list[dict]:
    """A page's rules plus the four edges of every stroked box, as rules:
    a table drawn cell by cell as rectangles has its lines in the boxes."""
    out = [op for op in graphic if op["op"] == "rule"]
    for box in graphic:
        if box["op"] != "box" or not box.get("stroke"):
            continue
        x, y, w, h, width = box["x"], box["y"], box["w"], box["h"], box.get("width") or 0.0
        out += [{"op": "rule", "x": x, "y": y, "w": w, "h": 0.0, "width": width, "dir": "h"},
                {"op": "rule", "x": x, "y": y + h, "w": w, "h": 0.0, "width": width, "dir": "h"},
                {"op": "rule", "x": x, "y": y, "w": 0.0, "h": h, "width": width, "dir": "v"},
                {"op": "rule", "x": x + w, "y": y, "w": 0.0, "h": h, "width": width, "dir": "v"}]
    return out


def _thickness(rule: dict) -> float:
    return float(rule.get("width") or min(rule["w"], rule["h"]) or 0.0)


def _covered(rules: list[dict], horizontal: bool, at: float, lo: float, hi: float) -> float:
    """The share of the side [lo, hi] at `at` (pt) the rules draw."""
    if hi - lo <= 0:
        return 0.0
    tol = LINE_TOL_MM * units.PT_PER_MM
    spans = []
    for rule in rules:
        vertical = rule.get("dir") == "v" or (rule["h"] > rule["w"] and rule.get("dir") != "h")
        if horizontal == vertical:
            continue
        if horizontal:
            centre = rule["y"] + rule["h"] / 2
            a, b = rule["x"], rule["x"] + rule["w"]
        else:
            centre = rule["x"] + rule["w"] / 2
            a, b = rule["y"], rule["y"] + rule["h"]
        if abs(centre - at) > tol:
            continue
        a, b = max(a, lo), min(b, hi)
        if b > a:
            spans.append((a, b))
    total, end = 0.0, lo
    for a, b in sorted(spans):
        a = max(a, end)
        if b > a:
            total += b - a
            end = b
    return total / (hi - lo)


def _side(rules, horizontal, at, lo, hi) -> bool:
    return _covered(rules, horizontal, at, lo, hi) >= COVER_SHARE


def _pick(present: set[str], options: list[tuple[str, set[str]]], what: str,
          warnings: list[str]) -> str:
    """The enum value whose sides are exactly `present`, else the largest
    one drawing only sides that are present (draws less), with a warning."""
    for value, sides in options:
        if sides == present:
            return value
    fits = [(len(sides), value) for value, sides in options if sides <= present]
    value = max(fits)[1] if fits else options[-1][0]
    warnings.append(f"tabel_mk@2: garis {what} sumber {sorted(present)} tanpa padanan enum; "
                    f"{value} (menggambar lebih sedikit) -- garis_tidak_persis")
    return value


def garis(facts: Facts, warnings: list[str]) -> dict:
    """`garis_tabel` from the head page's rules (A1, A2), as a full dict."""
    head = facts.pages[0]
    rules = facts.rules.get(head[0].page, [])
    block = head[0]
    x0, x1 = block.x0, block.x1
    inner = [block.cols[c][0] for c in range(1, len(block.cols))]
    induk = [(cell.dari, cell.sampai, cell.bottom) for cell in block.cells if cell.level == "induk"]
    out: dict = {}
    widths = []
    if block.header_top is not None:
        ht, hb = block.header_top, block.header_bottom
        sides = set()
        if _side(rules, True, ht, x0, x1):
            sides.add("atas")
        if _side(rules, True, hb, x0, x1):
            sides.add("bawah")
        if _side(rules, False, x0, ht, hb):
            sides.add("kiri")
        if _side(rules, False, x1, ht, hb):
            sides.add("kanan")
        out["header_luar"] = _pick(sides, [("kotak", {"atas", "bawah", "kiri", "kanan"}),
                                           ("atas_bawah", {"atas", "bawah"}), ("tidak", set())],
                                   "header", warnings)
        dalam = []
        for c, x in enumerate(inner, start=1):
            top = ht
            for dari, sampai, bottom in induk:
                if dari < c <= sampai:
                    top = bottom
            dalam.append(_side(rules, False, x, top, hb))
        if dalam:
            out["header_dalam"] = all(dalam)
            if any(dalam) and not all(dalam):
                warnings.append("tabel_mk@2: sebagian garis dalam header saja; header_dalam false "
                                "-- garis_tidak_persis")
    body_top, body_bottom = block.body_top, block.body_bottom
    if block.courses:
        vert = [_side(rules, False, x, body_top, body_bottom) for x in inner]
        if vert:
            out["isi_vertikal"] = all(vert)
            if any(vert) and not all(vert):
                warnings.append("tabel_mk@2: sebagian garis vertikal isi saja; isi_vertikal false "
                                "-- garis_tidak_persis")
        sides = set()
        if _side(rules, True, body_top, x0, x1):
            sides.add("atas")
        if _side(rules, True, body_bottom, x0, x1):
            sides.add("bawah")
        if _side(rules, False, x0, body_top, body_bottom):
            sides.add("kiri")
        if _side(rules, False, x1, body_top, body_bottom):
            sides.add("kanan")
        out["isi_luar"] = _pick(sides, [("kotak", {"atas", "bawah", "kiri", "kanan"}),
                                        ("samping", {"kiri", "kanan"}), ("bawah", {"bawah"}),
                                        ("tidak", set())], "isi", warnings)
        bounds = [c.bottom for c in block.courses[:-1]]
        hits = [b for b in bounds if _covered(rules, True, b, x0, x1) >= COVER_SHARE]
        out["baris"] = "per_mk" if bounds and len(hits) >= PER_MK_SHARE * len(bounds) else "tidak"
    for rule in rules:
        if (x0 - TEBAL_SLACK_PT <= rule["x"] <= x1 + TEBAL_SLACK_PT
                and (block.header_top or body_top) - TEBAL_SLACK_PT <= rule["y"] <= body_bottom + TEBAL_SLACK_PT):
            widths.append(_thickness(rule))
    tebal = round(round(_mm(statistics.median(widths)) / 0.05) * 0.05, 2) if widths else 0.2
    out["tebal"] = min(max(tebal, 0.05), 2.0)
    return out


V1_GARIS = {"header_luar": "kotak", "header_dalam": True, "isi_vertikal": True, "isi_luar": "kotak",
            "baris": "tidak"}


# ---------- A3: alignment ----------

def align_of(lines: list[tuple[float, float, float, float]]) -> str | None:
    """`(text x0, text x1, cell x0, cell x1)` per row -> L/C/R (A3a), None without text."""
    if not lines:
        return None
    return align_measured(lines) or "L"


def align_measured(lines: list[tuple[float, float, float, float]]) -> str | None:
    """`align_of` without its fallback: None when the text sits on no rule
    (not on the cell's left or right edge, not centred) -- an L/C/R cell
    cannot put it where the source has it (F5d FT-1)."""
    if not lines:
        return None
    edge = ALIGN_EDGE_MM * units.PT_PER_MM
    centre = ALIGN_CENTRE_MM * units.PT_PER_MM
    n = len(lines)
    left = sum(1 for a, b, c0, c1 in lines if a - c0 <= edge)
    right = sum(1 for a, b, c0, c1 in lines if c1 - b <= edge)
    mid = sum(1 for a, b, c0, c1 in lines if abs((a + b) / 2 - (c0 + c1) / 2) <= centre)
    if left >= ALIGN_SHARE * n and not (mid >= ALIGN_SHARE * n and right >= ALIGN_SHARE * n):
        return "L"
    if right >= ALIGN_SHARE * n and not mid >= ALIGN_SHARE * n:
        return "R"
    if mid >= ALIGN_SHARE * n:
        return "C"
    return None


def valign_of(stacks: list[tuple[float, float, float, float, float, float]]) -> str | None:
    """A3b: `(stack top, stack bottom, cell top, cell bottom, engine stack height,
    inset)` per cell (pt) -> the T/M/B whose engine placement puts the stack's
    centre nearest the source's (M within VALIGN_TOL_MM wins), majority; cells
    where the three placements differ by < VALIGN_TOL_MM say nothing."""
    votes: Counter = Counter()
    tol = VALIGN_TOL_MM * units.PT_PER_MM
    for top, bottom, c0, c1, height, inset in stacks:
        if c1 - c0 <= 0:
            continue
        centre = (top + bottom) / 2
        spots = {"T": c0 + inset + height / 2, "M": (c0 + c1) / 2, "B": c1 - inset - height / 2}
        if spots["B"] - spots["T"] < tol:
            continue
        if abs(centre - spots["M"]) <= tol:
            votes["M"] += 1
        else:
            votes[min(spots, key=lambda k: abs(centre - spots[k]))] += 1
    return votes.most_common(1)[0][0] if votes else None


def _text_width_mm(text: str, face: list) -> float:
    from .. import fit
    family = {"Arial": "helvetica", "Times": "times", "Courier": "courier"}.get(face[0], "helvetica")
    if not fit.measurable(text):
        return len(text) * float(face[2]) * 0.2
    return fit.width(text, family, face[1], float(face[2])) / units.PT_PER_MM


FIT_SHARE = 0.1        # the fitted size lets 90% of the source lines keep their width


def fitted_face(face: list, lines: list[Line]) -> list:
    """`face` at the largest size that draws FIT_SHARE-quantile of the source
    lines inside their own ink width (codegen `fit.fitted_size`, floored at
    its MIN_SCALE); the face as is without lines or when it already fits."""
    from .. import fit
    family = {"Arial": "helvetica", "Times": "times", "Courier": "courier"}.get(face[0], "helvetica")
    ratios = []
    for ln in lines:
        text = ln.text.strip()
        if len(text) < 2 or not fit.measurable(text) or ln.x1 - ln.x0 <= 0:
            continue
        size = float(face[2])
        ratios.append(fit.fitted_size(text, family, face[1], size, ln.x1 - ln.x0) / size)
    if not ratios:
        return list(face)
    ratios.sort()
    ratio = ratios[int(FIT_SHARE * (len(ratios) - 1))]
    if ratio >= 1.0:
        return list(face)
    size = max(units.MIN_FONT, int(float(face[2]) * ratio * 10) / 10)
    return [face[0], face[1], size]


def header_texts(cell: HeadCell, face_id: list, face_en: list) -> tuple[list[str], list[str]]:
    """(ID lines, EN lines) of a header cell (A3d): italic lines, or lines after
    the first that are >= EN_SMALLER_PT smaller than it, are EN."""
    lines = sorted((ln for ln in cell.lines if ln.text.strip()), key=lambda ln: (round(ln.top, 1), ln.x0))
    rows: list[list[Line]] = []
    for ln in lines:
        if rows and abs(rows[-1][0].top - ln.top) < ROW_GROUP_FACTOR * ln.size:
            rows[-1].append(ln)
        else:
            rows.append([ln])
    ids, ens = [], []
    first = None
    for row in rows:
        text = " ".join(ln.text.strip() for ln in sorted(row, key=lambda ln: ln.x0))
        italic = all(ln.italic for ln in row)
        size = max(ln.size for ln in row)
        if first is None and not italic:
            first = size
        if italic or (first is not None and ids and size <= first - EN_SMALLER_PT):
            ens.append(text)
        else:
            ids.append(text)
    return ids, ens


def _joined(parts: list[str], width_mm: float, face: list) -> str:
    """Source lines of one cell as a header string: `\\n` between them when
    their one-line join fits the cell (so the engine keeps the break), else
    a space (the engine re-wraps)."""
    if len(parts) <= 1:
        return parts[0] if parts else ""
    one = " ".join(parts)
    if _text_width_mm(one, face) <= width_mm - JOIN_INSET_MM:
        return "\n".join(parts[:3]) if len(parts) <= 3 else one
    return one


# ---------- the upgrade ----------

SNAP_GAP_MM = 2.5        # unruled: an inner edge moves onto a source vertical this close, in its text gap
SNAP_OUTER_MM = 6.0      # ... an outer edge onto one this far outside the text (__init__.BORDER_REACH_MM)
SNAP_FLOAT_MM = 0.02     # ... and never closer to the text than the engine's cell padding
                         # (PdfSpecTabelMk2 wraps at kolom - 2: units.CMARGIN_MM a side), less float noise


def _text_span(bp: BlockPage, c: int, name: int | None) -> tuple[float, float] | None:
    """Where column `c`'s own text lies (pt): its body lines (the name
    column's EN lines too) and its own header cell's lines."""
    lines = [ln for course in bp.courses for ln in course.cells[c]]
    if c == name:
        lines += [ln for course in bp.courses for ln in course.en]
    lines += [ln for cell in bp.cells if cell.dari == cell.sampai == c for ln in cell.lines]
    if not lines:
        return None
    return min(ln.x0 for ln in lines), max(ln.x1 for ln in lines)


def _snap_edges(facts: Facts) -> list[list[float]] | None:
    """Unruled tables (Task 29b-E): the recipe's column edges come from the
    text (`tabel_runs._edges`); a source that rules its columns anyway draws
    them a little off those edges, so `garis()` would read no line at all.
    Each edge moves onto the nearest source vertical that lies in its gap
    (between the neighbouring columns' text, within SNAP_GAP_MM; an outer
    edge up to SNAP_OUTER_MM outside the text) and covers COVER_SHARE of the
    body or of the header -- never closer to a column's text than the
    engine's cell padding (units.CMARGIN_MM), so no column wraps for it. Every BlockPage is
    snapped on its own page's rules, in place; the head page's new edges
    (pt, one list per block) are returned, or None when nothing moved."""
    pt = units.PT_PER_MM
    moved_head = None
    for index, page in enumerate(facts.pages):
        edges_of_page = []
        changed = False
        for bp in page:
            rules = [r for r in facts.rules.get(bp.page, [])
                     if r.get("dir") == "v" or (r["h"] > r["w"] and r.get("dir") != "h")]
            edges = [bp.cols[0][0]] + [b for _, b in bp.cols]
            spans = [_text_span(bp, c, facts.name) for c in range(len(bp.cols))]
            zones = [(bp.body_top, bp.body_bottom)] if bp.courses else []
            if bp.header_top is not None:
                zones.append((bp.header_top, bp.header_bottom))
            new = list(edges)
            pad = (units.CMARGIN_MM - SNAP_FLOAT_MM) * pt   # the engine's cell padding (w - 2)
            for i, x in enumerate(edges):
                if i == 0:
                    hi = spans[0][0] - pad if spans[0] else x + SNAP_GAP_MM * pt
                    lo = min(x, hi) - SNAP_OUTER_MM * pt
                elif i == len(edges) - 1:
                    lo = spans[-1][1] + pad if spans[-1] else x - SNAP_GAP_MM * pt
                    hi = max(x, lo) + SNAP_OUTER_MM * pt
                else:
                    lo = spans[i - 1][1] + pad if spans[i - 1] else x - SNAP_GAP_MM * pt
                    hi = spans[i][0] - pad if spans[i] else x + SNAP_GAP_MM * pt
                    lo, hi = max(lo, x - SNAP_GAP_MM * pt), min(hi, x + SNAP_GAP_MM * pt)
                found = [r["x"] + r["w"] / 2 for r in rules if lo <= r["x"] + r["w"] / 2 <= hi]
                found = [c for c in found if any(_covered(rules, False, c, a, b) >= COVER_SHARE
                                                 for a, b in zones if b > a)]
                if found:
                    best = min(found, key=lambda c: abs(c - x))
                    if abs(best - x) > 0.01:
                        new[i] = best
                        changed = True
            if changed:
                bp.cols = [(new[c], new[c + 1]) for c in range(len(bp.cols))]
                for cell in bp.cells:
                    cell.x0, cell.x1 = new[cell.dari], new[cell.sampai + 1]
            edges_of_page.append(new)
        if index == 0 and changed:
            moved_head = edges_of_page
    return moved_head


def _widen_prose(facts: Facts, blok: list[dict], align: list[str]) -> Facts:
    """F5d item 4: the engine wraps a cell at `kolom - 2` (units.CMARGIN_MM a
    side), and a column edge on a gutter midpoint (ingest's
    `_region_column_edges`, `tabel_runs._edges` between an L and a C column)
    is a fair grid but no wrap width: a name the source set on one line wraps
    in the recipe. An L-aligned column whose widest source line (every page
    of its block) plus the engine's two margins is wider than the column gets
    room up to where the NEXT column's own text starts (its body lines, its
    header cell's and, F5f, in the last block its `tabel_mk@2` footer cells'
    -- `facts.footer_starts`), less CMARGIN -- the room is taken from that
    neighbour, whose text stays CMARGIN inside it (`tabel_runs._edges`'s rule for an
    L column). Never where a source vertical rule stands on the edge (the
    source drew the column there), never narrower. The moved edge is applied
    on every page whose block has the same edge (within EDGE_TOL_PT), header
    cells included, and the two widths written into `blok` (in place); the
    facts are returned as a copy when anything moved, else as they came."""
    margin = units.CMARGIN_MM * units.PT_PER_MM
    work = facts
    for b in range(len(facts.pages[0])):
        for c in range(len(facts.pages[0][b].cols) - 1):
            if c >= len(align) or align[c] != "L":
                continue
            bp = work.pages[0][b]
            same = [page[b] for page in work.pages if b < len(page)]
            own = [ln for p in same for course in p.courses for ln in course.cells[c]]
            if c == work.name:
                own += [ln for p in same for course in p.courses for ln in course.en]
            nxt = [ln.x0 for p in same for course in p.courses for ln in course.cells[c + 1]]
            nxt += [ln.x0 for cell in bp.cells if cell.dari == c + 1 for ln in cell.lines]
            if not own or not nxt:
                continue
            if b == len(facts.pages[0]) - 1:     # F5f: the footer is the last block's (block_footer)
                nxt += [x for dari, x in work.footer_starts if dari == c + 1]
            x0, x1 = bp.cols[c]
            widest = max(ln.x1 - ln.x0 for ln in own)
            new = min(nxt) - margin
            if widest + 2 * margin <= x1 - x0 or new <= x1:
                continue
            ruled = False
            for p in same:
                rules = work.rules.get(p.page, [])
                zones = [(p.body_top, p.body_bottom)] if p.courses else []
                if p.header_top is not None:
                    zones.append((p.header_top, p.header_bottom))
                ruled = ruled or any(_side(rules, False, p.cols[c][1], a, z) for a, z in zones if z > a)
            if ruled:
                continue
            # a centred / right neighbour must stay so: only an L -> C/R re-reading (E1) is wanted
            before = _neighbour_align(same, c + 1, x1)
            if before in ("C", "R") and _neighbour_align(same, c + 1, new) != before:
                continue
            if work is facts:
                work = copy.deepcopy(facts)
            for page in work.pages:
                if b >= len(page) or abs(page[b].cols[c][1] - x1) > EDGE_TOL_PT:
                    continue
                bq = page[b]
                bq.cols[c] = (bq.cols[c][0], new)
                bq.cols[c + 1] = (new, bq.cols[c + 1][1])
                for cell in bq.cells:
                    if cell.sampai == c:
                        cell.x1 = new
                    if cell.dari == c + 1:
                        cell.x0 = new
            cols = work.pages[0][b].cols
            for k in (c, c + 1):
                blok[b]["kolom"][k] = round(round(_mm(cols[k][1]), 2) - round(_mm(cols[k][0]), 2), 1)
    return work


def _neighbour_align(same: list, c: int, edge: float) -> str | None:
    """`align_of` for body column `c` of these block pages as `upgrade` measures it
    (first line of each course), with its left edge at `edge`."""
    rows = [(ln.x0, ln.x1, edge, bp.cols[c][1]) for bp in same for course in bp.courses
            for ln in course.cells[c][:1]]
    return align_of(rows)


def drawn_lines(facts: Facts) -> dict:
    """The body and header line sides the recipe's `tabel_mk` draws for these
    facts, whether or not `upgrade()` makes it `@2`: `garis()` over the same
    geometry `upgrade()` reads (the unruled header zone applied), `@1`'s
    V1_GARIS for every side it says nothing about. Equal to the recipe's own
    because a `garis` side off V1_GARIS is itself a reason for `@2`."""
    if facts.unruled:
        facts = copy.deepcopy(facts)
        _zone(facts)
        _snap_edges(facts)
    g = garis(facts, [])
    return {**V1_GARIS, **{k: v for k, v in g.items() if k in V1_GARIS}}


def footer_overflow(element: dict) -> str | None:
    """F5d: why `element`'s block footer breaks PdfSpecValidator's rule (one
    course row plus the footer's `baris[].tinggi` must fit the body space --
    batas_y - y - geser_y - header -- of the first and the continuation
    page), or None when it fits or there is no footer. F5f: that course row
    is max(h_baris_min ?? 0, h_baris + h_pad) -- SKEMA-v2's row height for
    one line, the validator's own formula (a non-numeric field counts 0).
    PHP's elseif order applies this rule only after its header and
    h_baris_min checks pass on that page (this function checks neither)."""
    def num(value):
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    baris = (element.get("footer") or {}).get("baris")
    h_foot = sum(num(b.get("tinggi")) or 0 for b in baris if isinstance(b, dict)) if isinstance(baris, list) else 0
    if h_foot <= 0:
        return None
    h_min = max(num(element.get("h_baris_min")) or 0,
                (num(element.get("h_baris")) or 0) + (num(element.get("h_pad")) or 0))
    h_header = num(element.get("h_header"))
    h_lanj = h_header if element.get("header_lanjutan", True) is True else 0
    for page, h in (("pertama", h_header), ("lanjutan", h_lanj)):
        geser = max((num((b.get("geser_y") or {}).get(page)) or 0 for b in element.get("blok", [])
                     if isinstance(b, dict)), default=0)
        y, batas = num(element.get(f"y_{page}")), num((element.get("batas_y") or {}).get(page))
        if y is None or batas is None or h is None:
            continue
        space = batas - (y + max(geser, 0) + h)
        if h_foot + h_min > space + 0.0001:
            return (f"{round(h_foot, 2)} mm + satu baris MK {round(h_min, 2)} mm (max(h_baris_min, h_baris + "
                    f"h_pad)) > ruang isi halaman {page} {round(space, 2)} mm")
    return None


def upgrade(element: dict, facts: Facts, *, warnings: list[str], force: bool = False,
            footer: dict | None = None) -> dict:
    """The `tabel_mk@1` element as `tabel_mk@2` when the source needs a field
    `@1` cannot show (or `force`: the recipe prints {jumlah_halaman}); else
    the element (a v1-align difference written in, otherwise unchanged).

    Neither `element` nor `facts` is mutated: the unruled path (`_zone`)
    works on a private copy of the geometry, and every field the returned
    dict borrows from `element` that a caller could mutate in place
    (`batas_y`, `isi`) is copied rather than aliased.
    """
    notes: list[str] = []
    reasons: list[str] = []
    snapped = None
    if facts.unruled:
        facts = copy.deepcopy(facts)
        zone = _zone(facts)
        snapped = _snap_edges(facts)
    else:
        zone = None
    blok = [dict(b, kolom=list(b["kolom"])) for b in element["blok"]]
    if snapped is not None:
        # the recipe's columns on the source's own rules: the engine then draws
        # every row's lines where the source did (Task 29b-E)
        for b, edges in zip(blok, snapped):
            b["x"] = round(_mm(edges[0]), 1)
            b["kolom"] = [round(round(_mm(edges[c + 1]), 2) - round(_mm(edges[c]), 2), 1)
                          for c in range(len(edges) - 1)]
    # F5d item 4: an L prose column the engine would wrap where the source did not
    facts = _widen_prose(facts, blok, element["align"])
    head = facts.pages[0]
    blocks = len(head)
    ncols = len(element["isi"])
    name = facts.name

    g = garis(facts, notes)
    if any(g.get(k, v) != v for k, v in V1_GARIS.items()):
        reasons.append("garis")

    # A3c/A3d: header cells of the first block
    cells0 = [c for c in head[0].cells if c.level != "induk"]
    parents = [c for c in head[0].cells if c.level == "induk"]
    face_id, face_en = element["font_header"], element["font_header_en"]
    header = []
    for c in range(ncols):
        cell = next((x for x in cells0 if x.dari == c), None)
        if cell is None:
            header.append(element["header"][c])
            continue
        ids, ens = header_texts(cell, face_id, face_en)
        if not ids and ens:
            ids, ens = ens, []      # a heading set in italics only is still the heading
        width = _mm(cell.x1 - cell.x0)
        pair = [units.literal(_joined(ids, width, face_id).replace("{", "(").replace("}", ")"))[0]]
        if ens:
            pair.append(units.literal(_joined(ens, width, face_en).replace("{", "(").replace("}", ")"))[0])
        if not pair[0]:
            pair = element["header"][c]
        header.append(pair)
    induk_raw = []
    for cell in parents:
        ids, ens = header_texts(cell, face_id, face_en)
        if not ids and ens:
            ids, ens = ens, []      # A3d: a parent set entirely in italics is still the heading
        if not ids:
            continue
        width = _mm(cell.x1 - cell.x0)
        pair = [units.literal(_joined(ids, width, face_id))[0]]
        if ens:
            pair.append(units.literal(_joined(ens, width, face_en))[0])
        item = {"teks": pair, "dari": cell.dari, "sampai": cell.sampai}
        a = align_of([(ln.x0, ln.x1, cell.x0, cell.x1) for ln in cell.lines])
        if a and a != "C":
            item["align"] = a
        induk_raw.append(item)
    # A3c/the schema: a parent must span >= 2 columns, not overlap another, stay inside the
    # table, and there can be at most MAKS_INDUK of them -- drop anything else rather than
    # build a recipe the validator (and so the engine) would refuse outright.
    induk: list[dict] = []
    used: dict[int, int] = {}
    for item in induk_raw:
        dari, sampai = item["dari"], item["sampai"]
        if sampai < dari + 1:
            notes.append(f"tabel_mk@2: header_induk dari={dari} sampai={sampai}: mencakup kurang "
                        "dari 2 kolom -- dibuang")
            continue
        if sampai > ncols - 1:
            notes.append(f"tabel_mk@2: header_induk dari={dari} sampai={sampai}: kolom di luar "
                        f"0-{ncols - 1} -- dibuang")
            continue
        overlap = next((c for c in range(dari, sampai + 1) if c in used), None)
        if overlap is not None:
            notes.append(f"tabel_mk@2: header_induk dari={dari} sampai={sampai}: tumpang tindih "
                        f"dengan kolom {overlap} -- dibuang")
            continue
        if len(induk) >= MAKS_INDUK:
            notes.append(f"tabel_mk@2: header_induk: melebihi {MAKS_INDUK} entri -- kelebihan dibuang")
            continue
        for c in range(dari, sampai + 1):
            used[c] = 1
        induk.append(item)
    if induk:
        reasons.append("header_induk")

    # A3a: alignment per column (body) and per header cell -- a v1 field (§14.2.6): a
    # difference here is written into the returned element, never a reason to force @2
    if facts.aligns is not None:
        aligns = list(facts.aligns)
    else:
        aligns = []
        for c in range(ncols):
            rows = [(ln.x0, ln.x1, bp.cols[c][0], bp.cols[c][1]) for page in facts.pages for bp in page
                    for course in bp.courses for ln in course.cells[c][:1]]
            aligns.append(align_of(rows) or element["align"][c])
    head_align = []
    for c in range(ncols):
        cell = next((x for x in cells0 if x.dari == c), None)
        a = align_of([(ln.x0, ln.x1, cell.x0, cell.x1) for ln in cell.lines]) if cell else None
        head_align.append(a or "C")
    if head_align != ["C"] * ncols:
        reasons.append("align_header")

    # A3b: header and body vertical alignment
    pt = units.PT_PER_MM
    stacks = []
    for cell in head[0].cells:
        if cell.lines:
            n_id = len({round(ln.top) for ln in cell.lines if not ln.italic})
            n_en = len({round(ln.top) for ln in cell.lines if ln.italic})
            height = (n_id * HEADER_LINE * face_id[2] + n_en * HEADER_LINE * face_en[2]) * pt
            stacks.append((min(ln.top for ln in cell.lines), max(ln.bottom for ln in cell.lines),
                           cell.top, cell.bottom, height, HEADER_PAD_MM * pt))
    valign_header = valign_of(stacks) or "M"
    h_baris, h_pad = _row_metrics(facts, element)
    h_baris_min = None
    sejajar = blocks == 2 and _sejajar(facts)
    floor = _row_floor(facts, h_baris, level=sejajar)
    if floor is not None:
        h_baris_min, h_pad = floor
        reasons.append("h_baris_min")
    bawah = _bawah(facts) if blocks == 2 else None
    stretched = _stretched(facts) if bawah == "rata" else set()
    body_stacks, stretched_stacks = [], []
    for page in facts.pages:
        for bp in page:
            for course in bp.courses:
                for c in range(ncols):
                    ls = course.cells[c] + (course.en if c == name else [])
                    if ls:
                        n = len({round(ln.top) for ln in ls})
                        (stretched_stacks if id(course) in stretched else body_stacks).append(
                            (min(ln.top for ln in ls), max(ln.bottom for ln in ls),
                             course.top, course.bottom, n * h_baris * pt, h_pad / 2 * pt))
    if not stretched_stacks:
        valign_isi = valign_of(body_stacks) if len(body_stacks) >= 3 and facts.exact_rows else None
    else:
        # review-GS12 #1: with `rata` the engine stretches the shorter block's last row
        # to the common bottom and places its text by valign_isi -- the stretched row
        # of the source tells where that text sits; the other rows decide when they can
        rest = valign_of(body_stacks) if len(body_stacks) >= 3 and facts.exact_rows else None
        own = valign_of(stretched_stacks) if facts.exact_rows else None
        valign_isi = rest or own
        if rest and own and rest != own:
            notes.append(f"tabel_mk@2: susunan.bawah rata: baris terakhir blok pendek teksnya di "
                         f"{own}, baris lain {rest}; valign_isi {rest} -- teks baris yang "
                         "diregangkan berbeda dari sumber")
    # the @1 header draws ID at y + 0.3 and EN at y + 3.8: a source header line (ID or EN)
    # elsewhere -- beyond a further HEADER_POS_SLACK_MM of slack -- needs @2
    for cell in cells0:
        if head[0].header_top is None:
            continue
        ids = [ln for ln in cell.lines if not ln.italic]
        ens = [ln for ln in cell.lines if ln.italic]
        off = False
        if ids:
            dy = _mm(min(ln.top for ln in ids) - cell.top)
            off = abs(dy - V1_ID_DY_MM) > V1_POS_TOL_MM + HEADER_POS_SLACK_MM
        if not off and ens:
            dy = _mm(min(ln.top for ln in ens) - cell.top)
            off = abs(dy - V1_EN_DY_MM) > V1_POS_TOL_MM + HEADER_POS_SLACK_MM
        if off:
            reasons.append("posisi header")
            break

    # A5: continuation pages without the header
    lanjutan = [page for page in facts.pages[1:]]
    header_lanjutan = not lanjutan or all(bp.header_top is not None for bp in lanjutan[0])
    if not header_lanjutan:
        reasons.append("header_lanjutan")

    # A6 / A7 colours -- normalised once (lowercase '#rrggbb', black/unset/unparsable all None)
    # so every comparison below is a plain `==`/`!=`
    def modal(colours):
        """The most common colour among `colours` (None counts as black)."""
        return Counter(colours).most_common(1)[0][0] if colours else None

    id_colours = [modal([_norm_colour(ln.colour) for page in facts.pages for bp in page
                         for course in bp.courses for ln in course.cells[c]])
                  for c in range(ncols)]
    en_colour = modal([_norm_colour(ln.colour) for page in facts.pages for bp in page
                       for course in bp.courses for ln in course.en])
    head_colour = modal([_norm_colour(ln.colour) for cell in head[0].cells for ln in cell.lines
                         if not ln.italic])
    head_en_colour = modal([_norm_colour(ln.colour) for cell in head[0].cells for ln in cell.lines
                            if ln.italic])
    has_header_en = any(ln.italic for cell in head[0].cells for ln in cell.lines)
    warna_kolom = id_colours
    name_colour = id_colours[name] if name is not None else None
    has_en = en_colour is not None or any(len(h) > 1 for h in header)
    if has_en and en_colour != BLUE:
        reasons.append("warna_en")
    if any(warna_kolom):
        reasons.append("warna_kolom")

    # A7: two blocks
    susunan_baris = None
    geser = [{} for _ in range(blocks)]
    if blocks == 2:
        if sejajar:
            susunan_baris = "sejajar"
            reasons.append("sejajar")
        else:
            for jenis, page in (("pertama", facts.pages[0]),
                                ("lanjutan", facts.pages[1] if len(facts.pages) > 1 else None)):
                if not page or len(page) < 2:
                    continue
                t0 = page[0].header_top if page[0].header_top is not None else page[0].body_top
                t1 = page[1].header_top if page[1].header_top is not None else page[1].body_top
                dy = _mm(t1 - t0)
                if abs(dy) > GESER_MM:
                    lower = 1 if dy > 0 else 0     # the block with the larger top sits lower
                    geser[lower][jenis] = round(abs(dy), 1)
            # the header must still fit above batas_y once shifted; drop what would not
            for k in range(blocks):
                for jenis in list(geser[k]):
                    y = element["y_pertama"] if jenis == "pertama" else element["y_lanjutan"]
                    batas = element.get("batas_y", {}).get(jenis)
                    if batas is not None and y + geser[k][jenis] + element["h_header"] >= batas:
                        notes.append(f"tabel_mk@2: blok[{k}].geser_y.{jenis} {geser[k][jenis]}mm "
                                    f"melebihi batas_y.{jenis} {batas}mm -- geser_y dibuang")
                        del geser[k][jenis]
            if any(geser):
                reasons.append("geser_y")

    # wrapped non-name cells: @1 cuts them off, @2 wraps
    for page in facts.pages:
        for bp in page:
            for course in bp.courses:
                if any(len(course.cells[c]) > 1 for c in range(ncols) if c != name):
                    if "bungkus" not in reasons:
                        reasons.append("bungkus")
    if valign_isi not in (None, "T"):
        reasons.append("valign_isi")
    # F5d items 5-6: a body column the source set in its own face (an italic EN column,
    # a 7pt name column among 6pt ones) -- `font_kolom`, fitted per column below
    faces = list(facts.faces) if facts.faces and len(facts.faces) == ncols else [None] * ncols
    column_lines = [[ln for page in facts.pages for bp in page for course in bp.courses
                     for ln in course.cells[c]] for c in range(ncols)]
    # font_isi is fitted on the columns that print in it (all of them without font_kolom)
    font_isi = fitted_face(element["font_isi"], [ln for lines in column_lines for ln in lines])
    font_kolom = [None] * ncols
    if any(faces):
        rest = fitted_face(element["font_isi"], [ln for c in range(ncols) if faces[c] is None
                                                 for ln in column_lines[c]])
        font_kolom = [None if f is None else fitted_face(f, column_lines[c]) for c, f in enumerate(faces)]
        font_kolom = [None if f == rest else f for f in font_kolom]
        if any(font_kolom):
            font_isi = rest
            reasons.append("font_kolom")
    if bawah:
        reasons.append("susunan.bawah")
    if force:
        reasons.append("jumlah_halaman")
    if footer:
        reasons.append("footer")      # F5d TP-3: the last block's own footer rows (`tabel.block_footer`)

    if not reasons:
        if snapped is not None or blok != element["blok"]:
            element = {**element, "blok": blok}
        if aligns != element["align"]:
            return {**element, "align": list(aligns)}
        return element
    warnings.extend(notes)
    out = {"komponen": "tabel_mk@2"}
    out["y_pertama"] = element["y_pertama"]
    out["y_lanjutan"] = element["y_lanjutan"]
    out["batas_y"] = dict(element["batas_y"])
    if h_baris_min is not None:
        _cut_breaks(out["batas_y"], facts, h_baris_min)
        if len(facts.pages) == 2 and element["batas_y"].get("lanjutan") == element["batas_y"].get("pertama"):
            out["batas_y"]["lanjutan"] = out["batas_y"]["pertama"]      # spec B2 follows the raise
    h_header = element["h_header"]
    if zone is not None:
        # unruled: the header zone the source's own rules draw
        out["y_pertama"] = zone["pertama"][0]
        h_header = zone["pertama"][1]
        if "lanjutan" in zone:
            out["y_lanjutan"] = zone["lanjutan"][0]
    out["blok"] = blok
    if zone is not None and "x1" in zone:
        reach = _mm(zone["x1"]) - (out["blok"][-1]["x"] + sum(out["blok"][-1]["kolom"]))
        if 0.0 < reach <= RULE_REACH_MM:
            # the last column runs on to where the header rules end
            out["blok"][-1]["kolom"][-1] = round(out["blok"][-1]["kolom"][-1] + reach, 1)
    for k, g_k in enumerate(geser):
        if g_k:
            out["blok"][k]["geser_y"] = g_k
    out["isi"] = list(element["isi"])
    out["align"] = aligns
    out["header"] = header
    if induk:
        out["header_induk"] = induk
        h_induk = _h_induk(facts, induk)
        out["h_header_induk"] = round(min(max(h_induk, H_INDUK_MARGIN_MM),
                                          h_header - H_INDUK_MARGIN_MM), 1)
    if head_align != ["C"] * ncols:
        out["align_header"] = head_align
    if valign_header != "M":
        out["valign_header"] = valign_header
    if valign_isi not in (None, "T"):
        out["valign_isi"] = valign_isi
    if not header_lanjutan:
        out["header_lanjutan"] = False
    if g != {**V1_GARIS, "tebal": g.get("tebal", 0.2)} or g.get("tebal", 0.2) != 0.2:
        out["garis"] = {k: v for k, v in g.items() if V1_GARIS.get(k, 0.2 if k == "tebal" else None) != v}
        if not out["garis"]:
            del out["garis"]
    # the core face set at the size that reproduces the source's own line widths
    # (codegen's fitted size, as every `teks` already gets): with a narrower
    # source face the same text then wraps where the source wrapped
    en_lines = [ln for page in facts.pages for bp in page for course in bp.courses for ln in course.en]
    head_lines = [ln for cell in head[0].cells for ln in cell.lines]
    out["font_isi"] = font_isi
    for key, lines in (("font_en", en_lines),
                       ("font_header", [ln for ln in head_lines if not ln.italic]),
                       ("font_header_en", [ln for ln in head_lines if ln.italic])):
        out[key] = fitted_face(element[key], lines)
    if any(font_kolom):
        out["font_kolom"] = font_kolom
    if any(warna_kolom):
        out["warna_kolom"] = warna_kolom
    if has_en and en_colour != name_colour:
        out["warna_en"] = en_colour or "#000000"
    if head_colour:
        out["warna_header"] = head_colour
    if has_header_en and head_en_colour != head_colour:
        out["warna_header_en"] = head_en_colour or "#000000"
    out["h_baris"], out["h_pad"] = h_baris, h_pad
    if h_baris_min is not None:
        out["h_baris_min"] = h_baris_min
    out["h_header"] = h_header
    susunan = dict(element.get("susunan") or {})
    if susunan_baris:
        susunan["baris"] = susunan_baris
    if bawah:
        susunan["bawah"] = bawah
    if susunan:
        out["susunan"] = susunan
    if footer:
        out["footer"] = footer
    warnings.append(f"tabel_mk: tabel_mk@2 ({', '.join(dict.fromkeys(reasons))})")
    return out


ROW_LINES_MIN = 3        # A4: wrapped cells needed to read the line pitch from the source


def _row_metrics(facts: Facts, element: dict) -> tuple[float, float]:
    """A4: `h_baris` = the line pitch inside the source's wrapped cells, `h_pad`
    = what a course is taller than its lines (median); the @1 values when the
    source wraps too little to tell."""
    pitches, pads = [], []
    if not facts.exact_rows:
        return element["h_baris"], element["h_pad"]
    for page in facts.pages:
        for bp in page:
            for course in bp.courses:
                for cell in course.cells + [course.en]:
                    tops = sorted({round(ln.top, 1) for ln in cell})
                    pitches += [b - a for a, b in zip(tops, tops[1:])]
    if len(pitches) < ROW_LINES_MIN:
        return element["h_baris"], element["h_pad"]
    h_baris = round(min(units.H_BARIS_RANGE_MM[1], max(units.H_BARIS_RANGE_MM[0],
                                                      _mm(statistics.median(pitches)))), 2)
    for page in facts.pages:
        for bp in page:
            for course in bp.courses[:-1] if not facts.unruled else bp.courses:
                n = max([len({round(ln.top) for ln in cell}) for cell in course.cells] + [1])
                n = max(n, len({round(ln.top) for ln in course.en}) + (1 if facts.name is not None else 0))
                pads.append(_mm(course.bottom - course.top) - n * h_baris)
    h_pad = round(min(20.0, max(0.0, statistics.median(pads))), 2) if pads else element["h_pad"]
    return h_baris, h_pad


def _course_lines(facts: Facts, course: Course) -> int:
    n = max([len({round(ln.top) for ln in cell}) for cell in course.cells] + [1])
    return max(n, len({round(ln.top) for ln in course.en}) + (1 if facts.name is not None else 0))


def _sejajar(facts: Facts) -> bool:
    """A7: the two blocks' rows level (within SEJAJAR_TOL_MM) on SEJAJAR_SHARE of
    the pairs -- and, G-D3 (item 5), every block's lattice row one course: a row
    holding two courses in one block is independent row bounds."""
    pairs, level = 0, 0
    for page in facts.pages:
        if len(page) < 2:
            continue
        for a, b in zip(page[0].courses, page[1].courses):
            pairs += 1
            level += abs(a.top - b.top) <= SEJAJAR_TOL_MM * units.PT_PER_MM
    exact = facts.exact_rows and all(bp.exact for page in facts.pages for bp in page if bp.courses)
    return bool(pairs) and exact and level >= SEJAJAR_SHARE * pairs


def _row_floor(facts: Facts, h_baris: float, *, level: bool = False) -> tuple[float, float] | None:
    """G-D4 (item 9): `(h_baris_min, h_pad)` when the source's rows do not grow
    with their lines -- rows of the fewest lines as tall (within LINE_TOL_MM,
    rule-to-rule) as rows of more lines: the direct evidence the linear model
    `n x h_baris + h_pad` cannot show. With `level` (sejajar: a row is as tall as
    its tallest course), a row's line count is the most lines of any course
    level with it (SEJAJAR_TOL_MM) -- a one-line course beside a two-line one is
    no evidence (review-GD34 #1). Read per block (G-D9, review-GD8: pooling two
    blocks of different fixed row heights gave a blend neither block has):
    every block whose rows hold more than one line count must show the floor,
    and those floors must agree within LINE_TOL_MM -- one field sizes both
    blocks; else None. `h_baris_min` is the blocks' floor (median rows of the
    fewest lines, then the median across blocks), `h_pad` what the rows of the
    most lines are taller than their lines. Rows as in `_row_metrics`: exact
    rows only, a ruled block's last row left out (it may be stretched)."""
    if not facts.exact_rows:
        return None
    tol = SEJAJAR_TOL_MM * units.PT_PER_MM
    per_block: dict[int, dict[int, list[float]]] = {}
    for page in facts.pages:
        every = [c for bp in page for c in bp.courses]
        for b, bp in enumerate(page):
            heights = per_block.setdefault(b, {})
            for course in bp.courses[:-1] if not facts.unruled else bp.courses:
                n = _course_lines(facts, course)
                if level:
                    n = max([n] + [_course_lines(facts, o) for o in every if abs(o.top - course.top) <= tol])
                heights.setdefault(n, []).append(_mm(course.bottom - course.top))
    floors, pads = [], []
    for heights in per_block.values():
        if len(heights) < 2:
            continue      # one line count only: this block says nothing
        fewest, most = min(heights), max(heights)
        base = statistics.median(heights[fewest])
        if not any(abs(statistics.median(v) - base) <= LINE_TOL_MM for n, v in heights.items() if n != fewest):
            return None   # this block's rows grow with their lines
        floors.append(base)
        pads.append(statistics.median(h - most * h_baris for h in heights[most]))
    if not floors or max(floors) - min(floors) > LINE_TOL_MM:
        return None
    return round(statistics.median(floors), 2), round(min(20.0, max(0.0, statistics.median(pads))), 2)


def _cut_breaks(batas: dict, facts: Facts, h_baris_min: float) -> None:
    """G-D4: a full page whose last row is cut short by the page (shorter than
    h_baris_min, beyond LINE_TOL_MM) breaks where that row would end -- the
    engine never draws a row under h_baris_min, and batas_y at the cut row's
    bottom would hold one row fewer than the source. Only raised, never past
    the paper's own limit nor into what the page prints under the table
    (`content_below`, less BREAK_SLACK_MM; review-GD34 #2)."""
    for jenis, index in (("pertama", 0), ("lanjutan", 1)):
        if index + 1 >= len(facts.pages) or jenis not in batas:
            continue      # not a full page: the chain's last page ends where the rows run out
        lasts = [bp.courses[-1] for bp in facts.pages[index] if bp.courses]
        if not lasts or not any(_mm(c.bottom - c.top) < h_baris_min - LINE_TOL_MM for c in lasts):
            continue
        y = round(_mm(max(c.top for c in lasts)) + h_baris_min + BREAK_SLACK_MM, 1)
        if facts.page_limit_mm is not None:
            y = min(y, facts.page_limit_mm)
        below = facts.content_below.get(facts.pages[index][0].page)
        if below is not None:
            y = min(y, round(below - BREAK_SLACK_MM, 1))
        batas[jenis] = max(batas[jenis], y)


def _uneven_pages(facts: Facts) -> list[list[BlockPage]]:
    """The table pages whose two blocks hold a different number of courses (and
    at least one course): where a shared bottom would show."""
    return [page for page in facts.pages
            if len(page) == 2 and len(page[0].courses) != len(page[1].courses)
            and any(bp.courses for bp in page)]


def _bawah(facts: Facts) -> str | None:
    """G-D4 (item 10) / G-D8 (TP-R1): `rata` when on every table page whose two
    blocks hold a different number of courses their frames end level (within
    EDGE_TOL_PT) -- the shorter block drawn on down to the other's bottom --
    as the engine applies it on every page, sejajar or mandiri; a stepped page,
    or no page with uneven counts, says nothing (the engine's `sendiri`). Before
    G-D8 only the chain's last page was read, so a mandiri source whose full
    page shows the shared bottom and whose last page is even got none."""
    pages = _uneven_pages(facts)
    if not pages:
        return None
    level = all(abs(page[0].frame_end - page[1].frame_end) <= EDGE_TOL_PT for page in pages)
    return "rata" if level else None


def _stretched(facts: Facts) -> set[int]:
    """ids of the rows `rata` stretches: on each uneven page, the last course of
    the block holding fewer courses, when it has one."""
    out = set()
    for page in _uneven_pages(facts):
        short = min(page, key=lambda bp: len(bp.courses))
        if short.courses:
            out.add(id(short.courses[-1]))
    return out


ZONE_REACH_MM = 6.0      # unruled: a full-width rule this close above/below the header bounds it
RULE_REACH_MM = 20.0     # unruled: the last column reaches the header rules' end when this close


def _zone(facts: Facts) -> dict | None:
    """Unruled tables: the header zone of each page type from full-width rules
    just above and below the header text, as (y, h) mm; the BlockPages are moved
    onto it too. None when the head page has no such pair."""
    out = {}
    for jenis, page in (("pertama", facts.pages[0]),
                        ("lanjutan", facts.pages[1] if len(facts.pages) > 1 else None)):
        if not page or page[0].header_top is None:
            continue
        rules = [r for r in facts.rules.get(page[0].page, []) if r.get("dir") == "h" or r["h"] <= r["w"]]
        x0, x1 = page[0].x0, page[-1].x1
        texts = [ln for cell in (facts.pages[0][0].cells if jenis == "pertama" else []) for ln in cell.lines]
        text_top = min((ln.top for ln in texts), default=page[0].header_top)
        text_bottom = page[0].header_bottom
        body = min((c.top for bp in page for c in bp.courses), default=text_bottom)
        reach = ZONE_REACH_MM * units.PT_PER_MM
        above = [r["y"] for r in rules if text_top - reach <= r["y"] <= text_top
                 and _covered([r], True, r["y"], x0, x1) >= COVER_SHARE]
        below = [r["y"] for r in rules if text_top < r["y"] <= body + 1
                 and _covered([r], True, r["y"], x0, x1) >= COVER_SHARE]
        if not above or not below:
            continue
        top, bottom = max(above), min(below)
        ends = [r["x"] + r["w"] for r in rules
               if abs(r["y"] - top) < SAME_LINE_PT or abs(r["y"] - bottom) < SAME_LINE_PT]
        if jenis == "pertama" and ends:
            out["x1"] = max(ends)
        for bp in page:
            bp.header_top, bp.header_bottom = top, bottom
            if jenis == "pertama":
                for cell in bp.cells:
                    if cell.level != "anak":
                        cell.top = top
                    if cell.level != "induk":
                        cell.bottom = bottom
        out[jenis] = (round(_mm(top), 1), round(_mm(bottom - top), 1))
    return out if "pertama" in out else None


def _h_induk(facts: Facts, induk: list[dict]) -> float:
    """h_header_induk: header top to the rule under a parent cell's bottom, or
    to the midpoint between the parent's text and its children's (A3c), taken
    as the MAX across every parent -- one h_header_induk sizes every parent's
    row, so a smaller value would clip whichever parent is tallest."""
    block = facts.pages[0][0]
    rules = facts.rules.get(block.page, [])
    top = block.header_top
    heights = []
    for parent in (c for c in block.cells if c.level == "induk"):
        if _covered(rules, True, parent.bottom, parent.x0, parent.x1) >= COVER_SHARE:
            heights.append(_mm(parent.bottom - top))
            continue
        kids = [c for c in block.cells if c.level == "anak" and parent.dari <= c.dari <= parent.sampai]
        low = max((ln.bottom for ln in parent.lines), default=parent.bottom)
        high = min((ln.top for c in kids for ln in c.lines), default=low)
        heights.append(_mm((low + high) / 2 - top))
    return round(max(heights), 1) if heights else 0.0
