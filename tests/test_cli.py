"""Argparse-level failures must still emit exactly one JSON receipt.

Driven through a real subprocess so we exercise actual stdout/stderr and
exit codes, not a mocked call.
"""

import json
import subprocess
import sys
from pathlib import Path

from dockit.docpack import DocPack
from dockit.fields.schema import load, validate
from dockit.ingest import ingest

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


def _run(*args):
    return subprocess.run(
        [sys.executable, "-m", "dockit", *args],
        capture_output=True, text=True,
    )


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


def test_convert_json_target_emits_unsupported_receipt(text_pdf, tmp_path):
    docpack_dir = tmp_path / "dp"
    ingest(text_pdf, docpack_dir)
    out_path = tmp_path / "o.json"
    result = _run("convert", str(docpack_dir), "--to", "json", "-o", str(out_path))
    assert result.returncode == 1
    assert result.stdout.count("\n") == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "UNSUPPORTED"


def test_convert_pdf_searchable_target_emits_unsupported_receipt(text_pdf, tmp_path):
    docpack_dir = tmp_path / "dp"
    ingest(text_pdf, docpack_dir)
    out_path = tmp_path / "o.pdf"
    result = _run("convert", str(docpack_dir), "--to", "pdf-searchable", "-o", str(out_path))
    assert result.returncode == 1
    assert result.stdout.count("\n") == 1
    assert result.stderr == ""
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "UNSUPPORTED"
