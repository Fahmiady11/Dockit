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

A page number is never `halaman.lanjutan` (v1 has no page placeholder).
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
from . import biodata, daftar, graphics, mk2, penutup, tabel, tabel_runs, text, units, versi
from . import kosakata as vocab

DEFAULT_MARGIN = [10.0, 10.0, 10.0]
DEFAULT_FONT = ["Arial", "", 9.0]
TOL_PT = 1.5
STACK_GAP_MM = 3.0
Y_MAXPAGE_MM = 8.0       # SKEMA: y_maxpage = page height - 8
MAX_LIST = 200           # PdfSpecValidator: every list <= 200 items
PAPER_MM = (50.0, 1500.0)  # PdfSpecValidator: kertas.ukuran, each side
IDENT = re.compile(r"[^A-Za-z0-9_-]")
ID_OK = re.compile(r"[A-Za-z0-9_-]{1,64}")
FOOTER_BAND = 0.15       # a running footer lies in the bottom 15% of the page ...
FOOTER_TOL_MM = 1.0      # ... at the same y (this close) on >= 2 pages
BLANK_CHARS = 20         # a page with fewer characters of text (and no graphics) is blank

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
    images = [op for op in page["ops"] if op["op"] == "image"]
    if images:
        warnings.append(f"page {page['n']}: {len(images)} image(s) skipped "
                        "(gambar belum ada di v1; F4)")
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


def _signature(element) -> str:
    """What makes two continuation-page elements the same header: kind,
    text, face and position to 0.5mm. Not `w`/`h`: the template IR's run
    width is the room up to the next piece, which differs page to page,
    and floats drift ~0.1mm."""
    tipe = element["tipe"]
    if tipe in ("garis", "kotak"):
        keys = ("x1", "y1", "x2", "y2") if tipe == "garis" else ("x", "y", "w", "h")
        return json.dumps([tipe] + [_half_mm(element[k]) for k in keys])
    pieces = ([[p["isi"], p.get("font"), p.get("warna")] for p in element["potongan"]]
              if tipe == "teks_ganda" else [[_plain(element), element.get("font"),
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


def _lanjutan(items: list[tuple[int, dict]], pages: list[int],
              warnings: list[str]) -> list[dict]:
    """Continuation-page content above the table: it is a page header only
    when it repeats on the continuation pages (or there is only one such
    page, which cannot tell a header from one-off content). A page number
    never is: recipe v1 has no page placeholder, so it would print the
    same number on every page."""
    kept_items = []
    for n, element in items:
        value = _plain(element)
        if value and _page_number(value):
            warnings.append(f"halaman.lanjutan: nomor halaman {value[:40]!r} dibuang "
                            "(SKEMA v1 tanpa placeholder halaman)")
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
    for n, element in items:
        seen.setdefault(_signature(element), set()).add(n)
    out, reported = [], set()
    for n, element in items:
        signature = _signature(element)
        on = seen[signature]
        what = f"page {n}: {element['tipe']} {_label(element)} above the continued table"
        if n == ref:
            if len(on) > 1:
                out.append(element)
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


def _stack_after(items: list[tuple[int, dict]], table_part: list[dict], base_mm: float,
                 warnings: list[str], *, budget_mm: float | None = None) -> list[dict]:
    """Pages after the last table page, stacked under the closing part.

    The penutup is drawn whole, on a fresh page when it does not fit
    under the table, so it can be no taller than `budget_mm` (page height
    - 8 - y_lanjutan). Stacking stops at the first page that would take
    it past that; that page and every later one are dropped, with a
    warning."""
    if not items:
        return []
    cursor = max((_bottom_mm(e) for e in table_part), default=base_mm) + STACK_GAP_MM
    start = min((_top_mm(e) for e in table_part), default=None)
    out = []
    for n in sorted({n for n, _ in items}):
        page_items = [e for m, e in items if m == n]
        top = min(_top_mm(e) for e in page_items)
        moved = [graphics.shift(e, top - cursor) for e in page_items]
        bottom = max(_bottom_mm(e) for e in moved)
        first = min(_top_mm(e) for e in moved) if start is None else start
        if budget_mm is not None and bottom - first > budget_mm:
            warnings.append(f"penutup: halaman {n}+ tidak muat, dibuang")
            break
        start = first
        out += moved
        cursor = bottom + STACK_GAP_MM
        warnings.append(f"page {n}: content after the table's last page stacked "
                        "into penutup")
    return out


def _walk(elements):
    for element in elements:
        yield element
        if element["tipe"] == "grup":
            yield from _walk(element["elemen"])


def _recipe_elements(recipe: dict):
    yield from _walk(recipe["halaman"]["pertama"])
    yield from _walk(recipe["halaman"].get("lanjutan") or [])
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
    chars = len(" ".join(run["text"].strip() for run in runs))
    if chars >= BLANK_CHARS:
        return False
    return low_conf or (not graphic and not images)


def _x_range(element: dict) -> tuple[float, float]:
    """Where an element lies across the page (mm), from the recipe alone."""
    if element["tipe"] == "garis":
        return min(element["x1"], element["x2"]), max(element["x1"], element["x2"])
    if element["tipe"] == "biodata":
        return element["x_label"], element["x_isi"] + element["w_isi"]
    x = float(element.get("x", 0.0))
    return x, x + float(element.get("w") or 0.1)


def build(pack, *, pages: list[int] | None = None, jenis: str | None = None) -> SpecResult:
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
    mk = tabel.detect(pack, page_rules=rules, page_height_mm=height_mm,
                      eligible=eligible, warnings=warnings, kosakata=kosakata)
    if mk is None and kosakata is not None:
        # F4b §3.2: no ruled course table -- read an unruled one from the runs
        mk = tabel_runs.detect(
            {n: runs for n, (runs, _) in parts.items() if n not in ignored},
            kosakata=kosakata, page_height_mm=height_mm, warnings=warnings,
            is_footer=lambda run: id(run) in footer_ids or (
                float(run["y"]) >= (1 - FOOTER_BAND) * height_pt and _page_number(run["text"])))
    if mk is not None and mk.consumed_runs:
        head_runs = parts[mk.first_page][0]
        for n in sorted(parts):
            if n > mk.last.page and n not in ignored and tabel_runs.is_copy(
                    parts[n][0], n, head_runs, mk.first_page, kosakata):
                ignored[n] = "salinan"
        # a copy repeats the head page's signature and numbers at the same
        # y: without it, they are no longer a "running" footer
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

    pertama: list[dict] = []
    lanjutan: list[tuple[int, dict]] = []
    closing: list[tuple[str, int, dict]] = []
    daftar_sample: dict[str, list[dict]] = {}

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
        if mk is None:
            if n != wanted[0]:
                warnings.append(f"page {n}: skipped -- without a table, recipe v1 "
                                "draws one page only")
                continue
            section = "single"
        elif n > last_table_page:
            section = "after"
        elif n < mk.first_page:
            warnings.append(f"page {n}: before the table's first page; skipped "
                            "(halaman_sebelum_tabel)")
            skipped.append({"halaman": n, "alasan": "sebelum_tabel"})
            continue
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
            if section == "single":
                return "pertama"
            if section == "after":
                return "closing"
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
            if where in ("closing", "beside"):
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

        # text: biodata on the first page, ttd in the closing part, teks for the rest
        consumed_runs: set[int] = set()
        if n == head_page:
            head_runs = [r for r in runs if classify(units.mm(r["y"])) == "pertama"]
            found, consumed_runs = biodata.detect(head_runs, warnings=warnings, taken=taken)
            placed += [("pertama", e) for e in found]
        # F4b §3.4: a running footer, or a page number in the page's top or
        # bottom band (in prose "halaman 2" is text), is never penutup
        for run in [r for r in runs if id(r) not in consumed_runs]:
            in_band = not (FOOTER_BAND * height_pt < float(run["y"]) < (1 - FOOTER_BAND) * height_pt)
            if run_where(run) == "closing" and (id(run) in footer_ids
                                                or (in_band and _page_number(run["text"]))):
                warnings.append(f"page {n}: footer/nomor halaman {run['text'].strip()[:40]!r} "
                                "bukan penutup; dibuang")
                consumed_runs.add(id(run))
        closing_runs = [r for r in runs if id(r) not in consumed_runs
                        and run_where(r) in ("closing", "beside")]
        signatures, signed = penutup.ttd_blocks(closing_runs, warnings=warnings)
        consumed_runs |= signed
        placed += [(where_of(e), e) for e in signatures]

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
            if element["tipe"] == "garis" and element["y1"] == element["y2"] and any(
                    x0 - 1.0 <= min(element["x1"], element["x2"]) and max(element["x1"], element["x2"]) <= x1 + 1.0
                    and abs(element["y1"] - bottom) <= 1.0 for x0, x1, bottom in block_bottoms):
                continue    # a block's own bottom line: tabel_mk@2 draws it (garis_tabel)
            if (member is not None and n == last_table_page and element["tipe"] == "garis"
                    and element["x1"] == element["x2"]
                    and left_limit - 1.0 <= element["x1"] <= right_limit + 1.0
                    and min(element["y1"], element["y2"]) < bottom_limit
                    and max(element["y1"], element["y2"]) > units.mm(member.body_bottom) + 1.0):
                # a table border drawn on down past the course rows (footer rows,
                # a summary box): its part under the rows is penutup, the rest the table's
                element = dict(element, y1=round(max(bottom_limit, units.mm(member.body_bottom)), 1),
                               y2=max(element["y1"], element["y2"]))
                placed.append(("closing", element))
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
            placed += [("closing", graphics.shift(element, lift)) for element in beside]

        for where, element in placed:
            if where in ("band", "below"):
                dropped(where, f"{element['tipe']} {_label(element)}")
            elif where == "pertama":
                pertama.append(element)
            elif where == "lanjutan":
                lanjutan.append((n, element))
            else:
                closing.append((section, n, element))

    continuation = [m.page for m in selected if m.page != mk.first_page] if mk else []
    recipe = {
        "versi": 1,
        "kertas": {"ukuran": sorted([width_mm, height_mm]),
                   "orientasi": first["orient"], "margin": list(DEFAULT_MARGIN)},
        "kop": "preprinted",
        "font_default": _font_default(ir["pages"], warnings),
        "halaman": {
            "pertama": _cap_tree(sorted(pertama, key=_top_mm), "halaman.pertama",
                                 has_table=mk is not None),
            "lanjutan": _cap_tree(_lanjutan(lanjutan, continuation, warnings),
                                  "halaman.lanjutan"),
        },
    }
    if mk is not None:
        recipe["tabel_mk"] = mk.element
        if mk.facts is not None:
            # F4b amendment §14.5 A: tabel_mk@2 when the source needs it (lowest component otherwise)
            mk.facts.rules = {n: mk2.strokes(parts[n][1]) for n in parts}
            recipe["tabel_mk"] = mk2.upgrade(mk.element, mk.facts, warnings=warnings)
        _check_overlap(recipe["halaman"]["pertama"], mk.element["y_pertama"],
                       "halaman.pertama", "tabel_mk.y_pertama", warnings,
                       below_mm=mk.element["batas_y"]["pertama"])
        _check_overlap(recipe["halaman"]["lanjutan"], mk.element["y_lanjutan"],
                       "halaman.lanjutan", "tabel_mk.y_lanjutan", warnings,
                       below_mm=mk.element["batas_y"]["lanjutan"])
        if last_table_page not in wanted:
            warnings.append(f"penutup: the table's last page ({last_table_page}) is not "
                            f"selected; no penutup ({len(closing)} element(s) after the "
                            "table left out)")
        else:
            base = units.mm(mk.last.body_bottom)
            table_part = [e for kind, _n, e in closing if kind == "table"]
            after = _stack_after([(n, e) for kind, n, e in closing if kind == "after"],
                                 table_part, base, warnings,
                                 budget_mm=height_mm - Y_MAXPAGE_MM - mk.element["y_lanjutan"])
            block = penutup.compose(table_part + after, base, warnings=warnings)
            if block:
                _cap_tree(block["elemen"], "penutup.elemen")
                recipe["penutup"] = block
                _check_penutup_fits(table_part + after, height_mm,
                                    mk.element["y_lanjutan"], warnings)

    _fit_paper(recipe, width_mm, height_mm, warnings=warnings)
    _unique_ids(recipe, warnings=warnings)
    for element in _recipe_elements(recipe):
        element.pop("_tinggi", None)
    # F4b amendment §14.2 item 4: "versi": 2 only when the recipe uses a v2 feature
    recipe = versi.apply(recipe, kosakata.jenis if kosakata is not None else jenis)
    stats = {"target": "spec", "pages": len(ir["pages"]), "elements": _counts(recipe)}
    if skipped:
        stats["halaman_diabaikan"] = sorted(skipped, key=lambda item: item["halaman"])
    return SpecResult(recipe=recipe, sample={"content": mk.sample if mk else [], **daftar_sample},
                      warnings=common._dedupe(warnings), stats=stats)
