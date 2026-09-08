from dockit.codegen import fonts
from dockit.codegen import ops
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
    assert (family, style) == ("helvetica", "B")
    assert warning == "Garamond -> helvetica (core-font fallback)"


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
    assert warnings == ["Garamond -> helvetica (core-font fallback)"]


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
