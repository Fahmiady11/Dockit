"""F4c spec §4 item 1, stated precisely: a document none of whose runs
changes colour writes the same `lines.json` (and every other page/table
sidecar) as before F4c. Its recipe is byte-identical when that one colour
is black (`mk2.is_black`); a one-colour document in a non-black colour now
gains `biodata.warna_label` / `rekap.warna_isi` (owner ruling, the
holdout02 case; pinned by `test_codegen_spec_f4c`'s navy test), which can
flip such a recipe to v2. Both sides run `tests.colour_digest`
over the same one-colour synthetic fixtures: once with this tree's `src`,
once with the pre-F4c revision's `src` taken from git. Skipped when git or
the base commit is not available."""

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile

import pytest

from tests.test_codegen_targets_unchanged import REPO

BASE = os.environ.get("DOCKIT_F4C_BASE", "78297f6")   # dockit-implementation before F4c

# F5a: outputs that legitimately change since BASE. A zero-padded page number now keeps
# its width ({halaman|nol:2}, not {halaman}), so this fixture's recipe differs by exactly that.
F5A_CHANGED = {"make_zero_padded_page_numbers_pdf:spec"}


def _digests(src) -> dict:
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(src), str(REPO)]))
    result = subprocess.run([sys.executable, "-m", "tests.colour_digest"], cwd=REPO, env=env,
                            capture_output=True, text=True, timeout=900)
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
    root = tmp_path_factory.mktemp("base_f4c")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(root, filter="data")
    return root / "src"


def test_a_one_colour_document_is_byte_identical_to_the_base_revision(base_src):
    before = _digests(base_src)
    after = _digests(REPO / "src")
    assert sorted(before) == sorted(after)
    changed = sorted(key for key in before if before[key] != after[key] and key not in F5A_CHANGED)
    assert changed == [], f"{len(changed)} output(s) differ from {BASE}: {changed[:10]}"
    assert sum(key.endswith(".lines.json") for key in before) >= 60, len(before)


def test_f5a_the_allowlisted_fixture_differs_only_by_the_padding(base_src, tmp_path):
    """The allowlist must not hide other drift: strip `|nol:N` from the current recipe+sample payload
    and its sha256 must equal the BASE revision's digest of the same fixture (same payload
    construction as `tests.colour_digest`), so the padding is the ONLY difference."""
    from dockit.codegen import spec
    from dockit.docpack import DocPack
    from dockit.ingest import ingest
    from tests import spec_fixtures
    pdf = spec_fixtures.make_zero_padded_page_numbers_pdf(tmp_path / "t.pdf")
    with contextlib.redirect_stdout(io.StringIO()):
        ingest(pdf, tmp_path / "dp")
    result = spec.build(DocPack.open(tmp_path / "dp"), jenis="transkrip")
    payload = json.dumps([result.recipe, result.sample], ensure_ascii=False, sort_keys=True)
    assert "Hal. {halaman|nol:2}" in payload and "Hal. 0" not in payload
    normalised = re.sub(r"\|nol:\d+", "", payload)
    assert normalised != payload
    old = _digests(base_src)["make_zero_padded_page_numbers_pdf:spec"]
    assert hashlib.sha256(normalised.encode("utf-8")).hexdigest() == old
