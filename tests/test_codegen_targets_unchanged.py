"""F4b D6 / spec §8.4: every change of F4b lives in `codegen/spec` (plus
`--jenis` and one error code), so every OTHER target must write byte-for-
byte what the base revision wrote. Both sides run `tests.targets_digest`
over the same synthetic fixtures (the F4b ones included): once with this
tree's `src`, once with the base revision's `src` taken from git.
Skipped when git or the base commit is not available."""

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
BASE = os.environ.get("DOCKIT_TARGETS_BASE", "25cdd16")   # dockit-implementation before F4b


def _digests(src: Path) -> dict:
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(src), str(REPO)]))
    result = subprocess.run([sys.executable, "-m", "tests.targets_digest"], cwd=REPO, env=env,
                            capture_output=True, text=True, timeout=600)
    assert result.returncode == 0, result.stderr[-2000:]
    return json.loads(result.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def base_src(tmp_path_factory):
    if shutil.which("git") is None:
        pytest.skip("git not available")
    probe = subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{BASE}^{{commit}}"],
                           capture_output=True)
    if probe.returncode != 0:
        pytest.skip(f"base commit {BASE} not in this checkout")
    archive = subprocess.run(["git", "-C", str(REPO), "archive", "--format=tar", BASE, "src"],
                             capture_output=True, check=True).stdout
    root = tmp_path_factory.mktemp("base")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(root, filter="data")
    return root / "src"


# Outputs a later, deliberate docx-layout change moved, with why. Every
# other output must still be byte-identical to the base.
INTENDED_CHANGES = {
    # `fit_margin` (long lines keep 0.15% of their width as room, job
    # fc3c8d6b's 808pt ijazah line wrapped at 0.5pt): the IPK/PREDIKAT
    # paragraph's left indent goes from 47 to 43 twips, 0.2pt.
    "make_ttd_beside_row_pdf:docx-layout",
}


def test_every_other_target_is_byte_identical_to_the_base_revision(base_src):
    before = _digests(base_src)
    after = _digests(REPO / "src")
    assert sorted(before) == sorted(after)
    changed = sorted(key for key in before
                     if before[key] != after[key] and key not in INTENDED_CHANGES)
    assert changed == [], f"{len(changed)} output(s) differ from {BASE}: {changed[:10]}"
    assert len(before) >= 4 * 19, len(before)   # 19 fixture makers x 4 targets at F4b
