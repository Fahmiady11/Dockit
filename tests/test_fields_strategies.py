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


def test_table_with_header_spans_a_continuation_table(continued_table_pdf,
                                                      tmp_path):
    """A table split across two pages must come back whole.

    Ingest copies the real header onto the continuation's manifest entry,
    so a header search matches page 1's table *and* page 2's. Returning at
    the first match handed back only page 1's rows while the receipt still
    said "unresolved: []" -- confident, complete-looking, half missing.
    """
    ingest(continued_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    truth = fixtures.GROUND_TRUTH["continued_table"]

    ctx = strategies.Context(pack)
    rows, _, page = strategies.apply({"table_with_header": ["No", "Nilai"]}, ctx)

    # 1 header + every data row from BOTH pages, not just page 1's.
    expected = ([truth["header"]] + truth["page1_rows"] + truth["page2_rows"])
    assert rows == expected
    assert len(rows) == 1 + len(truth["page1_rows"]) + len(truth["page2_rows"])
    # The specific row that the stop-at-first-match bug silently dropped.
    assert truth["page2_rows"][0] in rows
    assert truth["page2_rows"][-1] in rows
    assert page == 1


def test_table_with_header_resolves_through_the_field_pipeline(
    continued_table_pdf, tmp_path
):
    """End to end: a schema field over a continued table resolves, reports
    no unresolved fields, and carries every row."""
    ingest(continued_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    truth = fixtures.GROUND_TRUTH["continued_table"]

    spec = {"name": "t", "fields": {"courses": {
        "type": "table",
        "strategies": [{"table_with_header": ["No", "Kode", "Nama", "Nilai"]}]}}}
    result = fields.resolve(pack, spec)

    assert result["unresolved"] == []
    value = result["resolved"]["courses"]["value"]
    assert len(value) == 1 + len(truth["page1_rows"]) + len(truth["page2_rows"])
    assert truth["page2_rows"][0] in value


def test_table_with_header_follows_a_chain_of_three_tables(tmp_path):
    """Continuations chain transitively: t02 continues t01 and t03
    continues t02, so all three belong to one logical table."""
    header = ["No", "Item"]
    pack = DocPack.create(tmp_path / "dp")
    pages, tables = [], []
    for n, rows in enumerate(([header, ["1", "a"]], [["2", "b"]], [["3", "c"]]),
                             start=1):
        table_id = f"p{n:04d}_t01"
        pack.write_page(n, "", [])
        pack.write_table(table_id, rows)
        tables.append({"id": table_id, "page": n, "row_count": len(rows),
                       "cols": 2, "header": header, "strategy": "lattice",
                       "confidence": 0.9,
                       "continues": f"p{n - 1:04d}_t01" if n > 1 else None,
                       "suspect": None})
        pages.append({"n": n, "chars": 0, "est_tokens": 0, "tables": 1,
                      "images": 0, "heading": None, "ocr_conf": None})
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=pages, tables=tables))

    ctx = strategies.Context(DocPack.open(tmp_path / "dp"))
    rows, _, page = strategies.apply({"table_with_header": ["No", "Item"]}, ctx)
    assert rows == [header, ["1", "a"], ["2", "b"], ["3", "c"]]
    assert page == 1


def test_table_with_header_stops_at_an_unrelated_following_table(
    unrelated_same_cols_table_pdf, tmp_path
):
    """A later table that does not `continues` the match is a different
    table and must not be absorbed, even with the same column count."""
    ingest(unrelated_same_cols_table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    truth = fixtures.GROUND_TRUTH["unrelated_same_cols_table"]

    ctx = strategies.Context(pack)
    rows, _, page = strategies.apply({"table_with_header": ["No", "Kode"]}, ctx)
    assert rows == [truth["page1_header"]] + truth["page1_rows"]
    assert truth["page2_rows"][0] not in rows
    assert page == 1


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
