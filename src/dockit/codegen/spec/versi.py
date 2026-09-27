"""Which recipe version a recipe needs (F4b amendment §14.2 items 4-5).

`fitur_v2(recipe)` is the Python twin of SIAKAD's
`PdfSpecValidator::fiturV2()`: the paths of every v2 feature a recipe uses
(`tabel_daftar`, `tabel_mk@2`, `halaman.tambahan`, `{halaman}` /
`{jumlah_halaman}` in `halaman.*`, the new `biodata`/`rekap` style fields,
a `tabel_daftar.garis` object). Empty means the recipe can stay
`"versi": 1` and still print on a SIAKAD with the old engine.
`tests/test_codegen_spec_versi.py` checks both twins on the same fixtures.
"""

import re

BIODATA_V2 = ("gaya_label", "warna_label", "warna_isi")
BARIS_BIODATA_V2 = ("gaya_label", "warna_isi")
REKAP_V2 = ("warna_isi", "align_isi")
BARIS_REKAP_V2 = ("warna_isi",)
PAGE_VAR = re.compile(r"\{(halaman|jumlah_halaman)(\|[^{}]*)?\}")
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
    return out


def _walk(elements: list, path: str, in_halaman: bool, out: list[str]) -> None:
    for i, element in enumerate(elements):
        if not isinstance(element, dict) or not isinstance(element.get("tipe"), str):
            continue
        p = f"{path}[{i}]"
        tipe = element["tipe"]
        if tipe == "tabel_daftar":
            out.append(p)
            if isinstance(element.get("garis"), dict):
                out.append(p + ".garis")
        elif tipe == "grup" and isinstance(element.get("elemen"), list):
            _walk(element["elemen"], p + ".elemen", in_halaman, out)
        elif tipe in ("biodata", "rekap"):
            new = BIODATA_V2 if tipe == "biodata" else REKAP_V2
            row_new = BARIS_BIODATA_V2 if tipe == "biodata" else BARIS_REKAP_V2
            out += [f"{p}.{k}" for k in new if k in element]
            for j, row in enumerate(element.get("baris") or []):
                if isinstance(row, dict):
                    out += [f"{p}.baris[{j}].{k}" for k in row_new if k in row]
        if in_halaman:
            out += [p + sub for sub, value in _texts(element) if PAGE_VAR.search(value)]


def fitur_v2(recipe: dict) -> list[str]:
    out: list[str] = []
    if (recipe.get("tabel_mk") or {}).get("komponen") == "tabel_mk@2":
        out.append("tabel_mk")
    halaman = recipe.get("halaman") or {}
    if "tambahan" in halaman:
        out.append("halaman.tambahan")
    for part in ("pertama", "lanjutan"):
        if isinstance(halaman.get(part), list):
            _walk(halaman[part], f"halaman.{part}", True, out)
    for i, page in enumerate(halaman.get("tambahan") or []):
        if isinstance(page, dict) and isinstance(page.get("elemen"), list):
            _walk(page["elemen"], f"halaman.tambahan[{i}].elemen", True, out)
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
