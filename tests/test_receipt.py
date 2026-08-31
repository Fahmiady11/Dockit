import json
from dockit import receipt
from dockit.errors import DockitError, CODES


def test_success_receipt_shape(capsys):
    receipt.emit("ingest", out=["docpack/"], stats={"pages": 3},
                 next_="read docpack/manifest.json")
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"ok": True, "cmd": "ingest", "out": ["docpack/"],
                       "stats": {"pages": 3},
                       "next": "read docpack/manifest.json"}


def test_failure_receipt_shape(capsys):
    err = DockitError("ENCRYPTED", "PDF is password protected",
                      hint="retry with --password")
    receipt.emit_error("ingest", err)
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error"] == {"code": "ENCRYPTED",
                               "message": "PDF is password protected"}
    assert payload["hint"] == "retry with --password"


def test_receipt_is_capped_and_marks_truncation(capsys):
    receipt.emit("grep", warnings=[f"warning number {i}" for i in range(500)])
    raw = capsys.readouterr().out
    assert len(raw.encode()) <= 4096 + 1
    payload = json.loads(raw)
    assert payload["truncated"] is True
    assert len(payload["warnings"]) < 500


def test_error_codes_are_closed_set():
    with __import__("pytest").raises(ValueError):
        DockitError("MADE_UP_CODE", "nope")
    assert "ENCRYPTED" in CODES


def test_stdout_is_exactly_one_line(capsys):
    receipt.emit("doctor", stats={"a": 1})
    assert capsys.readouterr().out.count("\n") == 1
