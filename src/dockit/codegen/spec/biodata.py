"""Label / ":" / value rows -> `biodata@1` components.

A group is a column of free-standing ':' runs sharing one x. Each colon's
row needs a label run to its left and a value run to its right on the
same baseline; an italic run under the label is its EN label, italic
runs under the value are its EN value (wrapped over several lines in the
source, joined here and re-wrapped by the engine's `MultiCell` at
`w_isi`). `w_isi` is the widest EN line *as Arial-I measures it*, rounded
UP to 0.1 mm, plus the two cell margins, so the engine breaks the EN
text where the source did -- the value's own width is not in it (`Cell`
never clips the value, and a wide value would merge the EN lines). The
re-wrap is then checked line for line against the source and any
difference is reported.

A group whose labels or values do not share an x is not clean: those
rows stay as primitives, with a warning, and a group left with fewer
than two clean rows is dropped altogether -- a wrong component is worse
than none. Nothing here raises; every degradation (a row skipped, a run
inside the element's box that no row took, a clamp, a literal or font
substitution) is a warning.

Geometry follows `PdfSpecEngine::biodata()`: label and value are
`Cell(3.6)` at the row's `y`, the EN label a `Cell(3.2)` at `y + 4.2`
(v2 `en_offset_label` when the source's sits elsewhere by more than
LABEL_EN_TOL_MM -- still reported for v1), the EN value a
`MultiCell(w_isi, 2.8)` at `y + en_offset` (default 4.2). `bottom()`
mirrors `ukurBiodata()` for Task 7's pagination.

Values from the PDF are literal strings: a recipe reused for another
student would print them unchanged until F3 maps them to placeholders,
which is said once per element in a warning.
"""

import itertools
import math
import statistics
from collections import Counter

from .. import fit
from . import mk2, text, units

TOL_PT = 4.0          # x agreement within a column (pt)
LINE_TOL_PT = 1.5     # same line: baselines this close (pt)
EN_BELOW_PT = 20.0    # the first EN line starts at most this far under its row
EN_CHAIN_FACTOR = 1.5  # a further EN line at most 1.5 x the size of the one above

# PdfSpecEngine::biodata() cell heights and offsets, in mm.
LABEL_H_MM = 3.6
LABEL_EN_H_MM = 3.2
LABEL_EN_OFFSET_MM = 4.2     # fixed in the engine
LABEL_EN_TOL_MM = 0.5
EN_LINE_MM = 2.8
EN_OFFSET_DEFAULT = 4.2
EN_OFFSET_TOL = 0.2
W_EPS_MM = 0.05              # keeps a width that lands on a 0.1 boundary inside the room
# Validator ranges (PdfSpecValidator::cekNilai): `kecil` 0-20, `ukuran_font` 4-40.
EN_OFFSET_RANGE = (0.0, 20.0)
SIZE_RANGE = (units.MIN_FONT, units.MAX_FONT)

# Recipe family -> fpdf2 core name, for measuring the EN wrap like the engine.
FPDF_FAMILY = {"Arial": "helvetica", "Times": "times", "Courier": "courier"}

LITERAL_WARNING = "biodata: nilai literal dari sumber; F3 harus memetakan ke placeholder"


def _base(run: dict) -> float:
    return run.get("baseline") or run["y"] + 0.8 * run["h"]


def _same_line(a: dict, b: dict) -> bool:
    return abs(_base(a) - _base(b)) <= LINE_TOL_PT


def _italic(run: dict) -> bool:
    return "I" in (run.get("style") or "").upper()


def _face(run: dict) -> tuple:
    return (run["family"], run["style"], round(float(run["size"]), 1))


def _right(run: dict) -> float:
    return run["x"] + run["w"]


def _clusters(colons: list[dict]) -> list[list[dict]]:
    """Colons grouped by x (within TOL_PT), left to right, each top to bottom."""
    out: list[list[dict]] = []
    for colon in sorted(colons, key=lambda r: r["x"]):
        if out and abs(colon["x"] - out[-1][0]["x"]) <= TOL_PT:
            out[-1].append(colon)
        else:
            out.append([colon])
    return [sorted(group, key=lambda r: r["y"]) for group in out]


def _literal(value: str, warnings: list[str]) -> str:
    clean, warning = units.literal(value)
    if warning:
        warnings.append(warning)
    return clean


def _joined(runs: list[dict], warnings: list[str]) -> str:
    return _literal(" ".join(r["text"].strip() for r in runs if r["text"].strip()), warnings)


def _clamped(value: float, low: float, high: float, name: str, warnings: list[str]) -> float:
    clamped = min(max(value, low), high)
    if clamped != value:
        warnings.append(f"{name} {value} -> {clamped} (recipe v1 range {low:g}-{high:g})")
    return clamped


def _ident(index: int, taken: set[str] | None, warnings: list[str]) -> str:
    base = f"biodata_{index}"
    name, suffix = base, 2
    while taken is not None and name in taken:
        name = f"{base}_{suffix}"
        suffix += 1
    if name != base:
        warnings.append(f"biodata: id {base!r} already used -> {name!r}")
    if taken is not None:
        taken.add(name)
    return name


# ---------- what each colon has beside it ----------

def _analyse(runs: list[dict], clusters: list[list[dict]]) -> dict[int, dict]:
    """Per colon: its line, the first chunk after it (its value, as far
    as this pass can tell) and its label.

    A label is the nearest non-italic run ending left of the colon on its
    line that is NOT the value of a colon further left on the same line
    (the left column's value is not the right column's label). When that
    leaves a colon without a label, a run at its column's modal label x
    is accepted after all: the left column's own value chunk can be
    empty and the right column's label the first thing after its colon.
    """
    info: dict[int, dict] = {}
    colons = [colon for cluster in clusters for colon in cluster]
    for colon in colons:
        line = [r for r in runs if r is not colon and _same_line(r, colon)]
        after = sorted([r for r in line if r["x"] >= colon["x"] + colon["w"] - 0.5],
                       key=lambda r: r["x"])
        info[id(colon)] = {"line": line,
                           "after": {id(r) for r in text.chunks(after)[0]} if after else set()}
    for colon in colons:
        entry = info[id(colon)]
        claimed, left_edge = set(), float("-inf")
        for other in colons:
            if other is not colon and other["x"] < colon["x"] and _same_line(other, colon):
                claimed |= info[id(other)]["after"]
                left_edge = max(left_edge, _right(other))
        entry["claimed"] = claimed
        # a label lies between the previous colon on the line and this one:
        # the left column's label is not a candidate for the right column
        plain = [r for r in entry["line"] if _right(r) <= colon["x"] + 0.5
                 and r["x"] > left_edge - 0.5 and not _italic(r) and id(r) not in claimed]
        entry["label"] = max(plain, key=lambda r: r["x"], default=None)
    for cluster in clusters:
        modes = Counter(round(info[id(c)]["label"]["x"]) for c in cluster if info[id(c)]["label"])
        mode = modes.most_common(1)[0][0] if modes else None
        for colon in cluster:
            entry = info[id(colon)]
            if entry["label"] is None and mode is not None:
                fallback = [r for r in entry["line"] if id(r) in entry["claimed"]
                            and not _italic(r) and _right(r) <= colon["x"] + 0.5
                            and abs(r["x"] - mode) <= TOL_PT]
                entry["label"] = max(fallback, key=lambda r: r["x"], default=None)
    return info


def _next_label_x(colon: dict, info: dict[int, dict], clusters: list[list[dict]]) -> float:
    """Where the next group's row starts on this line -- the value of this
    row stops there (the right-hand biodata column): at that colon's
    label, or at the colon itself when it has none."""
    cutoff = float("inf")
    for other in clusters:
        for right in other:
            if right["x"] <= colon["x"] + TOL_PT or not _same_line(right, colon):
                continue
            label = info[id(right)]["label"]
            if label is not None and label["x"] > colon["x"]:
                cutoff = min(cutoff, label["x"])
            else:
                cutoff = min(cutoff, right["x"])
    return cutoff


# ---------- detection ----------

def detect(runs: list[dict], *, warnings: list[str],
           taken: set[str] | None = None) -> tuple[list[dict], set[int]]:
    """`(biodata elements, ids of the runs they consumed)`.

    Elements are ordered left to right and numbered `biodata_1`, `_2`,
    ...; `taken` (ids already in the recipe) makes them unique across
    calls. Each element has no `y` of its own: every `baris.y` is
    absolute mm, as the engine adds them to a base of 0 on `pertama`.
    """
    clusters = _clusters([r for r in runs if (r.get("text") or "").strip() == ":"])
    info = _analyse(runs, clusters)
    elements: list[dict] = []
    boxes: list[tuple] = []
    consumed: set[int] = set()
    for cluster in clusters:
        where = f"biodata: colon column at x {units.mm(cluster[0]['x'])}mm"
        rows = []
        for colon in cluster:
            entry = info[id(colon)]
            label = entry["label"]
            cutoff = _next_label_x(colon, info, clusters)
            values = sorted([r for r in entry["line"]
                             if colon["x"] + colon["w"] - 0.5 <= r["x"] < cutoff],
                            key=lambda r: r["x"])
            if label is None or not values:
                warnings.append(f"{where}: ':' at y {units.mm(colon['y'])}mm has "
                                "no label/value beside it; kept as teks")
                continue
            # The value is the first stretch of type after the colon; a
            # column gap ends it (the next group's EN label can share the line).
            rows.append({"colon": colon, "label": label, "values": text.chunks(values)[0]})
        if len(rows) < 2:
            warnings.append(f"{where} has {len(rows)} row(s), fewer than 2; kept as teks")
            continue
        label_x = Counter(round(row["label"]["x"]) for row in rows).most_common(1)[0][0]
        value_x = Counter(round(row["values"][0]["x"]) for row in rows).most_common(1)[0][0]
        clean = [row for row in rows if abs(row["label"]["x"] - label_x) <= TOL_PT
                 and abs(row["values"][0]["x"] - value_x) <= TOL_PT]
        if len(clean) < len(rows):
            skipped = ", ".join(repr(row["label"]["text"].strip()[:30])
                                for row in rows if row not in clean)
            warnings.append(f"{where}: {len(rows) - len(clean)} row(s) out of column "
                            f"({skipped}); kept as teks")
        if len(clean) < 2:
            warnings.append(f"{where} has {len(clean)} clean row(s), fewer than 2; kept as teks")
            continue
        ident = _ident(len(elements) + 1, taken, warnings)
        element, used, box = _element(ident, clean, cluster, runs, warnings)
        consumed |= used
        elements.append(element)
        boxes.append(box)
        warnings.append(LITERAL_WARNING)
        warnings.append(f"biodata: {ident} recognised at x {element['x_label']}mm "
                        f"({len(clean)} rows)")
    for element, box in zip(elements, boxes):
        _report_unattached(element, box, runs, consumed, warnings)
    return elements, consumed


def _en_below(anchor: dict, runs: list[dict], stop: float) -> list[dict]:
    """Italic runs under `anchor` at its x, top to bottom: the first within
    EN_BELOW_PT of the anchor, each further one within 1.5 x the size of
    the line above it (a wrapped EN value chains, another block's italic
    does not), all above `stop` -- the next row's top, the last row's
    pitch, or the first non-italic run under the anchor, whichever comes
    first."""
    below = [r for r in runs if abs(r["x"] - anchor["x"]) <= TOL_PT
             and r["y"] > anchor["y"] + 1.0]
    stop = min([stop] + [r["y"] for r in below if not _italic(r)])
    out: list[dict] = []
    for run in sorted((r for r in below if _italic(r) and r["y"] < stop), key=lambda r: r["y"]):
        previous = out[-1] if out else None
        limit = EN_CHAIN_FACTOR * float(previous["size"]) if previous else EN_BELOW_PT
        if run["y"] - (previous or anchor)["y"] >= limit:
            break
        out.append(run)
    return out


def _ceil_mm(width_pt: float) -> float:
    """A `w_isi` whose `MultiCell` room (w - 2 cMargin) holds `width_pt`:
    rounded UP to 0.1 mm, with a hair of slack for a width that lands on
    the boundary."""
    return math.ceil((width_pt / units.PT_PER_MM + 2 * units.CMARGIN_MM + W_EPS_MM)
                     * 10 - 1e-9) / 10


def _en_width(run: dict, font_en: list, ident: str, warnings: list[str]) -> float:
    """An EN line's width as the engine will set it (fpdf2 carries FPDF's
    core-font metrics); the source width when a core font cannot carry
    the text at all."""
    value = run["text"].strip()
    if fit.measurable(value):
        return fit.width(value, FPDF_FAMILY.get(font_en[0], "helvetica"),
                         font_en[1], float(font_en[2]))
    warnings.append(f"{ident}: EN line {value[:30]!r} not measurable in a core font; "
                    "source width used")
    return float(run["w"])


def _element(ident: str, rows: list[dict], cluster: list[dict], runs: list[dict],
             warnings: list[str]) -> tuple[dict, set[int], tuple]:
    consumed: set[int] = set()
    tops = [colon["y"] for colon in cluster]
    pitch = statistics.median(b - a for a, b in itertools.pairwise(tops))
    faces = Counter(_face(row["label"]) for row in rows)
    label_face = faces.most_common(1)[0][0]
    # F4b amendment C1: the labels' own style (recipe v2 `gaya_label`), per row
    # where a row differs from the block's modal one
    gaya = _gaya(label_face[1], warnings)
    font_label, warning = units.font(label_face[0], "", label_face[2])
    if warning:
        warnings.append(warning)

    # Pass 1: what each row owns. EN lines are bounded by the next colon
    # of the column (labelled or not), the column's pitch after the last.
    parsed = []
    for row in rows:
        colon = row["colon"]
        later = [top for top in tops if top > colon["y"] + 1.0]
        stop = min(later) - 0.5 if later else colon["y"] + pitch
        parsed.append(dict(row, label_en=_en_below(row["label"], runs, stop)[:1],
                           value_en=_en_below(row["values"][0], runs, stop)))

    # Pass 2: the EN face, then w_isi from the EN lines measured in it.
    en_runs = [r for row in parsed for r in row["label_en"] + row["value_en"]]
    font_en = None
    if en_runs:
        en_face = Counter(_face(r) for r in en_runs).most_common(1)[0][0]
        font_en, warning = units.font(*en_face)
        if warning:
            warnings.append(warning)
    en_lines = [r for row in parsed for r in row["value_en"]]
    if en_lines:
        widths = [_en_width(r, font_en, ident, warnings) for r in en_lines]
    else:
        widths = [_right(row["values"][-1]) - row["values"][0]["x"] for row in parsed]
    w_isi = _ceil_mm(max(widths))
    room = w_isi * units.PT_PER_MM - 2 * fit.PAD

    # F4b amendment C2: the values' colour (recipe v2 `warna_isi`), per row where it differs;
    # F4c: the labels' colour (`warna_label`, one per element in SKEMA-v2 -- it also draws ':')
    value_tint = Counter(_tint(row["values"]) for row in parsed).most_common(1)[0][0]
    label_tint = _tint([row["label"] for row in parsed])

    # Pass 3: the rows.
    baris = []
    for number, row in enumerate(parsed, 1):
        label, colon, values = row["label"], row["colon"], row["values"]
        label_en, value_en = row["label_en"], row["value_en"]
        size = float(label["size"])
        y = units.cell_top(_base(label), LABEL_H_MM, size)
        if y < 0.0:
            warnings.append(f"{ident}: row y {y}mm -> 0.0mm (off the top edge)")
            y = 0.0
        item = {"y": y, "label": _literal(label["text"].strip(), warnings)}
        if label_en:
            item["label_en"] = _joined(label_en, warnings)
            en = label_en[0]
            offset = round(units.cell_top(_base(en), LABEL_EN_H_MM, en["size"]) - y, 1)
            if abs(offset - LABEL_EN_OFFSET_MM) > LABEL_EN_TOL_MM:
                warnings.append(f"{ident}: label_en {item['label_en'][:30]!r} sits {offset}mm "
                                f"under its row (default {LABEL_EN_OFFSET_MM}mm); recipe v2 draws it "
                                "there (en_offset_label)")
                # G-D5 (G0 item 7): recipe v2 draws it where the source did
                item["en_offset_label"] = _clamped(offset, *EN_OFFSET_RANGE,
                                                   f"{ident}: en_offset_label", warnings)
        item["isi"] = _joined(values, warnings)
        if value_en:
            item["isi_en"] = _joined(value_en, warnings)
            en = value_en[0]
            y_en = units.cell_top(_base(en), EN_LINE_MM, en["size"])
            offset = round(y_en - y, 1)
            if abs(offset - EN_OFFSET_DEFAULT) > EN_OFFSET_TOL:
                item["en_offset"] = _clamped(offset, *EN_OFFSET_RANGE,
                                             f"{ident}: en_offset", warnings)
            source = [r["text"].strip() for r in value_en]
            if all(fit.measurable(line) for line in source):
                wrapped = fit.wrap(" ".join(source), FPDF_FAMILY.get(font_en[0], "helvetica"),
                                   font_en[1], float(font_en[2]), room)
                if wrapped != source:
                    warnings.append(f"biodata {ident}: baris EN terbungkus berbeda dari "
                                    f"sumber (baris {number})")
        value_face = _face(values[0])
        if len({_face(r) for r in values}) > 1:
            warnings.append(f"{ident}: value {item['isi'][:30]!r} mixes faces; "
                            "the first piece's face is used")
        if value_face != (label_face[0], "", label_face[2]):
            item["font_isi"], warning = units.font(*value_face)
            if warning:
                warnings.append(warning)
        if round(size, 1) != font_label[2]:
            item["size_label"] = _clamped(round(size, 1), *SIZE_RANGE,
                                          f"{ident}: size_label", warnings)
        row_gaya = _gaya(label["style"], warnings)
        if row_gaya != gaya:
            item["gaya_label"] = row_gaya
        row_warna = _tint(values)
        mixed = {c for r in values for _t, c in (r.get("piece_color") or ()) if c is not None}
        if len(mixed) > 1:
            warnings.append(f"{ident}: value {item['isi'][:30]!r} mixes colours; "
                            f"{row_warna or '#000000'} used")
        if row_warna != value_tint:
            item["warna_isi"] = row_warna or "#000000"
        baris.append(item)
        for run in [label, colon, *values, *label_en, *value_en]:
            consumed.add(id(run))

    def x_of(run: dict, name: str) -> float:
        x = units.mm(run["x"]) - units.CMARGIN_MM
        if x < 0.0:
            warnings.append(f"{ident}: {name} {x}mm -> 0.0mm (off the left edge)")
            x = 0.0
        return x

    first = rows[0]
    element = {
        "tipe": "biodata", "komponen": "biodata@1", "id": ident,
        "x_label": x_of(first["label"], "x_label"),
        "x_titik": x_of(first["colon"], "x_titik"),
        "x_isi": x_of(first["values"][0], "x_isi"),
        "w_isi": w_isi,
        "font_label": font_label,
    }
    if gaya:
        element["gaya_label"] = gaya
    if label_tint:
        element["warna_label"] = label_tint
    if value_tint:      # `_tint` is None for black
        element["warna_isi"] = value_tint
    if en_runs:
        element["font_en"] = font_en
        # The engine's default is blue (#0066ff): a black EN line has to be
        # said explicitly or it would come out blue.
        tint = Counter(units.colour(text.colour_of(r)) for r in en_runs).most_common(1)[0][0]
        element["warna_en"] = tint or "#000000"
    element["baris"] = baris
    # The element's box in source points: labels to the widest value or EN
    # line, first colon to one row pitch (plus a row) under the last colon.
    owned = [r for row in parsed for r in [row["label"], *row["values"], *row["label_en"],
                                            *row["value_en"]]]
    box = (min(r["x"] for r in owned) - TOL_PT, max(_right(r) for r in owned) + TOL_PT,
           tops[0] - 1.0, tops[-1] + pitch + LABEL_H_MM * units.PT_PER_MM)
    return element, consumed, box


def _gaya(style: str, warnings: list[str]) -> str:
    """A label's style in the recipe's style set (`gaya_label`); a style
    outside it is normalised with a warning, as every `units.font` call
    here reports. Only the style is read (the family and size are
    `font_label`'s, reported there)."""
    face, warning = units.font("helvetica", style, 9.0)
    if warning:
        warnings.append(f"biodata: gaya_label: {warning}")
    return face[1]


def _tint(runs: list[dict]) -> str | None:
    """The modal colour of some runs as `#rrggbb`, None for black (C: every
    channel <= 24/255 is black)."""
    tint = Counter(units.colour(text.colour_of(r)) for r in runs).most_common(1)[0][0] if runs else None
    return None if tint is None or _black(tint) else tint


def _black(tint: str) -> bool:
    return mk2.is_black(tint)


def _report_unattached(element: dict, box: tuple, runs: list[dict], consumed: set[int],
                       warnings: list[str]) -> None:
    """A run inside the element's box that no row took (a second EN label
    line, a 'Prodi:' row with its colon glued to the label, a value's
    second line) stays a teks -- said so, with where it is."""
    x0, x1, y0, y1 = box
    for run in runs:
        if id(run) in consumed:
            continue
        if x0 <= run["x"] <= x1 and y0 <= run["y"] <= y1:
            warnings.append(f"{element['id']}: run {run['text'].strip()[:30]!r} at y "
                            f"{units.mm(run['y'])}mm not attached; kept as teks")


# ---------- measurement ----------

def _en_lines(value: str, font_en: list, w_isi: float) -> int:
    """How many lines the engine's `MultiCell(w_isi, 2.8)` takes for an EN
    value: FPDF's greedy fill on `w_isi - 2 * cMargin`, per newline."""
    family = FPDF_FAMILY.get(font_en[0], "helvetica")
    room = w_isi * units.PT_PER_MM - 2 * fit.PAD
    total = 0
    for part in value.split("\n"):
        if part and fit.measurable(part):
            total += len(fit.wrap(part, family, font_en[1], float(font_en[2]), room))
        else:
            total += 1
    return total


def bottom(element: dict) -> float:
    """The element's lowest edge (mm, the frame its rows' `y` are in),
    as `PdfSpecEngine::ukurBiodata()` measures it: a row ends at
    y + 3.6, at y + 7.4 with an EN label, or under its wrapped EN value."""
    font_label = element.get("font_label") or ["Arial", "", 9.0]
    font_en = element.get("font_en") or [font_label[0], "I", 8.0]
    low = 0.0
    for row in element["baris"]:
        low = max(low, row["y"] + LABEL_H_MM)
        if row.get("label_en"):
            low = max(low, row["y"] + row.get("en_offset_label", LABEL_EN_OFFSET_MM) + LABEL_EN_H_MM)
        if row.get("isi_en"):
            lines = _en_lines(row["isi_en"], font_en, element["w_isi"])
            low = max(low, row["y"] + row.get("en_offset", EN_OFFSET_DEFAULT)
                      + lines * EN_LINE_MM)
    return round(low, 1)
