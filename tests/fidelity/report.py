"""Render each corpus document beside its generated output, for a person.

Deliberately not a test. There is no assertion for "looks right", and a
visual check dressed up as a test either asserts nothing or asserts pixels.
The numbers are the gate; this is the thing you look at when a number moves
and you want to know what it looked like.
"""

import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

from PIL import Image, ImageDraw

from dockit.codegen.verify import page_similarity

from . import pipeline

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "fidelity_report"
DPI = "150"
PHP = shutil.which("php") or "/opt/homebrew/bin/php"
PDFTOPPM = shutil.which("pdftoppm") or "/opt/homebrew/bin/pdftoppm"


def _render(pack_root, target, mode, workdir):
    """Generate, execute and rasterise one mode. `None` if a tool is absent.

    Returns `(image_path_or_None, note)`. Every failure mode here -- no
    vendor/, codegen refusing, PHP erroring, pdftoppm missing -- degrades to
    a note the caller prints, never to a traceback: a missing tool must cost
    one panel, not the whole corpus.
    """
    if not (ROOT / "vendor" / "autoload.php").is_file():
        return None, "vendor/autoload.php absent (run composer install)"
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
            return None, "vendor/setasign/fpdf/fpdf.php absent"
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
        return None, f"dockit unavailable: {exc}"
    if generated.returncode:
        return None, f"codegen failed: {_tail(generated.stderr)}"
    try:
        executed = subprocess.run([PHP, php.name], cwd=directory,
                                  capture_output=True)
    except OSError as exc:
        return None, f"php unavailable: {exc}"
    if executed.returncode:
        return None, f"php failed: {_tail(executed.stderr or executed.stdout)}"
    try:
        subprocess.run([PDFTOPPM, "-png", "-r", DPI, "-f", "1", "-l", "1",
                        str(directory / "output.pdf"), str(directory / "page")],
                       capture_output=True)
    except OSError as exc:
        return None, f"pdftoppm unavailable: {exc}"
    rendered = directory / "page-1.png"
    if rendered.is_file():
        return rendered, ""
    return None, "no page-1.png produced"


def _tail(stream, limit=200):
    """The FIRST non-blank line of an error stream, not the last.

    PHP's fatal errors end with "thrown in <file> on line N", which names
    the file and hides the reason; the reason is the first line.
    """
    for line in (stream or b"").decode("utf-8", "replace").splitlines():
        if line.strip():
            return line.strip()[:limit]
    return "(no output)"


def _sheet(panels, path):
    images = [(label, Image.open(p).convert("RGB")) for label, p in panels]
    height = max(image.height for _, image in images)
    images = [(label, image.resize(
        (int(image.width * height / image.height), height)))
        for label, image in images]
    pad, top = 14, 30
    canvas = Image.new(
        "RGB", (sum(i.width for _, i in images) + pad * (len(images) + 1),
                height + top + pad), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    x = pad
    for label, image in images:
        canvas.paste(image, (x, top))
        draw.text((x + 4, 10), label, fill=(0, 0, 0))
        x += image.width + pad
    canvas.save(path)


def _document(pdf, tmp):
    """Everything for one document. Returns the lines to print."""
    lines, notes = [], []
    result = pipeline.run(pdf, tmp)
    pack_root = Path(tmp) / f"dp_{pdf.stem}"
    try:
        subprocess.run([PDFTOPPM, "-png", "-r", DPI, "-f", "1", "-l", "1",
                        str(pdf), str(Path(tmp) / "src")], capture_output=True)
    except OSError as exc:
        notes.append(f"source not rasterised: {exc}")
    source = Path(tmp) / "src-1.png"
    panels = [("SOURCE", source)] if source.is_file() else []
    similarities = {}
    for target, mode in (("tcpdf", "absolute"), ("tcpdf", "template"),
                         ("fpdf", "absolute")):
        rendered, note = _render(pack_root, target, mode, tmp)
        if not rendered:
            notes.append(f"{target} {mode}: {note}")
            continue
        panels.append((f"{target.upper()} {mode}", rendered))
        if source.is_file():
            with Image.open(source) as left, Image.open(rendered) as right:
                similarities[f"{target}_{mode}"] = round(
                    page_similarity(left, right), 4)
    document_dir = OUT / pdf.stem
    document_dir.mkdir(parents=True, exist_ok=True)
    sheet = document_dir / "sheet.png"
    if len(panels) > 1:
        _sheet(panels, sheet)
    lines.append(f"{pdf.stem}: {result['metrics']}")
    lines.append(f"  panels: {[label for label, _ in panels] or 'none'}")
    lines.append(
        f"  similarity: {similarities or 'not measured (no php/vendor)'}")
    for note in notes:
        lines.append(f"  note: {note}")
    if result["warnings"]:
        lines.append(f"  warnings: {result['warnings']}")
    lines.append(f"  sheet: {sheet if len(panels) > 1 else 'not written'}")
    return lines


def main() -> int:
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
            failed.append(pdf.stem)
            lines = [f"{pdf.stem}: FAILED",
                     *(f"  {line}" for line in
                       traceback.format_exc().strip().splitlines()[-3:])]
        print("\n".join(lines), flush=True)
    if failed:
        print(f"\n{len(failed)} of {len(documents)} documents failed: "
              f"{', '.join(failed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
