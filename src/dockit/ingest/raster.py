"""The single place pdftoppm is invoked."""

import subprocess
from pathlib import Path

from .. import backends
from ..docpack import page_stem
from ..errors import DockitError


def render_pages(pdf_path, out_dir, *, dpi: int = 200, pages=None,
                 fmt: str = "png") -> list[Path]:
    backends.require("pdftoppm")
    pdf_path, out_dir = Path(pdf_path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    produced: list[Path] = []
    targets = pages if pages else [None]

    for n in targets:
        prefix = out_dir / ("page" if n is None else page_stem(n))
        cmd = ["pdftoppm", "-r", str(dpi), f"-{fmt}"]
        if n is not None:
            cmd += ["-f", str(n), "-l", str(n)]
        cmd += [str(pdf_path), str(prefix)]
        done = subprocess.run(cmd, capture_output=True, text=True)
        if done.returncode != 0:
            raise DockitError("DAMAGED",
                              f"pdftoppm failed on {pdf_path.name}: {done.stderr.strip()}",
                              hint="check the file opens in a PDF reader")
        for path in sorted(out_dir.glob(f"{prefix.name}-*.{fmt}")):
            index = int(path.stem.rsplit("-", 1)[1])
            final = out_dir / f"{page_stem(n if n is not None else index)}.{fmt}"
            path.replace(final)
            produced.append(final)
    return sorted(set(produced))


def render_page_image(pdf_path, n: int, dpi: int = 200):
    """One page as a PIL image, rendered into a temporary directory."""
    import tempfile

    from PIL import Image

    with tempfile.TemporaryDirectory() as tmp:
        paths = render_pages(pdf_path, tmp, dpi=dpi, pages=[n])
        if not paths:
            raise DockitError("NOT_FOUND", f"page {n} did not render")
        with Image.open(paths[0]) as handle:
            return handle.copy()
