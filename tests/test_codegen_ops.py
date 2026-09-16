from dockit.codegen import fonts
from dockit.codegen import fit, ops
from dockit.docpack import DocPack


def test_map_font_reads_the_structured_style_fields():
    """Defect 4: the old mapping re-derived bold/italic by substring-
    matching the embedded name while font.bold/font.italic sat unread
    beside it."""
    assert fonts.map_font({"name": "AAAAAV+Garamond-Bold", "family": "Garamond",
                           "bold": True, "italic": False})[1] == "B"
    assert fonts.map_font({"name": "X+Whatever", "family": "Times",
                           "bold": True, "italic": True})[1] == "BI"
    assert fonts.map_font({"name": "X+Whatever", "family": "Times",
                           "bold": False, "italic": False})[1] == ""


def test_map_font_matches_the_clean_family_before_the_embedded_name():
    """'AAAAAV+Times-Bold' normalises to 'timesbold', which matches no
    alias; the family field carries the clean 'Times New Roman'."""
    family, style, warning = fonts.map_font(
        {"name": "AAAAAV+TimesLTStd-Bold", "family": "Times New Roman",
         "bold": True, "italic": False})
    assert (family, style, warning) == ("times", "B", None)


def test_map_font_falls_back_to_the_name_for_a_v1_font_record():
    """A hand-built pack's font record carries neither `family` nor the
    bold/italic booleans. The old substring heuristic survives for
    exactly that case."""
    assert fonts.map_font({"name": "ABCDEF+Helvetica-Bold"}) == (
        "helvetica", "B", None)
    assert fonts.map_font({"name": "Times-BoldItalic"}) == ("times", "BI", None)
    assert fonts.map_font({"name": "Courier"}) == ("courier", "", None)


def test_map_font_warns_by_name_when_it_cannot_map_a_family():
    """Defect 11: the fallback was silent, and the pdf-codegen skill
    documents an unmapped font as the single most common cause of a low
    similarity score."""
    family, style, warning = fonts.map_font(
        {"name": "AAAAAV+Garamond-Bold", "family": "Garamond",
         "bold": True, "italic": False})
    assert (family, style) == ("times", "B")
    assert warning == "Garamond -> times (nearest core font)"


def test_map_font_warning_names_the_embedded_font_when_family_is_absent():
    _, _, warning = fonts.map_font({"name": "ZZZZZZ+Wingdings-Nonsense"})
    assert warning == "Wingdings-Nonsense -> helvetica (core-font fallback)"


def test_map_font_tolerates_an_empty_record():
    assert fonts.map_font({})[0] == "helvetica"
    assert fonts.map_font(None)[0] == "helvetica"


def _pack(tmp_path, blocks, lines=None, pages=None, name="dp"):
    """A hand-built docpack carrying exactly the sidecars a test needs.

    Follows the idiom in tests/test_codegen_tcpdf.py:77 -- DocPack.create
    plus build_manifest -- so a test can exercise one sidecar's absence
    without ingesting a PDF for it.
    """
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", blocks)
    if lines is not None:
        pack.write_page_lines(1, lines)
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=pages or [{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0,
                         "images": 0, "heading": None, "ocr_conf": None,
                         "width": 595.28, "height": 841.89}],
        tables=[]))
    return pack


BLOCK = {"id": "p0001_b01", "page": 1, "bbox": [40.0, 100.0, 300.0, 114.0],
         "role": "body", "text": "hello", "order": 0,
         "font": {"name": "AAAA+Times", "family": "Times", "size": 12.0,
                  "bold": False, "italic": False, "color": "#000000"}}


def test_run_ops_emits_one_op_per_run_from_the_line_sidecar(tmp_path):
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [
                  {"text": "regular ", "words": [[40.0, 90.0]],
                   "font": {"name": "AAAA+Times", "family": "Times",
                            "size": 12.0, "bold": False, "italic": False,
                            "color": "#000000"}},
                  {"text": "bold", "words": [[92.0, 140.0]],
                   "font": {"name": "AAAB+Times-Bold", "family": "Times",
                            "size": 12.0, "bold": True, "italic": False,
                            "color": "#ff0000"}}]}]
    built, warnings = ops.run_ops(_pack(tmp_path, [BLOCK], lines), 1)
    assert [(op["text"], op["style"], op["x"], op["w"]) for op in built] == [
        ("regular ", "", 40.0, 50.0), ("bold", "B", 92.0, 48.0)]
    assert [op["y"] for op in built] == [100.0, 100.0]
    assert [op["h"] for op in built] == [14.0, 14.0]
    assert built[1]["color"] == "#ff0000"
    assert built[0]["align"] == "L"
    assert warnings == []


def test_run_ops_splits_a_multi_line_block_when_there_is_no_line_sidecar(tmp_path):
    """Defect 3, the largest measured fidelity loss: 5 of 13 blocks on
    ijazah1 page 1 carry embedded newlines, and the old build emitted one
    Cell per block. Neither library honours \\n inside Cell, so those
    lines overprinted on a single baseline. The degraded path must split
    too, not only the preferred one."""
    block = dict(BLOCK, text="one\ntwo\nthree",
                 bbox=[40.0, 100.0, 300.0, 142.0])
    built, warnings = ops.run_ops(_pack(tmp_path, [block], lines=[]), 1)
    assert [op["text"] for op in built] == ["one", "two", "three"]
    assert [op["y"] for op in built] == [100.0, 114.0, 128.0]
    assert [op["h"] for op in built] == [14.0, 14.0, 14.0]
    assert warnings == ["page 1: no line geometry; emitted block-level"]


def test_run_ops_gives_a_heading_implicit_bold_only_on_the_degraded_path(tmp_path):
    """Today's build adds 'B' to an unstyled heading. That guess is worth
    keeping where there is no better information, and worth dropping where
    the line sidecar reports the real face."""
    block = dict(BLOCK, role="heading", text="Title")
    built, _ = ops.run_ops(_pack(tmp_path, [block], lines=[]), 1)
    assert built[0]["style"] == "B"

    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "Title", "words": [[40.0, 90.0]],
                        "font": dict(BLOCK["font"])}]}]
    built, _ = ops.run_ops(_pack(tmp_path, [block], lines, name="d2"), 1)
    assert built[0]["style"] == ""


def test_run_ops_does_not_warn_about_a_page_with_no_blocks_at_all(tmp_path):
    """ijazah1 page 2 has zero blocks and zero lines. A blank page is not
    a degraded page, so it must not carry a degradation warning."""
    built, warnings = ops.run_ops(_pack(tmp_path, [], lines=[]), 1)
    assert built == []
    assert warnings == []


def test_run_ops_skips_the_table_stub_block(tmp_path):
    """A 'table'-role block's text is the ingest-internal
    '[table ... -- see tables/....csv]' reference (ingest/roles.py:
    make_table_stub_block), never renderable content."""
    stub = dict(BLOCK, id="p0001_b02", role="table",
                text="[table p0001_t01 -- see tables/p0001_t01.csv]",
                bbox=[40.0, 200.0, 300.0, 214.0])
    lines = [{"block": "p0001_b02", "bbox": [40.0, 200.0, 300.0, 214.0],
              "runs": [{"text": stub["text"], "words": [[40.0, 300.0]],
                        "font": dict(BLOCK["font"])}]}]
    built, _ = ops.run_ops(_pack(tmp_path, [BLOCK, stub], lines), 1)
    assert built == []

    built, _ = ops.run_ops(_pack(tmp_path, [BLOCK, stub], lines=[], name="d3"), 1)
    assert [op["text"] for op in built] == ["hello"]


def test_run_ops_skips_a_run_with_no_word_geometry(tmp_path):
    """A run's x-extent comes from its words. Without them there is no
    recoverable position, so the run is reported rather than placed at a
    guessed x."""
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "unplaceable", "words": [],
                        "font": dict(BLOCK["font"])}]}]
    built, warnings = ops.run_ops(_pack(tmp_path, [BLOCK], lines), 1)
    assert built == []
    assert warnings == ["page 1: run without word geometry skipped: "
                        "'unplaceable'"]


def test_run_ops_carries_a_font_fallback_warning_up(tmp_path):
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "hello", "words": [[40.0, 90.0]],
                        "font": {"name": "AAAA+Garamond", "family": "Garamond",
                                 "size": 12.0, "bold": False,
                                 "italic": False, "color": "#000000"}}]}]
    _, warnings = ops.run_ops(_pack(tmp_path, [BLOCK], lines), 1)
    assert warnings == ["Garamond -> times (nearest core font)"]


def test_run_ops_defaults_a_missing_font_size(tmp_path):
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "hello", "words": [[40.0, 90.0]],
                        "font": {"name": "Times", "family": "Times",
                                 "size": None}}]}]
    built, _ = ops.run_ops(_pack(tmp_path, [BLOCK], lines), 1)
    assert built[0]["size"] == ops.DEFAULT_SIZE


def test_run_ops_on_a_real_ingest_matches_the_line_count(text_pdf, tmp_path):
    """The whole point of the preferred path: more ops than the old
    block-level build produced, one per line rather than one per block."""
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    built, _ = ops.run_ops(pack, 1)
    assert len(built) >= len(pack.page_lines(1))
    assert all("\n" not in op["text"] for op in built)


def _graphics_pack(tmp_path, graphics=None, images=None, name="gp"):
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", [])
    if graphics is not None:
        pack.write_page_graphics(1, graphics)
    if images is not None:
        pack.write_page_images(1, images)
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))
    return pack


def test_graphic_ops_emits_horizontal_and_vertical_rules(tmp_path):
    """Defect 6: page_graphics had no caller in codegen at all, so table
    borders and underlines -- the dominant visual structure in this
    document family -- were absent from generated PHP."""
    pack = _graphics_pack(tmp_path, graphics={
        "rules": [{"bbox": [40.0, 200.0, 500.0, 201.0], "width": 1.42,
                   "dir": "h"},
                  {"bbox": [40.0, 200.0, 41.0, 400.0], "width": 0.0,
                   "dir": "v"}],
        "boxes": []})
    built, warnings = ops.graphic_ops(pack, 1)
    assert [(op["dir"], op["width"]) for op in built] == [("h", 1.42), ("v", 0.0)]
    assert built[0]["x"] == 40.0 and built[0]["w"] == 460.0
    assert warnings == []


def test_graphic_ops_emits_boxes_by_stroke_and_fill(tmp_path):
    pack = _graphics_pack(tmp_path, graphics={"rules": [], "boxes": [
        {"bbox": [10.0, 10.0, 100.0, 50.0], "width": 0.5,
         "stroke": True, "fill": "#eeeeee"},
        {"bbox": [10.0, 60.0, 100.0, 100.0], "width": 0.5,
         "stroke": True, "fill": None},
        {"bbox": [10.0, 110.0, 100.0, 150.0], "width": 0.0,
         "stroke": False, "fill": "#ff0000"},
    ]})
    built, _ = ops.graphic_ops(pack, 1)
    assert [(op["stroke"], op["fill"]) for op in built] == [
        (True, "#eeeeee"), (True, None), (False, "#ff0000")]


def test_graphic_ops_drops_a_box_that_is_neither_stroked_nor_filled(tmp_path):
    """It draws nothing, so emitting a Rect for it is noise in the
    generated source."""
    pack = _graphics_pack(tmp_path, graphics={"rules": [], "boxes": [
        {"bbox": [10.0, 10.0, 100.0, 50.0], "width": 0.0,
         "stroke": False, "fill": None}]})
    built, _ = ops.graphic_ops(pack, 1)
    assert built == []


def test_graphic_ops_is_empty_when_the_sidecar_is_absent(tmp_path):
    """page_graphics returns both lists empty for a pack that has no such
    file; absence is legitimate, not an error."""
    built, warnings = ops.graphic_ops(_graphics_pack(tmp_path, name="g2"), 1)
    assert (built, warnings) == ([], [])


def test_graphic_ops_infers_a_missing_direction_from_the_aspect(tmp_path):
    pack = _graphics_pack(tmp_path, graphics={
        "rules": [{"bbox": [40.0, 200.0, 500.0, 201.0], "width": 1.0}],
        "boxes": []}, name="g3")
    built, _ = ops.graphic_ops(pack, 1)
    assert built[0]["dir"] == "h"


def test_image_ops_emits_a_placement(tmp_path):
    """Defect 7: page_images had no caller in codegen, so the bytes
    write_image had already written were never referenced."""
    pack = _graphics_pack(tmp_path, images=[
        {"name": "p0001_i01.png", "bbox": [71.0, 53.6, 191.0, 113.6],
         "src": "image"}], name="i1")
    built, warnings = ops.image_ops(pack, 1)
    assert built == [{"op": "image", "name": "p0001_i01.png", "x": 71.0,
                      "y": 53.6, "w": 120.0, "h": 60.0}]
    assert warnings == []


def test_image_ops_skips_an_image_with_no_recorded_placement(tmp_path):
    """ingest records placement as optional (images.py:191 writes
    boxes.get(...), which can be None). An image without a rectangle has
    no position to draw at."""
    pack = _graphics_pack(tmp_path, images=[
        {"name": "p0001_i01.png", "bbox": None, "src": "annot"}], name="i2")
    built, warnings = ops.image_ops(pack, 1)
    assert built == []
    assert warnings == ["page 1: image p0001_i01.png has no recorded "
                        "placement; skipped"]


def test_graphic_and_image_ops_on_a_real_ingest(table_pdf, image_pdf, tmp_path):
    from dockit.ingest import ingest
    ingest(table_pdf, tmp_path / "t")
    rules, _ = ops.graphic_ops(DocPack.open(tmp_path / "t"), 1)
    assert rules, "a bordered table page should yield rules"

    ingest(image_pdf, tmp_path / "i")
    placed, _ = ops.image_ops(DocPack.open(tmp_path / "i"), 1)
    assert placed and all(op["w"] > 0 and op["h"] > 0 for op in placed)


def _table_pack(tmp_path, rows, cells=None, entry_bbox=None, name="tp"):
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", [])
    pack.write_table("p0001_t01", rows)
    if cells is not None:
        pack.write_table_cells("p0001_t01", cells)
    entry = {"id": "p0001_t01", "page": 1, "row_count": len(rows),
             "cols": len(rows[0]), "header": rows[0], "strategy": "lattice",
             "confidence": 0.9, "bbox": entry_bbox or [40.0, 200.0, 300.0, 260.0],
             "continues": None, "adjacent": None, "suspect": None}
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 0, "est_tokens": 0, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[entry]))
    return pack, entry


def _cell(x0, top, x1, bottom, *, size=10.0, bold=False, lines=None):
    """One `table_cells` record. `lines` are the text extents INSIDE the
    cell, which is what `ops._cell_aligns` reads an alignment from; the
    default of none is the v2-docpack shape, where there are none."""
    return {"bbox": [x0, top, x1, bottom],
            "font": {"name": "AAAA+Times", "family": "Times", "size": size,
                     "bold": bold, "italic": False, "color": "#000000"},
            "lines": list(lines or [])}


def _ink(x0, top, x1, bottom):
    """One line extent, for `_cell(lines=...)`."""
    return [x0, top, x1, bottom]


def test_table_ops_takes_widths_and_heights_from_the_cell_geometry(tmp_path):
    """Defect 8: column width was 515.0/ncols, row height a literal 18,
    and cell font a literal helvetica at 10pt, while table_cells offered
    per-cell bbox and font."""
    rows = [["A", "B"], ["1", "2"]]
    cells = [[_cell(40.0, 200.0, 140.0, 220.0, bold=True),
              _cell(140.0, 200.0, 300.0, 220.0, bold=True)],
             [_cell(40.0, 220.0, 140.0, 245.0),
              _cell(140.0, 220.0, 300.0, 245.0)]]
    pack, entry = _table_pack(tmp_path, rows, cells)
    built, warnings = ops.table_ops(pack, entry, [])
    assert len(built) == 1
    table = built[0]
    assert table["widths"] == [100.0, 160.0]
    assert table["heights"] == [20.0, 25.0]
    assert (table["x"], table["y"]) == (40.0, 200.0)
    assert table["fonts"][0][0] == ["times", "B", 10.0]
    assert table["fonts"][1][0] == ["times", "", 10.0]
    assert warnings == []


def test_table_ops_uses_the_per_column_maximum_width(tmp_path):
    """One short measured cell must not narrow its whole column."""
    rows = [["A", "B"], ["1", "2"]]
    cells = [[_cell(40.0, 200.0, 90.0, 220.0), _cell(140.0, 200.0, 300.0, 220.0)],
             [_cell(40.0, 220.0, 140.0, 240.0), _cell(140.0, 220.0, 300.0, 240.0)]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t2")
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["widths"] == [100.0, 160.0]


def test_table_ops_records_each_rows_measured_top(tmp_path):
    """A cell bbox is a text extent, not a row pitch: the gap between rows
    is not in it, so accumulating `heights` from a running sum drifts
    cumulatively over a tall table (measured on the real reference
    docpack: 160pt of drift by row 20). This grid's rows are 20pt tall
    but the real row pitch is 40pt apart -- the real-world shape, height
    smaller than pitch -- so `tops` must come from each row's own cell
    bboxes, not from `heights` accumulated from the first row's top."""
    rows = [["A", "B"], ["1", "2"], ["x", "y"]]
    cells = [[_cell(40.0, 100.0, 140.0, 120.0), _cell(140.0, 100.0, 300.0, 120.0)],
             [_cell(40.0, 140.0, 140.0, 160.0), _cell(140.0, 140.0, 300.0, 160.0)],
             [_cell(40.0, 180.0, 140.0, 200.0), _cell(140.0, 180.0, 300.0, 200.0)]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t11")
    built, _ = ops.table_ops(pack, entry, [])
    table = built[0]
    assert table["heights"] == [20.0, 20.0, 20.0]
    assert table["tops"] == [100.0, 140.0, 180.0]
    running_sum_of_heights = [100.0, 100.0 + 20.0, 100.0 + 40.0]
    assert table["tops"] != running_sum_of_heights


def test_table_ops_uniform_fallback_tops_advance_by_the_uniform_height(tmp_path):
    rows = [["A"], ["1"], ["2"]]
    pack, entry = _table_pack(tmp_path, rows, cells=None,
                              entry_bbox=[40.0, 300.0, 200.0, 400.0], name="t12")
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["tops"] == [300.0, 318.0, 336.0]


def test_table_ops_inherits_a_null_cells_font_from_its_row(tmp_path):
    rows = [["A", "B"], ["1", "2"]]
    cells = [[_cell(40.0, 200.0, 140.0, 220.0, bold=True), None],
             [_cell(40.0, 220.0, 140.0, 240.0), None]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t3")
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["fonts"][0][1] == ["times", "B", 10.0]
    assert built[0]["fonts"][1][1] == ["times", "", 10.0]


def test_table_ops_tolerates_a_cell_whose_font_is_null(tmp_path):
    """Real ingest emits cell records that are present but carry
    `font: None` (a cell whose font could not be recorded, as opposed to
    the whole cell being absent). codegen must always leave a runnable
    .php behind, so this must not raise -- and it must not raise even
    when EVERY cell in the row carries a null font, which is what a naive
    `row_default` (picking the first non-null cell's font, without
    checking that font itself is truthy) would still crash on, because
    `row_default` itself becomes `None` rather than `{}`."""
    rows = [["A", "B"], ["1", "2"]]
    cells = [[dict(_cell(40.0, 200.0, 140.0, 220.0), font=None),
              dict(_cell(140.0, 200.0, 300.0, 220.0), font=None)],
             [_cell(40.0, 220.0, 140.0, 240.0),
              _cell(140.0, 220.0, 300.0, 240.0)]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t10")
    built, warnings = ops.table_ops(pack, entry, [])
    assert built[0]["fonts"][0][0] == ["helvetica", "", ops.FALLBACK_CELL_FONT[1]]
    assert built[0]["fonts"][0][1] == ["helvetica", "", ops.FALLBACK_CELL_FONT[1]]
    assert any("core-font fallback" in warning for warning in warnings)


def test_table_ops_derives_cell_borders_from_coincident_rules(tmp_path):
    """This is what connects the rules built in Task 4 to the table they
    belong to: a cell edge with a rule along it gets that edge drawn."""
    rows = [["A"]]
    cells = [[_cell(40.0, 200.0, 140.0, 220.0)]]
    rules = [{"op": "rule", "x": 40.0, "y": 200.0, "w": 100.0, "h": 0.5,
              "width": 1.0, "dir": "h"},
             {"op": "rule", "x": 40.0, "y": 200.0, "w": 0.5, "h": 20.0,
              "width": 1.0, "dir": "v"}]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t4")
    built, _ = ops.table_ops(pack, entry, rules)
    assert built[0]["borders"][0][0] == "LT"


def test_table_ops_gives_no_borders_when_the_page_has_no_rules(tmp_path):
    rows = [["A"]]
    pack, entry = _table_pack(tmp_path, rows, [[_cell(40.0, 200.0, 140.0, 220.0)]],
                              name="t5")
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["borders"][0][0] == ""


def test_table_ops_falls_back_to_uniform_widths_without_cell_geometry(tmp_path):
    """table_cells returns None for a v1 pack, or when geometry was not
    captured. Today's uniform behaviour is kept exactly, plus a warning
    saying so."""
    rows = [["A", "B", "C"], ["1", "2", "3"]]
    pack, entry = _table_pack(tmp_path, rows, cells=None, name="t6")
    built, warnings = ops.table_ops(pack, entry, [])
    table = built[0]
    assert table["widths"] == [round(515.0 / 3, 2)] * 3
    assert table["heights"] == [18.0, 18.0]
    assert table["fonts"][0][0] == ["helvetica", "B", 10.0]
    assert table["fonts"][1][0] == ["helvetica", "", 10.0]
    assert warnings == ["table p0001_t01: no cell geometry; emitted with "
                        "uniform widths"]


def test_table_ops_falls_back_when_every_cell_is_null(tmp_path):
    """table_cells returns a non-empty grid where every cell is None as
    a legitimate state (see DocPack.table_cells), not an error. That grid
    must take the same uniform-fallback path as cells=None, rather than
    reaching _measured_table and crashing on a null first cell."""
    rows = [["A", "B", "C"], ["1", "2", "3"]]
    cells = [[None, None, None], [None, None, None]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t9")
    built, warnings = ops.table_ops(pack, entry, [])
    table = built[0]
    assert table["widths"] == [round(515.0 / 3, 2)] * 3
    assert table["heights"] == [18.0, 18.0]
    assert warnings == ["table p0001_t01: no cell geometry; emitted with "
                        "uniform widths"]


def test_table_ops_positions_the_uniform_fallback_at_the_manifest_bbox(tmp_path):
    """The old build hardcoded x=40 and left y unset, so the table could
    not sort into document position."""
    rows = [["A"]]
    pack, entry = _table_pack(tmp_path, rows, cells=None,
                              entry_bbox=[71.04, 300.0, 500.0, 400.0], name="t7")
    built, _ = ops.table_ops(pack, entry, [])
    assert (built[0]["x"], built[0]["y"]) == (71.04, 300.0)


def test_table_ops_emits_nothing_for_an_empty_table(tmp_path):
    pack, entry = _table_pack(tmp_path, [[]], cells=None, name="t8")
    pack.write_table("p0001_t01", [])
    built, warnings = ops.table_ops(pack, entry, [])
    assert (built, warnings) == ([], [])


def test_table_ops_on_a_real_ingest_uses_measured_widths(table_pdf, tmp_path):
    from dockit.ingest import ingest
    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]
    built_graphics, _ = ops.graphic_ops(pack, entry["page"])
    rules = [op for op in built_graphics if op["op"] == "rule"]
    built, warnings = ops.table_ops(pack, entry, rules)
    assert built
    assert len(set(built[0]["widths"])) > 1, "measured columns are not uniform"
    assert "no cell geometry" not in " ".join(warnings)


from dockit.codegen import common
from dockit.errors import DockitError
import pytest


def test_build_ir_absolute_carries_per_page_size_and_orientation(tmp_path):
    """Defect 1: both emitters opened with a hardcoded portrait A4, so
    every absolute coordinate landed on a page of the wrong size. The
    reference ijazah page is 935.52 x 609.6pt landscape."""
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [BLOCK])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 935.52, "height": 609.6}],
        tables=[]))
    ir = common.build_ir(pack, mode="absolute")
    assert "format" not in ir
    assert ir["pages"][0]["orient"] == "L"
    assert (ir["pages"][0]["width"], ir["pages"][0]["height"]) == (935.52, 609.6)


def test_build_ir_absolute_orders_graphics_before_content(tmp_path):
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [BLOCK])
    pack.write_page_graphics(1, {"rules": [], "boxes": [
        {"bbox": [0.0, 400.0, 595.0, 500.0], "width": 0.0,
         "stroke": False, "fill": "#eeeeee"}]})
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[]))
    kinds = [op["op"] for op in common.build_ir(pack, mode="absolute")["pages"][0]["ops"]]
    assert kinds[0] == "box"


def test_build_ir_collects_and_dedupes_warnings(tmp_path):
    """Two Garamond runs must not produce the same warning twice, and the
    first-seen order is preserved so the receipt reads predictably."""
    garamond = {"name": "AAAA+Garamond", "family": "Garamond", "size": 12.0,
                "bold": False, "italic": False, "color": "#000000"}
    lines = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
              "runs": [{"text": "one", "words": [[40.0, 90.0]], "font": garamond},
                       {"text": "two", "words": [[92.0, 140.0]], "font": garamond}]}]
    pack = _pack(tmp_path, [BLOCK], lines)
    ir = common.build_ir(pack, mode="absolute")
    assert ir["warnings"] == ["Garamond -> times (nearest core font)"]


def test_build_ir_reports_a_page_with_no_recorded_size(tmp_path):
    """A hand-built pack records no width/height (see
    tests/test_codegen_tcpdf.py:83). That degrades with a warning."""
    pack = DocPack.create(tmp_path / "dp")
    pack.write_page(1, "", [BLOCK])
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None}],
        tables=[]))
    ir = common.build_ir(pack, mode="absolute")
    assert "page 1: no recorded page size; assumed A4 portrait" in ir["warnings"]
    assert ir["pages"][0]["width"] == 595.28


def test_build_ir_flow_mode_still_emits_only_block_text_ops(text_pdf, tmp_path):
    """flow mode is the seed for hand-edited templates and must not
    change: its ops keep the 'text' shape, in block order, with x/y of
    None."""
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    assert {op["op"] for page in ir["pages"] for op in page["ops"]} <= {"text",
                                                                       "table"}
    text = [op for page in ir["pages"] for op in page["ops"]
            if op["op"] == "text"]
    assert text and all(op["x"] is None and op["y"] is None for op in text)


def test_build_ir_absolute_emits_no_text_ops(text_pdf, tmp_path):
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="absolute")
    kinds = {op["op"] for page in ir["pages"] for op in page["ops"]}
    assert "text" not in kinds
    assert "run" in kinds


def test_build_ir_honours_the_pages_filter(text_pdf, tmp_path):
    from dockit.ingest import ingest
    ingest(text_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), pages=[2],
                         mode="absolute")
    assert [page["n"] for page in ir["pages"]] == [2]


def test_build_ir_still_rejects_an_unknown_mode(tmp_path):
    with pytest.raises(DockitError) as excinfo:
        common.build_ir(_pack(tmp_path, [BLOCK]), mode="sideways")
    assert excinfo.value.code == "BAD_INPUT"


def _pack_with_table(tmp_path, blocks, rows, name="dpt", lines=None):
    """A hand-built pack carrying both ordinary blocks and a manifest
    table entry, so a test can control whether a `role == "table"` stub
    block is among `blocks` -- ingest's marker that a table's text was
    lifted out of the text stream."""
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", blocks)
    if lines is not None:
        pack.write_page_lines(1, lines)
    pack.write_table("p0001_t01", rows)
    entry = {"id": "p0001_t01", "page": 1, "row_count": len(rows),
             "cols": len(rows[0]), "header": rows[0], "strategy": "stream",
             "confidence": 0.6, "bbox": [40.0, 200.0, 300.0, 260.0],
             "continues": None, "adjacent": None, "suspect": None}
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 1, "images": 0,
                "heading": None, "ocr_conf": None,
                "width": 595.28, "height": 841.89}],
        tables=[entry]))
    return pack


_TABLE_PAGE_LINES = [{"block": "p0001_b01", "bbox": [40.0, 100.0, 300.0, 114.0],
                      "runs": [{"text": "hello", "words": [[40.0, 90.0]],
                                "font": dict(BLOCK["font"])}]}]


def test_build_ir_absolute_skips_a_table_whose_text_is_still_in_the_text_stream(
        tmp_path):
    """The ijazah1 defect: ingest produced a false-positive `stream` table
    with no stub block, so the table's text is still in the line stream
    and the table op would duplicate every word onscreen. The pack has a
    body block AND a matching line sidecar entry, so `run_ops` genuinely
    emits a `run` op -- the guard fires on emitted text, not on blocks."""
    pack = _pack_with_table(tmp_path, [BLOCK], rows=[["A", "B"], ["1", "2"]],
                            lines=_TABLE_PAGE_LINES)
    ir = common.build_ir(pack, mode="absolute")
    kinds = [op["op"] for op in ir["pages"][0]["ops"]]
    assert "run" in kinds
    assert "table" not in kinds
    assert ("table p0001_t01: text is already in the page text stream "
            "(no table stub block); table skipped to avoid duplication"
            ) in ir["warnings"]


def test_build_ir_absolute_keeps_a_table_that_has_a_stub_block(tmp_path):
    """The regression guard that matters most: a page WITH a stub block
    must still emit its table op exactly as before, or the fix would
    silently suppress every genuine table."""
    stub = dict(BLOCK, id="p0001_b02", role="table",
                text="[table p0001_t01 -- see tables/p0001_t01.csv]",
                bbox=[40.0, 200.0, 300.0, 214.0])
    pack = _pack_with_table(tmp_path, [BLOCK, stub],
                            rows=[["A", "B"], ["1", "2"]], name="dpt2",
                            lines=_TABLE_PAGE_LINES)
    ir = common.build_ir(pack, mode="absolute")
    kinds = [op["op"] for op in ir["pages"][0]["ops"]]
    assert "table" in kinds
    assert not any("table skipped to avoid duplication" in warning
                  for warning in ir["warnings"])


def test_build_ir_flow_still_emits_a_table_without_a_stub_block(tmp_path):
    """flow mode's output is frozen and byte-identical to the
    pre-fidelity generator: it must keep emitting its table op exactly as
    it does today, stub or no stub."""
    pack = _pack_with_table(tmp_path, [BLOCK], rows=[["A", "B"], ["1", "2"]],
                            name="dpt3", lines=_TABLE_PAGE_LINES)
    ir = common.build_ir(pack, mode="flow")
    kinds = [op["op"] for op in ir["pages"][0]["ops"]]
    assert "table" in kinds


def test_build_ir_absolute_emits_a_table_on_a_page_with_no_text(tmp_path):
    """The case the original (blocks-based) guard got wrong: a page with
    zero blocks has no text stream at all, so its table duplicates
    nothing and must still be emitted, stub or no stub."""
    pack = _pack_with_table(tmp_path, [], rows=[["A", "B"], ["1", "2"]],
                            name="dpt4")
    ir = common.build_ir(pack, mode="absolute")
    kinds = [op["op"] for op in ir["pages"][0]["ops"]]
    assert "run" not in kinds
    assert "table" in kinds
    assert not any("table skipped to avoid duplication" in warning
                  for warning in ir["warnings"])


def test_the_stroked_lattice_fixture_gives_rules_and_bordered_cells(
        stroked_lattice_pdf, tmp_path):
    """The suppression tests need a lattice made of RULES, and no other
    fixture has one: fpdf2's `cell(border=1)` emits rects, so `table_pdf`
    yields 16 box ops and a table whose `borders` are all ''. This pins
    the fixture's own measurements -- 4 horizontal strokes at y=100, 124,
    148, 172 and 4 vertical at x=60, 180, 300, 420, giving 8 rules and 9
    cells that each name all four edges.
    Catches: a fixture whose grid ingest reads as boxes (borders all ''),
    or whose strokes merge into fewer than 8 rules."""
    from dockit.ingest import ingest
    ingest(stroked_lattice_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    entry = pack.manifest()["tables"][0]
    assert entry["strategy"] == "lattice"
    assert pack.table_rows(entry["id"]) == [["Kode", "Nama", "Nilai"],
                                            ["A1", "Satu", "90"],
                                            ["A2", "Dua", "85"]]

    graphics, _ = ops.graphic_ops(pack, 1)
    rules = [op for op in graphics if op["op"] == "rule"]
    assert len(rules) == 8
    assert len([op for op in graphics if op["op"] == "box"]) == 0
    assert sorted((op["dir"], op["x"], op["y"]) for op in rules) == [
        ("h", 60.0, 100.0), ("h", 60.0, 124.0),
        ("h", 60.0, 148.0), ("h", 60.0, 172.0),
        ("v", 60.0, 100.0), ("v", 180.0, 100.0),
        ("v", 300.0, 100.0), ("v", 420.0, 100.0)]

    built, warnings = ops.table_ops(pack, entry, rules)
    assert warnings == []
    assert built[0]["borders"] == [["LTRB", "LTRB", "LTRB"],
                                   ["LTRB", "LTRB", "LTRB"],
                                   ["LTRB", "LTRB", "LTRB"]]
    assert built[0]["widths"] == [120.0, 120.0, 120.0]
    assert built[0]["heights"] == [24.0, 24.0, 24.0]
    assert built[0]["tops"] == [100.0, 124.0, 148.0]


def test_consumed_rules_reports_the_indices_of_rules_drawn_as_borders():
    """Suppression needs the inverse of `_cell_border`: not which edges a
    cell draws, but which rules those edges consumed. One cell at
    (40, 200)-(140, 220) with a rule along its top and a rule 60pt below
    it that touches nothing: index 0 is consumed, index 1 is not.
    Catches: returning the rules themselves (unhashable dicts, and useless
    for identity removal), and returning every rule handed in."""
    cells = [[_cell(40.0, 200.0, 140.0, 220.0)]]
    rules = [{"op": "rule", "x": 40.0, "y": 200.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"},
             {"op": "rule", "x": 40.0, "y": 280.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"}]
    assert ops.consumed_rules(cells, rules) == [0]


def test_consumed_rules_reports_a_rule_shared_by_two_cells_once():
    """The horizontal rule at y=220 is the bottom edge of the upper cell
    AND the top edge of the lower one. It must be reported once, or the
    warning count would say 3 rules for a 2-rule page.
    Catches: collecting into a list instead of a set."""
    cells = [[_cell(40.0, 200.0, 140.0, 220.0)],
             [_cell(40.0, 220.0, 140.0, 240.0)]]
    rules = [{"op": "rule", "x": 40.0, "y": 220.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"}]
    assert ops.consumed_rules(cells, rules) == [0]


def test_consumed_rules_is_empty_without_cell_geometry():
    """`pack.table_cells` returns None for a pack with no captured cell
    geometry, and `table_ops` then takes the `_uniform_table` path, which
    never consults `rules` and so draws no borders from them. Consuming a
    rule there would delete a line nothing redraws.
    Catches: iterating None (TypeError), and reporting consumption on the
    uniform fallback path."""
    rules = [{"op": "rule", "x": 40.0, "y": 200.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"}]
    assert ops.consumed_rules(None, rules) == []
    assert ops.consumed_rules([], rules) == []
    assert ops.consumed_rules([[None, None]], rules) == []


def test_consumed_rules_spares_a_rule_no_emitted_border_lands_on():
    """A column is drawn at its per-column MAXIMUM width, so a cell that is
    narrower than its column has its 'R' border stroked at the COLUMN's
    right edge, not the cell's. Suppressing on the cell bbox therefore
    deletes rules that nothing redraws -- 9 of them on `dp_tes` page 1,
    including that table's own 290.55pt right border.

    Hand-derived: column 1's cells are 60pt wide in row 0 and 160pt wide in
    row 1, so `widths` is [100.0, 160.0] and the drawn column edges are
    x=40, 140, 300 -- while row 0 column 1's own bbox ends at x=200. Rule 0
    at x=140 is row 0 column 0's 'R' AND row 0 column 1's 'L', and 140 is a
    drawn edge, so it is consumed. Rule 1 at x=200 is row 0 column 1's own
    right bbox edge, whose border is stroked 100pt away at x=300 -- a
    hundred times `BORDER_TOL`, so nothing redraws it and it must survive.

    Catches: suppressing on `_cell_edges` (the pre-fix predicate: returns
    [0, 1], and rule 1 vanishes from the page), and dropping the
    coincidence test so nothing is ever suppressed (returns [])."""
    cells = [[_cell(40.0, 200.0, 140.0, 220.0),
              _cell(140.0, 200.0, 200.0, 220.0)],
             [_cell(40.0, 220.0, 140.0, 240.0),
              _cell(140.0, 220.0, 300.0, 240.0)]]
    rules = [{"op": "rule", "x": 140.0, "y": 200.0, "w": 0.0, "h": 20.0,
              "width": 1.0, "dir": "v"},
             {"op": "rule", "x": 200.0, "y": 200.0, "w": 0.0, "h": 20.0,
              "width": 1.0, "dir": "v"}]
    assert ops.consumed_rules(cells, rules) == [0]


def test_consumed_rules_spares_a_rule_only_partly_redrawn_by_borders():
    """A border must redraw the WHOLE rule before the rule is suppressed.

    The first cell carries a top border at y=200, but the second cell starts
    10pt lower and carries none.  The emitted grid therefore redraws only
    x=40..140 of the source rule's x=40..300 span.  Suppressing because the
    long rule covers that one short segment loses x=140..300 from the page.

    Catches: treating ``_rule_covers(rule, emitted_segment)`` as sufficient
    proof that the emitted borders cover the rule (the pre-fix predicate
    returns ``[0]``).
    """
    cells = [[_cell(40.0, 200.0, 140.0, 220.0),
              _cell(140.0, 210.0, 300.0, 230.0)]]
    rules = [{"op": "rule", "x": 40.0, "y": 200.0, "w": 260.0, "h": 0.0,
              "width": 1.0, "dir": "h"}]

    assert ops.consumed_rules(cells, rules) == []


def test_consumed_rules_spares_a_rule_redrawn_on_a_different_axis():
    """A nearby border is not the same stroke at render resolution.

    ``BORDER_TOL`` lets a rule 0.71pt above a measured cell edge assign the
    cell's ``T`` code.  The grid then strokes that code at y=200.71, not at
    the source rule's y=200.00; at 100 dpi those land on different pixels.

    Catches: reusing the permissive cell-detection tolerance as proof that
    the emitted border replaces the source rule (the pre-fix predicate
    returns ``[0]`` and lowers the reference-page similarity).
    """
    cells = [[_cell(40.0, 200.71, 140.0, 220.71)]]
    rules = [{"op": "rule", "x": 40.0, "y": 200.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"}]

    assert ops.consumed_rules(cells, rules) == []


def test_table_owned_rules_include_an_edge_not_redrawn_on_the_same_axis():
    """Template ownership is intentionally broader than replacement.

    The source rule is close enough to assign the cell's top border, so it
    belongs to the table.  The flowing grid will draw that border at y=200.71
    rather than y=200.00, which means absolute mode must still keep the rule.
    """
    cells = [[_cell(40.0, 200.71, 140.0, 220.71)]]
    rules = [{"op": "rule", "x": 40.0, "y": 200.0, "w": 100.0, "h": 0.0,
              "width": 1.0, "dir": "h"}]

    assert ops.table_owned_rules(cells, rules) == [0]
    assert ops.consumed_rules(cells, rules) == []


def test_template_suppresses_owned_rule_that_absolute_keeps(tmp_path):
    """A flowing template must not retain source-anchored table lattice.

    Absolute output keeps the rule because its generated border is on a
    different axis.  Template output delegates the entire table lattice to
    the flowing Cell grid and therefore removes every table-owned rule.
    """
    rows = [["A"]]
    cells = [[_cell(40.0, 200.71, 140.0, 220.71)]]
    pack, _entry = _table_pack(tmp_path, rows, cells, name="mode_policy")
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [40.0, 200.0, 140.0, 200.0], "width": 1.0, "dir": "h"}],
        "boxes": []})

    absolute = common.build_ir(pack, mode="absolute")
    template_ir = common.build_ir(pack, mode="template")

    assert [op["op"] for op in absolute["pages"][0]["ops"]] == [
        "rule", "table"]
    assert [op["op"] for op in template_ir["pages"][0]["ops"]] == ["table"]
    assert not any("owned by flowing table" in warning
                   for warning in absolute["warnings"])
    assert template_ir["warnings"] == [
        "table p0001_t01: 1 rule owned by flowing table; "
        "not emitted separately"]


def test_a_rule_no_border_lands_on_is_still_emitted_as_a_line(tmp_path):
    """The page-level consequence of the case above: the spared rule has to
    come back out of `_absolute_ops` as a `rule` op, because that is what
    `emit.page_ops` turns into the `Line` call that draws it.

    Same geometry, now in a docpack: the x=140 rule is consumed and the
    x=200 rule is emitted, so the page carries exactly one `rule` op. The
    border codes are unchanged either way -- 'R' on row 0 column 0 and 'LR'
    on row 0 column 1 -- which is the point: the fix narrows what is
    SUPPRESSED without narrowing what is DRAWN.

    Catches: suppressing on the cell bbox (no `rule` op survives, and the
    warning says 2 rules), and suppressing nothing (2 `rule` ops survive
    and the x=140 lattice line is drawn twice)."""
    rows = [["A", "B"], ["1", "2"]]
    cells = [[_cell(40.0, 200.0, 140.0, 220.0),
              _cell(140.0, 200.0, 200.0, 220.0)],
             [_cell(40.0, 220.0, 140.0, 240.0),
              _cell(140.0, 220.0, 300.0, 240.0)]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="t13")
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [140.0, 200.0, 140.0, 220.0], "width": 1.0, "dir": "v"},
        {"bbox": [200.0, 200.0, 200.0, 220.0], "width": 1.0, "dir": "v"},
    ], "boxes": []})

    page_ops, warnings = common._absolute_ops(pack, 1, [entry])
    assert [op["op"] for op in page_ops] == ["rule", "table"]
    assert (page_ops[0]["x"], page_ops[0]["y"], page_ops[0]["h"]) == (
        200.0, 200.0, 20.0)
    assert page_ops[1]["widths"] == [100.0, 160.0]
    assert page_ops[1]["borders"] == [["R", "LR"], ["", ""]]
    assert warnings == ["table p0001_t01: 1 rule drawn as cell borders; "
                        "not emitted separately"]


def test_cell_edges_names_the_four_segments_in_ltrb_order():
    """`_cell_border` builds its string by concatenating these codes, so
    the order IS the output order -- 'LTRB', never 'TLBR'. Segments are
    (ax, ay, bx, by) in pdfplumber's top-down space.
    Catches: reordering the pairs, and emitting a bottom edge at `top`
    instead of `top + height`."""
    assert ops._cell_edges(_cell(40.0, 200.0, 140.0, 220.0)) == (
        ("L", (40.0, 200.0, 40.0, 220.0)),
        ("T", (40.0, 200.0, 140.0, 200.0)),
        ("R", (140.0, 200.0, 140.0, 220.0)),
        ("B", (40.0, 220.0, 140.0, 220.0)))


def test_a_tables_own_rules_are_not_emitted_separately(stroked_lattice_pdf,
                                                       tmp_path):
    """The lattice must be drawn once. The fixture's 8 strokes are all
    consumed as the 9 cells' 'LTRB' borders, so absolute mode emits zero
    Line ops -- on `dp_tes` page 1 this is 50 of 52 rules, which the
    template phase's final review recorded as F5 and left standing.
    Catches: emitting both halves (8 rule ops survive), and suppressing so
    hard the borders go too (borders would stop being 'LTRB')."""
    from dockit.ingest import ingest
    ingest(stroked_lattice_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    manifest = pack.manifest()
    page_ops, warnings = common._absolute_ops(pack, 1, manifest["tables"])
    assert [op["op"] for op in page_ops] == ["table"]
    assert page_ops[0]["borders"] == [["LTRB", "LTRB", "LTRB"],
                                      ["LTRB", "LTRB", "LTRB"],
                                      ["LTRB", "LTRB", "LTRB"]]
    assert warnings == ["table p0001_t01: 8 rules drawn as cell borders; "
                        "not emitted separately"]


def test_suppression_reaches_template_mode_too(stroked_lattice_pdf, tmp_path):
    """Both policies suppress a lattice that is redrawn exactly.

    Template uses broader ownership while absolute requires replacement,
    but the distinction must not make either mode duplicate a perfect grid.
    """
    from dockit.ingest import ingest
    ingest(stroked_lattice_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    for mode in ("absolute", "template"):
        ir = common.build_ir(pack, mode=mode)
        kinds = [op["op"] for page in ir["pages"] for op in page["ops"]]
        assert kinds == ["table"], mode


def test_flow_mode_is_untouched_by_suppression(stroked_lattice_pdf, tmp_path):
    """`_flow_ops` never emitted a rule, so its frozen output cannot move.
    Stated as a test rather than assumed, because the suppression code sits
    in the function flow mode does NOT call.
    Catches: routing flow through `_absolute_ops` -- the "unify the modes"
    refactor -- via the WARNINGS assertion. Measured: on this fixture
    absolute mode also yields exactly ['table'], so the op-kind assertion
    does not move under that mutation; what moves is the suppression
    receipt, which leaks into `ir["warnings"]` as "8 rules drawn as cell
    borders". A filter placed in `build_ir` instead of `_absolute_ops`
    would find `rules == []` here -- flow's stream carries only `text` and
    `table` ops -- and is therefore NOT what this test pins."""
    from dockit.ingest import ingest
    ingest(stroked_lattice_pdf, tmp_path / "dp")
    ir = common.build_ir(DocPack.open(tmp_path / "dp"), mode="flow")
    assert [op["op"] for page in ir["pages"] for op in page["ops"]] == ["table"]
    assert [w for w in ir["warnings"] if "cell borders" in w] == []


def test_boxes_are_never_suppressed(table_pdf, tmp_path):
    """The containment-regression guard. fpdf2 draws cell(border=1) as one
    rect per cell, so this fixture's lattice arrives as 16 BOX ops while
    the table's own borders come out all '' -- those boxes are the only
    thing drawing the grid. A containment rule ("inside the table's bbox")
    would delete all 16 and leave a table with no lines at all.
    Catches: suppressing by bbox containment, and extending suppression
    from rules to boxes."""
    from dockit.ingest import ingest
    ingest(table_pdf, tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    manifest = pack.manifest()
    page_ops, warnings = common._absolute_ops(pack, 1, manifest["tables"])
    assert len([op for op in page_ops if op["op"] == "box"]) == 16
    table = [op for op in page_ops if op["op"] == "table"][0]
    assert table["borders"] == [["", "", "", ""], ["", "", "", ""],
                                ["", "", "", ""], ["", "", "", ""]]
    assert [w for w in warnings if "cell borders" in w] == []


def test_a_skipped_tables_rules_are_still_emitted(tmp_path):
    """A table flagged `low_token_reality` is not emitted, so nothing
    redraws its edges -- suppressing its rules would delete lines that are
    on the page and drawn by no one. Two rules along the single cell's top
    and left, on a pack whose table is suspect.
    Catches: collecting consumed rules before the skip check, or from
    `entries` rather than from the tables actually emitted."""
    rows = [["A"]]
    pack, entry = _table_pack(tmp_path, rows,
                              [[_cell(40.0, 200.0, 140.0, 220.0)]],
                              name="skipped")
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [40.0, 200.0, 140.0, 200.0], "width": 1.0, "dir": "h"},
        {"bbox": [40.0, 200.0, 40.0, 220.0], "width": 1.0, "dir": "v"}],
        "boxes": []})
    entry["suspect"] = "low_token_reality"
    page_ops, warnings = common._absolute_ops(pack, 1, [entry])
    assert [op["op"] for op in page_ops] == ["rule", "rule"]
    assert [w for w in warnings if "cell borders" in w] == []


def test_the_suppression_warning_is_singular_for_one_rule(tmp_path):
    """A receipt reading "1 rules" is the kind of thing the strict-
    assertion policy exists to stop.
    Catches: an unconditional plural."""
    rows = [["A"]]
    pack, entry = _table_pack(tmp_path, rows,
                              [[_cell(40.0, 200.0, 140.0, 220.0)]],
                              name="one_rule")
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [40.0, 200.0, 140.0, 200.0], "width": 1.0, "dir": "h"}],
        "boxes": []})
    _, warnings = common._absolute_ops(pack, 1, [entry])
    assert warnings == ["table p0001_t01: 1 rule drawn as cell borders; "
                        "not emitted separately"]


def test_a_table_with_no_rows_does_not_consume_its_rules(tmp_path):
    """`ops.table_ops` returns ([], []) for empty or all-blank
    `table_rows` -- a third non-emission path neither skip check covers.
    Nothing then redraws the lattice, so its rules must survive as rules.
    Catches: keying the suppression guard on the skip flags rather than on
    an emitted table op, which drops both rules and emits no ops at all."""
    pack, entry = _table_pack(tmp_path, [[]],
                              [[_cell(40.0, 200.0, 140.0, 220.0)]],
                              name="no_rows")
    pack.write_page_graphics(1, {"rules": [
        {"bbox": [40.0, 200.0, 140.0, 200.0], "width": 1.0, "dir": "h"},
        {"bbox": [40.0, 200.0, 40.0, 220.0], "width": 1.0, "dir": "v"}],
        "boxes": []})
    page_ops, warnings = common._absolute_ops(pack, 1, [entry])
    assert [op["op"] for op in page_ops] == ["rule", "rule"]
    assert [w for w in warnings if "cell borders" in w] == []


def _span_pack(tmp_path):
    """A 3x3 table with one cell spanning two ROWS and one spanning two
    COLUMNS -- the two shapes `dp_tes` page 1 actually contains.

    Column edges 40/100/160/220 -> three 60pt columns, 180pt printed.
    Row edges 200/220/245/265 -> heights 20/25/20, 65pt printed.

      row 0:  c0            c1 (spans rows 0-1)   c2
      row 1:  c0            None                  c2
      row 2:  c0            c1 (spans cols 1-2)   None

    A covered position is None in `table_cells` and '' in `table_rows`,
    which is the convention the reference document uses: its header's
    `Nilai` spans two columns and the covered index is exactly that.
    """
    rows = [["A", "B", "C"], ["D", "", "E"], ["F", "wide", ""]]
    cells = [[_cell(40.0, 200.0, 100.0, 220.0),
              _cell(100.0, 200.0, 160.0, 245.0),
              _cell(160.0, 200.0, 220.0, 220.0)],
             [_cell(40.0, 220.0, 100.0, 245.0),
              None,
              _cell(160.0, 220.0, 220.0, 245.0)],
             [_cell(40.0, 245.0, 100.0, 265.0),
              _cell(100.0, 245.0, 220.0, 265.0),
              None]]
    return _table_pack(tmp_path, rows, cells, name="span")


def test_column_widths_come_from_the_distinct_cell_edges(tmp_path):
    """A spanning cell's full bbox width was attributed to every column it
    touched, so summing the per-column maxima counted the span twice. On
    `dp_tes` page 1 that put the table's right edge at 912.76pt on a
    612.28pt page -- 325.99pt of overrun, and the table ran off the sheet
    in both absolute and template mode.

    Here the three columns are 60pt each, so 180pt total; the per-column
    maximum makes column 1 as wide as the 120pt spanning cell and yields
    [60.0, 120.0, 60.0] summing to 240pt.

    Catches: `max` of cell widths per column."""
    pack, entry = _span_pack(tmp_path)
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["widths"] == [60.0, 60.0, 60.0]
    assert sum(built[0]["widths"]) == 180.0


def test_row_heights_come_from_the_distinct_cell_edges(tmp_path):
    """The vertical half of the same defect, and it needs a cell that
    spans two ROWS to show up at all -- without one the per-row maximum
    happens to equal the row pitch and the wrong statistic looks right.
    On `dp_tes` 32 cells span two rows; its heights summed to 346.52pt
    against a 299.06pt printed table, and five rows overran the top of the
    row below, which the render showed as overprinted text.

    Here row 0's middle cell spans rows 0-1, so the per-row maximum gives
    row 0 a height of 45.0 against its true 20.0, and the three heights
    sum to 90.0 against a printed 65.0.

    Catches: `max` of cell heights per row, which yields [45.0, 25.0,
    20.0]."""
    pack, entry = _span_pack(tmp_path)
    built, _ = ops.table_ops(pack, entry, [])
    table = built[0]
    assert table["heights"] == [20.0, 25.0, 20.0]
    assert sum(table["heights"]) == 65.0
    assert table["tops"] == [200.0, 220.0, 245.0]


def test_no_row_overruns_the_top_of_the_row_below(tmp_path):
    """The property behind the visible defect, stated directly: a row that
    reaches past the next row's top overprints it. Five rows did on
    `dp_tes`.

    Catches: any height statistic that exceeds the row pitch -- the
    per-row maximum gives row 0 200.0 + 45.0 = 245.0 against the next
    row's top of 220.0."""
    pack, entry = _span_pack(tmp_path)
    built, _ = ops.table_ops(pack, entry, [])
    table = built[0]
    for index in range(len(table["tops"]) - 1):
        assert (table["tops"][index] + table["heights"][index]
                == table["tops"][index + 1]), f"row {index} overruns"


def test_spans_record_each_cell_s_column_and_row_extent(tmp_path):
    """Correct widths alone still clip a spanning cell: drawn at one
    column's width, `Indeks Prestasi Kumulatif (IPK)` on the reference
    document would be squeezed into a 17pt column. The op therefore
    carries each cell's `[colspan, rowspan]`, and `[0, 0]` marks a
    position another cell covers so the generators emit nothing there
    rather than drawing a border the page does not have.

    Catches: omitting spans entirely, and marking a covered position
    `[1, 1]`, which would draw a spurious internal border."""
    pack, entry = _span_pack(tmp_path)
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["spans"] == [[[1, 1], [1, 2], [1, 1]],
                                 [[1, 1], [0, 0], [1, 1]],
                                 [[1, 1], [2, 1], [0, 0]]]


def test_a_spanning_cell_is_drawn_at_its_full_extent(tmp_path):
    """Correct widths are not enough on their own: the generator walks
    `widths` positionally, so a cell spanning two columns was still drawn
    at the first column's width and its text clipped. On the reference
    document `Indeks Prestasi Kumulatif (IPK)` would be squeezed into
    17.01pt.

    The row-2 cell spans columns 1 and 2, so it is drawn 120.0 wide, and
    the row-0 cell spans rows 0 and 1, so it is drawn 45.0 tall (20 + 25).

    Catches: passing `widths[column]` and `heights[index]` for every cell
    regardless of span, which emits this cell at 60.0 wide."""
    from dockit.codegen import fpdf as fpdf_gen
    pack, entry = _span_pack(tmp_path)
    php = fpdf_gen.generate(common.build_ir(pack, mode="absolute"))
    assert "$pdf->Cell(120.0, 20.0, 'wide'," in php
    assert "$pdf->Cell(60.0, 45.0, 'B'," in php


def test_a_covered_position_advances_the_cursor_without_drawing(tmp_path):
    """A position another cell covers must emit no text and no border --
    the page has neither -- but it still has to advance the cursor, or
    every cell after it in the row lands one column too far left. Row 1's
    middle position is covered by the row-0 cell spanning down into it.

    Catches: skipping a covered position outright (row 1's 'E' would then
    be drawn at the middle column's x instead of the right column's), and
    drawing it as an ordinary empty cell with a border."""
    from dockit.codegen import fpdf as fpdf_gen
    pack, entry = _span_pack(tmp_path)
    php = fpdf_gen.generate(common.build_ir(pack, mode="absolute"))
    assert "$pdf->Cell(60.0, 25.0, '', 0, 0, 'L');" in php
    row_one = php[php.index("$pdf->Cell(60.0, 25.0, 'D'"):]
    assert row_one.index("$pdf->Cell(60.0, 25.0, '', 0, 0, 'L');") < \
        row_one.index("'E'")


def _footer_span_pack(tmp_path):
    """A 4-column table whose footer row spans its first two columns with
    a label, then has two ordinary, uncovered cells after it -- the exact
    shape of `Sub Total`/`Jumlah` on the reference document: 4
    columns, 60pt each (240pt printed), row 0 all ordinary, row 1 a
    2-column label plus two real cells.
    """
    rows = [["A", "B", "C", "D"], ["Sub Total", "", "131", "384"]]
    cells = [[_cell(40.0, 200.0, 100.0, 220.0),
              _cell(100.0, 200.0, 160.0, 220.0),
              _cell(160.0, 200.0, 220.0, 220.0),
              _cell(220.0, 200.0, 280.0, 220.0)],
             [_cell(40.0, 220.0, 160.0, 245.0),
              None,
              _cell(160.0, 220.0, 220.0, 245.0),
              _cell(220.0, 220.0, 280.0, 245.0)]]
    return _table_pack(tmp_path, rows, cells, name="footer_span")


def test_a_same_row_colspan_does_not_double_count_the_columns_it_covers(
        tmp_path):
    """The defect on the reference document: `Sub Total` spans columns 0
    and 1 (120pt), so its own `Cell` already accounts for both. The old
    code additionally stepped the covered column 1 with its own 60pt
    filler `Cell` -- double-counting it -- which pushed every cell after
    the span (columns 2 and 3, `131` and `384`) 60pt further right than
    their true position, and on the real document past the page's right
    edge entirely, where they were never drawn.

    Catches: stepping a position covered by a SAME-ROW colspan as if it
    were covered by a rowspan from above -- the total row width comes out
    300pt instead of the correct 240pt."""
    from dockit.codegen import fpdf as fpdf_gen
    pack, entry = _footer_span_pack(tmp_path)
    php = fpdf_gen.generate(common.build_ir(pack, mode="absolute"))
    assert "$pdf->Cell(120.0, 25.0, 'Sub Total'," in php
    assert "$pdf->Cell(60.0, 25.0, '131'," in php
    assert "$pdf->Cell(60.0, 25.0, '384'," in php
    footer = php[php.index("'Sub Total'"):]
    assert "$pdf->Cell(60.0, 25.0, '', 0, 0, 'L');" not in footer


def test_a_known_serif_maps_to_times_not_helvetica():
    """Garamond is a serif and helvetica is not, so the old fallback was
    wrong twice over: the letterforms, and the width. Helvetica is the
    wider face, so text measured from the original overflows the box it is
    drawn in -- on the reference document `Nilai x SKS` came out 47.52pt
    wide in its own 31.18pt column and overprinted the neighbouring cell.

    Times is still a substitution, not Garamond, so the warning stays --
    it just names a nearer face and says why it is not silent.

    Catches: adding garamond to the `times` alias list, which would map it
    correctly but report no substitution at all."""
    family, style, warning = fonts.map_font(
        {"name": "AAAAAV+Garamond-Bold", "family": "Garamond",
         "bold": True, "italic": False})
    assert (family, style) == ("times", "B")
    assert warning == "Garamond -> times (nearest core font)"


def test_an_unknown_family_still_falls_back_to_helvetica():
    """The nearest-face map covers the families measured in this corpus;
    everything else keeps the behaviour it had. Pristina is a script face
    with no core equivalent and must not be forced onto one.

    Catches: routing every unmapped family through the nearest-face map
    and so claiming a match that was never made."""
    _, _, warning = fonts.map_font({"name": "ZZZZZZ+Pristina",
                                    "family": "Pristina"})
    assert warning == "Pristina -> helvetica (core-font fallback)"


def test_an_exact_core_font_is_not_reported_as_a_substitution():
    """Times itself is a core font: matched by alias, no warning at all.

    Catches: the nearest-face map shadowing the exact alias match and
    warning about a font that needed no substitution."""
    family, _, warning = fonts.map_font({"family": "Times New Roman"})
    assert family == "times"
    assert warning is None


def test_a_stepper_cell_that_measures_nothing_is_never_emitted():
    """`w == 0` is the one width neither library takes literally: FPDF's
    `Cell` runs `if($w==0) $w=$this->w-$this->rMargin-$this->x;` and
    TCPDF's `getCellCode` does the same, so a zero-width filler jumps the
    cursor to the right margin instead of stepping over nothing. Every
    cell chained after it in that row is then drawn off the page -- emitted
    into the PHP, absent from the render, invisible to any metric read off
    the IR.

    Both grid emitters step a rowspan-covered column with an empty `Cell`,
    so both ask here first. The boundary is the two-decimal literal that
    actually reaches the PHP, not the float: 0.004 prints as `0.00` and
    must be dropped, 0.005 prints as `0.01` and must not be.

    Catches: testing the float against zero (`width != 0`), which lets a
    0.004 width through as the literal `0.00` -- exactly the value that
    triggers the stretch."""
    from dockit.codegen import emit
    assert emit.steps_cursor(21.17) is True
    assert emit.steps_cursor(0.01) is True
    assert emit.steps_cursor(0.005) is True
    assert emit.steps_cursor(0.004) is False
    assert emit.steps_cursor(0.0) is False
    assert emit.steps_cursor(0) is False


# --- measured cell alignment ------------------------------------------
#
# Geometry throughout is a 3-column, 3-row lattice on a 20pt row pitch:
#
#   col 0  x  40..100   a "No"-style column, text centred
#   col 1  x 100..300   a "Mata Kuliah" column, headed centre, body left
#   col 2  x 300..360   a "SKS"-style column, text centred
#
# which is the shape every grade table in the corpus has, reduced.


def _row_of(top, specs):
    """One lattice row. Each spec is `(x0, x1, ink_x0, ink_x1)`."""
    return [_cell(x0, top, x1, top + 20.0,
                  lines=[_ink(ink0, top + 4.0, ink1, top + 16.0)])
            for x0, x1, ink0, ink1 in specs]


def _grade_cells():
    """A heading row centred throughout, over two body rows whose middle
    column is ranged left and whose outer columns are centred."""
    return [
        _row_of(200.0, [(40.0, 100.0, 62.0, 78.0),     # "No", centred
                        (100.0, 300.0, 170.0, 230.0),  # "Mata Kuliah", centred
                        (300.0, 360.0, 316.0, 344.0)]),  # "SKS", centred
        _row_of(220.0, [(40.0, 100.0, 67.0, 73.0),
                        (100.0, 300.0, 104.0, 250.0),  # body: flush left
                        (300.0, 360.0, 327.0, 333.0)]),
        _row_of(240.0, [(40.0, 100.0, 66.0, 74.0),
                        (100.0, 300.0, 104.0, 190.0),  # body: flush left
                        (300.0, 360.0, 327.0, 333.0)]),
    ]


def test_a_table_cells_alignment_is_read_from_the_source_geometry(tmp_path):
    """Every grid cell was emitted `Cell(..., 'L')`, header and body
    alike, while the sources centre nearly all of them -- the column
    headings and every short value, leaving only the course-name column
    ranged left because it is prose. The alignment is measured from where
    the ingest recorded each cell's text inside its own box, not guessed
    from a rule like "the widest column stays left", which would misfire
    the first time a document put a long column somewhere else.

    Catches: emitting a constant align code; and centring the whole table,
    which would centre the course names too."""
    rows = [["No", "Mata Kuliah", "SKS"],
            ["1", "KIMIA DASAR 1", "3"],
            ["2", "FISIKA DASAR I", "2"]]
    pack, entry = _table_pack(tmp_path, rows, _grade_cells(), name="ta1")
    table = ops.table_ops(pack, entry, [])[0][0]
    assert table["aligns"] == [["center", "center", "center"],
                               ["center", "left", "center"],
                               ["center", "left", "center"]]


def test_a_heading_over_a_ranged_left_column_keeps_its_own_alignment(tmp_path):
    """The course-name column is the one place header and body disagree,
    so its alignment cannot be a single per-column answer: its cells share
    no edge -- not their lefts, not their centres, not their rights -- and
    each is read on its own, which gives the centred heading its centre
    and the prose under it its left.

    Catches: pooling a whole column's cells unconditionally, which reads
    the union's margins instead and centres the course names."""
    rows = [["No", "Mata Kuliah", "SKS"],
            ["1", "KIMIA DASAR 1", "3"],
            ["2", "FISIKA DASAR I", "2"]]
    pack, entry = _table_pack(tmp_path, rows, _grade_cells(), name="ta2")
    table = ops.table_ops(pack, entry, [])[0][0]
    assert [row[1] for row in table["aligns"]] == ["center", "left", "left"]


def test_a_column_that_agrees_on_an_edge_overrules_one_cells_own_margins(
        tmp_path):
    """One cell's margins are ambiguous when its text nearly fills the
    box; a column of them is not. `tes6`'s biodata grid is the real case:
    "Nomor Pokok Mahasiswa" sits 12.73pt from its cell's left edge and
    2.94pt from its right, reads right-aligned entirely on its own, and
    rendered 10pt right of the three labels it is stacked with -- all four
    of which start at exactly x=263.62.

    The geometry here is that column, to the point: four labels sharing a
    left edge, the second long enough to crowd the right one.

    Catches: reading every cell in isolation, which right-aligns the long
    label; and reading none of them, which leaves the column at 'L' only
    by luck."""
    rows = [["Nomor Pokok Perguruan Tinggi"], ["Nomor Pokok Mahasiswa"],
            ["Nama Mahasiswa"], ["Program Studi"]]
    cells = [[_cell(250.0, top, 366.0, top + 13.0,
                    lines=[_ink(263.6, top + 2.0, ink1, top + 11.0)])]
             for top, ink1 in ((168.0, 350.0), (181.0, 362.6),
                               (194.0, 331.9), (207.0, 320.9))]
    pack, entry = _table_pack(tmp_path, rows, cells, name="ta3")
    table = ops.table_ops(pack, entry, [])[0][0]
    assert table["aligns"] == [["left"], ["left"], ["left"], ["left"]]


def test_a_spanning_cell_is_not_counted_in_its_columns_consensus(tmp_path):
    """A cell drawn across two columns sits at a different centre from the
    single-column cells below it, so it is evidence about no column.
    `tes`'s "Nilai" heading, spanning "Huruf" and "Angka", is the shape.

    Here the two body columns are centred and would agree on their own;
    the spanning heading's centre falls between them. Counting it would
    break that agreement and drop both columns back to per-cell readings.

    Catches: pooling every cell at an index regardless of its width."""
    rows = [["No", "Nilai", ""], ["1", "A", "4.00"], ["2", "AB", "3.50"]]
    cells = [
        [_cell(40.0, 200.0, 100.0, 220.0,
               lines=[_ink(62.0, 204.0, 78.0, 216.0)]),
         # "Nilai" spans columns 1 and 2 (100..220), centred over both.
         _cell(100.0, 200.0, 220.0, 220.0,
               lines=[_ink(148.0, 204.0, 172.0, 216.0)]),
         None],
        _row_of(220.0, [(40.0, 100.0, 67.0, 73.0),
                        (100.0, 160.0, 126.0, 134.0),
                        (160.0, 220.0, 176.0, 204.0)]),
        _row_of(240.0, [(40.0, 100.0, 66.0, 74.0),
                        (100.0, 160.0, 124.0, 136.0),
                        (160.0, 220.0, 176.0, 204.0)]),
    ]
    pack, entry = _table_pack(tmp_path, rows, cells, name="ta4")
    table = ops.table_ops(pack, entry, [])[0][0]
    assert [row[1] for row in table["aligns"]] == ["center"] * 3
    assert [row[2] for row in table["aligns"]][1:] == ["center", "center"]


def test_a_ragged_table_keeps_every_cell_left(tmp_path):
    """A stream table's cell bbox is a text extent, not the box the cell
    is drawn in -- `_ragged_grid` gives the column the WIDEST cell's width
    -- so a margin measured against it says nothing about where the text
    sits in the drawn column. `tes4`, whose certificate body is read as
    one stream table, reads left/centre/right off what are really line
    fragments; re-aligning inside the wider drawn column would move text
    the source never moved.

    Catches: measuring alignment for every table with cell records,
    regardless of whether its cells share their boundaries."""
    rows = [["KEMENTERIAN", "PENDIDIKAN"], ["UNIVERSITAS", "SEMBILAN"]]
    cells = [[_cell(40.0, 200.0, 120.0, 214.0,
                    lines=[_ink(40.0, 201.0, 120.0, 213.0)]),
              _cell(150.0, 200.0, 260.0, 214.0,
                    lines=[_ink(150.0, 201.0, 260.0, 213.0)])],
             [_cell(44.0, 220.0, 118.0, 234.0,
                    lines=[_ink(44.0, 221.0, 118.0, 233.0)]),
              _cell(155.0, 220.0, 300.0, 234.0,
                    lines=[_ink(155.0, 221.0, 300.0, 233.0)])]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="ta5")
    table = ops.table_ops(pack, entry, [])[0][0]
    assert table["aligns"] == [["left", "left"], ["left", "left"]]


def test_a_table_with_no_cell_geometry_keeps_every_cell_left(tmp_path):
    """The uniform fallback has no bbox to measure anything against, so it
    keeps the 'L' both generators emitted before alignment was measured
    rather than inventing a position."""
    rows = [["A", "B"], ["1", "2"]]
    pack, entry = _table_pack(tmp_path, rows, cells=None, name="ta6")
    table = ops.table_ops(pack, entry, [])[0][0]
    assert table["aligns"] == [["left", "left"], ["left", "left"]]


def test_a_cell_split_down_its_rows_carries_its_alignment_with_it(tmp_path):
    """`_fit_cells` hands a wrapped cell's lines back to the rows its span
    covers, and `_split_rows` gives a crowded row sub-rows before that.
    Both rebuild the per-cell lists, and a line that lands in a new row
    with the column's face and colour but the default 'L' would be the one
    line of a centred heading printed flush left.

    The heading here is a rowspan-2 cell holding two lines' worth of text
    in a column too narrow for one, which is `tes2`'s "NILAI HURUF" and
    `tes5`'s "Kode Matakuliah Code".

    Catches: rebuilding `faces`/`borders`/`colors` without `aligns`."""
    rows = [["NILAI HURUF", "x"], ["", "y"]]
    cells = [[_cell(40.0, 200.0, 76.0, 240.0, size=8.0,
                    lines=[_ink(48.0, 202.0, 68.0, 212.0),
                           _ink(46.0, 222.0, 70.0, 232.0)]),
              _cell(76.0, 200.0, 276.0, 220.0, size=8.0,
                    lines=[_ink(80.0, 204.0, 126.0, 216.0)])],
             [None,
              _cell(76.0, 220.0, 276.0, 240.0, size=8.0,
                    lines=[_ink(80.0, 224.0, 136.0, 236.0)])]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="ta7")
    table = ops.table_ops(pack, entry, [])[0][0]
    wrapped = [row[0] for row in table["rows"]]
    assert wrapped == ["NILAI", "HURUF"], wrapped
    assert [row[0] for row in table["aligns"]] == ["center", "center"]


def test_an_absolute_grid_emits_each_cells_measured_align_code(tmp_path):
    """The IR's answer has to reach the PHP: the same row carries a
    centred heading cell and a ranged-left course name, so one align code
    per row -- let alone per table -- cannot express it.

    Catches: emitting the op's alignment only for the first cell of a row,
    and dropping it on the rowspan/colspan paths."""
    from dockit.codegen import common, fpdf
    rows = [["No", "Mata Kuliah", "SKS"],
            ["1", "KIMIA DASAR 1", "3"],
            ["2", "FISIKA DASAR I", "2"]]
    pack, _entry = _table_pack(tmp_path, rows, _grade_cells(), name="ta8")
    php = fpdf.generate(common.build_ir(pack, mode="absolute"))
    assert "'No', 0, 0, 'C');" in php
    assert "'Mata Kuliah', 0, 0, 'C');" in php
    assert "'SKS', 0, 0, 'C');" in php
    assert "'KIMIA DASAR 1', 0, 0, 'L');" in php
    assert "'1', 0, 0, 'C');" in php


def test_cell_align_falls_back_to_L_outside_the_measured_matrix():
    """Both emitters read `aligns` through one helper so the two modes
    cannot align the same grid differently, and every step out of it is
    the 'L' they emitted before any of this was measured: an op built
    before `aligns` existed, an index the matrix does not reach (the
    docpack's two readings of a table can disagree about its shape), and
    a word the code table does not know."""
    from dockit.codegen import emit
    assert emit.cell_align(None, 0, 0) == "L"
    assert emit.cell_align([], 0, 0) == "L"
    assert emit.cell_align([["center"]], 1, 0) == "L"
    assert emit.cell_align([["center"]], 0, 1) == "L"
    assert emit.cell_align([["sideways"]], 0, 0) == "L"
    assert emit.cell_align([["center", "right"]], 0, 1) == "R"


def _summary_cell(x0, top, x1, bottom, text, words, *, size=6.5):
    """One full-width summary cell of tes3 page 2's lattice.

    `line_records` carries the source's own word boxes -- the geometry the
    deal reads -- alongside the flat `lines` extent `_cell_aligns` reads.
    """
    font = {"name": "AAAA+Metropolis", "family": "Metropolis", "size": size,
            "bold": True, "italic": False, "color": "#000000"}
    ink = [float(words[0][0]), top + 2.7, float(words[-1][1]), bottom - 2.2]
    return {"bbox": [x0, top, x1, bottom], "font": font, "lines": [ink],
            "line_records": [{"bbox": ink,
                              "runs": [{"text": text, "words": words,
                                        "font": font}]}]}


def _tes3_summary_table():
    """tes3 page 2's lattice, cut down to the shape that carried the defect.

    Two ruled columns (31.18-198.43-583.94) over a header row, then two
    summary rows the source draws as ONE full-width cell each -- there is
    no vertical rule under the course table -- with the label at x=34.02
    and the colon at 201.26, 82pt of white between them.
    """
    rows = [["Mata Kuliah", "Kredit"],
            ["Jumlah Bobot Kredit (SKS) : 144", ""],
            ["Indeks Prestasi Kumulatif (IPK) : 3,65", ""]]
    cells = [
        [_summary_cell(31.18, 42.52, 198.43, 59.52, "Mata Kuliah",
                       [[96.33, 111.99], [113.83, 133.27]]),
         _summary_cell(198.43, 42.52, 583.94, 59.52, "Kredit",
                       [[202.92, 222.27]])],
        [_summary_cell(31.18, 59.52, 583.94, 70.91,
                       "Jumlah Bobot Kredit (SKS) : 144",
                       [[34.02, 56.83], [58.67, 78.17], [80.01, 99.36],
                        [101.2, 118.67], [201.26, 203.06], [204.9, 215.78]]),
         None],
        [_summary_cell(31.18, 70.91, 583.94, 82.81,
                       "Indeks Prestasi Kumulatif (IPK) : 3,65",
                       [[34.02, 54.72], [56.56, 81.72], [83.56, 113.9],
                        [115.74, 131.08], [201.26, 203.06], [204.9, 218.74]]),
         None],
    ]
    return rows, cells


def test_a_wide_cell_is_dealt_at_the_grid_edge_inside_its_column_gap(tmp_path):
    """tes3 page 2's summary rows are single full-width cells of the
    lattice, each holding a label at the cell's left edge and a colon 82pt
    further in, at 201.26 -- one column, three rows. Drawn as one string
    from the cell's left edge, the substituted face put those colons at
    119.25, 110.59 and 132.27: the run-together the user reported as
    "jumlah bobot kredit sampai indeks prestasi kumulatif harusnya ':'
    sejajar".

    The gap is `WIDE_GAP_FACTOR` spaces wide AND the grid's own 198.43
    edge falls inside it, so the cell is dealt there: two cells, the
    second starting at a boundary the grid already had, which is why no
    column moves and no other cell is touched.

    Catches: leaving the cell whole, and dealing at the FIRST edge in the
    gap rather than the last, which would put the piece further from the
    x the source drew it at than the grid requires."""
    rows, cells = _tes3_summary_table()
    pack, entry = _table_pack(tmp_path, rows, cells, name="tc1")
    built, _ = ops.table_ops(pack, entry, [])
    table = built[0]
    assert table["rows"][1] == ["Jumlah Bobot Kredit (SKS)", ": 144"]
    assert table["rows"][2] == ["Indeks Prestasi Kumulatif (IPK)", ": 3,65"]
    # Each half is a cell in its own right, so the second one starts at the
    # 198.43 edge -- which is where both colons now land.
    assert table["widths"] == [167.25, 385.51]
    assert table["spans"][1] == [[1, 1], [1, 1]]


def test_dealing_a_wide_cell_leaves_the_lattice_it_draws_unchanged(tmp_path):
    """The deal must not draw a rule the source did not. Borders are asked
    of the page's own rules per cell edge, so the inner boundary -- which
    has no rule under the course table -- carries none, and the two halves
    still draw exactly the one box the whole cell drew.

    Catches: hardcoding 'LTRB' on the pieces, which would rule the summary
    block into columns the source never printed."""
    rows, cells = _tes3_summary_table()
    pack, entry = _table_pack(tmp_path, rows, cells, name="tc2")
    rules = [{"op": "rule", "dir": "v", "x": 31.18, "y": 42.52, "w": 0.0,
              "h": 40.29, "width": 0.5},
             {"op": "rule", "dir": "v", "x": 583.94, "y": 42.52, "w": 0.0,
              "h": 40.29, "width": 0.5}]
    built, _ = ops.table_ops(pack, entry, rules)
    left, right = built[0]["borders"][1]
    assert "R" not in left and "L" not in right
    assert "L" in left and "R" in right


def test_a_cell_with_no_wide_gap_is_never_dealt(tmp_path):
    """The negative half. "JUDUL :" has its colon 3.68pt after the label --
    ordinary word spacing, no grid edge in it -- so the cell stays whole
    however many columns it spans.

    Catches: dealing at every grid edge a spanning cell crosses, which
    would cut a centred caption into a left-aligned fragment and an empty
    one."""
    rows = [["Mata Kuliah", "Kredit"], ["JUDUL :", ""]]
    cells = [
        [_summary_cell(31.18, 42.52, 198.43, 59.52, "Mata Kuliah",
                       [[96.33, 111.99], [113.83, 133.27]]),
         _summary_cell(198.43, 42.52, 583.94, 59.52, "Kredit",
                       [[202.92, 222.27]])],
        [_summary_cell(31.18, 59.52, 583.94, 70.91, "JUDUL :",
                       [[34.02, 55.99], [59.67, 61.47]]), None],
    ]
    pack, entry = _table_pack(tmp_path, rows, cells, name="tc3")
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["rows"][1] == ["JUDUL :", ""]


def test_a_multi_line_cell_is_never_dealt(tmp_path):
    """A cut is a cell boundary for the WHOLE cell, and two lines of one
    cell can want it in different places -- so a cell with more than one
    line record is left whole even when one of its lines has a wide gap
    over an edge.

    Catches: dealing on the first line's geometry and silently moving the
    second line's text into a column it was never in."""
    rows = [["Mata Kuliah", "Kredit"], ["Jumlah Bobot Kredit (SKS) : 144", ""]]
    wide = _summary_cell(31.18, 59.52, 583.94, 70.91,
                         "Jumlah Bobot Kredit (SKS) : 144",
                         [[34.02, 56.83], [58.67, 78.17], [80.01, 99.36],
                          [101.2, 118.67], [201.26, 203.06], [204.9, 215.78]])
    wide["line_records"].append(dict(wide["line_records"][0]))
    cells = [
        [_summary_cell(31.18, 42.52, 198.43, 59.52, "Mata Kuliah",
                       [[96.33, 111.99], [113.83, 133.27]]),
         _summary_cell(198.43, 42.52, 583.94, 59.52, "Kredit",
                       [[202.92, 222.27]])],
        [wide, None],
    ]
    pack, entry = _table_pack(tmp_path, rows, cells, name="tc4")
    built, _ = ops.table_ops(pack, entry, [])
    assert built[0]["rows"][1][0] == "Jumlah Bobot Kredit (SKS) : 144"


def test_a_split_cell_is_shrunk_to_its_widest_line(tmp_path):
    """`fit.wrap` never breaks a single word, so a word wider than the
    cell's room comes back as a line of its own that still overflows. The
    split path used to take that at face value: enough lines for the
    rowspan, so it wrote them out at the recorded size.

    tes2's KODE column is the instance. "AGR42 01" wraps to exactly the
    two rows it spans, but "AGR42" in the helvetica substituted for the
    source face measures 26.23pt in 22.67pt of room (a 28.34pt column
    less `fit.PAD` on each side), so the code printed hard against the
    rule and into the MATA KULIAH column beside it -- it ran 40.74-66.97
    in a 39.69-68.03 cell, 1.05pt clear on each side against the source's
    3.29pt. Shrunk to the widest line it measures 22.65 and renders
    42.53-65.19.

    The geometry below is tes2 page 1's own column -- 28.34pt wide over
    two 11.34pt rows -- in the times this fixture's cells are set in,
    where the same string measures 24.89 and floors at 7.28.

    Catches: shrinking only on the single-line fallback, which is where
    this was handled and is the branch a two-line code never reaches."""
    rows = [["AGR42 01", "PENGANTAR"], ["", ""]]
    cells = [[_cell(39.69, 441.3, 68.03, 463.98, size=8.0,
                    lines=[_ink(42.98, 443.0, 64.74, 451.0),
                           _ink(48.0, 454.0, 59.0, 462.0)]),
              _cell(68.03, 441.3, 195.59, 463.98, size=8.0,
                    lines=[_ink(70.87, 443.0, 130.0, 451.0)])],
             [None, None]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="td1")
    table = ops.table_ops(pack, entry, [])[0][0]
    assert [row[0] for row in table["rows"]][:2] == ["AGR42", "01"]
    # Both lines take the shrunk size -- a code set half a point smaller
    # on its second line reads as a different code.
    assert table["fonts"][0][0] == ["times", "", 7.28]
    assert table["fonts"][1][0] == ["times", "", 7.28]
    room = table["widths"][0] - 2 * fit.PAD
    assert fit.width("AGR42", "times", "", 7.28) <= room + fit.TOLERANCE


def test_a_split_cell_whose_lines_already_fit_keeps_its_size(tmp_path):
    """The negative half: the shrink is driven by the widest line, so a
    cell that wraps into lines which already fit is left at the size the
    source set it in.

    Catches: shrinking every split cell by the ratio of its WHOLE text to
    the room, which would re-size most of a transcript to fix nothing."""
    rows = [["AB CD", "x"], ["", "y"]]
    cells = [[_cell(39.69, 441.3, 100.0, 463.98, size=8.0,
                    lines=[_ink(42.98, 443.0, 60.0, 451.0),
                           _ink(42.98, 454.0, 60.0, 462.0)]),
              _cell(100.0, 441.3, 227.56, 463.98, size=8.0,
                    lines=[_ink(103.0, 443.0, 130.0, 451.0)])],
             [None,
              _cell(100.0, 452.64, 227.56, 463.98, size=8.0,
                    lines=[_ink(103.0, 454.0, 130.0, 462.0)])]]
    pack, entry = _table_pack(tmp_path, rows, cells, name="td2")
    table = ops.table_ops(pack, entry, [])[0][0]
    assert table["fonts"][0][0] == ["times", "", 8.0]


def _glued_line(second_x=184.02):
    """tes9 page 1's "Direktur,/Director," line, with the comma's x open.

    Two runs on one line: "Director" at size 9, inking 146.76-187.29, and
    a "," at size 10.5 starting at `second_x`. At the source's own 184.02
    the comma is glued 3.27pt INSIDE the word's ink -- a differently sized
    trailing mark the page sets tight against the word, unusual but real.
    """
    def font(size):
        return {"name": "AAAA+Montserrat", "family": "Montserrat",
                "size": size, "bold": False, "italic": False,
                "color": "#231f20"}

    return [{"block": "p0001_b01", "bbox": [146.76, 481.54, 190.04, 492.04],
             "runs": [{"text": "Director", "words": [[146.76, 187.29]],
                       "font": font(9.0)},
                      {"text": ",", "words": [[second_x, second_x + 6.02]],
                       "font": font(10.5)}]}]


def _glued_block():
    return dict(BLOCK, bbox=[146.76, 481.54, 190.04, 492.04],
                text="Director,")


def test_a_run_is_cut_back_to_where_the_next_run_starts(tmp_path):
    """`_run_pieces` caps a piece's room at the next PIECE's pinned x, but
    the run's last piece used to keep its own ink edge whatever the line
    drew after it. On tes9's signature line that is 3.27pt of ink the
    comma beside it also claims: "Director" took all 40.53pt of its own
    extent while the "," was placed at 184.02 regardless.

    In template mode a cell's width is what walks the cursor to the next
    cell, so those 3.27pt pushed the comma to 187.29 -- clear of the word,
    with the gap showing, and at a size the source set for a mark it had
    glued on. Capping the room to 184.02 puts the comma back where the
    page drew it.

    Catches: measuring a run's last piece against its own ink whenever the
    line has another run after it."""
    built, _ = ops.run_ops(
        _pack(tmp_path, [_glued_block()], _glued_line()), 1)
    assert [(op["text"], op["x"], op["w"]) for op in built] == [
        ("Director", 146.76, 37.26), (",", 184.02, 6.02)]


def test_word_spaced_runs_keep_their_own_measured_ink(tmp_path):
    """The negative half, and the common case by far: two runs separated
    by real white space. The cap only ever CUTS, so a next run that starts
    after this one ends changes nothing -- "Director" keeps its full
    40.53pt the moment the comma is moved clear of it.

    Catches: capping every multi-run line to its neighbour, which would
    re-measure every ordinary line on every page against a gap that is
    not overlap at all."""
    built, _ = ops.run_ops(
        _pack(tmp_path, [_glued_block()], _glued_line(second_x=200.0)), 1)
    assert [(op["text"], op["x"], op["w"]) for op in built] == [
        ("Director", 146.76, 40.53), (",", 200.0, 6.02)]


def test_a_run_starting_left_of_the_one_before_it_cuts_nothing(tmp_path):
    """The other guard. A next run whose x is at or left of this piece's
    OWN start is not a gap to close -- runs that far out of order are a
    document-shaped surprise -- and a piece cannot be given negative room
    to fit type into.

    Catches: a cap written as `min(edge, limit)`, which hands `_run_size`
    a negative width and floors the whole run at `fit.MIN_SCALE` for
    nothing."""
    built, _ = ops.run_ops(
        _pack(tmp_path, [_glued_block()], _glued_line(second_x=140.0)), 1)
    assert built[0]["w"] == 40.53
    assert built[0]["size"] == 9.0


def test_a_blank_run_never_cuts_the_run_before_it(tmp_path):
    """`_line_runs` skips a run with no visible text, so nothing is drawn
    at its x and there is nothing there to overprint. Only a run that gets
    drawn may cut the one before it short.

    Catches: reading the next run's x straight out of the list, which lets
    a stray whitespace run -- extraction emits them -- shrink the word in
    front of it."""
    lines = _glued_line()
    lines[0]["runs"].insert(1, {"text": " ", "words": [[150.0, 152.0]],
                                "font": lines[0]["runs"][0]["font"]})
    built, _ = ops.run_ops(_pack(tmp_path, [_glued_block()], lines), 1)
    assert [(op["text"], op["w"]) for op in built] == [
        ("Director", 37.26), (",", 6.02)]
