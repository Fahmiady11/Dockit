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
                    "run the baseline writer and review the result")
    return json.loads(path.read_text())


@pytest.mark.parametrize("pdf", pipeline.corpus(), ids=lambda p: p.stem)
def test_no_metric_is_worse_than_its_committed_baseline(pdf):
    """The gate. Every metric counts a defect, so lower is better: a value
    below the baseline is an improvement and passes, a value above it is a
    regression and fails.

    One-sided on purpose. The corpus carries 46 overflowing cells today,
    and failing on any overflow at all would leave the suite red until the
    font and wrapping work lands -- which turns a gate into a to-do list.
    This keeps today's 46 green while making the 47th a build failure.

    Catches: an equality comparison, which would fail the moment a fix
    IMPROVES a number and so punish the work this exists to encourage; and
    a `>=`, which would call today's unchanged 46 a regression and leave
    the suite red on a build nobody touched."""
    with tempfile.TemporaryDirectory() as tmp:
        result = pipeline.run(pdf, tmp)
    baseline = _baseline(result["document"])
    worse = {name: (baseline[name], value)
             for name, value in result["metrics"].items()
             if value > baseline[name]}
    assert not worse, (
        f"{result['document']}: " + ", ".join(
            f"{name} {was} -> {now}" for name, (was, now) in sorted(worse.items())))


@pytest.mark.parametrize("pdf", pipeline.corpus(), ids=lambda p: p.stem)
def test_an_improved_metric_is_reported_rather_than_failing(pdf, capsys):
    """An improvement must be visible, or a baseline silently goes stale
    and stops gating anything. The test prints what improved; refreshing
    the file stays a person's commit.

    Catches: a strict `<`, which would fail an unchanged build where every
    metric equals its baseline -- the ordinary case -- and so make an
    improvement indistinguishable from the status quo."""
    with tempfile.TemporaryDirectory() as tmp:
        result = pipeline.run(pdf, tmp)
    baseline = _baseline(result["document"])
    better = {name: (baseline[name], value)
              for name, value in result["metrics"].items()
              if value < baseline[name]}
    if better:
        print(f"IMPROVED {result['document']}: " + ", ".join(
            f"{name} {was} -> {now}" for name, (was, now) in sorted(better.items())))
    assert all(value <= baseline[name]
               for name, value in result["metrics"].items())


def test_every_corpus_document_has_a_baseline():
    """A document with no baseline is measured but not gated, which is the
    quiet way this stops working as documents are added.

    Catches: a corpus that grows without anyone noticing the gate did
    not."""
    missing = [pdf.stem for pdf in pipeline.corpus()
               if not (BASELINES / f"{pdf.stem}.json").is_file()]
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
