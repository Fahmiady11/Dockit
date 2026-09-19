import json

import pytest

from dockit.docpack import DOCPACK_VERSION, DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest


def test_create_lays_out_the_directories(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    for sub in ("pages", "tables", "images", "render", "slices"):
        assert (pack.root / sub).is_dir()


def test_page_round_trip(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    blocks = [{"id": "p0001_b01", "page": 1, "bbox": [10, 10, 100, 24],
               "role": "heading", "text": "Title",
               "font": {"name": "helvetica", "size": 18.0}, "order": 0}]
    pack.write_page(1, "# Title\n", blocks)
    assert (pack.root / "pages" / "0001.md").exists()
    assert pack.page_md(1) == "# Title\n"
    assert pack.page_blocks(1) == blocks


def test_table_round_trip_preserves_cells(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    rows = [["Region", "Q1"], ["North", "120"], ["Comma, cell", "1,250"]]
    pack.write_table("p0001_t01", rows)
    assert pack.table_rows("p0001_t01") == rows


def test_manifest_carries_version_and_token_totals(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "x" * 400, [])
    manifest = pack.build_manifest(
        source="a.pdf", sha256="deadbeef", kind="digital",
        ocr=None, toc=[],
        pages=[{"n": 1, "chars": 400, "est_tokens": 100, "tables": 0,
                "images": 0, "heading": None, "ocr_conf": None}],
        tables=[])
    pack.write_manifest(manifest)
    loaded = pack.manifest()
    assert loaded["version"] == DOCPACK_VERSION
    assert loaded["totals"]["est_tokens_full"] == 100
    assert loaded["totals"]["est_tokens_manifest"] > 0
    assert loaded["pages"] == 1


def test_manifest_stays_far_smaller_than_the_document(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pages = []
    for n in range(1, 43):
        pack.write_page(n, "word " * 800, [])
        pages.append({"n": n, "chars": 4000, "est_tokens": 1000, "tables": 0,
                      "images": 0, "heading": f"Section {n}", "ocr_conf": None})
    manifest = pack.build_manifest(source="big.pdf", sha256="x", kind="digital",
                                   ocr=None, toc=[], pages=pages, tables=[])
    pack.write_manifest(manifest)
    size = len(json.dumps(pack.manifest()))
    assert manifest["totals"]["est_tokens_manifest"] < 2000
    assert size < manifest["totals"]["est_tokens_full"]


def test_manifest_does_not_scale_with_table_cell_count(
    real_sejajar_geometry_pdf, tmp_path
):
    """The regression this whole invariant exists to catch.

    Per-cell table geometry used to be inlined on every manifest table
    entry, so the manifest grew with CELL count rather than with table
    count. On the real two-page transcript that made `manifest.json` 14,730
    bytes / 4,158 est. tokens against 191 est. tokens of page text -- the
    small cheap index costing 20x the document it indexes, which is the one
    claim `dockit` makes that an agent tests first.

    This fixture reproduces the real document's own table geometry (33 + 32
    rows x 4 cols = 260 cells). Measured by running this test against the
    pre-fix code: est_tokens_manifest was 2,200 and the manifest 7,713
    bytes against 1,532 bytes of content -- an index 5x the size of the
    document. With the geometry moved to per-table sidecars it is 237
    tokens / 923 bytes. Both bounds below therefore FAIL on the pre-fix
    code (by 4.4x and 5.0x), and neither is tight enough to flake.

    Note the denominator: `est_tokens_full` counts page MARKDOWN only, and
    a lattice table's content lives in its CSV with only a one-line stub in
    the markdown -- so on a table-dominated document `est_tokens_full`
    (28 here) is structurally tiny and is the wrong thing to compare
    against. The document's real retrievable content is pages/*.md PLUS
    tables/*.csv, which is what the ratio assertion uses.
    """
    manifest = ingest(real_sejajar_geometry_pdf, tmp_path / "dp")
    root = tmp_path / "dp"

    # 1. Absolute bound. 260 cells x 4 numbers each is what used to be in
    #    here; 500 tokens is roughly 2x the current cost and 4.4x below
    #    the pre-fix 2,200.
    assert manifest["totals"]["est_tokens_manifest"] < 500

    # 2. The index must be smaller than the content it indexes.
    manifest_bytes = (root / "manifest.json").stat().st_size
    content_bytes = sum(p.stat().st_size for p in
                        list((root / "pages").glob("*.md"))
                        + list((root / "tables").glob("*.csv")))
    assert manifest_bytes < content_bytes

    # 3. Where the bytes went: the sidecars carry multiples of the whole
    #    manifest, which is precisely why they must not be inside it.
    sidecar_bytes = sum(p.stat().st_size for p in
                        (root / "tables").glob("*.bbox.json"))
    assert sidecar_bytes > 3 * manifest_bytes


def test_table_font_does_not_scale_with_table_size(real_sejajar_geometry_pdf,
                                                   tmp_path):
    """Two scalars per table, so the manifest stays an index. This is the
    same invariant `test_manifest_does_not_scale_with_table_cell_count`
    protects; font must not reintroduce what cell_bbox was moved out for."""
    import json
    from dockit.ingest import ingest

    ingest(real_sejajar_geometry_pdf, tmp_path / "dp")
    raw = (tmp_path / "dp" / "manifest.json").read_text()
    manifest = json.loads(raw)
    per_table = len(raw) / max(1, len(manifest["tables"]))
    total_cells = sum(e["row_count"] * e["cols"] for e in manifest["tables"])
    assert total_cells > 100, "fixture should be big enough to matter"
    # Bytes per table must not track cell count: a per-cell font structure
    # on this fixture would be hundreds of entries per table.
    assert per_table < 900, f"{per_table:.0f} bytes/table suggests per-cell data"


def test_cell_bbox_sidecar_round_trip(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    cell_bbox = [[[0.0, 0.0, 10.0, 5.0], [10.0, 0.0, 20.0, 5.0]],
                 [[0.0, 5.0, 10.0, 9.5], None]]
    path = pack.write_table_cell_bbox("p0001_t01", cell_bbox)
    assert path == tmp_path / "dp" / "tables" / "p0001_t01.bbox.json"
    assert pack.table_cell_bbox("p0001_t01") == cell_bbox
    # Compact, for the same reason manifest.json is: machine-only numbers.
    on_disk = path.read_text(encoding="utf-8")
    assert " " not in on_disk


def test_table_cell_bbox_is_none_when_a_table_has_no_geometry(tmp_path):
    """Absent is a legitimate state, not an error: only lattice tables get
    per-cell geometry, so a stream table simply has no sidecar and the one
    consumer takes its no-geometry fallback path."""
    pack = DocPack.create(tmp_path / "dp")
    pack.write_table("p0001_t01", [["A", "B"], ["1", "2"]])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[], tables=[{"id": "p0001_t01", "page": 1, "row_count": 2,
                           "cols": 2, "header": ["A", "B"],
                           "strategy": "stream", "confidence": 0.6,
                           "continues": None, "adjacent": None,
                           "suspect": None}]))
    assert pack.table_cell_bbox("p0001_t01") is None
    # An id that names no table at all is also None, never a raise.
    assert pack.table_cell_bbox("p9999_t99") is None


def test_table_cell_bbox_falls_back_to_an_old_docpacks_manifest_field(tmp_path):
    """BACKWARD COMPATIBILITY, deliberate: a docpack ingested before the
    sidecar existed has `cell_bbox` inline on its manifest table entry and
    no sidecar file. Rather than silently demoting those docpacks to
    docx-exact's lower-fidelity no-geometry fallback, the reader reads the
    old field -- so an existing docpack keeps full per-cell fidelity with
    no re-ingest. Nothing on the write side produces that field any more.

    Built here from an OLD-SHAPED manifest directly, since current ingest
    can no longer produce one."""
    pack = DocPack.create(tmp_path / "dp")
    legacy_bbox = [[[0.0, 0.0, 10.0, 5.0], [10.0, 0.0, 20.0, 5.0]],
                   [[0.0, 5.0, 10.0, 9.5], [10.0, 5.0, 20.0, 9.5]]]
    pack.write_table("p0001_t01", [["A", "B"], ["1", "2"]])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[], tables=[{"id": "p0001_t01", "page": 1, "row_count": 2,
                           "cols": 2, "header": ["A", "B"],
                           "strategy": "lattice", "confidence": 0.9,
                           "continues": None, "adjacent": None,
                           "suspect": None, "cell_bbox": legacy_bbox}]))
    assert pack.table_cell_bbox("p0001_t01") == legacy_bbox

    # The sidecar is authoritative whenever it exists -- it is never merged
    # with, or overridden by, a stale inline field.
    fresh_bbox = [[[1.0, 1.0, 11.0, 6.0], [11.0, 1.0, 21.0, 6.0]],
                  [[1.0, 6.0, 11.0, 10.5], [11.0, 6.0, 21.0, 10.5]]]
    pack.write_table_cell_bbox("p0001_t01", fresh_bbox)
    assert pack.table_cell_bbox("p0001_t01") == fresh_bbox


def test_manifest_is_written_compactly_not_pretty_printed(tmp_path):
    """manifest.json is machine-only -- read via `dockit outline`/grep/slice,
    never opened raw by a human -- so pretty-printing it costs bytes (and
    therefore tokens) for zero benefit. Confirm it's written compact, and
    that json.loads round-trips to the identical dict regardless of
    formatting."""
    pack = DocPack.create(tmp_path / "dp")
    pages = []
    for n in range(1, 43):
        pack.write_page(n, "word " * 800, [])
        pages.append({"n": n, "chars": 4000, "est_tokens": 1000, "tables": 0,
                      "images": 0, "heading": f"Section {n}", "ocr_conf": None})
    manifest = pack.build_manifest(source="big.pdf", sha256="x", kind="digital",
                                   ocr=None, toc=[], pages=pages, tables=[])
    pack.write_manifest(manifest)

    on_disk = (pack.root / "manifest.json").read_text(encoding="utf-8")
    pretty = json.dumps(manifest, ensure_ascii=False, indent=1)

    # No newline+indent pattern anywhere -- proof it isn't pretty-printed.
    assert "\n " not in on_disk
    # Smaller than the indent=1 rendering of the exact same content.
    assert len(on_disk.encode("utf-8")) < len(pretty.encode("utf-8"))
    # Content is unaffected: json.loads doesn't care about whitespace.
    assert json.loads(on_disk) == manifest


def test_page_blocks_json_is_written_compactly(tmp_path):
    """The blocks JSON alongside each page's markdown is also machine-only
    (read via page_blocks()), so it gets the same compact-serialization
    treatment as manifest.json."""
    pack = DocPack.create(tmp_path / "dp")
    blocks = [{"id": "p0001_b01", "page": 1, "bbox": [10, 10, 100, 24],
               "role": "heading", "text": "Title",
               "font": {"name": "helvetica", "size": 18.0}, "order": 0}]
    pack.write_page(1, "# Title\n", blocks)

    on_disk = (pack.root / "pages" / "0001.blocks.json").read_text(
        encoding="utf-8")
    pretty = json.dumps(blocks, ensure_ascii=False, indent=1)

    assert "\n " not in on_disk
    assert len(on_disk.encode("utf-8")) < len(pretty.encode("utf-8"))
    assert json.loads(on_disk) == blocks


def test_open_rejects_a_directory_that_is_not_a_docpack(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(DockitError) as caught:
        DocPack.open(tmp_path / "empty")
    assert caught.value.code == "BAD_INPUT"


def test_a_fresh_docpack_reports_version_four(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_manifest({"version": DOCPACK_VERSION})
    assert pack.manifest()["version"] == 4


def test_readers_round_trip_the_new_sidecars(ruled_page_pdf, tmp_path):
    from dockit.docpack import DocPack
    from dockit.ingest import ingest

    ingest(ruled_page_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    assert isinstance(pack.page_lines(1), list)
    assert set(pack.page_graphics(1)) == {"rules", "boxes"}
    assert isinstance(pack.page_images(1), list)


def test_missing_sidecars_read_as_empty_not_an_error(tmp_path):
    """A hand-built docpack, and a page that legitimately has none."""
    from dockit.docpack import DocPack

    pack = DocPack.create(tmp_path / "dp")
    assert pack.page_lines(1) == []
    assert pack.page_graphics(1) == {"rules": [], "boxes": []}
    assert pack.page_images(1) == []


def test_require_version_rejects_an_old_docpack(text_pdf, tmp_path):
    import json

    import pytest

    from dockit.docpack import DocPack
    from dockit.errors import DockitError
    from dockit.ingest import ingest

    ingest(text_pdf, tmp_path / "dp")
    path = tmp_path / "dp" / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["version"] = 1
    path.write_text(json.dumps(manifest))

    pack = DocPack.open(tmp_path / "dp")
    with pytest.raises(DockitError) as excinfo:
        pack.require_version(2)
    assert "re-ingest" in str(excinfo.value.hint)


def test_require_version_accepts_a_current_docpack(text_pdf, tmp_path):
    """Tracks `DOCPACK_VERSION` rather than a literal 2: a fresh docpack
    is always exactly the current version, so this must keep testing
    the boundary (current == minimum) as the constant moves, not drift
    into testing "one version ahead of an old minimum"."""
    from dockit.docpack import DOCPACK_VERSION, DocPack
    from dockit.ingest import ingest

    ingest(text_pdf, tmp_path / "dp")
    # must not raise
    DocPack.open(tmp_path / "dp").require_version(DOCPACK_VERSION)


def test_a_continuation_that_reprints_its_header_has_one_header():
    """`tes2` page 2 prints 'NO KODE MATA KULIAH ...' again above its
    remaining rows, so its CSV's first row IS that header while the
    manifest entry carries the parent's copy of the same names. Two
    spellings of one row are one header row, not a header and a data row
    that happens to read like it."""
    from dockit.docpack import table_with_header

    entry = {"continues": "p0001_t01",
             "header": ["NO", "KODE", "MATA  KULIAH"]}
    rows = [["No", "Kode", "Mata Kuliah"], ["22", "AGR2303", "STATISTIK"]]

    assert table_with_header(entry, rows) == (
        ["No", "Kode", "Mata Kuliah"], [["22", "AGR2303", "STATISTIK"]])
    # A continuation whose page prints no header keeps every row as data.
    assert table_with_header(entry, rows[1:]) == (
        ["NO", "KODE", "MATA  KULIAH"], [["22", "AGR2303", "STATISTIK"]])
