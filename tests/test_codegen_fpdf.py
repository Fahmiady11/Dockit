import subprocess

from PIL import Image

from dockit.codegen import common, verify
from dockit.codegen.fpdf import generate
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def test_generated_fpdf_is_valid_php(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    php = tmp_path / "out.php"
    php.write_text(generate(ir), encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


def test_fpdf_uses_its_own_constructor_and_require(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    php = generate(ir, lib_path="/opt/fpdf/fpdf.php")
    assert "new FPDF('P', 'pt', 'A4')" in php
    assert "require_once '/opt/fpdf/fpdf.php';" in php
    assert fixtures.GROUND_TRUTH["text"]["heading"] in php


def test_fpdf_flow_mode_uses_multicell(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    php = generate(ir)
    assert "MultiCell(" in php and "SetXY(" not in php


def test_similarity_is_one_for_identical_images():
    image = Image.new("L", (60, 60), 128)
    assert verify.page_similarity(image, image.copy()) == 1.0


def test_similarity_falls_for_different_images():
    black = Image.new("L", (60, 60), 0)
    white = Image.new("L", (60, 60), 255)
    assert verify.page_similarity(black, white) < 0.05


def test_similarity_tolerates_a_size_mismatch():
    small = Image.new("L", (30, 40), 200)
    large = Image.new("L", (300, 400), 200)
    assert verify.page_similarity(small, large) > 0.95


def test_verify_reports_skipped_when_no_library_is_available(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    ir = common.build_ir(pack, mode="absolute")
    php = tmp_path / "out.php"
    php.write_text(generate(ir), encoding="utf-8")
    result = verify.verify_generated(php, pack, text_pdf)
    assert result["ran"] is False
    assert any("lib-path" in w for w in result["warnings"])
