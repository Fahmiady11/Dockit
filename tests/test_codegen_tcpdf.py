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


def test_ir_absolute_mode_places_the_first_line_not_the_first_block(
        text_pdf, tmp_path):
    """Used to assert `ir["format"] == "A4"` and that the first op carried
    the first BLOCK's coordinates. Task 7 removed the top-level "format"
    key and moved absolute mode onto per-run ops built from line geometry
    (see ops.run_ops / ops._line_runs), so the first op's x/y now come
    from the first LINE in page_lines, not the first block's bbox."""
    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    ir = common.build_ir(pack, mode="absolute")
    first = ir["pages"][0]["ops"][0]
    page = ir["pages"][0]
    line = pack.page_lines(1)[0]
    assert "format" not in ir
    assert ir["unit"] == "pt"
    assert {"width", "height", "orient"} <= page.keys()
    assert first["op"] == "run"
    assert first["x"] == line["bbox"][0]
    assert first["y"] == line["bbox"][1]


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
    assert "new TCPDF('P', 'pt', array(" in php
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


def test_tcpdf_absolute_mode_opens_the_real_page_size_and_zero_margins(tmp_path):
    from tests.test_codegen_fpdf import _landscape_pack
    php = tcpdf.generate(common.build_ir(_landscape_pack(tmp_path),
                                         mode="absolute"))
    assert "new TCPDF('L', 'pt', array(935.52, 609.6), true, 'UTF-8', false)" in php
    assert "$pdf->SetMargins(0, 0, 0);" in php
    assert "$pdf->SetAutoPageBreak(false);" in php


def test_tcpdf_absolute_zeroes_its_cell_padding_and_restores_it_for_a_grid(
        tmp_path):
    """TCPDF's constructor runs `setCellPaddings($cpadding, 0, $cpadding, 0)`
    with a tenth of its 1cm page margin, so a left-aligned `Cell` draws its
    text 2.835pt in from the box -- the same inset FPDF's `$cMargin` adds,
    measured at exactly +2.83pt on every run of `tes` against the source's
    own `pdftotext -bbox`. No subclass is needed here: `setCellPaddings` is
    public.

    Top and bottom stay 0 in both calls, which is the shape TCPDF's own
    constructor uses -- a vertical padding would move a cell's text off the
    centre line, and FPDF has no vertical cell padding to match it with.

    Catches: using the one-argument `SetCellPadding`, which would set the
    top and bottom too, and zeroing the grid along with everything else.
    """
    from tests.test_codegen_fpdf import _landscape_pack, _measured_table_pack
    php = tcpdf.generate(common.build_ir(_landscape_pack(tmp_path),
                                         mode="absolute"))
    assert "$pdf->setCellPaddings(0, 0, 0, 0);" in php
    assert php.index("$pdf = new TCPDF") < php.index("setCellPaddings(0")

    grid = tcpdf.generate(common.build_ir(
        _measured_table_pack(tmp_path, name="mt_tc"), mode="absolute"))
    restore = "$pdf->setCellPaddings(2.835, 0, 2.835, 0);"
    assert restore in grid
    assert grid.index(restore) < grid.index("$pdf->SetXY(40.0, 100.0);")
    assert grid.rindex("$pdf->setCellPaddings(0, 0, 0, 0);") > grid.index(restore)


def test_tcpdf_flow_mode_carries_no_padding_call(text_pdf, tmp_path):
    """flow mode is byte-identical by contract; none of the padding work
    may leak into it."""
    ingest(text_pdf, tmp_path / "dp")
    php = tcpdf.generate(common.build_ir(DocPack.open(tmp_path / "dp"),
                                         mode="flow"))
    assert "setCellPaddings" not in php
    assert "SetCellPadding" not in php


def test_tcpdf_flow_mode_preamble_is_unchanged(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    php = tcpdf.generate(common.build_ir(DocPack.open(tmp_path / "dp"),
                                         mode="flow"))
    assert "new TCPDF('P', 'pt', 'A4', true, 'UTF-8', false)" in php
    assert "$pdf->SetMargins(40, 40, 40);" in php
    assert "$pdf->SetAutoPageBreak(true, 40);" in php


def test_php_string_keeps_single_quotes_and_a_raw_newline(tmp_path):
    """A double-quoted escaped form was tried and reverted: flow-mode
    output is contractually byte-identical to the pre-fidelity generator
    (success criterion 5), and flow's `text` ops carry multi-line block
    text straight into MultiCell, so switching quote style for a
    newline-carrying value changed every multi-line block in that frozen
    output. A single-quoted PHP literal can span lines -- a raw newline
    inside one is simply a newline character -- so there is no need to
    escape it."""
    from dockit.codegen import emit
    assert emit.php_string("plain") == "'plain'"
    assert emit.php_string("O'Brien") == "'O\\'Brien'"
    assert emit.php_string("a\nb") == "'a\nb'"
    assert emit.php_string("a\\b") == "'a\\\\b'"


def test_a_multi_line_flow_literal_is_valid_php(tmp_path):
    """The reverted quoting has to actually be valid PHP, not merely match
    an expected string: a single-quoted literal spanning raw newlines is
    legal PHP syntax."""
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "bbox": [1, 2, 3, 4],
                             "role": "body", "text": "line one\nline two",
                             "font": {"name": "helvetica", "size": 10.0},
                             "order": 0}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None}], tables=[]))
    php = tmp_path / "e.php"
    php.write_text(tcpdf.generate(common.build_ir(pack, mode="flow")),
                   encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stdout


def test_tcpdf_re_exports_php_string_for_its_existing_importers(tmp_path):
    from dockit.codegen import emit, tcpdf as tcpdf_module
    assert tcpdf_module.php_string is emit.php_string


def _smart_quote_pack(tmp_path):
    """Same fixture as `test_codegen_fpdf.py`'s -- U+2019, the character
    that mojibakes ONLY in FPDF's output (`Rectorâ€™s`); TCPDF's own UTF-8
    input handling already renders it correctly, and the FPDF-only fix
    (`emit.fpdf_safe`, gated by `emit.page_ops`'s `transliterate` flag and
    `template.py`'s `is_tcpdf`) must never reach here."""
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "AAAA+Calibri", "family": "Calibri", "size": 10.0,
            "bold": False, "italic": False, "color": "#000000"}
    text = "Rector’s Decree"
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "role": "body",
                             "bbox": [40.0, 100.0, 300.0, 114.0],
                             "text": text, "order": 0, "font": font}])
    pack.write_page_lines(1, [{"block": "p0001_b01",
                               "bbox": [40.0, 100.0, 300.0, 114.0],
                               "runs": [{"text": text,
                                         "words": [[40.0, 90.0]],
                                         "font": font}]}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": len(text), "est_tokens": 1, "tables": 0,
                "images": 0, "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))
    return pack


def test_tcpdf_absolute_does_not_transliterate_a_smart_quote(tmp_path):
    """The FPDF-only fix for `Rectorâ€™s` mojibake must not touch TCPDF:
    TCPDF is constructed with 'UTF-8' input encoding and already renders
    U+2019 correctly on its own."""
    php = tcpdf.generate(common.build_ir(_smart_quote_pack(tmp_path),
                                         mode="absolute"))
    assert "Rector’s Decree" in php
    assert "Rector's Decree" not in php


def test_tcpdf_template_does_not_transliterate_a_smart_quote(tmp_path):
    php = tcpdf.generate(common.build_ir(_smart_quote_pack(tmp_path),
                                         mode="template"))
    assert "Rector’s Decree" in php
    assert "Rector's Decree" not in php
