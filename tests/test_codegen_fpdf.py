import subprocess
from pathlib import Path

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
    // Real FPDF sets this in its constructor and keeps it protected; the
    // generated absolute-mode subclass reaches it, so the stand-in has to
    // have it or that subclass writes a dynamic property instead.
    protected $cMargin = 2.835;
    public function __construct($orientation = 'P', $unit = 'pt', $size = 'A4') {}
    public function SetMargins($l, $t, $r) {}
    public function SetAutoPageBreak($auto, $margin = 0) {}
    public function AddPage($orientation = '', $size = '') {}
    public function SetFont($family, $style = '', $size = 0) {}
    public function SetXY($x, $y) {}
    public function SetX($x) {}
    public function Cell($w, $h = 0, $txt = '', $border = 0, $ln = 0, $align = '') {}
    public function MultiCell($w, $h, $txt, $border = 0, $align = 'J') {}
    public function Ln($h = null) {}
    public function SetTextColor($r, $g = -1, $b = -1) {}
    public function SetFillColor($r, $g = -1, $b = -1) {}
    public function SetDrawColor($r, $g = -1, $b = -1) {}
    public function SetLineWidth($w) {}
    public function Line($x1, $y1, $x2, $y2) {}
    public function Rect($x, $y, $w, $h, $style = '') {}
    public function Image($file, $x = null, $y = null, $w = 0, $h = 0) {}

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


def _landscape_pack(tmp_path):
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "AAAA+Times", "family": "Times", "size": 12.0,
            "bold": True, "italic": False, "color": "#ff0000"}
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "role": "body",
                             "bbox": [40.0, 100.0, 300.0, 114.0],
                             "text": "hello", "order": 0, "font": font}])
    pack.write_page_lines(1, [{"block": "p0001_b01",
                               "bbox": [40.0, 100.0, 300.0, 114.0],
                               "runs": [{"text": "hello",
                                         "words": [[40.0, 90.0]],
                                         "font": font}]}])
    pack.write_page_graphics(1, {
        "rules": [{"bbox": [40.0, 200.0, 500.0, 201.0], "width": 1.42,
                   "dir": "h"}],
        "boxes": [{"bbox": [10.0, 300.0, 200.0, 340.0], "width": 0.5,
                   "stroke": True, "fill": "#eeeeee"}]})
    pack.write_page_images(1, [{"name": "p0001_i01.png", "src": "image",
                                "bbox": [71.0, 400.0, 191.0, 460.0]}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 1,
                "heading": None, "ocr_conf": None,
                "width": 935.52, "height": 609.6}],
        tables=[]))
    return pack


def test_absolute_mode_opens_the_real_page_size(tmp_path):
    """Defect 1 + 2: a hardcoded portrait A4 with 40pt margins and auto
    page break, under coordinates that are already page-absolute."""
    ir = common.build_ir(_landscape_pack(tmp_path), mode="absolute")
    php = generate(ir)
    assert "new DockitFPDF('L', 'pt', array(935.52, 609.6))" in php
    assert "$pdf->SetMargins(0, 0, 0);" in php
    assert "$pdf->SetAutoPageBreak(false);" in php
    assert "SetMargins(40, 40, 40)" not in php


def test_flow_mode_preamble_is_unchanged(text_pdf, tmp_path):
    """flow mode is the template seed and must stay byte-identical."""
    ingest(text_pdf, tmp_path / "dp")
    php = generate(common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow"))
    assert "new FPDF('P', 'pt', 'A4')" in php
    assert "$pdf->SetMargins(40, 40, 40);" in php
    assert "$pdf->SetAutoPageBreak(true, 40);" in php


def test_absolute_mode_emits_run_colour_rules_boxes_and_images(tmp_path):
    php = generate(common.build_ir(_landscape_pack(tmp_path), mode="absolute"))
    assert "$pdf->SetTextColor(255, 0, 0);" in php
    assert "$pdf->SetXY(40.0, 100.0);" in php
    assert "$pdf->Cell(50.0, 14.0, 'hello', 0, 0, 'L');" in php
    assert "$pdf->SetLineWidth(1.42);" in php
    assert "$pdf->Line(40.0, 200.0, 500.0, 200.0);" in php
    assert "$pdf->SetFillColor(238, 238, 238);" in php
    assert "$pdf->Rect(10.0, 300.0, 190.0, 40.0, 'DF');" in php
    assert ("$pdf->Image(__DIR__ . '/images/p0001_i01.png', "
            "71.0, 400.0, 120.0, 60.0);") in php


def test_absolute_mode_sets_a_repeated_font_and_colour_only_once(tmp_path):
    """Generated source has to stay readable; re-stating an unchanged
    SetFont before every Cell triples its length."""
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "AAAA+Times", "family": "Times", "size": 12.0,
            "bold": False, "italic": False, "color": "#000000"}
    pack.write_page(1, "", [{"id": "p0001_b01", "page": 1, "role": "body",
                             "bbox": [40.0, 100.0, 300.0, 200.0],
                             "text": "a", "order": 0, "font": font}])
    pack.write_page_lines(1, [
        {"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
         "runs": [{"text": "a", "words": [[40.0, 60.0]], "font": font}]},
        {"block": "p0001_b01", "bbox": [40.0, 120.0, 300.0, 134.0],
         "runs": [{"text": "b", "words": [[40.0, 60.0]], "font": font}]}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 2, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))
    php = generate(common.build_ir(pack, mode="absolute"))
    assert php.count("SetFont('times'") == 1
    assert php.count("SetTextColor(0, 0, 0)") == 1


def test_absolute_mode_generated_php_has_no_newline_inside_a_cell(
        text_pdf, tmp_path):
    """Success criterion 2. Neither library honours \\n inside Cell."""
    ingest(text_pdf, tmp_path / "dp")
    php = generate(common.build_ir(DocPack.open(tmp_path / "dp"),
                                   mode="absolute"))
    for line in php.splitlines():
        assert not (line.strip().startswith("$pdf->Cell(") and "\\n" in line)


def test_absolute_mode_php_lints(text_pdf, tmp_path):
    ingest(text_pdf, tmp_path / "dp")
    php = tmp_path / "out.php"
    php.write_text(generate(common.build_ir(DocPack.open(tmp_path / "dp"),
                                            mode="absolute")),
                   encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stdout


def test_absolute_mode_lints_for_a_document_with_a_table(table_pdf, tmp_path):
    """This is the test that would have caught the null-font crash:
    absolute mode over a real ingested table was previously unexercised
    -- test_absolute_mode_php_lints uses text_pdf, which has no tables, so
    the entire absolute table path (ops._measured_table) was only ever
    exercised against hand-built packs."""
    ingest(table_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    php = tmp_path / "out.php"
    php.write_text(generate(ir), encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stdout


def test_absolute_mode_emits_a_real_tables_grid(table_pdf, tmp_path):
    """table_pdf's ingest writes a genuine `role == "table"` stub block, so
    the duplication guard in common._absolute_ops must not suppress this
    table's op: the generated PHP must still contain its Cell() grid."""
    ingest(table_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    assert not any("table skipped to avoid duplication" in warning
                  for warning in ir["warnings"])
    php = tmp_path / "out.php"
    php.write_text(generate(ir), encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stdout
    text = php.read_text(encoding="utf-8")
    assert fixtures.GROUND_TRUTH["table"]["header"][0] in text
    assert "->Cell(" in text


def _measured_table_pack(tmp_path, name="mt"):
    """A hand-built pack whose table rows are 20pt tall but pitched 40pt
    apart -- the real-world shape (row height smaller than row pitch)
    that made F1's cumulative-Ln() drift possible."""
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", [])
    rows = [["A", "B"], ["1", "2"], ["x", "y"]]
    font = {"name": "AAAA+Times", "family": "Times", "size": 10.0,
            "bold": False, "italic": False, "color": "#000000"}

    def cell(x0, top, x1, bottom):
        return {"bbox": [x0, top, x1, bottom], "font": font, "lines": []}

    cells = [[cell(40.0, 100.0, 140.0, 120.0), cell(140.0, 100.0, 300.0, 120.0)],
             [cell(40.0, 140.0, 140.0, 160.0), cell(140.0, 140.0, 300.0, 160.0)],
             [cell(40.0, 180.0, 140.0, 200.0), cell(140.0, 180.0, 300.0, 200.0)]]
    pack.write_table("p0001_t01", rows)
    pack.write_table_cells("p0001_t01", cells)
    entry = {"id": "p0001_t01", "page": 1, "row_count": 3, "cols": 2,
             "header": rows[0], "strategy": "lattice", "confidence": 0.9,
             "bbox": [40.0, 100.0, 300.0, 200.0], "continues": None,
             "adjacent": None, "suspect": None}
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[entry]))
    return pack


def test_absolute_table_rows_are_positioned_absolutely_not_accumulated(tmp_path):
    """F1: a cell bbox is a text extent, not a row pitch, so accumulating
    row heights via Ln() drifted cumulatively -- ijazah1's real table
    drifted 160pt over 20 rows. Each row must be positioned from its own
    measured top, and nothing should depend on the cursor afterwards."""
    pack = _measured_table_pack(tmp_path)
    php = generate(common.build_ir(pack, mode="absolute"))
    assert "$pdf->SetXY(40.0, 100.0);" in php
    assert "$pdf->SetXY(40.0, 140.0);" in php
    assert "$pdf->SetXY(40.0, 180.0);" in php
    assert "$pdf->Ln(" not in php


def test_absolute_mode_zeroes_the_cell_margin_through_a_subclass(tmp_path):
    """FPDF draws a left-aligned `Cell`'s text at `x + $cMargin` -- one
    millimetre, fixed in its constructor -- but absolute mode hands every
    run the x its own ink starts at, so that inset drew the whole page
    2.835pt to the right. Measured against the source's own
    `pdftotext -bbox` on `tes`: every left-aligned run was +2.83pt out, far
    enough that the final "N" of "SANGAT MEMUASKAN" rendered 1.34pt
    OUTSIDE the box drawn around it.

    `$cMargin` is `protected` and FPDF ships no setter, so `$pdf->cMargin`
    from generated code is a fatal error and the vendored library is
    composer-pinned and must not be edited: a subclass is the only way in.

    Catches: instantiating FPDF itself again, dropping the zeroing call,
    and emitting a `$pdf->cMargin = 0;` that would not even parse as a
    reachable assignment.
    """
    php = generate(common.build_ir(_landscape_pack(tmp_path), mode="absolute"))
    assert "class DockitFPDF extends FPDF" in php
    assert "$this->cMargin = $left;" in php
    assert "$pdf->setCellPaddings(0, 0, 0, 0);" in php
    assert "$pdf->cMargin" not in php
    # The class must be declared after the require and before the instance.
    assert php.index("require_once") < php.index("class DockitFPDF")
    assert php.index("class DockitFPDF") < php.index("$pdf = new DockitFPDF")
    assert php.index("$pdf = new DockitFPDF") < php.index("setCellPaddings(0")


def test_a_table_grid_gets_the_cell_padding_back_and_gives_it_up_after(
        tmp_path):
    """The grid is the one box in absolute mode that really is wider than
    its text: a cell's box here is the ruled rectangle the source drew and
    the text inside it sat a millimetre in from that rule. Measured on the
    source's own `pdftotext -bbox`, table cells were already landing dead
    on (tes 0.000pt, tes2 0.002pt, tes5 0.010pt), so zeroing the padding
    for the whole document without giving it back here would have moved
    every one of them 2.835pt LEFT to fix the runs.

    Catches: a blanket zero with no restore, and a restore with no matching
    zero after the table -- which would put the inset back on every run
    drawn below it.
    """
    php = generate(common.build_ir(_measured_table_pack(tmp_path, name="mt3"),
                                   mode="absolute"))
    restore = "$pdf->setCellPaddings(2.835, 0, 2.835, 0);"
    assert restore in php
    assert php.index(restore) < php.index("$pdf->SetXY(40.0, 100.0);")
    assert php.rindex("$pdf->setCellPaddings(0, 0, 0, 0);") > php.index(restore)


def test_flow_mode_carries_no_subclass_and_no_padding_call(text_pdf, tmp_path):
    """flow mode is the template seed and is byte-identical by contract, so
    none of the padding work may leak into it. Its `Cell`s are a plain
    18pt-high lattice at no measured position -- there is no ink extent for
    a cell margin to be wrong about."""
    ingest(text_pdf, tmp_path / "dp")
    php = generate(common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow"))
    assert "DockitFPDF" not in php
    assert "setCellPaddings" not in php
    assert "cMargin" not in php


def test_table_cell_colour_reaches_settextcolor(tmp_path):
    """F4: table cells previously emitted no SetTextColor, so a grid
    rendered in whatever colour a preceding run op left in _State. Cell
    fonts already carry colour; it must reach the page."""
    pack = _measured_table_pack(tmp_path, name="mt2")
    # Recolour the first cell red so it differs from the rest of the grid.
    cells = pack.table_cells("p0001_t01")
    cells[0][0]["font"] = dict(cells[0][0]["font"], color="#ff0000")
    pack.write_table_cells("p0001_t01", cells)
    php = generate(common.build_ir(pack, mode="absolute"))
    assert "$pdf->SetTextColor(255, 0, 0);" in php


def test_a_mixed_size_document_sizes_each_addpage(tmp_path):
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "Times", "family": "Times", "size": 12.0}
    for n in (1, 2):
        pack.write_page(n, "", [{"id": f"p{n:04d}_b01", "page": n,
                                 "role": "body", "text": "x", "order": 0,
                                 "bbox": [10.0, 10.0, 100.0, 24.0],
                                 "font": font}])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89},
               {"n": 2, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 935.52, "height": 609.6}],
        tables=[]))
    php = generate(common.build_ir(pack, mode="absolute"))
    assert "$pdf->AddPage('L', array(935.52, 609.6));" in php

def test_verify_pairs_a_filtered_source_page_with_the_right_replica_page(
        text_pdf, tmp_path, monkeypatch):
    """Defect 12: verify_generated rendered replica page n for source
    page n. With --pages 3 the replica has one page, so the comparison
    asked for a page that does not exist."""
    from dockit.codegen import verify as verify_module
    from dockit.ingest import raster

    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    php = tmp_path / "out.php"
    php.write_text("<?php file_put_contents(__DIR__.'/output.pdf', 'x');",
                   encoding="utf-8")
    (tmp_path / "fpdf").mkdir()
    (tmp_path / "fpdf" / "fpdf.php").write_text("<?php", encoding="utf-8")

    asked = []

    def fake_render(path, n, dpi=100):
        asked.append((Path(path).name, n))
        return Image.new("L", (10, 10), color=255)

    monkeypatch.setattr(raster, "render_page_image", fake_render)
    verify_module.verify_generated(php, pack, text_pdf, pages=[2],
                                   lib_path=str(tmp_path / "fpdf" / "fpdf.php"))
    assert ("output.pdf", 1) in asked, asked
    assert ("output.pdf", 2) not in asked


def _smart_quote_pack(tmp_path, text="Rector’s Decree"):
    """A one-run docpack whose text carries U+2019 -- the character
    `tes7.pdf` mojibakes to `Rectorâ€™s` in FPDF's absolute/template
    output (see tests/fidelity/metrics.py's `unencodable_chars`, and
    `.agents/HANDOFF.md`'s "Belum diputuskan" section).

    `text` is overridable for the other characters the same map covers:
    tes10 carries U+201C/U+201D on its `Judul Penelitian` line."""
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / "dp")
    font = {"name": "AAAA+Calibri", "family": "Calibri", "size": 10.0,
            "bold": False, "italic": False, "color": "#000000"}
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


def test_fpdf_absolute_transliterates_a_latin1_incompatible_smart_quote(
        tmp_path):
    """FPDF's core fonts are Latin-1; U+2019 is not in that range, and
    FPDF has no transliteration path of its own -- it writes the UTF-8
    bytes straight into the Cell call, which cp1252 then reads back as
    `Rectorâ€™s`. `emit.fpdf_safe` (routed only from `fpdf.py`, see
    `emit.page_ops`'s `transliterate` flag) must turn it into a plain
    apostrophe before it reaches `php_string`."""
    php = generate(common.build_ir(_smart_quote_pack(tmp_path), mode="absolute"))
    assert "’" not in php
    assert "Rector\\'s Decree" in php


def test_fpdf_template_transliterates_a_latin1_incompatible_smart_quote(
        tmp_path):
    """Same defect, template mode -- which routes through
    `template.py`'s `_value`/`is_tcpdf` gate rather than `emit.page_ops`."""
    php = generate(common.build_ir(_smart_quote_pack(tmp_path), mode="template"))
    assert "’" not in php
    assert "Rector\\'s Decree" in php


TES10_QUOTED = "Judul Penelitian : “xxxxxxxx”"


def test_fpdf_transliterates_the_curly_double_quotes_in_both_modes(tmp_path):
    """tes10's `Judul Penelitian` line quotes its placeholder with
    U+201C/U+201D. Neither is Latin-1, so FPDF wrote the UTF-8 bytes
    through and the render read them back one cp1252 glyph at a time --
    `â€œxxxxxxxxâ€`, the same double-encoding U+2019 produced on tes7.

    Both modes, because they reach the map by different routes:
    `emit.page_ops`'s `transliterate` flag and `template._value`'s.

    Catches: a map that covers the single quote only, which is what it
    covered until tes10 was ingested."""
    absolute = generate(common.build_ir(
        _smart_quote_pack(tmp_path / "a", TES10_QUOTED), mode="absolute"))
    template_php = generate(common.build_ir(
        _smart_quote_pack(tmp_path / "t", TES10_QUOTED), mode="template"))
    for php in (absolute, template_php):
        assert "“" not in php and "”" not in php
        assert 'Judul Penelitian : "xxxxxxxx"' in php


def test_tcpdf_keeps_the_curly_double_quotes_it_already_renders(tmp_path):
    """The other side of the gate: TCPDF is constructed with a UTF-8 input
    encoding and renders that line correctly today, so the map must not
    reach it -- transliterating there would be an unrequested change to
    output that is already right.

    Catches: moving `fpdf_safe` into the shared emitter instead of leaving
    it behind the per-target `transliterate` flag."""
    from dockit.codegen.tcpdf import generate as tcpdf_generate
    php = tcpdf_generate(common.build_ir(
        _smart_quote_pack(tmp_path, TES10_QUOTED), mode="absolute"))
    assert "“xxxxxxxx”" in php


def test_fpdf_transliteration_produces_lintable_php(tmp_path):
    php = tmp_path / "out.php"
    php.write_text(generate(common.build_ir(_smart_quote_pack(tmp_path),
                                            mode="absolute")),
                   encoding="utf-8")
    done = subprocess.run(["php", "-l", str(php)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


def test_fpdf_safe_only_replaces_characters_actually_found_in_the_corpus():
    """`emit.fpdf_safe` is deliberately a small, explicit map, not a general
    Unicode-to-ASCII transliterator: it holds one entry per Latin-1-
    incompatible character `tests/fidelity/metrics.py`'s `unencodable_chars`
    has actually turned up in `example_input/` -- U+2019 across the first
    seven documents, U+201C/U+201D from tes10. A plain ASCII string, and
    any OTHER non-Latin-1 character, must pass through unchanged rather
    than be guessed at."""
    from dockit.codegen.emit import fpdf_safe

    assert fpdf_safe("plain ascii") == "plain ascii"
    assert fpdf_safe("Rector’s") == "Rector's"
    assert fpdf_safe("“xxxxxxxx”") == '"xxxxxxxx"'
    assert fpdf_safe("café") == "café"  # e-acute IS Latin-1
    assert fpdf_safe("½ cup") == "½ cup"  # not in the map: untouched
