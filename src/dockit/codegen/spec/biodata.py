"""Label / ":" / value rows -> `biodata@1` components.

A group is a column of free-standing ':' runs sharing one x. Each colon's
row needs a label run to its left and a value run to its right on the
same baseline; an italic run under the label is its EN label, italic
runs under the value are its EN value (wrapped over several lines in the
source, joined here and re-wrapped by the engine's `MultiCell` at
`w_isi`). `w_isi` is the widest value or EN line plus the two cell
margins, so the engine breaks the EN text where the source did.

A group whose labels or values do not share an x is not clean: those
rows stay as primitives, with a warning, and a group left with fewer
than two clean rows is dropped altogether -- a wrong component is worse
than none. Nothing here raises; every degradation (a row skipped, an
italic line that could not be attached, a clamp, a literal or font
substitution) is a warning.

Geometry follows `PdfSpecEngine::biodata()`: label and value are
`Cell(3.6)` at the row's `y`, the EN label a `Cell(3.2)` at `y + 4.2`,
the EN value a `MultiCell(w_isi, 2.8)` at `y + en_offset` (default 4.2).
`bottom()` mirrors `ukurBiodata()` for Task 7's pagination.

Values from the PDF are literal strings: a recipe reused for another
student would print them unchanged until F3 maps them to placeholders,
which is said once per element in a warning.
"""

from collections import Counter

from .. import fit
from . import text, units

TOL_PT = 4.0          # x agreement within a column (pt)
LINE_TOL_PT = 1.5     # same line: baselines this close (pt)
EN_BELOW_PT = 20.0    # an EN line starts at most this far under the line above it

# PdfSpecEngine::biodata() cell heights and offsets, in mm.
LABEL_H_MM = 3.6
LABEL_EN_BOTTOM_MM = 7.4     # 4.2 offset + Cell(3.2)
EN_LINE_MM = 2.8
EN_OFFSET_DEFAULT = 4.2
EN_OFFSET_TOL = 0.2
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
    elements: list[dict] = []
    consumed: set[int] = set()
    for cluster in clusters:
        where = f"biodata: colon column at x {units.mm(cluster[0]['x'])}mm"
        rows = []
        for colon in cluster:
            line = [r for r in runs if r is not colon and _same_line(r, colon)]
            labels = [r for r in line if r["x"] + r["w"] <= colon["x"] + 0.5 and not _italic(r)]
            label = max(labels, key=lambda r: r["x"], default=None)
            cutoff = _next_label_x(colon, line, clusters)
            values = sorted([r for r in line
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
        tops = sorted(row["label"]["y"] for row in rows)
        element, used = _element(ident, clean, tops, runs, warnings)
        consumed |= used
        elements.append(element)
        warnings.append(LITERAL_WARNING)
        warnings.append(f"biodata: {ident} recognised at x {element['x_label']}mm "
                        f"({len(clean)} rows)")
    for element in elements:
        _report_unattached(element, runs, consumed, warnings)
    return elements, consumed


def _next_label_x(colon: dict, line: list[dict], clusters: list[list[dict]]) -> float:
    """Where the next group's label starts on this line -- the value of
    this row stops there (the right-hand biodata column)."""
    cutoff = float("inf")
    for other in clusters:
        for right in other:
            if right["x"] <= colon["x"] + TOL_PT or not _same_line(right, colon):
                continue
            between = [r for r in line if colon["x"] < r["x"]
                       and r["x"] + r["w"] <= right["x"] + 0.5 and not _italic(r)]
            label = max(between, key=lambda r: r["x"], default=None)
            cutoff = min(cutoff, label["x"] if label else right["x"])
    return cutoff


def _en_below(anchor: dict, runs: list[dict], stop: float) -> list[dict]:
    """Italic runs under `anchor` at its x, top to bottom, each within
    EN_BELOW_PT of the line above it (so a wrapped EN value chains) and
    above `stop` (the next row's label top)."""
    candidates = sorted([r for r in runs if _italic(r)
                         and abs(r["x"] - anchor["x"]) <= TOL_PT
                         and anchor["y"] + 1.0 < r["y"] < stop],
                        key=lambda r: r["y"])
    out: list[dict] = []
    for run in candidates:
        if run["y"] - (out[-1] if out else anchor)["y"] >= EN_BELOW_PT:
            break
        out.append(run)
    return out


def _element(ident: str, rows: list[dict], tops: list[float], runs: list[dict],
             warnings: list[str]) -> tuple[dict, set[int]]:
    consumed: set[int] = set()
    faces = Counter(_face(row["label"]) for row in rows)
    label_face = faces.most_common(1)[0][0]
    if label_face[1]:
        warnings.append(f"{ident}: labels are {label_face[1]!r} in the source; "
                        "biodata@1 draws labels regular")
    font_label, warning = units.font(label_face[0], "", label_face[2])
    if warning:
        warnings.append(warning)
    en_runs, baris, widths = [], [], []
    for row in rows:
        label, colon, values = row["label"], row["colon"], row["values"]
        later = [top for top in tops if top > label["y"] + 1.0]
        stop = min(later) - 0.5 if later else float("inf")
        label_en = _en_below(label, runs, stop)[:1]
        value_en = _en_below(values[0], runs, stop)
        size = float(label["size"])
        y = units.cell_top(_base(label), LABEL_H_MM, size)
        if y < 0.0:
            warnings.append(f"{ident}: row y {y}mm -> 0.0mm (off the top edge)")
            y = 0.0
        item = {"y": y, "label": _literal(label["text"].strip(), warnings)}
        if label_en:
            item["label_en"] = _joined(label_en, warnings)
        item["isi"] = _joined(values, warnings)
        if value_en:
            item["isi_en"] = _joined(value_en, warnings)
            en = value_en[0]
            y_en = units.cell_top(_base(en), EN_LINE_MM, en["size"])
            offset = round(y_en - y, 1)
            if abs(offset - EN_OFFSET_DEFAULT) > EN_OFFSET_TOL:
                item["en_offset"] = _clamped(offset, *EN_OFFSET_RANGE,
                                             f"{ident}: en_offset", warnings)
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
        baris.append(item)
        widths.append(values[-1]["x"] + values[-1]["w"] - values[0]["x"])
        widths += [r["w"] for r in value_en]
        en_runs += label_en + value_en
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
        "w_isi": round(units.mm(max(widths)) + 2 * units.CMARGIN_MM, 1),
        "font_label": font_label,
    }
    if en_runs:
        en_face = Counter(_face(r) for r in en_runs).most_common(1)[0][0]
        element["font_en"], warning = units.font(*en_face)
        if warning:
            warnings.append(warning)
        # The engine's default is blue (#0066ff): a black EN line has to be
        # said explicitly or it would come out blue.
        tint = Counter(units.colour(r.get("color")) for r in en_runs).most_common(1)[0][0]
        element["warna_en"] = tint or "#000000"
    element["baris"] = baris
    return element, consumed


def _report_unattached(element: dict, runs: list[dict], consumed: set[int],
                       warnings: list[str]) -> None:
    """An italic run inside the element's box that no row took (a second
    EN label line, an EN line at an x no row has) stays a teks -- said so."""
    ident = element["id"]
    rows = element["baris"]
    x0 = (element["x_label"] + units.CMARGIN_MM - TOL_PT / units.PT_PER_MM) * units.PT_PER_MM
    x1 = (element["x_isi"] + element["w_isi"]) * units.PT_PER_MM + TOL_PT
    y0 = rows[0]["y"] * units.PT_PER_MM
    y1 = rows[-1]["y"] * units.PT_PER_MM + LABEL_H_MM * units.PT_PER_MM + EN_BELOW_PT
    for run in runs:
        if id(run) in consumed or not _italic(run):
            continue
        if x0 <= run["x"] <= x1 and y0 <= run["y"] <= y1:
            warnings.append(f"{ident}: italic line {run['text'].strip()[:30]!r} at y "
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
            low = max(low, row["y"] + LABEL_EN_BOTTOM_MM)
        if row.get("isi_en"):
            lines = _en_lines(row["isi_en"], font_en, element["w_isi"])
            low = max(low, row["y"] + row.get("en_offset", EN_OFFSET_DEFAULT)
                      + lines * EN_LINE_MM)
    return round(low, 1)
