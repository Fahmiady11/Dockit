"""Argparse-level failures must still emit exactly one JSON receipt.

Driven through a real subprocess so we exercise actual stdout/stderr and
exit codes, not a mocked call.
"""

import json
import subprocess
import sys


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
