"""Pull the TrueType programs a PDF embeds out into the docpack.

A PDF that embeds a face carries the glyphs it used as a subset under a
`/FontDescriptor/FontFile2` stream, addressed by CID (Identity-H encoding)
with a `/ToUnicode` CMap giving each CID its character and a
`/CIDToGIDMap` giving each CID its actual glyph id in the subset -- the
two are NOT the same number in general; see `_cid_to_gid_map`. The subset
is a real TrueType file except that its `cmap` table is usually stripped
-- a reader addresses glyphs by id and never needs one. Word and
LibreOffice DO need one to set text in the face, so it is rebuilt here
from `ToUnicode` (translated through `CIDToGIDMap`).

Only `FontFile2` (TrueType) in this pass: TCPDF, Qt and LibreOffice write
those. `FontFile3` (CFF/OpenType) faces are left out and get no record.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

from pypdf import PdfReader
from pypdf.generic import IndirectObject

from . import fonts as fontnames

ASCII_PRINTABLE = [chr(c) for c in range(0x20, 0x7F)]


def _resolve(obj):
    return obj.get_object() if isinstance(obj, IndirectObject) else obj


def _to_unicode_map(stream) -> dict[int, str]:
    """`{cid: text}` from a ToUnicode CMap: bfchar and bfrange entries."""
    if stream is None:
        return {}
    text = _resolve(stream).get_data().decode("latin-1", "replace")
    out: dict[int, str] = {}
    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            out[int(src, 16)] = bytes.fromhex(dst).decode("utf-16-be", "replace")
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        for lo, hi, dst in re.findall(
                r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            start = int(dst, 16)
            width = len(dst)
            for cid in range(int(lo, 16), int(hi, 16) + 1):
                code = start + cid - int(lo, 16)
                out[cid] = bytes.fromhex(f"{code:0{width}x}").decode("utf-16-be", "replace")
    return out


def _cid_to_gid_map(descendant) -> dict[int, int] | None:
    """The descendant CIDFont's `/CIDToGIDMap`, as `{cid: gid}` -- or
    `None` for the identity mapping (`/Identity`, or the key absent,
    which the spec treats the same way).

    Measured on the fixture this module's tests build with fpdf2
    (`tests/test_ingest_fontfiles.py`): its subset's `/CIDToGIDMap` is a
    real stream, NOT `/Identity`, and its content-stream CIDs do not
    equal the subset's own glyph ids (CID 1 -> GID 22, CID 4 -> GID 6,
    etc.) -- despite the font using Identity-H *encoding*, which only
    fixes how a 2-byte code maps to a CID, not how that CID maps to a
    glyph. Indexing the glyph order by CID directly, as if this map were
    always Identity, silently landed on the wrong glyph (width 0, i.e.
    `.notdef`) for every character. TCPDF's own manual documents
    `/CIDToGIDMap` as a stream too, so this is read explicitly rather
    than assumed away for any producer.
    """
    raw = descendant.get("/CIDToGIDMap")
    if raw is None or _resolve(raw) == "/Identity":
        return None
    data = _resolve(raw).get_data()
    return {cid: (data[2 * cid] << 8) | data[2 * cid + 1]
            for cid in range(len(data) // 2)}


def _font_programs(reader: PdfReader):
    """Yield `(base_font, font_file_stream, to_unicode_stream,
    cid_to_gid)` for every distinct FontFile2 in the document, first
    sighting wins."""
    seen = set()
    for page in reader.pages:
        resources = _resolve(page.get("/Resources")) or {}
        for font in (_resolve(resources.get("/Font")) or {}).values():
            font = _resolve(font)
            descendant = font
            if font.get("/Subtype") == "/Type0":
                descendant = _resolve(_resolve(font["/DescendantFonts"])[0])
            descriptor = _resolve(descendant.get("/FontDescriptor"))
            if descriptor is None or "/FontFile2" not in descriptor:
                continue
            stream = descriptor["/FontFile2"]
            key = stream.idnum if isinstance(stream, IndirectObject) else id(stream)
            if key in seen:
                continue
            seen.add(key)
            yield (str(font.get("/BaseFont", "")), _resolve(stream),
                   font.get("/ToUnicode"), _cid_to_gid_map(descendant))


def _rebuild_cmap(ttf_bytes: bytes, cid_to_text: dict[int, str],
                  cid_to_gid: dict[int, int] | None):
    """A TTFont whose cmap maps every ToUnicode character to its glyph,
    or None when the program is not a TrueType fontTools can open.

    `cid_to_gid` is `None` for an Identity `/CIDToGIDMap` (cid == glyph
    id); otherwise each cid is translated through it first -- see
    `_cid_to_gid_map` for why that translation cannot be assumed away.
    """
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.tables._c_m_a_p import cmap_format_4, table__c_m_a_p

    try:
        font = TTFont(io.BytesIO(ttf_bytes))
        order = font.getGlyphOrder()
    except Exception:  # noqa: BLE001 -- a damaged program is left out, not fatal
        return None
    mapping: dict[int, str] = {}
    for cid, text in cid_to_text.items():
        gid = cid if cid_to_gid is None else cid_to_gid.get(cid)
        if len(text) == 1 and gid is not None and 0 <= gid < len(order):
            mapping[ord(text)] = order[gid]
    if not mapping:
        return None
    cmap = table__c_m_a_p()
    cmap.tableVersion = 0
    sub = cmap_format_4(4)
    sub.platformID, sub.platEncID, sub.language = 3, 1, 0
    sub.cmap = mapping
    cmap.tables = [sub]
    font["cmap"] = cmap
    return font


def _set_family_name(font, family: str) -> None:
    """Word matches an embedded file by the fontTable's `w:name`; the
    file's own names are set to the same family so nothing disagrees."""
    from fontTools.ttLib.tables._n_a_m_e import table__n_a_m_e

    if "name" not in font:
        font["name"] = table__n_a_m_e()
        font["name"].names = []
    for name_id, value in ((1, family), (4, family), (6, family.replace(" ", ""))):
        font["name"].setName(value, name_id, 3, 1, 0x409)


def extract(pdf_path: Path, pack) -> list[dict]:
    """Write every embedded TrueType face to `pack` and return its
    manifest records -- see the module docstring."""
    reader = PdfReader(str(pdf_path))
    records: list[dict] = []
    stems: set[str] = set()
    for base_font, stream, to_unicode, cid_to_gid in _font_programs(reader):
        described = fontnames.describe(base_font.lstrip("/"))
        family = described.get("family") or fontnames.strip_subset_prefix(base_font.lstrip("/"))
        font = _rebuild_cmap(stream.get_data(), _to_unicode_map(to_unicode), cid_to_gid)
        if font is None:
            continue
        _set_family_name(font, family)
        cmap = font.getBestCmap() or {}
        stem = re.sub(r"[^A-Za-z0-9]+", "", family) or "font"
        if described.get("bold"):
            stem += "-Bold"
        if described.get("italic"):
            stem += "-Italic"
        if stem in stems:
            continue
        stems.add(stem)
        buffer = io.BytesIO()
        font.save(buffer)
        pack.write_font(stem, buffer.getvalue())
        records.append({
            "family": family,
            "bold": bool(described.get("bold")),
            "italic": bool(described.get("italic")),
            "file": f"fonts/{stem}.ttf",
            "glyphs": len(font.getGlyphOrder()),
            "ascii_coverage": round(
                sum(1 for c in ASCII_PRINTABLE if ord(c) in cmap) / len(ASCII_PRINTABLE), 3),
            "fs_type": int(font["OS/2"].fsType) if "OS/2" in font else 0,
        })
    return records
