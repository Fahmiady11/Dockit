from pathlib import Path

from tests.fidelity import pipeline, report


def test_holdout_lists_pdfs_under_example_holdout(tmp_path):
    (tmp_path / "example_holdout").mkdir()
    (tmp_path / "example_holdout" / "holdout02.pdf").write_bytes(b"%PDF")
    (tmp_path / "example_holdout" / "holdout01.pdf").write_bytes(b"%PDF")
    (tmp_path / "example_holdout" / "MANIFEST.tsv").write_text("x")
    assert [p.name for p in pipeline.holdout(tmp_path)] == ["holdout01.pdf", "holdout02.pdf"]


def test_a_document_passes_on_pages_dy_wraps_and_a_nonempty_match():
    ok = {"pages_source": 2, "pages": 2, "mean_dy": 2.9, "extra_wraps": 0, "matched": 0.5}
    assert report.passes(ok)
    assert not report.passes({**ok, "pages": 3, "mean_dy": 1.0})
    assert not report.passes({**ok, "mean_dy": 3.0})
    assert not report.passes({**ok, "mean_dy": 1.0, "extra_wraps": 1})
    # holdout29: nothing unique to compare, mean_dy 0.0 over no words.
    assert not report.passes({**ok, "mean_dy": 0.0, "matched": 0.0})


def test_the_table_ends_with_a_pass_rate():
    rows = [{"document": "holdout01", "pages_source": 1, "pages": 1, "mean_dx": 1.0,
             "mean_dy": 1.0, "p95_dy": 2.0, "extra_wraps": 0, "matched": 0.99},
            {"document": "holdout02", "pages_source": 2, "pages": 3, "mean_dx": 5.0,
             "mean_dy": 9.0, "p95_dy": 30.0, "extra_wraps": 2, "matched": 0.8}]
    text = report.holdout_table(rows)
    assert "holdout01" in text and "holdout02" in text
    assert text.rstrip().endswith("pass rate: 1/2 (50%)")
