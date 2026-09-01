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


def test_missing_table_raises_not_found(pack):
    with pytest.raises(DockitError) as caught:
        retrieve.table(pack, "p0009_t99")
    assert caught.value.code == "NOT_FOUND"


def test_cli_retrieval_still_emits_one_json_line(pack):
    done = subprocess.run(
        [sys.executable, "-m", "dockit", "--max-tokens", "40",
         "slice", str(pack.root), "--pages", "1"],
        capture_output=True, text=True)
    assert done.returncode == 0
    assert done.stdout.count("\n") == 1
    payload = json.loads(done.stdout)
    assert payload["ok"] is True and "content" in payload
