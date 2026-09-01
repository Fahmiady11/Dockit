import subprocess

import pytest
from pypdf import PdfReader, PdfWriter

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


def test_compress_encrypted_pdf_raises_encrypted(text_pdf, tmp_path):
    writer = PdfWriter()
    for page in PdfReader(str(text_pdf)).pages:
        writer.add_page(page)
    writer.encrypt(user_password="secret", owner_password="ownersecret")
    enc_path = tmp_path / "encrypted.pdf"
    with open(enc_path, "wb") as f:
        writer.write(f)

    with pytest.raises(DockitError) as caught:
        compress.compress(enc_path, tmp_path / "out.pdf", target="screen")
    assert caught.value.code == "ENCRYPTED"


def test_compress_damaged_pdf_raises_damaged(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4\nthis is not a real pdf structure at all" + b"\x00" * 50)

    with pytest.raises(DockitError) as caught:
        compress.compress(bad, tmp_path / "out.pdf", target="screen")
    assert caught.value.code == "DAMAGED"


def test_text_selectable_is_unknown_when_pdftotext_cannot_run(text_pdf, tmp_path,
                                                              monkeypatch):
    """Before the fix `_text_chars` returned 0 on any failure, so
    `0 >= 0 * 0.95` reported text_selectable=True for a check that never
    ran. Unknown must be reported as unknown."""
    def no_pdftotext(cmd, *args, **kwargs):
        if (cmd[0] if isinstance(cmd, (list, tuple)) else str(cmd)) == "pdftotext":
            raise FileNotFoundError("pdftotext")
        return subprocess.run(cmd, *args, **kwargs)

    monkeypatch.setattr(compress.subprocess, "run", no_pdftotext)
    report = compress.compress(text_pdf, tmp_path / "x.pdf", target="screen")
    assert report["text_selectable"] is None


def test_compress_receipt_warns_when_selectability_is_unknown(text_pdf, tmp_path,
                                                              monkeypatch):
    import json

    from dockit import cli

    monkeypatch.setattr(compress, "_text_chars", lambda path: None)
    parser = cli.build_parser()
    args = parser.parse_args(["compress", str(text_pdf), "-o",
                              str(tmp_path / "x.pdf")])
    emitted = {}
    monkeypatch.setattr(cli.receipt, "emit",
                        lambda *a, **k: emitted.update(k) or {})
    cli._cmd_compress(args)
    assert emitted["stats"]["text_selectable"] is None
    assert any("could not verify" in w for w in emitted["warnings"])
    json.dumps(emitted["stats"])  # null survives the JSON round trip


def test_rasterize_negative_dpi_is_rejected(text_pdf, tmp_path):
    from dockit import cli

    parser = cli.build_parser()
    args = parser.parse_args(["rasterize", str(text_pdf), "-o", str(tmp_path / "png"),
                              "--dpi", "-50"])
    with pytest.raises(DockitError) as caught:
        cli._cmd_rasterize(args)
    assert caught.value.code == "BAD_INPUT"
    assert "-50" in caught.value.message
