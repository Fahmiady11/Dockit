"""Argparse-level failures must still emit exactly one JSON receipt.

Driven through a real subprocess so we exercise actual stdout/stderr and
exit codes, not a mocked call.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

from dockit.docpack import DocPack
from dockit.fields.schema import load, validate
from dockit.ingest import ingest

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


def _run(*args):
    result = subprocess.run(
        [sys.executable, "-m", "dockit", *args],
        capture_output=True, text=True,
    )
    # Strip ANSI escape sequences from stdout for deterministic testing,
    # independent of FORCE_COLOR/NO_COLOR environment settings.
    result.stdout = re.sub(r'\033\[[0-9;]*m', '', result.stdout)
    return result


def test_unknown_subcommand_emits_bad_input_receipt():
    result = _run("nonexistent")
    assert result.returncode == 2
    assert result.stdout.count("\n") == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "BAD_INPUT"


def test_no_arguments_emits_bad_input_receipt():
    result = _run()
    assert result.returncode == 2
    assert result.stdout.count("\n") == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "BAD_INPUT"


def test_invalid_argument_value_emits_bad_input_receipt():
    result = _run("--max-tokens", "notanumber", "doctor")
    assert result.returncode == 2
    assert result.stdout.count("\n") == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "BAD_INPUT"


def test_help_exits_zero_without_a_receipt():
    result = _run("--help")
    assert result.returncode == 0
    assert result.stdout.startswith("usage:")
    try:
        json.loads(result.stdout)
    except json.JSONDecodeError:
        pass
    else:
        raise AssertionError("--help emitted a JSON receipt; it should not")


def test_fields_learn_rejects_malformed_json_strategy(tmp_path):
    schema_path = tmp_path / "schema.json"
    schema_path.write_text((SCHEMA_DIR / "generic.json").read_text())
    result = _run("fields-learn", "--schema", str(schema_path),
                  "--field", "title", "--strategy", "not-json",
                  "--sample", "foo.pdf")
    assert result.returncode == 1
    assert result.stdout.count("\n") == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "BAD_INPUT"
    assert result.stderr == ""


def test_fields_learn_rejects_non_object_json_strategy(tmp_path):
    schema_path = tmp_path / "schema.json"
    schema_path.write_text((SCHEMA_DIR / "generic.json").read_text())
    for strategy_json in ("5", '"just a string"'):
        result = _run("fields-learn", "--schema", str(schema_path),
                      "--field", "title", "--strategy", strategy_json,
                      "--sample", "foo.pdf")
        assert result.returncode == 1
        assert result.stdout.count("\n") == 1
        payload = json.loads(result.stdout)
        assert payload["ok"] is False
        assert payload["error"]["code"] == "BAD_INPUT"
        assert result.stderr == ""


def test_fields_learn_records_a_valid_strategy(tmp_path):
    schema_path = tmp_path / "schema.json"
    schema_path.write_text((SCHEMA_DIR / "generic.json").read_text())
    result = _run("fields-learn", "--schema", str(schema_path),
                  "--field", "title", "--strategy",
                  '{"anchor": "Tax ID", "dir": "right"}',
                  "--sample", "foo.pdf")
    assert result.returncode == 0
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    updated = json.loads(schema_path.read_text())
    strategies = updated["fields"]["title"]["strategies"]
    assert strategies[-1]["anchor"] == "Tax ID"
    assert strategies[-1]["_learned_from"] == "foo.pdf"


def test_schema_new_writes_a_valid_schema(invoice_pdf, tmp_path):
    docpack_dir = tmp_path / "dp"
    ingest(invoice_pdf, docpack_dir)
    out_path = tmp_path / "draft.json"
    result = _run("schema-new", str(docpack_dir), "-o", str(out_path))
    assert result.returncode == 0
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    validate(load(out_path))
    DocPack.open(docpack_dir)  # sanity: the docpack we scaffolded from is intact


def test_convert_json_target_emits_a_receipt(text_pdf, tmp_path):
    docpack_dir = tmp_path / "dp"
    ingest(text_pdf, docpack_dir)
    out_path = tmp_path / "o.json"
    result = _run("convert", str(docpack_dir), "--to", "json", "-o", str(out_path))
    assert result.returncode == 0
    assert result.stdout.count("\n") == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is True


def test_convert_docx_receipt_discloses_a_side_by_side_merge(
    side_by_side_tables_pdf, tmp_path
):
    """Item 7: the JSON receipt is the agent-facing API (design spec 4.2),
    and merging a side-by-side group into one wider Word table is a
    structural change the agent has to be told about. It used to go to
    stderr via `warnings.warn` only, so the receipt read
    `{"ok":true,...}` with no `warnings` key at all."""
    docpack_dir = tmp_path / "dp"
    ingest(side_by_side_tables_pdf, docpack_dir)
    result = _run("convert", str(docpack_dir), "--to", "docx",
                  "-o", str(tmp_path / "o.docx"))
    assert result.returncode == 0
    assert result.stdout.count("\n") == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert any("side-by-side" in w and "merged" in w
               for w in payload["warnings"]), payload


def test_convert_docx_receipt_keeps_warnings_when_python_warnings_are_off(
    tmp_path, monkeypatch
):
    """The same disclosure, on the harder path: the malformed-manifest
    warnings describe states that only hand-editing a docpack can create,
    so they have no ingest-time counterpart -- the convert receipt is their
    ONLY channel. `PYTHONWARNINGS=ignore` used to silence them completely
    while the receipt still claimed `"ok":true`, which is precisely the
    warning whose own text says rows "are missing from the Word output"."""
    header = ["No", "MK"]
    entries = [
        {"id": "t_A", "page": 1, "row_count": 2, "cols": 2, "header": header,
         "strategy": "lattice", "confidence": 0.9, "continues": None,
         "adjacent": None},
        # Reachable from nothing: `adjacent` points at a table that is
        # itself only reachable as somebody's continuation.
        {"id": "t_B", "page": 1, "row_count": 2, "cols": 2, "header": header,
         "strategy": "lattice", "confidence": 0.9, "continues": "t_missing",
         "adjacent": None},
    ]
    docpack_dir = tmp_path / "dp"
    pack = DocPack.create(docpack_dir)
    pack.write_table("t_A", [header, ["1", "A1"]])
    pack.write_table("t_B", [["2", "B1"]])
    pack.write_page(1, "", [])
    pack.write_manifest(pack.build_manifest(
        source="synthetic.pdf", sha256="0" * 64, kind="digital", ocr=False,
        toc=[], tables=entries,
        pages=[{"n": 1, "width": 595.0, "height": 842.0, "est_tokens": 0}]))

    monkeypatch.setenv("PYTHONWARNINGS", "ignore")
    result = _run("convert", str(docpack_dir), "--to", "docx",
                  "-o", str(tmp_path / "o.docx"))
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert any("not reachable" in w and "t_B" in w
               for w in payload["warnings"]), payload


def test_table_receipt_exposes_adjacent_for_both_halves_of_a_pair(
    side_by_side_tables_pdf, tmp_path
):
    """N8: an agent reading ONE member of a side-by-side group used to get
    no hint that half of every row lives in another table. `adjacent` is a
    back-pointer set only on the right-hand member, so the reverse link is
    resolved too -- otherwise reading the LEFT half stays silent."""
    docpack_dir = tmp_path / "dp"
    ingest(side_by_side_tables_pdf, docpack_dir)

    right = json.loads(_run("table", str(docpack_dir), "p0001_t02").stdout)
    assert right["stats"]["adjacent"] == "p0001_t01"
    assert any("side-by-side" in w and "p0001_t01" in w
               for w in right["warnings"]), right

    left = json.loads(_run("table", str(docpack_dir), "p0001_t01").stdout)
    assert left["stats"]["adjacent"] is None
    assert left["stats"]["adjacent_right"] == "p0001_t02"
    assert any("side-by-side" in w and "p0001_t02" in w
               for w in left["warnings"]), left


def test_table_receipt_omits_adjacent_warnings_for_an_ordinary_table(
    table_pdf, tmp_path
):
    """Negative case for N8: an unrelated table must not carry the pairing
    warning, or the field is noise."""
    docpack_dir = tmp_path / "dp"
    ingest(table_pdf, docpack_dir)
    payload = json.loads(_run("table", str(docpack_dir), "p0001_t01").stdout)
    assert payload["stats"]["adjacent"] is None
    assert payload["stats"]["adjacent_right"] is None
    assert not any("side-by-side" in w for w in payload.get("warnings", []))


def test_convert_pdf_searchable_target_requires_source(text_pdf, tmp_path):
    docpack_dir = tmp_path / "dp"
    ingest(text_pdf, docpack_dir)
    out_path = tmp_path / "o.pdf"
    result = _run("convert", str(docpack_dir), "--to", "pdf-searchable", "-o", str(out_path))
    assert result.returncode == 1
    assert result.stdout.count("\n") == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "BAD_INPUT"
