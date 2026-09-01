"""The receipt contract holds even when the input is hostile.

Every invocation that reaches a command handler must put exactly one JSON
receipt on stdout -- never a bare traceback with an empty stdout. Driven
through real subprocesses so stdout, stderr and exit codes are the real
ones an agent would see.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from dockit.errors import CODES
from dockit.ingest import ingest

SCHEMA = '{"name":"t","fields":{"a":{"type":"string",' \
         '"strategies":[{"regex":"Invoice No:\\\\s*([A-Z0-9-]+)"}]}}}'


def _run(*args):
    return subprocess.run([sys.executable, "-m", "dockit", *args],
                          capture_output=True, text=True)


def _one_receipt(done):
    """The stdout of `done` parsed as the single JSON receipt it must be."""
    assert done.stdout.count("\n") == 1, \
        f"expected exactly one line on stdout, got {done.stdout!r}"
    return json.loads(done.stdout)


@pytest.fixture
def env(invoice_pdf, tmp_path):
    """A real docpack, a real schema, and a file that is not a PDF."""
    docpack = tmp_path / "dp"
    ingest(invoice_pdf, docpack)
    schema = tmp_path / "schema.json"
    schema.write_text(SCHEMA, encoding="utf-8")
    notapdf = tmp_path / "notapdf.pdf"
    notapdf.write_bytes(b"garbage bytes\n")
    return {"docpack": docpack, "schema": schema, "notapdf": notapdf,
            "pdf": invoice_pdf, "missing": tmp_path / "no" / "such" / "dir"}


# -- a file that exists but is not a PDF -------------------------------------

NON_PDF_CASES = {
    "split": lambda e: ["split", str(e["notapdf"]), "-o", str(e["missing"]),
                        "--ranges", "1"],
    "insert-base": lambda e: ["insert", str(e["notapdf"]), "--file",
                              str(e["pdf"]), "--at", "1",
                              "-o", str(e["missing"] / "o.pdf")],
    "insert-file": lambda e: ["insert", str(e["pdf"]), "--file",
                              str(e["notapdf"]), "--at", "1",
                              "-o", str(e["missing"] / "o.pdf")],
    "merge": lambda e: ["merge", str(e["notapdf"]), "-o",
                        str(e["missing"] / "o.pdf")],
    "merge-second": lambda e: ["merge", str(e["pdf"]), str(e["notapdf"]),
                               "-o", str(e["missing"] / "o.pdf")],
    "rasterize": lambda e: ["rasterize", str(e["notapdf"]), "-o",
                            str(e["missing"])],
    "compress": lambda e: ["compress", str(e["notapdf"]), "-o",
                           str(e["missing"] / "o.pdf")],
}


@pytest.mark.parametrize("case", sorted(NON_PDF_CASES))
def test_non_pdf_input_yields_one_receipt_with_a_known_code(case, env):
    done = _run(*NON_PDF_CASES[case](env))
    payload = _one_receipt(done)
    assert done.returncode == 1
    assert payload["ok"] is False
    assert payload["error"]["code"] in CODES
    assert "Traceback" not in done.stderr


@pytest.mark.parametrize("case", ["split", "merge", "insert-base"])
def test_non_pdf_input_is_reported_as_damaged_not_swallowed(case, env):
    """A corrupt PDF handed to a PDF command is an anticipated failure and
    gets its own code, not the catch-all's UNSUPPORTED."""
    payload = _one_receipt(_run(*NON_PDF_CASES[case](env)))
    assert payload["error"]["code"] == "DAMAGED"
    assert payload["hint"]


# -- an output path whose parent directory does not exist --------------------

MISSING_DIR_CASES = {
    "fields": lambda e: ["fields", str(e["docpack"]), "--schema",
                         str(e["schema"]), "-o", str(e["missing"] / "f.json")],
    "schema-new": lambda e: ["schema-new", str(e["docpack"]), "-o",
                             str(e["missing"] / "draft.json")],
    "codegen": lambda e: ["codegen", str(e["docpack"]), "--target", "fpdf",
                          "-o", str(e["missing"] / "gen.php")],
    "convert-docx": lambda e: ["convert", str(e["docpack"]), "--to", "docx",
                               "-o", str(e["missing"] / "o.docx")],
    "convert-html": lambda e: ["convert", str(e["docpack"]), "--to", "html",
                               "-o", str(e["missing"] / "o.html")],
    "convert-json": lambda e: ["convert", str(e["docpack"]), "--to", "json",
                               "-o", str(e["missing"] / "o.json")],
    "convert-pdf-searchable": lambda e: [
        "convert", str(e["docpack"]), "--to", "pdf-searchable",
        "--source", str(e["pdf"]), "-o", str(e["missing"] / "o.pdf")],
}


@pytest.mark.parametrize("case", sorted(MISSING_DIR_CASES))
def test_missing_output_directory_is_created_rather_than_crashing(case, env):
    argv = MISSING_DIR_CASES[case](env)
    done = _run(*argv)
    payload = _one_receipt(done)
    assert payload["ok"] is True, payload
    assert done.returncode == 0
    written = Path(argv[argv.index("-o") + 1])
    assert written.is_file(), f"{case} reported success but wrote nothing"


# -- an exception no handler anticipated -------------------------------------

def test_unanticipated_exception_still_emits_one_json_receipt(env):
    """A manifest that is not valid JSON raises json.JSONDecodeError, which
    is not a DockitError. Before the catch-all in main() this escaped as a
    traceback with nothing at all on stdout."""
    (env["docpack"] / "manifest.json").write_text("{not json", encoding="utf-8")
    done = _run("outline", str(env["docpack"]))
    payload = _one_receipt(done)
    assert done.returncode == 1
    assert payload["ok"] is False
    assert payload["error"]["code"] in CODES
    assert payload["cmd"] == "outline"
    assert "JSONDecodeError" in payload["error"]["message"]


def test_the_catch_all_does_not_shadow_a_real_dockit_error(env):
    """DockitError still reports its own code; the catch-all only covers
    what nothing else claimed."""
    payload = _one_receipt(_run("outline", str(env["docpack"].parent / "nope")))
    assert payload["error"]["code"] == "BAD_INPUT"
