"""F2 fidelity gate: emitted recipe -> SIAKAD engine -> similarity.

The sources are real documents and stay outside this repo: example1.pdf
(SIAKAD checkout, untracked) and a KHS job input (custom-report-ai
storage). Their docpacks are built here, in tmp_path, never committed.
Every test skips when its source, php, or the SIAKAD harness is absent.

Warnings can quote source text, so assertion messages below report only
counts, never the warnings themselves.
"""

import json
import os
from pathlib import Path

import pytest

from dockit.codegen import spec
from dockit.docpack import DocPack
from dockit.ingest import ingest
from dockit.ops.compare import compare
from tests.spec_helpers import PDFSPEC_ROOT, render, validate

# spec §9's gate; the prototype measured 0.955 / 0.951 (example1) and 0.984 (KHS)
GATE = 0.93
EXAMPLE1 = PDFSPEC_ROOT / "siakad/pages/tenant/stikeswiramedika/example1.pdf"
KHS = (Path(os.environ.get("CUSTOM_REPORT_ROOT", "/var/www/custom-report-ai"))
       / "storage/jobs/8b6f9601-470c-465e-bf66-93c97a4d0259/input.pdf")
# warnings that mean content was lost or misplaced, not merely approximated
LOSSY = ("dropped", "overlap", "not read")


def _roundtrip(source: Path, tmp_path):
    if not source.is_file():
        pytest.skip(f"{source} not available")
    ingest(source, tmp_path / "dp")
    result = spec.build(DocPack.open(tmp_path / "dp"))
    recipe, data = tmp_path / "resep.json", tmp_path / "data.json"
    recipe.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    data.write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    checked = validate(recipe)
    assert checked.returncode == 0, "spec-validate rejected the emitted recipe"
    assert render(recipe, data, tmp_path / "out.pdf") == 0
    report = compare(source, tmp_path / "out.pdf", tmp_path / "cmp", mode="visual",
                     threshold=1.01)
    return result, {d["page"]: d.get("similarity", 0.0) for d in report["details"]}


def _lossy(warnings):
    return sum(any(marker in w for marker in LOSSY) for w in warnings)


def test_example1_recipe_renders_at_the_gate(tmp_path):
    result, similarity = _roundtrip(EXAMPLE1, tmp_path)
    assert sorted(similarity) == [1, 2]
    assert all(value >= GATE for value in similarity.values()), similarity
    assert result.stats["elements"] == {
        "biodata": 2, "judul_ta": 1, "rekap": 1, "tabel_keterangan": 2,
        "tabel_mk": 1, "teks": 4, "teks_ganda": 1, "ttd": 2}
    assert result.recipe["penutup"]["bagian_atas"] == 2
    assert len(result.recipe["tabel_mk"]["blok"]) == 2
    assert _lossy(result.warnings) == 0, f"{_lossy(result.warnings)} lossy warning(s)"


def test_khs_recipe_renders_at_the_gate(tmp_path):
    result, similarity = _roundtrip(KHS, tmp_path)
    assert list(similarity) == [1]
    assert similarity[1] >= GATE, similarity
    assert result.recipe["tabel_mk"]["header"][0] == ["NO"]
    assert any("rows are ruled" in w for w in result.warnings)
    # F5g: its image is a gambar slot (an asset key) or reported as of no known role
    assert result.stats.get("gambar") or any("peran tidak dikenali" in w for w in result.warnings)
