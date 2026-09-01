"""Detect which backends are available and what their absence costs."""

import copy
import importlib
import shutil
import subprocess

_probe_cache: dict[str, dict] | None = None

_PY = {
    "pypdf":      ("split, merge, insert, page metadata", "uv sync"),
    "pdfplumber": ("text layer, block layout, tables",     "uv sync"),
    "pikepdf":    ("repair, compression",                  "uv sync"),
    "PIL":        ("image handling, deskew, visual diff",  "uv sync"),
    "pytesseract":("OCR of scanned pages",                 "uv sync"),
    "docx":       ("Word output",                          "uv sync"),
    "fpdf":       ("test fixtures, PDF assembly",          "uv sync"),
    "dateutil":   ("date field coercion",                  "uv sync"),
}

_BIN = {
    "tesseract": ("OCR engine", "sudo apt install tesseract-ocr tesseract-ocr-ind"),
    "pdftoppm":  ("page rasterization", "sudo apt install poppler-utils"),
    "pdftotext": ("text-selectability check after compression",
                  "sudo apt install poppler-utils"),
    "php":       ("verification of generated TCPDF/FPDF code", "sudo apt install php-cli"),
}


def _py_version(module_name: str) -> str | None:
    try:
        module = importlib.import_module(module_name)
    except Exception:
        return None
    return getattr(module, "__version__", "unknown")


def _bin_version(name: str) -> str | None:
    if shutil.which(name) is None:
        return None
    try:
        done = subprocess.run([name, "--version"], capture_output=True,
                              text=True, timeout=10)
    except Exception:
        return "unknown"
    return ((done.stdout or done.stderr).strip().splitlines() or ["unknown"])[0]


def reset_probe_cache() -> None:
    """Clear the cached probe result. Used for testing."""
    global _probe_cache
    _probe_cache = None


def probe() -> dict[str, dict]:
    global _probe_cache
    if _probe_cache is not None:
        return copy.deepcopy(_probe_cache)

    report: dict[str, dict] = {}
    for name, (provides, install) in _PY.items():
        version = _py_version(name)
        report[name] = {"present": version is not None, "version": version,
                        "provides": provides, "install": install}
    for name, (provides, install) in _BIN.items():
        version = _bin_version(name)
        report[name] = {"present": version is not None, "version": version,
                        "provides": provides, "install": install}
    _probe_cache = report
    return copy.deepcopy(_probe_cache)


def require(*names: str) -> None:
    """Raise a MISSING_BACKEND error naming everything absent."""
    from .errors import DockitError

    report = probe()
    missing = [n for n in names if not report.get(n, {}).get("present")]
    if missing:
        installs = sorted({report[n]["install"] for n in missing})
        raise DockitError(
            "MISSING_BACKEND",
            f"missing backend(s): {', '.join(missing)}",
            hint=" ; ".join(installs) + " ; then rerun `dockit doctor`",
        )
