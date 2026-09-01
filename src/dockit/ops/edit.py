"""Insert one PDF into another, and concatenate several."""

from pathlib import Path

from .. import backends
from ..errors import DockitError


def _reader(path):
    from pypdf import PdfReader

    path = Path(path)
    if not path.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {path}")
    return PdfReader(str(path))


def merge(sources, out) -> Path:
    backends.require("pypdf")
    from pypdf import PdfWriter

    if not sources:
        raise DockitError("BAD_INPUT", "merge needs at least one input")
    writer = PdfWriter()
    for source in sources:
        for page in _reader(source).pages:
            writer.add_page(page)
    out = Path(out)
    with open(out, "wb") as handle:
        writer.write(handle)
    return out


def insert(base, out, *, file, at: int) -> Path:
    """Insert `file` so its first page becomes page `at` (1-based)."""
    backends.require("pypdf")
    from pypdf import PdfWriter

    base_reader, insert_reader = _reader(base), _reader(file)
    total = len(base_reader.pages)
    if not 1 <= at <= total + 1:
        raise DockitError(
            "BAD_INPUT", f"cannot insert at page {at}",
            hint=f"{Path(base).name} has {total} pages; use 1 to {total + 1}")

    writer = PdfWriter()
    for page in base_reader.pages[: at - 1]:
        writer.add_page(page)
    for page in insert_reader.pages:
        writer.add_page(page)
    for page in base_reader.pages[at - 1:]:
        writer.add_page(page)

    out = Path(out)
    with open(out, "wb") as handle:
        writer.write(handle)
    return out
