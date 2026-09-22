"""docx-layout measured against its source, word by word.

Render with LibreOffice, read the words back with pdfplumber, and compare
each (page, text) that is unique on both sides. The numbers are the
spec's (2026-09-18 §5.1): page count, matched share, mean/95th-percentile
offsets, and the count of wraps the render added.
"""

from __future__ import annotations

import itertools
import math
import os
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

import pdfplumber
from docx import Document

from dockit.convert import run as convert_run
from dockit.docpack import DocPack
from dockit.ingest import ingest

def _soffice_env(work: Path) -> dict[str, str]:
    """An isolated, writable LibreOffice process environment.

    Finding the binary is not enough: restricted runners can expose
    ``soffice`` while preventing it from starting its conversion process.
    A private profile also prevents an unrelated desktop/parallel test
    instance from taking the shared user-profile lock.
    """
    runtime = work / "lo-runtime"
    config = work / "lo-config"
    home = work / "lo-home"
    for directory in (runtime, config, home):
        directory.mkdir(parents=True, exist_ok=True)
    runtime.chmod(0o700)
    return {
        **os.environ,
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(config),
        "XDG_RUNTIME_DIR": str(runtime),
        "SAL_USE_VCLPLUGIN": "svp",
    }


def _soffice_command(executable: str, work: Path, source: Path) -> list[str]:
    profile = (work / "lo-profile").resolve().as_uri()
    return [executable, f"-env:UserInstallation={profile}", "--headless",
            "--convert-to", "pdf", "--outdir", str(work), str(source)]


def _working_soffice() -> str | None:
    """Return a converter only when a real DOCX-to-PDF probe succeeds."""
    executable = shutil.which("soffice") or shutil.which("libreoffice")
    if executable is None:
        return None
    try:
        with tempfile.TemporaryDirectory() as raw_work:
            work = Path(raw_work)
            source = work / "probe.docx"
            document = Document()
            document.add_paragraph("dockit soffice capability probe")
            document.save(source)
            completed = subprocess.run(
                _soffice_command(executable, work, source),
                env=_soffice_env(work), capture_output=True, timeout=30,
                check=False,
            )
            if completed.returncode != 0 or not (work / "probe.pdf").is_file():
                return None
    except (OSError, subprocess.SubprocessError):
        return None
    return executable


SOFFICE = _working_soffice()


def group_lines(words: list[dict]) -> list[list[tuple[str, float]]]:
    """Words (pdfplumber's `extract_words()` dicts) into visual lines, each
    `[(text, x0), ...]` in reading order.

    Clustering and ordering are two different jobs and need two different
    sort keys. Clustering (which words share a line) has to go by
    *unrounded* `top` with a 2pt tolerance: sorting by `round(top)` first,
    as an earlier version did, mixes rounding into the same key as x0, and
    a pair of words whose tops straddle a rounding boundary in the "wrong"
    x order (e.g. left word top=100.51 rounds to 101, right word
    top=100.49 rounds to 100) then sorts the right-hand word first even
    though they're on the same line. Ordering within a line -- who counts
    as its starter -- is by `x0` alone, applied only after membership is
    already fixed.
    """
    lines: list[list[dict]] = []
    current: list[dict] = []
    current_top = None
    for word in sorted(words, key=lambda w: w["top"]):
        if current_top is None or abs(word["top"] - current_top) > 2.0:
            if current:
                lines.append(current)
            current, current_top = [], word["top"]
        current.append(word)
    if current:
        lines.append(current)
    return [[(w["text"], w["x0"]) for w in sorted(line, key=lambda w: w["x0"])]
            for line in lines]


def words_by_page(pdf_path: Path) -> tuple[dict, list, int]:
    """`({(page, text): [(x0, top), ...]}, lines, page count)`; `lines` is
    per page a list of lines from `group_lines`."""
    positions: dict = {}
    lines: list = []
    with pdfplumber.open(str(pdf_path)) as pdf:
        for index, page in enumerate(pdf.pages):
            words = page.extract_words()
            for word in words:
                positions.setdefault((index, word["text"]), []).append((word["x0"], word["top"]))
            lines.append(group_lines(words))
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
    # zip_longest, not zip: a render page beyond the source's page count is
    # exactly the case this metric exists to catch -- a wrap pushed content
    # onto a page the source never had -- so it must not be silently
    # dropped by stopping at the shorter list.
    extra = 0
    for s_page, o_page in itertools.zip_longest(starters(src_lines), starters(out_lines),
                                                 fillvalue={}):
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
    subprocess.run(_soffice_command(SOFFICE, work, docx),
                   env=_soffice_env(work), capture_output=True, check=True,
                   timeout=300)
    rendered = work / f"{pdf.stem}.pdf"
    src, src_lines, pages_source = words_by_page(pdf)
    out, out_lines, pages_out = words_by_page(rendered)
    metrics = compare(src, out, pages_source=pages_source, pages_out=pages_out)
    metrics["extra_wraps"] = extra_wraps(src_lines, out_lines)
    return metrics
