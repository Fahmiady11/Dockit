"""Render each corpus document beside its generated output, for a person.

Deliberately not a test. There is no assertion for "looks right", and a
visual check dressed up as a test either asserts nothing or asserts pixels.
The numbers are the gate; this is the thing you look at when a number moves
and you want to know what it looked like.

EVERY page of every panel is rendered, stacked, and row-aligned so that page
N sits at the same height across all panels. An earlier version showed page 1
only. That is not a smaller version of this sheet, it is a misleading one:
template mode reflows, so its page 1 holds fewer rows than absolute mode's
and the remainder continues onto pages the sheet did not show. Three readers
in a row looked at a one-page `tes6` sheet and concluded the footer rows had
been dropped. They had not been -- both modes carry identical rows, the
template output simply has four pages against absolute's two. A visual layer
exists so a person can judge what a number means; one that reliably produces
a false conclusion is worse than none.
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from dockit.codegen.verify import page_similarity

from . import docx_metrics, pipeline

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "fidelity_report"
DPI = "150"
# The held-out pass bar (spec 2026-09-18 §5.3): page count exact, mean_dy
# under this many points, and no wraps the source didn't have.
PASS_DY_PT = 3.0
# A sheet is looked at, not scrolled forever. Beyond this many pages a panel
# is truncated and SAYS SO in its label, which is the one thing the previous
# silent truncation to page 1 failed to do.
MAX_PAGES = 12
PHP = shutil.which("php") or "/opt/homebrew/bin/php"
PDFTOPPM = shutil.which("pdftoppm") or "/opt/homebrew/bin/pdftoppm"


def _rasterise(pdf, prefix):
    """Every page of `pdf` to `<prefix>-N.png`. Returns the pages in order.

    No `-f 1 -l 1`. The page count comes from what pdftoppm actually wrote,
    never from the IR: the IR's page count and the produced PDF's differ in
    flowing modes, and that difference is the thing this sheet has to show.
    """
    try:
        subprocess.run([PDFTOPPM, "-png", "-r", DPI, "-l", str(MAX_PAGES),
                        str(pdf), str(prefix)], capture_output=True)
    except OSError as exc:
        return [], f"pdftoppm unavailable: {exc}"
    prefix = Path(prefix)
    pages = sorted(
        prefix.parent.glob(f"{prefix.name}-*.png"),
        key=lambda p: int(re.search(r"-(\d+)\.png$", p.name).group(1)))
    return pages, ""


def _page_count(pdf):
    """Pages in the produced PDF, or None. `pdfinfo` first, else pdftoppm."""
    pdfinfo = shutil.which("pdfinfo") or "/opt/homebrew/bin/pdfinfo"
    try:
        out = subprocess.run([pdfinfo, str(pdf)], capture_output=True)
    except OSError:
        return None
    if out.returncode:
        return None
    match = re.search(r"^Pages:\s+(\d+)", out.stdout.decode("utf-8", "replace"),
                      re.MULTILINE)
    return int(match.group(1)) if match else None


def _render(pack_root, target, mode, workdir):
    """Generate, execute and rasterise one mode.

    Returns `(pages, total, note)`: the rendered page images in order, the
    PDF's real page count (which may exceed `len(pages)` -- see MAX_PAGES),
    and a note. `pages` is empty on any failure. Every failure mode here --
    no vendor/, codegen refusing, PHP erroring, pdftoppm missing -- degrades
    to a note the caller prints, never to a traceback: a missing tool must
    cost one panel, not the whole corpus.
    """
    if not (ROOT / "vendor" / "autoload.php").is_file():
        return [], None, "vendor/autoload.php absent (run composer install)"
    directory = Path(workdir) / f"{target}_{mode}"
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "vendor", directory / "vendor", dirs_exist_ok=True)
    # FPDF's generated code requires `__DIR__/fpdf/fpdf.php` -- the layout of
    # a hand-downloaded FPDF, which is what a user of this codegen gets and
    # so what the report should render. Composer puts it under
    # vendor/setasign/fpdf/, so mirror it into place rather than passing
    # --lib-path, which would make the rendered file differ from the shipped
    # one in the one line that decides whether it runs at all.
    if target == "fpdf":
        library = ROOT / "vendor" / "setasign" / "fpdf"
        if not (library / "fpdf.php").is_file():
            return [], None, "vendor/setasign/fpdf/fpdf.php absent"
        shutil.copytree(library, directory / "fpdf", dirs_exist_ok=True)
    images = Path(pack_root) / "images"
    if images.is_dir():
        shutil.copytree(images, directory / "images", dirs_exist_ok=True)
    php = directory / "report.php"
    # Every external command below is wrapped: an absent binary raises
    # FileNotFoundError from subprocess, and a report that dies because php
    # is not installed tells you less than one that prints "php missing"
    # next to the panels it could still draw.
    try:
        generated = subprocess.run(
            [str(ROOT / "bin" / "dockit"), "codegen", str(pack_root),
             "--target", target, "--mode", mode, "-o", str(php)],
            capture_output=True)
    except OSError as exc:
        return [], None, f"dockit unavailable: {exc}"
    if generated.returncode:
        return [], None, f"codegen failed: {_tail(generated.stderr)}"
    try:
        executed = subprocess.run([PHP, php.name], cwd=directory,
                                  capture_output=True)
    except OSError as exc:
        return [], None, f"php unavailable: {exc}"
    if executed.returncode:
        return [], None, f"php failed: {_tail(executed.stderr or executed.stdout)}"
    output = directory / "output.pdf"
    pages, note = _rasterise(output, directory / "page")
    if not pages:
        return [], None, note or "no pages produced"
    return pages, _page_count(output), ""


def _tail(stream, limit=200):
    """The FIRST non-blank line of an error stream, not the last.

    PHP's fatal errors end with "thrown in <file> on line N", which names
    the file and hides the reason; the reason is the first line.
    """
    for line in (stream or b"").decode("utf-8", "replace").splitlines():
        if line.strip():
            return line.strip()[:limit]
    return "(no output)"


def _label(name, shown, total):
    """`TCPDF template (4 pages)`, or `(pages 1-12 of 30)` when truncated."""
    if not total or total == shown:
        return f"{name} ({shown} page{'s' if shown != 1 else ''})"
    return f"{name} (pages 1-{shown} of {total})"


# Sheets are 5000px wide; the default bitmap font is ~11px and unreadable at
# that scale, and the labels are what stop this sheet being misread.
FONTS = ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "/System/Library/Fonts/Supplemental/Arial.ttf",
         "/System/Library/Fonts/Helvetica.ttc",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")


def _font(size):
    for candidate in FONTS:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _sheet(panels, path):
    """Tile panels side by side, one row per page, rows aligned across panels.

    Alignment is the whole point: page N must sit at the same height in every
    column, or a reader comparing row 2 of one panel against row 3 of another
    draws exactly the kind of false conclusion this sheet exists to prevent.
    Each column is scaled by ONE factor (from its first page), so pages within
    a panel keep their relative sizes and a short last page stays short.
    """
    columns = []
    for label, paths in panels:
        images = [Image.open(p).convert("RGB") for p in paths]
        columns.append((label, images))
    target = max(images[0].height for _, images in columns)
    scaled = []
    for label, images in columns:
        factor = target / images[0].height
        scaled.append((label, [
            image.resize((max(1, round(image.width * factor)),
                          max(1, round(image.height * factor))))
            for image in images]))

    rows = max(len(images) for _, images in scaled)
    row_heights = [
        max((images[r].height for _, images in scaled if r < len(images)),
            default=0)
        for r in range(rows)]
    widths = [max(image.width for image in images) for _, images in scaled]

    heading, marker = _font(40), _font(34)
    pad, top, gutter = 14, 64, 90
    canvas = Image.new(
        "RGB",
        (gutter + sum(widths) + pad * (len(scaled) + 1),
         top + sum(row_heights) + pad * (rows + 1)),
        (255, 255, 255))
    draw = ImageDraw.Draw(canvas)

    y = top + pad
    for r, height in enumerate(row_heights):
        draw.text((10, y + 6), f"p{r + 1}", fill=(120, 120, 120), font=marker)
        y += height + pad

    x = gutter + pad
    for (label, images), width in zip(scaled, widths):
        draw.text((x + 4, 14), label, fill=(0, 0, 0), font=heading)
        y = top + pad
        for r, height in enumerate(row_heights):
            if r < len(images):
                canvas.paste(images[r], (x, y))
            else:
                # A panel with fewer pages than its neighbours gets an
                # explicit crossed-out slot, so "this output has no page 3"
                # is a visible statement rather than a gap the eye slides
                # past -- and the diagonals read at any zoom, which the text
                # alone does not on a 5000px sheet.
                box = [x, y, x + width - 1, y + height - 1]
                draw.rectangle(box, outline=(200, 200, 200), width=3)
                draw.line([box[0], box[1], box[2], box[3]],
                          fill=(225, 225, 225), width=3)
                draw.line([box[0], box[3], box[2], box[1]],
                          fill=(225, 225, 225), width=3)
                draw.text((x + width / 2 - 90, y + height / 2 - 20),
                          "(no page)", fill=(150, 150, 150), font=heading)
            y += height + pad
        x += width + pad
    canvas.save(path)


def _document(pdf, tmp):
    """Everything for one document. Returns the lines to print."""
    lines, notes = [], []
    result = pipeline.run(pdf, tmp)
    pack_root = Path(tmp) / f"dp_{pdf.stem}"
    source, note = _rasterise(pdf, Path(tmp) / "src")
    if note:
        notes.append(f"source not rasterised: {note}")
    panels = []
    counts = {}
    if source:
        total = _page_count(pdf)
        panels.append((_label("SOURCE", len(source), total), source))
        counts["source"] = total or len(source)
    similarities = {}
    for target, mode in (("tcpdf", "absolute"), ("tcpdf", "template"),
                         ("fpdf", "absolute")):
        pages, total, note = _render(pack_root, target, mode, tmp)
        if not pages:
            notes.append(f"{target} {mode}: {note}")
            continue
        name = f"{target.upper()} {mode}"
        panels.append((_label(name, len(pages), total), pages))
        counts[f"{target}_{mode}"] = total or len(pages)
        if source:
            # Page 1 against page 1, which is all this number ever was.
            with Image.open(source[0]) as left, Image.open(pages[0]) as right:
                similarities[f"{target}_{mode}"] = round(
                    page_similarity(left, right), 4)
    document_dir = OUT / pipeline.name(pdf)
    document_dir.mkdir(parents=True, exist_ok=True)
    sheet = document_dir / "sheet.png"
    if len(panels) > 1:
        _sheet(panels, sheet)
    lines.append(f"{pipeline.name(pdf)}: {result['metrics']}")
    lines.append(f"  panels: {[label for label, _ in panels] or 'none'}")
    lines.append(f"  pages: {counts or 'none'}")
    if docx_metrics.SOFFICE is not None:
        # A separate subdirectory from `tmp`'s own `dp_<stem>` pack, which
        # pipeline.run already populated above -- reusing that path would
        # have this measurement silently re-ingest over it.
        docx_workdir = Path(tmp) / "docx_layout"
        docx_workdir.mkdir(exist_ok=True)
        docx = docx_metrics.measure(pdf, docx_workdir)
        if docx is not None:
            lines.append(f"  docx-layout: pages {docx['pages']}/{docx['pages_source']} "
                         f"mean_dy {docx['mean_dy']} extra_wraps {docx['extra_wraps']}")
    lines.append("  similarity (page 1 only): "
                 f"{similarities or 'not measured (no php/vendor)'}")
    for note in notes:
        lines.append(f"  note: {note}")
    if result["warnings"]:
        lines.append(f"  warnings: {result['warnings']}")
    lines.append(f"  sheet: {sheet if len(panels) > 1 else 'not written'}")
    return lines


def passes(metrics: dict) -> bool:
    """The held-out pass bar (spec 2026-09-18 §5.3): page count exact, mean_dy
    under PASS_DY_PT, no wraps the source didn't have, and at least one
    word compared. `compare` matches only words UNIQUE on their page and
    reports mean_dy 0.0 over an empty sample: holdout29 (the word "tes"
    22 times, nothing else) passed with `matched 0.0`, a document the
    metric never looked at."""
    return (metrics["pages"] == metrics["pages_source"]
            and metrics["mean_dy"] < PASS_DY_PT
            and metrics["extra_wraps"] == 0
            and metrics["matched"] > 0)


def holdout_table(rows: list[dict]) -> str:
    """One row per held-out document plus a trailing pass-rate line, for a
    person -- this is what Task 12 is judged against, not the gate."""
    header = f"{'document':12} {'pages':>7} {'mean_dx':>8} {'mean_dy':>8} {'p95_dy':>7} {'wraps':>6} {'matched':>8}  pass"
    lines = [header]
    passed = 0
    for row in rows:
        ok = passes(row)
        passed += ok
        lines.append(f"{row['document']:12} {row['pages']:>3}/{row['pages_source']:<3} "
                     f"{row['mean_dx']:8.2f} {row['mean_dy']:8.2f} {row['p95_dy']:7.2f} "
                     f"{row['extra_wraps']:>6} {row['matched']:8.3f}  {'yes' if ok else 'no'}")
    lines.append(f"pass rate: {passed}/{len(rows)} ({round(100 * passed / len(rows)) if rows else 0}%)")
    return "\n".join(lines)


def holdout_main() -> int:
    documents = pipeline.holdout(ROOT)
    if not documents:
        print("no example_holdout/ corpus")
        return 1
    rows = []
    for pdf in documents:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                metrics = docx_metrics.measure(pdf, tmp)
        except Exception as exc:  # noqa: BLE001 -- one document must not blind the report
            print(f"{pipeline.name(pdf)}: FAILED {type(exc).__name__}: {exc}")
            continue
        if metrics is None:
            print("soffice not installed")
            return 1
        rows.append({"document": pipeline.name(pdf), **metrics})
        print(rows[-1], flush=True)
    print(holdout_table(rows))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--holdout", action="store_true",
                        help="measure example_holdout/ through docx-layout instead of the corpus sheet")
    args = parser.parse_args()
    if args.holdout:
        return holdout_main()

    documents = pipeline.corpus(ROOT)
    if not documents:
        print("no corpus found under example_input/ or file_input/")
        return 1
    OUT.mkdir(exist_ok=True)
    failed = []
    for pdf in documents:
        try:
            with tempfile.TemporaryDirectory() as tmp:
                lines = _document(pdf, tmp)
        except Exception:  # noqa: BLE001 -- one bad input must not blind the
            # rest of the corpus: this script exists to be looked at across
            # every document, and stopping at the first failure hides the
            # six behind it.
            failed.append(pipeline.name(pdf))
            lines = [f"{pipeline.name(pdf)}: FAILED",
                     *(f"  {line}" for line in
                       traceback.format_exc().strip().splitlines()[-3:])]
        print("\n".join(lines), flush=True)
    if failed:
        print(f"\n{len(failed)} of {len(documents)} documents failed: "
              f"{', '.join(failed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
