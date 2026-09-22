import shutil
import tempfile
import warnings
from pathlib import Path

import pytest

from tests.fidelity import docx_metrics, pipeline

needs_soffice = pytest.mark.skipif(docx_metrics.SOFFICE is None,
                                   reason="soffice is not installed or cannot "
                                          "convert in this environment")


def test_words_are_compared_by_page_and_text():
    src = {(0, "Nama"): [(10.0, 20.0)], (0, "NIM"): [(10.0, 40.0)], (1, "Hal"): [(500.0, 900.0)]}
    out = {(0, "Nama"): [(10.5, 22.0)], (0, "NIM"): [(10.0, 40.0), (10.0, 60.0)], (1, "Hal"): [(500.0, 930.0)]}
    metrics = docx_metrics.compare(src, out, pages_source=2, pages_out=2)
    # 'NIM' appears twice in the output: ambiguous, not matched.
    assert metrics["matched"] == pytest.approx(2 / 3, abs=0.01)
    assert metrics["mean_dx"] == pytest.approx(0.25, abs=0.01)
    assert metrics["mean_dy"] == pytest.approx(16.0, abs=0.01)
    assert metrics["p95_dy"] == pytest.approx(30.0, abs=0.5)


def test_an_extra_wrap_is_a_word_that_starts_a_new_line_in_the_render_only():
    # One page each: a list of pages, each a list of lines of (text, x0).
    src_pages = [[[("Hal", 0.0), ("1", 10.0), ("dari", 20.0), ("2", 40.0)]]]
    out_pages = [[[("Hal", 0.0), ("1", 10.0), ("dari", 20.0)], [("2", 0.0)]]]
    assert docx_metrics.extra_wraps(src_pages, out_pages) == 1
    assert docx_metrics.extra_wraps(src_pages, src_pages) == 0


def test_an_extra_wrap_counts_even_when_it_pushes_a_whole_extra_page():
    # Source is one page; the render's wrap pushed "2" onto a second page
    # the source never had. zip() alone would stop at the source's single
    # page and miss it -- this is the case zip_longest exists to catch.
    src_pages = [[[("Hal", 0.0), ("1", 10.0), ("dari", 20.0), ("2", 40.0)]]]
    out_pages = [[[("Hal", 0.0), ("1", 10.0), ("dari", 20.0)]], [[("2", 0.0)]]]
    assert docx_metrics.extra_wraps(src_pages, out_pages) == 1


def test_group_lines_orders_by_x0_not_by_rounded_top():
    # Two words on one visual line (0.02pt apart, well within the 2pt
    # tolerance) whose tops straddle a rounding boundary in the "wrong" x
    # order: the right-hand word's top rounds down, the left-hand word's
    # top rounds up. Sorting by (round(top), x0), as an earlier version
    # did, would put the right-hand word first. The leftmost word must
    # still be identified as the line's starter.
    words = [
        {"text": "Right", "x0": 50.0, "top": 100.49},
        {"text": "Left", "x0": 10.0, "top": 100.51},
    ]
    lines = docx_metrics.group_lines(words)
    assert lines == [[("Left", 10.0), ("Right", 50.0)]]


@needs_soffice
def test_measure_runs_end_to_end_on_the_first_corpus_document():
    pdf = pipeline.corpus()[0]
    with tempfile.TemporaryDirectory() as tmp:
        # The docx-layout converter's own receipt warnings (e.g. a
        # rejected stream table) are that converter's concern, asserted in
        # its own tests, and vary by corpus document -- not something this
        # metric should fail on. Silence them here rather than asserting
        # on a specific message.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            metrics = docx_metrics.measure(pdf, tmp)
    assert set(metrics) == {"pages_source", "pages", "matched", "mean_dx", "mean_dy",
                            "p95_dy", "extra_wraps"}
    assert metrics["pages_source"] >= 1 and 0.0 <= metrics["matched"] <= 1.0
