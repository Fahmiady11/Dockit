import subprocess

import pytest

from dockit.errors import DockitError
from dockit.ingest import raster
from dockit.ops import compress
from tests import fixtures


def test_rasterize_writes_one_png_per_page(text_pdf, tmp_path):
    out = raster.render_pages(text_pdf, tmp_path / "png", dpi=150)
    assert len(out) == 2 and all(p.suffix == ".png" for p in out)


def test_compress_reports_before_and_after(image_pdf, tmp_path):
    report = compress.compress(image_pdf, tmp_path / "small.pdf", target="screen")
    assert report["before"] > 0 and report["after"] > 0
    assert report["ratio"] == round(report["after"] / report["before"], 4)
    assert (tmp_path / "small.pdf").is_file()


def test_compress_keeps_text_selectable(text_pdf, tmp_path):
    out = tmp_path / "small.pdf"
    report = compress.compress(text_pdf, out, target="ebook")
    assert report["text_selectable"] is True
    done = subprocess.run(["pdftotext", str(out), "-"], capture_output=True,
                          text=True, check=True)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in done.stdout


def test_compress_downsamples_oversized_images(image_pdf, tmp_path):
    high = compress.compress(image_pdf, tmp_path / "a.pdf", target="prepress")
    low = compress.compress(image_pdf, tmp_path / "b.pdf", target="screen")
    assert low["after"] <= high["after"]


def test_unknown_target_is_rejected(text_pdf, tmp_path):
    with pytest.raises(DockitError) as caught:
        compress.compress(text_pdf, tmp_path / "x.pdf", target="lossless-magic")
    assert caught.value.code == "BAD_INPUT"
    assert "screen" in caught.value.hint


def test_compress_never_invokes_ghostscript(text_pdf, tmp_path, monkeypatch):
    import subprocess as sp

    real_run = sp.run

    def guard(cmd, *args, **kwargs):
        binary = cmd[0] if isinstance(cmd, (list, tuple)) else str(cmd)
        assert "gs" != str(binary).split("/")[-1], "Ghostscript is AGPL; never call it"
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(sp, "run", guard)
    compress.compress(text_pdf, tmp_path / "x.pdf", target="screen")
