import json

import pytest

from dockit.docpack import DOCPACK_VERSION, DocPack
from dockit.errors import DockitError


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
