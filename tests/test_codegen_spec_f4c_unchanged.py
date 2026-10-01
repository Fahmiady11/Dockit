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

# F5d: outputs that legitimately change since BASE, each with the JSON paths
# (`_diff_paths` notation, `*` = any index) it may change -- and must change
# at least one of -- or "positions": only where its elements stand (their `y`,
# and so their order and ids) may change (`_positions_dropped`). Checked by
# `test_f5d_each_allowlisted_output_differs_only_where_it_says`.
F5D_CHANGED: dict[str, set[str] | str] = {
    # item 4 + E1: the name column reaches the SKS heading, the SKS values and
    # the two headings are read against the new edge
    "make_mk2_long_names_pdf:spec": {"[0].tabel_mk.blok[0].kolom[2]", "[0].tabel_mk.blok[0].kolom[3]",
                                     "[0].tabel_mk.align[3]", "[0].tabel_mk.align_header"},
    # item 7 + E2: the predicate column of the legend is left-aligned, regular, its heading left
    "make_legend_left_pdf:spec": {"[0].penutup.elemen[0].kolom[1].align", "[0].penutup.elemen[0].kolom[1].font",
                                  "[0].penutup.elemen[0].kolom[1].align_header"},
    # items 5-6: the italic "Huruf" column of an unruled table
    "make_unruled_column_face_pdf:spec": {"[0].tabel_mk.font_kolom"},
    # TP-3: the right block's label | value rows move from penutup into tabel_mk@2's footer
    "make_two_block_uneven_footer_pdf:spec": {"[0].tabel_mk.footer", "[0].penutup.elemen"},
    # TP-9: the words off their line's baseline carry their own (`baselines`); the date line
    # joined to the PREDIKAT row stands on its own baseline in the recipe
    "make_ttd_beside_row_pdf:pages/0001.lines.json": {"[*].runs[*].baselines"},
    "make_ttd_beside_row_pdf:spec": "positions",
    "make_reportlab_pair_pdf:pages/0001.lines.json": {"[*].runs[*].baselines"},
    "make_reportlab_pair_pdf:spec": "positions",
}


def _positions_dropped(value):
    """A recipe payload with every element's `id` and `y` dropped and each
    element list sorted: what is left when only where a line stands moved
    (and with it the elements' reading order and so their ids)."""
    if isinstance(value, list):
        items = [_positions_dropped(v) for v in value]
        if all(isinstance(v, dict) and "tipe" in v for v in value) and value:
            items.sort(key=lambda v: json.dumps(v, sort_keys=True))
        return items
    if isinstance(value, dict):
        drop = ("id", "y") if "tipe" in value else ()
        return {k: _positions_dropped(v) for k, v in value.items() if k not in drop}
    return value


def _payload(src, name: str) -> dict:
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(src), str(REPO)]))
    result = subprocess.run([sys.executable, "-m", "tests.colour_digest", "--payload", name], cwd=REPO,
                            env=env, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-2000:]
    return json.loads(result.stdout.strip().splitlines()[-1])


def _diff_paths(a, b, path: str = "") -> set[str]:
    """Where two JSON values differ: a path per differing leaf, a key present
    on one side only, or a list of another length (`[i]` for list items)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = set()
        for key in sorted(set(a) | set(b)):
            here = f"{path}.{key}"
            out |= _diff_paths(a[key], b[key], here) if key in a and key in b else {here}
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = set()
        for i, (x, y) in enumerate(zip(a, b)):
            out |= _diff_paths(x, y, f"{path}[{i}]")
        return out
    return set() if a == b else {path}


def _allowed(path: str, patterns: set[str]) -> bool:
    """`path` is a pattern or lies under one (`*` = any list index)."""
    return any(re.fullmatch(re.escape(p).replace(r"\*", r"\d+") + r"(?:[.\[].*)?", path)
               for p in patterns)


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
    changed = sorted(key for key in before if before[key] != after[key]
                     and key not in F5A_CHANGED and key not in F5D_CHANGED)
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


@pytest.mark.parametrize("key", sorted(F5D_CHANGED))
def test_f5d_each_allowlisted_output_differs_only_where_it_says(base_src, key):
    """The allowlist must not hide other drift: the output (a sidecar, or the
    recipe+sample payload) differs from BASE's at some of the paths F5D_CHANGED
    names for it and nowhere else."""
    name, part = key.split(":", 1)
    before, after = _payload(base_src, name)[part], _payload(REPO / "src", name)[part]
    if F5D_CHANGED[key] == "positions":
        assert before != after, f"{key} no longer differs from {BASE}: drop it from F5D_CHANGED"
        assert _positions_dropped(before) == _positions_dropped(after), \
            f"{key} differs from {BASE} in more than where its elements stand"
        return
    diff = _diff_paths(before, after)
    assert diff, f"{key} no longer differs from {BASE}: drop it from F5D_CHANGED"
    stray = sorted(p for p in diff if not _allowed(p, F5D_CHANGED[key]))
    assert stray == [], f"{key} differs from {BASE} outside its allowlist: {stray[:10]}"
