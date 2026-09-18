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

import contextlib
import io
import logging
import re
from pathlib import Path

from pypdf import PdfReader
from pypdf.generic import IndirectObject

from . import fonts as fontnames

ASCII_PRINTABLE = [chr(c) for c in range(0x20, 0x7F)]


@contextlib.contextmanager
def _quiet_third_party_logs():
    """Raise pypdf's and fontTools' own loggers to ERROR for the
    duration of one `extract()` call, restoring their prior level after.

    Neither library is misbehaving -- both log a WARNING through the
    stdlib `logging` module when they apply a documented recovery for a
    non-strict input (pypdf: a dict with a repeated key, e.g.
    `example_input/tes12.pdf`'s duplicate `/PageMode`; fontTools: a
    `head` table with trailing padding bytes). With no handler
    configured, `logging`'s lib-level "handler of last resort" prints
    those straight to stderr, on every ingest of an ordinary real-world
    PDF -- not a signal this module's caller can act on, so it is
    quieted here rather than left to spam test output and CLI runs.
    Scoped to this call (not module import time) so nothing outside
    extraction is silently muted, and restored afterwards so a caller
    that DOES want to see these (e.g. debugging a specific file) can
    still turn its own logging back up.
    """
    loggers = [logging.getLogger("pypdf"), logging.getLogger("fontTools")]
    previous = [logger.level for logger in loggers]
    try:
        for logger in loggers:
            logger.setLevel(logging.ERROR)
        yield
    finally:
        for logger, level in zip(loggers, previous):
            logger.setLevel(level)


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
    descendant)` for every distinct FontFile2 in the document, first
    sighting wins.

    `descendant` is the raw CIDFont dict, NOT a precomputed
    `_cid_to_gid_map(descendant)` -- that call reads a stream
    (`.get_data()`) and belongs inside `extract()`'s own per-font
    try/except, same as `stream.get_data()` and `_to_unicode_map`'s.
    Computing it here instead would run it while merely ADVANCING this
    generator, before that face's try/except is entered, so a corrupted
    `/CIDToGIDMap` on one face would propagate out of `extract()` and
    cost every other face in the document -- see `extract()`.
    """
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
                   font.get("/ToUnicode"), descendant)


# Basic Latin, Latin-1 Supplement, Latin Extended-A and -B -- the range a
# format 4 (3,1) subtable falls back to when even the BMP-only mapping is
# too fragmented to fit its 16-bit idRangeOffset/glyphIndexArray (see
# `_build_cmap_tables`). Wide enough for the languages this repo's own
# fixtures actually set text in (Indonesian, English); anything outside
# it is still reachable through the (3,10) format 12 subtable below, just
# not through the narrower table some very old readers look at first.
_LATIN_FALLBACK_RANGE = range(0x0020, 0x0250)


def _build_cmap_tables(mapping: dict[int, str], font):
    """The `cmap` subtables Word/LibreOffice need: a (3,1) format 4
    covering the BMP for ordinary Latin text, and a (3,10) format 12
    covering the WHOLE mapping (32-bit, so it never overflows).

    TCPDF embeds the full font program, not just the glyphs a page uses,
    so `mapping` (built from that PDF's ToUnicode) can carry thousands of
    fragmented ranges -- `example_input/tes12.pdf`'s fonts overflow
    format 4's 16-bit idRangeOffset/glyphIndexArray outright
    (`OverflowError: unsigned short is greater than maximum` from
    fontTools' `cmap_format_4.compile`) when asked to carry their whole
    BMP subset: TCPDF's own ToUnicode there is a blanket identity map
    over ALL 65536 possible CIDs, and its `/CIDToGIDMap` sends the vast
    majority of them to glyph 0 with only a few hundred real glyphs
    scattered across the range -- exactly the shape that defeats format
    4's run-length encoding (a long constant-glyph run is NOT the
    "monotonically increasing by one" run format 4 optimises for, so it
    falls back to one glyphIndexArray entry per codepoint). A
    synthetic mapping with that same shape, built from DejaVuSans alone
    (`tests/test_ingest_fontfiles.py`), hits a sibling failure in the
    same `compile()` -- `struct.error: 'H' format requires 0 <= number
    <= 65535` packing the subtable's own byte length -- so both are
    caught here, not just the one the real corpus happened to raise.
    Format 12 has no such limit (uint32 start/end/startGlyphID groups),
    so it always carries the complete mapping; format 4 is tried against
    the full BMP subset first and only narrowed to
    `_LATIN_FALLBACK_RANGE` if compiling THAT still overflows -- some
    fonts' BMP fragmentation is fine, and narrowing unconditionally would
    drop characters format 4 could have carried.
    """
    import struct

    from fontTools.ttLib.tables._c_m_a_p import cmap_format_4, cmap_format_12

    full = dict(mapping)
    bmp = {cp: gid for cp, gid in full.items() if cp <= 0xFFFF}

    def _try_format_4(cmap: dict[int, str]):
        sub = cmap_format_4(4)
        sub.platformID, sub.platEncID, sub.language = 3, 1, 0
        sub.cmap = cmap
        # Same "too big for 16 bits" failure, two call sites in fontTools:
        # OverflowError building idRangeOffset/glyphIndexArray itself (the
        # real corpus case), struct.error packing the subtable's own
        # length header (the synthetic worst case below) -- see the
        # docstring above.
        sub.compile(font)
        return sub

    format4 = None
    for candidate in (bmp, {cp: gid for cp, gid in bmp.items()
                            if cp in _LATIN_FALLBACK_RANGE}):
        if not candidate:
            continue
        try:
            format4 = _try_format_4(candidate)
            break
        except (OverflowError, struct.error):
            continue

    format12 = cmap_format_12(12)
    format12.platformID, format12.platEncID, format12.language = 3, 10, 0
    format12.cmap = full

    return [t for t in (format4, format12) if t is not None]


def _rebuild_cmap(ttf_bytes: bytes, cid_to_text: dict[int, str],
                  cid_to_gid: dict[int, int] | None):
    """A TTFont whose cmap maps every ToUnicode character to its glyph,
    or None when the program is not a TrueType fontTools can open.

    `cid_to_gid` is `None` for an Identity `/CIDToGIDMap` (cid == glyph
    id); otherwise each cid is translated through it first -- see
    `_cid_to_gid_map` for why that translation cannot be assumed away.
    """
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.tables._c_m_a_p import table__c_m_a_p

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
    cmap.tables = _build_cmap_tables(mapping, font)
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


def extract(pdf_path: Path, pack, warnings: list[str] | None = None) -> list[dict]:
    """Write every embedded TrueType face to `pack` and return its
    manifest records -- see the module docstring.

    `warnings`, when given, gets one human-readable message appended for
    every face this call could not fully honour -- ingest() passes its
    own manifest `warnings` list through here so both land in the one
    place a caller already reads for every other ingest issue:

    - a STEM COLLISION: two faces `ingest.fonts.describe()` to the same
      family with the same bold/italic (a Light cut and a Regular cut,
      say, or a SemiBold cut `describe()` does not recognise as bold).
      The second face is still written and recorded (suffixed
      `<stem>-2`, `-3`, ...) rather than silently dropped, which is what
      happened here before this warning existed.
    - a PER-FACE EXCEPTION: a corrupted `FontFile2`/`ToUnicode`/
      `CIDToGIDMap` stream on ONE face. Isolated to that face only (see
      `_font_programs`'s docstring for why the per-font try/except below
      has to start before any of those streams' `.get_data()` calls) --
      every other face in the same document is still extracted.
    """
    with _quiet_third_party_logs():
        reader = PdfReader(str(pdf_path))
        records: list[dict] = []
        stems: set[str] = set()
        for base_font, stream, to_unicode, descendant in _font_programs(reader):
            try:
                cid_to_gid = _cid_to_gid_map(descendant)
                described = fontnames.describe(base_font.lstrip("/"))
                family = (described.get("family")
                          or fontnames.strip_subset_prefix(base_font.lstrip("/")))
                font = _rebuild_cmap(stream.get_data(), _to_unicode_map(to_unicode), cid_to_gid)
                if font is None:
                    continue
                _set_family_name(font, family)
                cmap = font.getBestCmap() or {}
                base_stem = re.sub(r"[^A-Za-z0-9]+", "", family) or "font"
                if described.get("bold"):
                    base_stem += "-Bold"
                if described.get("italic"):
                    base_stem += "-Italic"
                stem = base_stem
                if stem in stems:
                    n = 2
                    while f"{base_stem}-{n}" in stems:
                        n += 1
                    stem = f"{base_stem}-{n}"
                    if warnings is not None:
                        warnings.append(
                            f"fonts: two faces describe as {family} "
                            f"(bold={bool(described.get('bold'))}, "
                            f"italic={bool(described.get('italic'))}); "
                            f"the second is kept as {stem}")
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
                        sum(1 for c in ASCII_PRINTABLE if ord(c) in cmap)
                        / len(ASCII_PRINTABLE), 3),
                    "fs_type": int(font["OS/2"].fsType) if "OS/2" in font else 0,
                })
            except Exception as exc:  # noqa: BLE001 -- one corrupted face must not cost every other face in the document
                if warnings is not None:
                    warnings.append(
                        f"fonts: {base_font}: skipped ({type(exc).__name__}: {exc})")
                continue
        return records
