import pytest

from dockit import fields
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.fields import coerce, schema, strategies
from dockit.ingest import ingest
from tests import fixtures


@pytest.fixture
def invoice_pack(invoice_pdf, tmp_path):
    ingest(invoice_pdf, tmp_path / "dp")
    return DocPack.open(tmp_path / "dp")


def test_regex_strategy_pulls_the_invoice_number(invoice_pack):
    ctx = strategies.Context(invoice_pack)
    spec = {"regex": r"Invoice No:\s*([A-Z0-9\-]+)"}
    value, confidence = strategies.apply(spec, ctx)[:2]
    assert value == fixtures.GROUND_TRUTH["invoice"]["invoice_no"]
    assert confidence > 0.9


def test_anchor_strategy_reads_the_rest_of_its_own_block(invoice_pack):
    ctx = strategies.Context(invoice_pack)
    value, _ = strategies.apply({"anchor": "Vendor", "dir": "right"}, ctx)[:2]
    assert value == fixtures.GROUND_TRUTH["invoice"]["vendor"]


def test_table_with_header_returns_every_row(invoice_pack):
    ctx = strategies.Context(invoice_pack)
    value, _ = strategies.apply(
        {"table_with_header": ["Description", "Qty"]}, ctx)[:2]
    assert value[0] == ["Description", "Qty", "Amount"]
    assert ["Consulting", "5", "1000.00"] in value


def test_table_cell_finds_a_labelled_row(invoice_pack):
    ctx = strategies.Context(invoice_pack)
    value, _ = strategies.apply(
        {"table_cell": {"row_contains": "Support", "col": -1}}, ctx)[:2]
    assert value == "250.00"


def test_unknown_strategy_kind_is_rejected():
    with pytest.raises(DockitError) as caught:
        strategies.apply({"telepathy": "yes"}, None)
    assert caught.value.code == "BAD_INPUT"


def test_money_coercion_handles_both_separator_conventions():
    assert coerce.to_type("1,250.00", "money")["amount"] == 1250.0
    assert coerce.to_type("1.250,00", "money")["amount"] == 1250.0
    assert coerce.to_type("Rp 1.250.000", "money")["amount"] == 1250000.0
    assert coerce.to_type("$99", "money")["currency"] == "$"


def test_date_coercion_normalises_to_iso():
    assert coerce.to_type("2026-04-12", "date") == "2026-04-12"
    assert coerce.to_type("12/04/2026", "date") == "2026-04-12"
    assert coerce.to_type("12 April 2026", "date") == "2026-04-12"


def test_schema_validation_rejects_an_unknown_type(tmp_path):
    bad = {"name": "x", "fields": {"a": {"type": "wizard", "strategies": []}}}
    with pytest.raises(DockitError) as caught:
        schema.validate(bad)
    assert caught.value.code == "BAD_INPUT"


def test_resolve_reports_resolved_and_unresolved(invoice_pack):
    spec = {"name": "t", "fields": {
        "invoice_no": {"type": "string",
                       "strategies": [{"regex": r"Invoice No:\s*([A-Z0-9\-]+)"}]},
        "nonexistent": {"type": "string",
                        "strategies": [{"regex": r"Wombat:\s*(\w+)"}]}}}
    result = fields.resolve(invoice_pack, spec)
    assert result["resolved"]["invoice_no"]["value"] == \
        fixtures.GROUND_TRUTH["invoice"]["invoice_no"]
    assert result["resolved"]["invoice_no"]["source"]["page"] == 1
    assert result["unresolved"] == ["nonexistent"]
    assert result["stats"]["resolved"] == 1
