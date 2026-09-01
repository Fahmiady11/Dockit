"""`compare`'s receipt must carry no `content` (that field is reserved for
the four retrieval commands), and its changed-page list must be self-bounded
in `stats` rather than relying on receipt._shrink's content/warnings-only
auto-truncation.
"""

import json

import dockit.ops.compare as compare_module
from dockit import cli
from dockit.ops.compare import MAX_CHANGED_SAMPLE
from tests.test_ops_compare import edited_pdf  # noqa: F401  (shared fixture)


def _compare_args(a, b, out):
    return cli.build_parser().parse_args(["compare", str(a), str(b), "-o", str(out)])


def test_receipt_has_no_content_field(monkeypatch, capsys, tmp_path):
    fake_report = {"a": "a.pdf", "b": "b.pdf", "mode": "text+visual",
                   "pages": 2, "changed": [2], "details": [{"page": 2}]}
    monkeypatch.setattr(compare_module, "compare", lambda *a, **k: fake_report)
    args = _compare_args("a.pdf", "b.pdf", tmp_path / "diff")

    cli._cmd_compare(args)
    payload = json.loads(capsys.readouterr().out)

    assert "content" not in payload


def test_many_changed_pages_are_capped_with_true_count_and_truncated_flag(
        monkeypatch, capsys, tmp_path):
    total_changed = 1800
    total_pages = 2000
    fake_report = {"a": "a.pdf", "b": "b.pdf", "mode": "text+visual",
                   "pages": total_pages, "changed": list(range(1, total_changed + 1)),
                   "details": [{"page": n} for n in range(1, total_changed + 1)]}
    monkeypatch.setattr(compare_module, "compare", lambda *a, **k: fake_report)
    args = _compare_args("a.pdf", "b.pdf", tmp_path / "diff")

    cli._cmd_compare(args)
    raw = capsys.readouterr().out
    assert len(raw.encode()) <= 4096
    payload = json.loads(raw)

    stats = payload["stats"]
    assert stats["changed_count"] == total_changed
    assert len(stats["changed"]) == MAX_CHANGED_SAMPLE
    assert stats["changed"] == list(range(1, MAX_CHANGED_SAMPLE + 1))
    assert stats["changed_truncated"] is True
    assert "content" not in payload


def test_few_changed_pages_are_reported_in_full_and_not_marked_truncated(
        monkeypatch, capsys, tmp_path):
    fake_report = {"a": "a.pdf", "b": "b.pdf", "mode": "text+visual",
                   "pages": 5, "changed": [2, 4], "details": [{"page": 2}, {"page": 4}]}
    monkeypatch.setattr(compare_module, "compare", lambda *a, **k: fake_report)
    args = _compare_args("a.pdf", "b.pdf", tmp_path / "diff")

    cli._cmd_compare(args)
    payload = json.loads(capsys.readouterr().out)

    stats = payload["stats"]
    assert stats["changed"] == [2, 4]
    assert stats["changed_count"] == 2
    assert stats["changed_truncated"] is False
    assert "content" not in payload


def test_unchanged_pages_cost_nothing_and_receipt_stays_under_cap(
        text_pdf, edited_pdf, tmp_path, capsys):
    """Regression: a single changed page out of many must still produce
    exactly one `details` entry in report.json and a receipt well under the
    4096-byte cap -- the pre-fix behavior this fix must not disturb.
    """
    out_dir = tmp_path / "diff"
    args = _compare_args(text_pdf, edited_pdf, out_dir)

    cli._cmd_compare(args)
    raw = capsys.readouterr().out
    assert len(raw.encode()) <= 4096
    payload = json.loads(raw)

    report = json.loads((out_dir / "report.json").read_text())
    assert report["details"] == [d for d in report["details"] if d["page"] == 2]
    assert len(report["details"]) == 1

    assert payload["stats"]["changed"] == [2]
    assert payload["stats"]["changed_count"] == 1
    assert payload["stats"]["changed_truncated"] is False
    assert "content" not in payload
