import pdfplumber

from dockit.docpack import DocPack
from dockit.ingest import ingest
from dockit.ingest import tables as tables_mod
from tests import fixtures


def test_bordered_table_is_found_by_lattice(table_pdf, tmp_path):
    manifest = ingest(table_pdf, tmp_path / "dp")
    assert len(manifest["tables"]) == 1
    entry = manifest["tables"][0]
    assert entry["id"] == "p0001_t01"
    assert entry["header"] == fixtures.GROUND_TRUTH["table"]["header"]
    assert entry["row_count"] == 4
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


def test_borderless_table_is_found_by_stream(borderless_table_pdf, tmp_path):
    manifest = ingest(borderless_table_pdf, tmp_path / "dp")
    assert len(manifest["tables"]) == 1
    entry = manifest["tables"][0]
    assert entry["header"] == fixtures.GROUND_TRUTH["borderless_table"]["header"]
    assert entry["strategy"] == "stream"
    assert entry["confidence"] == 0.6
    assert manifest["warnings"] == []


class _FakeTable:
    """Stand-in for pdfplumber's Table, exposing just what extract_tables
    reads: .extract() and .bbox."""

    def __init__(self, rows):
        self._rows = rows
        self.bbox = (0.0, 0.0, 100.0, 100.0)

    def extract(self):
        return self._rows


class _FakePage:
    """Stand-in for pdfplumber's Page. find_tables returns one canned
    result per call, in order -- one per strategy extract_tables tries."""

    def __init__(self, results):
        self._results = iter(results)

    def find_tables(self, table_settings=None):
        result = next(self._results)
        if isinstance(result, Exception):
            raise result
        return result


def test_sparse_candidate_rejected_with_fill_ratio_warning():
    # 4 rows x 4 cols = 16 cells, only 4 filled: ratio 0.25, below the 0.5
    # gate. Legitimate MIN_ROWS/MIN_COLS shape, so only the fill ratio
    # trips.
    sparse_rows = [
        ["Region", "Q1", "Q2", "Q3"],
        ["North", "", "", ""],
        ["", "", "", ""],
        ["", "", "", ""],
    ]
    page = _FakePage([[], [_FakeTable(sparse_rows)]])  # lattice: none, stream: sparse
    found, warnings = tables_mod.extract_tables(page, 3)
    assert found == []
    assert any("page 3" in w and "fill ratio" in w for w in warnings)


def test_find_tables_exception_is_recorded_as_a_warning():
    boom = RuntimeError("pdfminer choked on malformed content stream")
    page = _FakePage([boom, boom])  # both strategies raise
    found, warnings = tables_mod.extract_tables(page, 1)
    assert found == []
    assert any("page 1" in w and "RuntimeError" in w
               and "pdfminer choked on malformed content stream" in w
               for w in warnings)


def test_find_tables_exception_on_real_page_is_recorded_as_a_warning(
    table_pdf,
):
    """The path that used to swallow pdfplumber/geometry failures silently:
    monkeypatch a real page's find_tables to raise and confirm the failure
    surfaces as a warning naming the page and the exception, rather than
    looking identical to a page with zero tables."""
    with pdfplumber.open(table_pdf) as pdf:
        page = pdf.pages[0]

        def _boom(table_settings=None):
            raise ValueError("bad geometry: overlapping edges")

        page.find_tables = _boom
        found, warnings = tables_mod.extract_tables(page, 1)

    assert found == []
    assert any("page 1" in w and "ValueError" in w
               and "bad geometry: overlapping edges" in w
               for w in warnings)
