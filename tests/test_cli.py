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


def test_table_receipt_explains_low_token_reality_correctly(
    tight_ledger_pdf, tmp_path
):
    """`low_token_reality` cells are shredded fragments, not a merged
    side-by-side table -- the diagnosis must match. Before this fix, `dockit
    table` gave every `suspect` reason the same `duplicate_header` sentence
    ("...confirm this is one table and not two side by side"), which is
    flatly wrong for a table whose cells are not words at all."""
    docpack_dir = tmp_path / "dp"
    ingest(tight_ledger_pdf, docpack_dir)
    payload = json.loads(_run("table", str(docpack_dir), "p0001_t01").stdout)
    assert payload["stats"]["suspect"] == "low_token_reality"
    assert any(
        "suspect (low_token_reality) -- its cells contain fragments rather "
        "than words, so its rows are probably not data" in w
        for w in payload["warnings"]
    ), payload
    assert not any("two side by side" in w for w in payload["warnings"])


def test_table_receipt_explains_duplicate_header_correctly(
    table_pdf, tmp_path
):
    """The `duplicate_header` sentence must keep its exact prior wording --
    only its diagnosis for OTHER reasons was wrong. `suspect` is set here by
    directly editing the manifest rather than constructing a real
    duplicate-header table, since the wording under test lives entirely in
    the CLI's reason-to-explanation mapping, not in table detection."""
    docpack_dir = tmp_path / "dp"
    ingest(table_pdf, docpack_dir)
    manifest_path = docpack_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["tables"][0]["suspect"] = "duplicate_header"
    manifest_path.write_text(json.dumps(manifest))

    payload = json.loads(_run("table", str(docpack_dir), "p0001_t01").stdout)
    assert payload["stats"]["suspect"] == "duplicate_header"
    assert any(
        "suspect (duplicate_header) -- read the page to confirm this is one "
        "table and not two side by side" in w
        for w in payload["warnings"]
    ), payload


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

def test_codegen_receipt_carries_a_font_fallback_warning(tmp_path, capsys):
    """Defect 11: an unmapped font silently became helvetica, and the
    pdf-codegen skill documents that as the single most common cause of a
    low similarity score.

    Built by hand rather than from a fixture PDF because every fixture is
    set in helvetica, which maps cleanly and so cannot exercise the
    fallback at all.
    """
    import json
    from dockit.cli import main
    from dockit.docpack import DocPack

    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "AAAAAV+Garamond", "family": "Garamond", "size": 12.0,
            "bold": False, "italic": False, "color": "#000000"}
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "role": "body",
                             "bbox": [40.0, 100.0, 300.0, 114.0],
                             "text": "hello", "order": 0, "font": font}])
    pack.write_manifest(pack.build_manifest(
        source="x.pdf", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 5, "est_tokens": 2, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))

    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "absolute", "-o", str(tmp_path / "out.php")])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert receipt["ok"] is True
    assert receipt["stats"]["mode"] == "absolute"
    assert "Garamond -> times (nearest core font)" in receipt["warnings"]

def test_codegen_receipt_has_no_warnings_for_a_clean_document(text_pdf,
                                                              tmp_path, capsys):
    """The fixtures are helvetica at a recorded A4 size, so nothing should
    degrade. A warning here means a false positive in the warning path."""
    import json
    from dockit.cli import main

    main(["ingest", str(text_pdf), "-o", str(tmp_path / "dp")])
    capsys.readouterr()
    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "absolute", "-o", str(tmp_path / "out.php")])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert "warnings" not in receipt, receipt.get("warnings")

def test_codegen_copies_the_images_directory_next_to_the_php(image_pdf,
                                                             tmp_path, capsys):
    """The generated Image() call is __DIR__-relative, so without the copy
    it references a path that does not exist beside the .php."""
    import json
    from dockit.cli import main

    main(["ingest", str(image_pdf), "-o", str(tmp_path / "dp")])
    capsys.readouterr()
    out = tmp_path / "gen" / "out.php"
    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "absolute", "-o", str(out)])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert (out.parent / "images").is_dir()
    assert any(p.suffix == ".png" for p in (out.parent / "images").iterdir())
    assert str(out.parent / "images") in receipt["out"]


def test_codegen_template_mode_copies_the_images_directory(image_pdf,
                                                           tmp_path,
                                                           capsys):
    """Template mode now emits Image() calls, so the PNG has to sit beside
    the .php or PHP fails at run time. This test previously asserted the
    opposite, correctly: the copy was skipped BECAUSE the generator
    dropped every image op.
    Catches: leaving `args.mode != "template"` in the condition, which
    would emit a .php referencing an images/ tree that was never copied.
    Asserted against the absolute run on the same docpack, which must
    still copy."""
    import json
    from dockit.cli import main

    main(["ingest", str(image_pdf), "-o", str(tmp_path / "dp")])
    capsys.readouterr()
    out = tmp_path / "tpl" / "out.php"
    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "template", "-o", str(out)])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert (out.parent / "images").is_dir()
    assert any(p.suffix == ".png" for p in (out.parent / "images").iterdir())
    assert str(out.parent / "images") in receipt["out"]
    assert "$pdf->Image(__DIR__ . '/images/" in out.read_text(encoding="utf-8")

    absolute = tmp_path / "abs" / "out.php"
    main(["codegen", str(tmp_path / "dp"), "--target", "fpdf",
          "--mode", "absolute", "-o", str(absolute)])
    capsys.readouterr()
    assert (absolute.parent / "images").is_dir()


def test_codegen_template_mode_writes_flowing_php(tmp_path, capsys):
    """The real command end to end.
    Catches: a mode accepted by build_ir but not reachable from the CLI."""
    import json
    from dockit.cli import main
    out = tmp_path / "t.php"
    main(["codegen", "testing-ingest", "--target", "fpdf", "--mode", "template",
          "-o", str(out)])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert receipt["ok"] is True
    assert receipt["stats"]["mode"] == "template"
    php = out.read_text(encoding="utf-8")
    assert php.count("SetXY(") == 0
    assert "$r_width   = $p_width - ($mar_side * 2);" in php


def test_fields_outside_template_mode_is_rejected(tmp_path, capsys):
    """--fields only means something where placeholders exist.
    Catches: silently ignoring the flag in absolute mode."""
    import json
    from dockit.cli import main
    schema = tmp_path / "s.json"
    schema.write_text('{"fields": {}}', encoding="utf-8")
    code = main(["codegen", "testing-ingest", "--target", "fpdf", "--mode", "absolute",
                 "-o", str(tmp_path / "a.php"), "--fields", str(schema)])
    receipt = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert code != 0
    assert receipt["ok"] is False
    assert receipt["error"]["code"] == "BAD_INPUT"
