"""Compare two PDFs and report only what changed.

Text differences come from difflib on extracted page text; visual differences
come from a per-page render comparison (reusing codegen.verify.page_similarity,
the same pixel-agreement metric Task 15 built for generated-PHP verification).
A side-by-side image is written for a changed page and for no other, which is
what keeps the agent's reading cheap.
"""

import difflib
import json
from pathlib import Path

from .. import backends
from ..docpack import page_stem
from ..errors import DockitError

MODES = ("text", "visual", "text+visual")
DEFAULT_THRESHOLD = 0.995
MAX_DIFF_LINES = 40

# `stats["changed"]` in the CLI receipt is a *sample* of this many page
# numbers, not the full list -- `report.json` always holds every changed
# page. A few hundred entries is plenty for an agent to see the shape of
# the diff while leaving comfortable margin under receipt.MAX_BYTES even
# for pathologically large documents (see _cmd_compare in cli.py).
MAX_CHANGED_SAMPLE = 300


def _page_text(reader, index: int) -> str:
    try:
        return (reader.pages[index].extract_text() or "").strip()
    except Exception:
        return ""


def _side_by_side(left, right, out_path: Path) -> None:
    from PIL import Image

    height = max(left.height, right.height)
    canvas = Image.new("RGB", (left.width + right.width + 8, height), "white")
    canvas.paste(left.convert("RGB"), (0, 0))
    canvas.paste(right.convert("RGB"), (left.width + 8, 0))
    canvas.save(out_path)


def compare(a, b, out_dir, *, mode: str = "text+visual",
            threshold: float = DEFAULT_THRESHOLD) -> dict:
    if mode not in MODES:
        raise DockitError("BAD_INPUT", f"unknown compare mode: {mode}",
                          hint=f"use one of {', '.join(MODES)}")
    backends.require("pypdf")
    from pypdf import PdfReader

    a, b, out_dir = Path(a), Path(b), Path(out_dir)
    for path in (a, b):
        if not path.is_file():
            raise DockitError("NOT_FOUND", f"no such file: {path}")
    try:
        left_reader, right_reader = PdfReader(str(a)), PdfReader(str(b))
        left_count, right_count = len(left_reader.pages), len(right_reader.pages)
    except Exception as exc:
        raise DockitError("DAMAGED", f"could not open {a.name} or {b.name}: {exc}",
                          hint="check both files open in a PDF reader") from exc
    out_dir.mkdir(parents=True, exist_ok=True)

    total = max(left_count, right_count)

    changed, details = [], []
    for n in range(1, total + 1):
        detail: dict = {"page": n}
        in_left, in_right = n <= left_count, n <= right_count
        if not (in_left and in_right):
            detail["only_in"] = a.name if in_left else b.name
            details.append(detail)
            changed.append(n)
            continue

        left_text = _page_text(left_reader, n - 1)
        right_text = _page_text(right_reader, n - 1)
        page_changed = False

        if mode in ("text", "text+visual") and left_text != right_text:
            diff = list(difflib.unified_diff(
                left_text.splitlines(), right_text.splitlines(),
                fromfile=f"{a.name}:p{n}", tofile=f"{b.name}:p{n}", lineterm=""))
            detail["text_diff"] = diff[:MAX_DIFF_LINES]
            if len(diff) > MAX_DIFF_LINES:
                detail["text_diff_truncated"] = True
            page_changed = True

        if mode in ("visual", "text+visual"):
            from ..codegen.verify import page_similarity
            from ..ingest import raster

            try:
                left_image = raster.render_page_image(a, n, dpi=100)
                right_image = raster.render_page_image(b, n, dpi=100)
            except DockitError as err:
                # cra final-review I1: a page that could not be rasterised is never
                # left out of the report (a caller would read it as passed)
                left_image = right_image = None
                detail["error"] = err.code
                page_changed = True
            if left_image is not None:
                similarity = page_similarity(left_image, right_image)
                detail["similarity"] = similarity
                if similarity < threshold:
                    page_changed = True
                if page_changed:
                    image_path = out_dir / f"p{page_stem(n)}_side.png"
                    _side_by_side(left_image, right_image, image_path)
                    detail["image"] = str(image_path)

        if page_changed:
            changed.append(n)
            details.append(detail)

    report = {"a": str(a), "b": str(b), "mode": mode, "pages": total,
              "changed": changed, "details": details}
    (out_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report
