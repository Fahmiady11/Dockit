import json
import tempfile
from pathlib import Path

import pytest

from tests.fidelity import pipeline

BASELINES = Path(__file__).parent / "baselines"


def _baseline(document):
    path = BASELINES / f"{document}.json"
    if not path.is_file():
        pytest.skip(f"no committed baseline for {document}; "
                    "write one (see HANDOFF for the inline writer script) "
                    "and commit it after review")
    return json.loads(path.read_text())


def _differences(measured, baseline):
    """`(worse, better)`: the metrics above and below their baseline.

    One place, so the gate and the improvement report cannot drift into
    disagreeing about which way is which.
    """
    worse = {name: (baseline[name], value)
             for name, value in measured.items() if value > baseline[name]}
    better = {name: (baseline[name], value)
              for name, value in measured.items() if value < baseline[name]}
    return worse, better


def _report(document, changes):
    """`document: metric was -> now, ...`, metrics in name order."""
    return f"{document}: " + ", ".join(
        f"{name} {was} -> {now}" for name, (was, now) in sorted(changes.items()))


@pytest.mark.parametrize("pdf", pipeline.corpus(), ids=pipeline.name)
def test_no_metric_is_worse_than_its_committed_baseline(pdf):
    """The gate. Every metric counts a defect, so lower is better: a value
    below its baseline is an improvement and passes, a value above it is a
    regression and fails. The numbers themselves live in the baseline
    files, which is the only place they stay true -- the corpus grows and
    any census written into a docstring is stale on arrival.

    One-sided on purpose. The corpus overflows plenty of cells today, and
    failing on any overflow at all would leave the suite red until the font
    and wrapping work lands -- which turns a gate into a to-do list. This
    keeps today's defects green while making tomorrow's extra one a build
    failure.

    Catches: an equality comparison, which would fail the moment a fix
    IMPROVES a number and so punish the work this exists to encourage; and
    a `>=`, which would call today's unchanged count a regression and leave
    the suite red on a build nobody touched."""
    with tempfile.TemporaryDirectory() as tmp:
        result = pipeline.run(pdf, tmp)
    baseline = _baseline(result["document"])
    worse, _ = _differences(result["metrics"], baseline)
    assert not worse, _report(result["document"], worse)


@pytest.mark.parametrize("pdf", pipeline.corpus(), ids=pipeline.name)
def test_an_improvement_is_reported_and_does_not_fail(pdf, capsys):
    """An improvement must pass AND be visible, or a baseline silently goes
    stale and stops gating anything. Refreshing the file stays a person's
    commit, so the printed line is the only thing that tells them to.

    Measured against a baseline loosened by one on every metric, which is
    an improvement on every metric by construction -- otherwise this test
    would say nothing until a real fix happened to land, and a report path
    nothing exercises is a report path that does not work.

    Catches: dropping the print, which leaves the run silent and the
    improvement invisible; naming the wrong document; reporting the pair
    backwards as `now -> was`; and omitting an improved metric from the
    line."""
    with tempfile.TemporaryDirectory() as tmp:
        result = pipeline.run(pdf, tmp)
    document = result["document"]
    loosened = {name: value + 1 for name, value in _baseline(document).items()}
    worse, better = _differences(result["metrics"], loosened)
    if better:
        print("IMPROVED " + _report(document, better))
    assert not worse
    expected = ", ".join(f"{name} {loosened[name]} -> {value}"
                         for name, value in sorted(result["metrics"].items()))
    assert capsys.readouterr().out == f"IMPROVED {document}: {expected}\n"


def test_every_corpus_document_has_a_baseline():
    """A document with no baseline is measured but not gated, which is the
    quiet way this stops working as documents are added.

    Catches: a corpus that grows without anyone noticing the gate did
    not."""
    missing = [pipeline.name(pdf) for pdf in pipeline.corpus()
               if not (BASELINES / f"{pipeline.name(pdf)}.json").is_file()]
    assert missing == []


def test_a_baseline_records_numbers_and_nothing_else():
    """`example_input/` holds real student transcripts and this repo has a
    GitHub remote. A baseline that embedded document text -- a name, an
    NIM, a grade -- would commit that content. Every value must be a
    number.

    Catches: adding a metric that stores a sample of the offending text,
    which is the natural thing to want when debugging an overflow."""
    for path in sorted(BASELINES.glob("*.json")):
        for name, value in json.loads(path.read_text()).items():
            assert isinstance(value, (int, float)), f"{path.name}: {name}"
