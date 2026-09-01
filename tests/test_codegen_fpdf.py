import subprocess

from PIL import Image

from dockit.codegen import common, verify
from dockit.codegen.fpdf import generate
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import fixtures

# Minimal stand-in for a real FPDF library: just enough of the API surface
# that dockit's generated PHP calls to run end-to-end and produce a
# parseable one-page PDF via Output(). Its Output() signature mirrors
# canonical FPDF's documented order, Output($dest, $name), so a test that
# calls it with dockit's generated $pdf->Output('F', ...) call proves the
# corrected argument order actually works against an FPDF-shaped API (not
# just that the string looks right).
FPDF_STUB = """<?php
class FPDF {
    public function __construct($orientation = 'P', $unit = 'pt', $size = 'A4') {}
    public function SetMargins($l, $t, $r) {}
    public function SetAutoPageBreak($auto, $margin = 0) {}
    public function AddPage() {}
    public function SetFont($family, $style = '', $size = 0) {}
    public function SetXY($x, $y) {}
    public function SetX($x) {}
    public function Cell($w, $h = 0, $txt = '', $border = 0, $ln = 0, $align = '') {}
    public function MultiCell($w, $h, $txt, $border = 0, $align = 'J') {}
    public function Ln($h = null) {}

    public function Output($dest = '', $name = '') {
        if ($dest !== 'F' || $name === '') {
            throw new Exception('Output() called with unexpected argument order');
        }
        $pdf = "%PDF-1.4\\n";
        $offsets = [];
        $objects = [
            "1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\\n",
            "2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\\n",
            "3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Resources<<>>>>endobj\\n",
        ];
        foreach ($objects as $obj) {
            $offsets[] = strlen($pdf);
            $pdf .= $obj;
        }
        $xrefStart = strlen($pdf);
        $pdf .= "xref\\n0 4\\n0000000000 65535 f \\n";
        foreach ($offsets as $off) {
            $pdf .= sprintf("%010d 00000 n \\n", $off);
        }
        $pdf .= "trailer<</Size 4/Root 1 0 R>>\\nstartxref\\n$xrefStart\\n%%EOF";
        file_put_contents($name, $pdf);
        return $pdf;
    }
}
"""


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


def test_ir_and_fpdf_output_omit_table_stub_placeholder_text(table_pdf, tmp_path):
    """A "table"-role stub block's placeholder text (see
    ingest/roles.py:make_table_stub_block) must not become a "text" op in
    build_ir, nor leak into the generated FPDF MultiCell() calls -- the
    real table is already emitted as its own "table" op / Cell() calls
    from the manifest/CSV data."""
    ingest(table_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    for page in ir["pages"]:
        for op in page["ops"]:
            if op["op"] == "text":
                assert "-- see tables/" not in op["text"]

    php = generate(ir)
    assert "-- see tables/" not in php
    # The real table content still renders via Cell() calls.
    assert fixtures.GROUND_TRUTH["table"]["header"][0] in php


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


def test_fpdf_output_call_uses_the_dest_then_name_argument_order(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    php = generate(ir)
    assert "$pdf->Output('F', __DIR__ . '/output.pdf');" in php
    assert "$pdf->Output(__DIR__ . '/output.pdf', 'F');" not in php


def test_fpdf_corrected_output_order_writes_output_pdf_via_stub_library(
        text_pdf, tmp_path):
    """Runs generated PHP against a stand-in FPDF whose Output() rejects any
    call that isn't (dest, name), proving the corrected argument order in
    fpdf.py actually works against an FPDF-shaped Output() -- not just that
    the emitted string looks right."""
    lib_dir = tmp_path / "fpdf"
    lib_dir.mkdir()
    lib_path = lib_dir / "fpdf.php"
    lib_path.write_text(FPDF_STUB, encoding="utf-8")

    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    php = tmp_path / "out.php"
    php.write_text(generate(ir, lib_path=str(lib_path)), encoding="utf-8")

    done = subprocess.run(["php", str(php)], capture_output=True, text=True,
                          cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "output.pdf").is_file()


def test_verify_reports_missing_source_pdf_clearly(text_pdf, tmp_path):
    """Reproduces the bug where verify_generated fell back to a recorded
    manifest source that doesn't resolve on disk: it must not silently
    report an empty (but present) similarity list with the real cause
    buried in per-page raster-failure warnings. Uses the FPDF stub so PHP
    execution genuinely succeeds and produces output.pdf, isolating the
    missing-source path from the "no library" / "PHP failed" early-outs."""
    lib_dir = tmp_path / "fpdf"
    lib_dir.mkdir()
    lib_path = lib_dir / "fpdf.php"
    lib_path.write_text(FPDF_STUB, encoding="utf-8")

    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    ir = common.build_ir(pack, mode="absolute")
    php = tmp_path / "out.php"
    php.write_text(generate(ir, lib_path=str(lib_path)), encoding="utf-8")

    missing_source = tmp_path / "does-not-exist.pdf"
    result = verify.verify_generated(php, pack, missing_source)

    assert result["ran"] is True
    assert result["similarity"] is None
    assert len(result["warnings"]) == 1
    assert str(missing_source) in result["warnings"][0]
    assert "not found" in result["warnings"][0]
    assert "pdftoppm" not in result["warnings"][0]
