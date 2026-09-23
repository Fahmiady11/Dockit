import re
from dockit.codegen import common, rows, template
from dockit.docpack import DocPack


def _ir():
    return common.build_ir(DocPack.open("testing-ingest"), mode="template")


def test_mm_converts_points_at_the_pdf_ratio():
    """71.04pt * 25.4/72 = 25.0613... -> 25.06.
    935.52pt * 25.4/72 = 330.0288 -> 330.03.
    609.60pt * 25.4/72 = 215.0466... -> 215.05.
    Catches: a 25.4/72.27 TeX-point ratio, or truncation instead of rounding."""
    assert template.mm(71.04) == 25.06
    assert template.mm(935.52) == 330.03
    assert template.mm(609.60) == 215.05


def test_template_mode_is_accepted_and_absolute_is_unchanged():
    """Negative half of the mode boundary: adding a third mode must not
    perturb the second.
    Catches: routing template through a path that also alters absolute."""
    assert common.MODES == ("flow", "absolute", "template")
    absolute = common.build_ir(DocPack.open("testing-ingest"), mode="absolute")
    assert "rows" not in absolute["pages"][0]
    assert absolute["pages"][0]["ops"][0]["op"] in {"run", "rule", "box",
                                                    "image", "table"}


def test_template_ir_carries_rows_with_resolved_alignment():
    """ijazah1 page 1: 23 runs -> 20 rows. The masthead block is centred and
    the signature row is left.
    Catches: stamping every row 'left', which is what the run ops carry."""
    page = _ir()["pages"][0]
    assert len(page["rows"]) == 20
    aligns = [r["align"] for r in page["rows"]]
    assert aligns.count("center") == 16
    assert page["rows"][0]["align"] == "left"


def test_layout_vars_derive_from_the_measured_page():
    """min content x 71.04pt -> 25.06mm; min content y 53.58pt -> 18.90mm;
    page 935.52 x 609.60pt -> 330.03 x 215.05mm; median line 15.12pt ->
    5.33mm. Modal face across the 23 runs is times at 14.46pt: 16 of them
    were recorded at 15.12pt, but `times` is the substitute for a narrower
    original and 14 of those overrun the width the page really gave them,
    so `ops._run_size` narrows each to its own fitted size.
    Catches: hardcoded A4 margins, or a mean font size instead of the mode."""
    v = template.layout_vars(_ir()["pages"][0])
    assert v["mar_side"] == 25.06
    assert v["mar_top"] == 18.90
    assert v["p_width"] == 330.03
    assert v["p_height"] == 215.05
    assert v["linesize"] == 5.33
    assert v["d_font"] == "times"
    assert v["d_size"] == 14.46


def test_the_config_block_is_emitted_verbatim():
    """The whole block, asserted line for line -- this is the file's contract
    with whoever edits it. `$mar_bot` is page 1's own bottom clearance,
    measured off the flow rather than the source (`template._flow_bottom`):
    the last row ends 201.85mm down a 215.05mm page.
    Catches: a reordered or renamed variable, and a missing points comment."""
    php = template.generate(_ir())
    for line in ("$mar_side  = 25.06;   // mm",
                 "$mar_top   = 18.90;   // mm",
                 "$mar_bot   = 12.20;   // mm",
                 "$p_width   = 330.03;  // mm",
                 "$p_height  = 215.05;  // mm",
                 "$r_width   = $p_width - ($mar_side * 2);",
                 "$linesize  = 5.33;    // mm",
                 "$border    = 0;",
                 "$d_font    = 'times';",
                 "$d_size    = 14.46;   // POINTS, not mm"):
        assert line in php, line


def test_template_output_contains_no_setxy_and_no_points():
    """The defining property of this mode. absolute keeps SetXY; template
    must not have a single one.
    Catches: reusing emit.page_ops, which positions every op absolutely."""
    php = template.generate(_ir())
    assert php.count("SetXY(") == 0
    assert php.count("SetX(") == 0
    absolute = common.build_ir(DocPack.open("testing-ingest"), mode="absolute")
    from dockit.codegen.fpdf import generate as absolute_generate
    assert absolute_generate(absolute).count("SetXY(") > 0


def test_the_document_opens_in_millimetres_at_the_measured_size():
    """Catches: emitting 'A4', or the pt page size, or the wrong orientation."""
    php = template.generate(_ir())
    assert "$pdf = new DockitFPDF('L', 'mm', array(330.03, 215.05));" in php


def test_a_single_cell_row_emits_one_full_width_cell():
    """'Terakreditasi Baik Sekali, ...' is a centred single-cell row of
    height 13.92pt -> 4.91mm. Full width so the alignment has the column to
    work against -- that is what re-centres a longer value.
    Catches: emitting the measured run width, which would pin the text."""
    php = template.generate(_ir())
    assert ("$pdf->Cell($r_width, 4.91, 'Terakreditasi Baik Sekali, Keputusan "
            "BAN-PT Nomor 8320/SK/BAN-PT/Ak.KP/S/X/2022, tanggal 19 Agustus "
            "2025', $border, 1, 'C');") in php


def test_a_chain_row_emits_cells_with_padding_and_one_line_break():
    """DEKAN at x 71.04 w 55.11pt (word bbox 71.04-126.15) -> 19.44mm; gap to
    REKTOR at 676.56 is 550.41pt -> 194.17mm; REKTOR w 64.0pt -> 22.58mm.
    Only the last cell carries ln=1.
    Catches: stacking the pair as two rows, or breaking after every cell."""
    php = template.generate(_ir())
    assert "$pdf->Cell(19.44, 5.84, 'DEKAN', $border, 0, 'L');" in php
    assert "$pdf->Cell(194.17, 5.84, '', $border, 0, 'L');" in php
    assert "$pdf->Cell(22.58, 5.84, 'REKTOR', $border, 1, 'L');" in php


def test_vertical_rhythm_uses_ln_and_never_a_zero():
    """Gaps become Ln(); a flattened sub-epsilon gap must emit nothing.
    Catches: emitting Ln(0) for jitter, which clutters the file."""
    php = template.generate(_ir())
    assert "$pdf->Ln(" in php
    assert "$pdf->Ln(0);" not in php
    assert "$pdf->Ln(0.0);" not in php


def test_an_anchored_seam_is_commented():
    """The signature block's row starts at 539.42pt, and the gap above it is
    67.68pt -- over the 40pt ANCHOR_GAP threshold, so the emitter marks it.
    539.42pt * 25.4/72 = 190.2977... -> 190.30mm.
    Catches: silently flowing past the points a reader most needs to see."""
    php = template.generate(_ir())
    assert "// anchored in source at y=190.30mm" in php


def test_setfont_is_written_against_the_config_variables_when_modal():
    """16 of 23 runs are helvetica 15.12; those emit against $d_font/$d_size
    so an editor changes the document's face in one place.
    Catches: emitting the literal family and size on every call."""
    php = template.generate(_ir())
    assert "$pdf->SetFont($d_font, '', $d_size);" in php


def test_setfont_is_suppressed_when_unchanged():
    """Consecutive rows in the same face must not restate it.
    Catches: a SetFont before every Cell, tripling the file."""
    php = template.generate(_ir())
    assert php.count("$pdf->SetFont($d_font, '', $d_size);") < 16


def test_tcpdf_target_differs_only_in_its_preamble():
    """Catches: a TCPDF path that diverges in the row emission itself.

    The one sanctioned difference inside a row: every TCPDF `Cell`
    carries `ignore_min_height` (the trailing `false, '', 0, true`),
    because TCPDF alone raises a cell under the font's em to the em and
    a flow pays that on every row -- see `_row_lines`. Stripped here,
    the two bodies must be the same text."""
    php = template.generate(_ir(), class_name="TCPDF")
    assert "$pdf = new TCPDF('L', 'mm', array(330.03, 215.05)" in php
    assert "$pdf->Cell(19.44, 5.84, 'DEKAN', $border, 0, 'L', false, '', 0, true);" in php
    fpdf = template.generate(_ir())

    def body(text):
        # Between the preamble and `Output` (whose argument order is
        # each library's own), less the TCPDF tail.
        start, end = text.index("$pdf->AddPage();"), text.index("$pdf->Output(")
        return text[start:end].replace(", false, '', 0, true);", ");")
    assert body(php) == body(fpdf)


def test_a_run_in_a_vertically_overlapping_block_takes_its_own_blocks_alignment():
    """ijazah1 page 1 blocks p0001_b10 (DEKAN, x 71.04-126.15) and
    p0001_b12 (REKTOR, x 676.56-740.56) overlap in y: b10 spans
    455.18-470.3, b12 spans 456.62-471.74, so REKTOR's run at y=456.62
    falls inside BOTH blocks' vertical span. A first-match-by-id search
    over blocks would return b10 for REKTOR (it comes first in
    page_blocks order) -- indistinguishable on alignment alone, since
    both blocks resolve to 'left'. Binding the run to its own line (which
    carries the correct block id) gets it right regardless of id order.
    Catches: resolving a run's owning block by vertical containment over
    blocks, which is ambiguous whenever two blocks share a y-range."""
    page = _ir()["pages"][0]
    row = next(r for r in page["rows"]
               if any(c["text"] == "REKTOR" for c in r["cells"]))
    rektor = next(c for c in row["cells"] if c["text"] == "REKTOR")
    assert rektor["block"] == "p0001_b12"


def test_generated_template_lints(tmp_path):
    """The real pipeline end to end: docpack -> build_ir -> generate -> php -l.
    Catches: any syntax error a string assertion would miss."""
    import shutil, subprocess
    if shutil.which("php") is None:
        import pytest
        pytest.skip("php is not installed")
    out = tmp_path / "t.php"
    out.write_text(template.generate(_ir()), encoding="utf-8")
    done = subprocess.run(["php", "-l", str(out)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout


def test_a_table_emits_a_cell_grid_in_the_flow(tmp_path):
    """A genuine table document (the table_pdf fixture has a stub block, so
    the phase-1 anti-duplication rule keeps its table op). Its grid must emit
    as Cell chains with Ln between rows, and still no SetXY.
    Catches: dropping tables entirely in template mode, or positioning the
    grid absolutely inside an otherwise flowing file."""
    from tests import fixtures
    from dockit.ingest import ingest
    src = fixtures.make_table_pdf(tmp_path / "t.pdf")
    ingest(src, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    php = template.generate(ir)
    assert php.count("SetXY(") == 0
    assert "$pdf->Ln(" in php
    header = fixtures.GROUND_TRUTH["table"]["header"][0]
    assert php.count(f"'{header}'") == 1


def test_a_table_row_breaks_only_on_its_last_cell(tmp_path):
    """Catches: ln=1 on every cell, which would stack a table one cell per
    line."""
    from tests import fixtures
    from dockit.ingest import ingest
    src = fixtures.make_table_pdf(tmp_path / "t.pdf")
    ingest(src, tmp_path / "dp")
    php = template.generate(common.build_ir(DocPack.open(tmp_path / "dp"),
                                            mode="template"))
    grid = [ln for ln in php.splitlines() if ln.startswith("$pdf->Cell(")]
    assert any(ln.rstrip().endswith("0, 'L');") for ln in grid)
    assert any(ln.rstrip().endswith("1, 'L');") for ln in grid)


def test_a_page_that_is_only_a_table_still_emits_its_grid(tmp_path, table_only_pdf):
    """table_only_pdf's page carries 0 run ops and 1 table op: every word on
    the page falls inside the table's own bbox, so ingest emits only a
    role == 'table' stub block (no text blocks at all) and the phase-1
    anti-duplication rule keeps the table op because that stub is present.
    Catches: `_template_rows`'s early `if not runs: return []` guard, which
    fires before the table-merge logic ever runs and silently emits an
    empty document for a page that is entirely a table."""
    from dockit.ingest import ingest
    ingest(table_only_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    rows = ir["pages"][0]["rows"]
    assert len(rows) > 0
    assert any(row["kind"] == "table" for row in rows)
    php = template.generate(ir)
    assert php.count("$pdf->Cell(") > 0


def test_a_page_with_neither_runs_nor_tables_emits_no_rows(tmp_path):
    """A hand-built docpack whose only page has no run ops and no table ops
    at all -- the genuinely blank case.
    Catches: a `_template_rows` that raises on an empty page (`text_column`,
    `rows.tolerance` and `rows.group` are never reached with anything to
    choke on, but a careless rewrite of the guard could still call into
    run-dependent code unconditionally), or one that emits a spurious row
    from nothing."""
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 0,
                "images": 0, "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))
    ir = common.build_ir(pack, mode="template")
    assert ir["pages"][0]["rows"] == []


def test_the_false_positive_table_is_still_skipped_in_template_mode():
    """ijazah1's stream table has no stub block, so its text is already in
    the run stream. The phase-1 rule must apply here too.
    Catches: reintroducing the duplicate-text bug in the new mode."""
    ir = _ir()
    php = template.generate(ir)
    assert any("skipped to avoid duplication" in w for w in ir["warnings"])
    assert php.count("'KEMENTERIAN PENDIDIKAN, KEBUDAYAAN, RISET, DAN "
                     "TEKNOLOGI'") == 1


from dockit.codegen import placeholders


def _run(text):
    return {"op": "run", "x": 0, "y": 0, "w": 10, "h": 15.12, "text": text,
            "family": "helvetica", "style": "", "size": 15.12,
            "color": "#000000", "align": "L"}


def test_bind_substitutes_a_value_matching_exactly_one_run():
    """Catches: no binding at all, and binding by identity rather than text."""
    runs = [_run("ANDI SULISTIAWATI"), _run("Dengan ini menyatakan bahwa")]
    bindings, warns = placeholders.bind(
        runs, {"nama": {"value": "ANDI SULISTIAWATI"}})
    assert bindings == {"ANDI SULISTIAWATI": "$nama"}
    assert warns == []


def test_bind_ignores_surrounding_whitespace():
    """Catches: a strict equality that misses a value the extractor trimmed."""
    bindings, _ = placeholders.bind([_run("  ANDI SULISTIAWATI  ")],
                                    {"nama": {"value": "ANDI SULISTIAWATI"}})
    assert bindings == {"  ANDI SULISTIAWATI  ": "$nama"}


def test_bind_refuses_a_value_matching_more_than_one_run():
    """Guessing which occurrence was meant is worse than a literal.
    Catches: binding the first match and silently rewriting the wrong one."""
    runs = [_run("2025"), _run("2025")]
    bindings, warns = placeholders.bind(runs, {"tahun": {"value": "2025"}})
    assert bindings == {}
    assert warns == ["field tahun: value matches 2 runs; left as a literal"]


def test_bind_reports_a_value_absent_from_the_text():
    """The field resolved from a table cell or a slice, not a run.
    Catches: a silent no-op that leaves the user wondering."""
    bindings, warns = placeholders.bind([_run("x")], {"nim": {"value": "999"}})
    assert bindings == {}
    assert warns == ["field nim: value not found in page text; "
                     "no placeholder emitted"]


def test_bind_never_matches_a_substring():
    """'25' inside 'Lulus pada Tanggal 25 Juli 2025' must not be rewritten.
    Catches: an `in` test instead of equality -- the failure mode that would
    corrupt sentences."""
    bindings, warns = placeholders.bind(
        [_run("Lulus pada Tanggal 25 Juli 2025")], {"hari": {"value": "25"}})
    assert bindings == {}
    assert warns[0].startswith("field hari: value not found")


def test_two_fields_resolving_to_the_same_text_do_not_silently_overwrite():
    """Two date fields (or two place fields) can legitimately resolve to the
    same string; each independently matches exactly one run, so the
    multi-match rule alone never fires for either of them.
    Catches: last-write-wins into `bindings` under sorted iteration, which
    drops the losing field's binding with no warning at all -- the field
    just silently vanishes from the template instead of being reported."""
    runs = [_run("25 Juli 2025"), _run("Kolaka")]
    bindings, warns = placeholders.bind(
        runs, {"tgl_lulus": {"value": "25 Juli 2025"},
              "tgl_ijazah": {"value": "25 Juli 2025"}})
    assert bindings == {"25 Juli 2025": "$tgl_ijazah"}
    assert warns == ["field tgl_lulus: value already bound to $tgl_ijazah; "
                     "left as a literal"]


def test_a_field_whose_value_is_empty_is_not_bound():
    """An empty string strips to '' and would otherwise equality-match any
    run whose own text is empty after stripping.
    Catches: skipping the emptiness check and binding a run to a placeholder
    that carries no real value at all."""
    bindings, warns = placeholders.bind(
        [_run(""), _run("x")], {"kosong": {"value": ""}})
    assert bindings == {}
    assert warns == ["field kosong: value is empty; no placeholder emitted"]


def test_generate_emits_the_variable_and_declares_it():
    """The generated file must still run unchanged, so the declaration keeps
    the original value.
    Catches: substituting without declaring, producing an undefined variable."""
    ir = _ir()
    php = template.generate(
        ir, bindings={"ANDI SULISTIAWATI": "$nama"},
        declarations={"$nama": "ANDI SULISTIAWATI"})
    assert "$nama = 'ANDI SULISTIAWATI';" in php
    assert "$pdf->Cell($r_width, 10.38, $nama, $border, 1, 'C');" in php
    assert php.count("'ANDI SULISTIAWATI'") == 1

def test_template_output_renders_when_a_library_is_available(tmp_path):
    """The end-to-end proof: generate, run the PHP against a real FPDF, and
    confirm a PDF comes out. Skips with a reason when no library is present,
    exactly as --verify does.
    Catches: PHP that lints but cannot run -- a wrong argument count, or a
    call the library does not have. NOT an undefined variable: PHP emits a
    warning for one and still exits 0, so output.pdf is produced and both
    assertions below pass."""
    import os, shutil, subprocess
    lib = os.environ.get("DOCKIT_FPDF_PATH")
    if not lib or not os.path.isfile(lib) or shutil.which("php") is None:
        import pytest
        pytest.skip("set DOCKIT_FPDF_PATH to a real fpdf.php to run this")
    out = tmp_path / "t.php"
    out.write_text(template.generate(_ir(), lib_path=lib), encoding="utf-8")
    done = subprocess.run(["php", str(out)], capture_output=True, text=True,
                          cwd=tmp_path, timeout=120)
    assert done.returncode == 0, done.stderr[:400]
    assert (tmp_path / "output.pdf").is_file()


def test_bind_refuses_a_field_name_that_is_a_php_expression():
    """`x[phpinfo()]` is a schema key a user can write today. Bound, it
    emits `$x[phpinfo()] = '...';` and `Cell(..., $x[phpinfo()], ...)` --
    both of which LINT CLEAN and both of which call phpinfo() when the
    generated file is run. The name is the half of a binding that becomes
    code, so it is checked before the value is even looked at.
    Catches: validating the resolved value but not the field name, which is
    what `fields/schema.py` does and why the check has to live here."""
    bindings, warns = placeholders.bind(
        [_run("ANDI SULISTIAWATI")],
        {"x[phpinfo()]": {"value": "ANDI SULISTIAWATI"}})
    assert bindings == {}
    assert warns == ["field x[phpinfo()]: name is not a usable PHP "
                     "variable; left as a literal"]


def test_bind_refuses_a_field_name_containing_a_space():
    """`nomor ijazah` is the natural field name for this document family,
    and `$nomor ijazah = '...'` is a PHP parse error -- the whole generated
    file stops being runnable, which is worse than the expression case.
    The name is refused, not slugified: rewriting it to `$nomor_ijazah`
    would leave the generated file disagreeing with the schema the user
    wrote, with nothing said about it.
    Catches: a slugifying fix, which produces a binding whose name is not
    the field's name (this asserts `bindings == {}`, so any renamed-but-
    still-bound variant fails here)."""
    bindings, warns = placeholders.bind(
        [_run("Nomor: 001055542112025100011")],
        {"nomor ijazah": {"value": "Nomor: 001055542112025100011"}})
    assert bindings == {}
    assert warns == ["field nomor ijazah: name is not a usable PHP "
                     "variable; left as a literal"]


def test_bind_accepts_a_name_of_letters_digits_and_underscores():
    """The permitted shape in full: a leading underscore, an interior digit
    and an interior underscore are all legal PHP identifiers and must keep
    binding exactly as before the check existed.
    Catches: an over-tight pattern -- `^[a-z]+$`, or one that forbids the
    leading underscore -- which would refuse names that are perfectly
    usable and silently stop emitting placeholders for them."""
    bindings, warns = placeholders.bind(
        [_run("ANDI SULISTIAWATI"), _run("180430240")],
        {"_nama_2": {"value": "ANDI SULISTIAWATI"},
         "nim1": {"value": "180430240"}})
    assert bindings == {"ANDI SULISTIAWATI": "$_nama_2",
                        "180430240": "$nim1"}
    assert warns == []


def test_a_rejected_field_name_leaves_the_output_lintable(tmp_path):
    """End to end on the real pack: two hostile schema keys, resolved to
    real page text, must produce a file `php -l` accepts and that contains
    neither name.
    Catches: emitting the declaration or the reference for a refused field
    -- `$nomor ijazah = '...'` fails `php -l` outright, and `$x[phpinfo()]`
    passes it while smuggling a call into the output, so the two keys
    together catch both halves."""
    import shutil, subprocess
    if shutil.which("php") is None:
        import pytest
        pytest.skip("php is not installed")
    ir = _ir()
    runs = [op for page in ir["pages"] for op in page["ops"]
            if op["op"] == "run"]
    bindings, warns = placeholders.bind(
        runs, {"x[phpinfo()]": {"value": "ANDI SULISTIAWATI"},
               "nomor ijazah": {"value": "Nomor: 001055542112025100011"}})
    assert bindings == {}
    assert len(warns) == 2
    php = template.generate(ir, bindings=bindings,
                            declarations={var: text for text, var
                                          in bindings.items()})
    assert "phpinfo" not in php
    assert "$nomor ijazah" not in php
    out = tmp_path / "t.php"
    out.write_text(php, encoding="utf-8")
    done = subprocess.run(["php", "-l", str(out)], capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stdout


def test_an_indented_row_is_padded_to_its_source_x():
    """ijazah1 page 1's `Nomor:` line starts at x=603.12pt = 212.77mm, and
    the page's derived margin is 25.06mm. A flowing row starts at the
    margin, so without a leading pad this line renders 187.71mm left of
    where it belongs. The pad restores it with no SetX: 25.06 + 187.71 =
    212.77mm, and the content follows at its own measured width.
    Catches: emitting this row as `Cell($r_width, ..., 'L')`, which lints,
    renders, and puts the line at the left margin."""
    php = template.generate(_ir())
    assert "$pdf->Cell(187.71, 4.91, '', $border, 0, 'L');" in php
    assert php.count("$pdf->Cell(187.71, 4.91, '', $border, 0, 'L');") == 1
    assert ("$pdf->Cell(64.15, 4.91, 'Nomor: 001055542112025100011', "
            "$border, 1, 'L');") in php
    lines = php.splitlines()
    pad = lines.index("$pdf->Cell(187.71, 4.91, '', $border, 0, 'L');")
    assert lines[pad + 1] == "$pdf->SetFont('times', 'B', 12.91);"
    assert lines[pad + 2] == ("$pdf->Cell(64.15, 4.91, "
                              "'Nomor: 001055542112025100011', $border, 1, "
                              "'L');")


def test_a_centred_row_keeps_the_full_width_path_and_is_not_padded():
    """The masthead starts at x=198.65pt, well inside the margin, so the
    pad rule would fire on it -- and must not. A padded row is frozen at
    its measured indent; re-centring a longer value against `$r_width` is
    the entire reason 'C' exists.
    Catches: padding every indented row, which silently converts every
    centred line in the document into a fixed-position one. The line
    immediately above the Cell is asserted, so an inserted pad fails."""
    php = template.generate(_ir())
    lines = php.splitlines()
    masthead = lines.index(
        "$pdf->Cell($r_width, 5.67, 'KEMENTERIAN PENDIDIKAN, KEBUDAYAAN, "
        "RISET, DAN TEKNOLOGI', $border, 1, 'C');")
    assert lines[masthead - 1] == "$pdf->SetFont('times', '', 16.08);"


def test_a_row_already_at_the_left_margin_is_not_padded():
    """`DEKAN` sits at x=71.04pt, which IS the derived margin, so its chain
    row needs nothing: the flowing cursor is already there. Its own 15.12pt
    fits the width it was measured at, so it is one of the two runs
    `ops._run_size` leaves alone -- and no longer the modal size, hence the
    literal rather than `$d_size`.
    Catches: an unconditional pad, which would emit a `Cell(0.00, ...)`
    before every margin-aligned row and add a spurious cell to the chain."""
    php = template.generate(_ir())
    lines = php.splitlines()
    dekan = lines.index("$pdf->Cell(19.44, 5.84, 'DEKAN', $border, 0, 'L');")
    assert lines[dekan - 1] == "$pdf->SetFont('times', 'B', 15.12);"
    assert lines[dekan - 2] == "$pdf->Ln(8.30);"
    assert "$pdf->Cell(0.00," not in php


def test_an_indented_table_is_padded_on_every_grid_row(tmp_path,
                                                       centred_table_pdf):
    """The grid starts at x=28.35pt = 10.00mm. Each grid row ends with
    `ln=1`, which returns the cursor to the margin, so every row has to
    start at 10.00mm again: the margin itself when the grid is the
    page's left-most placed op (it is here -- a table counts for the
    margin since example1's box stood left of every run), else a pad
    re-emitted per row, because one pad for the whole table would leave
    every row after the first shifted left.
    Catches: discarding the table's x entirely (the grid then starts at
    a margin that is not its own), and padding only the first row."""
    from dockit.ingest import ingest
    ingest(centred_table_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    grid_rows = sum(len(r["op"]["rows"]) for p in ir["pages"]
                    for r in p["rows"] if r["kind"] == "table")
    php = template.generate(ir)
    assert grid_rows == 2
    margin = float(re.search(r"\$mar_side  = ([\d.]+);", php).group(1))
    pads = php.count("$pdf->Cell(10.00, 7.06, '', $border, 0, 'L');")
    assert (margin, pads) in ((10.0, 0), (0.0, 2))
    # Deliberately no pad when the margin is the grid's own.
    if margin == 10.0:
        assert "Cell(10.00, 7.06, ''" not in php


def test_rules_and_boxes_are_emitted_in_millimetres(tmp_path, ruled_page_pdf):
    """The whole point of the change: template mode used to drop these and
    warn. The fixture's box is at (340, 120, 120, 80)pt and its rules at
    y=120, 140 (vertical), 278 and 280 -- 0.6pt line width. Divide by
    72/25.4: the box lands at 119.94, 42.33 sized 42.33 x 28.22 and the
    width becomes 0.21mm.

    An endpoint is converted from the SUM of points, never added after
    conversion: mm(60)+mm(240) is 105.84 while mm(300) is 105.83, and
    absolute mode already converts the sum.

    Catches: emitting the ops in points (a 0.6mm-wide line, 3x too thick,
    and a box 2.8x too far right), adding converted endpoints, and
    dropping the ops as before."""
    from dockit.ingest import ingest
    ingest(ruled_page_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    php = template.generate(ir)
    assert "$pdf->SetLineWidth(0.21);" in php
    assert "$pdf->Rect(119.94, 42.33, 42.33, 28.22, 'D');" in php
    assert php.count("$pdf->Line(") == 4
    assert "$pdf->Line(21.17, 42.33, 105.83, 42.33);" in php
    assert "$pdf->Line(21.17, 49.39, 21.17, 91.72);" in php
    assert "$pdf->Line(21.17, 98.07, 105.83, 98.07);" in php
    assert "$pdf->Line(21.17, 98.78, 105.83, 98.78);" in php
    assert [w for w in ir["warnings"] if "dropped" in w] == []


def test_an_image_is_emitted_with_a_dir_relative_path(tmp_path,
                                                      masthead_image_pdf):
    """The masthead logo, at (200, 10) sized 120x56 pt -> 70.56, 3.53,
    42.33, 19.76 mm. The path is __DIR__-relative because `dockit codegen`
    copies the docpack's images/ directory next to the .php.
    Catches: an absolute or docpack-relative path (broken the moment the
    .php is moved), and points instead of millimetres."""
    from dockit.ingest import ingest
    ingest(masthead_image_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    php = template.generate(ir)
    assert ("$pdf->Image(__DIR__ . '/images/p0001_i01.png', 70.56, 3.53, "
            "42.33, 19.76);") in php


def test_a_seal_beside_a_title_does_not_take_a_row_of_its_own(
        tmp_path, letterhead_image_pdf):
    """A logo printed BESIDE text must not push that text down.

    The docx converter had to grow a two-cell row for `tes8`'s letterhead,
    because a Word flow puts one thing under the next and the seal was one
    entry in it. Template mode cannot have that defect by construction:
    `GRAPHIC_KINDS` lifts every image into the anchored layer, where
    `Image()` takes its own coordinates and never moves the cursor, so the
    FIRST flowing row is still the title's. Pinned because the obvious
    'fix' -- interleaving images into the rows so they keep reading order
    -- would reintroduce it.
    """
    from dockit.ingest import ingest
    ingest(letterhead_image_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    php = template.generate(ir)

    # The seal at x=25, y=58 sized 70x69pt -> 8.82, 20.46, 24.69, 24.34 mm.
    image = "$pdf->Image(__DIR__ . '/images/p0001_i01.png', 8.82, 20.46,"
    assert image in php
    assert php.index(image) < php.index("$pdf->Cell(")
    # The first flowing Cell that carries any text at all is the title:
    # the picture took no row, so nothing stands between the top of the
    # flow and the name the page printed beside it. (The Cells before it
    # are the empty left-hand pads that carry the title to its own x.)
    flow = php[php.index("$pdf->Cell("):].splitlines()
    spoken = [line for line in flow
              if "$pdf->Cell(" in line and ", '', " not in line]
    assert "UNIVERSITAS PASUNDAN" in spoken[0]


def test_graphics_precede_the_first_row_and_stay_cursor_free(tmp_path,
                                                             ruled_page_pdf):
    """`geometry.order_ops` puts graphics in a background layer so a filled
    box cannot paint over the text it frames, and template mode must keep
    that: every graphic before the first Cell. And the mode's defining rule
    still holds -- Line/Rect/Image take their own coordinates and never
    move the cursor, so no SetXY/SetX is needed or allowed.
    Catches: appending graphics after the rows (a filled box would hide
    them), and reaching for SetXY to place them."""
    from dockit.ingest import ingest
    ingest(ruled_page_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    php = template.generate(ir)
    assert "SetXY" not in php
    assert "SetX(" not in php
    assert php.index("$pdf->Rect(") < php.index("$pdf->Cell(")
    assert php.index("$pdf->Line(") < php.index("$pdf->Cell(")
    assert php.index("$pdf->AddPage(") < php.index("$pdf->Rect(")


def test_a_page_without_graphics_gets_no_layer_at_all(tmp_path, text_pdf):
    """A page of pure prose must not gain a header comment for an empty
    layer -- template output is meant to be hand-edited, and a comment
    announcing a block that is not there is noise. `text_pdf` is the
    graphics-free fixture: two pages, 3 runs then 2, and no rule, box or
    image on either.
    Catches: emitting GRAPHIC_HEADER unconditionally."""
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    assert [op["op"] for page in ir["pages"] for op in page["ops"]] == [
        "run", "run", "run", "run", "run"]
    php = template.generate(ir)
    assert "anchored layer" not in php
    assert "$pdf->Line(" not in php
    assert "$pdf->Rect(" not in php
    assert "$pdf->Image(" not in php


def test_no_receipt_claims_an_op_was_dropped(tmp_path, ruled_page_pdf):
    """`DROPPED_KINDS` and `_dropped_op_warnings` existed only because
    template mode discarded these ops. It emits them now, so a receipt
    still saying "dropped" would be a lie about the generated file.
    Catches: leaving the warning in place beside the new emission."""
    from dockit.ingest import ingest
    ingest(ruled_page_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    assert [w for w in ir["warnings"] if "dropped" in w] == []
    assert not hasattr(common, "DROPPED_KINDS")
    assert not hasattr(common, "_dropped_op_warnings")


def _page(n, width, height, orient, x):
    run = {"op": "run", "x": x, "y": 100.0, "w": 50.0, "h": 15.12,
           "text": "x", "family": "helvetica", "style": "", "size": 15.12,
           "color": "#000000", "align": "L"}
    return {"n": n, "width": width, "height": height, "orient": orient,
            "ops": [run], "rows": []}


def test_a_page_of_a_different_size_gets_a_sized_add_page():
    """The constructor states page 1's size once; a bare `AddPage()` on
    every page silently gives page 2 page 1's dimensions. Mirrors what
    `emit.page_break` already does for absolute mode, in millimetres.
    Catches: a hardcoded `$pdf->AddPage();` -- the assertion is on the
    exact sized call, and 297.00 x 210.00 is page 2's own landscape size,
    not the 210.00 x 297.00 the constructor opened with."""
    ir = {"source": "x.pdf", "pages": [_page(1, 595.28, 841.89, "P", 71.04),
                                       _page(2, 841.89, 595.28, "L", 71.04)]}
    php = template.generate(ir)
    assert "$pdf = new DockitFPDF('P', 'mm', array(210.00, 297.00));" in php
    assert php.count("$pdf->AddPage();") == 1
    assert "$pdf->AddPage('L', array(297.00, 210.00));" in php


def test_a_same_sized_page_still_gets_a_bare_add_page():
    """The negative half: restating the constructor's own size on every
    page is noise, and `emit.page_break` does not do it either.
    Catches: sizing every AddPage unconditionally."""
    ir = {"source": "x.pdf", "pages": [_page(1, 595.28, 841.89, "P", 71.04),
                                       _page(2, 595.28, 841.89, "P", 71.04)]}
    php = template.generate(ir)
    assert php.count("$pdf->AddPage();") == 2
    assert "array(210.00, 297.00));" not in php.split("AddPage", 1)[1]


def test_a_page_whose_margin_differs_is_reported():
    """The config block stays single -- one editable surface is the point
    of the mode -- so a page laid out to a different grid than the one a
    reader will edit must say so. x=141.73pt is 50.00mm against the
    document's 25.06mm.
    Catches: silently applying one page's layout to every page, which is
    what a reader of the generated file cannot see."""
    pages = [_page(1, 595.28, 841.89, "P", 71.04),
             _page(2, 595.28, 841.89, "P", 141.73)]
    assert common._margin_drift_warnings(pages) == [
        "page 2: derived left margin 50.00mm differs from the document's "
        "25.06mm; the config block uses the document's and indents this "
        "page to it"]


def test_the_config_margin_is_the_smallest_any_page_needs():
    """A flowing row starts at `$mar_side` and `_lead_pad` only ever walks
    it FURTHER in, so a page left of the config margin cannot be placed:
    its rows pile up against the margin while a row indented past the
    margin keeps its true x, and the page comes apart internally. `tes5`
    page 2 starts at 10.00mm where page 1 starts at 13.00mm, and its whole
    left column was drawn 8.45pt right of the source while the one row
    indented past 13mm -- the thesis title's wrapped continuation -- was
    not, which is the mis-indent the user reported.

    So the config takes the SMALLEST, and the page above it is indented to
    its own x by a leading cell.

    Catches: deriving `$mar_side` from page 1, which is what left page 2
    unplaceable; and forgetting `$r_width`, which is defined against it."""
    pages = [_page(1, 595.28, 841.89, "P", 141.73),
             _page(2, 595.28, 841.89, "P", 71.04)]
    for page in pages:
        page["rows"] = rows.group(page["ops"], tol=2.0)
        for row in page["rows"]:
            row["align"] = "left"
    php = template.generate({"source": "x.pdf", "pages": pages})
    assert "$mar_side  = 25.06;   // mm" in php
    # Page 1 is 70.69pt = 24.94mm further in, and says so with a lead cell
    # rather than losing the indent to the margin.
    assert "$pdf->Cell(24.94," in php


def test_a_margin_agreeing_within_a_millimetre_is_not_reported():
    """Two pages laid out to the same grid still differ by a fraction of a
    millimetre in their measured minimum x; 71.04pt vs 73.70pt is 0.94mm.
    Catches: an exact-equality check, which would warn on every real
    multi-page document -- and, now the reference is the document's own
    smallest margin, on page 1 of every one of them."""
    pages = [_page(1, 595.28, 841.89, "P", 71.04),
             _page(2, 595.28, 841.89, "P", 73.70)]
    assert common._margin_drift_warnings(pages) == []


def test_a_page_with_no_runs_does_not_report_a_margin_difference():
    """ijazah1 page 2 has no run ops at all, so its derived margin is 0.00
    -- the absence of a measurement, not a disagreement with one.
    Catches: warning on every blank page, which ijazah1 itself would
    trigger."""
    blank = {"n": 2, "width": 595.28, "height": 841.89, "orient": "P",
             "ops": [], "rows": []}
    assert common._margin_drift_warnings(
        [_page(1, 595.28, 841.89, "P", 71.04), blank]) == []
    assert [w for w in _ir()["warnings"] if "derived left margin" in w] == []

def test_a_suspect_table_is_skipped_in_template_mode(tight_ledger_pdf,
                                                     tmp_path):
    """tight_ledger is flagged low_token_reality by ingest. Its rows are
    'valu'/'e'/'c'/'ol' fragments; drawing them as a grid puts garbage in the
    generated document. It is a stream-strategy detection, so its words are
    never excluded from the page's prose blocks and it never gets a table
    stub either -- the older no-stub rule already suppresses its grid on
    its own, which is exactly why the first assertion is not the one doing
    the work here.
    Catches: the second assertion is what a widened-but-silent predicate
    would fail -- skipping the table without saying `suspect` anywhere
    leaves a receipt reader unable to tell this case apart from an
    ordinary no-stub skip."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(tight_ledger_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")
    kinds = [r.get("kind") for p in ir["pages"] for r in p.get("rows", [])]
    assert kinds.count("table") == 0
    assert any("suspect" in w for w in ir["warnings"])


def test_a_suspect_table_is_skipped_in_absolute_mode(tight_ledger_pdf,
                                                     tmp_path):
    """The same rule must hold in the replica mode, which is the one --verify
    measures.
    Catches: wiring the check into only one of the two modes."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(tight_ledger_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    kinds = {o["op"] for p in ir["pages"] for o in p["ops"]}
    assert "table" not in kinds


def test_a_clean_table_is_still_emitted(table_pdf, tmp_path):
    """The regression guard. table_pdf is lattice, never measured, never
    flagged, and must still produce its grid.
    Catches: a predicate that skips every table -- which would leave the
    suite green while silently deleting all tables."""
    from dockit.ingest import ingest
    from dockit.docpack import DocPack
    ingest(table_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    kinds = [o["op"] for p in ir["pages"] for o in p["ops"]]
    assert kinds.count("table") == 1


def test_a_duplicate_header_table_is_still_emitted(tmp_path):
    """`duplicate_header` (tables.py) fires on a LATTICE table whose header
    row repeats a non-empty column name -- e.g. two side-by-side sub-tables
    printed as one with no ruled boundary between them. That is advisory
    ("go check the page"), not evidence the cells are garbage: the table
    is still real, ruled content, and its own warning already tells the
    reader what to verify. Only `low_token_reality` -- cells that are not
    page words at all -- justifies withholding the grid.

    A hand-built docpack is used (DocPack.create, mirroring
    tests/test_codegen_ops.py's `_pack_with_table`) rather than a fixture
    PDF: merged_header_table_pdf ingests as a plain lattice hit with no
    `suspect` at all, and no fixture in this project produces a lattice
    table that also carries duplicate_header.

    Catches: gating the codegen skip on any truthy `suspect` rather than
    specifically `low_token_reality`, which would delete this real, ruled
    table from the generated PHP. Verified by temporarily widening the
    predicate back to `if suspect:` -- this test then fails because
    `kinds.count("table")` drops to 0."""
    from dockit.docpack import DocPack
    pack = DocPack.create(tmp_path / "dp")
    stub = {"id": "p0001_b01", "page": 1, "bbox": [40.0, 200.0, 300.0, 214.0],
            "role": "table", "order": 0,
            "text": "[table p0001_t01 -- see tables/p0001_t01.csv]",
            "font": {"name": "", "size": 0.0, "family": None,
                      "bold": None, "italic": None, "color": None}}
    rows = [["No", "Mata Kuliah", "SKS", "Nilai", "No", "Mata Kuliah"],
            ["1", "Kalkulus", "3", "A", "7", "Fisika"]]
    pack.write_page(1, "", [stub])
    pack.write_table("p0001_t01", rows)
    entry = {"id": "p0001_t01", "page": 1, "row_count": len(rows),
             "cols": len(rows[0]), "header": rows[0], "strategy": "lattice",
             "confidence": 0.9, "bbox": [40.0, 200.0, 300.0, 260.0],
             "continues": None, "adjacent": None,
             "suspect": "duplicate_header"}
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[entry]))
    ir = common.build_ir(pack, mode="absolute")
    kinds = [o["op"] for p in ir["pages"] for o in p["ops"]]
    assert kinds.count("table") == 1


def test_a_spanning_grid_cell_is_drawn_at_its_full_extent_in_mm(tmp_path):
    """Template mode walks `widths` positionally too, so it clipped a
    spanning cell exactly as absolute mode did. Same fixture, same spans,
    converted to millimetres.

    Column edges 40/100/160/220pt -> three 60pt columns -> 21.17mm each.
    The row-2 cell spans two of them: mm(120) = 42.33, which is NOT
    21.17 + 21.17 = 42.34 -- the sum is converted in points, as everywhere
    else in this module.

    The row-0 cell spans rows 0-1, a 45pt extent, and `mm(45)` is 15.87
    rather than the 15.88 the exact arithmetic suggests: `mm` multiplies by
    a precomputed `MM_PER_PT`, so 45 * 0.35277... lands at
    15.874999999999998 and rounds down, where 45 * 25.4 / 72 would be
    exactly 15.875. Asserted as what the one conversion function returns,
    not as what hand arithmetic says it should.

    Catches: passing `widths[column]` for every cell, which draws this one
    21.17mm wide; and adding converted widths, which gives 42.34."""
    import sys
    sys.path.insert(0, "tests")
    from test_codegen_ops import _span_pack
    pack, _entry = _span_pack(tmp_path)
    php = template.generate(common.build_ir(pack, mode="template"))
    assert "$pdf->Cell(42.33, 7.06, 'wide'," in php
    assert "$pdf->Cell(21.17, 15.87, 'B'," in php


def test_a_same_row_colspan_does_not_double_count_the_columns_it_covers(
        tmp_path):
    """Same defect as emit._table_lines (see test_codegen_ops.py's test of
    the same name), flowing side: `Sub Total` spans columns 0-1, and the
    old code additionally stepped the covered column 1 with its own
    filler `Cell`, pushing `131`/`384` one column further right than their
    true position -- on `tes6`'s real footer rows, far enough to run past
    the page's right edge and never be drawn at all.

    The covering cell (column 0, colspan 2) is not itself the row's last
    column, so it emits `ln=0`; the line break that would have come from
    column 1 must still happen even though column 1 is now skipped
    outright rather than drawn.

    Catches: stepping a same-row-colspan-covered position as if a rowspan
    from above covered it, and dropping the row's line break along with
    the stepper that used to carry it."""
    import sys
    sys.path.insert(0, "tests")
    from test_codegen_ops import _footer_span_pack
    pack, _entry = _footer_span_pack(tmp_path)
    php = template.generate(common.build_ir(pack, mode="template"))
    assert "$pdf->Cell(42.33, 8.82, 'Sub Total'," in php
    assert "$pdf->Cell(21.17, 8.82, '131'," in php
    assert "$pdf->Cell(21.17, 8.82, '384', 0, 1, 'L');" in php
    footer = php[php.index("'Sub Total'"):]
    assert "$pdf->Cell(21.17, 8.82, '', 0, 0, 'L');" not in footer


def _gap_row(gap: float):
    """One flowing row of three runs, the first gap `gap` points wide.

    Geometry copied from `tes6`'s page-number footer, the row the defect
    was found on: `Halaman/` at x=496.06 w=34.99, `Page` at 531.06 w=18.49,
    `: 1/2` at 551.80 w=16.25 -- a 0.01pt first gap and a 2.25pt second.
    """
    def cell(x, w, text):
        return {"x": x, "w": w, "text": text, "family": "times",
                "style": "", "size": 9.0}

    first = cell(496.06, 34.99, "Halaman/")
    second = cell(first["x"] + first["w"] + gap, 18.49, "Page")
    third = cell(second["x"] + second["w"] + 2.25, 16.25, ": 1/2")
    return {"cells": [first, second, third], "align": "left",
            "gap_before": 0.0, "top": 552.99, "bottom": 562.35}


def test_a_gap_too_narrow_to_measure_emits_no_stepper_cell_at_all():
    """`Cell(0.00, ...)` is not a zero-wide cell to either library: FPDF's
    `Cell` and TCPDF's `getCellCode` both read `w == 0` as "stretch to the
    right margin". So a filler for a gap that rounded away to 0.00mm did
    not step the cursor by nothing -- it threw the cursor to the right
    margin, and every cell chained after it in that row was drawn past the
    page edge, where neither a reader nor `pdftotext` can find it.

    `tes6`'s page-number footer is the real instance: a 0.01pt gap between
    `Halaman/` and `Page` (0.0035mm -> 0.00) put `: 1/2` at x=593.32pt on
    a 595.28pt page. The string was emitted into the PHP exactly once and
    never appeared in the render -- the content loss no IR-level metric
    can see, because in the IR it is present and inside its own box.

    A 2.25pt gap still steps, so the fix drops only what measures nothing.

    Catches: emitting the filler whenever the raw gap is positive, which
    is what `if gap > 0` alone did -- the rounding to millimetres happens
    after that test, so a sub-0.0142pt gap sailed straight through it."""
    font = template._State(("times", 9.0))
    lines = template._row_lines(_gap_row(0.01), font, "$r_width")
    assert not any("Cell(0.00," in line for line in lines)
    assert "$pdf->Cell(0.79, 3.30, '', $border, 0, 'L');" in lines
    # the run after the dropped filler still carries its own width, so the
    # chain reaches `: 1/2` at the same offset the source measured.
    assert "$pdf->Cell(6.52, 3.30, 'Page', $border, 0, 'L');" in lines
    assert "$pdf->Cell(5.73, 3.30, ': 1/2', $border, 1, 'L');" in lines


def test_a_measurable_gap_still_steps_the_cursor():
    """The other side of the same boundary: only a gap that rounds to
    nothing is dropped. 0.02pt is 0.01mm, which `Cell` steps normally, and
    the footer's real 2.25pt gap is untouched.

    Catches: skipping every filler, or widening the threshold so that real
    sub-millimetre spacing is silently swallowed too."""
    font = template._State(("times", 9.0))
    lines = template._row_lines(_gap_row(0.02), font, "$r_width")
    assert "$pdf->Cell(0.01, 3.30, '', $border, 0, 'L');" in lines
    assert "$pdf->Cell(0.79, 3.30, '', $border, 0, 'L');" in lines


def _centred_chain_row(align="center", width=154.35):
    """tes7 page 1's `b04`: one centred line set in two faces.

    'Dengan ini memberikan kepada' is bold and the ',' after it is roman,
    so the line arrives as two runs and `rows.group` makes them one row of
    two cells. The source draws it at x 351.05-508.05 on an 841.92pt
    landscape page; the two runs abut, so no stepper cell separates them.
    """
    def cell(x, w, text, style):
        return {"x": x, "w": w, "text": text, "family": "helvetica",
                "style": style, "size": 10.08}

    first = cell(351.05, width, "Dengan ini memberikan kepada", "B")
    second = cell(first["x"] + first["w"], 2.81, ",", "")
    return {"cells": [first, second], "align": align,
            "gap_before": 0.0, "top": 156.46, "bottom": 166.54}


def _tes7_vars():
    """tes7 page 1's layout block: a 841.92pt landscape page, margin 89.04pt."""
    return {"mar_side": 31.41, "mar_side_pt": 89.04, "r_width": 234.19}


def test_a_centred_chain_row_is_padded_to_the_middle_of_the_column():
    """A centred row of ONE cell is emitted `$r_width` wide and 'C' centres
    it for free. A CHAIN cannot use that path -- each cell is measured tight
    around its own text, so 'C' inside one only centres that text in its own
    box and the chain as a whole starts at the left margin.

    tes7 page 1's "Dengan ini memberikan kepada," is exactly that row, and
    it rendered at x=90.58pt against the source's 351.05 -- 260pt left,
    measured centre 274.7 against every other centred row's 420.96.

    54.45mm + 0.99mm of chain in a 234.19mm column leaves 178.75mm of
    slack, so the pad is half of it. It is emitted as an EXPRESSION, not
    the measured 89.38mm, so the row re-centres when `$mar_side` is edited
    -- the same property a single-cell centred row gets from `$r_width`.

    Catches: leaving a multi-cell centred row flush to the left margin."""
    font = template._State(("times", 9.0))
    lines = template._row_lines(_centred_chain_row(), font, "$r_width",
                                v=_tes7_vars())
    pad = lines.index("$pdf->Cell(($r_width - 55.44) / 2, 3.56, '', "
                      "$border, 0, 'L');")
    assert lines[pad + 1] == "$pdf->SetFont('helvetica', 'B', 10.08);"
    assert lines[pad + 2] == ("$pdf->Cell(54.45, 3.56, "
                              "'Dengan ini memberikan kepada', $border, 0, "
                              "'C');")
    assert lines[-1] == "$pdf->Cell(0.99, 3.56, ',', $border, 1, 'C');"


def test_a_left_aligned_chain_row_keeps_its_measured_indent():
    """The negative half: the centring pad fires on 'C' only. A left-aligned
    chain is held where the source measured it by `_lead_pad`, which is a
    different number -- 92.43mm, the row's own x, not half the slack.

    Catches: centring every chain row, which would drag tes6's page-number
    footer and ijazah1's DEKAN/REKTOR pair off their measured positions."""
    font = template._State(("times", 9.0))
    lines = template._row_lines(_centred_chain_row(align="left"), font,
                                "$r_width", v=_tes7_vars())
    assert lines[0] == "$pdf->Cell(92.43, 3.56, '', $border, 0, 'L');"
    assert not any("$r_width -" in line for line in lines)


def test_a_centred_chain_wider_than_the_column_gets_no_pad():
    """There is no slack to centre in, and half a negative slack is a pad
    that pushes the row off the left edge of the page. `_centre_pad` returns
    0.0 and nothing is emitted -- the row starts at the margin, which is as
    close to centred as a chain that wide can be.

    Catches: emitting `Cell(-12.34, ...)`, or a `Cell(0.00, ...)` that both
    libraries read as "stretch to the right margin"."""
    font = template._State(("times", 9.0))
    row = _centred_chain_row(width=680.0)
    lines = template._row_lines(row, font, "$r_width", v=_tes7_vars())
    assert lines[0] == "$pdf->SetFont('helvetica', 'B', 10.08);"
    assert not any("$r_width -" in line for line in lines)
    assert template._centre_pad(240.0, _tes7_vars()) == 0.0


class _FakePack:
    """The three reads `common._template_rows` makes, and nothing else.

    A real docpack cannot be built for this shape: tes3's top line is ONE
    block holding both the national diploma number and the transcript
    number, and the ingest block grouper splits a synthetic pair drawn that
    far apart into two blocks, which is a different shape entirely. The
    geometry below is tes3 page 1's own, read off
    `pages/0001.{blocks,lines}.json`.
    """

    def __init__(self, blocks, lines, width):
        self._blocks, self._lines, self._width = blocks, lines, width

    def page_blocks(self, n):
        return self._blocks

    def page_lines(self, n):
        return self._lines

    def manifest(self):
        return {"pages_index": [{"n": 1, "width": self._width}]}


def _tes3_header_pack():
    """tes3 page 1 reduced to the blocks that decide the two verdicts.

    `b01` is the header line at 31.18-586.05 and `b05` the biodata block at
    31.18-337.67; both are body, so `text_column` takes its min and max
    from them and the column IS 31.18-586.05. `b01` therefore fills the
    column exactly -- the circular evidence `infer_alignment` reads as
    centred, because two margins of zero agree.

    `b02` is the masthead, a HEADING and so no part of the column, genuinely
    centred inside it at 190.23-419.21 against a column centre of 308.62.
    """
    blocks = [
        {"id": "p0001_b01", "role": "body",
         "bbox": [31.18, 31.47, 586.05, 39.47]},
        {"id": "p0001_b02", "role": "heading",
         "bbox": [190.23, 99.86, 419.21, 112.86]},
        {"id": "p0001_b05", "role": "body",
         "bbox": [31.18, 201.55, 337.67, 209.55]},
    ]
    lines = [{"block": b["id"], "bbox": b["bbox"]} for b in blocks]
    return _FakePack(blocks, lines, 609.45)


def _prose_run(x, y, w, text):
    return {"op": "run", "x": x, "y": y, "w": w, "h": 8.0, "text": text,
            "family": "helvetica", "style": "B", "size": 8.0,
            "color": "#000000", "align": "L"}


def test_a_full_width_header_pair_keeps_its_measured_offsets():
    """tes3 page 1's top line: the national diploma number at the left
    margin and the transcript number out at the right, one line of two runs
    spanning 31.18-586.05 of a column measured at 31.18-586.05.

    `infer_alignment` called the block centred -- two margins of zero pass
    its centre test -- and template mode then re-centred each run inside
    its own measured box, starting the left one at x=112.35pt instead of
    31.18. Absolute mode, which pins each run at its own x, was already
    right; template was the mode that disagreed with it.

    Catches: the 'C' pair, and any future promotion that re-centres a row
    whose own edges are the ones the column was measured from."""
    ops = [_prose_run(31.18, 31.47, 348.66,
                      "Nomor Ijazah Nasional : 041087142012025100009"),
           _prose_run(379.84, 31.47, 206.21,
                      "Nomor Transkrip :FIKes/Transkrip/2025/02/000260")]
    built = common._template_rows(_tes3_header_pack(), 1, ops)
    assert len(built) == 1
    assert built[0]["align"] == "left"
    assert len(built[0]["cells"]) == 2


def test_a_masthead_inset_from_both_column_edges_is_still_centred():
    """The other side of the boundary, on the same page. tes3's masthead is
    a heading, so it is no part of the column, and it sits at 190.23-419.21
    with margins of 159.05 and 166.84 against a column of 31.18-586.05 --
    inset from both edges and centred on the page.

    Catches: demoting every centred block, which would pin the masthead to
    its measured x and stop it re-centring when a bound value changes
    length -- the whole reason template mode has a 'C' path."""
    ops = [_prose_run(190.23, 99.86, 228.98, "UNIVERSITAS 'AISYIYAH BANDUNG")]
    built = common._template_rows(_tes3_header_pack(), 1, ops)
    assert built[0]["align"] == "center"


def test_a_template_grid_emits_each_cells_measured_align_code(tmp_path):
    """Template mode reads the same `aligns` matrix absolute mode reads,
    through the same `emit.cell_align`, so one grid cannot come out
    aligned two ways by the two modes. It is a per-CELL answer here,
    unlike a flowing text row's single `row["align"]`: the sources centre
    a table's headings and its short values but range the course-name
    column left, and one row has to carry both.

    Catches: keeping the flowing grid on the constant 'L' after absolute
    mode learned the measured alignment, which leaves the two modes
    disagreeing about the same table."""
    import sys
    sys.path.insert(0, "tests")
    from test_codegen_ops import _grade_cells, _table_pack
    rows = [["No", "Mata Kuliah", "SKS"],
            ["1", "KIMIA DASAR 1", "3"],
            ["2", "FISIKA DASAR I", "2"]]
    pack, _entry = _table_pack(tmp_path, rows, _grade_cells(), name="tpl_align")
    php = template.generate(common.build_ir(pack, mode="template"))
    assert "'No', 0, 0, 'C');" in php
    grid = php[php.index("'No'"):]
    heading = grid[:grid.index("'KIMIA DASAR 1'")]
    assert "'Mata Kuliah', 0, 0, 'C');" in heading
    assert "'KIMIA DASAR 1', 0, 0, 'L');" in grid
    assert "'1', 0, 0, 'C');" in grid


# --- the anchored layer and the flow must agree ------------------------
#
# Template mode draws boxes, rules and images at the source's own
# millimetre coordinates (`_graphic_lines`) and then flows the text past
# them. Nothing moves an anchored graphic, so the only way the two layers
# can line up is for the flow to start where the page was measured. These
# cover both halves of that: the page's own top (`_page_top_lines`) and a
# break trigger that does not fire inside a page the source held in one
# (`_bottom_margin`).

BODY_H = 15.12          # pt, one line -> 5.33mm
PAGE_W, PAGE_H = 595.28, 841.89   # pt -> 210.00 x 297.00mm


def _flow_row(top, height=BODY_H, x=71.04, text="x", size=15.12):
    """One measured visual row, shaped as `common._template_rows` leaves it.

    `size` is the cell's font in points, and it is separate from `height`
    because TCPDF raises any `Cell` shorter than its own font to the
    font's height -- see `template._taken_height`. A test that shrinks
    `height` below the default 15.12 and means the row to advance by the
    height it asked for has to say so here.
    """
    cell = {"op": "run", "x": x, "y": top, "w": 50.0, "h": height,
            "text": text, "family": "helvetica", "style": "", "size": size,
            "color": "#000000", "align": "L"}
    return {"top": top, "bottom": top + height, "cells": [cell],
            "gap_before": 0.0, "align": "left", "anchor": False,
            "block": None, "kind": "text"}


def _flowing_page(n, tops, *, box=None, height=BODY_H, page_height=PAGE_H,
                  size=15.12):
    """A page of measured rows, optionally framed by an anchored box.

    `box` is `(x, y, w, h)` in points, the geometry `_graphic_lines` turns
    into a `Rect` -- the decoration whose agreement with the flow is the
    thing under test.

    `size` is passed straight to `_flow_row`; see there for why it is not
    just `height`.
    """
    built = []
    previous = None
    for top in tops:
        row = _flow_row(top, height=height, size=size)
        if previous is not None:
            gap = top - previous
            row["gap_before"] = round(gap, 2) if gap >= 1.0 else 0.0
        previous = row["bottom"]
        built.append(row)
    ops = [cell for row in built for cell in row["cells"]]
    if box:
        ops = [{"op": "box", "x": box[0], "y": box[1], "w": box[2],
                "h": box[3], "stroke": "#000000", "fill": None,
                "width": 0.5}] + ops
    return {"n": n, "width": PAGE_W, "height": page_height, "orient": "P",
            "ops": ops, "rows": built}


def _two_page_ir():
    """Page 1 starts 200pt down; page 2 starts 34.02pt down inside a box.

    The shape tes6 has and the shape that broke: `$mar_top` is page 1's
    70.56mm, page 2 was measured at 12.00mm, and page 2's frame is drawn
    at 10.00mm whatever the flow does.
    """
    return {"source": "x.pdf", "pages": [
        _flowing_page(1, [200.0, 220.0]),
        _flowing_page(2, [34.02, 54.02], box=(22.68, 28.35, 549.92, 60.0))]}


def test_a_page_measured_above_page_ones_top_is_put_back_there():
    """34.02pt is 12.00mm; `$mar_top` is page 1's 200pt -> 70.56mm. Without
    the `SetY` page 2's first row flows 58.56mm below where it was
    measured, while `_graphic_lines` keeps drawing that page's frame at
    10.00mm -- an empty box at the top of the page and its content below
    it, which is exactly what tes6 page 2 rendered.

    Catches: applying page 1's top margin to every page, which is what
    `SetMargins($mar_side, $mar_top, $mar_side)` does on its own."""
    php = template.generate(_two_page_ir())
    assert "$mar_top   = 70.56;   // mm" in php
    page_two = php[php.rindex("$pdf->AddPage();"):]
    assert "$pdf->SetY(12.00);" in page_two


def test_the_restored_top_lands_the_first_row_inside_its_own_box():
    """The defect stated as the relation it broke. The frame is drawn at
    10.00mm and the first row was measured at 12.00mm, 2.00mm inside it;
    the emitted file has to reproduce that 2.00mm, not 60.56mm of it.

    Asserted on the emitted numbers rather than a rendered page because
    that is where the two layers meet: `Rect` takes the box's own y and
    the cursor takes `SetY`'s.

    Catches: a `SetY` computed from anything but the page's own first row
    -- page 1's margin, the box's y, or the page's first GRAPHIC."""
    php = template.generate(_two_page_ir())
    page_two = php[php.rindex("$pdf->AddPage();"):]
    assert "$pdf->Rect(8.00, 10.00, 194.00, 21.17, 'D');" in page_two
    assert "$pdf->SetY(12.00);" in page_two
    # and the flow starts before the frame is drawn, so re-reading the
    # file top to bottom the two are stated together.
    assert page_two.index("$pdf->SetY(") < page_two.index("$pdf->Rect(")


def test_a_page_that_starts_where_page_one_does_gets_no_set_y():
    """The negative half. A document whose pages share a top margin is the
    common case and must not gain a redundant `SetY` on every page -- this
    file is meant to be read and edited.

    Catches: emitting the call unconditionally, or comparing floats that
    agree to more places than the 2dp the file can express."""
    ir = {"source": "x.pdf", "pages": [_flowing_page(1, [200.0, 220.0]),
                                       _flowing_page(2, [200.0, 220.0])]}
    php = template.generate(ir)
    assert "$pdf->SetY(" not in php


def test_the_mode_still_emits_no_set_x_or_set_xy():
    """`SetY` is the one vertical placement this mode may emit and only at
    a page's top. The horizontal ban is unchanged: a `SetX` would freeze a
    row against the re-centring that is the point of the mode.

    Catches: reaching for `SetXY` to place the page top, which would pin
    the row's x as well."""
    php = template.generate(_two_page_ir())
    assert "SetXY(" not in php
    assert "SetX(" not in php
    assert php.count("$pdf->SetY(") == 1


# --- the break trigger --------------------------------------------------


def test_the_break_trigger_is_the_bottom_margin_not_the_top_one():
    """`SetAutoPageBreak` used to be handed `$mar_top`, which is the
    distance from the paper's top edge to the first line -- on tes6,
    55.71mm, so the break fired 55.71mm above the bottom edge and split a
    49-row transcript across two pages it never occupied.

    Catches: restoring `$mar_top` here, and dropping `$mar_bot` from the
    config block, which would leave the emitted file referencing an
    undefined variable."""
    php = template.generate(_two_page_ir())
    assert "$pdf->SetAutoPageBreak(true, $mar_bot);" in php
    assert "$pdf->SetAutoPageBreak(true, $mar_top);" not in php
    assert "$mar_bot   = " in php


def test_no_page_flows_past_its_own_break_trigger():
    """The invariant the whole calculation exists for, stated once and
    checked against a real document: the last row of every page ends above
    `$p_height - $mar_bot`, so nothing the generator emitted can trip the
    break it also emitted.

    Catches: a trigger derived from the source's geometry instead of the
    flow's -- see `_row_advance` for the 0.36mm those two differ by."""
    ir = _two_page_ir()
    php = template.generate(ir)
    variables = template.layout_vars(ir["pages"][0])
    variables["mar_bot"] = template._document_bottom_margin(ir["pages"], 0.0)
    trigger = variables["p_height"] - variables["mar_bot"]
    for page in ir["pages"]:
        assert template._flow_bottom(page) <= trigger
    assert f"$mar_bot   = {variables['mar_bot']:.2f};   // mm" in php


def test_the_trigger_clears_the_flows_bottom_and_not_the_sources():
    """60 rows of 10.00pt: each is emitted as 3.53mm, a 0.0022mm ROUNDING
    UP of the 3.5278mm it was measured at, and the cursor accumulates
    every one of them. The flow therefore ends at 221.80mm while the
    source's own last baseline is 221.67mm -- 0.13mm higher. A trigger set
    from the source geometry would sit between the two and break the page
    on its last row.

    This is the same arithmetic that put tes6's `NA : Nilai Angka` alone
    on a page of its own after the first attempt at this fix.

    Catches: `mm(max(y + h))` in place of a measured flow, and rounding
    the margin to 2dp instead of flooring it."""
    page = _flowing_page(1, [28.35 + 10.0 * i for i in range(60)], height=10.0,
                         size=10.0)
    source_bottom = template.mm(28.35 + 10.0 * 60)
    flow_bottom = template._flow_bottom(page)
    assert source_bottom == 221.67
    assert flow_bottom == 221.80
    trigger = template.mm(PAGE_H) - template._bottom_margin(page)
    assert flow_bottom <= trigger


def test_the_flow_counts_the_height_tcpdf_takes_not_the_one_asked_for():
    """`tes.pdf` in `--mode template` rendered on TWO pages where the
    source and `--mode absolute` both render on one, dropping
    'NIP 198608172021211001' onto the second.

    TCPDF's `Cell()` raises any height below the font's own, silently, in
    `Cell()` itself -- and the generated file sets `setCellHeightRatio(1)`
    and `SetCellPadding(0)`, so that floor is exactly the font size. One
    cell in `tes`'s transcript is asked for at 3.00mm under a 9pt face
    and takes 3.175, and one text row at 3.88mm under an 11pt face takes
    3.8806. Together 0.1756mm, which the flow's bottom did not count: its
    margin came out 47.90mm, putting the break trigger at 285.10mm on a
    333mm page, 0.59mm ABOVE the source's own last line at 285.69.
    Measured by tracing the generated PHP's own `GetY()` against a
    simulation of it: with the floor the two agree to 281.2956mm exactly,
    and every row lands on page 1.

    Catches: `sum(mm(height) ...)` reading only the heights asked for.
    """
    import pytest

    rows = [_flow_row(100.0, height=10.0, size=10.0),
            _flow_row(110.0, height=10.0, size=15.0)]
    page = {"n": 1, "width": PAGE_W, "height": PAGE_H, "orient": "P",
            "ops": [c for row in rows for c in row["cells"]], "rows": rows}
    # 10pt taken as 10pt, then 10pt taken as the 15pt face's height.
    assert template._flow_bottom(page) == pytest.approx(
        template.mm(100.0) + template.mm(10.0) + template.mm(15.0), abs=0.01)

    # A row taller than its font is untouched.
    assert template._taken_height(20.0, [{"size": 9.0}]) == 20.0
    # And a row with no font to floor against keeps what it asked for.
    assert template._taken_height(3.0, []) == 3.0
    # A grid row's fonts arrive as (family, style, size) triples.
    assert template._taken_height(8.5, [("times", "", 7.0),
                                        ("times", "B", 9.0)]) == 9.0


def test_the_bottom_margin_is_the_tightest_page_not_page_ones():
    """Unlike `$mar_side` and `$mar_top`, this one cannot be page 1's. A
    top margin that is wrong for a page displaces it and `_page_top_lines`
    puts it back; a trigger that is wrong for a page tears that page in
    half. Page 2 here reaches 60pt lower than page 1, so page 2 sets it.

    Catches: `layout_vars(first)["mar_bot"]` reaching the config block
    unmodified."""
    ir = {"source": "x.pdf", "pages": [
        _flowing_page(1, [200.0, 220.0]),
        _flowing_page(2, [200.0, 280.0])]}
    php = template.generate(ir)
    assert template._bottom_margin(ir["pages"][0]) == 213.06
    assert template._bottom_margin(ir["pages"][1]) == 191.89
    assert "$mar_bot   = 191.89;   // mm" in php


def test_an_overlapping_row_does_not_lengthen_the_flow():
    """`tes9`'s certificate, reduced to the shape that broke it. The
    source prints a label and the taller value beside it as two rows
    whose boxes CROSS: here the second row's top is 6pt above the
    first's bottom.

    A row's gap used to be clamped at zero, so the flow banked the
    overlap as height it never gives back and every row below it sat
    that much lower. Six such crossings on tes9's one page came to
    23.97pt, and the flow ran 7.87mm past a 210.01mm page: the
    generated file rendered on TWO pages where the source and
    `--mode absolute` both render on one. With the overlap carried as a
    negative `Ln()` the same file measures 209.42mm and fits.

    Catches: re-flattening the gap, and leaving `_row_advance` reading
    only positive gaps."""
    import pytest

    rows_in = [_flow_row(100.0, height=20.0, size=20.0),
               _flow_row(114.0, height=10.0, size=10.0)]
    rows_in[1]["gap_before"] = round(114.0 - 120.0, 2)
    page = {"n": 1, "width": PAGE_W, "height": PAGE_H, "orient": "P",
            "ops": [c for row in rows_in for c in row["cells"]],
            "rows": rows_in}

    # The flow ends where the second row does, not 6pt lower. Within the
    # 0.01mm the per-row 2dp conversion costs -- see `_row_advance`.
    assert template._flow_bottom(page) == pytest.approx(template.mm(124.0),
                                                        abs=0.02)
    php = template.generate({"source": "x.pdf", "pages": [page]})
    assert "$pdf->Ln(-2.12);" in php


def test_a_page_that_places_nothing_does_not_drag_the_trigger_down():
    """ijazah1's page 2 has no runs at all. A blank page measures no
    clearance rather than a clearance of zero, and taking the minimum over
    a 0.00 would put the trigger on the paper's bottom edge for the whole
    document.

    Catches: returning 0.0 from `_bottom_margin` for an empty page and
    letting the minimum swallow it."""
    blank = {"n": 2, "width": PAGE_W, "height": PAGE_H, "orient": "P",
             "ops": [], "rows": []}
    assert template._bottom_margin(blank) is None
    ir = {"source": "x.pdf", "pages": [_flowing_page(1, [200.0, 220.0]),
                                       blank]}
    assert "$mar_bot   = 213.06;   // mm" in template.generate(ir)


# --- TCPDF's own cell model ---------------------------------------------


def test_a_tcpdf_template_flattens_its_cell_padding_and_height_floor():
    """Every height in this file is a measured millimetre and the flow
    depends on a `Cell` advancing by exactly that. TCPDF's defaults do
    not: `cell_padding` is derived from the font size and `cell_height_ratio`
    (1.25) raises anything shorter than a leaded line. tes6's 9pt rows are
    3.17mm against TCPDF's 3.97mm floor, so the text walked ~48mm clear of
    the anchored boxes by the foot of a 60-row page and spilled onto two
    pages the source never had.

    FPDF reaches the same flat cell through its own subclass (see
    `emit.fpdf_subclass_lines`); what it must NOT be handed is either of
    TCPDF's own method names, neither of which it defines --
    `SetCellPadding` takes one argument and `setCellHeightRatio` does not
    exist at all, so the generated file would die on an undefined method.

    Catches: emitting TCPDF's calls for FPDF, and dropping the padding
    call from the FPDF branch, which left the two targets a millimetre
    apart on every left-aligned cell."""
    ir = _two_page_ir()
    tcpdf = template.generate(ir, class_name="TCPDF")
    assert "$pdf->SetCellPadding(0);" in tcpdf
    assert "$pdf->setCellHeightRatio(1);" in tcpdf
    assert tcpdf.index("SetCellPadding") < tcpdf.index("$pdf->AddPage();")
    fpdf = template.generate(ir)
    assert "SetCellPadding(" not in fpdf
    assert "setCellHeightRatio" not in fpdf
    assert "$pdf->setCellPaddings(0, 0, 0, 0);" in fpdf
    assert fpdf.index("setCellPaddings(0") < fpdf.index("$pdf->AddPage();")


# --- two tables side by side in the source -------------------------------


def _side_by_side_ir(tmp_path, maker):
    from dockit.ingest import ingest
    src = maker(tmp_path / "t.pdf")
    ingest(src, tmp_path / "dp")
    return common.build_ir(DocPack.open(tmp_path / "dp"), mode="template")


def _table_rows(ir):
    return [row for page in ir["pages"] for row in page["rows"]
            if row.get("kind") == "table"]


def test_two_side_by_side_tables_become_one_grid(tmp_path):
    """Template mode flows: a row is a Cell chain ended by Ln, so two table
    ops emitted one after the other STACK, and the second one's text lands
    a whole table-height below the grid the anchored layer drew for it.
    tes2 rendered its right-hand course column as an empty 21-row box on
    page 1 with the rows' text alone on page 2, and took four pages for a
    two-page source.

    The only thing this vocabulary can put side by side is one row running
    all the way across, so the band becomes one grid: both members'
    columns, a gutter column between them, both members' text on the SAME
    grid row.

    Catches: emitting the band as two ops again."""
    from tests import fixtures
    ir = _side_by_side_ir(tmp_path, fixtures.make_side_by_side_tables_pdf)
    grids = _table_rows(ir)
    assert len(grids) == 1
    op = grids[0]["op"]
    truth = fixtures.GROUND_TRUTH["side_by_side_tables"]
    # 3 + gutter + 3
    assert len(op["widths"]) == 7
    assert op["rows"][0] == truth["left_header"] + [""] + truth["right_header"]
    for index, (left, right) in enumerate(
            zip(truth["left_rows"], truth["right_rows"]), start=1):
        assert op["rows"][index] == left + [""] + right


def test_the_gutter_between_two_side_by_side_tables_is_a_real_column(tmp_path):
    """The two halves are 100pt apart in the fixture. Without a column of
    that width the right half slides left into the left half's grid, which
    is a text-over-rules mismatch rather than a missing one and so much
    harder to see.

    Catches: concatenating the two members' columns edge to edge."""
    from tests import fixtures
    ir = _side_by_side_ir(tmp_path, fixtures.make_side_by_side_tables_pdf)
    op = _table_rows(ir)[0]["op"]
    assert op["widths"][3] == 100.0
    assert all(row[3] == "" for row in op["rows"])


def test_the_shorter_half_is_padded_and_the_taller_half_keeps_its_rows(tmp_path):
    """The right half has one data row against the left half's three. The
    merged grid is as tall as the taller member; the shorter member's
    missing rows are empty cells, not dropped rows of the taller one.

    Catches: truncating the band to the shorter member's row count."""
    from tests import fixtures
    ir = _side_by_side_ir(tmp_path,
                          fixtures.make_side_by_side_uneven_tables_pdf)
    op = _table_rows(ir)[0]["op"]
    truth = fixtures.GROUND_TRUTH["side_by_side_uneven_tables"]
    assert len(op["rows"]) == 1 + len(truth["left_rows"])
    assert [row[:3] for row in op["rows"]] == (
        [truth["left_header"]] + truth["left_rows"])
    assert op["rows"][1][4:] == truth["right_rows"][0]
    assert [row[4:] for row in op["rows"][2:]] == [["", "", ""], ["", "", ""]]


def test_two_stacked_tables_are_not_merged(tmp_path):
    """The false-positive guard. Two tables on one page with real vertical
    margin between them are two tables, and flowing them one after the
    other is already right.

    Catches: merging on 'more than one table op' alone."""
    from tests import fixtures
    ir = _side_by_side_ir(tmp_path, fixtures.make_stacked_tables_pdf)
    assert len(_table_rows(ir)) == 2


def test_a_summary_box_beside_a_tall_table_is_not_merged(tmp_path):
    """The band comes from `ingest.tables.detect_adjacent`'s `adjacent`
    link, not from a second geometry rule written here, so template mode
    inherits that detector's calibration -- including its rejection of a
    short box parked inside a tall table's vertical band.

    Catches: re-deriving side-by-side-ness from op geometry, where a
    contained box scores a 1.0 overlap against its own height."""
    from tests import fixtures
    ir = _side_by_side_ir(tmp_path,
                          fixtures.make_summary_box_beside_tall_table_pdf)
    assert len(_table_rows(ir)) == 2


def test_a_grade_legend_beside_a_course_list_is_not_merged(tmp_path):
    """The other calibrated false positive: same column count, same
    geometry band, different header text.

    Catches: merging on geometry and column count without the header
    check `detect_adjacent` makes."""
    from tests import fixtures
    ir = _side_by_side_ir(tmp_path,
                          fixtures.make_grade_legend_beside_courses_pdf)
    assert len(_table_rows(ir)) == 2


def test_a_side_by_side_band_emits_both_halves_between_one_line_break(tmp_path):
    """The point of the merge, in the emitted PHP: one grid row's cells
    run left half, gutter, right half, and only the LAST of them carries
    ln=1. Two ops would put an ln=1 at the end of every left-half row and
    the right half would begin a table-height lower.

    Catches: a merge that reaches the IR but not the Cell chain."""
    from tests import fixtures
    ir = _side_by_side_ir(tmp_path, fixtures.make_side_by_side_tables_pdf)
    php = template.generate(ir)
    lines = [line for line in php.splitlines() if line.startswith("$pdf->Cell(")]
    first = next(index for index, line in enumerate(lines) if "'A1'" in line)
    same_row = lines[first:]
    breaks = [index for index, line in enumerate(same_row)
              if line.rstrip().endswith("1, 'L');")
              or line.rstrip().endswith("1, 'C');")]
    assert breaks, "no line break after the row holding 'A1'"
    assert any("'B1'" in line for line in same_row[:breaks[0] + 1])


def test_a_taller_row_in_one_half_spans_the_boundaries_of_the_other(tmp_path):
    """tes2's left course column wraps four names into double-height rows
    where the right column does not, so the two halves do NOT share a row
    grid. The merged grid is laid on the UNION of both halves' boundaries
    and a source row covering two of them becomes a rowspan -- machinery
    `_table_lines` already has.

    Measured on the real document rather than a fixture: the synthetic
    side-by-side fixtures are deliberately row-for-row alike, which is the
    case this does not exercise."""
    band = [
        {"op": "table", "id": "t01", "adjacent": None, "x": 0.0, "y": 0.0,
         "rows": [["a"], ["b"]], "widths": [50.0], "heights": [20.0, 10.0],
         "tops": [0.0, 20.0], "fonts": [[["helvetica", "", 8.0]]] * 2,
         "borders": [[""]] * 2, "colors": [[None]] * 2,
         "aligns": [["left"]] * 2, "spans": [[[1, 1]]] * 2},
        {"op": "table", "id": "t02", "adjacent": "t01", "x": 60.0, "y": 0.0,
         "rows": [["x"], ["y"], ["z"]], "widths": [50.0],
         "heights": [10.0, 10.0, 10.0], "tops": [0.0, 10.0, 20.0],
         "fonts": [[["helvetica", "", 8.0]]] * 3, "borders": [[""]] * 3,
         "colors": [[None]] * 3, "aligns": [["left"]] * 3,
         "spans": [[[1, 1]]] * 3},
    ]
    merged = common._merge_band(band)
    assert merged["heights"] == [10.0, 10.0, 10.0]
    assert merged["rows"] == [["a", "", "x"], ["", "", "y"], ["b", "", "z"]]
    # "a" covers two of the union's rows; the row it covers is marked as
    # spanned-over so the grid steps past it exactly once.
    assert merged["spans"][0][0] == [1, 2]
    assert merged["spans"][1][0] == [0, 0]
    assert merged["spans"][2][0] == [1, 1]


def test_a_merged_band_is_disclosed_on_the_receipt(tmp_path):
    """Merging two tables into one grid changes STRUCTURE, and `codegen`
    can run against a docpack built in another session where nobody saw
    ingest's own side-by-side warning. The reader of THIS receipt is the
    one who has to check the two halves' columns line up.

    Catches: a silent merge, and a warning on `absolute`, which emits each
    table at its own SetXY and merges nothing."""
    from tests import fixtures
    ir = _side_by_side_ir(tmp_path, fixtures.make_side_by_side_tables_pdf)
    assert any("sit side-by-side" in warning for warning in ir["warnings"])
    absolute = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    assert not any("sit side-by-side" in w for w in absolute["warnings"])


def _coloured_row(color, text="Jezy M 1", top=100.0):
    """One tes9-shaped row of one cell, set in `color`.

    tes9 page 1 draws "Jezy M 1" three times: once as the visible name and
    twice in pure white, an underlay the source places for alignment. The
    white ones are what template mode used to print in black.
    """
    cell = {"x": 40.0, "w": 60.0, "text": text, "family": "helvetica",
            "style": "", "size": 9.0, "color": color}
    return {"cells": [cell], "align": "left", "gap_before": 0.0,
            "top": top, "bottom": top + 10.0}


def _coloured_ir(*pages):
    """An IR whose pages hold exactly the rows given, one row list a page."""
    def op(cell, row):
        return dict(cell, op="run", y=row["top"], h=row["bottom"] - row["top"])

    return {"source": "tes9.pdf", "warnings": [], "pages": [
        {"orient": "P", "width": 595.28, "height": 841.89,
         "rows": list(page),
         "ops": [op(cell, row) for row in page for cell in row["cells"]]}
        for page in pages]}


def test_a_white_run_is_coloured_and_the_next_run_is_reset():
    """Template mode emitted no `SetTextColor` at all until tes9, whose
    white "Jezy M 1" underlay was therefore drawn in whatever colour was
    last in effect -- black, the colour a document opens in -- printing a
    stray name over the "Direktur,/Director," signature line. Absolute
    mode has always coloured its runs
    (`emit._State.text_color_line`); this is that rule, at the same
    `geometry.rgb` parsing so the two modes cannot disagree about a hex.

    Catches: emitting the white and never resetting it, which would turn
    every row BELOW the underlay invisible instead of the underlay
    itself."""
    state = template._State(("times", 9.0))
    white = template._row_lines(_coloured_row("#ffffff"), state, "$r_width")
    black = template._row_lines(_coloured_row("#000000"), state, "$r_width")
    cell = "$pdf->Cell($r_width, 3.53, 'Jezy M 1', $border, 1, 'L');"
    assert "$pdf->SetTextColor(255, 255, 255);" in white
    assert white.index("$pdf->SetTextColor(255, 255, 255);") < white.index(cell)
    assert "$pdf->SetTextColor(0, 0, 0);" in black
    assert black.index("$pdf->SetTextColor(0, 0, 0);") < black.index(cell)


def test_black_text_emits_no_colour_statement_at_all():
    """The negative half, and the reason `_State` starts at black where
    `emit._State` starts at "unknown": both libraries open a document in
    black, so a document whose text is all black is already in the colour
    it wants and a statement saying so is noise in a file meant to be
    hand-edited. An ABSENT colour means black too (`geometry.rgb(None)`),
    which is what every op built before colours were measured carries.

    Catches: a tracker seeded with `None`, which would state black once a
    page in all eight corpus documents that never change colour."""
    state = template._State(("times", 9.0))
    for color in ("#000000", None, ""):
        assert not any("SetTextColor" in line for line in
                       template._row_lines(_coloured_row(color), state,
                                           "$r_width"))
    assert "SetTextColor" not in template.generate(_ir())


def test_a_colour_left_in_effect_survives_the_page_break():
    """`AddPage` resets no colour in either library, so the tracker must
    not reset one either. The FACE is forgotten there -- `_State.new_page`
    -- so every page opens by naming the font it flows in, and that is the
    only half with a page's lifetime.

    Catches: building a `_State` per page, which is what this module did
    while it tracked only the face: page 2's tracker would believe black
    while the PHP was still in page 1's white, and page 2 would open
    invisible."""
    php = template.generate(_coloured_ir([_coloured_row("#ffffff")],
                                         [_coloured_row("#000000")]))
    lines = php.splitlines()
    first = lines.index("$pdf->AddPage();")
    second = lines.index("$pdf->AddPage();", first + 1)
    assert "$pdf->SetTextColor(255, 255, 255);" in lines[first:second]
    assert "$pdf->SetTextColor(0, 0, 0);" in lines[second:]
    # The face IS restated after the break, which is why the two halves
    # cannot share one lifetime.
    assert any(line.startswith("$pdf->SetFont(") for line in lines[second:])


def test_a_table_cell_carries_its_own_colour_in_template_mode():
    """The grid had the same hole the flowing rows did, and `emit.cell_color`
    reads the same matrix for both modes so one table cannot be coloured
    two ways by the two.

    Catches: colouring runs only, which leaves a coloured heading row in a
    grid black -- and leaves a grid drawn after a white run WHITE, since
    nothing else would reset it."""
    op = {"op": "table", "id": "t01", "x": 40.0, "y": 100.0,
          "rows": [["red"]], "widths": [50.0], "heights": [10.0],
          "tops": [100.0], "fonts": [[["helvetica", "", 8.0]]],
          "borders": [[""]], "colors": [["#ff0000"]],
          "aligns": [["left"]], "spans": [[[1, 1]]]}
    state = template._State(("times", 9.0))
    lines = template._table_lines({"kind": "table", "op": op,
                                   "gap_before": 0.0, "top": 100.0,
                                   "bottom": 110.0}, state)
    assert "$pdf->SetTextColor(255, 0, 0);" in lines
    assert lines.index("$pdf->SetTextColor(255, 0, 0);") < next(
        index for index, line in enumerate(lines) if "'red'" in line)
