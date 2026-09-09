from pathlib import Path

from tests.fidelity import pipeline


def test_corpus_prefers_example_input_and_orders_simplest_first(tmp_path):
    """The user's stated order, simplest document to hardest, because the
    output is read top to bottom. Names outside the list still run, after
    the known ones, alphabetically -- adding a PDF must need no code
    change.

    Catches: plain alphabetical order, which puts `tes` before `tes3` and
    `tes4`; and dropping unknown names, which would silently ignore every
    document the user adds."""
    example = tmp_path / "example_input"
    example.mkdir()
    for name in ("tes.pdf", "tes3.pdf", "tes4.pdf", "zebra.pdf", "alpha.pdf"):
        (example / name).write_bytes(b"%PDF-1.4\n")
    assert [p.name for p in pipeline.corpus(tmp_path)] == [
        "tes4.pdf", "tes3.pdf", "tes.pdf", "alpha.pdf", "zebra.pdf"]


def test_corpus_falls_back_to_file_input_when_example_input_is_absent(tmp_path):
    """`example_input/` does not exist yet; the corpus lives in
    `file_input/` until it does.

    Catches: requiring `example_input/` and returning nothing today."""
    legacy = tmp_path / "file_input"
    legacy.mkdir()
    (legacy / "tes4.pdf").write_bytes(b"%PDF-1.4\n")
    assert [p.name for p in pipeline.corpus(tmp_path)] == ["tes4.pdf"]


def test_corpus_ignores_non_pdf_files(tmp_path):
    """`file_input/` holds a .jpg today. Feeding it to ingest would fail
    the whole run on a file that was never part of the corpus.

    Catches: globbing `*` instead of `*.pdf`."""
    legacy = tmp_path / "file_input"
    legacy.mkdir()
    (legacy / "tes4.pdf").write_bytes(b"%PDF-1.4\n")
    (legacy / "tes2.jpg").write_bytes(b"\xff\xd8\xff")
    assert [p.name for p in pipeline.corpus(tmp_path)] == ["tes4.pdf"]


def test_run_reports_metrics_for_a_real_document(tmp_path, table_pdf):
    """End to end on a real fixture: ingest, build the absolute IR, and
    return the metric dict. The fixture's table fits its page, so every
    geometric metric is zero -- what is asserted is the SHAPE, since the
    numeric baselines live in committed files rather than in this test.

    Catches: returning the IR instead of the metrics, and omitting the
    document key the baseline is looked up by."""
    result = pipeline.run(table_pdf, tmp_path)
    assert result["document"] == table_pdf.stem
    assert set(result["metrics"]) == {
        "overflow_cells", "overflow_pt", "row_overruns", "tables_past_page",
        "unencodable_chars"}
    assert result["metrics"]["row_overruns"] == 0
    assert result["metrics"]["tables_past_page"] == 0
