from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def test_bordered_table_is_found_by_lattice(table_pdf, tmp_path):
    manifest = ingest(table_pdf, tmp_path / "dp")
    assert len(manifest["tables"]) == 1
    entry = manifest["tables"][0]
    assert entry["id"] == "p0001_t01"
    assert entry["header"] == fixtures.GROUND_TRUTH["table"]["header"]
    assert entry["rows"] == 4
    assert entry["cols"] == 4
    assert entry["strategy"] == "lattice"


def test_table_csv_holds_every_cell(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    rows = DocPack.open(tmp_path / "dp").table_rows("p0001_t01")
    assert rows[0] == fixtures.GROUND_TRUTH["table"]["header"]
    assert rows[1:] == fixtures.GROUND_TRUTH["table"]["rows"]


def test_page_index_counts_tables(table_pdf, tmp_path):
    manifest = ingest(table_pdf, tmp_path / "dp")
    assert manifest["pages_index"][0]["tables"] == 1


def test_pages_without_tables_report_none(text_pdf, tmp_path):
    manifest = ingest(text_pdf, tmp_path / "dp")
    assert manifest["tables"] == []
    assert all(p["tables"] == 0 for p in manifest["pages_index"])
