from pathlib import Path

import pytest

from dockit import fields
from dockit.docpack import DocPack
from dockit.fields import scaffold
from dockit.fields.schema import load, validate
from dockit.ingest import ingest
from tests import fixtures

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


@pytest.mark.parametrize("name", ["invoice", "receipt", "id-card", "generic"])
def test_every_bundled_schema_is_valid(name):
    validate(load(SCHEMA_DIR / f"{name}.json"))


def test_invoice_schema_resolves_the_invoice_fixture(invoice_pdf, tmp_path):
    ingest(invoice_pdf, tmp_path / "dp")
    result = fields.resolve(DocPack.open(tmp_path / "dp"),
                            load(SCHEMA_DIR / "invoice.json"))
    truth = fixtures.GROUND_TRUTH["invoice"]
    assert result["resolved"]["invoice_no"]["value"] == truth["invoice_no"]
    assert result["resolved"]["invoice_date"]["value"] == truth["invoice_date"]
    assert result["resolved"]["total"]["value"]["amount"] == 1250.0
    assert result["resolved"]["vendor"]["value"] == truth["vendor"]
    assert ["Consulting", "5", "1000.00"] in result["resolved"]["line_items"]["value"]


def test_invoice_schema_needs_no_model_help(invoice_pdf, tmp_path):
    ingest(invoice_pdf, tmp_path / "dp")
    result = fields.resolve(DocPack.open(tmp_path / "dp"),
                            load(SCHEMA_DIR / "invoice.json"))
    assert result["unresolved"] == []
    assert result["stats"]["est_tokens_to_finish"] == 0


def test_scaffold_proposes_fields_from_a_sample(invoice_pdf, tmp_path):
    ingest(invoice_pdf, tmp_path / "dp")
    draft = scaffold.from_docpack(DocPack.open(tmp_path / "dp"))
    validate(draft)
    assert any("invoice" in name for name in draft["fields"])
