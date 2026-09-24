"""Everything below the main table -> `penutup`.

Components are recognised first, each with a warning naming what was
recognised, so a reviewer knows which parts of the recipe are guesses:

(a) a box whose left part is a label ending in ':' -> `judul_ta`
(b) a two-column table of "Label / EN" rows and values -> `rekap`
(c) a small table with an ID/EN header whose last column names groups
    of rows -> `tabel_keterangan`
(d) [tanggal] / jabatan / (gap) / bold nama / NIK|NIP -> `ttd`, when the
    block's geometry matches `ttd@1`'s fixed offsets

Anything else stays as primitives, which is still a valid recipe.

Layout (`compose`): the leading `judul_ta`/`rekap` elements chain with
`alir`, so a longer title pushes the rest down, and everything after
them goes in one `grup` that starts `alir` mm under them -- the unit the
engine moves to a new page when only `bagian_atas` fits (SKEMA
`penutup`; `PdfSpecEngine::penutup()` draws the lower part at
`y_lanjutan - alir[0]`). `tinggi`/`tinggi_atas` are never written: the
engine measures them from the real data.
"""

import re
import string
from collections import Counter

from .. import ops
from . import graphics, tabel, units

TTD_JABATAN_MM = 11.3   # ttd@1: tanggal cell top -> jabatan cell top
TTD_NAMA_MM = 29.9      # jabatan -> nama
TTD_NIP_MM = 4.1        # nama -> nip
TTD_TOL_MM = 2.5
TTD_NIP_TOL_MM = 1.5
TTD_HEIGHT_MM = 49.4    # SKEMA: `ttd` = 49,4 -- fixed, whatever the data
TTD_DATE_GAP_PT = 25.0  # > ~9mm between the date line and the jabatan
NIP = re.compile(r"^(NIK|NIP|NIDN|NIY)\b\.?", re.IGNORECASE)

# Validator ranges (PdfSpecValidator::cekNilai): `h_baris` 2-20, `kecil` 0-20.
H_BARIS_RANGE = (2.0, 20.0)
KECIL_RANGE = (0.0, 20.0)
IDENT = re.compile(r"[^A-Za-z0-9_-]")


# ---------- helpers over docpack cells ----------

def _literal(value: str, warnings: list[str]) -> str:
    clean, warning = units.literal(value)
    if warning:
        warnings.append(warning)
    return clean


def _ident(prefix: str, raw, warnings: list[str]) -> str:
    """`prefix_raw` as an element id the validator accepts
    (`[A-Za-z0-9_-]{1,64}`); anything else in the source id is replaced."""
    safe = IDENT.sub("_", str(raw))[:64 - len(prefix) - 1] or "x"
    if safe != str(raw):
        warnings.append(f"penutup: id {raw!r} -> {safe!r} (recipe v1 id is [A-Za-z0-9_-])")
    return f"{prefix}_{safe}"


def _split_id_en(record) -> tuple[str, str]:
    """A "Label / EN" line -> (ID part, EN part), by the '/' run or the
    switch to italic."""
    ids, ens, seen_slash = [], [], False
    for run in record.get("runs") or []:
        value = (run.get("text") or "").strip()
        if not value:
            continue
        italic = (run.get("font") or {}).get("italic")
        if value == "/":
            seen_slash = True
            continue
        if value.endswith(" /") and not italic:
            ids.append(value[:-2].strip())
            seen_slash = True
            continue
        (ens if (italic or seen_slash) else ids).append(value)
    return _glue(ids), _glue(ens)


def _glue(parts: list[str]) -> str:
    out = ""
    for part in parts:
        out += part if (not out or part in ".,;:)") else " " + part
    return out


def _bold(record) -> bool:
    runs = [r for r in record.get("runs") or [] if (r.get("text") or "").strip()]
    return bool(runs) and bool((runs[0].get("font") or {}).get("bold"))


def _face_of(record, warnings):
    family, style, size, tint = tabel._face(record)
    face, warning = units.font(family, style, size)
    if warning:
        warnings.append(warning)
    return face, tint


def _texts(records, warnings) -> str:
    return _literal(_glue([tabel._text(r) for r in records]), warnings)


# ---------- (a) judul_ta ----------

def judul_ta(cell: dict, *, warnings: list[str]) -> dict | None:
    """A box whose left part is a label ending in ':' (ID over EN) and
    whose right part is the title (ID over EN) -> `judul_ta` in absolute mm."""
    records = tabel._lines(cell)
    colon_right = [float(r["bbox"][2]) for r in records
                   if tabel._text(r).rstrip().endswith(":") and not tabel._italic(r)]
    if not colon_right:
        return None
    split = max(colon_right)
    label = [r for r in records if float(r["bbox"][2]) <= split + 1.0]
    isi = [r for r in records if float(r["bbox"][0]) > split]
    if not isi or len(label) + len(isi) != len(records):
        return None
    x0, top, x1, bottom = (float(v) for v in cell["bbox"])

    def joined(rows, italic):
        return _texts(sorted((r for r in rows if tabel._italic(r) == italic),
                             key=lambda r: float(r["bbox"][1])), warnings)

    element = {
        "tipe": "judul_ta", "komponen": "judul_ta@1", "id": "judul_ta",
        "y": units.mm(top), "x": units.mm(x0), "w": units.mm(x1 - x0),
        "w_label": round(units.mm(split) + units.CMARGIN_MM - units.mm(x0), 1),
        "x_isi": units.mm(min(float(r["bbox"][0]) for r in isi)),
        "min_tinggi": units.mm(bottom - top),
        "label": joined(label, False),
    }
    label_en = joined(label, True)
    if label_en:
        element["label_en"] = label_en
    element["isi"] = html_literal(joined(isi, False), warnings)
    isi_en = joined(isi, True)
    if isi_en:
        element["isi_en"] = html_literal(isi_en, warnings)
    ids = [r for r in isi if not tabel._italic(r)]
    ens = [r for r in isi if tabel._italic(r)]
    if ids:
        element["font_isi"], _ = _face_of(ids[0], warnings)
    if ens:
        element["font_en"], tint = _face_of(ens[0], warnings)
        if tint:
            element["warna_en"] = tint
    warnings.append(f"penutup: judul_ta recognised at y {element['y']}mm")
    return element


# What glibc's //TRANSLIT makes of the angle-bracket lookalikes when the
# engine converts to cp1252 (measured with iconv on this machine; the first
# five of each are SIAKAD F1 C1's list). The validator checks the
# TRANSLITERATED string, so the emitter has to look at the same one.
LOOKALIKE = {
    "〈": "<", "〈": "<", "⟨": "<", "﹤": "<", "＜": "<", "⧼": "<",
    "≪": "<<", "⟪": "<<", "⋘": "<<<",
    "〉": ">", "〉": ">", "⟩": ">", "﹥": ">", "＞": ">",
}
TOKEN = re.compile(r"</?[ib]>", re.IGNORECASE)
TAG_WARNING = "judul_ta: '<' berbentuk tag diganti '['"


def html_literal(value: str, warnings: list[str]) -> str:
    """A `teks HTML` literal the validator accepts, changed as little as possible.

    Mirrors `PdfSpecValidator::teks` (`$html`) at SIAKAD 3b291403f7, in
    the validator's own order:

    1. lookalike '<'/'>' code points become ASCII, as `cp1252()` would
       make them (one warning);
    2. the EXACT tokens `<i>` `</i>` `<b>` `</b>` (case-insensitive) are
       counted; unbalanced counts reject the whole literal there, so here
       EVERY tag-shaped '<' -- one followed by an ASCII letter or '/',
       the orphan tokens included -- becomes '[';
    3. balanced tokens stay verbatim, and only a tag-shaped '<' outside
       them (a literal `<br>`, an `<img>` inside a pair) becomes '['.

    Comparison signs (`a < b`, `≤`, `≥`, `→`) are never touched: their
    '<' is followed by a space, digit or '='.
    """
    normal = "".join(LOOKALIKE.get(ch, ch) for ch in value)
    if normal != value:
        warnings.append("judul_ta: lookalike '<'/'>' dinormalkan")
    counts = Counter(m.group(0).lower() for m in TOKEN.finditer(normal))
    balanced = counts["<i>"] == counts["</i>"] and counts["<b>"] == counts["</b>"]
    masked = TOKEN.sub(lambda m: "\0" * len(m.group(0)), normal) if balanced else normal
    out, changed = list(normal), False
    for index, ch in enumerate(masked):
        following = masked[index + 1] if index + 1 < len(masked) else ""
        if ch == "<" and (following in string.ascii_letters or following == "/"):
            out[index] = "["
            changed = True
    if changed:
        warnings.append(TAG_WARNING)
    return "".join(out)


# ---------- (b) rekap / (c) tabel_keterangan ----------

def _grid(cells):
    return [row for row in cells if any(row)]


def rekap(entry: dict, cells, *, warnings: list[str]) -> dict | None:
    """A two-column table of "Label / EN" rows with a value on the right
    -> `rekap` in absolute mm. Every row needs an EN label: that is what
    tells a summary block from any other two-column table."""
    rows = _grid(cells)
    if not rows or any(len(row) != 2 or not all(row) for row in rows):
        return None
    baris = []
    for row in rows:
        left, right = tabel._lines(row[0]), tabel._lines(row[1])
        if len(left) != 1 or not right:
            return None
        label, label_en = _split_id_en(left[0])
        if not label_en:
            return None
        item = {"tinggi": units.mm(float(row[0]["bbox"][3]) - float(row[0]["bbox"][1])),
                "label": _literal(label, warnings), "label_en": _literal(label_en, warnings)}
        values = [r for r in right if not tabel._italic(r)]
        values_en = [r for r in right if tabel._italic(r)]
        item["isi"] = _texts(values, warnings)
        if values_en:
            item["isi_en"] = _texts(values_en, warnings)
        if _bold(left[0]):
            item["tebal"] = True
        baris.append(item)
    x0 = float(rows[0][0]["bbox"][0])
    element = {"tipe": "rekap", "komponen": "rekap@1",
               "id": _ident("rekap", entry["id"], warnings),
               "y": units.mm(float(rows[0][0]["bbox"][1])), "x": units.mm(x0),
               "w": units.mm(float(rows[0][1]["bbox"][2]) - x0),
               "x_nilai": units.mm(float(rows[0][1]["bbox"][0])), "baris": baris}
    warnings.append(f"penutup: rekap recognised from table {entry['id']}")
    return element


def _clamped(value: float, low: float, high: float, name: str, warnings: list[str]) -> float:
    clamped = min(max(value, low), high)
    if clamped != value:
        warnings.append(f"penutup: {name} {value} -> {clamped} (recipe v1 range {low}-{high})")
    return clamped


def tabel_keterangan(entry: dict, cells, rules: list[dict], *,
                     warnings: list[str]) -> dict | None:
    """A header row of ID/EN pairs over rows whose last column names a
    group -> `tabel_keterangan`. Groups are cut by the table's own
    full-width horizontal rules; without any, every row that carries a
    name starts a group (`garis_grup: false`)."""
    rows = _grid(cells)
    if len(rows) < 3 or any(not all(row) for row in rows):
        return None
    head = rows[0]
    ncols = len(head)
    if any(len(row) != ncols for row in rows):
        return None
    header = []
    for cell in head:
        records = tabel._lines(cell)
        ids = [tabel._text(r) for r in records if not tabel._italic(r)]
        ens = [tabel._text(r) for r in records if tabel._italic(r)]
        if not ids or not ens:
            return None
        header.append([_literal(" ".join(ids), warnings), _literal(" ".join(ens), warnings)])
    x0 = float(head[0]["bbox"][0])
    x1 = float(head[-1]["bbox"][2])
    head_top = float(head[0]["bbox"][1])
    head_bottom = float(head[0]["bbox"][3])
    bottom = float(rows[-1][0]["bbox"][3])
    owned = [rules[i] for i in ops.table_owned_rules(cells, rules)]
    cuts = sorted({round(r["y"] + r["h"] / 2, 1) for r in owned if r.get("dir") == "h"
                   and r["w"] >= 0.9 * (x1 - x0)
                   and head_bottom + 2 < r["y"] + r["h"] / 2 < bottom - 2})
    groups: list[dict] = []
    for row in rows[1:]:
        top = float(row[0]["bbox"][1])
        last = tabel._lines(row[-1])
        starts = (not groups
                  or (cuts and any(groups[-1]["top"] + 1.5 < c <= top + 1.5 for c in cuts))
                  or (not cuts and bool(last)))
        if starts:
            groups.append({"top": top, "baris": [], "sebutan": None})
        groups[-1]["baris"].append([_texts(tabel._lines(c), warnings) for c in row[:-1]])
        if last:
            if groups[-1]["sebutan"] is not None:
                return None
            groups[-1]["sebutan"] = _split_id_en(last[0])
    if any(g["sebutan"] is None for g in groups):
        return None
    n_body = len(rows) - 1
    first_col = [r for row in rows[1:] for r in tabel._lines(row[0])]
    element = {
        "tipe": "tabel_keterangan", "komponen": "tabel_keterangan@1",
        "id": _ident("keterangan", entry["id"], warnings), "y": units.mm(head_top),
        "x": units.mm(x0),
        "kolom": [units.mm(float(c["bbox"][2]) - float(c["bbox"][0])) for c in head],
        "h_header": units.mm(head_bottom - head_top),
        "h_baris": _clamped(round(units.mm(bottom - head_bottom, 3) / n_body, 2),
                            *H_BARIS_RANGE, "h_baris", warnings),
        "header": header,
        "grup": [dict({"baris": g["baris"], "sebutan": _literal(g["sebutan"][0], warnings)},
                      **({"sebutan_en": _literal(g["sebutan"][1], warnings)}
                         if g["sebutan"][1] else {})) for g in groups],
    }
    if not cuts:
        element["garis_grup"] = False
    if first_col and all(_bold(r) for r in first_col):
        element["tebal_sel"] = True
    if first_col:
        inset = units.mm(min(float(r["bbox"][0]) for r in first_col) - x0) - units.CMARGIN_MM
        element["inset_sel"] = _clamped(round(inset, 1), *KECIL_RANGE, "inset_sel", warnings)
    warnings.append(f"penutup: tabel_keterangan recognised from table {entry['id']}")
    return element


# ---------- (d) ttd ----------

def _cell_y(run, h):
    return units.cell_top(run.get("baseline") or run["y"] + 0.8 * run["h"], h, run["size"])


def _text_join(runs, warnings):
    return _literal(" ".join(r["text"].strip()
                             for r in sorted(runs, key=lambda r: (r["y"], r["x"]))), warnings)


def ttd_blocks(runs: list[dict], *, warnings: list[str]) -> tuple[list[dict], set[int]]:
    """Signature blocks among page runs -> `ttd` elements (absolute mm) and
    the `id()`s of the runs they consumed.

    A block is anchored on its NIK/NIP line: the bold name just above it,
    then the non-italic lines above that (a date, if a wide gap separates
    it from the jabatan). It becomes `ttd` only when the cell tops sit on
    `ttd@1`'s fixed offsets within tolerance; otherwise the runs stay as
    `teks`, with a warning -- a `ttd` drawn 6mm off is worse than exact
    text.
    """
    out, consumed = [], set()
    for nip in [r for r in runs if NIP.match(r["text"].strip())]:
        names = [r for r in runs if "B" in r["style"] and abs(r["x"] - nip["x"]) < 3
                 and 0 < nip["y"] - r["y"] < 20]
        if not names:
            continue
        nama = max(names, key=lambda r: r["y"])
        above = sorted([r for r in runs if abs(r["x"] - nama["x"]) < 3 and r is not nama
                        and 14 < nama["y"] - r["y"] < 130], key=lambda r: r["y"])
        jab = [r for r in above if "I" not in r["style"]]
        if not jab:
            continue
        # tanggal: the non-italic line(s) above a vertical gap before jabatan
        tanggal, jab_idn = [], list(jab)
        gaps = [(b["y"] - a["y"], i) for i, (a, b) in enumerate(zip(jab, jab[1:]))]
        if gaps:
            gap, at = max(gaps)
            if gap > TTD_DATE_GAP_PT:
                tanggal, jab_idn = jab[:at + 1], jab[at + 1:]
        first_jab = jab_idn[0]
        ens = [r for r in above if "I" in r["style"]]
        tanggal_en = [r for r in ens if tanggal and r["y"] < first_jab["y"]]
        jabatan_en = [r for r in ens if r["y"] > first_jab["y"]]
        y_jab = _cell_y(first_jab, 4.1)
        y_nama = _cell_y(nama, 4.1)
        y_nip = _cell_y(nip, 4.1)
        y = _cell_y(tanggal[0], 4.0) if tanggal else round(y_jab - TTD_JABATAN_MM, 1)
        fits = (abs(y_jab - y - TTD_JABATAN_MM) <= TTD_TOL_MM
                and abs(y_nama - y_jab - TTD_NAMA_MM) <= TTD_TOL_MM
                and abs(y_nip - y_nama - TTD_NIP_MM) <= TTD_NIP_TOL_MM)
        if not fits:
            warnings.append(f"penutup: signature block at x {units.mm(nama['x'])}mm "
                            f"(jabatan->nama {round(y_nama - y_jab, 1)}mm, ttd@1 {TTD_NAMA_MM}) "
                            "does not match ttd@1 geometry; kept as teks")
            continue
        width = max(r["w"] for r in jab_idn + jabatan_en + [nama, nip])
        element = {"tipe": "ttd", "komponen": "ttd@1",
                   "id": f"ttd_{len(out) + 1}", "y": y,
                   "x": max(units.mm(first_jab["x"]) - units.CMARGIN_MM, 0.0),
                   "w": round(units.mm(width) + 2 * units.CMARGIN_MM + 0.5, 1)}
        if tanggal:
            element["tanggal"] = _text_join(tanggal, warnings)
        if tanggal_en:
            element["tanggal_en"] = _text_join(tanggal_en, warnings)
        element["jabatan"] = _text_join(jab_idn, warnings)
        if jabatan_en:
            element["jabatan_en"] = _text_join(jabatan_en, warnings)
            tint = units.colour(jabatan_en[0].get("color"))
            if tint:
                element["warna_en"] = tint
        element["nama"] = _literal(nama["text"].strip(), warnings)
        element["nip"] = _literal(nip["text"].strip(), warnings)
        out.append(element)
        for run in tanggal + tanggal_en + jab_idn + jabatan_en + [nama, nip]:
            consumed.add(id(run))
        warnings.append(f"penutup: ttd recognised at x {element['x']}mm")
    return out, consumed


# ---------- layout ----------

def _top(element) -> float:
    """Where an element starts, in the mm frame its `y` is given in."""
    tipe = element["tipe"]
    if tipe == "garis":
        return min(element["y1"], element["y2"])
    if tipe == "biodata":
        return min(row["y"] for row in element["baris"])
    if tipe == "grup":
        return min((_top(e) for e in element["elemen"]), default=0.0)
    return element.get("y", 0.0)


def _bottom(element) -> float:
    """Where an element ends: SKEMA `penutup`, "tinggi hasil ukur per
    elemen", from the recipe alone (no data), so `judul_ta` is its
    `min_tinggi` and `teks_multi` its literal's line count."""
    tipe = element["tipe"]
    y = element.get("y", 0.0)
    if tipe == "judul_ta":
        return round(y + element.get("min_tinggi", 15.0), 2)
    if tipe == "rekap":
        return round(y + sum(b["tinggi"] for b in element["baris"]), 2)
    if tipe == "tabel_keterangan":
        rows = sum(len(g["baris"]) for g in element["grup"])
        height = (element.get("h_header", 8.2) + rows * element.get("h_baris", 3.85)
                  + (0.2 if element.get("garis_grup") is False else 0.0))
        return round(y + height, 2)
    if tipe == "ttd":
        return round(y + TTD_HEIGHT_MM, 2)
    if tipe == "garis":
        return max(element["y1"], element["y2"])
    if tipe == "grup":
        return max((_bottom(e) for e in element["elemen"]), default=0.0)
    if tipe == "biodata":
        return round(max(row["y"] for row in element["baris"]) + 3.6, 2)
    lines = element.get("isi", "").count("\n") + 1 if tipe == "teks_multi" else 1
    return round(y + lines * element.get("h", 3.6), 2)


def compose(elements: list[dict], base_mm: float) -> dict | None:
    """Absolute-mm elements under the table -> the `penutup` object.

    `base_mm` is where the table ends on its last page; `jarak` is the
    source gap from there to the first element. Leading `judul_ta`/`rekap`
    chain with `alir`; the rest is one `grup` `alir` mm under them, with
    child `y` relative to the group's top. `bagian_atas` is only written
    when the prefix holds BOTH kinds (a title alone is not worth keeping
    on the table page by itself).
    """
    if not elements:
        return None
    ordered = sorted(elements, key=lambda e: (round(_top(e), 1), e.get("x", e.get("x1", 0))))
    leading = []
    for element in ordered:
        if element["tipe"] in ("judul_ta", "rekap"):
            leading.append(element)
        else:
            break
    rest = ordered[len(leading):]
    start = _top(ordered[0])
    penutup = {"jarak": round(max(start - base_mm, 0.0), 1)}
    out = []
    previous_bottom = None
    for element in leading:
        placed = dict(element)
        placed.pop("y")
        if previous_bottom is None:
            placed = {"tipe": placed.pop("tipe"), "y": 0.0, **placed}
        else:
            placed = {"tipe": placed.pop("tipe"),
                      "alir": round(max(element["y"] - previous_bottom, 0.0), 1), **placed}
        out.append(placed)
        previous_bottom = max(previous_bottom or 0.0, _bottom(element))
    if rest:
        rest_top = min(_top(e) for e in rest)
        if leading:
            out.append({"tipe": "grup", "id": "penutup_bawah",
                        "alir": round(max(rest_top - previous_bottom, 0.0), 1),
                        "elemen": [graphics.shift(e, rest_top) for e in rest]})
        else:
            out += [graphics.shift(e, start) for e in rest]
    if {"judul_ta", "rekap"} <= {e["tipe"] for e in leading}:
        penutup["bagian_atas"] = len(leading)
    penutup["elemen"] = out
    return penutup
