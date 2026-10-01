"""sha256 of every one-colour `spec_fixtures.make_*` PDF's docpack sidecars
(`pages/*.json`, `tables/*.json`) and of its `--target spec` recipe and
sample data, printed as one JSON object. `test_codegen_spec_f4c_unchanged`
runs it twice -- once with this tree's `src`, once with the pre-F4c
revision's -- and compares (F4c spec §4 item 1: a document whose runs are
each one colour AND that colour black comes out byte-identical; a one-colour
document in a non-black colour gains `biodata.warna_label` / `rekap.warna_isi`,
so every fixture digested here must be black-only).

"One-colour" is every maker but the F4c ones (`make_warna_*`), whose whole
point is a run that does change colour.

  python -m tests.colour_digest   (cwd = repo root; PYTHONPATH picks the src)
"""

import contextlib
import hashlib
import io
import json
import tempfile
from pathlib import Path

from dockit.codegen import spec
from dockit.docpack import DocPack
from dockit.errors import DockitError
from dockit.ingest import ingest
from tests import spec_fixtures
from tests.targets_digest import makers


def one_colour_makers() -> list[str]:
    return [name for name in makers() if not name.startswith("make_warna_")]


def payload(name: str) -> dict:
    """F5d: what `digests()` hashes for one fixture, readable -- every page/table
    sidecar (`"<folder>/<file>"`) and the `spec` payload `[recipe, sample]` --
    so an allowlisted change can be shown to be exactly the change it claims
    (`test_codegen_spec_f4c_unchanged`)."""
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        pdf = getattr(spec_fixtures, name)(tmp / "t.pdf")
        with contextlib.redirect_stdout(io.StringIO()):
            ingest(pdf, tmp / "dp")
        for folder in ("pages", "tables"):
            for path in sorted((tmp / "dp" / folder).glob("*.json")):
                out[f"{folder}/{path.name}"] = json.loads(path.read_text(encoding="utf-8"))
        result = spec.build(DocPack.open(tmp / "dp"), jenis="transkrip")
        out["spec"] = [result.recipe, result.sample]
    return out


def digests() -> dict[str, str]:
    out = {}
    for name in one_colour_makers():
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            pdf = getattr(spec_fixtures, name)(tmp / "t.pdf")
            with contextlib.redirect_stdout(io.StringIO()):
                ingest(pdf, tmp / "dp")
            for folder in ("pages", "tables"):
                for path in sorted((tmp / "dp" / folder).glob("*.json")):
                    out[f"{name}:{folder}/{path.name}"] = hashlib.sha256(path.read_bytes()).hexdigest()
            try:
                result = spec.build(DocPack.open(tmp / "dp"), jenis="transkrip")
            except DockitError as err:
                out[f"{name}:spec"] = f"error {err.code}"
                continue
            payload = json.dumps([result.recipe, result.sample], ensure_ascii=False, sort_keys=True)
            out[f"{name}:spec"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return out


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["--payload"]:
        print(json.dumps(payload(sys.argv[2]), ensure_ascii=False, sort_keys=True))
    else:
        print(json.dumps(digests(), sort_keys=True))
