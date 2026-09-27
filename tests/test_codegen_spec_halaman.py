"""F4b amendment 2026-09-27, spec §14.5 B: pages and flow. This task adds
B3 (two tables on one page as one table); the page tasks add the rest."""

import json

from pypdf import PdfReader

from dockit.codegen import spec
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures
from tests.spec_helpers import render, validate


def _build(tmp_path, maker, jenis="transkrip", **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis=jenis)


def _render(tmp_path, result):
    recipe, data = tmp_path / "resep.json", tmp_path / "data.json"
    recipe.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    data.write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    checked = validate(recipe)
    assert checked.stdout == "VALID\n", checked.stdout
    assert render(recipe, data, tmp_path / "out.pdf") == 0
    return PdfReader(str(tmp_path / "out.pdf"))



def test_b3_two_tables_side_by_side_are_one_table_on_one_page(tmp_path):
    result = _build(tmp_path, spec_fixtures.make_mk2_side_by_side_pdf)
    assert len(result.recipe["tabel_mk"]["blok"]) == 2
    assert any("dibaca sebagai blok kanan (B3)" in w for w in result.warnings)
    assert len(_render(tmp_path, result).pages) == 1
