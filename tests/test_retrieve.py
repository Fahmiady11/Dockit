import csv
import io
import json
import subprocess
import sys

import pytest

from dockit import retrieve
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import fixtures


@pytest.fixture
def pack(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    return DocPack.open(tmp_path / "dp")


def test_outline_returns_headings_only(pack):
    assert [e["text"] for e in retrieve.outline(pack)] == [
        fixtures.GROUND_TRUTH["text"]["heading"],
        fixtures.GROUND_TRUTH["text"]["page2_heading"]]


def test_grep_reports_pages_and_snippets(pack):
    result = retrieve.grep(pack, "Appendix")
    assert [hit["page"] for hit in result["hits"]] == [2]
    assert "Appendix A" in result["hits"][0]["snippet"]


def test_grep_respects_the_token_budget(pack):
    result = retrieve.grep(pack, "e", max_tokens=20)
    assert result["est_tokens"] <= 20
    assert result["truncated"] is True


def test_grep_function_default_is_case_insensitive(pack):
    """Direct call to retrieve.grep() defaults to case-insensitive search."""
    # "appendix" (lowercase) only appears capitalized as "Appendix A" in the document
    result = retrieve.grep(pack, "appendix")
    assert len(result["hits"]) == 1
    assert result["hits"][0]["page"] == 2


def test_cli_grep_without_flag_defaults_to_case_insensitive(pack):
    """CLI grep without --ignore-case or --no-ignore-case defaults to case-insensitive.

    This was the defect: the CLI used action="store_true" which defaults to False,
    contrary to the function's default of True.
    """
    done = subprocess.run(
        [sys.executable, "-m", "dockit",
         "grep", str(pack.root), "appendix"],
        capture_output=True, text=True)
    assert done.returncode == 0
    payload = json.loads(done.stdout)
    assert payload["ok"] is True
    # Should find 1 hit (case-insensitive match for "Appendix A")
    assert payload["stats"]["hits"] == 1
    assert "Appendix" in payload["content"][0]["snippet"]


def test_cli_grep_with_no_ignore_case_flag_is_case_sensitive(pack):
    """CLI grep with --no-ignore-case enforces case-sensitive search."""
    done = subprocess.run(
        [sys.executable, "-m", "dockit",
         "grep", str(pack.root), "appendix", "--no-ignore-case"],
        capture_output=True, text=True)
    assert done.returncode == 0
    payload = json.loads(done.stdout)
    assert payload["ok"] is True
    # Should find 0 hits (case-sensitive: "appendix" != "Appendix A")
    assert payload["stats"]["hits"] == 0


def test_cli_grep_with_ignore_case_flag_is_case_insensitive(pack):
    """CLI grep with explicit --ignore-case flag works (redundant with default)."""
    done = subprocess.run(
        [sys.executable, "-m", "dockit",
         "grep", str(pack.root), "appendix", "--ignore-case"],
        capture_output=True, text=True)
    assert done.returncode == 0
    payload = json.loads(done.stdout)
    assert payload["ok"] is True
    # Should find 1 hit (case-insensitive match for "Appendix A")
    assert payload["stats"]["hits"] == 1
    assert "Appendix" in payload["content"][0]["snippet"]


def test_slice_returns_only_the_requested_pages(pack):
    result = retrieve.slice_pages(pack, [2])
    assert fixtures.GROUND_TRUTH["text"]["page2_heading"] in result["content"]
    assert fixtures.GROUND_TRUTH["text"]["heading"] not in result["content"]


def test_slice_truncates_at_the_budget(pack):
    result = retrieve.slice_pages(pack, [1, 2], max_tokens=10)
    assert result["est_tokens"] <= 10
    assert result["truncated"] is True


def test_table_renders_markdown(table_pdf, tmp_path):
    ingest(table_pdf, tmp_path / "dp")
    markdown = retrieve.table(DocPack.open(tmp_path / "dp"), "p0001_t01")
    assert markdown.splitlines()[0].startswith("| Region |")
    assert "| --- |" in markdown.splitlines()[1]


def test_table_header_comes_from_the_manifest_not_the_csvs_first_row(
    continued_table_pdf, tmp_path
):
    """A continuation table's CSV is all data. Taking rows[0] as the header
    promoted a real course row into the column-name row, contradicting the
    `header` the manifest records for that very table."""
    ingest(continued_table_pdf, tmp_path / "dp")
    dp = DocPack.open(tmp_path / "dp")
    truth = fixtures.GROUND_TRUTH["continued_table"]

    entry = dp.table_entry("p0002_t01")
    assert entry["continues"] == "p0001_t01"
    assert entry["header"] == truth["header"]

    markdown = retrieve.table(dp, "p0002_t01").splitlines()
    assert markdown[0] == "| " + " | ".join(truth["header"]) + " |"
    # The would-be-header data row is a body row, and is still present.
    assert "| " + " | ".join(truth["page2_rows"][0]) + " |" in markdown[2:]

    rows = list(csv.reader(io.StringIO(retrieve.table(dp, "p0002_t01",
                                                      fmt="csv"))))
    assert rows[0] == truth["header"]
    assert rows[1] == truth["page2_rows"][0]
    assert rows[1:] == truth["page2_rows"]


def test_csv_format_quotes_commas_and_quotes_so_it_round_trips(tmp_path):
    """The docpack writes its CSV through csv.writer; retrieval must too.
    A bare ",".join silently changes a row's column count."""
    header = ["label", "amount", "note"]
    body = [["Rent, monthly", "1,000.00", 'he said "yes"'],
            ["Plain", "5", "no punctuation"]]
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [])
    pack.write_table("p0001_t01", [header] + body)
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None}],
        tables=[{"id": "p0001_t01", "page": 1, "row_count": 3, "cols": 3,
                 "header": header, "strategy": "lattice", "confidence": 0.9,
                 "continues": None, "suspect": None}]))

    rendered = retrieve.table(DocPack.open(tmp_path / "dp"), "p0001_t01",
                              fmt="csv")
    parsed = list(csv.reader(io.StringIO(rendered)))
    assert parsed == [header] + body
    assert all(len(row) == 3 for row in parsed)
    assert '"Rent, monthly"' in rendered


def test_missing_table_raises_not_found(pack):
    with pytest.raises(DockitError) as caught:
        retrieve.table(pack, "p0009_t99")
    assert caught.value.code == "NOT_FOUND"


def test_cli_table_receipt_surfaces_continues(continued_table_pdf, tmp_path):
    """`continues` is a warning the manifest carries for a reason; an agent
    that fetches the table through the CLI must see it in the receipt."""
    ingest(continued_table_pdf, tmp_path / "dp")
    done = subprocess.run(
        [sys.executable, "-m", "dockit", "table", str(tmp_path / "dp"),
         "p0002_t01"], capture_output=True, text=True)
    assert done.returncode == 0
    payload = json.loads(done.stdout)
    assert payload["stats"]["continues"] == "p0001_t01"
    assert payload["stats"]["suspect"] is None
    assert any("continues p0001_t01" in w for w in payload["warnings"])


def test_cli_table_receipt_surfaces_suspect(tmp_path):
    header = ["No", "Item", "No", "Item"]
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [])
    pack.write_table("p0001_t01", [header, ["1", "a", "2", "b"]])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None}],
        tables=[{"id": "p0001_t01", "page": 1, "row_count": 2, "cols": 4,
                 "header": header, "strategy": "lattice", "confidence": 0.9,
                 "continues": None, "suspect": "duplicate_header"}]))

    done = subprocess.run(
        [sys.executable, "-m", "dockit", "table", str(tmp_path / "dp"),
         "p0001_t01"], capture_output=True, text=True)
    assert done.returncode == 0
    payload = json.loads(done.stdout)
    assert payload["stats"]["suspect"] == "duplicate_header"
    assert any("duplicate_header" in w for w in payload["warnings"])


def test_cli_retrieval_still_emits_one_json_line(pack):
    done = subprocess.run(
        [sys.executable, "-m", "dockit", "--max-tokens", "40",
         "slice", str(pack.root), "--pages", "1"],
        capture_output=True, text=True)
    assert done.returncode == 0
    assert done.stdout.count("\n") == 1
    payload = json.loads(done.stdout)
    assert payload["ok"] is True and "content" in payload
