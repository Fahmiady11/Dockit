"""Execute generated PHP and compare its render against the source page.

This is what separates generated code from working code. It is conditional:
TCPDF and FPDF are not bundled, so without --lib-path it reports and skips.
"""

import subprocess
from pathlib import Path

from .. import backends
from ..ingest import raster

SIMILARITY_THRESHOLD = 0.85


def page_similarity(image_a, image_b) -> float:
    """Mean per-pixel agreement of two grayscale renders, 0.0-1.0."""
    from PIL import ImageChops, ImageOps

    left = ImageOps.grayscale(image_a)
    right = ImageOps.grayscale(image_b)
    if left.size != right.size:
        right = right.resize(left.size)
    diff = ImageChops.difference(left, right)
    histogram = diff.histogram()
    total = sum(histogram)
    if not total:
        return 1.0
    mean = sum(value * count for value, count in enumerate(histogram)) / total
    return round(1.0 - mean / 255.0, 4)


def verify_generated(php_path, pack, source_pdf, *, pages=None,
                     lib_path=None) -> dict:
    php_path = Path(php_path)
    warnings: list[str] = []

    report = backends.probe()
    if not report["php"]["present"]:
        return {"ran": False, "similarity": None,
                "warnings": ["php is not installed; skipped verification"]}

    source = php_path.read_text(encoding="utf-8")
    required = source.split("require_once ", 1)[-1].split(";", 1)[0].strip()
    # Both generators fall back to a "__DIR__ . '<relative path>'" require
    # -- vendor/autoload.php, the composer layout, for either library --
    # when no --lib-path was given at generation time; a real --lib-path
    # renders as a bare quoted absolute path instead. Treat the __DIR__
    # form as "no library available" unless that relative path genuinely
    # exists next to the generated file.
    if lib_path is None and required.startswith("__DIR__"):
        relative = required.split("'", 1)[-1].rstrip("'").lstrip("/")
        candidate = php_path.parent / relative
        if not candidate.exists():
            return {"ran": False, "similarity": None,
                    "warnings": ["TCPDF/FPDF not found; pass --lib-path "
                                 "<path to the library> to run verification"]}

    done = subprocess.run(["php", str(php_path)], capture_output=True, text=True,
                          cwd=php_path.parent, timeout=120)
    if done.returncode != 0:
        return {"ran": False, "similarity": None,
                "warnings": [f"generated PHP failed: {done.stderr.strip()[:300]}"]}

    produced = php_path.parent / "output.pdf"
    if not produced.is_file():
        return {"ran": False, "similarity": None,
                "warnings": ["generated PHP produced no output.pdf"]}

    if not Path(source_pdf).is_file():
        return {"ran": True, "similarity": None,
                "warnings": [f"source PDF not found: {source_pdf}; "
                             "pass --source explicitly"]}

    scores = []
    # The generated PHP only contains the pages `build_ir` was given, so
    # the replica's page 1 is the FIRST requested source page, not source
    # page 1. Pairing them by number compared page 3 against a replica
    # page 3 that does not exist.
    requested = pages or [p["n"] for p in pack.manifest()["pages_index"]]
    for index, n in enumerate(requested, start=1):
        try:
            original = raster.render_page_image(source_pdf, n, dpi=100)
            replica = raster.render_page_image(produced, index, dpi=100)
        except Exception as exc:
            warnings.append(f"page {n}: could not render for comparison ({exc})")
            continue
        score = page_similarity(original, replica)
        scores.append(score)
        if score < SIMILARITY_THRESHOLD:
            warnings.append(f"page {n}: similarity {score} below "
                            f"{SIMILARITY_THRESHOLD}; check fonts and spacing")
    return {"ran": True, "similarity": scores, "warnings": warnings}
