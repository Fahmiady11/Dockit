import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
AUTOLOAD = ROOT / "vendor" / "autoload.php"
PHP = shutil.which("php") or "/opt/homebrew/bin/php"


def test_the_tcpdf_constraint_excludes_the_incompatible_rewrite():
    """TCPDF 7.x is not TCPDF 6.x with more features -- it is a rewrite
    over tc-lib-pdf, and generated code dies in its constructor on a
    missing helvetica.json before reaching an emitted line. The constraint
    is what keeps it out.

    Catches: a `*` or `>=6.6` constraint, either of which resolves to 7.x
    and breaks every generated file."""
    composer = json.loads((ROOT / "composer.json").read_text())
    assert composer["require"]["tecnickcom/tcpdf"] == "^6.6"


def test_the_lock_pins_a_six_series_tcpdf():
    """The constraint states intent; the lock states what everyone will
    actually install.

    Catches: a committed lock resolved before the constraint was
    tightened."""
    lock = json.loads((ROOT / "composer.lock").read_text())
    version = next(p["version"] for p in lock["packages"]
                   if p["name"] == "tecnickcom/tcpdf")
    assert version.startswith("6.")


@pytest.mark.skipif(not AUTOLOAD.is_file(),
                    reason="composer install has not been run; "
                           "PHP rendering checks need vendor/autoload.php")
def test_tcpdf_constructs_under_the_installed_version():
    """The pin is only worth anything if the installed library actually
    takes our constructor call -- same signature the generator emits.

    Catches: a lock that satisfies the version assertion above while
    resolving to a build that cannot construct."""
    script = ("require 'vendor/autoload.php';"
              "new TCPDF('P','pt',array(612.28,943.94),true,'UTF-8',false);"
              "echo 'ok';")
    done = subprocess.run([PHP, "-r", script], cwd=ROOT,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[:400]
    assert done.stdout.strip() == "ok"
