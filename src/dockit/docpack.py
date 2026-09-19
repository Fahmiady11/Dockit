"""The docpack: a small manifest over per-page artifacts on disk.

Every stage after ingest reads a docpack and nothing else. The manifest is
built without any model call and is the only file an agent should open first.
"""

import csv
import io
import json
from pathlib import Path

from .errors import DockitError
from .tokens import est_tokens

DOCPACK_VERSION = 4
_SUBDIRS = ("pages", "tables", "images", "render", "slices")


def page_stem(n: int) -> str:
    return f"{n:04d}"


def table_with_header(entry: dict | None,
                      rows: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    """Split a table's on-disk rows into (header, body).

    The one place that knows a continuation table's CSV holds *only* data
    rows: ingest copies the real column names onto the manifest entry of a
    table that ``continues`` another, and deliberately does not repeat them
    inside the CSV. Every consumer that renders a header (``dockit table``,
    the HTML converter, the ``table_with_header`` field strategy) must go
    through here rather than assuming ``rows[0]`` is a header row.
    """
    entry = entry or {}
    header = list(entry.get("header") or [])
    if entry.get("continues"):
        # A continuation whose page PRINTS the column names again keeps
        # them as its CSV's first row (`tes2` page 2 repeats 'NO KODE
        # MATA KULIAH ...' above its four remaining rows); the copy on
        # the manifest entry is the same names spelled by the parent. One
        # header, not two: that row is the header row, spelled the way
        # the CSV and its cell records have it.
        if rows and _same_header(rows[0], header):
            return list(rows[0]), [list(row) for row in rows[1:]]
        return header, [list(row) for row in rows]
    if not rows:
        return header, []
    return list(rows[0]), [list(row) for row in rows[1:]]


def _same_header(row, header) -> bool:
    """Whether `row` spells `header`, ignoring case and spacing."""
    def key(values):
        return [" ".join(str(value).split()).casefold() for value in values]
    return bool(header) and key(row) == key(header)


class DocPack:
    def __init__(self, root):
        self.root = Path(root)

    @classmethod
    def create(cls, root) -> "DocPack":
        pack = cls(root)
        for sub in _SUBDIRS:
            (pack.root / sub).mkdir(parents=True, exist_ok=True)
        return pack

    @classmethod
    def open(cls, root) -> "DocPack":
        pack = cls(root)
        if not (pack.root / "manifest.json").is_file():
            raise DockitError(
                "BAD_INPUT", f"{pack.root} is not a docpack (no manifest.json)",
                hint="run `dockit ingest <file> -o <dir>` first")
        return pack

    # -- writers ---------------------------------------------------------

    def _write_json(self, path: Path, data) -> Path:
        """Every JSON file this class writes goes through here.

        Compact separators are not a formatting preference, they are the
        contract: a docpack's JSON is machine-read numeric data, never
        human-diffed, and the whitespace a pretty printer adds is pure size
        on files that scale with cell, line and segment counts. Three tests
        assert it directly (`test_page_blocks_json_is_written_compactly`,
        `test_cell_bbox_sidecar_round_trip`,
        `test_manifest_is_written_compactly_not_pretty_printed`), and one
        place to change beats seven places to keep in step.
        """
        path.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8")
        return path

    def write_page(self, n: int, markdown: str, blocks: list[dict]) -> None:
        stem = page_stem(n)
        (self.root / "pages" / f"{stem}.md").write_text(markdown, encoding="utf-8")
        self._write_json(self.root / "pages" / f"{stem}.blocks.json", blocks)

    def write_page_graphics(self, n: int, data: dict) -> Path:
        """One page's vector rules and boxes.

        A sidecar, not a manifest field, for the reason
        `write_table_cell_bbox` documents: this scales with the page's
        segment count, and exactly one consumer reads it.
        """
        return self._write_json(
            self.root / "pages" / f"{page_stem(n)}.graphics.json", data)

    def write_page_lines(self, n: int, lines: list[dict]) -> Path:
        """One page's per-line geometry and runs. Sidecar, not manifest --
        this scales with line count, not page count."""
        return self._write_json(
            self.root / "pages" / f"{page_stem(n)}.lines.json", lines)

    def write_page_images(self, n: int, records: list[dict]) -> Path:
        """One page's image placements: name, page rectangle, provenance.

        The bytes are written separately by `write_image`; this records
        only where each one sits, which nothing captured before.
        """
        return self._write_json(
            self.root / "pages" / f"{page_stem(n)}.images.json", records)

    def write_table(self, table_id: str, rows: list[list[str]]) -> Path:
        path = self.root / "tables" / f"{table_id}.csv"
        buffer = io.StringIO()
        csv.writer(buffer, lineterminator="\n").writerows(rows)
        path.write_text(buffer.getvalue(), encoding="utf-8")
        return path

    def write_table_cell_bbox(self, table_id: str,
                              cell_bbox: list[list[list[float] | None]]) -> Path:
        """One table's per-cell geometry, as a sidecar beside its CSV.

        The docpack v1 shape: a bare ``[x0, top, x1, bottom]`` per cell.
        Retained for hand-built docpacks and existing tests; ingest writes
        `write_table_cells` instead, which puts a font beside each bbox.
        `table_cell_bbox` reads both shapes.

        Deliberately NOT a manifest field. `manifest.json` is the small,
        cheap index every agent reads first on every operation, and its
        whole value rests on staying a small fraction of the document it
        indexes; per-cell bboxes scale with CELL count (a 65x7 table is 455
        of them), so carrying them inline made the manifest cost 20x the
        document's own text on a real two-page transcript. Exactly one
        consumer needs them (`convert --to docx-exact`), so they live in a
        per-table file it loads on demand instead.

        Compact separators for the same reason `write_manifest` uses them:
        this is machine-read numeric data, never human-diffed, and the
        whitespace is pure size.
        """
        return self._write_json(
            self.root / "tables" / f"{table_id}.bbox.json", cell_bbox)

    def write_table_cells(self, table_id: str, cells: list) -> Path:
        """One table's per-cell geometry AND face, as a sidecar beside its
        CSV.

        Deliberately NOT a manifest field. `manifest.json` is the small,
        cheap index every agent reads first on every operation, and its
        whole value rests on staying a small fraction of the document it
        indexes; per-cell records scale with CELL count (a 65x7 table is
        455 of them), so carrying them inline made the manifest cost 20x
        the document's own text on a real two-page transcript. Only the
        docx converters read them, on demand.

        Each cell is ``{"bbox": [x0, top, x1, bottom], "font": {...},
        "lines": [[x0, top, x1, bottom], ...]}`` or None. This is the
        docpack v3 shape; v2 wrote the same two keys without `lines`, v1
        wrote a bare bbox in the same file, and `table_cell_bbox` reads
        both the bare and the record shape regardless of which version
        wrote it.

        Compact separators for the same reason `write_manifest` uses them:
        this is machine-read numeric data, never human-diffed, and the
        whitespace is pure size.
        """
        return self._write_json(
            self.root / "tables" / f"{table_id}.bbox.json", cells)

    def write_image(self, name: str, data: bytes) -> Path:
        path = self.root / "images" / name
        path.write_bytes(data)
        return path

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
        font extraction existed, or one with no manifest.json yet at all
        (fontfiles.extract writes font files before any manifest exists,
        so a caller may reasonably ask this mid-ingest)."""
        if not (self.root / "manifest.json").is_file():
            return []
        return list(self.manifest().get("fonts") or [])

    def write_slice(self, name: str, markdown: str) -> Path:
        path = self.root / "slices" / f"{name}.md"
        path.write_text(markdown, encoding="utf-8")
        return path

    def write_text(self, text: str) -> Path:
        path = self.root / "text.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def write_manifest(self, data: dict) -> Path:
        return self._write_json(self.root / "manifest.json", data)

    # -- readers ---------------------------------------------------------

    def manifest(self) -> dict:
        path = self.root / "manifest.json"
        if not path.is_file():
            raise DockitError("BAD_INPUT", f"no manifest in {self.root}",
                              hint="run `dockit ingest` first")
        return json.loads(path.read_text(encoding="utf-8"))

    def page_md(self, n: int) -> str:
        path = self.root / "pages" / f"{page_stem(n)}.md"
        if not path.is_file():
            raise DockitError("NOT_FOUND", f"page {n} is not in this docpack")
        return path.read_text(encoding="utf-8")

    def page_blocks(self, n: int) -> list[dict]:
        path = self.root / "pages" / f"{page_stem(n)}.blocks.json"
        if not path.is_file():
            return []
        return json.loads(path.read_text(encoding="utf-8"))

    def page_lines(self, n: int) -> list[dict]:
        """One page's per-line geometry and runs; empty when absent.

        Absent is legitimate, not an error: a scanned page gets no line
        records (OCR geometry is too imprecise to infer alignment from --
        see fonts.size_is_estimated), and a v1 docpack has none at all.
        Callers that genuinely require them should call `require_version`
        first and get a repairable error, rather than reading emptiness as
        a document with no text.
        """
        path = self.root / "pages" / f"{page_stem(n)}.lines.json"
        if not path.is_file():
            return []
        return json.loads(path.read_text(encoding="utf-8"))

    def page_graphics(self, n: int) -> dict:
        """One page's vector rules and boxes; both empty when absent."""
        path = self.root / "pages" / f"{page_stem(n)}.graphics.json"
        if not path.is_file():
            return {"rules": [], "boxes": []}
        return json.loads(path.read_text(encoding="utf-8"))

    def has_page_graphics(self, n: int) -> bool:
        """Whether this page's graphics were captured at all -- which
        is what makes an EMPTY `page_graphics` a measurement (the page
        draws no line) rather than an absence (a pack written before
        graphics were recorded, or by hand)."""
        return (self.root / "pages" / f"{page_stem(n)}.graphics.json").is_file()

    def page_images(self, n: int) -> list[dict]:
        """One page's image placements; empty when absent."""
        path = self.root / "pages" / f"{page_stem(n)}.images.json"
        if not path.is_file():
            return []
        return json.loads(path.read_text(encoding="utf-8"))

    def require_version(self, minimum: int,
                        reason: str = "the per-line, graphics and image "
                                      "placement data") -> None:
        """Raise unless this docpack is at least `minimum`.

        The geometry sidecars cannot be reconstructed from a v1 docpack --
        the source PDF is the only place that data exists, and by contract
        nothing after ingest reopens it. So the honest answer to an old
        docpack is a repairable error naming the fix, which is the shape
        `docx_exact.to_docx_exact` already uses for missing page
        dimensions.

        Passing this check is not a promise that the data is populated --
        only that the docpack is new enough to carry it. A v3 docpack's
        per-cell `lines` can still be empty on an OCR'd page, and so can a
        v4 docpack's per-run `words`: OCR recovers text, not geometry, so a
        scanned page has no word positions to report regardless of version.
        A consumer of `words` must therefore treat absence as "this feature
        is unavailable here", not as "this page has no text".

        `reason` names what the caller needs, so a second caller wanting
        something else does not inherit a message describing data it
        never reads. The default preserves today's message verbatim for
        every existing caller.
        """
        version = int(self.manifest().get("version") or 1)
        if version < minimum:
            raise DockitError(
                "BAD_INPUT",
                f"this docpack is version {version}; version {minimum} or "
                f"later is needed for {reason} this conversion reads",
                hint="re-ingest the source PDF with this version of dockit")

    def table_rows(self, table_id: str) -> list[list[str]]:
        path = self.root / "tables" / f"{table_id}.csv"
        if not path.is_file():
            raise DockitError("NOT_FOUND", f"no table {table_id} in this docpack")
        with open(path, newline="", encoding="utf-8") as handle:
            return [row for row in csv.reader(handle)]

    def table_cells(self, table_id: str) -> list | None:
        """One table's per-cell records, or None when it has none.

        None -- not an error -- is the normal answer when optional table
        geometry was not captured. Returns the record shape (v2 or later)
        only; a v1 docpack's bare bboxes are not upgraded here because their
        fonts were never measured, and inventing a face is worse than
        reporting its absence.
        """
        path = self.root / "tables" / f"{table_id}.bbox.json"
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not any(cell is not None for row in data for cell in row):
            return data
        sample = next(cell for row in data for cell in row if cell is not None)
        return data if isinstance(sample, dict) else None

    def table_cell_bbox(self, table_id: str) -> list | None:
        """One table's per-cell bboxes, or None when it has none.

        The contract `convert --to docx-exact` depends on: bare
        ``[x0, top, x1, bottom]`` lists, never the record shape (v2 or
        later). A record-shaped sidecar is normalised down here so that
        converter needs no change at all.

        BACKWARD COMPATIBILITY (deliberate): a docpack ingested before the
        sidecar existed has `cell_bbox` on its manifest table entry and no
        sidecar file. That field is read as a fallback here, so an older
        docpack keeps full per-cell docx-exact fidelity without a re-
        ingest. It is read ONLY when no sidecar exists -- the sidecar is
        authoritative whenever present -- and nothing on the write side
        produces it any more.
        """
        path = self.root / "tables" / f"{table_id}.bbox.json"
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            return [[None if cell is None
                     else (cell["bbox"] if isinstance(cell, dict) else cell)
                     for cell in row]
                    for row in data]
        entry = self.table_entry(table_id)
        return (entry or {}).get("cell_bbox")

    def table_entry(self, table_id: str) -> dict | None:
        """The manifest's record for one table, or None if it has none."""
        for entry in self.manifest().get("tables", []):
            if entry.get("id") == table_id:
                return entry
        return None

    def page_count(self) -> int:
        return len(list((self.root / "pages").glob("*.md")))

    # -- manifest assembly ----------------------------------------------

    def build_manifest(self, *, source, sha256, kind, ocr, toc, pages,
                       tables, warnings=None, fonts=()) -> dict:
        manifest = {
            "version": DOCPACK_VERSION,
            "source": str(source),
            "sha256": sha256,
            "pages": len(pages),
            "kind": kind,
            "ocr": ocr,
            "toc": toc,
            "pages_index": pages,
            "tables": tables,
            "warnings": list(warnings) if warnings else [],
            "fonts": list(fonts),
        }
        full = sum(p["est_tokens"] for p in pages)
        manifest["totals"] = {
            "est_tokens_full": full,
            "est_tokens_manifest": est_tokens(json.dumps(manifest)),
        }
        return manifest
