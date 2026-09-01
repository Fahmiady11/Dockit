import subprocess

from dockit.codegen import common, fonts, tcpdf
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def test_font_mapping_covers_the_core_families():
    assert fonts.map_font("ABCDEF+Helvetica-Bold") == ("helvetica", "B")
    assert fonts.map_font("Times-BoldItalic") == ("times", "BI")
    assert fonts.map_font("Courier") == ("courier", "")
    assert fonts.map_font("Wingdings-Nonsense") == ("helvetica", "")


def test_ir_absolute_mode_keeps_block_coordinates(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    ir = common.build_ir(pack, mode="absolute")
    first = ir["pages"][0]["ops"][0]
    block = pack.page_blocks(1)[0]
    assert ir["unit"] == "pt" and ir["format"] == "A4"
    assert first["x"] == block["bbox"][0]
    assert first["y"] == block["bbox"][1]


def test_ir_flow_mode_drops_coordinates(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    assert all(op.get("x") is None for op in ir["pages"][0]["ops"])


def test_generated_tcpdf_is_syntactically_valid_php(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    php = tmp_path / "out.php"
    php.write_text(tcpdf.generate(ir), encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


def test_generated_tcpdf_contains_the_document_text(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    php = tcpdf.generate(ir)
    assert fixtures.GROUND_TRUTH["text"]["heading"] in php
    assert "new TCPDF('P', 'pt', 'A4'" in php
    assert "SetXY(" in php


def test_flow_mode_emits_multicell_not_setxy(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    php = tcpdf.generate(ir)
    assert "MultiCell(" in php and "SetXY(" not in php


def test_php_string_escaping_is_safe(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    nasty = "O'Brien \\ \"quoted\" $var"
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "bbox": [1, 2, 3, 4],
                             "role": "body", "text": nasty,
                             "font": {"name": "helvetica", "size": 10.0},
                             "order": 0}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None}], tables=[]))
    php = tmp_path / "e.php"
    php.write_text(tcpdf.generate(common.build_ir(pack, mode="absolute")),
                   encoding="utf-8")
    assert subprocess.run(["php", "-l", str(php)],
                          capture_output=True).returncode == 0
