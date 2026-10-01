"""docpack -> recipe v1 (`"versi": 1`) for SIAKAD's PdfSpecEngine.

`dockit codegen <docpack> --target spec` is the third codegen target. It
does not re-measure anything the PHP targets already measure: runs,
their core-font mapping, fitted sizes, baselines and row alignment come
from `common.build_ir(mode="template")`; rules, boxes and table
ownership from `ops.graphic_ops` / `ops.table_owned_rules`; table cell
geometry and fonts from the docpack's bbox sidecar, as `ops.table_ops`
reads it. What this package adds is the choice of recipe element.

`build()` splits every page around the main table (`tabel.detect`):

| page                      | where                 | goes to                          |
|---------------------------|-----------------------|----------------------------------|
| the table's first page    | above the table       | `halaman.pertama` (+ `biodata`)  |
| a continuation page       | above the table       | `halaman.lanjutan`, when it      |
|                           |                       | repeats on every such page       |
| the table's last page     | under its body        | `penutup` (components first)     |
| after the table's last    | everything            | stacked under the penutup        |
| any table page            | inside the table band | dropped, with a warning          |
| a document with no table  | page 1                | `halaman.pertama`; others skipped|

A page number in the top or bottom band becomes `{halaman}` /
`{jumlah_halaman}` (B1); one whose numbers are not this page's is dropped.
With `--pages`, the table is still found on the whole document; a
penutup is only built when the table's real last page is selected.

Pages stacked under the penutup stop where a fresh page would be full.
The last pass (`_fit_paper`) holds every element, `grup` children
included, inside the paper; what lies wholly off it is dropped.

Every degradation is a warning; nothing the source shows disappears
without one.

The contract is `includes/customreport/pdfspec/SKEMA-v1.md` in the SIAKAD
repo; `PdfSpecValidator` is its source of truth, and the recipe this
package writes has to pass it (`devtools/rep-harness/spec-validate.php`).
"""

import json
import re
from dataclasses import dataclass, field

from ...errors import DockitError
from .. import common, ops
from . import biodata, daftar, gambar, graphics, mk2, paragraf, penutup, tabel, tabel_runs, text, units, versi
from . import kosakata as vocab

DEFAULT_MARGIN = [10.0, 10.0, 10.0]
DEFAULT_FONT = ["Arial", "", 9.0]
TOL_PT = 1.5
STACK_GAP_MM = 3.0
Y_MAXPAGE_MM = units.Y_MAXPAGE_MM
MAX_LIST = 200           # PdfSpecValidator: every list <= 200 items
PAPER_MM = (50.0, 1500.0)  # PdfSpecValidator: kertas.ukuran, each side
IDENT = re.compile(r"[^A-Za-z0-9_-]")
ID_OK = re.compile(r"[A-Za-z0-9_-]{1,64}")
FOOTER_BAND = 0.15       # a running footer lies in the bottom 15% of the page ...
FOOTER_TOL_MM = 1.0      # ... at the same y (this close) on >= 2 pages
BLANK_CHARS = 20         # a page with fewer characters of text (and no graphics) is blank
MAX_TAMBAHAN = 10        # PdfSpecValidator::MAKS_TAMBAHAN (F4b amendment B5)
MAX_AWAL = 10            # PdfSpecValidator::MAKS_AWAL (owner decision 2026-09-27: pages before the table)
HEAD_REPEAT_MM = 1.0     # B4: a page opening with page 1's first lines at the same y (this close) ...
HEAD_REPEAT_LINES = 3    # ... (its first this many lines, 2 of them matching) is a new document
NEW_DOCUMENT_MM = 15.0   # F5e: a second course table on a page repeating the head this close -> DOKUMEN_GANDA
BORDER_REACH_MM = 6.0    # a vertical this close outside the table's text is one of its borders
EDGE_MM = 0.5            # ... on the table's outer edge when this close to (or outside) its extent
TABLE_TOP_REACH_MM = 6.0  # ... starting at most this far above the table's text (mk2.ZONE_REACH_MM)
NUMBER = re.compile(r"\d+")
PAGE_DIGITS = 3          # B1: a page number has at most this many digits, no leading zero
PAGE_TEXT = 25           # B1: ... and its text at most this many characters (longer is prose)

# Template-mode warnings about the PHP it would write, not about the recipe.
PHP_ONLY = ("owned by flowing table", "derived left margin", "sit side-by-side",
            "table skipped to avoid")


@dataclass
class SpecResult:
    recipe: dict
    sample: dict
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


def _relevant(warning: str) -> bool:
    return not any(marker in warning for marker in PHP_ONLY)


def _safe(raw) -> str:
    return IDENT.sub("_", str(raw)) or "x"


def _align_lookup(page: dict):
    """run -> codegen's row alignment, keyed by the run's own geometry
    (template rows copy the run dicts, so identity does not survive)."""
    table = {}
    for row in page.get("rows") or []:
        for cell in row.get("cells") or []:
            table[(round(cell["x"], 2), round(cell["y"], 2), cell["text"])] = row.get("align")
    return lambda run: table.get((round(run["x"], 2), round(run["y"], 2), run["text"]))


def _font_default(pages: list[dict], warnings: list[str]) -> list:
    """The face most of the page text is set in, by character count."""
    sizes: dict[tuple, int] = {}
    for page in pages:
        for op in page["ops"]:
            if op["op"] == "run" and text.visible(op):
                key = (op["family"], round(float(op["size"])))
                sizes[key] = sizes.get(key, 0) + len(op["text"])
    if not sizes:
        return list(DEFAULT_FONT)
    family, size = max(sizes, key=sizes.get)
    face, warning = units.font(family, "", size)
    if warning:
        warnings.append(f"font_default: {warning}")
    return face


def _page_parts(pack, page: dict, warnings: list[str]):
    """One page's visible runs and its graphic ops (rules + boxes), the
    rule dicts being the same objects `tabel.detect` sees."""
    runs = [op for op in page["ops"] if op["op"] == "run" and text.visible(op)]
    dropped = [op for op in page["ops"] if op["op"] == "run" and not text.visible(op)
               and (op.get("text") or "").strip()]
    if dropped:
        warnings.append(f"page {page['n']}: {len(dropped)} run(s) under "
                        f"{units.MIN_TEXT_PT:g}pt or white dropped")
    graphic, graphic_warnings = ops.graphic_ops(pack, page["n"])
    warnings.extend(graphic_warnings)
    return runs, graphic


def _static_tables(pack, page_n: int, skip: set[str], eligible: set[str]) -> list[dict]:
    """The page's other tables codegen drew (a table it skipped has its
    text in the page's runs already)."""
    return [entry for entry in pack.manifest().get("tables", [])
            if entry["page"] == page_n and entry["id"] not in skip
            and entry["id"] in eligible]


def _cell_runs(cells: list[dict], warnings: list[str]) -> list[dict]:
    return [run for cell in cells for record in tabel._lines(cell)
            for run in text.runs_from_line_record(record, warnings=warnings)]


def _table_primitives(entry, cells, rules, warnings) -> tuple[list[dict], set[int]]:
    """An unrecognised static table: its own rules as garis, its cell
    text as teks -- position-faithful, not dynamic."""
    owned = set(ops.table_owned_rules(cells, rules))
    top, bottom = float(entry["bbox"][1]), float(entry["bbox"][3])
    out = []
    for i in sorted(owned):
        rule = rules[i]
        if rule.get("dir") == "v" and (rule["y"] < top - TOL_PT or rule["y"] + rule["h"] > bottom + TOL_PT):
            # F4b amendment: a border shared with the table above stops at this table's edge
            y0, y1 = max(rule["y"], top), min(rule["y"] + rule["h"], bottom)
            if y1 - y0 <= TOL_PT:
                continue
            rule = dict(rule, y=y0, h=y1 - y0)
        element = graphics.garis(rule, warnings=warnings)
        if element:
            out.append(element)
    runs = _cell_runs([cell for row in cells for cell in row if cell], warnings)
    prefix = _safe(entry["id"])
    for element in text.elements(runs, page=entry["page"], align_of=lambda r: None,
                                 warnings=warnings):
        element["id"] = f"{prefix}_{element['id']}"[:64]
        out.append(element)
    warnings.append(f"table {entry['id']}: not a recognised component; drawn as "
                    "garis + teks (static, not data-driven)")
    return out, {id(rules[i]) for i in owned}


def _top_mm(element) -> float:
    return penutup._top(element)


def _bottom_mm(element) -> float:
    if element["tipe"] == "biodata":
        return biodata.bottom(element)
    return penutup._bottom(element)


def _label(element) -> str:
    value = element.get("isi")
    if isinstance(value, str):
        return repr(value[:30])
    if element["tipe"] == "teks_ganda":
        return repr("".join(p["isi"] for p in element["potongan"])[:30])
    return element.get("id") or f"at y {_top_mm(element)}mm"


# Every field the validator bounds by the paper (`x`/`w` by its width,
# `y`/`h` by its height; PdfSpecValidator::cekNilai), per kind of value.
X_KEYS = ("x", "x_label", "x_titik", "x_isi", "x_nilai")
W_KEYS = {"w": "x", "w_isi": "x_isi", "w_label": None}   # width -> the x it starts at
Y_KEYS = ("y", "alir")
H_KEYS = ("h", "min_tinggi")
MIN_SIZE_MM = 0.1


def _clip(value, low: float, high: float):
    """`value` itself when inside [low, high], else the bound (0.1mm)."""
    if low <= value <= high:
        return value
    return round(min(max(float(value), low), high), 1)


def _on_paper(element: dict, width_mm: float, height_mm: float, *,
              warnings: list[str]) -> dict | None:
    """One element held inside the paper -- the validator rejects the
    whole recipe for one coordinate outside it. `x`, `w` (and `x + w`)
    are held to the width, `y`, `h` to the height; an element that
    starts off the paper, or a garis that lies wholly outside it, is
    dropped. Frames are the recipe's own: a penutup child's `y` is
    relative to where it starts, which is what the validator sees too.
    A `grup`'s children are the caller's (`_fit_paper`)."""
    tipe = element["tipe"]
    where = f"{tipe} {element['id']!r}" if "id" in element else f"{tipe}"
    where += f" at y {element.get('y', element.get('y1'))}mm"
    if tipe == "garis":
        off = (min(element["x1"], element["x2"]) > width_mm
               or min(element["y1"], element["y2"]) > height_mm)
    else:
        off = (element.get("x", 0.0) > width_mm - MIN_SIZE_MM
               or element.get("y", 0.0) > height_mm - MIN_SIZE_MM)
    if off:
        warnings.append(f"{where}: entirely off the paper ({width_mm}x{height_mm}mm); dropped")
        return None
    moved = dict(element)
    if tipe == "garis":
        for key, limit in (("x1", width_mm), ("x2", width_mm),
                           ("y1", height_mm), ("y2", height_mm)):
            moved[key] = _clip(moved[key], 0.0, limit)
        if (moved["x1"], moved["y1"]) == (moved["x2"], moved["y2"]):
            warnings.append(f"{where}: entirely off the paper ({width_mm}x{height_mm}mm); "
                            "dropped")
            return None
    for key in X_KEYS:
        if key in moved:
            moved[key] = _clip(moved[key], 0.0, width_mm)
    for key, anchor in W_KEYS.items():
        if key in moved:
            room = width_mm - (moved.get(anchor, 0.0) if anchor else 0.0)
            moved[key] = _clip(moved[key], MIN_SIZE_MM, max(room, MIN_SIZE_MM))
    for key in Y_KEYS:
        if key in moved:
            moved[key] = _clip(moved[key], 0.0, height_mm)
    for key in H_KEYS:
        if key in moved:
            moved[key] = _clip(moved[key], MIN_SIZE_MM, height_mm)
    if "kolom" in moved and tipe != "tabel_daftar":
        moved["kolom"] = [_clip(w, MIN_SIZE_MM, width_mm) for w in moved["kolom"]]
    if tipe == "biodata":
        rows = [row for row in moved["baris"] if row["y"] <= height_mm - MIN_SIZE_MM]
        if not rows:
            warnings.append(f"{where}: every row off the paper; dropped")
            return None
        moved["baris"] = [dict(row, y=_clip(row["y"], 0.0, height_mm)) for row in rows]
    if tipe == "rekap":
        moved["baris"] = [dict(row, tinggi=_clip(row["tinggi"], MIN_SIZE_MM, height_mm))
                          for row in moved["baris"]]
    changed = {key for key in moved if moved[key] != element[key]}
    if not changed:
        return element
    warnings.append(f"{where}: off the paper, clamped to {width_mm}x{height_mm}mm "
                    f"({', '.join(sorted(changed))})")
    return moved


def _fit_list(elements: list[dict], width_mm: float, height_mm: float, name: str,
              warnings: list[str]) -> list[dict]:
    out = []
    for element in elements:
        fitted = _on_paper(element, width_mm, height_mm, warnings=warnings)
        if fitted is not None and fitted["tipe"] == "grup":
            fitted = dict(fitted, elemen=_fit_list(fitted["elemen"], width_mm, height_mm,
                                                    name, warnings))
            if not fitted["elemen"]:
                warnings.append(f"{name}: grup {fitted.get('id')!r} empty once its "
                                "elements off the paper were dropped; dropped")
                fitted = None
        if fitted is not None:
            out.append(fitted)
    return out


def _fit_paper(recipe: dict, width_mm: float, height_mm: float, *,
               warnings: list[str]) -> None:
    """The last pass over every element of the recipe (`grup` children
    included), in place: `_on_paper` on each, for the paper as oriented.
    Whatever put a coordinate there, the recipe handed to the validator
    holds none outside the page."""
    halaman = recipe["halaman"]
    for part in ("pertama", "lanjutan"):
        if part in halaman:
            halaman[part] = _fit_list(halaman[part], width_mm, height_mm,
                                      f"halaman.{part}", warnings)
    for part in ("awal", "tambahan"):
        for i, extra in enumerate(halaman.get(part) or []):
            extra["elemen"] = _fit_list(extra["elemen"], width_mm, height_mm,
                                        f"halaman.{part}[{i}].elemen", warnings)
    block = recipe.get("penutup")
    if not block:
        return
    before = block["elemen"]
    block["elemen"] = _fit_list(before, width_mm, height_mm, "penutup.elemen", warnings)
    if not block["elemen"]:
        warnings.append("penutup: no element left on the paper; no penutup")
        del recipe["penutup"]
        return
    if "bagian_atas" in block and len(block["elemen"]) != len(before):
        leading = 0
        for element in block["elemen"]:
            if element["tipe"] not in ("judul_ta", "rekap"):
                break
            leading += 1
        kinds = {e["tipe"] for e in block["elemen"][:leading]}
        if {"judul_ta", "rekap"} <= kinds:
            block["bagian_atas"] = leading
        else:
            del block["bagian_atas"]


def _half_mm(value) -> float:
    return round(float(value) * 2) / 2


def _plain(element) -> str:
    """The text an element prints (teks/teks_multi `isi`, teks_ganda pieces)."""
    if element["tipe"] == "teks_ganda":
        return "".join(piece["isi"] for piece in element["potongan"])
    value = element.get("isi")
    return value if isinstance(value, str) else ""


NOL = re.compile(r"\{(halaman|jumlah_halaman)\|nol:(\d)\}")
PAGE_VARS = re.compile(r"\{(halaman|jumlah_halaman)(?:\|nol:\d)?\}")


def _texts_of(element) -> list[str]:
    return ([p["isi"] for p in element["potongan"]] if element["tipe"] == "teks_ganda"
            else [_plain(element)])


def _padding(elements) -> dict[str, int]:
    """F5a: the widest `|nol:N` each page variable prints across `elements`."""
    wide: dict[str, int] = {}
    for element in elements:
        if element["tipe"] in ("garis", "kotak", "gambar"):
            continue
        for value in _texts_of(element):
            for var, digits in NOL.findall(value):
                wide[var] = max(wide.get(var, 0), int(digits))
    return wide


def _pad_upgrade(element: dict, wide: dict[str, int]) -> dict:
    """The element with every page variable in `wide` carrying that padding: an
    unpadded "10" is consistent with nol:2, so padding is never lost because the
    page that survived into the recipe was 10 or more."""
    if not wide or element["tipe"] in ("garis", "kotak", "gambar"):
        return element

    def up(value):
        return PAGE_VARS.sub(lambda m: "{%s|nol:%d}" % (m.group(1), wide[m.group(1)])
                             if m.group(1) in wide else m.group(0), value)

    out = dict(element)
    if element["tipe"] == "teks_ganda":
        out["potongan"] = [dict(p, isi=up(p["isi"])) for p in element["potongan"]]
    elif isinstance(element.get("isi"), str):
        out["isi"] = up(element["isi"])
    return out


def _signature(element) -> str:
    """What makes two continuation-page elements the same header: kind,
    text, face and position to 0.5mm. Not `w`/`h`: the template IR's run
    width is the room up to the next piece, which differs page to page,
    and floats drift ~0.1mm."""
    tipe = element["tipe"]
    if tipe in ("garis", "kotak"):
        keys = ("x1", "y1", "x2", "y2") if tipe == "garis" else ("x", "y", "w", "h")
        return json.dumps([tipe] + [_half_mm(element[k]) for k in keys])
    if tipe == "gambar":
        return json.dumps([tipe, element["sumber"]] + [_half_mm(element[k]) for k in ("x", "y", "w", "h")])
    bare = lambda v: NOL.sub(r"{\1}", v)       # "|nol:N" is print format, not a difference
    pieces = ([[bare(p["isi"]), p.get("font"), p.get("warna")] for p in element["potongan"]]
              if tipe == "teks_ganda" else [[bare(_plain(element)), element.get("font"),
                                             element.get("warna")]])
    return json.dumps([tipe, pieces, element.get("align"),
                       _half_mm(element.get("x", 0.0)), _half_mm(element.get("y", 0.0))],
                      ensure_ascii=False)


# "Halaman 2", "Hal: 2", "page iv", "2 dari 7", "- 2 -", "2/3". The
# "n/m" shape is matched on the whole value only: unanchored it would
# take a date or a serial ("2030/2031") for a page number.
PAGE_NUMBER = (re.compile(r"\b(halaman|hal|page)\s*[:.]?\s*(\d+|[ivxlc]+\b)", re.I | re.A),
               re.compile(r"\d+\s*(dari|of)\s*\d+", re.I | re.A),
               re.compile(r"^\W*\d+\W*$", re.A),
               re.compile(r"^\W*\d+\s*/\s*\d+\W*$", re.A))


def _page_number(value: str) -> bool:
    return any(pattern.search(value or "") for pattern in PAGE_NUMBER)


def _page_worded(value: str) -> bool:
    """A page number that says so ("Hal. 02", "2 dari 3"): a leading zero then is
    only its print format (FW-D / G-D567 M5)."""
    return any(pattern.search(value or "") for pattern in PAGE_NUMBER[:2])


def _page_like(value: str) -> bool:
    """A page number by shape, short, whose numbers could be page numbers
    (B1: an identifier such as a student number never is)."""
    groups = NUMBER.findall(value or "")
    worded = _page_worded(value)
    return (_page_number(value) and len(value.strip()) <= PAGE_TEXT
            and all(len(g) <= PAGE_DIGITS and (worded or not (len(g) > 1 and g[0] == "0"))
                    for g in groups))


def _lanjutan(items: list[tuple[int, dict]], pages: list[int],
              warnings: list[str]) -> list[dict]:
    """Continuation-page content above the table: it is a page header only
    when it repeats on the continuation pages (or there is only one such
    page, which cannot tell a header from one-off content). A page number
    left here is one B1 could not turn into {halaman}/{jumlah_halaman}
    (its numbers are not this page's): printed as is, it would show the
    same number on every page, so it is dropped."""
    kept_items = []
    for n, element in items:
        value = _plain(element)
        if value and _page_like(value):
            warnings.append(f"halaman.lanjutan: nomor halaman {value[:40]!r} dibuang (angkanya "
                            "bukan halaman/jumlah halaman sumber; tidak dapat menjadi {halaman})")
        else:
            kept_items.append((n, element))
    items = kept_items
    if not items or not pages:
        return []
    ref = pages[0]
    if len(pages) == 1:
        warnings.append("halaman.lanjutan: taken from the only continuation "
                        "page; it cannot be told apart from one-off content")
        return [element for n, element in items if n == ref]
    seen: dict[str, set[int]] = {}
    group: dict[str, list[dict]] = {}
    for n, element in items:
        seen.setdefault(_signature(element), set()).add(n)
        group.setdefault(_signature(element), []).append(element)
    out, reported = [], set()
    for n, element in items:
        signature = _signature(element)
        on = seen[signature]
        what = f"page {n}: {element['tipe']} {_label(element)} above the continued table"
        if n == ref:
            if len(on) > 1:
                # the surviving element (the ref page's) carries the widest padding any page of its group printed
                out.append(_pad_upgrade(element, _padding(group[signature])))
            else:
                others = [p for p in pages if p != ref]
                warnings.append(f"{what} appears only on page {ref}, not on page(s) "
                                f"{others}; dropped (halaman.lanjutan is drawn on every page)")
        elif ref not in on and signature not in reported:
            reported.add(signature)
            warnings.append(f"{what} is missing on page {ref} (halaman.lanjutan is taken "
                            f"from page {ref}; seen on page(s) {sorted(on)}); dropped")
    return out


def _check_overlap(elements: list[dict], limit_mm: float, name: str, what: str,
                   warnings: list[str], below_mm: float | None = None) -> None:
    """Header content that reaches below where the table starts overprints it
    (content under the table's own limit, a page number in the bottom band,
    does not)."""
    elements = [e for e in elements if not graphics.is_latar(e)]   # F5g: a background lies under the table by design
    if below_mm is not None:
        elements = [e for e in elements if _top_mm(e) < below_mm]
    if not elements:
        return
    low = max(_bottom_mm(e) for e in elements)
    if low > limit_mm:
        warnings.append(f"{name}: content reaches {round(low, 1)}mm, under "
                        f"{what} {limit_mm}mm (overlap)")


def _check_penutup_fits(elements: list[dict], height_mm: float, y_lanjutan: float,
                        warnings: list[str]) -> None:
    if not elements:
        return
    height = max(_bottom_mm(e) for e in elements) - min(_top_mm(e) for e in elements)
    room = height_mm - Y_MAXPAGE_MM - y_lanjutan
    if height > room:
        warnings.append(f"penutup: {round(height, 1)}mm tall, more than the "
                        f"{round(room, 1)}mm a fresh page holds; the engine "
                        "may refuse it (PdfSpecOverflowException)")


def _walk(elements):
    for element in elements:
        yield element
        if element["tipe"] == "grup":
            yield from _walk(element["elemen"])


def _recipe_elements(recipe: dict):
    for extra in recipe["halaman"].get("awal") or []:
        yield from _walk(extra["elemen"])
    yield from _walk(recipe["halaman"]["pertama"])
    yield from _walk(recipe["halaman"].get("lanjutan") or [])
    for extra in recipe["halaman"].get("tambahan") or []:
        yield from _walk(extra["elemen"])
    yield from _walk((recipe.get("penutup") or {}).get("elemen") or [])


def _unique_ids(recipe: dict, *, warnings: list[str]) -> None:
    """Element ids unique across the whole recipe (F3 patches by id);
    a collision keeps the first and suffixes the rest, with a warning."""
    elements = list(_recipe_elements(recipe))
    every = {e["id"] for e in elements if "id" in e}
    seen: set[str] = set()
    for element in elements:
        if "id" not in element:
            continue
        ident = element["id"]
        if not ID_OK.fullmatch(ident):
            fixed = _safe(ident)[:64]
            warnings.append(f"id {ident!r} -> {fixed!r} (recipe v1 id is [A-Za-z0-9_-], "
                            "1-64 bytes)")
            ident = fixed
        if ident in seen:
            index = 2
            while True:
                suffix = f"_{index}"
                candidate = ident[:64 - len(suffix)] + suffix
                if candidate not in seen and candidate not in every:
                    break
                index += 1
            warnings.append(f"id {ident!r} already used -> {candidate!r}")
            ident = candidate
        element["id"] = ident
        seen.add(ident)


NO_TABLE_HINT = ("tabel mata kuliah tidak terdeteksi — elemen halaman 1 melebihi batas "
                 f"resep {MAX_LIST}")


def _cap(elements: list[dict], name: str, *, has_table: bool = True) -> list[dict]:
    """F4b §3.6: a list over the validator's MAX_LIST is a failure, never a
    silent cut -- a recipe missing half its page is worse than none."""
    if len(elements) > MAX_LIST:
        raise DockitError(
            "TOO_MANY_ELEMENTS",
            f"{name}: {len(elements)} elemen, melebihi batas resep {MAX_LIST}",
            hint=NO_TABLE_HINT if not has_table else
            "resep v1/v2 membatasi setiap daftar 200 elemen; pakai --pages atau periksa tabel")
    return elements


def _cap_tree(elements: list[dict], name: str, *, has_table: bool = True) -> list[dict]:
    """`_cap` on a list and on every `grup` child list in it."""
    _cap(elements, name, has_table=has_table)
    for index, element in enumerate(elements):
        if element["tipe"] == "grup":
            _cap_tree(element["elemen"], f"{name}[{index}].elemen", has_table=has_table)
    return elements


def _counts(recipe: dict) -> dict[str, int]:
    """Elements by tipe, `grup` children included; the `grup` penutup
    itself adds is left out (it is layout, not source content)."""
    counts: dict[str, int] = {}
    for element in _recipe_elements(recipe):
        if element["tipe"] != "grup":
            counts[element["tipe"]] = counts.get(element["tipe"], 0) + 1
    if "tabel_mk" in recipe:
        counts["tabel_mk"] = 1
    return dict(sorted(counts.items()))


def _running_footer(parts: dict, height_pt: float) -> set[int]:
    """`id()`s of runs that repeat text at the same y (FOOTER_TOL_MM) on
    >= 2 pages, in the bottom FOOTER_BAND of the page: a running footer."""
    seen: dict[str, dict[int, list[dict]]] = {}
    for n, (runs, _) in parts.items():
        for run in runs:
            if float(run["y"]) >= (1 - FOOTER_BAND) * height_pt:
                seen.setdefault(run["text"].strip(), {}).setdefault(n, []).append(run)
    ids: set[int] = set()
    for per_page in seen.values():
        if len(per_page) < 2:
            continue
        ys = [float(run["y"]) for runs in per_page.values() for run in runs]
        if max(ys) - min(ys) <= FOOTER_TOL_MM * units.PT_PER_MM:
            ids |= {id(run) for runs in per_page.values() for run in runs}
    return ids


def _blank(runs: list[dict], graphic: list[dict], images: int, low_conf: bool) -> bool:
    """F4b §3.5: no graphics and under BLANK_CHARS characters of text -- or
    an OCR page of low confidence with no more text than that."""
    chars = sum(len(run["text"].strip()) for run in runs)
    if chars >= BLANK_CHARS:
        return False
    # F4b amendment: only graphics the recipe can draw count (a rule, a stroked
    # box); an unstroked fill -- a page background -- draws nothing in a recipe
    drawable = [op for op in graphic if op["op"] == "rule" or op.get("stroke")]
    return low_conf or (not drawable and not images)


def _x_range(element: dict) -> tuple[float, float]:
    """Where an element lies across the page (mm), from the recipe alone."""
    if element["tipe"] == "garis":
        return min(element["x1"], element["x2"]), max(element["x1"], element["x2"])
    if element["tipe"] == "biodata":
        return element["x_label"], element["x_isi"] + element["w_isi"]
    x = float(element.get("x", 0.0))
    return x, x + float(element.get("w") or 0.1)


def _first_lines(runs: list[dict]) -> list[tuple[str, float]]:
    lines = text.lines_of([r for r in runs if text.visible(r)])[:HEAD_REPEAT_LINES]
    return [(" ".join(r["text"].strip() for r in line), units.mm(line[0]["y"])) for line in lines]


def _repeats_head(parts: dict, n: int, head: int, *, tol_mm: float = HEAD_REPEAT_MM) -> bool:
    """B4: does page `n` open with the head page's first lines (same text,
    same y within `tol_mm`) -- the letterhead of another document, not a
    spilled penutup? B4 itself keeps HEAD_REPEAT_MM; F5e's DOKUMEN_GANDA
    check passes NEW_DOCUMENT_MM."""
    head_lines = _first_lines(parts[head][0])
    page_lines = _first_lines(parts[n][0])
    hits = sum(1 for t, y in page_lines if any(t == ht and abs(y - hy) <= tol_mm
                                                for ht, hy in head_lines))
    return hits >= 2



def _page_placeholder(element: dict, n: int, total: int, *,
                      pack_total: int | None = None) -> dict | None:
    """B1: a page-number element with the source page number as {halaman} and
    the source page count (`total` pages drawn, or `pack_total`, the whole
    document's, as printed) as {jumlah_halaman}; None when some number in it
    is neither (then it is not this page's number). A `teks_ganda` is read
    as the text its pieces print together -- "Halaman **2** dari 2" on the
    last page is {halaman} then {jumlah_halaman}, as its `teks` twin. A number
    printed with leading zeros ("Hal. 02") keeps its width: {halaman|nol:2}."""
    counts = {total} | ({pack_total} if pack_total is not None else set())
    pieces = ([p["isi"] for p in element["potongan"]] if element["tipe"] == "teks_ganda"
              else [element.get("isi", "")])
    groups = [g for piece in pieces for g in NUMBER.findall(piece)]
    worded = _page_worded("".join(pieces))
    if any(len(g) > PAGE_DIGITS or (len(g) > 1 and g[0] == "0" and not worded) for g in groups):
        return None     # "0000000001", a year: an identifier, not a page number
    numbers = [int(g) for g in groups]
    if not numbers or n not in numbers or any(x != n and x not in counts for x in numbers):
        return None
    first = [True]      # shared by every piece: the first n is the page, any later one the count

    def pad(group):     # "02" keeps its width: |nol:2 (SIAKAD accepts N 1..4; PAGE_DIGITS is 3, so never more)
        return "|nol:%d" % len(group) if len(group) > 1 and group[0] == "0" else ""

    def one(m):
        x = int(m.group())
        if x == n and (first[0] or n not in counts):
            first[0] = False
            return "{halaman%s}" % pad(m.group())
        return "{jumlah_halaman%s}" % pad(m.group())

    out = dict(element)
    if element["tipe"] == "teks_ganda":
        out["potongan"] = [dict(p, isi=NUMBER.sub(one, p["isi"])) for p in element["potongan"]]
    else:
        out["isi"] = NUMBER.sub(one, element.get("isi", ""))
    return out


def _run_table_base(mk, table_part: list[dict]) -> float:
    """Task 29b-F: where a run table ends on its last page, for the penutup's
    `jarak` (mm) -- the source's own bottom rule when one spans the table
    within a row box under the text (so a penutup line meets the engine's
    verticals at the corners), else the last course's row box, not its text."""
    text_bottom = units.mm(mk.last.body_bottom)
    slack = mk.element["h_baris"] + mk.element["h_pad"]
    x0, x1 = units.mm(mk.last.x0), units.mm(mk.last.x1)
    rules = [e["y1"] for e in table_part
             if e["tipe"] == "garis" and e["y1"] == e["y2"]
             and text_bottom - EDGE_MM <= e["y1"] <= text_bottom + slack
             and min(max(e["x1"], e["x2"]), x1) - max(min(e["x1"], e["x2"]), x0)
             >= mk2.COVER_SHARE * (x1 - x0)]
    if rules:
        return min(rules)
    return max(text_bottom, units.mm(mk.last.bottom))


def _content_below(mk, parts: dict) -> dict[int, float]:
    """review-GD34 #2/#2b: per table page, the top (mm) of the highest text under
    the table that is not the table's own -- a run inside one body column of a
    block and above where the page's last row would end at its tallest row's
    height is the last row's own line hanging under a frame the page cut short."""
    out: dict[int, float] = {}
    by_page = {page[0].page: page for page in (mk.facts.pages or []) if page}
    for m in mk.members:
        if m.page not in parts:
            continue
        cols, reach = [], m.body_bottom
        page = by_page.get(m.page, [])
        courses = [c for bp in page for c in bp.courses]
        if courses:
            reach = max(c.top for c in courses) + max(c.bottom - c.top for c in courses)
        for bp in page:
            cols += bp.cols
        tops = []
        for run in parts[m.page][0]:
            y = float(run["y"])
            if y <= m.body_bottom:
                continue
            x0, x1 = float(run["x"]), float(run["x"]) + text.ink(run)
            own = y < reach and any(a - TOL_PT <= x0 and x1 <= b + TOL_PT for a, b in cols)
            if not own:
                tops.append(units.mm(y))
        if tops:
            out[m.page] = min(tops)
    return out


def _second_tables(mk, wanted: list[int], tambahan_pages: list[int], warnings: list[str],
                   parts: dict | None = None) -> None:
    """FW-D I-1 (owner ruling): a second course table that qualified -- not the
    side-by-side partner (B3), not a copy (B6) -- on a page the recipe draws
    would be printed as static text, the source student's courses on every
    student's document. The recipe has one tabel_mk: fail with
    TABEL_MK_GANDA instead. On a halaman.tambahan page it stays primitives
    with spec B5's `tabel_di_halaman_tambahan` warning.

    F5e: when that table opens on a page of its own (not one of tabel_mk's)
    that repeats the head page's first lines within NEW_DOCUMENT_MM, the PDF
    is several documents printed back to back (holdout31: two students'
    transcripts, the second's head 8.5mm lower -- past B4's HEAD_REPEAT_MM),
    and the failure is DOKUMEN_GANDA.

    F5f: so it is too when that page is a halaman.tambahan -- a second
    document whose head B4 matched within HEAD_REPEAT_MM (`build`): drawn
    as primitives, another student's grades would be frozen into every
    printout. B5's warning stays for a tambahan page under another head."""
    for pages in mk.rivals:
        drawn = [n for n in pages if n in wanted]
        extra = [n for n in drawn if n in tambahan_pages]
        clash = [n for n in drawn if n not in tambahan_pages]
        if (clash or extra) and _new_document(mk, pages[0], parts):
            raise DockitError(
                "DOKUMEN_GANDA",
                f"halaman {pages[0]}: tabel MK kedua (halaman {', '.join(map(str, pages))}) di bawah kepala "
                f"yang sama dengan halaman {mk.first_page}; PDF ini berisi lebih dari satu dokumen dan resep "
                "hanya untuk satu",
                hint="PDF memuat lebih dari satu dokumen (mis. transkrip beberapa mahasiswa, atau salinan "
                     "dokumen yang sama); unggah contoh satu dokumen satu mahasiswa saja")
        for n in extra:
            warnings.append(f"tabel_di_halaman_tambahan: halaman {n} memuat tabel MK kedua; tidak didukung, "
                            "digambar sebagai primitif halaman.tambahan (B5)")
        if clash:
            raise DockitError(
                "TABEL_MK_GANDA",
                f"halaman {clash[0]}: tabel MK kedua (halaman {', '.join(map(str, pages))}) selain tabel_mk "
                f"halaman {', '.join(str(m.page) for m in mk.members)}; resep hanya punya satu tabel_mk dan "
                "baris MK tidak boleh dicetak statis (akan sama untuk setiap mahasiswa)",
                hint="unggah PDF contoh yang setiap halamannya memuat satu tabel MK (mis. transkrip "
                     "tidak per semester, atau tabel tambahan dipisah ke halaman sendiri), atau hubungi "
                     "admin teknis")


def _new_document(mk, page: int, parts: dict | None) -> bool:
    """F5e: does a second course table's first `page` -- not a page of
    tabel_mk's own -- open with the head page's first lines, up to
    NEW_DOCUMENT_MM off (see `_second_tables`)?"""
    head = mk.first_page
    if not parts or head not in parts or page not in parts:
        return False
    if page in {m.page for m in mk.members}:
        return False      # semester tables on one page: the page "repeats" its own head
    return _repeats_head(parts, page, head, tol_mm=NEW_DOCUMENT_MM)


def _cap_batas(mk: dict, halaman: dict, warnings: list[str]) -> None:
    """FW-D I-2: rows never run into what `halaman.pertama`/`halaman.lanjutan`
    print under the table's header (a page number, a running footer -- text; a
    table line kept static there is the table's own, never a limit): each
    `batas_y` is capped at the top of that part's highest such element, less
    BREAK_SLACK_MM. Only lowered; a cap at or above the header is reported and
    left out (the validator needs room for a row)."""
    batas = mk["batas_y"]
    for part in ("pertama", "lanjutan"):
        floor = mk[f"y_{part}"] + mk["h_header"]
        tops = [_top_mm(e) for e in halaman.get(part) or []
                if e.get("tipe") not in ("garis", "kotak") and _top_mm(e) > floor]
        if not tops:
            continue
        cap = round(min(tops) - tabel.BREAK_SLACK_MM, 1)
        if cap >= batas[part]:
            continue
        if cap <= floor:
            warnings.append(f"tabel_mk: batas_y.{part} tidak dibatasi isi halaman.{part} di {min(tops)}mm "
                            "(di atas header tabel)")
            continue
        warnings.append(f"tabel_mk: batas_y.{part} {batas[part]} -> {cap}mm, di atas isi halaman.{part} "
                        f"(nomor halaman/kaki) di {round(min(tops), 1)}mm")
        batas[part] = cap


def _legend_room(recipe: dict, warnings: list[str]) -> None:
    """FW-D M-5: a tabel_daftar's rows are data (the curriculum's scale, the
    prodi's predicates), so it grows with them; a sibling at a fixed `y` under it
    in its x range is what a longer legend runs into. Report the room the source
    left there, in rows (the engine has no "below element k" anchor)."""
    def lists(elements):
        yield elements
        for element in elements:
            if element.get("tipe") == "grup" and isinstance(element.get("elemen"), list):
                yield from lists(element["elemen"])

    parts = [recipe["halaman"].get(k) or [] for k in ("pertama", "lanjutan")]
    parts += [(recipe.get("penutup") or {}).get("elemen") or []]
    for part in parts:
        for elements in lists(part):
            for legend in (e for e in elements if e.get("tipe") == "tabel_daftar" and "y" in e):
                width = (sum(k["w"] for k in legend["kolom"]) * legend.get("bagi", 1)
                         + legend.get("jarak_bagi", 0.0) * (legend.get("bagi", 1) - 1))
                x0, x1 = legend["x"], legend["x"] + width
                bottom = legend["y"] + legend.get("_tinggi", legend["h_header"])
                under = [e for e in elements if e is not legend and "y" in e and e["y"] >= bottom - 0.05
                         and min(_x_range(e)[1], x1) > max(_x_range(e)[0], x0)]
                if not under:
                    continue
                room = round(min(e["y"] for e in under) - bottom, 1)
                rows = int(max(room, 0.0) // legend["h_baris"]) if legend["h_baris"] > 0 else 0
                warnings.append(f"tabel_daftar {legend.get('id', legend.get('sumber'))}: {len(under)} elemen "
                                f"ber-y tetap di bawahnya (rentang x yang sama); ruang {room}mm = {rows} baris "
                                "data lebih sebelum bertumpuk")


def _uses_page_count(recipe: dict) -> bool:
    return "{jumlah_halaman" in json.dumps(recipe["halaman"], ensure_ascii=False)


def build(pack, *, pages: list[int] | None = None, jenis: str | None = None,
          _footer: bool = True) -> SpecResult:
    kosakata = vocab.load(jenis)
    ir = common.build_ir(pack, pages=pages, mode="template")
    warnings: list[str] = [w for w in ir["warnings"] if _relevant(w)]
    if not ir["pages"]:
        raise DockitError("BAD_INPUT", "no pages selected",
                          hint="check --pages against the docpack's page count")
    first = ir["pages"][0]
    width_mm, height_mm = units.mm(first["width"]), units.mm(first["height"])
    if not all(PAPER_MM[0] <= side <= PAPER_MM[1] for side in (width_mm, height_mm)):
        raise DockitError("BAD_INPUT",
                          f"page {first['n']} is {width_mm}x{height_mm}mm; recipe v1 paper is "
                          f"{PAPER_MM[0]:g}-{PAPER_MM[1]:g}mm per side",
                          hint="--target spec cannot describe this paper; use --target "
                               "tcpdf or fpdf")
    for page in ir["pages"][1:]:
        if (page["width"], page["height"]) != (first["width"], first["height"]):
            warnings.append(f"page {page['n']}: size differs from page "
                            f"{first['n']}; recipe v1 has one paper size")

    parts = {page["n"]: _page_parts(pack, page, warnings) for page in ir["pages"]}
    rules = {n: [op for op in graphic if op["op"] == "rule"] for n, (_, graphic) in parts.items()}
    height_pt = float(first["height"])
    low_conf = set(((pack.manifest().get("ocr") or {}).get("low_conf_pages")) or [])
    ignored: dict[int, str] = {}
    for page in ir["pages"]:
        runs, graphic = parts[page["n"]]
        images = sum(1 for op in page["ops"] if op["op"] == "image")
        if _blank(runs, graphic, images, page["n"] in low_conf):
            ignored[page["n"]] = "kosong"
    if len(ignored) == len(ir["pages"]):
        # every page reads as blank (a scan with no usable OCR): ignoring
        # them all would leave nothing -- keep them, as before F4b
        warnings.append("every selected page reads as blank; none ignored")
        ignored = {}
    footer_ids = _running_footer({n: p for n, p in parts.items() if n not in ignored}, height_pt)
    # Which tables codegen draws is decided on the WHOLE document: a
    # --pages subset must not hide the table chain's other members from
    # `tabel.detect` (it skips a chain with any member not eligible).
    whole = common.build_ir(pack, mode="template") if pages else ir
    eligible = {op["id"] for page in whole["pages"] for op in page["ops"]
                if op["op"] == "table" and op.get("id")}
    def is_footer(run) -> bool:
        return id(run) in footer_ids or (
            float(run["y"]) >= (1 - FOOTER_BAND) * height_pt and _page_number(run["text"]))

    def closed(n: int, y_pt: float) -> bool:
        """G-D2 review: text under a table on its page (a penutup, a signature),
        running footers and page numbers aside -- that page's table is closed."""
        return n in parts and any(float(run["y"]) > y_pt and not is_footer(run)
                                  for run in parts[n][0])

    mk = tabel.detect(pack, page_rules=rules, page_height_mm=height_mm,
                      eligible=eligible, warnings=warnings, kosakata=kosakata, closed=closed)
    if mk is None and kosakata is not None:
        # F4b §3.2: no ruled course table -- read an unruled one from the runs
        mk = tabel_runs.detect(
            {n: runs for n, (runs, _) in parts.items() if n not in ignored},
            kosakata=kosakata, page_height_mm=height_mm, warnings=warnings,
            is_footer=is_footer)
    if mk is not None and mk.consumed_runs:
        head_runs = parts[mk.first_page][0]
        for n in sorted(parts):
            if n > mk.last.page and n not in ignored and tabel_runs.is_copy(
                    parts[n][0], head_runs, mk.first_page, kosakata):
                ignored[n] = "salinan"
        # a copy repeats the head page's signature and numbers at the same
        # y: without it, they are no longer a "running" footer
        footer_ids = _running_footer({n: p for n, p in parts.items() if n not in ignored},
                                     height_pt)
    if mk is not None:
        # F4b amendment B6: another chain after this one that repeats it page by page
        # (a translated copy) -- every page of it is a copy, its penutup included
        for n in mk.copy_pages:
            if n not in ignored and n not in {m.page for m in mk.members}:
                ignored[n] = "salinan"
        if mk.copy_pages:
            footer_ids = _running_footer({n: p for n, p in parts.items() if n not in ignored},
                                         height_pt)
    wanted = [page["n"] for page in ir["pages"] if page["n"] not in ignored]
    for n in sorted(ignored):
        warnings.append(f"page {n}: diabaikan ({ignored[n]}; tidak masuk resep)")
    skipped: list[dict] = [{"halaman": n, "alasan": ignored[n]} for n in sorted(ignored)]
    # `mk.members` stays the whole chain (`mk.first_page`, `mk.last` are the
    # table's real first and last pages); `members` is what is drawn here.
    selected = [m for m in mk.members if m.page in wanted] if mk else []
    if mk is not None and len(selected) != len(mk.members):
        left_out = [m.page for m in mk.members if m.page not in wanted]
        if selected:
            warnings.append(f"tabel_mk: --pages leaves out table page(s) {left_out}; "
                            "the component is still measured on the whole table")
        else:
            warnings.append("tabel_mk: no page of the table is selected; no tabel_mk")
            mk = None
    if mk is not None and mk.first_page not in wanted:
        warnings.append(f"tabel_mk: the table's first page ({mk.first_page}) is not "
                        "selected; halaman.pertama gets no content from it")
    mk_ids = ({m.entry["id"] for m in mk.members} | mk.extra_ids) if mk else set()
    members = {m.page: m for m in selected} if mk else {}
    last_table_page = mk.last.page if mk else None
    head_page = mk.first_page if mk else wanted[0]
    taken: set[str] = set()

    # F4b amendment B4/B5: the page after the table's last page is the penutup's
    # spill (unless it opens with the first page's letterhead: a new document);
    # every later page is a halaman.tambahan. A document with no tabel_mk: page 1
    # is halaman.pertama and the rest halaman.tambahan -- unless its vocabulary
    # found a course-table header with no course rows (KHS/KRS without course
    # data, §14.5 E: stays one page, as the trial run rejected it at the gate).
    spill_page = None
    tambahan_pages: list[int] = []
    if mk is None:
        rest = [n for n in wanted if n != head_page]
        if rest and tabel.course_header_only(pack, kosakata, eligible):
            warnings.append("tabel_mk: header tabel MK tanpa baris MK; halaman berikutnya bukan "
                            "halaman.tambahan (dokumen tanpa data MK)")
        else:
            tambahan_pages = rest
    else:
        after = [n for n in wanted if n > last_table_page]
        if after and (head_page not in parts or not _repeats_head(parts, after[0], head_page)):
            spill_page = after[0]
        tambahan_pages = [n for n in after if n != spill_page]
    if mk is not None:
        _second_tables(mk, wanted, tambahan_pages, warnings, parts)
    if len(tambahan_pages) > MAX_TAMBAHAN:
        raise DockitError("TOO_MANY_ELEMENTS",
                          f"halaman.tambahan: {len(tambahan_pages)} halaman, melebihi batas resep "
                          f"{MAX_TAMBAHAN}", hint="pakai --pages untuk memilih halaman")
    # Owner decision 2026-09-27 (spec §14.12): a content page before the table's
    # first page (not blank, not a copy) is a halaman.awal, drawn before
    # halaman.pertama -- no longer `sebelum_tabel` (reported and left out).
    awal_pages = [n for n in wanted if mk is not None and n < mk.first_page]
    if len(awal_pages) > MAX_AWAL:
        raise DockitError("TOO_MANY_ELEMENTS",
                          f"halaman.awal: {len(awal_pages)} halaman, melebihi batas resep "
                          f"{MAX_AWAL}", hint="pakai --pages untuk memilih halaman")
    source_total = len(wanted)
    pack_total = len(whole["pages"])      # review-25 #4: the count the source prints
    # review-23 #1: which table lines the recipe's tabel_mk draws -- read now, from
    # the same facts `mk2.upgrade` reads later, so a line it does not draw is kept
    drawn = dict(mk2.V1_GARIS)
    footer = None
    if mk is not None and mk.facts is not None:
        mk.facts.rules = {n: mk2.strokes(parts[n][1]) for n in parts}
        drawn = mk2.drawn_lines(mk.facts)
        # F5d TP-3: footer rows of the last block go into tabel_mk@2 (`footer`); the rest stay penutup
        footer, inside = tabel.block_footer(mk, warnings) if _footer else (None, [])
        mk.facts.footer_starts = tabel.footer_starts(footer, inside)   # F5f: mk2._widen_prose's bound
        mk.footer_cells = [c for c in mk.footer_cells if not any(c is x for x in inside)]
        mk.footer_rules = tabel.outside_footer(mk.footer_rules, inside)
        footer_bottom = max((units.mm(float(c["bbox"][3])) for c in inside), default=None)

    pertama: list[dict] = []
    lanjutan: list[tuple[int, dict]] = []
    closing: list[tuple[str, int, dict]] = []
    tambahan: dict[int, list[dict]] = {n: [] for n in tambahan_pages}
    awal: dict[int, list[dict]] = {n: [] for n in awal_pages}
    daftar_sample: dict[str, list[dict]] = {}
    gambar_total = 0                     # F5g: slots so far (gambar.MAKS_GAMBAR is per recipe)
    gambar_src: dict[str, str] = {}      # F5g: gambar id -> the docpack image it stands for (preview only)

    for page in ir["pages"]:
        n = page["n"]
        if n in ignored:
            continue
        runs, graphic = parts[n]
        if mk is not None and mk.consumed_runs.get(n):
            taken_runs = mk.consumed_runs[n]
            runs = [run for run in runs if id(run) not in taken_runs]
        page_rules = rules[n]
        member = members.get(n)
        if n in tambahan_pages:
            section = "tambahan"
        elif n in awal_pages:
            section = "awal"
        elif mk is None:
            if n != head_page:
                warnings.append(f"page {n}: skipped -- without a table, recipe v1 "
                                "draws one page only")
                continue
            section = "single"
        elif n == spill_page:
            section = "spill"
        elif member is None:
            warnings.append(f"page {n}: between the table's pages but holds no part "
                            "of it; skipped")
            continue
        else:
            section = "table"
        consumed_rules = set(mk.consumed.get(n, set())) if mk else set()
        top_limit = units.mm(member.top - TOL_PT) if member else None
        bottom_limit = units.mm(member.body_bottom - TOL_PT) if member else None
        left_limit = units.mm(member.x0 - TOL_PT) if member else None
        right_limit = units.mm(member.x1 + TOL_PT) if member else None

        def classify(top_mm: float, x0_mm: float | None = None,
                     x1_mm: float | None = None) -> str:
            """Where an element starts decides its part: above the table,
            under it, or in its band -- and, on the table's last page, a
            band element wholly beside the table (x) goes to the penutup."""
            if section in ("single", "tambahan", "awal", "spill"):
                return {"single": "pertama", "tambahan": "tambahan", "awal": "awal",
                        "spill": "spill"}[section]
            if top_mm < top_limit:
                return "pertama" if n == mk.first_page else "lanjutan"
            if top_mm >= bottom_limit:
                return "closing" if n == last_table_page else "below"
            if (n == last_table_page and x0_mm is not None and member.x1 > member.x0
                    and (x1_mm <= left_limit or x0_mm >= right_limit)):
                return "beside"
            return "band"

        def where_of(element: dict) -> str:
            x0, x1 = _x_range(element)
            return classify(_top_mm(element), x0, x1)

        def run_where(run: dict) -> str:
            return classify(units.mm(run["y"]), units.mm(run["x"]),
                            units.mm(float(run["x"]) + text.ink(run)))

        def dropped(where: str, what: str) -> None:
            if where == "band":
                warnings.append(f"page {n}: {what} inside the table band; dropped")
            else:
                warnings.append(f"page {n}: {what} under the table on a non-final "
                                "table page; dropped (recipe v1 has no page footer)")

        placed: list[tuple[str, dict]] = []
        legends: list[tuple] = []

        # static tables: a component under the table, else primitives
        for entry in _static_tables(pack, n, mk_ids, eligible):
            cells = pack.table_cells(entry["id"]) or []
            where = classify(units.mm(entry["bbox"][1]), units.mm(entry["bbox"][0]),
                             units.mm(entry["bbox"][2]))
            if where in ("band", "below"):
                dropped(where, f"table {entry['id']}")
                continue
            # F4b §4.6: a legend of SIAKAD data (grade scale, predicates) -> tabel_daftar
            found = daftar.build(entry, cells, page_rules, kosakata=kosakata,
                                 warnings=warnings, taken=taken)
            if found is not None:
                legends.append((where, found))
                continue
            component = None
            if where in ("closing", "beside", "spill"):
                component = penutup.rekap(entry, cells, warnings=warnings, taken=taken)
                if component is None:
                    component = penutup.tabel_keterangan(entry, cells, page_rules,
                                                         warnings=warnings, taken=taken)
                    if component is not None and not ops.table_owned_rules(cells, page_rules):
                        warnings.append(f"penutup: tabel_keterangan {entry['id']}: the "
                                        "source has no rules; the engine draws its box "
                                        "and header lines anyway")
                filled = [c for row in cells for c in row if c]
                if component is None and len(filled) == 1:
                    component = penutup.judul_ta(filled[0], warnings=warnings)
            if component is not None:
                consumed_rules |= {id(page_rules[i]) for i in
                                   ops.table_owned_rules(cells, page_rules)}
                placed.append((where, component))
                continue
            prims, owned = _table_primitives(entry, cells, page_rules, warnings)
            consumed_rules |= owned
            placed += [(where, e) for e in prims]

        # legends of one source side by side are one tabel_daftar (bagi 2-3)
        where_by_id = {found[0]["id"]: where for where, found in legends}
        for element, sumber, rows, owned in daftar.merge([found for _, found in legends]):
            where = where_by_id[element["id"]]      # a merged legend keeps its first half's id
            if sumber in daftar_sample:
                warnings.append(f"tabel_daftar {sumber}: legenda kedua dengan sumber yang sama; "
                                "data contoh memakai legenda pertama")
            else:
                daftar_sample[sumber] = rows
            consumed_rules |= owned
            placed.append((where, element))

        # footer rows of the main table (last page): judul_ta, else primitives
        if mk and member is mk.last and mk.footer_cells:
            leftover = []
            footer_rules = list(mk.footer_rules)
            for cell in mk.footer_cells:
                component = penutup.judul_ta(cell, warnings=warnings)
                if component is None:
                    leftover.append(cell)
                    continue
                placed.append(("closing", component))
                band = (cell["bbox"][1] - TOL_PT, cell["bbox"][3] + TOL_PT)
                footer_rules = [r for r in footer_rules
                                if not (band[0] <= r["y"] and r["y"] + r["h"] <= band[1])]
            for rule in footer_rules:
                element = graphics.garis(rule, warnings=warnings)
                if element:
                    placed.append(("closing", element))
            if leftover:
                warnings.append(f"tabel_mk: {len(leftover)} footer cell(s) not a "
                                "judul_ta; drawn as teks in penutup")
            for element in text.elements(_cell_runs(leftover, warnings), page=n,
                                         align_of=lambda r: None, warnings=warnings):
                element["id"] = f"footer_{element['id']}"
                placed.append(("closing", element))

        # F4b amendment B1: a page number in the page's top or bottom band is kept,
        # its numbers as {halaman}/{jumlah_halaman} (halaman.* only; in the penutup
        # it is dropped -- the last page is numbered by halaman.lanjutan)
        # -- read per chunk of a band line, so a number set in its own face
        # ("Halaman **2** dari 2") is one teks_ganda, not three stray runs
        consumed_runs: set[int] = set()
        band_runs = [run for run in runs
                     if not (FOOTER_BAND * height_pt < float(run["y"]) < (1 - FOOTER_BAND) * height_pt)]
        for chunk, alone in ((c, len(cs) == 1) for line in text.lines_of(band_runs)
                             for cs in [list(text.chunks(line))] for c in cs):
            value = "".join(piece for piece, _ in text._joined(chunk)).strip()
            if not _page_number(value) or len(value) > PAGE_TEXT:
                continue
            where = classify(units.mm(min(float(r["y"]) for r in chunk)), units.mm(chunk[0]["x"]),
                             units.mm(float(chunk[-1]["x"]) + text.ink(chunk[-1])))
            if (where in ("closing", "spill") and not alone
                    and NUMBER.fullmatch(re.sub(r"[\s.():-]", "", value))):
                continue      # FW-D M-1: a bare number beside other text on its line is a value
            target = {"pertama": "pertama", "lanjutan": "lanjutan", "tambahan": "tambahan",
                      "awal": "awal", "spill": "lanjutan"}.get(where)
            if section == "table" and where in ("closing", "below", "band", "beside"):
                target = "pertama" if n == mk.first_page else "lanjutan"
            numbered = None
            if target is not None:
                found = text.elements(chunk, page=n, align_of=_align_lookup(page), warnings=warnings)
                if len(found) == 1:
                    numbered = _page_placeholder(found[0], n, source_total, pack_total=pack_total)
            if numbered is None:
                if (where in ("closing", "spill") and _page_like(value)
                        and not NUMBER.fullmatch(re.sub(r"[\s.():-]", "", value))):
                    # §3.4: a page number in the penutup's band is never penutup (a bare
                    # number -- a NIP, "( 0612345678 )", ": 1234567890", ": 144", a total --
                    # is ordinary text: G-D6, B1's `_page_like`; review-GD567 M4 strips ":")
                    consumed_runs |= {id(r) for r in chunk}
                    warnings.append(f"page {n}: footer/nomor halaman {value[:40]!r} "
                                    "bukan penutup; dibuang")
                continue      # not this page's number: ordinary text
            consumed_runs |= {id(r) for r in chunk}
            numbered["id"] = f"halaman_p{n}"
            if target in ("pertama", "tambahan", "awal"):
                placed.append((target, numbered))
            else:
                lanjutan.append((n, numbered))

        # text: biodata on the first page (and on halaman.awal/tambahan), ttd in
        # the closing part, teks for the rest
        if n == head_page or section in ("tambahan", "awal"):
            head_runs = [r for r in runs if id(r) not in consumed_runs
                         and classify(units.mm(r["y"])) in ("pertama", "tambahan", "awal")]
            found, bio_runs = biodata.detect(head_runs, warnings=warnings, taken=taken)
            consumed_runs |= bio_runs
            placed += [(section if section in ("tambahan", "awal") else "pertama", e)
                       for e in found]
        # F4b §3.4: a running footer is never penutup
        for run in [r for r in runs if id(r) not in consumed_runs]:
            if run_where(run) in ("closing", "spill") and id(run) in footer_ids:
                warnings.append(f"page {n}: footer/nomor halaman {run['text'].strip()[:40]!r} "
                                "bukan penutup; dibuang")
                consumed_runs.add(id(run))
        closing_runs = [r for r in runs if id(r) not in consumed_runs
                        and run_where(r) in ("closing", "beside", "spill")]
        signatures, signed = penutup.ttd_blocks(closing_runs, warnings=warnings)
        consumed_runs |= signed
        for element in signatures:
            where = where_of(element)
            if where == "band" and n == last_table_page and _bottom_mm(element) > bottom_limit:
                # review-4 #4: a signature that starts beside the table (a date line)
                # and goes on under it is never band -- it opens the penutup instead
                where = "beside"
            placed.append((where, element))

        # F5g W3 (H14): a numbered legend justified with a hanging indent -> one teks_multi
        # (never in the penutup: its elements keep fixed offsets from each other)
        paragraphs, used = paragraf.detect(
            [r for r in runs if id(r) not in consumed_runs
             and run_where(r) in ("pertama", "lanjutan", "tambahan", "awal")], page=n, warnings=warnings)
        consumed_runs |= used
        placed += [(where_of(element), element) for element in paragraphs]

        # F5g W2: images -> gambar slots naming a SIAKAD asset key (never the image itself).
        # Known limit: an image the PDF clips is placed at its unclipped box.
        frames = [g for g in graphic if g["op"] == "box"]
        bio = [(_top_mm(e), _bottom_mm(e)) for w_, e in placed if e["tipe"] == "biodata"]
        # biodata counts as photo evidence on the table's first page only; no ttd block is
        # looked for on a single/tambahan/awal page (its runs are never "closing"), so a
        # photo there needs a tight frame or a label
        bio_rows = ((min(b[0] for b in bio), max(b[1] for b in bio))
                    if bio and section == "table" and n == head_page else None)
        candidates = []
        for k, op in enumerate(op for op in page["ops"] if op["op"] == "image"):
            probe = gambar.element(op, "logo_institusi", "")
            sumber = gambar.role(op, page_h_pt=float(page["height"]), signatures=signatures,
                                 frames=frames, runs=runs, biodata=bio_rows,
                                 closing=where_of(probe) in ("closing", "spill", "beside"),
                                 jenis=kosakata.jenis if kosakata is not None else jenis)
            if sumber is None:
                warnings.append(f"page {n}: gambar {op['name']}: peran tidak dikenali (bukan logo/foto/ttd "
                                "menurut posisi dan ukurannya); tidak masuk resep")
                continue
            candidates.append((dict(op, _k=k), sumber))
        kept, extra = gambar.choose(candidates, runs)
        for op, sumber in extra:
            warnings.append(f"page {n}: gambar {op['name']}: {sumber} sudah ada di halaman ini "
                            "(satu per halaman); tidak masuk resep")
        for op, sumber in kept:
            if gambar_total >= gambar.MAKS_GAMBAR:
                warnings.append(f"page {n}: gambar {op['name']}: melebihi batas {gambar.MAKS_GAMBAR} "
                                "gambar per resep; tidak masuk resep")
                continue
            gambar_total += 1
            element = gambar.element(op, sumber, f"gambar_p{n}_{op['_k'] + 1}")
            gambar_src[element["id"]] = op["name"]
            placed.append((where_of(element), element))

        rest_runs = [r for r in runs if id(r) not in consumed_runs]
        for element in text.elements(rest_runs, page=n, align_of=_align_lookup(page),
                                     warnings=warnings):
            placed.append((where_of(element), element))

        free = [op for op in graphic if not (op["op"] == "rule" and id(op) in consumed_rules)]
        block_bottoms = []
        if mk is not None and mk.facts is not None and member is not None:
            for bp in next((p for p in mk.facts.pages if p and p[0].page == n), []):
                block_bottoms.append((units.mm(bp.x0), units.mm(bp.x1), units.mm(bp.body_bottom)))
        for element in graphics.elements(free, warnings=warnings):
            if (element["tipe"] == "garis" and element["y1"] == element["y2"]
                    and drawn["isi_luar"] in ("kotak", "bawah") and any(
                    x0 - 1.0 <= min(element["x1"], element["x2"]) and max(element["x1"], element["x2"]) <= x1 + 1.0
                    and abs(element["y1"] - bottom) <= 1.0 for x0, x1, bottom in block_bottoms)):
                continue    # a block's own bottom line: tabel_mk@2 draws it (garis_tabel)
            y_top, y_low = min(element.get("y1", 0.0), element.get("y2", 0.0)), \
                max(element.get("y1", 0.0), element.get("y2", 0.0))
            if (member is not None and element["tipe"] == "garis"
                    and element["x1"] == element["x2"]
                    and left_limit - BORDER_REACH_MM <= element["x1"] <= right_limit + BORDER_REACH_MM
                    and y_top < bottom_limit and y_low > top_limit):
                outer = (element["x1"] <= units.mm(member.x0) + EDGE_MM
                         or element["x1"] >= units.mm(member.x1) - EDGE_MM)
                if y_low <= units.mm(member.header_bottom) + TABLE_TOP_REACH_MM:
                    is_drawn = drawn["header_luar"] == "kotak" if outer else drawn["header_dalam"]
                else:
                    is_drawn = drawn["isi_luar"] in ("kotak", "samping") if outer else drawn["isi_vertikal"]
                if not is_drawn:
                    if n == last_table_page:
                        # review-23 #1: a table line the recipe's tabel_mk does not draw
                        # (garis_tabel) is kept whole, where the source drew it
                        warnings.append(f"page {n}: garis tabel x {element['x1']}mm tidak digambar "
                                        "tabel_mk (garis_tabel); digambar statis")
                        placed.append(("pertama" if n == mk.first_page else "lanjutan", element))
                        continue
                else:
                    # a run table's rows end a row box under their text, not at it
                    slack = (mk.element["h_baris"] + mk.element["h_pad"]) if mk.consumed_runs else 1.0
                    if n == last_table_page and y_low > units.mm(member.body_bottom) + slack:
                        # a table border drawn on down past the course rows (footer rows,
                        # a summary box): its part under the rows is penutup, the rest the table's
                        element = dict(element, y1=round(max(bottom_limit, units.mm(member.body_bottom)), 1),
                                       y2=y_low)
                        placed.append(("closing", element))
                        continue
                    if y_top >= top_limit - TABLE_TOP_REACH_MM:
                        # Task 29b-E: tabel_mk draws this line on every row of every page
                        # (garis_tabel), as long as the rows run -- not page content
                        continue
            placed.append((where_of(element), element))

        beside = [element for where, element in placed if where == "beside"]
        if beside:
            # F4b §3.4 / §13.12: the course rows are dynamic, so what sits
            # beside the table cannot keep its place against them; it opens
            # the penutup instead, its own order and x kept.
            base_mm = units.mm(member.body_bottom)
            lift = min(_top_mm(e) for e in beside) - base_mm
            for element in beside:
                warnings.append(f"page {n}: {element['tipe']} {_label(element)} beside the "
                                "table (di_samping_tabel); moved to the top of penutup")
            placed = [(where, element) for where, element in placed if where != "beside"]
            lifted = [graphics.shift(element, lift) for element in beside]
            # review-4 #1: what sits under the table where the lifted block now
            # lies (x) moves down under it, together, keeping its own spacing
            spans = [_x_range(e) for e in lifted]
            under = [i for i, (where, e) in enumerate(placed) if where == "closing" and any(
                min(x1, s1) - max(x0, s0) > 0 for x0, x1 in [_x_range(e)] for s0, s1 in spans)]
            if under:
                push = (max(_bottom_mm(e) for e in lifted) + STACK_GAP_MM
                        - min(_top_mm(placed[i][1]) for i in under))
                if push > 0:
                    for i in under:
                        placed[i] = ("closing", graphics.shift(placed[i][1], -push))
                    warnings.append(f"page {n}: {len(under)} penutup element(s) under the table "
                                    f"moved down {round(push, 1)}mm, under the content beside it "
                                    "(di_samping_tabel)")
            placed += [("closing", element) for element in lifted]

        for where, element in placed:
            if where in ("band", "below"):
                dropped(where, f"{element['tipe']} {_label(element)}")
            elif where == "pertama":
                pertama.append(element)
            elif where == "lanjutan":
                lanjutan.append((n, element))
            elif where == "tambahan":
                tambahan[n].append(element)
            elif where == "awal":
                awal[n].append(element)
            else:
                closing.append((section, n, element))

    continuation = [m.page for m in selected if m.page != mk.first_page] if mk else []
    if spill_page is not None:
        continuation = continuation + [spill_page]   # halaman.lanjutan is drawn on the penutup page too
    recipe = {
        "versi": 1,
        "kertas": {"ukuran": sorted([width_mm, height_mm]),
                   "orientasi": first["orient"], "margin": list(DEFAULT_MARGIN)},
        "kop": "preprinted",
        "font_default": _font_default(ir["pages"], warnings),
        "halaman": {
            "pertama": _cap_tree(graphics.latar_dulu(sorted(pertama, key=_top_mm)), "halaman.pertama",
                                 has_table=mk is not None),
            "lanjutan": _cap_tree(graphics.latar_dulu(_lanjutan(lanjutan, continuation, warnings)),
                                  "halaman.lanjutan"),
        },
    }
    if awal_pages:
        recipe["halaman"]["awal"] = [
            {"elemen": _cap_tree(graphics.latar_dulu(sorted(awal[n], key=_top_mm)), f"halaman.awal[{i}].elemen")}
            for i, n in enumerate(awal_pages)]
        for i, n in enumerate(awal_pages):
            warnings.append(f"page {n}: halaman.awal[{i}] (sebelum tabel; digambar sebelum "
                            "halaman.pertama)")
    if tambahan_pages:
        recipe["halaman"]["tambahan"] = [
            {"elemen": _cap_tree(graphics.latar_dulu(sorted(tambahan[n], key=_top_mm)), f"halaman.tambahan[{i}].elemen")}
            for i, n in enumerate(tambahan_pages)]
        for i, n in enumerate(tambahan_pages):
            warnings.append(f"page {n}: halaman.tambahan[{i}] (B5)")
    urutan = []
    if mk is not None:
        urutan = awal_pages + [m.page for m in selected]
        spill_part = [e for kind, _n, e in closing if kind == "spill"]
        if spill_page is not None and not selected[1:]:
            # B2: no continuation page -- the penutup's page is the real lanjutan page
            top = min((_top_mm(e) for e in spill_part), default=None)
            if top is not None and top + mk.element["h_header"] < mk.element["batas_y"]["lanjutan"]:
                mk.element["y_lanjutan"] = round(top, 1)
        recipe["tabel_mk"] = mk.element
        if mk.facts is not None:
            # review-GD34 #2: what each table page prints under the table (a page line,
            # a footer) -- a raised batas_y never reaches into it
            mk.facts.content_below = _content_below(mk, parts)
            # F4b amendment §14.5 A: tabel_mk@2 when the source needs it (lowest component otherwise)
            recipe["tabel_mk"] = mk2.upgrade(mk.element, mk.facts, warnings=warnings,
                                             force=_uses_page_count(recipe), footer=footer)
        # Task 23: the element as the recipe has it -- the upgrade may move the
        # unruled header zone (y_pertama/y_lanjutan)
        drawn_mk = recipe["tabel_mk"]
        _cap_batas(drawn_mk, recipe["halaman"], warnings)
        _check_overlap(recipe["halaman"]["pertama"], drawn_mk["y_pertama"],
                       "halaman.pertama", "tabel_mk.y_pertama", warnings,
                       below_mm=drawn_mk["batas_y"]["pertama"])
        _check_overlap(recipe["halaman"]["lanjutan"], drawn_mk["y_lanjutan"],
                       "halaman.lanjutan", "tabel_mk.y_lanjutan", warnings,
                       below_mm=drawn_mk["batas_y"]["lanjutan"])
        if last_table_page not in wanted:
            warnings.append(f"penutup: the table's last page ({last_table_page}) is not "
                            f"selected; no penutup ({len(closing)} element(s) after the "
                            "table left out)")
        else:
            base = units.mm(mk.last.body_bottom)
            table_part = [e for kind, _n, e in closing if kind == "table"]
            if mk.consumed_runs:
                base = _run_table_base(mk, table_part)
            if footer is not None and footer_bottom is not None:
                base = max(base, footer_bottom)     # F5d: the table (its footer) ends there
            before = len(warnings)
            block = penutup.compose(table_part, base, warnings=warnings, spill=spill_part,
                                    y_lanjutan=recipe["tabel_mk"]["y_lanjutan"],
                                    y_maxpage=height_mm - Y_MAXPAGE_MM)
            if mk.last.col_rows and any(units.mm(float(c["bbox"][1])) < base - EDGE_MM
                                        for c in mk.footer_cells):
                # G-D1: the footer cells of a block sat beside the longer block's
                # last courses; the penutup cannot, so they open it under the table
                warnings[before:] = [
                    w + "; sel footer satu blok di samping baris MK blok lain yang lebih "
                        "panjang, digambar di bawah tabel"
                    if w.startswith("penutup: jarak") and "clamped" in w else w
                    for w in warnings[before:]]
            if block:
                _cap_tree(block["elemen"], "penutup.elemen")
                recipe["penutup"] = block
                for part in (table_part, spill_part):   # each is its own page's part
                    _check_penutup_fits(part, height_mm, recipe["tabel_mk"]["y_lanjutan"], warnings)
            if spill_page is not None:
                if block and spill_part:
                    urutan.append(spill_page)       # the penutup's spilled part: a page of its own
                elif not spill_part:
                    # review-25 #3: nothing but a footer or a page number on it -- no page is drawn
                    warnings.append(f"page {spill_page}: diabaikan (kosong; hanya footer/nomor "
                                    "halaman, tidak ada penutup yang tumpah)")
                    skipped.append({"halaman": spill_page, "alasan": "kosong"})
    else:
        urutan = [head_page]
    urutan += tambahan_pages

    _legend_room(recipe, warnings)
    _fit_paper(recipe, width_mm, height_mm, warnings=warnings)
    _unique_ids(recipe, warnings=warnings)
    for element in _recipe_elements(recipe):
        element.pop("_tinggi", None)
    # F4b amendment §14.2 item 4: "versi": 2 only when the recipe uses a v2 feature
    recipe = versi.apply(recipe, kosakata.jenis if kosakata is not None else jenis)
    stats = {"target": "spec", "pages": len(ir["pages"]), "elements": _counts(recipe)}
    slots = [{"id": e["id"], "sumber": e["sumber"], "gambar": gambar_src[e["id"]]}
             for e in _recipe_elements(recipe) if e["tipe"] == "gambar" and e["id"] in gambar_src]
    if slots:
        # F5g: which docpack image each gambar slot was read from -- for a sandboxed
        # preview (custom-report-ai) and the corpus gate only, never part of the recipe
        stats["gambar"] = slots
    if skipped:
        stats["halaman_diabaikan"] = sorted(skipped, key=lambda item: item["halaman"])
    # B6: the source page each rendered page stands for, in render order
    stats["urutan_halaman"] = urutan
    overflow = mk2.footer_overflow(recipe["tabel_mk"]) if "tabel_mk" in recipe else None
    if overflow is not None:
        # F5d: a footer PdfSpecValidator rejects is not emitted -- the recipe is
        # built again with those rows as penutup (as before TP-3)
        again = build(pack, pages=pages, jenis=jenis, _footer=False)
        again.warnings.append(f"tabel_mk: footer blok terakhir tidak muat ({overflow}); "
                              "baris footer tetap di penutup")
        return again
    return SpecResult(recipe=recipe, sample={"content": mk.sample if mk else [], **daftar_sample},
                      warnings=common._dedupe(warnings), stats=stats)
