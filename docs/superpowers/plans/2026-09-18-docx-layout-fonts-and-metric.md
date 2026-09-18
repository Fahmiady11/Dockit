# docx-layout deterministic fonts + docx fidelity metric — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the face a docx-layout document renders in deterministic on Word and LibreOffice (embedded own face, metric clone, or known fallback with per-run width fitting), and add the docx-layout metric + held-out report that decides whether the change stays.

**Architecture:** Ingest extracts embedded TrueType programs into `docpack/fonts/`. A new `convert/fonts_embed.py` decides a tier per family and returns the font file to embed; `convert/docx.py` embeds it (odttf + fontTable relationships) and, for tier 3, computes `w:w`/`w:spacing` per run from the fallback's `hmtx`. `tests/fidelity/docx_metrics.py` renders docx-layout with soffice and measures it word-for-word against the source; baselines gate the corpus; `bin/fidelity-report --holdout` reports `example_holdout/`.

**Tech Stack:** Python 3.14 (uv), pypdf, fontTools, python-docx, lxml, pdfplumber, LibreOffice `soffice` (render only), pytest.

**Spec:** `docs/superpowers/specs/2026-09-18-docx-layout-embed-and-frames-design.md` (§3 fonts, §5 metric, §6 spikes). Frames (§4) are plan 2, written after this plan's phase gate (§5.4).

## Global Constraints

- Python 3.14 via `uv`; `uv run pytest -q`; no `pip`.
- No AGPL dependencies (no PyMuPDF, no Ghostscript). fontTools (MIT) and pypdf (BSD) are fine.
- Fonts are never committed to the repo; `vendor/fonts/` is fetched by `setup.sh` and gitignored.
- Only OFL/MIT/Apache families are ever embedded (whitelist in `fonts_embed.py`); Segoe UI, Calibri, Arial, Times New Roman, Cambria, Georgia, Courier New are never embedded, whatever the PDF carried.
- Tier 1 embeds a subset only when `ascii_coverage >= 0.90`.
- `example_holdout/` is measured, never used to motivate a fix. A held-out document that someone wants to fix MOVES to `example_input/`.
- Every existing width defence (`FIT_MARGIN_PT`, `slack`, `overhang`, `page_edge_right_indent`, `_rule_is_the_texts_own`) stays.
- Every test that needs `soffice` skips (with a reason) when it is absent.
- Commit messages: plain, explain why; end with the attribution lines the session provides.

---

## File map

| file | responsibility |
| --- | --- |
| `src/dockit/ingest/fontfiles.py` (new) | pull `FontFile2` programs + `ToUnicode` out of a PDF with pypdf; rebuild a usable cmap with fontTools; write `docpack/fonts/*.ttf`; return manifest records |
| `src/dockit/ingest/__init__.py` (modify) | call `fontfiles.extract` once per document; put `fonts: [...]` in the manifest |
| `src/dockit/docpack.py` (modify) | `write_font(name, data)`, `font_path(name)`, `fonts()` |
| `src/dockit/convert/fonts_embed.py` (new) | whitelist, clone table, tier decision (`plan_for(family, pack)`), odttf obfuscation, `hmtx` width measurement, `width_fit(text, size, ink, font_path)` |
| `src/dockit/convert/docx.py` (modify) | `embed_fonts(document, plans)` next to `declare_fonts`; `apply_width_fit(run, w_pct, spacing_twips)` |
| `src/dockit/convert/docx_layout.py` (modify) | pass a run's ink width to the width fitter in `_emit_paragraph`, `_emit_kv_table`, `_emit_columnar_table`; call `embed_fonts` before save |
| `setup.sh` (modify) | fetch clone + fallback fonts into `vendor/fonts/` |
| `tests/fidelity/docx_metrics.py` (new) | `measure(pdf, workdir) -> dict` (pages, mean_dx, mean_dy, p95_dy, extra_wraps, matched) |
| `tests/fidelity/report.py` (modify) | `--holdout` flag; docx metric row per document |
| `tests/test_docx_layout_fidelity.py` (new) | baseline gate for the docx metric |
| `tests/baselines/<doc>.docx.json` (new, 12 files) | pinned docx metrics |

---

### Task 1: Spike — does LibreOffice honour an embedded font under a declared name?

**Files:**
- Create (throwaway, in the scratchpad, NOT committed): `spike_embed.py`

**Interfaces:**
- Produces: a decision recorded in this plan under "Decisions" (Task 1 result): `EMBED_UNDER_SOURCE_NAME = True|False`. Tasks 6 and 9 read it.

- [ ] **Step 1: Write the spike script**

```python
"""Throwaway. Embed Selawik under the name "Segoe UI" in an existing tes12 docx
and see which face LibreOffice renders 'Kode MK' in."""
import shutil, subprocess, sys, uuid, zipfile
from pathlib import Path
from lxml import etree

src_docx = Path(sys.argv[1])          # a docx-layout output of tes12
font = Path(sys.argv[2])              # Selawik-Regular.ttf
out = Path("spike_embed.docx")
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"w": W}

key = "{" + str(uuid.uuid4()).upper() + "}"
guid = bytes.fromhex(key[1:-1].replace("-", ""))[::-1]   # OOXML: reversed GUID bytes
data = bytearray(font.read_bytes())
for i in range(32):
    data[i] ^= guid[i % 16]

with zipfile.ZipFile(src_docx) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
    for item in zin.infolist():
        blob = zin.read(item.filename)
        if item.filename == "word/fontTable.xml":
            root = etree.fromstring(blob)
            f = root.find("w:font[@w:name='Segoe UI']", NS)
            if f is None:
                f = etree.SubElement(root, f"{{{W}}}font"); f.set(f"{{{W}}}name", "Segoe UI")
            e = etree.SubElement(f, f"{{{W}}}embedRegular")
            e.set(f"{{{R}}}id", "rIdFont1"); e.set(f"{{{W}}}fontKey", key)
            blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        if item.filename == "word/settings.xml":
            root = etree.fromstring(blob)
            root.insert(0, etree.Element(f"{{{W}}}embedTrueTypeFonts"))
            blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        if item.filename == "[Content_Types].xml":
            blob = blob.replace(b"</Types>", b'<Default Extension="odttf" ContentType="application/vnd.openxmlformats-officedocument.obfuscatedFont"/></Types>')
        zout.writestr(item, blob)
    zout.writestr("word/fonts/font1.odttf", bytes(data))
    zout.writestr("word/_rels/fontTable.xml.rels",
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rIdFont1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/font" Target="fonts/font1.odttf"/>'
        '</Relationships>')
subprocess.run(["soffice", "--headless", "--convert-to", "pdf", str(out)], check=True, capture_output=True)
print(subprocess.run(["pdffonts", "spike_embed.pdf"], capture_output=True, text=True).stdout)
```

- [ ] **Step 2: Get Selawik**

Run: `curl -L -o /tmp/selawik.zip https://github.com/microsoft/Selawik/archive/refs/heads/master.zip && unzip -o -j /tmp/selawik.zip '*/fonts/*Regular*.ttf' -d /tmp/selawik/`
If the network is unavailable, use `/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf` instead (any face that is not Noto proves the point).

- [ ] **Step 3: Run the spike**

Run: `./bin/dockit convert <tes12 docpack> --to docx-layout -o /tmp/t12.docx && cd <scratchpad> && /var/www/project-ai/.venv/bin/python spike_embed.py /tmp/t12.docx /tmp/selawik/Selawik-Regular.ttf`
Expected: `pdffonts` lists `Selawik` (or Carlito) for the runs that were Segoe UI. If it lists `NotoSans`, LibreOffice ignored the embed under a foreign name.

- [ ] **Step 4: Record the decision**

Add under "Decisions" at the end of this plan: `Task 1: EMBED_UNDER_SOURCE_NAME = <True|False> (LibreOffice <version>, face seen: <name>)`. If False, Task 6 embeds the clone under its OWN name and rewrites `w:rFonts` to the clone (see Task 6 Step 3 alternative). Do not commit the spike script.

---

### Task 2: Spike — `w:framePr` position parity (feeds plan 2, run now while the harness is warm)

**Files:**
- Create (throwaway, not committed): `spike_frame.py`

**Interfaces:**
- Produces: decision `FRAMEPR_OK = True|False` under "Decisions". Plan 2 reads it.

- [ ] **Step 1: Write the spike**

```python
"""Throwaway. One paragraph framed at x=300pt y=500pt on an A4 page; render;
read the word's position back."""
import subprocess
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
import pdfplumber

d = Document()
p = d.add_paragraph("ANCHOR")
fr = OxmlElement("w:framePr")
for k, v in {"w:x": str(int(300 * 20)), "w:y": str(int(500 * 20)), "w:w": str(int(120 * 20)),
             "w:hAnchor": "page", "w:vAnchor": "page", "w:wrap": "none", "w:hRule": "auto"}.items():
    fr.set(qn(k), v)
p._p.get_or_add_pPr().insert(0, fr)
d.add_paragraph("flow text stays at the margin")
d.save("spike_frame.docx")
subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "spike_frame.docx"], check=True, capture_output=True)
with pdfplumber.open("spike_frame.pdf") as pdf:
    for w in pdf.pages[0].extract_words():
        if w["text"] == "ANCHOR":
            print("ANCHOR at", round(w["x0"], 1), round(w["top"], 1), "expected ~300 / ~500 (+ line lead)")
```

- [ ] **Step 2: Run it, and open `spike_frame.docx` in Word**

Run: `cd <scratchpad> && /var/www/project-ai/.venv/bin/python spike_frame.py`
Expected: `ANCHOR at 300.x 50x.x` from LibreOffice. In Word, the ruler/position dialog shows the frame at 300pt from the page's left edge and 500pt from its top. Send the docx to the user with `SendUserFile` for the Word check.

- [ ] **Step 3: Record the decision**

Add `Task 2: FRAMEPR_OK = <True|False> (LibreOffice x/y = ..., Word = ...)` under "Decisions". If False, plan 2 uses DrawingML `wps:txbx` through `_anchor_frame`.

---

### Task 3: Extract embedded TrueType programs at ingest

**Files:**
- Create: `src/dockit/ingest/fontfiles.py`
- Modify: `src/dockit/docpack.py` (after `write_image`, ~line 170)
- Modify: `src/dockit/ingest/__init__.py` (manifest assembly at the end of `ingest`)
- Test: `tests/test_ingest_fontfiles.py`

**Interfaces:**
- Produces:
  - `fontfiles.extract(pdf_path: Path, pack: DocPack) -> list[dict]` — one record per distinct embedded TrueType face: `{"family": str, "bold": bool, "italic": bool, "file": "fonts/<stem>.ttf", "glyphs": int, "ascii_coverage": float, "fs_type": int}`; writes the files through `pack.write_font`.
  - `DocPack.write_font(name: str, data: bytes) -> Path`, `DocPack.font_path(name: str) -> Path`, `DocPack.fonts() -> list[dict]` (the manifest's `fonts` list, `[]` for an older pack).
  - Manifest key `fonts` (list of the records above).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ingest_fontfiles.py
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from dockit.docpack import DocPack
from dockit.ingest import fontfiles, ingest


@pytest.fixture
def truetype_pdf(tmp_path):
    """A PDF with one embedded TrueType subset, made with fpdf2 from a
    system font -- the same shape TCPDF writes (Identity-H, ToUnicode)."""
    from fpdf import FPDF

    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not font.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    pdf = FPDF()
    pdf.add_font("DejaVu", "", str(font))
    pdf.add_page()
    pdf.set_font("DejaVu", size=12)
    pdf.cell(0, 10, "Hal 1 dari 2 -- ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz 0123456789")
    out = tmp_path / "tt.pdf"
    pdf.output(str(out))
    return out


def test_an_embedded_truetype_subset_is_written_with_a_usable_cmap(truetype_pdf, tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    records = fontfiles.extract(truetype_pdf, pack)

    assert len(records) == 1
    record = records[0]
    assert record["family"] == "DejaVuSans"
    assert record["file"] == "fonts/DejaVuSans.ttf"
    assert record["bold"] is False and record["italic"] is False
    assert record["fs_type"] == 0
    assert record["ascii_coverage"] >= 0.5
    font = TTFont(str(pack.font_path("DejaVuSans")))
    cmap = font.getBestCmap()
    for char in "Hal 1 dari 2":
        assert ord(char) in cmap, char
    assert font["hmtx"][cmap[ord("H")]][0] > 0


def test_extract_records_reach_the_manifest_through_ingest(truetype_pdf, tmp_path):
    ingest(truetype_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    fonts = pack.fonts()
    assert [f["family"] for f in fonts] == ["DejaVuSans"]
    assert (pack.root / fonts[0]["file"]).is_file()


def test_a_pdf_without_embedded_programs_records_nothing(tmp_path):
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("helvetica", size=12)   # core font: no FontFile at all
    pdf.cell(0, 10, "core font only")
    src = tmp_path / "core.pdf"
    pdf.output(str(src))
    pack = DocPack.create(tmp_path / "dp")
    assert fontfiles.extract(src, pack) == []
    assert pack.fonts() == []


def test_an_older_pack_answers_no_fonts(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_manifest({"version": 4, "source": "x.pdf", "sha256": "x",
                         "pages": 0, "kind": "pdf", "ocr": None, "toc": [],
                         "pages_index": [], "tables": [], "warnings": []})
    assert pack.fonts() == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest -q tests/test_ingest_fontfiles.py`
Expected: FAIL — `ImportError: cannot import name 'fontfiles'`.

- [ ] **Step 3: Add the DocPack methods**

In `src/dockit/docpack.py`, after `write_image`:

```python
    def write_font(self, name: str, data: bytes) -> Path:
        """An embedded font program the source carried, as a TrueType
        file under `fonts/` -- see ingest/fontfiles.py. `name` is the
        file stem the manifest's `fonts[].file` names."""
        path = self.root / "fonts" / f"{name}.ttf"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        return path

    def font_path(self, name: str) -> Path:
        return self.root / "fonts" / f"{name}.ttf"

    def fonts(self) -> list[dict]:
        """The manifest's `fonts` records; `[]` for a pack written before
        font extraction existed."""
        return list(self.manifest().get("fonts") or [])
```

- [ ] **Step 4: Write `fontfiles.py`**

```python
"""Pull the TrueType programs a PDF embeds out into the docpack.

A PDF that embeds a face carries the glyphs it used as a subset under a
`/FontDescriptor/FontFile2` stream, addressed by glyph id (Identity-H) with
a `/ToUnicode` CMap giving each id its character. The subset is a real
TrueType file except that its `cmap` table is usually stripped -- a reader
addresses glyphs by id and never needs one. Word and LibreOffice DO need
one to set text in the face, so it is rebuilt here from `ToUnicode`.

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


def _font_programs(reader: PdfReader):
    """Yield `(base_font, font_file_stream, to_unicode_stream)` for every
    distinct FontFile2 in the document, first sighting wins."""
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
            yield str(font.get("/BaseFont", "")), _resolve(stream), font.get("/ToUnicode")


def _rebuild_cmap(ttf_bytes: bytes, cid_to_text: dict[int, str]):
    """A TTFont whose cmap maps every ToUnicode character to its glyph
    (Identity-H: cid == glyph id), or None when the program is not a
    TrueType fontTools can open."""
    from fontTools.ttLib import TTFont
    from fontTools.ttLib.tables._c_m_a_p import cmap_format_4, table__c_m_a_p

    try:
        font = TTFont(io.BytesIO(ttf_bytes))
        order = font.getGlyphOrder()
    except Exception:  # noqa: BLE001 -- a damaged program is left out, not fatal
        return None
    mapping: dict[int, str] = {}
    for cid, text in cid_to_text.items():
        if len(text) == 1 and 0 <= cid < len(order):
            mapping[ord(text)] = order[cid]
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
    for base_font, stream, to_unicode in _font_programs(reader):
        described = fontnames.describe(base_font.lstrip("/"))
        family = described.get("family") or fontnames.strip_subset_prefix(base_font.lstrip("/"))
        font = _rebuild_cmap(stream.get_data(), _to_unicode_map(to_unicode))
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
```

Note: `fontnames.describe` returns `{"family", "bold", "italic", ...}` for a raw PDF font name (see `ingest/fonts.py:192`); `strip_subset_prefix` removes `ABCDEF+`.

- [ ] **Step 5: Call it from ingest and record in the manifest**

In `src/dockit/ingest/__init__.py`, import `from . import fontfiles` and, where the manifest dict is assembled (the `pack.write_manifest({...})` / `build_manifest(...)` call at the end of `ingest`), add `"fonts": font_records` where, just before that call and only for a digital source (`kind != "scanned"` overall):

```python
    try:
        font_records = fontfiles.extract(src, pack)
    except Exception as exc:  # noqa: BLE001 -- fonts are an aid, never a reason to fail ingest
        warnings.append(f"fonts: extraction skipped: {exc}")
        font_records = []
```

Check `build_manifest`'s signature in `docpack.py` (it takes keyword fields); add a `fonts=()` keyword that lands in the dict as `"fonts": list(fonts)`.

- [ ] **Step 6: Run the tests**

Run: `uv run pytest -q tests/test_ingest_fontfiles.py tests/test_ingest*.py tests/test_docpack*.py`
Expected: all PASS.

- [ ] **Step 7: Commit**

```bash
git add src/dockit/ingest/fontfiles.py src/dockit/ingest/__init__.py src/dockit/docpack.py tests/test_ingest_fontfiles.py
git commit -m "feat: keep the TrueType faces a PDF embeds in the docpack"
```

---

### Task 4: Font whitelist, clone table and the tier decision

**Files:**
- Create: `src/dockit/convert/fonts_embed.py`
- Test: `tests/test_convert_fonts_embed.py`

**Interfaces:**
- Produces:
  - `FREE_FAMILIES: frozenset[str]` (normalised keys, see `webfonts._key`), `CLONES: dict[str, str]` (normalised source family -> clone family), `FALLBACKS: dict[str, str]` (`"serif"|"sans-serif"|"monospace"` -> family).
  - `plan_for(family: str, pack, vendor_dir: Path | None) -> Plan | None` where `Plan` is a dataclass `{tier: 1|2|3, family: str, files: dict[str, Path]}`; `files` keys are `"regular"`, `"bold"`, `"italic"`, `"bolditalic"` (present when a file exists). `None` when nothing can be embedded.
  - `vendor_font(family: str, vendor_dir: Path | None) -> dict[str, Path]` — the clone/fallback files, from `vendor_dir` first, then fontconfig (`fc-match -f %{file} "<family>:bold"` etc.).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_convert_fonts_embed.py
from pathlib import Path

import pytest

from dockit.convert import fonts_embed as fe
from dockit.docpack import DocPack


def _pack(tmp_path, fonts=()):
    pack = DocPack.create(tmp_path / "dp")
    for record in fonts:
        (pack.root / "fonts").mkdir(exist_ok=True)
        (pack.root / record["file"]).write_bytes(b"\0" * 16)
    pack.write_manifest({"version": 4, "source": "x.pdf", "sha256": "x", "pages": 0,
                         "kind": "pdf", "ocr": None, "toc": [], "pages_index": [],
                         "tables": [], "warnings": [], "fonts": list(fonts)})
    return pack


def test_a_free_face_the_pdf_carried_is_tier_one(tmp_path):
    pack = _pack(tmp_path, [{"family": "NotoSans", "bold": False, "italic": False,
                             "file": "fonts/NotoSans.ttf", "glyphs": 120,
                             "ascii_coverage": 0.95, "fs_type": 0}])
    plan = fe.plan_for("NotoSans", pack, vendor_dir=None)
    assert plan.tier == 1
    assert plan.files["regular"] == pack.root / "fonts/NotoSans.ttf"


def test_a_thin_subset_is_not_tier_one(tmp_path):
    pack = _pack(tmp_path, [{"family": "NotoSans", "bold": False, "italic": False,
                             "file": "fonts/NotoSans.ttf", "glyphs": 20,
                             "ascii_coverage": 0.3, "fs_type": 0}])
    plan = fe.plan_for("NotoSans", pack, vendor_dir=None)
    assert plan is None or plan.tier != 1


def test_a_proprietary_face_is_never_tier_one_even_when_carried(tmp_path):
    pack = _pack(tmp_path, [{"family": "Segoe UI", "bold": False, "italic": False,
                             "file": "fonts/SegoeUI.ttf", "glyphs": 200,
                             "ascii_coverage": 1.0, "fs_type": 0}])
    plan = fe.plan_for("Segoe UI", pack, vendor_dir=None)
    assert plan is None or plan.tier != 1


def test_a_restricted_fs_type_is_not_embedded(tmp_path):
    pack = _pack(tmp_path, [{"family": "NotoSans", "bold": False, "italic": False,
                             "file": "fonts/NotoSans.ttf", "glyphs": 200,
                             "ascii_coverage": 1.0, "fs_type": 2}])
    plan = fe.plan_for("NotoSans", pack, vendor_dir=None)
    assert plan is None or plan.tier != 1


def test_segoe_ui_maps_to_selawik_from_the_vendor_dir(tmp_path):
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    for cut in ("Regular", "Bold", "Italic", "BoldItalic"):
        (vendor / f"Selawik-{cut}.ttf").write_bytes(b"\0" * 16)
    plan = fe.plan_for("Segoe UI", _pack(tmp_path), vendor_dir=vendor)
    assert plan.tier == 2
    assert plan.family == "Selawik"
    assert plan.files["regular"] == vendor / "Selawik-Regular.ttf"
    assert plan.files["bolditalic"] == vendor / "Selawik-BoldItalic.ttf"


def test_an_unknown_face_falls_back_to_its_class(tmp_path):
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    (vendor / "NotoSerif-Regular.ttf").write_bytes(b"\0" * 16)
    plan = fe.plan_for("PlayfairDisplay", _pack(tmp_path), vendor_dir=vendor)
    assert plan.tier == 3
    assert plan.family == "Noto Serif"
    assert plan.files == {"regular": vendor / "NotoSerif-Regular.ttf"}


def test_nothing_available_means_no_plan(tmp_path):
    assert fe.plan_for("Wholly Unknown", _pack(tmp_path), vendor_dir=tmp_path / "empty") is None
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest -q tests/test_convert_fonts_embed.py`
Expected: FAIL — `ImportError`.

- [ ] **Step 3: Write `fonts_embed.py` (decision half)**

```python
"""Which font file a docx-layout document embeds for each face it uses.

Three tiers, in order (spec §3.2): the source's own face when it is free
to embed, a metric-compatible free clone shipped with dockit, or the
class fallback (with per-run width fitting -- `width_fit` below). The
point of all three is the same: the face a reader sets the text in is
IN the file, so its advance widths are known here, at conversion time,
on Word and LibreOffice alike.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import webfonts

# Families whose licence permits embedding (OFL / MIT / Apache). Keys are
# `webfonts._key` normalised. Extended by evidence, never by guess.
FREE_FAMILIES = frozenset({
    "notosans", "notoserif", "notosansmono", "notomono",
    "liberationsans", "liberationserif", "liberationmono",
    "dejavusans", "dejavuserif", "dejavusansmono",
    "opensans", "sourcesanspro", "sourcesans3", "sourceserifpro", "sourceserif4",
    "sourcecodepro", "roboto", "lato", "carlito", "caladea", "selawik",
    "gelasio", "ebgaramond", "playfairdisplay", "montserrat", "cinzel",
})

# Proprietary face -> metric-compatible free clone (spec §3.2 tier 2).
CLONES = {
    "segoeui": "Selawik",
    "calibri": "Carlito",
    "cambria": "Caladea",
    "arial": "Liberation Sans", "arialmt": "Liberation Sans",
    "helvetica": "Liberation Sans",
    "timesnewroman": "Liberation Serif", "times": "Liberation Serif",
    "timesroman": "Liberation Serif",
    "couriernew": "Liberation Mono", "courier": "Liberation Mono",
    "georgia": "Gelasio",
}

# CSS generic (what `webfonts.substitutes_for` ends a stack in) -> family.
FALLBACKS = {"serif": "Noto Serif", "sans-serif": "Noto Sans",
             "monospace": "Noto Sans Mono", "cursive": "Noto Sans"}

MIN_ASCII_COVERAGE = 0.90
CUTS = {"regular": "Regular", "bold": "Bold", "italic": "Italic",
        "bolditalic": "BoldItalic"}
FC_STYLES = {"regular": "", "bold": ":bold", "italic": ":italic",
             "bolditalic": ":bold:italic"}


@dataclass(frozen=True)
class Plan:
    tier: int
    family: str                      # the family the files really are
    files: dict[str, Path] = field(default_factory=dict)


def vendor_font(family: str, vendor_dir: Path | None) -> dict[str, Path]:
    """The files for `family`'s four cuts: `vendor_dir/<Family>-<Cut>.ttf`
    first, then whatever fontconfig resolves the family to -- accepted
    only when fontconfig answers with that family, not a substitute."""
    stem = family.replace(" ", "")
    files: dict[str, Path] = {}
    for cut, suffix in CUTS.items():
        if vendor_dir is not None:
            path = Path(vendor_dir) / f"{stem}-{suffix}.ttf"
            if path.is_file():
                files[cut] = path
                continue
        if shutil.which("fc-match"):
            out = subprocess.run(
                ["fc-match", "-f", "%{family}|%{file}", f"{family}{FC_STYLES[cut]}"],
                capture_output=True, text=True)
            answered, _, path = out.stdout.partition("|")
            if family.lower() in answered.lower() and path and Path(path).is_file():
                files[cut] = Path(path)
    return files


def plan_for(family: str, pack, vendor_dir: Path | None) -> Plan | None:
    key = webfonts._key(family)
    if not key:
        return None
    # Tier 1: the pack carries the face and it is free.
    carried = [r for r in pack.fonts() if webfonts._key(r.get("family")) == key]
    if carried and key in FREE_FAMILIES:
        files: dict[str, Path] = {}
        for record in carried:
            if record.get("fs_type", 0) != 0:
                continue
            if record.get("ascii_coverage", 0.0) < MIN_ASCII_COVERAGE:
                continue
            cut = {(False, False): "regular", (True, False): "bold",
                   (False, True): "italic", (True, True): "bolditalic"}[
                       (bool(record.get("bold")), bool(record.get("italic")))]
            files[cut] = pack.root / record["file"]
        if "regular" in files:
            return Plan(1, family, files)
    # Tier 2: a shipped metric clone.
    clone = CLONES.get(key)
    if clone:
        files = vendor_font(clone, vendor_dir)
        if "regular" in files:
            return Plan(2, clone, files)
    # Tier 3: the class fallback.
    generic = (webfonts.substitutes_for(family) or ("sans-serif",))[-1]
    fallback = FALLBACKS.get(generic, "Noto Sans")
    files = vendor_font(fallback, vendor_dir)
    if "regular" in files:
        return Plan(3, fallback, files)
    return None
```

- [ ] **Step 4: Run the tests**

Run: `uv run pytest -q tests/test_convert_fonts_embed.py`
Expected: PASS. (`test_an_unknown_face_falls_back_to_its_class` relies on `webfonts` classing "PlayfairDisplay" as serif — it does since `4ecdf2b`'s predecessor `f4320fe`.)

If `test_nothing_available_means_no_plan` fails because fontconfig on this machine answers "Noto Sans" for "Wholly Unknown": the `family.lower() in answered.lower()` guard is what must reject that; check `fc-match -f '%{family}|%{file}' 'Noto Sans'` includes "Noto Sans" and the unknown query does not.

- [ ] **Step 5: Commit**

```bash
git add src/dockit/convert/fonts_embed.py tests/test_convert_fonts_embed.py
git commit -m "feat: decide which face a docx embeds -- own, clone, or class fallback"
```

---

### Task 5: Width measurement and per-run fitting numbers

**Files:**
- Modify: `src/dockit/convert/fonts_embed.py`
- Test: `tests/test_convert_fonts_embed.py`

**Interfaces:**
- Produces:
  - `text_width(text: str, size_pt: float, font_path: Path) -> float | None` — advance width in pt from the file's `hmtx`/`cmap` (None when a character is not in the cmap).
  - `width_fit(text: str, size_pt: float, ink_pt: float, font_path: Path) -> tuple[int, int] | None` — `(w_percent, spacing_twips)`; `None` when within 0.5% or unmeasurable. `w_percent` in 1..600, `spacing_twips` may be negative.

- [ ] **Step 1: Write the failing tests**

```python
def _dejavu():
    path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not path.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    return path


def test_text_width_reads_the_files_own_advances():
    width = fe.text_width("Hal 1 dari 2", 9.0, _dejavu())
    assert width is not None
    # DejaVu Sans is a wide face: 'Hal 1 dari 2' at 9pt is ~54pt there
    # against 45.4pt of Segoe UI ink; the exact figure is the file's.
    assert 50.0 < width < 60.0


def test_a_ratio_within_half_a_percent_writes_nothing():
    width = fe.text_width("Hal 1 dari 2", 9.0, _dejavu())
    assert fe.width_fit("Hal 1 dari 2", 9.0, width * 1.003, _dejavu()) is None


def test_a_narrower_ink_scales_the_run_down_and_spends_the_rest_as_spacing():
    width = fe.text_width("Hal 1 dari 2", 9.0, _dejavu())
    w_pct, spacing = fe.width_fit("Hal 1 dari 2", 9.0, width * 0.85, _dejavu())
    assert w_pct == 85
    # 12 characters; the remainder after whole-percent scaling is spread
    # over 11 gaps, in twips (20 per pt), and is small.
    assert -6 <= spacing <= 6


def test_a_character_the_file_lacks_makes_the_run_unmeasurable():
    assert fe.text_width("中", 9.0, _dejavu()) is None
    assert fe.width_fit("中", 9.0, 10.0, _dejavu()) is None
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_convert_fonts_embed.py -k "width"`
Expected: FAIL — `AttributeError: text_width`.

- [ ] **Step 3: Implement**

Append to `fonts_embed.py`:

```python
from functools import lru_cache


@lru_cache(maxsize=32)
def _metrics(font_path: str):
    from fontTools.ttLib import TTFont

    font = TTFont(font_path, lazy=True)
    return font.getBestCmap() or {}, font["hmtx"], font["head"].unitsPerEm


def text_width(text: str, size_pt: float, font_path: Path) -> float | None:
    """`text` set at `size_pt` in the face at `font_path`, in points, from
    the file's own advance widths; None when a character has no glyph."""
    cmap, hmtx, upem = _metrics(str(font_path))
    total = 0
    for char in text:
        glyph = cmap.get(ord(char))
        if glyph is None:
            return None
        total += hmtx[glyph][0]
    return total * size_pt / upem


FIT_TOLERANCE = 0.005


def width_fit(text: str, size_pt: float, ink_pt: float,
              font_path: Path) -> tuple[int, int] | None:
    """`(w_percent, spacing_twips)` that set `text` in the fallback face
    to the source's `ink_pt`: whole-percent character scaling (`w:w`)
    first, the remainder spread over the gaps as `w:spacing` (twips per
    character, negative allowed). None within `FIT_TOLERANCE` of 1, or
    when the face cannot measure the text."""
    if not text.strip() or ink_pt <= 0:
        return None
    measured = text_width(text, size_pt, font_path)
    if not measured:
        return None
    ratio = ink_pt / measured
    if abs(ratio - 1.0) <= FIT_TOLERANCE:
        return None
    w_percent = max(1, min(600, round(ratio * 100)))
    scaled = measured * w_percent / 100.0
    gaps = max(1, len(text) - 1)
    spacing_twips = round((ink_pt - scaled) / gaps * 20)
    return w_percent, spacing_twips
```

- [ ] **Step 4: Run the tests**

Run: `uv run pytest -q tests/test_convert_fonts_embed.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/dockit/convert/fonts_embed.py tests/test_convert_fonts_embed.py
git commit -m "feat: measure a run in the face it will be set in, and fit it to the source's ink"
```

---

### Task 6: Embed the planned fonts into the docx

**Files:**
- Modify: `src/dockit/convert/fonts_embed.py` (`obfuscate`)
- Modify: `src/dockit/convert/docx.py` (`embed_fonts`, next to `declare_fonts`)
- Test: `tests/test_convert_docx_embed.py`

**Interfaces:**
- Consumes: `fonts_embed.Plan`, `fonts_embed.plan_for`.
- Produces:
  - `fonts_embed.obfuscate(data: bytes, font_key: str) -> bytes` — OOXML odttf obfuscation; `font_key` is `"{GUID}"`.
  - `docx.embed_fonts(document, plans: dict[str, Plan], embed_under_source_name: bool = True) -> dict[str, str]` — returns `{source family: embedded family}`; writes `word/fonts/*.odttf`, `word/_rels/fontTable.xml.rels`, `[Content_Types]` default, `w:embedRegular/...` on the fontTable entries, `w:embedTrueTypeFonts` in settings. When `embed_under_source_name` is False (Task 1 decision), the entry is written under the clone's own name and every `w:rFonts` naming the source family is rewritten to it.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_convert_docx_embed.py
import uuid
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.oxml.ns import qn
from lxml import etree

from dockit.convert import docx as dx
from dockit.convert import fonts_embed as fe

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W, "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def _dejavu():
    path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not path.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    return path


def test_obfuscation_is_its_own_inverse_and_touches_32_bytes_only():
    data = bytes(range(256)) * 2
    key = "{" + str(uuid.uuid4()).upper() + "}"
    out = fe.obfuscate(data, key)
    assert out[32:] == data[32:]
    assert out[:32] != data[:32]
    assert fe.obfuscate(out, key) == data


def test_a_plan_is_embedded_under_the_source_face_name(tmp_path):
    document = Document()
    run = document.add_paragraph().add_run("x")
    run.font.name = "Segoe UI"
    plans = {"Segoe UI": fe.Plan(2, "Selawik", {"regular": _dejavu(), "bold": _dejavu()})}

    mapping = dx.embed_fonts(document, plans)
    out = tmp_path / "e.docx"
    document.save(str(out))

    assert mapping == {"Segoe UI": "Segoe UI"}
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert "word/fonts/font1.odttf" in names and "word/fonts/font2.odttf" in names
        table = etree.fromstring(z.read("word/fontTable.xml"))
        entry = table.find("w:font[@w:name='Segoe UI']", NS)
        regular = entry.find("w:embedRegular", NS)
        bold = entry.find("w:embedBold", NS)
        assert regular is not None and bold is not None
        assert regular.get(qn("w:fontKey")).startswith("{")
        rels = z.read("word/_rels/fontTable.xml.rels").decode()
        assert regular.get(qn("r:id")) in rels and "fonts/font1.odttf" in rels
        assert b"embedTrueTypeFonts" in z.read("word/settings.xml")
        assert b'Extension="odttf"' in z.read("[Content_Types].xml")
        # The stored file is the obfuscated font: de-obfuscating gives the original.
        stored = z.read("word/fonts/font1.odttf")
        assert fe.obfuscate(stored, regular.get(qn("w:fontKey"))) == _dejavu().read_bytes()


def test_the_fallback_embeds_under_the_clone_name_and_rewrites_runs(tmp_path):
    document = Document()
    run = document.add_paragraph().add_run("x")
    run.font.name = "Segoe UI"
    plans = {"Segoe UI": fe.Plan(2, "Selawik", {"regular": _dejavu()})}

    mapping = dx.embed_fonts(document, plans, embed_under_source_name=False)
    out = tmp_path / "e.docx"
    document.save(str(out))

    assert mapping == {"Segoe UI": "Selawik"}
    assert run.font.name == "Selawik"
    with zipfile.ZipFile(out) as z:
        table = etree.fromstring(z.read("word/fontTable.xml"))
        assert table.find("w:font[@w:name='Selawik']/w:embedRegular", NS) is not None


def test_no_plans_leaves_the_package_untouched(tmp_path):
    document = Document()
    document.add_paragraph().add_run("x").font.name = "Segoe UI"
    assert dx.embed_fonts(document, {}) == {}
    out = tmp_path / "e.docx"
    document.save(str(out))
    with zipfile.ZipFile(out) as z:
        assert not any(n.startswith("word/fonts/") for n in z.namelist())
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_convert_docx_embed.py`
Expected: FAIL — `AttributeError: obfuscate` / `embed_fonts`.

- [ ] **Step 3: Implement `obfuscate`**

Append to `fonts_embed.py`:

```python
import uuid


def new_font_key() -> str:
    return "{" + str(uuid.uuid4()).upper() + "}"


def obfuscate(data: bytes, font_key: str) -> bytes:
    """ECMA-376 Part 2 (Open Packaging Conventions), obfuscated font: the
    first 32 bytes XORed with the GUID's 16 bytes taken in reverse order,
    applied twice over. Its own inverse."""
    guid = bytes.fromhex(font_key.strip("{}").replace("-", ""))[::-1]
    head = bytes(b ^ guid[i % 16] for i, b in enumerate(data[:32]))
    return head + data[32:]
```

- [ ] **Step 4: Implement `embed_fonts` in `docx.py`**

python-docx has no font part type; the package is edited at the OPC level. Add after `declare_fonts`:

```python
_FONT_REL_TYPE = ("http://schemas.openxmlformats.org/officeDocument/2006/"
                  "relationships/font")
_ODTTF_CONTENT_TYPE = ("application/vnd.openxmlformats-officedocument."
                       "obfuscatedFont")
_EMBED_TAGS = {"regular": "w:embedRegular", "bold": "w:embedBold",
               "italic": "w:embedItalic", "bolditalic": "w:embedBoldItalic"}


def embed_fonts(document, plans: dict, embed_under_source_name: bool = True
                ) -> dict[str, str]:
    """Put each planned font file into the package and point the font
    table at it. Returns `{source family: family the runs now name}`.

    Under the source name (spec §3.2 tier 2): a Word that has the real
    face uses it, one that does not -- and LibreOffice -- uses the
    embedded clone, and all set the same widths. When Task 1's spike
    found LibreOffice ignores a foreign file under a declared name,
    `embed_under_source_name=False` embeds under the clone's own name
    and rewrites every `w:rFonts` that named the source.
    """
    from docx.opc.constants import RELATIONSHIP_TYPE as RT  # noqa: F401  (documented location of the constants)
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml.ns import qn
    from lxml import etree

    from . import fonts_embed

    if not plans:
        return {}
    package = document.part.package
    table_part = next(p for p in package.iter_parts()
                      if str(p.partname) == _FONT_TABLE_PARTNAME)
    table = etree.fromstring(table_part.blob)
    mapping: dict[str, str] = {}
    counter = sum(1 for p in package.iter_parts()
                  if str(p.partname).startswith("/word/fonts/"))
    for source_family, plan in plans.items():
        name = source_family if embed_under_source_name else plan.family
        mapping[source_family] = name
        entry = next((f for f in table.iter(qn("w:font"))
                      if f.get(qn("w:name")) == name), None)
        if entry is None:
            entry = etree.SubElement(table, qn("w:font"))
            entry.set(qn("w:name"), name)
        for cut, path in plan.files.items():
            counter += 1
            key = fonts_embed.new_font_key()
            blob = fonts_embed.obfuscate(path.read_bytes(), key)
            part = Part(PackURI(f"/word/fonts/font{counter}.odttf"),
                        _ODTTF_CONTENT_TYPE, blob, package)
            rel_id = table_part.relate_to(part, _FONT_REL_TYPE)
            embed = etree.SubElement(entry, qn(_EMBED_TAGS[cut]))
            embed.set(qn("r:id"), rel_id)
            embed.set(qn("w:fontKey"), key)
            embed.set(qn("w:subsetted"), "0")
    table_part._blob = etree.tostring(table, xml_declaration=True,
                                      encoding="UTF-8", standalone=True)
    # settings: <w:embedTrueTypeFonts/> as the first child.
    settings = document.settings.element
    if settings.find(qn("w:embedTrueTypeFonts")) is None:
        settings.insert(0, etree.SubElement(settings, qn("w:embedTrueTypeFonts")))
    if not embed_under_source_name:
        for rfonts in document.element.body.iter(qn("w:rFonts")):
            for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
                if rfonts.get(qn(attr)) in mapping:
                    rfonts.set(qn(attr), mapping[rfonts.get(qn(attr))])
    return mapping
```

`[Content_Types].xml` gains the `odttf` default automatically because python-docx writes a `Default` for every part's extension whose content type is registered on the part (`Part(..., content_type, ...)`); verify with the test — if the `Extension="odttf"` assertion fails, add the default explicitly through `package._content_types` (python-docx builds content types at save from `part.content_type`, so this should not be needed).

`table_part.relate_to(part, reltype)` is python-docx's OPC API on `Part`; it creates `word/_rels/fontTable.xml.rels` at save.

- [ ] **Step 5: Run the tests**

Run: `uv run pytest -q tests/test_convert_docx_embed.py`
Expected: PASS. Then open the saved docx from `test_a_plan_is_embedded_under_the_source_face_name` in LibreOffice by hand once (`soffice --headless --convert-to pdf`) to confirm the package is not rejected as corrupt.

- [ ] **Step 6: Commit**

```bash
git add src/dockit/convert/fonts_embed.py src/dockit/convert/docx.py tests/test_convert_docx_embed.py
git commit -m "feat: embed the planned font files into the docx package"
```

---

### Task 7: Fetch clone and fallback fonts in `setup.sh`

**Files:**
- Modify: `setup.sh`
- Modify: `.gitignore` (HEAD version; add `/vendor/fonts/` and `/example_holdout/` — coordinate with the user, whose working copy of `.gitignore` is modified)
- Test: `tests/test_convert_fonts_embed.py` (one test)

**Interfaces:**
- Produces: `vendor/fonts/<Family>-<Cut>.ttf` for Selawik, Carlito, Caladea, Liberation Sans/Serif/Mono, Gelasio, Noto Sans, Noto Serif, Noto Sans Mono; `fonts_embed.VENDOR_DIR: Path` = `<repo>/vendor/fonts`.

- [ ] **Step 1: Write the failing test**

```python
def test_vendor_dir_is_the_repo_s_vendor_fonts():
    assert fe.VENDOR_DIR.name == "fonts" and fe.VENDOR_DIR.parent.name == "vendor"
```

- [ ] **Step 2: Add `VENDOR_DIR` and the fetch script**

In `fonts_embed.py`:

```python
VENDOR_DIR = Path(__file__).resolve().parents[3] / "vendor" / "fonts"
```

In `setup.sh`, after the uv bootstrap:

```bash
# Free fonts docx-layout embeds (spec 2026-09-18 §3.2). Never committed.
FONTS="$ROOT/vendor/fonts"
mkdir -p "$FONTS"
fetch_font () {   # fetch_font <url-of-zip> <glob-inside-zip>
  tmp="$(mktemp)"; curl -fsSL "$1" -o "$tmp" && unzip -o -j -q "$tmp" "$2" -d "$FONTS" || echo "warn: $1 not fetched"; rm -f "$tmp"
}
fetch_font https://github.com/microsoft/Selawik/archive/refs/heads/master.zip '*/fonts/Selawik-*.ttf'
fetch_font https://github.com/googlefonts/carlito/archive/refs/heads/main.zip '*/fonts/ttf/Carlito-*.ttf'
fetch_font https://github.com/googlefonts/caladea/archive/refs/heads/main.zip '*/fonts/ttf/Caladea-*.ttf'
fetch_font https://github.com/liberationfonts/liberation-fonts/files/7261482/liberation-fonts-ttf-2.1.5.tar.gz.zip '*Liberation*.ttf' 2>/dev/null || true
fetch_font https://github.com/SorkinType/Gelasio/archive/refs/heads/main.zip '*/fonts/ttf/Gelasio-*.ttf'
fetch_font https://github.com/notofonts/latin-greek-cyrillic/releases/latest/download/NotoSans-hinted.zip 'NotoSans-{Regular,Bold,Italic,BoldItalic}.ttf'
fetch_font https://github.com/notofonts/latin-greek-cyrillic/releases/latest/download/NotoSerif-hinted.zip 'NotoSerif-{Regular,Bold,Italic,BoldItalic}.ttf'
fetch_font https://github.com/notofonts/latin-greek-cyrillic/releases/latest/download/NotoSansMono-hinted.zip 'NotoSansMono-{Regular,Bold}.ttf'
# System copies are the fallback when a download fails (fontconfig, see fonts_embed.vendor_font).
for f in /usr/share/fonts/truetype/liberation/Liberation{Sans,Serif,Mono}-{Regular,Bold,Italic,BoldItalic}.ttf \
         /usr/share/fonts/truetype/crosextra/{Carlito,Caladea}-{Regular,Bold,Italic,BoldItalic}.ttf \
         /usr/share/fonts/truetype/noto/Noto{Sans,Serif,SansMono}-{Regular,Bold,Italic,BoldItalic}.ttf; do
  [ -f "$f" ] && [ ! -f "$FONTS/$(basename "$f")" ] && cp "$f" "$FONTS/"
done
ls "$FONTS" | wc -l
```

The URLs are the projects' canonical GitHub locations as of 2026-09; if one has moved, the system-copy loop covers everything but Selawik and Gelasio, and `vendor_font` also falls back to fontconfig at run time.

- [ ] **Step 3: Run setup and the test**

Run: `./setup.sh && ls vendor/fonts | head -30 && uv run pytest -q tests/test_convert_fonts_embed.py`
Expected: `Selawik-Regular.ttf`, `Carlito-Regular.ttf`, `NotoSans-Regular.ttf`, … present; PASS.

- [ ] **Step 4: gitignore and commit**

Add to `.gitignore` (the committed one; if the working copy is still the user's all-commented version, ask before touching it):

```
# Free fonts fetched by setup.sh for docx embedding (spec 2026-09-18 §3.2).
/vendor/fonts/
# Held-out fidelity corpus: measured, never used to motivate a fix (spec §5.3).
/example_holdout/
```

```bash
git add setup.sh .gitignore src/dockit/convert/fonts_embed.py tests/test_convert_fonts_embed.py
git commit -m "chore: fetch the free clone and fallback fonts docx-layout embeds"
```

---

### Task 8: Width fitting on runs in docx-layout

**Files:**
- Modify: `src/dockit/convert/docx.py` (`apply_width_fit`)
- Modify: `src/dockit/convert/docx_layout.py`: `_emit_paragraph` run loop (~line 2900, `paragraph.add_run(lead + expand_wide_gaps(run_spec))`), `_run_pieces`/`split_at_xs` (pieces gain `"ink"`), `_emit_kv_table` and `_emit_columnar_table` where pieces become runs (`_apply_font(paragraph.add_run(spec["text"]), spec.get("font"))`)
- Test: `tests/test_convert_docx_layout.py`

**Interfaces:**
- Consumes: `fonts_embed.width_fit`, `fonts_embed.Plan`.
- Produces:
  - `docx.apply_width_fit(run, fit: tuple[int, int] | None) -> None` — writes `w:w` and `w:spacing` on the run's `rPr` (nothing for None).
  - `docx_layout` module-level `_WIDTH_FIT: dict[str, Path]` — family -> fallback file, set per document by `to_docx_layout` from the tier-3 plans (empty for tiers 1/2), read by the run emitters; `_fit_run(run, text, font, ink)` helper.
  - `split_at_xs` pieces carry `"ink": float | None` (x1 of the piece's last word − x0 of its first).

- [ ] **Step 1: Write the failing tests**

```python
def test_a_tier_three_run_is_fitted_to_its_source_ink(tmp_path, monkeypatch):
    """'Hal 1 dari 2' is 45.44pt of Segoe UI ink; set in DejaVu Sans (the
    fallback this test pins) it would be ~54pt. The run carries `w:w`
    and `w:spacing` that bring it back to 45.44."""
    from docx.oxml.ns import qn

    dejavu = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not dejavu.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    monkeypatch.setattr(dl, "_plan_fonts", lambda pack: {"Segoe UI": dl.fonts_embed.Plan(3, "DejaVu Sans", {"regular": dejavu})})
    line = {"block": "b1", "bbox": [504.5, 895.6, 549.94, 904.6],
            "runs": [{"text": "Hal 1 dari 2",
                      "words": [[504.5, 518.0], [520.0, 524.0], [526.0, 540.0], [542.0, 549.94]],
                      "font": {"name": "Segoe UI", "family": "Segoe UI", "size": 9.0}}]}
    block = _fidelity_block("b1", line["bbox"], "Hal 1 dari 2",
                            font={"family": "Segoe UI", "size": 9.0})
    pack = _manual_fidelity_pack(
        tmp_path, [{"n": 1, "width": 595.28, "height": 935.43,
                    "blocks": [block], "lines": [line]}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "fit.docx")))

    run = next(p for p in document.paragraphs if p.text == "Hal 1 dari 2").runs[0]
    r_pr = run._r.rPr
    w = r_pr.find(qn("w:w"))
    assert w is not None and 70 <= int(w.get(qn("w:val"))) <= 95
    assert r_pr.find(qn("w:spacing")) is not None


def test_tier_one_and_two_runs_are_not_fitted(tmp_path, monkeypatch):
    dejavu = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not dejavu.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    monkeypatch.setattr(dl, "_plan_fonts", lambda pack: {"Segoe UI": dl.fonts_embed.Plan(2, "Selawik", {"regular": dejavu})})
    block = _fidelity_block("b1", (10, 10, 100, 19), "Hal 1 dari 2",
                            font={"family": "Segoe UI", "size": 9.0})
    line = _fidelity_line("b1", block["bbox"], "Hal 1 dari 2")
    line["runs"][0]["font"] = {"family": "Segoe UI", "size": 9.0}
    pack = _manual_fidelity_pack(tmp_path, [{"n": 1, "blocks": [block], "lines": [line]}])

    document = Document(str(dl.to_docx_layout(pack, tmp_path / "nofit.docx")))

    run = next(p for p in document.paragraphs if p.text == "Hal 1 dari 2").runs[0]
    assert run._r.rPr is None or run._r.rPr.find(qn("w:w")) is None


def test_split_pieces_carry_their_ink_width():
    line = {"block": "b", "bbox": [0, 0, 100, 10],
            "runs": [{"text": "A B C D", "words": [[0, 5], [10, 15], [50, 55], [60, 70]],
                      "font": {"size": 8.0}}]}
    left, right = dl.split_at_x(line, 30.0)
    assert left[0]["ink"] == pytest.approx(15.0)
    assert right[0]["ink"] == pytest.approx(20.0)
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_convert_docx_layout.py -k "fitted or carry_their_ink"`
Expected: FAIL — `AttributeError: _plan_fonts` / `KeyError: 'ink'`.

- [ ] **Step 3: `apply_width_fit` in `docx.py`**

```python
def apply_width_fit(run, fit) -> None:
    """`w:w` (character scaling, percent) and `w:spacing` (twips per
    character) on a run -- the pair `fonts_embed.width_fit` computed to
    set the run at the source's ink width in the embedded fallback face.
    Nothing for None."""
    if fit is None:
        return
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    w_percent, spacing_twips = fit
    r_pr = run._r.get_or_add_rPr()
    if w_percent != 100:
        scale = OxmlElement("w:w")
        scale.set(qn("w:val"), str(w_percent))
        r_pr.append(scale)
    if spacing_twips:
        spacing = OxmlElement("w:spacing")
        spacing.set(qn("w:val"), str(spacing_twips))
        r_pr.append(spacing)
```

(`w:w` and `w:spacing` are late in `CT_RPr`'s sequence -- after `w:sz`/`w:color` which `_apply_font` writes; append is in order. If python-docx's `rPr` validation complains, use `r_pr.insert_element_before(el, "w:kern", "w:position", "w:sz", "w:szCs", ...)` per the schema: `w:spacing` precedes `w:w`, both precede `w:kern`.)

- [ ] **Step 4: Plan fonts per document and fit runs in `docx_layout.py`**

At module level near the imports:

```python
from . import fonts_embed

# family -> fallback font file, for the document being written; only
# tier-3 families (spec §3.2) -- an embedded own face or metric clone
# already sets the source's widths and needs no fitting.
_WIDTH_FIT: dict[str, Path] = {}


def _plan_fonts(pack) -> dict[str, fonts_embed.Plan]:
    """One plan per family the pack's lines use."""
    families: set[str] = set()
    for page in pack.manifest().get("pages_index", []):
        for line in pack.page_lines(page["n"]):
            for run in line.get("runs") or []:
                family = (run.get("font") or {}).get("family")
                if family:
                    families.add(family)
    plans = {}
    for family in sorted(families):
        plan = fonts_embed.plan_for(family, pack, fonts_embed.VENDOR_DIR)
        if plan is not None:
            plans[family] = plan
    return plans


def _fit_run(run, text: str, font: dict | None, ink: float | None) -> None:
    family = (font or {}).get("family")
    size = (font or {}).get("size")
    path = _WIDTH_FIT.get(family)
    if path is None or not size or ink is None:
        return
    from .docx import apply_width_fit

    apply_width_fit(run, fonts_embed.width_fit(text, float(size), ink, path))
```

In `to_docx_layout`, right after `document = Document()`:

```python
    plans = _plan_fonts(pack)
    _WIDTH_FIT.clear()
    _WIDTH_FIT.update({family: plan.files["regular"]
                       for family, plan in plans.items() if plan.tier == 3})
```

and before `declare_fonts(document)`:

```python
    embed_fonts(document, plans, embed_under_source_name=EMBED_UNDER_SOURCE_NAME)
```

with `EMBED_UNDER_SOURCE_NAME = True` (or False, per Task 1's decision) defined next to `_WIDTH_FIT`, and `from .docx import declare_fonts, embed_fonts`.

In `_emit_paragraph`'s run loop, where `run = paragraph.add_run(lead + expand_wide_gaps(run_spec))` then `_apply_font(run, run_spec.get("font"))`: after `_apply_font`, add

```python
                    words = run_spec.get("words") or []
                    ink = (float(words[-1][1]) - float(words[0][0])) if words else None
                    _fit_run(run, run_spec.get("text") or "", run_spec.get("font"), ink)
```

In `split_at_xs`, give each piece its ink: track `first_x0`/`last_x1` of the tokens taken into `taken`, and emit `{"text": ..., "font": font, "ink": last_x1 - first_x0}`; a run whose text and positions disagree gets `"ink": None`. In `_emit_kv_table` and `_emit_columnar_table` where a piece becomes a run (`_apply_font(paragraph.add_run(spec["text"]), spec.get("font"))`), bind the run and call `_fit_run(run, spec["text"], spec.get("font"), spec.get("ink"))`.

- [ ] **Step 5: Run the tests, then the whole docx-layout suite**

Run: `uv run pytest -q tests/test_convert_docx_layout.py`
Expected: PASS. Existing tests build packs with no `fonts` and fonts like "Times New Roman" -> tier 2 via fontconfig (Liberation Serif) if installed -> no fitting; otherwise no plan -> unchanged output. If a test that pins exact XML breaks because `embed_fonts` added parts, the assertion is on `document.xml` content and should be unaffected; investigate before loosening.

- [ ] **Step 6: Commit**

```bash
git add src/dockit/convert/docx.py src/dockit/convert/docx_layout.py tests/test_convert_docx_layout.py
git commit -m "feat: embed the planned faces and fit tier-three runs to the source's ink"
```

---

### Task 9: The docx-layout fidelity metric

**Files:**
- Create: `tests/fidelity/docx_metrics.py`
- Test: `tests/test_docx_metrics.py`

**Interfaces:**
- Produces: `docx_metrics.measure(pdf: Path, workdir) -> dict | None` with keys `pages_source`, `pages`, `matched`, `mean_dx`, `mean_dy`, `p95_dy`, `extra_wraps`; `None` when `soffice` is absent. `docx_metrics.SOFFICE: str | None`.
- Consumes: `dockit.ingest.ingest`, `dockit.convert.run(pack, "docx-layout", out)`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_docx_metrics.py
import shutil
import tempfile
from pathlib import Path

import pytest

from tests.fidelity import docx_metrics, pipeline

needs_soffice = pytest.mark.skipif(docx_metrics.SOFFICE is None,
                                   reason="soffice not installed")


def test_words_are_compared_by_page_and_text():
    src = {(0, "Nama"): [(10.0, 20.0)], (0, "NIM"): [(10.0, 40.0)], (1, "Hal"): [(500.0, 900.0)]}
    out = {(0, "Nama"): [(10.5, 22.0)], (0, "NIM"): [(10.0, 40.0), (10.0, 60.0)], (1, "Hal"): [(500.0, 930.0)]}
    metrics = docx_metrics.compare(src, out, pages_source=2, pages_out=2)
    # 'NIM' appears twice in the output: ambiguous, not matched.
    assert metrics["matched"] == pytest.approx(2 / 3, abs=0.01)
    assert metrics["mean_dx"] == pytest.approx(0.25, abs=0.01)
    assert metrics["mean_dy"] == pytest.approx(16.0, abs=0.01)
    assert metrics["p95_dy"] == pytest.approx(30.0, abs=0.5)


def test_an_extra_wrap_is_a_word_that_starts_a_new_line_in_the_render_only():
    # One page each: a list of pages, each a list of lines of (text, x0).
    src_pages = [[[("Hal", 0.0), ("1", 10.0), ("dari", 20.0), ("2", 40.0)]]]
    out_pages = [[[("Hal", 0.0), ("1", 10.0), ("dari", 20.0)], [("2", 0.0)]]]
    assert docx_metrics.extra_wraps(src_pages, out_pages) == 1
    assert docx_metrics.extra_wraps(src_pages, src_pages) == 0


@needs_soffice
def test_measure_runs_end_to_end_on_the_first_corpus_document():
    pdf = pipeline.corpus()[0]
    with tempfile.TemporaryDirectory() as tmp:
        metrics = docx_metrics.measure(pdf, tmp)
    assert set(metrics) == {"pages_source", "pages", "matched", "mean_dx", "mean_dy",
                            "p95_dy", "extra_wraps"}
    assert metrics["pages_source"] >= 1 and 0.0 <= metrics["matched"] <= 1.0
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_docx_metrics.py`
Expected: FAIL — `ImportError`.

- [ ] **Step 3: Implement**

```python
# tests/fidelity/docx_metrics.py
"""docx-layout measured against its source, word by word.

Render with LibreOffice, read the words back with pdfplumber, and compare
each (page, text) that is unique on both sides. The numbers are the
spec's (2026-09-18 §5.1): page count, matched share, mean/95th-percentile
offsets, and the count of wraps the render added.
"""

from __future__ import annotations

import shutil
import statistics
import subprocess
from pathlib import Path

import pdfplumber

from dockit.convert import run as convert_run
from dockit.docpack import DocPack
from dockit.ingest import ingest

SOFFICE = shutil.which("soffice") or shutil.which("libreoffice")


def words_by_page(pdf_path: Path) -> tuple[dict, list, int]:
    """`({(page, text): [(x0, top), ...]}, lines, page count)`; `lines` is
    per page a list of lines, each `[(text, x0), ...]` in reading order,
    grouped by `top` within 2pt."""
    positions: dict = {}
    lines: list = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for index, page in enumerate(pdf.pages):
            page_lines: list = []
            current: list = []
            current_top = None
            for word in sorted(page.extract_words(), key=lambda w: (round(w["top"]), w["x0"])):
                positions.setdefault((index, word["text"]), []).append((word["x0"], word["top"]))
                if current_top is None or abs(word["top"] - current_top) > 2.0:
                    if current:
                        page_lines.append(current)
                    current, current_top = [], word["top"]
                current.append((word["text"], word["x0"]))
            if current:
                page_lines.append(current)
            lines.append(page_lines)
        return positions, lines, len(pdf.pages)


def compare(src: dict, out: dict, *, pages_source: int, pages_out: int) -> dict:
    dx, dy = [], []
    for key, positions in src.items():
        if len(positions) != 1 or len(out.get(key, [])) != 1:
            continue
        (sx, sy), (ox, oy) = positions[0], out[key][0]
        dx.append(abs(ox - sx))
        dy.append(abs(oy - sy))
    unique = sum(1 for p in src.values() if len(p) == 1)
    matched = len(dx) / unique if unique else 0.0
    return {
        "pages_source": pages_source,
        "pages": pages_out,
        "matched": round(matched, 3),
        "mean_dx": round(statistics.mean(dx), 2) if dx else 0.0,
        "mean_dy": round(statistics.mean(dy), 2) if dy else 0.0,
        "p95_dy": round(sorted(dy)[int(0.95 * (len(dy) - 1))], 2) if dy else 0.0,
    }


def extra_wraps(src_lines, out_lines) -> int:
    """Words that begin a line in the render but not in the source, per
    page in order: the render's line starters minus the source's."""
    def starters(pages):
        out = []
        for page in pages:
            counts: dict = {}
            for line in page:
                if line:
                    counts[line[0][0]] = counts.get(line[0][0], 0) + 1
            out.append(counts)
        return out
    extra = 0
    for s_page, o_page in zip(starters(src_lines), starters(out_lines)):
        for text, count in o_page.items():
            extra += max(0, count - s_page.get(text, 0))
    return extra


def measure(pdf: Path, workdir) -> dict | None:
    if SOFFICE is None:
        return None
    pdf = Path(pdf)
    work = Path(workdir)
    pack_root = work / f"dp_{pdf.stem}"
    ingest(pdf, pack_root)
    docx = convert_run(DocPack.open(pack_root), "docx-layout", work / f"{pdf.stem}.docx")
    subprocess.run([SOFFICE, "--headless", "--convert-to", "pdf", "--outdir", str(work), str(docx)],
                   capture_output=True, check=True, timeout=300)
    rendered = work / f"{pdf.stem}.pdf"
    src, src_lines, pages_source = words_by_page(pdf)
    out, out_lines, pages_out = words_by_page(rendered)
    metrics = compare(src, out, pages_source=pages_source, pages_out=pages_out)
    metrics["extra_wraps"] = extra_wraps(src_lines, out_lines)
    return metrics
```

- [ ] **Step 4: Run the tests**

Run: `uv run pytest -q tests/test_docx_metrics.py`
Expected: PASS (the end-to-end one takes ~20s).

- [ ] **Step 5: Commit**

```bash
git add tests/fidelity/docx_metrics.py tests/test_docx_metrics.py
git commit -m "test: measure docx-layout against its source word for word"
```

---

### Task 10: Baselines and the regression gate

**Files:**
- Create: `tests/test_docx_layout_fidelity.py`
- Create: `tests/baselines/<doc>.docx.json` × 12 (generated, reviewed, committed)
- Create: `bin/docx-baselines` (writer script)

**Interfaces:**
- Consumes: `docx_metrics.measure`, `pipeline.corpus`.
- Produces: gate test; baseline files with exactly the keys `pages`, `mean_dy`, `extra_wraps`, `matched` (numbers only).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_docx_layout_fidelity.py
"""The docx-layout gate (spec 2026-09-18 §5.2): pages may not rise,
mean_dy may not rise by more than 0.5pt, extra_wraps may not rise,
matched may not fall by more than 0.02. Skipped without soffice."""
import json
import tempfile
from pathlib import Path

import pytest

from tests.fidelity import docx_metrics, pipeline

BASELINES = Path(__file__).parent / "baselines"
needs_soffice = pytest.mark.skipif(docx_metrics.SOFFICE is None, reason="soffice not installed")


def _baseline(document):
    path = BASELINES / f"{document}.docx.json"
    if not path.is_file():
        pytest.skip(f"no docx baseline for {document}; run bin/docx-baselines and commit after review")
    return json.loads(path.read_text())


def regressions(measured: dict, baseline: dict) -> dict:
    worse = {}
    if measured["pages"] > baseline["pages"]:
        worse["pages"] = (baseline["pages"], measured["pages"])
    if measured["mean_dy"] > baseline["mean_dy"] + 0.5:
        worse["mean_dy"] = (baseline["mean_dy"], measured["mean_dy"])
    if measured["extra_wraps"] > baseline["extra_wraps"]:
        worse["extra_wraps"] = (baseline["extra_wraps"], measured["extra_wraps"])
    if measured["matched"] < baseline["matched"] - 0.02:
        worse["matched"] = (baseline["matched"], measured["matched"])
    return worse


def test_regressions_are_one_sided():
    base = {"pages": 2, "mean_dy": 3.0, "extra_wraps": 1, "matched": 0.9}
    assert regressions({"pages": 2, "mean_dy": 2.0, "extra_wraps": 0, "matched": 0.95}, base) == {}
    assert regressions({"pages": 3, "mean_dy": 3.4, "extra_wraps": 1, "matched": 0.9}, base) == {"pages": (2, 3)}
    assert "mean_dy" in regressions({"pages": 2, "mean_dy": 3.6, "extra_wraps": 1, "matched": 0.9}, base)


@needs_soffice
@pytest.mark.parametrize("pdf", pipeline.corpus(), ids=lambda p: p.stem)
def test_docx_layout_does_not_regress(pdf):
    with tempfile.TemporaryDirectory() as tmp:
        measured = docx_metrics.measure(pdf, tmp)
    worse = regressions(measured, _baseline(pdf.stem))
    assert not worse, f"{pdf.stem}: " + ", ".join(f"{k} {a} -> {b}" for k, (a, b) in sorted(worse.items()))


def test_docx_baselines_hold_numbers_only():
    for path in BASELINES.glob("*.docx.json"):
        data = json.loads(path.read_text())
        assert set(data) == {"pages", "mean_dy", "extra_wraps", "matched"}, path.name
        assert all(isinstance(v, (int, float)) for v in data.values()), path.name
```

- [ ] **Step 2: Write the baseline writer**

```bash
#!/usr/bin/env bash
# bin/docx-baselines -- (re)write tests/baselines/<doc>.docx.json from the current build.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" && exec "$ROOT/.venv/bin/python" - <<'EOF'
import json, tempfile
from pathlib import Path
from tests.fidelity import docx_metrics, pipeline
out = Path("tests/baselines")
for pdf in pipeline.corpus():
    with tempfile.TemporaryDirectory() as tmp:
        m = docx_metrics.measure(pdf, tmp)
    if m is None:
        raise SystemExit("soffice not installed")
    keep = {k: m[k] for k in ("pages", "mean_dy", "extra_wraps", "matched")}
    (out / f"{pdf.stem}.docx.json").write_text(json.dumps(keep, indent=2, sort_keys=True) + "\n")
    print(pdf.stem, keep)
EOF
```

`chmod +x bin/docx-baselines`.

- [ ] **Step 3: Generate the baselines at the CURRENT build (before Task 8 is considered kept)**

Run: `./bin/docx-baselines`
Expected: 12 lines, one per corpus document, and 12 files under `tests/baselines/`. Compare the printed numbers with the table from the session of 2026-09-18 (tes12 pages 3, mean_dy ~2.1; tes2 pages 3, mean_dy ~12.7): same order of magnitude.

- [ ] **Step 4: Run the gate**

Run: `uv run pytest -q tests/test_docx_layout_fidelity.py`
Expected: PASS (measured == baseline).

- [ ] **Step 5: Commit**

```bash
chmod +x bin/docx-baselines
git add bin/docx-baselines tests/test_docx_layout_fidelity.py tests/baselines/*.docx.json
git commit -m "test: gate docx-layout on committed word-level baselines"
```

---

### Task 11: The held-out report

**Files:**
- Modify: `tests/fidelity/report.py` (`main` gains `--holdout`; a docx metric line per document)
- Modify: `tests/fidelity/pipeline.py` (`holdout()` corpus)
- Test: `tests/test_fidelity_report_holdout.py`

**Interfaces:**
- Produces: `pipeline.holdout(root=None) -> list[Path]` (PDFs under `example_holdout/`, sorted); `report.holdout_table(rows: list[dict]) -> str`; `report.passes(metrics: dict) -> bool` (`pages == pages_source and mean_dy < 3.0 and extra_wraps == 0`); CLI `bin/fidelity-report --holdout`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_fidelity_report_holdout.py
from pathlib import Path

from tests.fidelity import pipeline, report


def test_holdout_lists_pdfs_under_example_holdout(tmp_path):
    (tmp_path / "example_holdout").mkdir()
    (tmp_path / "example_holdout" / "holdout02.pdf").write_bytes(b"%PDF")
    (tmp_path / "example_holdout" / "holdout01.pdf").write_bytes(b"%PDF")
    (tmp_path / "example_holdout" / "MANIFEST.tsv").write_text("x")
    assert [p.name for p in pipeline.holdout(tmp_path)] == ["holdout01.pdf", "holdout02.pdf"]


def test_a_document_passes_on_pages_dy_and_wraps():
    assert report.passes({"pages_source": 2, "pages": 2, "mean_dy": 2.9, "extra_wraps": 0})
    assert not report.passes({"pages_source": 2, "pages": 3, "mean_dy": 1.0, "extra_wraps": 0})
    assert not report.passes({"pages_source": 2, "pages": 2, "mean_dy": 3.0, "extra_wraps": 0})
    assert not report.passes({"pages_source": 2, "pages": 2, "mean_dy": 1.0, "extra_wraps": 1})


def test_the_table_ends_with_a_pass_rate():
    rows = [{"document": "holdout01", "pages_source": 1, "pages": 1, "mean_dx": 1.0,
             "mean_dy": 1.0, "p95_dy": 2.0, "extra_wraps": 0, "matched": 0.99},
            {"document": "holdout02", "pages_source": 2, "pages": 3, "mean_dx": 5.0,
             "mean_dy": 9.0, "p95_dy": 30.0, "extra_wraps": 2, "matched": 0.8}]
    text = report.holdout_table(rows)
    assert "holdout01" in text and "holdout02" in text
    assert text.rstrip().endswith("pass rate: 1/2 (50%)")
```

- [ ] **Step 2: Run to verify they fail**

Run: `uv run pytest -q tests/test_fidelity_report_holdout.py`
Expected: FAIL — `AttributeError: holdout` / `passes`.

- [ ] **Step 3: Implement**

In `pipeline.py`:

```python
def holdout(root=None) -> list[Path]:
    """The held-out PDFs under `example_holdout/`, sorted. Measured, never
    used to motivate a fix -- spec 2026-09-18 §5.3."""
    directory = Path(root or ".") / "example_holdout"
    return sorted(directory.glob("*.pdf")) if directory.is_dir() else []
```

In `report.py`:

```python
import argparse
from . import docx_metrics

PASS_DY_PT = 3.0


def passes(metrics: dict) -> bool:
    return (metrics["pages"] == metrics["pages_source"]
            and metrics["mean_dy"] < PASS_DY_PT
            and metrics["extra_wraps"] == 0)


def holdout_table(rows: list[dict]) -> str:
    header = f"{'document':12} {'pages':>7} {'mean_dx':>8} {'mean_dy':>8} {'p95_dy':>7} {'wraps':>6} {'matched':>8}  pass"
    lines = [header]
    passed = 0
    for row in rows:
        ok = passes(row)
        passed += ok
        lines.append(f"{row['document']:12} {row['pages']:>3}/{row['pages_source']:<3} "
                     f"{row['mean_dx']:8.2f} {row['mean_dy']:8.2f} {row['p95_dy']:7.2f} "
                     f"{row['extra_wraps']:>6} {row['matched']:8.3f}  {'yes' if ok else 'no'}")
    lines.append(f"pass rate: {passed}/{len(rows)} ({round(100 * passed / len(rows)) if rows else 0}%)")
    return "\n".join(lines)


def holdout_main() -> int:
    documents = pipeline.holdout(ROOT)
    if not documents:
        print("no example_holdout/ corpus")
        return 1
    rows = []
    for pdf in documents:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                metrics = docx_metrics.measure(pdf, tmp)
        except Exception as exc:  # noqa: BLE001 -- one document must not blind the report
            print(f"{pdf.stem}: FAILED {type(exc).__name__}: {exc}")
            continue
        if metrics is None:
            print("soffice not installed")
            return 1
        rows.append({"document": pdf.stem, **metrics})
        print(rows[-1], flush=True)
    print(holdout_table(rows))
    return 0
```

and in `main()`: parse `--holdout` with argparse (`parser.add_argument("--holdout", action="store_true")`); when set, `return holdout_main()`. Also add, in `_document`'s printed lines for the corpus, one line `docx-layout: pages a/b mean_dy x extra_wraps n` from `docx_metrics.measure(pdf, tmp)` when `SOFFICE` is present.

- [ ] **Step 4: Run tests and the report**

Run: `uv run pytest -q tests/test_fidelity_report_holdout.py && ./bin/fidelity-report --holdout`
Expected: PASS; a 31-row table ending with `pass rate: N/31 (..%)`. Record this number in the handoff as the **pre-fonts baseline of the held-out set** — the number Task 12 is judged against. (Run this BEFORE Task 8 is merged if the tasks are being executed out of order; if Task 8 is already in, temporarily set `_WIDTH_FIT` empty and `plans = {}` to get the pre-fonts number, and note it.)

- [ ] **Step 5: Commit**

```bash
git add tests/fidelity/pipeline.py tests/fidelity/report.py tests/test_fidelity_report_holdout.py
git commit -m "test: report the held-out corpus through the docx-layout metric"
```

---

### Task 12: Phase gate — measure, decide, record

**Files:**
- Modify: `tests/baselines/*.docx.json` (re-pin if kept)
- Modify: `.agents/HANDOFF.md`

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Corpus, with fonts on**

Run: `uv run pytest -q tests/test_docx_layout_fidelity.py tests/test_fidelity_harness.py`
Expected: no regression on the 12 corpus documents against the Task 10 baselines (pinned before fonts). Note improvements printed.

- [ ] **Step 2: Held-out, with fonts on**

Run: `./bin/fidelity-report --holdout`
Expected: `extra_wraps` summed over the 31 documents is LOWER than the pre-fonts number from Task 11 Step 4, and the pass rate is not lower. Spec §5.4: phase 1 is kept when the corpus does not regress AND held-out extra_wraps falls.

- [ ] **Step 3: Decide**

Kept: re-pin the corpus baselines (`./bin/docx-baselines`) and commit them.
Not kept: `git revert` Task 8's commit (the fitting and embedding call) and Task 7's fetch, keep Tasks 3–6 and 9–11 (extraction, metric, report are useful regardless), and say why in the handoff.

- [ ] **Step 4: Handoff**

Append to `.agents/HANDOFF.md`: the spikes' answers, the tier each corpus family landed in, the corpus table before/after, the held-out table before/after with the pass rate, the decision, and what plan 2 (frames) should read first.

- [ ] **Step 5: Commit**

```bash
git add tests/baselines/*.docx.json .agents/HANDOFF.md
git commit -m "docs: record the fonts phase gate -- corpus and held-out before/after"
```

---

## Decisions

(Filled in by Tasks 1 and 2 at execution time.)

- Task 1: EMBED_UNDER_SOURCE_NAME = True (LibreOffice 26.2.5.2, Carlito embedded under "Segoe UI" rendered as Carlito-Regular; Selawik unavailable offline)
- Task 2: FRAMEPR_OK = True (LibreOffice x/y = 300.1/501.6 for a 300/500 frame; Word = same placement, confirmed by the user 2026-09-19)
