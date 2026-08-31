"""Ingest orchestration: raw input in, docpack out. The only stage that
touches original files."""

import hashlib
from pathlib import Path

import pdfplumber

from .. import backends
from ..docpack import DocPack
from ..errors import DockitError
from ..tokens import est_tokens
from . import detect, images, raster, tables, textlayer


def parse_pages(spec: str | None, total: int) -> list[int]:
    """'1-5,9' -> [1,2,3,4,5,9]. None means every page."""
    if not spec:
        return list(range(1, total + 1))
    wanted: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, _, end = part.partition("-")
            try:
                lo, hi = int(start), int(end)
            except ValueError:
                raise DockitError("BAD_INPUT", f"bad page range: {part!r}",
                                  hint="use forms like 1-5,9")
            wanted.extend(range(lo, hi + 1))
        else:
            try:
                wanted.append(int(part))
            except ValueError:
                raise DockitError("BAD_INPUT", f"bad page number: {part!r}",
                                  hint="use forms like 1-5,9")
    out = sorted({n for n in wanted if 1 <= n <= total})
    if not out:
        raise DockitError("BAD_INPUT", f"page selection {spec!r} matches no page",
                          hint=f"document has {total} pages")
    return out


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ingest(src, out, *, ocr="auto", lang="eng", pages=None, preprocess=(),
           render=False, password=None) -> dict:
    backends.require("pdfplumber")
    src, out = Path(src), Path(out)
    if not src.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {src}")

    pack = DocPack.create(out)
    page_index, table_index, toc, kinds, full_text = [], [], [], [], []
    warnings: list[str] = []

    try:
        pdf = pdfplumber.open(src, password=password or "")
    except Exception as exc:
        if "password" in str(exc).lower():
            raise DockitError("ENCRYPTED", f"{src.name} is password protected",
                              hint="retry with --password <pw>")
        raise DockitError("DAMAGED", f"cannot open {src.name}: {exc}",
                          hint="try `dockit ops repair` or another source file")

    with pdf:
        selected = parse_pages(pages, len(pdf.pages))
        for n in selected:
            page = pdf.pages[n - 1]
            kind = detect.page_kind(page)
            kinds.append(kind)
            if kind == "scanned" and ocr != "never":
                raise DockitError(
                    "UNSUPPORTED",
                    f"page {n} has no text layer and OCR is not wired up yet",
                    hint="this arrives in Task 7")
            blocks = textlayer.extract_blocks(page, n)
            markdown = textlayer.blocks_to_markdown(blocks)
            pack.write_page(n, markdown, blocks)
            full_text.append(markdown)
            heading = next((b["text"] for b in blocks if b["role"] == "heading"),
                           None)
            if heading:
                toc.append({"page": n, "level": 1, "text": heading})
            page_tables, table_warnings = tables.extract_tables(page, n)
            warnings.extend(table_warnings)
            for entry in page_tables:
                pack.write_table(entry["id"], entry["rows"])
                table_index.append({
                    "id": entry["id"], "page": n,
                    "row_count": len(entry["rows"]),
                    "cols": len(entry["header"]), "header": entry["header"],
                    "strategy": entry["strategy"],
                    "confidence": entry["confidence"],
                })
            page_images = images.extract_images(src, n)
            for name, data in page_images:
                pack.write_image(name, data)
            # Check if any images were skipped due to conversion failures
            # We need to count images in pikepdf to detect when extraction failed silently
            import pikepdf
            with pikepdf.open(str(src)) as pikepdf_obj:
                pikepdf_page = pikepdf_obj.pages[n - 1]
                actual_image_count = len(pikepdf_page.get_images())
            extracted_image_count = len(page_images)
            if actual_image_count > extracted_image_count:
                warnings.append(
                    f"page {n}: image extraction skipped {actual_image_count - extracted_image_count} "
                    f"of {actual_image_count} images (likely unsupported color space or filter)")
            page_index.append({
                "n": n, "chars": len(markdown), "est_tokens": est_tokens(markdown),
                "tables": len(page_tables), "images": len(page_images), "heading": heading, "ocr_conf": None,
            })

    if render:
        raster.render_pages(src, pack.root / "render", dpi=200, pages=selected)
    pack.write_text("\n\n".join(full_text))
    unique = set(kinds)
    kind = unique.pop() if len(unique) == 1 else "mixed"
    manifest = pack.build_manifest(source=src.name, sha256=_sha256(src),
                                   kind=kind, ocr=None, toc=toc,
                                   pages=page_index, tables=table_index,
                                   warnings=warnings)
    pack.write_manifest(manifest)
    return manifest
