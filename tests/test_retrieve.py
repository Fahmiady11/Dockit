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
