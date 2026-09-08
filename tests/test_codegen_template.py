from dockit.codegen import common, template
from dockit.docpack import DocPack


def _ir():
    return common.build_ir(DocPack.open("ijazah1"), mode="template")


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
    absolute = common.build_ir(DocPack.open("ijazah1"), mode="absolute")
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
    5.33mm. Modal font across 23 runs is helvetica at 15.12pt, 16 of them.
    Catches: hardcoded A4 margins, or a mean font size instead of the mode."""
    v = template.layout_vars(_ir()["pages"][0])
    assert v["mar_side"] == 25.06
    assert v["mar_top"] == 18.90
    assert v["p_width"] == 330.03
    assert v["p_height"] == 215.05
    assert v["linesize"] == 5.33
    assert v["d_font"] == "helvetica"
    assert v["d_size"] == 15.12


def test_the_config_block_is_emitted_verbatim():
    """The whole block, asserted line for line -- this is the file's contract
    with whoever edits it.
    Catches: a reordered or renamed variable, and a missing points comment."""
    php = template.generate(_ir())
    for line in ("$mar_side  = 25.06;   // mm",
                 "$mar_top   = 18.90;   // mm",
                 "$p_width   = 330.03;  // mm",
                 "$p_height  = 215.05;  // mm",
                 "$r_width   = $p_width - ($mar_side * 2);",
                 "$linesize  = 5.33;    // mm",
                 "$border    = 0;",
                 "$d_font    = 'helvetica';",
                 "$d_size    = 15.12;   // POINTS, not mm"):
        assert line in php, line


def test_template_output_contains_no_setxy_and_no_points():
    """The defining property of this mode. absolute keeps SetXY; template
    must not have a single one.
    Catches: reusing emit.page_ops, which positions every op absolutely."""
    php = template.generate(_ir())
    assert php.count("SetXY(") == 0
    assert php.count("SetX(") == 0
    absolute = common.build_ir(DocPack.open("ijazah1"), mode="absolute")
    from dockit.codegen.fpdf import generate as absolute_generate
    assert absolute_generate(absolute).count("SetXY(") > 0


def test_the_document_opens_in_millimetres_at_the_measured_size():
    """Catches: emitting 'A4', or the pt page size, or the wrong orientation."""
    php = template.generate(_ir())
    assert "$pdf = new FPDF('L', 'mm', array(330.03, 215.05));" in php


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
    """Catches: a TCPDF path that diverges in the row emission itself."""
    php = template.generate(_ir(), class_name="TCPDF")
    assert "$pdf = new TCPDF('L', 'mm', array(330.03, 215.05)" in php
    assert "$pdf->Cell(19.44, 5.84, 'DEKAN', $border, 0, 'L');" in php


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
    Catches: PHP that lints but cannot run -- an undefined variable, a wrong
    argument count, a call the library does not have."""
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
