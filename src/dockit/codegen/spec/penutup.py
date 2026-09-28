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
from collections import Counter, defaultdict

from ...errors import DockitError
from .. import ops
from . import graphics, tabel, units

Y_MAXPAGE_DEFAULT_MM = 322.0   # y_maxpage when the caller gives none (F4 height 330 - 8)
SPILL_STACK_GAP_MM = 3.0      # B4: a spilled part with a tabel_daftar, this far under the table-page part
TTD_JABATAN_MM = 11.3   # ttd@1: tanggal cell top -> jabatan cell top
TTD_NAMA_MM = 29.9      # jabatan -> nama
TTD_NIP_MM = 4.1        # nama -> nip
TTD_TOL_MM = 2.5
TTD_NIP_TOL_MM = 1.5
TTD_HEIGHT_MM = 49.4    # SKEMA: `ttd` = 49,4 -- fixed, whatever the data
TTD_DATE_GAP_PT = 25.0  # > ~9mm between the date line and the jabatan
NIP = re.compile(r"^(NIK|NIP|NIDN|NIY)\b\.?", re.IGNORECASE)
TTD_LITERAL_WARNING = "ttd: nama/nip literal dari sumber; F3 harus memetakan ke placeholder"

# Validator ranges (PdfSpecValidator::cekNilai): `h_baris` 2-20, `kecil` 0-20.
H_BARIS_RANGE = (2.0, 20.0)
KECIL_RANGE = (0.0, 20.0)
MAX_BARIS = 200         # PdfSpecValidator::MAKS_DAFTAR, for grup and its baris
IDENT =re.compile(r"[^A-Za-z0-9_-]")


# ---------- helpers over docpack cells ----------

def _literal(value: str, warnings: list[str]) -> str:
    clean, warning = units.literal(value)
    if warning:
        warnings.append(warning)
    return clean


def _ident(prefix: str, raw, warnings: list[str], taken: set[str] | None = None) -> str:
    """`prefix_raw` as an element id the validator accepts
    (`[A-Za-z0-9_-]{1,64}`); anything else in the source id is replaced.

    `taken` is the set of ids already in the recipe, kept by the caller
    across components: a slug that collides (`p1.t2` and `p1_t2` both
    slug to `p1_t2`) gets `_2`, `_3`, ... so F3 can still patch by id.
    """
    safe = IDENT.sub("_", str(raw)) or "x"
    if safe != str(raw):
        warnings.append(f"penutup: id {raw!r} -> {safe!r} (recipe v1 id is [A-Za-z0-9_-])")
    base = f"{prefix}_{safe}"
    if len(base) > 64:
        warnings.append(f"penutup: id {base[:24]!r}... cut to 64 bytes (recipe v1 id length)")
        base = base[:64]
    name, index = base, 2
    while taken is not None and name in taken:
        suffix = f"_{index}"
        name = base[:64 - len(suffix)] + suffix
        index += 1
    if name != base:
        warnings.append(f"penutup: id {base!r} already used -> {name!r}")
    if taken is not None:
        taken.add(name)
    return name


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
    x0, top, x1, bottom = (float(v) for v in cell["bbox"])
    colons = [r for r in records
              if tabel._text(r).rstrip().endswith(":") and not tabel._italic(r)]
    if not colons:
        return None
    # The label is the LEFTMOST colon line: a title can end with ':' too,
    # and it sits to the right of the label.
    label_line = min(colons, key=lambda r: float(r["bbox"][0]))
    where = f"penutup: box at y {units.mm(top)}mm"
    if float(label_line["bbox"][0]) > (x0 + x1) / 2:
        warnings.append(f"{where}: colon line {tabel._text(label_line)[:30]!r} is not in "
                        "the left half of the box, not a judul_ta")
        return None
    split = float(label_line["bbox"][2])
    label = [r for r in records if float(r["bbox"][2]) <= split + 1.0]
    isi = [r for r in records if float(r["bbox"][0]) > split]
    if not isi or len(label) + len(isi) != len(records):
        warnings.append(f"{where}: label/title split at {units.mm(split)}mm leaves "
                        f"{len(isi)} title line(s) and {len(records) - len(label) - len(isi)} "
                        "straddling, not a judul_ta")
        return None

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


# The validator checks the literal AFTER `PdfSpecFormat::cp1252()` (iconv
# //TRANSLIT//IGNORE), so the emitter has to look at what glibc makes of
# it. Two tables, both measured with iconv on this machine (glibc):
#
# PURE: single code points that become a bare '<' or '>' (SIAKAD F1 C1's
# five of each, plus U+29FC/U+29FD). These are normalised in the OUTPUT --
# they mean '<' and the engine would translit them anyway.
PURE = {
    "〈": "<", "〈": "<", "⟨": "<", "﹤": "<", "＜": "<", "⧼": "<",
    "〉": ">", "〉": ">", "⟩": ">", "﹥": ">", "＞": ">", "⧽": ">",
}
# TRANSLIT: every other code point whose translit contains '<', '>' or '/'
# (`≤` -> '<=', `≪` -> '<<', `≮` -> '!<', U+1F494 -> '</3', `⁄` -> '/',
# ...). These are NEVER rewritten in the output -- `≤` and `→` must come
# back byte-identical -- they only shape the VIEW the rule is checked on.
TRANSLIT = {
    "←": "<-", "↔": "<->", "↮": "!<->", "⇍": "!<=", "⇎": "!<=>",
    "⇐": "<=", "⇔": "<=>", "≤": "<=", "≪": "<<", "≮": "!<",
    "≰": "!<=", "≴": "!<~", "≸": "!<>", "≹": "!><", "⋘": "<<<",
    "♡": "<3", "♥": "<3", "❤": "<3", "⟪": "<<", "⦉": "<|",
    "\U0001f493": "<3", "\U0001f494": "</3", "\U0001f496": "<3", "\U0001f497": "<3",
    "\U0001f499": "<3", "\U0001f49a": "<3", "\U0001f49b": "<3", "\U0001f49c": "<3",
    "\U0001f5a4": "<3", "\U0001f90d": "<3", "\U0001f90e": "<3", "\U0001f9e1": "<3",
    "→": "->", "⇏": "!=>", "⇒": "=>", "≥": ">=", "≫": ">>",
    "≯": "!>", "≱": "!>=", "≵": "!>~", "⋙": ">>>", "⟫": ">>",
    "⦊": "|>", "\U0001f608": ">:)", "\U0001f620": ">:-(",
    "⁄": "/", "∕": "/", "╱": "/", "⟋": "/", "⧸": "/", "／": "/",
}
# re.ASCII: PHP's /i without /u folds ASCII only; Python's Unicode folding
# would let [ib] match 'ı' (U+0131) and 'ſ' (U+017F) and count fake tokens.
TOKEN = re.compile(r"</?[ib]>", re.IGNORECASE | re.ASCII)
TAG_WARNING = "judul_ta: '<' berbentuk tag diganti '['"
LOOKALIKE_WARNING = "judul_ta: lookalike '<'/'>' dinormalkan"


def _translit_view(text: str) -> tuple[str, list[int]]:
    """The string as glibc will hand it to the validator, as far as this
    module can tell, with each view character's index in `text`."""
    view, origin = [], []
    for index, ch in enumerate(text):
        for out in TRANSLIT.get(ch, ch):
            view.append(out)
            origin.append(index)
    return "".join(view), origin


def _tag_shaped(following: str) -> bool:
    """Is a '<' followed by this character one the validator refuses?
    PHP tests `/<[A-Za-z\\/]/` on the translit; a character cp1252 cannot
    hold may translit to a letter or '/' (ā -> a, ı -> i, ⁄ -> /) or be
    dropped by //IGNORE, so it is treated as tag-shaped whatever it is."""
    if not following:
        return False
    if following in string.ascii_letters or following == "/":
        return True
    try:
        following.encode("cp1252")
    except UnicodeEncodeError:
        return True
    return False


def html_literal(value: str, warnings: list[str]) -> str:
    """A `teks HTML` literal the validator accepts, changed as little as possible.

    Mirrors `PdfSpecValidator::teks` (`$html`) at SIAKAD 3b291403f7, in
    the validator's own order, on the translit VIEW of the string:

    1. pure lookalike '<'/'>' code points become ASCII in the output, as
       `cp1252()` would make them (one warning);
    2. the EXACT tokens `<i>` `</i>` `<b>` `</b>` (case-insensitive) are
       counted on the view; unbalanced counts reject the whole literal
       there, so here EVERY tag-shaped '<' -- one followed by an ASCII
       letter, '/' or a non-cp1252 character, the orphan tokens included
       -- becomes '[';
    3. balanced tokens are stripped one by one, as PHP's preg_replace
       does, and the JOINED remainder is checked: a '<' right before a
       token is followed by whatever came after that token.

    A source character whose view holds an offending '<' is emitted as its
    VIEW with only the offending '<' replaced: `≪b` (view `<<b`) becomes
    `<[b`, and `≪i>x</i>` becomes `[<i>x</i>` -- the second '<' opens a
    real token and must survive, or the pair comes apart and the whole
    literal is rejected. Every other source character stays byte-identical
    (comparison signs `a < b`, `≤`, `≥`, `→` included: their '<' is
    followed by a space, digit or '=').
    """
    normal = "".join(PURE.get(ch, ch) for ch in value)
    if normal != value:
        warnings.append(LOOKALIKE_WARNING)
    view, origin = _translit_view(normal)
    tokens = list(TOKEN.finditer(view))
    counts = Counter(m.group(0).lower() for m in tokens)
    balanced = counts["<i>"] == counts["</i>"] and counts["<b>"] == counts["</b>"]
    inside = {i for m in tokens for i in range(m.start(), m.end())} if balanced else set()
    keep = [i for i in range(len(view)) if i not in inside]
    remainder = "".join(view[i] for i in keep)
    offending = set()
    for k, ch in enumerate(remainder):
        following = remainder[k + 1] if k + 1 < len(remainder) else ""
        if ch == "<" and _tag_shaped(following):
            offending.add(keep[k])
    if not offending:
        return normal
    positions: dict[int, list[int]] = defaultdict(list)
    for j, source_index in enumerate(origin):
        positions[source_index].append(j)
    out = []
    for source_index, ch in enumerate(normal):
        mine = positions[source_index]
        if any(j in offending for j in mine):
            out.append("".join("[" if j in offending else view[j] for j in mine))
        else:
            out.append(ch)
    warnings.append(TAG_WARNING)
    return "".join(out)


# ---------- (b) rekap / (c) tabel_keterangan ----------

def _grid(cells):
    return [row for row in cells if any(row)]


FONT_DEFAULT_WARNING = "font/warna EN memakai default mesin"


def rekap(entry: dict, cells, *, warnings: list[str],
          taken: set[str] | None = None) -> dict | None:
    """A two-column table of "Label / EN" rows with a value on the right
    -> `rekap` in absolute mm. Every row needs an EN label: that is what
    tells a summary block from any other two-column table.

    `font`/`font_en`/`warna_en` are not extracted this round: the engine's
    defaults are used and said so in a warning.
    """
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
               "id": _ident("rekap", entry["id"], warnings, taken),
               "y": units.mm(float(rows[0][0]["bbox"][1])), "x": units.mm(x0),
               "w": units.mm(float(rows[0][1]["bbox"][2]) - x0),
               "x_nilai": units.mm(float(rows[0][1]["bbox"][0])), "baris": baris}
    warnings.append(f"penutup: rekap {entry['id']}: {FONT_DEFAULT_WARNING}")
    warnings.append(f"penutup: rekap recognised from table {entry['id']}")
    return element


def _clamped(value: float, low: float, high: float, name: str, warnings: list[str]) -> float:
    clamped = min(max(value, low), high)
    if clamped != value:
        warnings.append(f"penutup: {name} {value} -> {clamped} (recipe v1 range {low}-{high})")
    return clamped


def _sebutan(records, label: str, warnings: list[str]) -> tuple[str, str]:
    """A group's name cell -> (ID, EN): one "ID / EN" line, or an ID line
    over an italic EN line like a `rekap` value. More lines than that are
    joined, with a warning, rather than dropped."""
    ids, ens = [], []
    for record in records:
        if tabel._italic(record):
            ens.append(tabel._text(record))
        else:
            id_, en = _split_id_en(record)
            ids.append(id_)
            if en:
                ens.append(en)
    if len(ids) > 1 or len(ens) > 1:
        warnings.append(f"penutup: {label}: sebutan cell has {len(ids)} ID lines / "
                        f"{len(ens)} EN lines; joined")
    if not ids and ens:
        # `sebutan` is required; an italic-only cell gives its EN text
        # as the name rather than an empty string (and no `sebutan_en`,
        # or the engine would print the same line twice).
        warnings.append(f"penutup: {label}: sebutan hanya punya baris EN")
        return _glue(ens), ""
    return _glue(ids), _glue(ens)


def tabel_keterangan(entry: dict, cells, rules: list[dict], *,
                     warnings: list[str], taken: set[str] | None = None) -> dict | None:
    """A header row of ID/EN pairs over rows whose last column names a
    group -> `tabel_keterangan`. Groups are cut by the table's own
    full-width horizontal rules; without any, every row that carries a
    name starts a group (`garis_grup: false`).

    `font`/`font_en`/`warna_en` are not extracted this round: the engine's
    defaults are used and said so in a warning.
    """
    rows = _grid(cells)
    if len(rows) < 3 or any(not all(row) for row in rows):
        return None
    head = rows[0]
    ncols = len(head)
    if ncols < 2 or any(len(row) != ncols for row in rows):
        return None
    label = f"penutup: tabel_keterangan {entry['id']}"
    if ncols > tabel.MAX_KOLOM:
        warnings.append(f"{label}: {ncols} kolom melebihi {tabel.MAX_KOLOM} (recipe v1); "
                        "digambar sebagai garis + teks")
        return None
    if any(units.mm(float(c["bbox"][2]) - float(c["bbox"][0])) <= 0.0 for c in head):
        warnings.append(f"{label}: kolom dengan lebar 0mm; digambar sebagai garis + teks")
        return None
    if len(rows) - 1 > MAX_BARIS:
        warnings.append(f"{label}: {len(rows) - 1} baris, dipotong ke {MAX_BARIS} "
                        "(recipe v1 list limit); sisanya dibuang")
        rows = rows[:MAX_BARIS + 1]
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
            groups[-1]["sebutan"] = _sebutan(last, f"tabel_keterangan {entry['id']}", warnings)
    if any(g["sebutan"] is None for g in groups):
        return None
    n_body = len(rows) - 1
    first_col = [r for row in rows[1:] for r in tabel._lines(row[0])]
    element = {
        "tipe": "tabel_keterangan", "komponen": "tabel_keterangan@1",
        "id": _ident("keterangan", entry["id"], warnings, taken), "y": units.mm(head_top),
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
    warnings.append(f"penutup: tabel_keterangan {entry['id']}: {FONT_DEFAULT_WARNING}")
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
        # The signer's name and number are the source document's, written
        # as literals: a recipe reused for another document would print
        # them unchanged until F3 maps them to placeholders.
        warnings.append(TTD_LITERAL_WARNING)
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
    elemen", from the recipe alone (no data).

    Exact for teks/teks_ganda/garis/kotak/grup/rekap/tabel_keterangan/ttd.
    Approximate, by design, for the two the engine measures with data:
    `judul_ta` is its `min_tinggi` (the engine may wrap a longer title),
    `teks_multi` its literal's newline count x `h` (the engine wraps on
    width too), and `biodata` its last row's y + 3.6 (the engine adds the
    wrapped EN lines; `ukurBiodata`). Task 7 decides whether pagination
    needs the exact measures; nothing here depends on them.
    """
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
    if tipe == "tabel_daftar":
        # the height the source printed (daftar.build `_tinggi`, h_header +
        # ceil(rows / bagi) x h_baris); the engine measures the real data
        return round(y + element.get("_tinggi", element.get("h_header", 0.0) + element["h_baris"]), 2)
    if tipe == "garis":
        return max(element["y1"], element["y2"])
    if tipe == "grup":
        return max((_bottom(e) for e in element["elemen"]), default=0.0)
    if tipe == "biodata":
        return round(max(row["y"] for row in element["baris"]) + 3.6, 2)
    lines = element.get("isi", "").count("\n") + 1 if tipe == "teks_multi" else 1
    return round(y + lines * element.get("h", 3.6), 2)


def _gap(value: float, what: str, reason: str, warnings: list[str]) -> float:
    """A source gap as a recipe `jarak`/`alir`: never negative. The engine
    cannot draw an element above the one before it, so an overlap in the
    source is flattened to 0 and reported -- the recipe then differs from
    the source by exactly that much."""
    gap = round(value, 1)
    if gap < 0.0:
        warnings.append(f"penutup: {what} {gap}mm clamped to 0 ({reason})")
        return 0.0
    return gap


def compose(elements: list[dict], base_mm: float, *, warnings: list[str],
            spill: list[dict] | None = None, y_lanjutan: float = 25.0,
            y_maxpage: float | None = None) -> dict | None:
    """The penutup, with the part the source printed on the next page (`spill`,
    F4b amendment B4) as a last `grup` the engine moves to a new page.

    `bagian_atas` is then the number of elements on the table's last page; the
    spilled grup's children keep their y relative to its first one, which the
    engine draws at `y_lanjutan`. The grup's `alir` is the room the source
    left under the upper part, less the spilled part's height (at least 1mm
    more than fits): with the table ending where the source's did, the engine
    moves the spill to a new page as the source did. Nothing is dropped: a
    spilled part taller than a fresh page is PENUTUP_TIDAK_LENGKAP."""
    if not spill:
        return _compose(elements, base_mm, warnings=warnings)
    spill = sorted(spill, key=lambda e: (round(_top(e), 1), e.get("x", e.get("x1", 0))))
    top = min(_top(e) for e in spill)
    height = max(_bottom(e) for e in spill) - top
    limit = y_maxpage if y_maxpage is not None else Y_MAXPAGE_DEFAULT_MM
    room = limit - y_lanjutan
    if height > room:
        raise DockitError("PENUTUP_TIDAK_LENGKAP",
                          f"penutup: {len(spill)} elemen di halaman berikut setinggi {round(height, 1)}mm, "
                          f"melebihi ruang satu halaman {round(room, 1)}mm; tidak ada yang dibuang",
                          hint="periksa halaman penutup sumber")
    grup = {"tipe": "grup", "id": "penutup_lanjut", "elemen": [graphics.shift(e, top) for e in spill]}
    if not elements:
        block = {"jarak": round(max(limit - base_mm - height, 0.0) + 1.0, 1),
                 "elemen": [graphics.shift(e, top) for e in spill]}
        warnings.append("penutup: seluruhnya di halaman berikut sumber; mulai di y_lanjutan (B4)")
        return block
    upper_bottom = max(_bottom(e) for e in elements)
    if upper_bottom > limit and any(e["tipe"] == "tabel_daftar" for e in spill):
        # G-D6: the table page's part does not fit its own page as measured -- the
        # spill cannot wait for a page of its own; stacked in source order (pre-G)
        warnings.append("penutup: bagian halaman tabel tidak muat (terukur); tabel_daftar di halaman "
                        "berikut tidak dipisah ke grup, penutup ditumpuk menurut urutan sumber")
        return _flat_spill(elements, spill, base_mm, top, height, limit, room, warnings)
    upper = _compose(elements, base_mm, warnings=warnings)
    grup["alir"] = round(max(limit - upper_bottom - height, 0.0) + 1.0, 1)
    upper.pop("bagian_atas", None)
    n_atas = len(upper["elemen"])
    upper["elemen"] = upper["elemen"] + [grup]
    upper["bagian_atas"] = n_atas
    warnings.append(f"penutup: {len(spill)} elemen dari halaman berikut sumber (B4); "
                    f"bagian_atas {n_atas}")
    return upper


def _flat_spill(elements, spill, base_mm, top, height, limit, room, warnings):
    """The pre-G-D6 shape: the spilled part stacked under the table page's part."""
    # stacked in source order: under the table-page part, or -- with nothing
    # on the table page -- far enough under the table to start a new page
    if elements:
        start = min(_top(e) for e in elements)
        new_top = max(_bottom(e) for e in elements) + SPILL_STACK_GAP_MM
    else:
        new_top = start = base_mm + max(limit - base_mm - height, 0.0) + 1.0
    if new_top + height - start > room:
        raise DockitError("PENUTUP_TIDAK_LENGKAP",
                          f"penutup: {len(elements)} elemen di halaman tabel dan {len(spill)} di "
                          f"halaman berikut (dengan tabel_daftar) setinggi "
                          f"{round(new_top + height - start, 1)}mm, melebihi ruang satu halaman "
                          f"{round(room, 1)}mm; tidak ada yang dibuang",
                          hint="periksa halaman penutup sumber")
    stacked = [graphics.shift(e, top - new_top) for e in spill]
    return _compose(elements + stacked, base_mm, warnings=warnings)


def _compose(elements: list[dict], base_mm: float, *, warnings: list[str]) -> dict | None:
    """Absolute-mm elements under the table -> the `penutup` object.

    `base_mm` is where the table ends on its last page; `jarak` is the
    source gap from there to the first element. Leading `judul_ta`/`rekap`
    chain with `alir`; the rest is one `grup` `alir` mm under them, with
    child `y` relative to the group's top. `bagian_atas` is only written
    when the prefix holds BOTH kinds (a title alone is not worth keeping
    on the table page by itself). Every negative gap the source shows
    (an overlap) is clamped to 0 with a warning.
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
    penutup = {"jarak": _gap(start - base_mm, "jarak",
                             "first element starts above the table bottom", warnings)}
    out = []
    previous_bottom = None
    for element in leading:
        placed = dict(element)
        placed.pop("y")
        if previous_bottom is None:
            placed = {"tipe": placed.pop("tipe"), "y": 0.0, **placed}
        else:
            alir = _gap(element["y"] - previous_bottom, f"{element['tipe']} alir",
                        "overlaps the element above it", warnings)
            placed = {"tipe": placed.pop("tipe"), "alir": alir, **placed}
        out.append(placed)
        previous_bottom = max(previous_bottom or 0.0, _bottom(element))
    # G-D6 (G0 item 3a): tabel_daftar may sit in a grup of penutup.elemen (SKEMA-v2,
    # SIAKAD 9062e922f2), so the rest under judul_ta/rekap is one grup as for any other
    flat = False
    if rest:
        rest_top = min(_top(e) for e in rest)
        if leading and not flat:
            out.append({"tipe": "grup", "id": "penutup_bawah",
                        "alir": _gap(rest_top - previous_bottom, "penutup_bawah alir",
                                     "overlaps the element above it", warnings),
                        "elemen": [graphics.shift(e, rest_top) for e in rest]})
        else:
            out += [graphics.shift(e, start) for e in rest]
    if {"judul_ta", "rekap"} <= {e["tipe"] for e in leading} and not flat:
        penutup["bagian_atas"] = len(leading)
    penutup["elemen"] = out
    return penutup
