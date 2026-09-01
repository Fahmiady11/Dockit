"""Split a PDF by explicit ranges, fixed size, bookmarks or blank pages."""

from pathlib import Path

from .. import backends
from ..errors import DockitError


def _write(reader, indices, out_dir: Path, ordinal: int) -> Path:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for index in indices:
        writer.add_page(reader.pages[index])
    path = out_dir / f"part-{ordinal:03d}.pdf"
    with open(path, "wb") as handle:
        writer.write(handle)
    return path


def _range_groups(spec: str, total: int) -> list[list[int]]:
    from ..ingest import parse_pages

    groups = []
    for part in spec.split(","):
        part = part.strip()
        if part:
            groups.append([n - 1 for n in parse_pages(part, total)])
    return groups


def split(src, out_dir, *, ranges=None, every=None, at_bookmarks=False,
          at_blank=False) -> tuple[list[Path], list[str]]:
    backends.require("pypdf")
    from pypdf import PdfReader

    src, out_dir = Path(src), Path(out_dir)
    if not src.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {src}")
    modes = [bool(ranges), bool(every), at_bookmarks, at_blank]
    if sum(modes) != 1:
        raise DockitError(
            "BAD_INPUT", "choose exactly one split mode",
            hint="pass one of --ranges, --every, --at-bookmarks, --at-blank")

    out_dir.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(str(src))
    total = len(reader.pages)
    warnings: list[str] = []

    if ranges:
        groups = _range_groups(ranges, total)
    elif every:
        groups = [list(range(i, min(i + every, total)))
                  for i in range(0, total, every)]
    elif at_bookmarks:
        starts = sorted({reader.get_destination_page_number(entry)
                         for entry in (reader.outline or [])
                         if not isinstance(entry, list)})
        if not starts:
            raise DockitError("BAD_INPUT", f"{src.name} has no bookmarks",
                              hint="use --ranges or --every instead")
        starts = [s for s in starts if 0 <= s < total]
        if starts[0] != 0:
            starts.insert(0, 0)
        bounds = starts + [total]
        groups = [list(range(bounds[i], bounds[i + 1]))
                  for i in range(len(bounds) - 1)]
    else:
        groups, current = [], []
        for index, page in enumerate(reader.pages):
            if (page.extract_text() or "").strip() == "":
                warnings.append(
                    f"page {index + 1}: blank page treated as a split "
                    "boundary and excluded from every output part")
                if current:
                    groups.append(current)
                    current = []
                continue
            current.append(index)
        if current:
            groups.append(current)
        if not groups:
            raise DockitError("BAD_INPUT", f"every page in {src.name} looks blank",
                              hint="use --ranges or --every instead")

    parts = [_write(reader, group, out_dir, ordinal)
             for ordinal, group in enumerate(groups, start=1) if group]
    return parts, warnings
