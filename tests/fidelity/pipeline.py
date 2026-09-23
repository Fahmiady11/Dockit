"""Take a document through ingest and reduce it to metrics.

Separate from `metrics` because this half does all the I/O -- reading the
corpus, ingesting, building the IR -- and none of the arithmetic.
"""

from pathlib import Path

from dockit.codegen import common
from dockit.docpack import DocPack
from dockit.ingest import ingest

from . import metrics

# Simplest document to hardest, which is the order these are read in. A
# name not listed still runs, after these, alphabetically: adding a PDF to
# the corpus must not require editing this file.
KNOWN_ORDER = ("tes4", "tes3", "tes")


def corpus(root=None) -> list[Path]:
    """The PDFs to measure, in reading order.

    `example_input/` is the corpus directory; `file_input/` is where the
    documents live until it exists. Only `*.pdf` -- `file_input/` also
    holds a .jpg, and handing that to ingest would fail the whole run on a
    file that was never part of the corpus.
    """
    root = Path(root or ".")
    for name in ("example_input", "file_input"):
        directory = root / name
        if directory.is_dir():
            # Subdirectories too: a later batch of documents lives in
            # its own folder (`example_input/gelombang2/`) and is as
            # much the corpus as the first.
            found = sorted(directory.rglob("*.pdf"))
            if found:
                break
    else:
        return []

    def key(path: Path):
        stem = path.stem
        if stem in KNOWN_ORDER:
            return (0, KNOWN_ORDER.index(stem), "")
        return (1, 0, stem)

    return sorted(found, key=key)


def name(pdf) -> str:
    """The document's name for baselines, ids and report folders: its
    path under the corpus directory with `/` as `__`, so `tes4.pdf`
    stays `tes4` and `gelombang2/example1.pdf` is `gelombang2__example1`
    -- a later batch may reuse an earlier one's file names, and two
    documents cannot share one baseline."""
    pdf = Path(pdf)
    parts = pdf.with_suffix("").parts
    for marker in ("example_input", "file_input", "example_holdout"):
        if marker in parts:
            index = len(parts) - 1 - parts[::-1].index(marker)
            return "__".join(parts[index + 1:])
    return pdf.stem


def holdout(root=None) -> list[Path]:
    """The held-out PDFs under `example_holdout/`, sorted. Measured, never
    used to motivate a fix -- spec 2026-09-18 §5.3."""
    directory = Path(root or ".") / "example_holdout"
    return sorted(directory.glob("*.pdf")) if directory.is_dir() else []


def run(pdf: Path, workdir) -> dict:
    """Ingest `pdf` under `workdir` and return its metrics.

    Measured on the ABSOLUTE-mode IR: it is the replica path, the one whose
    geometry is supposed to match the source, so it is where a geometric
    defect shows up undiluted by a flowing layout's own decisions.
    """
    pdf = Path(pdf)
    pack_root = Path(workdir) / f"dp_{pdf.stem}"
    ingest(pdf, pack_root)
    ir = common.build_ir(DocPack.open(pack_root), mode="absolute")
    return {"document": name(pdf),
            "metrics": metrics.collect(ir),
            "warnings": list(ir.get("warnings") or [])}
