import subprocess

from dockit.codegen import common, fonts, tcpdf
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures


def test_font_mapping_covers_the_core_families():
    assert fonts.map_font({"name": "ABCDEF+Helvetica-Bold"}) == (
        "helvetica", "B", None)
    assert fonts.map_font({"name": "Times-BoldItalic"}) == ("times", "BI", None)
    assert fonts.map_font({"name": "Courier"}) == ("courier", "", None)
    assert fonts.map_font({"name": "Wingdings-Nonsense"}) == (
        "helvetica", "", "Wingdings-Nonsense -> helvetica (core-font fallback)")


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


def test_ir_and_tcpdf_output_omit_table_stub_placeholder_text(table_pdf, tmp_path):
    """Same as fpdf's equivalent test: a "table"-role stub block's
    placeholder text (see ingest/roles.py:make_table_stub_block) must not
    become a "text" op in build_ir, nor leak into the generated TCPDF
    MultiCell() calls -- the real table is already emitted as its own
    "table" op / Cell() calls from the manifest/CSV data."""
    ingest(table_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    for page in ir["pages"]:
        for op in page["ops"]:
            if op["op"] == "text":
                assert "-- see tables/" not in op["text"]

    php = tcpdf.generate(ir)
    assert "-- see tables/" not in php
    assert fixtures.GROUND_TRUTH["table"]["header"][0] in php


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
