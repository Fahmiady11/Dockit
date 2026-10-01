"""A ruled legend -> `tabel_daftar@1` (recipe v2, F4b §4.6).

A transcript's grade scale and graduation-predicate legend print SIAKAD
data (the scale of the student's curriculum, the predicates of the
study program), not text of their own. When `--jenis` has a vocabulary
with `daftar` sources, a ruled legend whose every column header maps to
one source's columns becomes `tabel_daftar`: `isi` is that column's
placeholder (`{nhuruf}`, `{batasbawah} - {batasatas}` ...), the rows the
source printed go to the sample under the source's name, so the gate
still renders the PDF's own text.

A legend is left to the old path (`tabel_keterangan` or primitives,
unchanged) when any column maps to no source, when the header maps to
two sources, or when a range column's cells are not all ranges.

The table is the docpack's own lattice (`tables/<id>.bbox.json`); a
`duplicate_header` table whose halves repeat the same header is one
element with `bagi` 2. Empty trailing cells in the last half are allowed
(they are where the source ran out of rows).
"""

import math
import re

from .. import ops
from . import kosakata as vocab
from . import mk2, tabel, units

RANGE = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)(\s*(?:-|–|—|s\.?\s?d\.?|sampai)\s*)(-?\d+(?:[.,]\d+)?)\s*$",
                   re.IGNORECASE)
H_BARIS_RANGE = units.H_BARIS_RANGE_MM


def _text(cell) -> str:
    return " ".join(tabel._text(record) for record in tabel._lines(cell)).strip()


def _parts(entry, rows: list[list]) -> list[list[int]]:
    """Column groups: two when a `duplicate_header` table repeats its
    header on both halves, else one."""
    ncols = len(rows[0])
    if entry.get("suspect") == "duplicate_header" and ncols % 2 == 0:
        half = ncols // 2
        left = [vocab.normalise(_text(c)) for c in rows[0][:half]]
        right = [vocab.normalise(_text(c)) for c in rows[0][half:]]
        if left == right:
            return [list(range(half)), list(range(half, ncols))]
    return [list(range(ncols))]


def _column_isi(spec: dict, cells: list[str]) -> tuple[str, str | None] | None:
    """A matched column's `isi` and the separator of a range column (as the
    source wrote it), or None when a range column holds anything but ranges."""
    if not spec.get("rentang"):
        return spec["isi"], None
    filled = [c for c in cells if c]
    matches = [RANGE.match(c) for c in filled]
    if not filled or not all(matches):
        return None
    separator = matches[0].group(2)
    return spec["isi"].replace("{pisah}", separator), separator


def match(headers: list[str], columns: list[list[str]], kosakata) -> tuple[str, list[str]] | None:
    """`(sumber, isi per column)` when every column header maps to one
    and the same source (and range columns hold only ranges), else None."""
    found = []
    for sumber, source in kosakata.daftar.items():
        isi = []
        for header, cells in zip(headers, columns):
            words = vocab.candidates([header])
            hit = None
            for spec in source["kolom"]:
                if any(vocab.normalise(s) in words for s in spec["sinonim"]):
                    hit = _column_isi(spec, cells)
                    if hit is not None:
                        break
            if hit is None:
                break
            isi.append(hit[0])
        if len(isi) == len(headers):
            found.append((sumber, isi))
    return found[0] if len(found) == 1 else None


def _row_values(isi: str, text: str, kunci: list[str]) -> dict:
    """The source's own values for the keys `isi` names (text as printed)."""
    names = re.findall(r"\{([a-z0-9_]+)\}", isi)
    if len(names) == 2:
        m = RANGE.match(text)
        if m:
            return {names[0]: m.group(1), names[1]: m.group(3)}
    return {names[0]: text} if names else {}


def build(entry: dict, cells, rules: list[dict], *, kosakata, warnings: list[str],
          taken: set[str]) -> tuple[dict, str, list[dict], set[int]] | None:
    """`(element, sumber, sample rows, id(rule) owned)` or None (old path)."""
    if kosakata is None or not kosakata.daftar:
        return None
    rows = [row for row in cells if any(row)]
    if len(rows) < 2 or any(len(row) != len(rows[0]) for row in rows):
        return None
    parts = _parts(entry, rows)
    first = parts[0]
    if any(rows[0][c] is None for c in first) or len(first) > tabel.MAX_KOLOM:
        return None
    headers = [_text(rows[0][c]) for c in first]
    body = [[[_text(row[part[i]]) if row[part[i]] else "" for row in rows[1:]] for part in parts]
            for i in range(len(first))]
    columns = [[text for per_part in column for text in per_part] for column in body]
    found = match(headers, columns, kosakata)
    if found is None:
        return None
    sumber, isi = found
    kunci = kosakata.daftar[sumber]["kunci"]

    sample: list[dict] = []
    for p in range(len(parts)):
        part_rows = []
        for r in range(len(rows) - 1):
            values = [body[i][p][r] for i in range(len(first))]
            if not any(values):
                continue
            row = {key: "" for key in kunci}
            for i, value in enumerate(values):
                row.update(_row_values(isi[i], value, kunci))
            part_rows.append(row)
        if p < len(parts) - 1 and len(part_rows) != len(rows) - 1:
            warnings.append(f"legend {entry['id']}: bagian {p + 1} berisi sel kosong di tengah; "
                            "urutan tabel_daftar mengikuti isi yang ada")
        sample += part_rows
    per_part = len(rows) - 1
    if len(parts) > 1 and math.ceil(len(sample) / len(parts)) != per_part:
        warnings.append(f"legend {entry['id']}: {len(sample)} baris dibagi {len(parts)} mesin "
                        f"menjadi {math.ceil(len(sample) / len(parts))} per bagian (sumber {per_part})")

    head_top = float(rows[0][first[0]]["bbox"][1])
    head_bottom = float(rows[0][first[0]]["bbox"][3])
    bottom = float(rows[-1][first[0]]["bbox"][3])
    x0 = float(rows[0][first[0]]["bbox"][0])
    widths = [units.mm(float(rows[0][c]["bbox"][2]) - float(rows[0][c]["bbox"][0])) for c in first]
    h_baris = round(min(max(units.mm(bottom - head_bottom, 3) / max(per_part, 1), H_BARIS_RANGE[0]),
                        H_BARIS_RANGE[1]), 2)
    owned = {id(rules[i]) for i in ops.table_owned_rules(cells, rules)}
    body_records = [r for row in rows[1:] for c in row if c for r in tabel._lines(c)]
    head_records = [r for c in rows[0] if c for r in tabel._lines(c)]

    def face(records, fallback):
        if not records:
            return fallback
        family, style, size, _ = tabel._face(records[0])
        result, warning = units.font(family, style, size)
        if warning:
            warnings.append(warning)
        return result

    def align(cells) -> str | None:
        """F5d item 7: where the text sits in its own ruled cells (`mk2.align_of`)."""
        return mk2.align_of([(float(r["bbox"][0]), float(r["bbox"][2]),
                              float(cell["bbox"][0]), float(cell["bbox"][2]))
                             for cell in cells for r in tabel._lines(cell)])

    table_face = face(body_records, ["Arial", "", 9.0])
    kolom = []
    for i, c in enumerate(first):
        column = {"isi": isi[i], "w": widths[i]}
        body_cells = [row[part[i]] for part in parts for row in rows[1:] if row[part[i]]]
        measured = align(body_cells)
        if measured and measured != "C":
            column["align"] = measured      # SKEMA-v2 kolom_daftar: default C
        # F5d item 7: the column's own face (modal over its cells) where it is not the table's
        records = [r for cell in body_cells for r in tabel._lines(cell)]
        modal = tabel._modal([tabel._face(r) for r in records], None)
        if modal is not None:
            own = face([next(r for r in records if tabel._face(r) == modal)], table_face)
            if own != table_face:
                column["font"] = own
        header, warning = units.literal(headers[i])
        if warning:
            warnings.append(warning)
        if header:
            column["header"] = [header]
            head_align = align([rows[0][part[i]] for part in parts if rows[0][part[i]]])
            if head_align and head_align != "C":
                column["align_header"] = head_align     # E2: default C
        kolom.append(column)
    element = {
        "tipe": "tabel_daftar", "komponen": "tabel_daftar@1",
        "id": penutup_ident(f"daftar_{sumber}", taken),
        "y": units.mm(head_top), "sumber": sumber, "x": units.mm(x0),
        "kolom": kolom, "h_baris": h_baris, "h_header": units.mm(head_bottom - head_top),
        "font": table_face,
        "font_header": face(head_records, ["Arial", "B", 9.0]),
        "garis": garis(rules, x0, [float(rows[0][c]["bbox"][2]) for c in first], head_top, head_bottom,
                       bottom, [float(row[first[0]]["bbox"][3]) for row in rows[1:-1] if row[first[0]]],
                       warnings=warnings),
    }
    if len(parts) > 1:
        second = float(rows[0][parts[1][0]]["bbox"][0])
        element["bagi"] = len(parts)
        element["jarak_bagi"] = max(round(units.mm(second - x0) - sum(widths), 1), 0.0)
    element["_tinggi"] = round(element["h_header"]
                               + math.ceil(len(sample) / len(parts)) * h_baris, 2)
    warnings.append(f"tabel_daftar {sumber} recognised from table {entry['id']} "
                    f"({len(sample)} baris contoh)")
    return element, sumber, sample, owned


def garis(rules: list[dict], x0: float, col_x1: list[float], head_top: float, head_bottom: float,
          bottom: float, row_bottoms: list[float], *, warnings: list[str]):
    """F4b amendment D: `true` when the source rules every cell, `false` when it
    rules none, else a `garis_tabel` object read like tabel_mk@2's (A1/A2) --
    a side pattern with no exact enum value is reported (`garis_tidak_persis`)
    into `warnings`, as `mk2.garis` does for tabel_mk@2."""
    from . import mk2
    x1 = col_x1[-1]
    inner = col_x1[:-1]
    sides = {
        "atas": mk2._side(rules, True, head_top, x0, x1),
        "tengah": mk2._side(rules, True, head_bottom, x0, x1),
        "bawah": mk2._side(rules, True, bottom, x0, x1),
        "kiri": mk2._side(rules, False, x0, head_top, bottom),
        "kanan": mk2._side(rules, False, x1, head_top, bottom),
    }
    head_in = [mk2._side(rules, False, x, head_top, head_bottom) for x in inner]
    body_in = [mk2._side(rules, False, x, head_bottom, bottom) for x in inner]
    rows = [mk2._side(rules, True, y, x0, x1) for y in row_bottoms]
    every = all(sides.values()) and all(head_in) and all(body_in) and all(rows)
    if every:
        return True
    if not any(sides.values()) and not any(head_in + body_in + rows):
        return False
    luar = {k for k in ("atas", "bawah", "kiri", "kanan") if sides[k] and k != "bawah"} | (
        {"bawah"} if sides["tengah"] else set())
    out = {"header_luar": mk2._pick(luar, [("kotak", {"atas", "bawah", "kiri", "kanan"}),
                                           ("atas_bawah", {"atas", "bawah"}), ("tidak", set())],
                                    "header daftar", warnings),
           "header_dalam": bool(head_in) and all(head_in),
           "isi_vertikal": bool(body_in) and all(body_in)}
    isi = {k for k, v in (("atas", sides["tengah"]), ("bawah", sides["bawah"]),
                          ("kiri", sides["kiri"]), ("kanan", sides["kanan"])) if v}
    out["isi_luar"] = mk2._pick(isi, [("kotak", {"atas", "bawah", "kiri", "kanan"}),
                                      ("samping", {"kiri", "kanan"}), ("bawah", {"bawah"}), ("tidak", set())],
                                "isi daftar", warnings)
    out["baris"] = "per_mk" if rows and sum(rows) >= mk2.PER_MK_SHARE * len(rows) else "tidak"
    return out


def penutup_ident(base: str, taken: set[str]) -> str:
    name, index = base, 2
    while name in taken:
        name = f"{base}_{index}"
        index += 1
    taken.add(name)
    return name


MERGE_Y_MM = 0.5     # halves of one legend start at the same y ...
MERGE_GAP_MM = 20.0  # ... at most this far apart, with the same columns


def merge(found: list[tuple]) -> list[tuple]:
    """Side-by-side legends of one source with the same columns, drawn as
    separate ruled tables (ingest split one grid in two): one element,
    `bagi` 2 or 3, their rows in reading order. `found` is
    `(element, sumber, rows, owned)` in page order; the result keeps that
    shape and order."""
    out: list[tuple] = []
    for item in sorted(found, key=lambda f: (f[0]["y"], f[0]["x"])):
        element, sumber, rows, owned = item
        if out:
            head, head_sumber, head_rows, head_owned = out[-1]
            width = sum(k["w"] for k in head["kolom"])
            bagi = head.get("bagi", 1)
            right = head["x"] + bagi * width + (bagi - 1) * head.get("jarak_bagi", 0.0)
            gap = element["x"] - right
            same = (head_sumber == sumber and bagi < 3
                    and abs(head["y"] - element["y"]) <= MERGE_Y_MM
                    and [(k["isi"], k["w"], k.get("header")) for k in head["kolom"]]
                    == [(k["isi"], k["w"], k.get("header")) for k in element["kolom"]]
                    and 0 <= gap <= MERGE_GAP_MM
                    and (bagi == 1 or abs(gap - head.get("jarak_bagi", 0.0)) <= MERGE_Y_MM))
            if same:
                merged = dict(head, bagi=bagi + 1, jarak_bagi=round(gap, 1) if bagi == 1
                              else head["jarak_bagi"])
                n = len(head_rows) + len(rows)
                merged["_tinggi"] = round(head["h_header"] + math.ceil(n / merged["bagi"]) * head["h_baris"], 2)
                out[-1] = (merged, sumber, head_rows + rows, head_owned | owned)
                continue
        out.append(item)
    return out
