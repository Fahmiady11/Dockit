"""Searchable PDF: tesseract writes the invisible text layer, pypdf merges.

Pages that already carry a text layer are copied through byte for byte.
"""

import subprocess
import tempfile
from pathlib import Path

from .. import backends
from ..errors import DockitError
from ..ingest import raster

_OCR_DPI = 300


def to_searchable_pdf(pack, out, *, source=None, lang: str = "eng") -> Path:
    if not source:
        raise DockitError("BAD_INPUT",
                          "pdf-searchable needs the original PDF",
                          hint="pass --source <original.pdf>")
    backends.require("tesseract", "pypdf", "pdftoppm")
    from pypdf import PdfReader, PdfWriter

    source, out = Path(source), Path(out)
    if not source.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {source}")

    manifest = pack.manifest()
    ocr_pages = {p["n"] for p in manifest["pages_index"]
                 if p.get("ocr_conf") is not None}
    reader = PdfReader(str(source))
    writer = PdfWriter()

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for page in manifest["pages_index"]:
            n = page["n"]
            if n not in ocr_pages:
                writer.add_page(reader.pages[n - 1])
                continue
            images = raster.render_pages(source, tmp / f"r{n}", dpi=_OCR_DPI,
                                         pages=[n])
            base = tmp / f"ocr{n}"
            done = subprocess.run(
                ["tesseract", str(images[0]), str(base), "-l", lang, "pdf"],
                capture_output=True, text=True)
            if done.returncode != 0:
                raise DockitError("UNSUPPORTED",
                                  f"tesseract could not build a PDF for page {n}: "
                                  f"{done.stderr.strip()}",
                                  hint="check `tesseract --list-langs`")
            for produced in PdfReader(str(base.with_suffix(".pdf"))).pages:
                writer.add_page(produced)

        with open(out, "wb") as handle:
            writer.write(handle)
    return out
