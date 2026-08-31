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


def test_open_rejects_a_directory_that_is_not_a_docpack(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(DockitError) as caught:
        DocPack.open(tmp_path / "empty")
    assert caught.value.code == "BAD_INPUT"
