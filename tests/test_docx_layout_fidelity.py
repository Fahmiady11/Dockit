"""The docx-layout gate (spec 2026-09-18 §5.2): pages may not rise,
mean_dy and mean_dx may not rise by more than 0.5pt, extra_wraps may not
rise, matched may not fall by more than 0.02. Skipped without soffice.

mean_dx is in the gate since the fonts phase: width fitting (`w:w`/
`w:spacing` against an embedded fallback) moves words along x and
nothing else here would see it -- holdout13 went 9.99 -> 4.01 and
holdout28 172.85 -> 174.22 on dx alone, with dy, wraps and matched all
unchanged."""
import json
import tempfile
from pathlib import Path

import pytest

from tests.fidelity import docx_metrics, pipeline

BASELINES = Path(__file__).parent / "baselines"
needs_soffice = pytest.mark.skipif(
    docx_metrics.SOFFICE is None,
    reason="soffice is not installed or cannot convert in this environment",
)


def _baseline(document):
    path = BASELINES / f"{document}.docx.json"
    if not path.is_file():
        pytest.skip(f"no docx baseline for {document}; run bin/docx-baselines and commit after review")
    return json.loads(path.read_text())


def regressions(measured: dict, baseline: dict) -> dict:
    worse = {}
    if measured["pages"] > baseline["pages"]:
        worse["pages"] = (baseline["pages"], measured["pages"])
    if measured["mean_dy"] > baseline["mean_dy"] + 0.5:
        worse["mean_dy"] = (baseline["mean_dy"], measured["mean_dy"])
    if measured["mean_dx"] > baseline["mean_dx"] + 0.5:
        worse["mean_dx"] = (baseline["mean_dx"], measured["mean_dx"])
    if measured["extra_wraps"] > baseline["extra_wraps"]:
        worse["extra_wraps"] = (baseline["extra_wraps"], measured["extra_wraps"])
    if measured["matched"] < baseline["matched"] - 0.02:
        worse["matched"] = (baseline["matched"], measured["matched"])
    return worse


def test_regressions_are_one_sided():
    base = {"pages": 2, "mean_dx": 4.0, "mean_dy": 3.0, "extra_wraps": 1, "matched": 0.9}
    assert regressions({"pages": 2, "mean_dx": 3.0, "mean_dy": 2.0, "extra_wraps": 0, "matched": 0.95}, base) == {}
    assert regressions({"pages": 3, "mean_dx": 4.4, "mean_dy": 3.4, "extra_wraps": 1, "matched": 0.9}, base) == {"pages": (2, 3)}
    assert "mean_dy" in regressions({"pages": 2, "mean_dx": 4.0, "mean_dy": 3.6, "extra_wraps": 1, "matched": 0.9}, base)
    assert regressions({"pages": 2, "mean_dx": 4.6, "mean_dy": 3.0, "extra_wraps": 1, "matched": 0.9}, base) == {"mean_dx": (4.0, 4.6)}


@needs_soffice
@pytest.mark.parametrize("pdf", pipeline.corpus(), ids=pipeline.name)
def test_docx_layout_does_not_regress(pdf):
    with tempfile.TemporaryDirectory() as tmp:
        measured = docx_metrics.measure(pdf, tmp)
    worse = regressions(measured, _baseline(pipeline.name(pdf)))
    assert not worse, f"{pipeline.name(pdf)}: " + ", ".join(f"{k} {a} -> {b}" for k, (a, b) in sorted(worse.items()))


def test_docx_baselines_hold_numbers_only():
    for path in BASELINES.glob("*.docx.json"):
        data = json.loads(path.read_text())
        assert set(data) == {"pages", "mean_dx", "mean_dy", "extra_wraps", "matched"}, path.name
        assert all(isinstance(v, (int, float)) for v in data.values()), path.name
