"""sha256 of every non-spec output (codegen fpdf/tcpdf --mode template,
convert docx-layout/html) for every `spec_fixtures.make_*` PDF, printed
as one JSON object. `test_codegen_targets_unchanged` runs it twice --
once on this tree, once on the base revision's `src` -- and compares.

  python -m tests.targets_digest   (cwd = repo root; PYTHONPATH picks the src)
"""

import contextlib
import hashlib
import inspect
import io
import json
import re
import tempfile
import zipfile
from pathlib import Path

from dockit.cli import main
from tests import spec_fixtures

TARGETS = {
    "fpdf": ["codegen", "--target", "fpdf", "--mode", "template"],
    "tcpdf": ["codegen", "--target", "tcpdf", "--mode", "template"],
    "docx-layout": ["convert", "--to", "docx-layout"],
    "html": ["convert", "--to", "html"],
}


def digest(path: Path) -> str:
    """sha256 of the bytes; for a .docx, of its members -- without
    docProps/core.xml (dates) and word/fonts/* (fonts embedded under a
    random obfuscation key, named in fontTable.xml's w:fontKey)."""
    if not zipfile.is_zipfile(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    h = hashlib.sha256()
    with zipfile.ZipFile(path) as archive:
        for name in sorted(archive.namelist()):
            if name == "docProps/core.xml" or name.startswith("word/fonts/"):
                continue
            data = re.sub(rb'w:fontKey="\{[0-9A-F-]+\}"', b'w:fontKey=""', archive.read(name))
            h.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()


def makers() -> list[str]:
    return sorted(name for name, fn in inspect.getmembers(spec_fixtures, inspect.isfunction)
                  if name.startswith("make_") and fn.__module__ == spec_fixtures.__name__)


def digests() -> dict[str, str]:
    out = {}
    for name in makers():
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            pdf = getattr(spec_fixtures, name)(tmp / "t.pdf")
            with contextlib.redirect_stdout(io.StringIO()):
                main(["ingest", str(pdf), "-o", str(tmp / "dp")])
            for target, argv in TARGETS.items():
                dest = tmp / f"out.{target}"
                with contextlib.redirect_stdout(io.StringIO()):
                    code = main([argv[0], str(tmp / "dp"), *argv[1:], "-o", str(dest)])
                out[f"{name}:{target}"] = digest(dest) if dest.is_file() else f"exit {code}"
    return out


if __name__ == "__main__":
    print(json.dumps(digests(), sort_keys=True))
