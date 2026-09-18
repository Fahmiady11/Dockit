"""docx-layout measured against its source, word by word.

Render with LibreOffice, read the words back with pdfplumber, and compare
each (page, text) that is unique on both sides. The numbers are the
spec's (2026-09-18 §5.1): page count, matched share, mean/95th-percentile
offsets, and the count of wraps the render added.
"""

from __future__ import annotations

import math
import shutil
import statistics
import subprocess
from pathlib import Path

import pdfplumber

from dockit.convert import run as convert_run
from dockit.docpack import DocPack
from dockit.ingest import ingest

SOFFICE = shutil.which("soffice") or shutil.which("libreoffice")


def words_by_page(pdf_path: Path) -> tuple[dict, list, int]:
    """`({(page, text): [(x0, top), ...]}, lines, page count)`; `lines` is
    per page a list of lines, each `[(text, x0), ...]` in reading order,
    grouped by `top` within 2pt."""
    positions: dict = {}
    lines: list = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for index, page in enumerate(pdf.pages):
            page_lines: list = []
            current: list = []
            current_top = None
            for word in sorted(page.extract_words(), key=lambda w: (round(w["top"]), w["x0"])):
                positions.setdefault((index, word["text"]), []).append((word["x0"], word["top"]))
                if current_top is None or abs(word["top"] - current_top) > 2.0:
                    if current:
                        page_lines.append(current)
                    current, current_top = [], word["top"]
                current.append((word["text"], word["x0"]))
            if current:
                page_lines.append(current)
            lines.append(page_lines)
        return positions, lines, len(pdf.pages)


def compare(src: dict, out: dict, *, pages_source: int, pages_out: int) -> dict:
    dx, dy = [], []
    for key, positions in src.items():
        if len(positions) != 1 or len(out.get(key, [])) != 1:
            continue
        (sx, sy), (ox, oy) = positions[0], out[key][0]
        dx.append(abs(ox - sx))
        dy.append(abs(oy - sy))
    unique = sum(1 for p in src.values() if len(p) == 1)
    matched = len(dx) / unique if unique else 0.0
    # Nearest-rank, not linear interpolation: for dy=[2, 30] the 95th
    # percentile is the worst offset in a two-word sample (30), not a point
    # 95% of the way between them (2.0). `int(0.95 * (n - 1))` computes the
    # latter and rounds down to index 0 for n=2, reporting the SMALLER
    # offset as the "95th percentile" -- backwards for a metric whose job
    # is to surface the tail. `ceil(0.95 * n) - 1` is the standard
    # nearest-rank index and lands on 30 here, as this metric's own test
    # (test_words_are_compared_by_page_and_text) requires.
    index = min(len(dy) - 1, math.ceil(0.95 * len(dy)) - 1) if dy else 0
    return {
        "pages_source": pages_source,
        "pages": pages_out,
        "matched": round(matched, 3),
        "mean_dx": round(statistics.mean(dx), 2) if dx else 0.0,
        "mean_dy": round(statistics.mean(dy), 2) if dy else 0.0,
        "p95_dy": round(sorted(dy)[index], 2) if dy else 0.0,
    }


def extra_wraps(src_lines, out_lines) -> int:
    """Words that begin a line in the render but not in the source, per
    page in order: the render's line starters minus the source's."""
    def starters(pages):
        out = []
        for page in pages:
            counts: dict = {}
            for line in page:
                if line:
                    counts[line[0][0]] = counts.get(line[0][0], 0) + 1
            out.append(counts)
        return out
    extra = 0
    for s_page, o_page in zip(starters(src_lines), starters(out_lines)):
        for text, count in o_page.items():
            extra += max(0, count - s_page.get(text, 0))
    return extra


def measure(pdf: Path, workdir) -> dict | None:
    if SOFFICE is None:
        return None
    pdf = Path(pdf)
    work = Path(workdir)
    pack_root = work / f"dp_{pdf.stem}"
    ingest(pdf, pack_root)
    docx = convert_run(DocPack.open(pack_root), "docx-layout", work / f"{pdf.stem}.docx")
    subprocess.run([SOFFICE, "--headless", "--convert-to", "pdf", "--outdir", str(work), str(docx)],
                   capture_output=True, check=True, timeout=300)
    rendered = work / f"{pdf.stem}.pdf"
    src, src_lines, pages_source = words_by_page(pdf)
    out, out_lines, pages_out = words_by_page(rendered)
    metrics = compare(src, out, pages_source=pages_source, pages_out=pages_out)
    metrics["extra_wraps"] = extra_wraps(src_lines, out_lines)
    return metrics
