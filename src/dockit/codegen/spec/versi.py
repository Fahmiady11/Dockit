"""Which recipe version a recipe needs (F4b amendment §14.2 items 4-5).

`fitur_v2(recipe)` is the Python twin of SIAKAD's
`PdfSpecValidator::fiturV2()`: the paths of every v2 feature a recipe uses
(`tabel_daftar`, `tabel_mk@2`, `halaman.awal`, `halaman.tambahan`,
`{halaman}` / `{jumlah_halaman}` in `halaman.*` text -- including
`tabel_keterangan` headers, `sebutan`/`sebutan_en` and cells -- a `teks_ganda`
with no newline in any piece (FW-S I-1, SIAKAD 8b4ebdea6a), the new
`biodata`/`rekap` style fields, a `tabel_daftar.garis` object, and F5g's fields --
`kotak.isi_warna`/`tepi`, `garis.tebal`, every `gambar`, `teks.spasi_huruf`,
`teks_multi.inden_gantung` and `teks_multi.align` "J"). Empty means the recipe can stay
`"versi": 1` and still print on a SIAKAD with the old engine.
`tests/test_codegen_spec_versi.py` checks both twins on the same fixtures.
"""

import re

BIODATA_V2 = ("gaya_label", "warna_label", "warna_isi")
BARIS_BIODATA_V2 = ("gaya_label", "warna_isi", "en_offset_label")
REKAP_V2 = ("warna_isi", "align_isi")
# F5g: v2 fields of the primitives (PdfSpecValidator::$ELEMEN_V2)
ELEMEN_V2 = {"kotak": ("isi_warna", "tepi"), "garis": ("tebal",), "teks": ("spasi_huruf",),
             "teks_multi": ("align", "inden_gantung")}
BARIS_REKAP_V2 = ("warna_isi",)
PAGE_VAR = re.compile(r"\{(halaman|jumlah_halaman)(\|[^{}]*)?\}")
MAKS_GRUP = 3   # PdfSpecValidator::MAKS_GRUP: fitur_v2 does not descend deeper
TEXT_KEYS = ("isi", "label", "label_en", "isi_en", "tanggal", "tanggal_en", "jabatan",
             "jabatan_en", "nama", "nip")


def _texts(element: dict) -> list[tuple[str, str]]:
    out = [(f".{k}", element[k]) for k in TEXT_KEYS if isinstance(element.get(k), str)]
    for list_key in ("potongan", "baris"):
        items = element.get(list_key)
        if not isinstance(items, list):
            continue
        for j, item in enumerate(items):
            if isinstance(item, dict):
                out += [(f".{list_key}[{j}].{k}", item[k]) for k in ("isi", "label", "label_en", "isi_en")
                        if isinstance(item.get(k), str)]
    if element.get("tipe") == "tabel_keterangan":
        out += [(f".header{sub}", text) for sub, text in _cells(element.get("header"))]
        for i, group in enumerate(element.get("grup") if isinstance(element.get("grup"), list) else []):
            if not isinstance(group, dict):
                continue
            out += [(f".grup[{i}].{k}", group[k]) for k in ("sebutan", "sebutan_en") if isinstance(group.get(k), str)]
            out += [(f".grup[{i}].baris{sub}", text) for sub, text in _cells(group.get("baris"))]
    return out


def _cells(rows) -> list[tuple[str, str]]:
    """Strings of a two-level cell list as ('[i][j]', text) (PdfSpecValidator::sel2d)."""
    if not isinstance(rows, list):
        return []
    return [(f"[{i}][{j}]", text) for i, row in enumerate(rows) if isinstance(row, list)
            for j, text in enumerate(row) if isinstance(text, str)]


def _has_newline(element: dict) -> bool:
    """PdfSpecValidator::gandaTanpaPindahBaris, negated: a string `potongan[].isi`
    holding a literal "\n" (a non-string or missing `isi` never disqualifies)."""
    pieces = element.get("potongan")
    return isinstance(pieces, list) and any(
        isinstance(piece, dict) and isinstance(piece.get("isi"), str) and "\n" in piece["isi"]
        for piece in pieces)


def _walk(elements: list, path: str, in_halaman: bool, out: list[str], grup: int = 0) -> None:
    for i, element in enumerate(elements):
        if not isinstance(element, dict) or not isinstance(element.get("tipe"), str):
            continue
        p = f"{path}[{i}]"
        tipe = element["tipe"]
        if tipe == "tabel_daftar":
            out.append(p)
            if isinstance(element.get("garis"), dict):
                out.append(p + ".garis")
        elif tipe == "grup" and grup < MAKS_GRUP and isinstance(element.get("elemen"), list):
            _walk(element["elemen"], p + ".elemen", in_halaman, out, grup + 1)
        elif tipe == "teks_ganda" and not _has_newline(element):
            out.append(p)       # FW-S I-1: only v2 keeps a long piece from wrapping to the page margin
        elif tipe == "gambar":
            out.append(p)       # F5g: the element exists in v2 only
        elif tipe in ELEMEN_V2:
            # teks_multi.align is a v1 field: only "J" is v2
            out += [f"{p}.{k}" for k in ELEMEN_V2[tipe] if k in element and (k != "align" or element[k] == "J")]
        elif tipe in ("biodata", "rekap"):
            new = BIODATA_V2 if tipe == "biodata" else REKAP_V2
            row_new = BARIS_BIODATA_V2 if tipe == "biodata" else BARIS_REKAP_V2
            out += [f"{p}.{k}" for k in new if k in element]
            for j, row in enumerate(element.get("baris") or []):
                if isinstance(row, dict):
                    out += [f"{p}.baris[{j}].{k}" for k in row_new if k in row]
        if in_halaman:
            out += [p + sub for sub, value in _texts(element) if PAGE_VAR.search(value)]


def _walk_pages(halaman: dict, part: str, out: list[str]) -> None:
    """halaman.awal[] / halaman.tambahan[]: each page's elements (PdfSpecValidator::fiturHalamanList)."""
    pages = halaman.get(part)
    for i, page in enumerate(pages if isinstance(pages, list) else []):
        if isinstance(page, dict) and isinstance(page.get("elemen"), list):
            _walk(page["elemen"], f"halaman.{part}[{i}].elemen", True, out)


def fitur_v2(recipe: dict) -> list[str]:
    out: list[str] = []
    if (recipe.get("tabel_mk") or {}).get("komponen") == "tabel_mk@2":
        out.append("tabel_mk")
    halaman = recipe.get("halaman") or {}
    # PHP isset(): a present-but-null key does not count
    out += [f"halaman.{part}" for part in ("awal", "tambahan") if halaman.get(part) is not None]
    _walk_pages(halaman, "awal", out)
    for part in ("pertama", "lanjutan"):
        if isinstance(halaman.get(part), list):
            _walk(halaman[part], f"halaman.{part}", True, out)
    _walk_pages(halaman, "tambahan", out)
    penutup = recipe.get("penutup") or {}
    if isinstance(penutup.get("elemen"), list):
        _walk(penutup["elemen"], "penutup.elemen", False, out)
    return out


def apply(recipe: dict, jenis: str | None) -> dict:
    """`recipe` as `"versi": 2` with `jenis` when it uses a v2 feature, else as is (v1)."""
    if not fitur_v2(recipe):
        return recipe
    head = {"versi": 2}
    if jenis:
        head["jenis"] = jenis
    return {**head, **{k: v for k, v in recipe.items() if k not in ("versi", "jenis")}}
