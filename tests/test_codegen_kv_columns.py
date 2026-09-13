"""A biodata block's colons are one column in the generated PDF too.

The source of `tes`, `tes2`, `tes3`, `tes5` and `tes7` prints every
`label : value` line of a biodata header with its colon at ONE x. Both
generators draw a source line as a single `Cell` at an explicit x, so
everything inside that cell lands wherever the SUBSTITUTED core font's
advance widths put it: `tes` page 1's seven colons, all at 205.62 in the
source, came out (measured with `pdftotext -bbox`) at 83.03, 100.37,
115.20, 129.37, 147.34, 158.03 and 168.01.

The fix deals such a line at its colon and pins the colon to the column,
which is the only thing a `Cell` at an explicit x can be pinned by. The
column detection itself is `convert.docx_layout.colon_columns`, imported
unchanged -- the same function the Word path lays these values into a
table column with -- so the two converters cannot disagree about where a
column is or whether there is one.

The VALUE is dealt off the colon in turn, so that it too is drawn at the
x the source measured for it rather than at wherever the substituted
face's ": " happens to end. That is what puts a wrapped continuation line
under the value it continues: `tes5` page 2's thesis title ran to a
second line the source set at the value column, which is a line and so a
`Cell` of its own, and the two agreed only once both were placed by the
source's own measurement.
"""

from dockit.codegen import common, ops
from dockit.docpack import DocPack

FONT = {"name": "AAAA+Times", "family": "Times", "size": 12.0,
        "bold": False, "italic": False, "color": "#000000"}

BLOCK = {"id": "p0001_b01", "page": 1, "bbox": [40.0, 100.0, 400.0, 200.0],
         "role": "body", "text": "", "order": 0, "font": dict(FONT)}


def _line(tokens, top, block="p0001_b01"):
    """One line from ``(text, x0, x1)`` tokens, as `page_lines` records it."""
    return {"block": block,
            "bbox": [tokens[0][1], top, tokens[-1][2], top + 14.0],
            "runs": [{"text": " ".join(t[0] for t in tokens),
                      "words": [[t[1], t[2]] for t in tokens],
                      "font": dict(FONT)}]}


def _pack(tmp_path, lines, blocks=None, name="dp", width=595.28):
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", blocks or [BLOCK])
    pack.write_page_lines(1, lines)
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None, "width": width,
                "height": 841.89}],
        tables=[]))
    return pack


# Three biodata rows whose colons sit at 100.0, 101.5 and 103.0 -- one
# column under `KV_COLON_TOL`, median 101.5. The value beside each colon
# starts a different distance along, which is exactly what stops the
# column from surviving as a single `Cell` per line.
BIODATA = [
    _line([("Nama", 40.0, 80.0), (":", 100.0, 103.0), ("Ali", 106.0, 130.0)],
          100.0),
    _line([("Alamat", 40.0, 90.0), (":", 101.5, 104.5),
           ("Bogor", 107.0, 140.0)], 120.0),
    _line([("Kota", 40.0, 75.0), (":", 103.0, 106.0), ("Depok", 109.0, 145.0)],
          140.0),
]


def test_a_biodata_block_s_colons_are_emitted_at_one_x(tmp_path):
    """The defect itself. Each line becomes a label op at its own x, a
    colon op of its own, and a value op; and every colon op is at the
    column's median.

    Catches: pinning the value's first glyph instead of the colon (which
    leaves the colons scattered by whatever the label happens to measure),
    and picking an endpoint instead of the median."""
    built, warnings = ops.run_ops(_pack(tmp_path, BIODATA), 1)
    colons = [op for op in built if op["text"] == ":"]
    assert len(colons) == 3
    assert [op["x"] for op in colons] == [101.5, 101.5, 101.5]
    assert warnings == []


def test_the_value_is_drawn_at_the_x_the_source_measured_for_it(tmp_path):
    """The value is its own piece, at its own x -- not glued to the colon
    and so not placed by whatever the substituted face draws ": " as.

    `tes5` page 2 is the case: the source starts "Efektivitas" at 104.88
    and sets the title's wrapped continuation ("Lifeskill ...") under it
    at the same 104.88. The continuation is a line of its own and so
    already a `Cell` of its own, at 104.88; leaving the value glued to
    its colon put it at 106.16, 1.55pt clear of the line it was supposed
    to head.

    Catches: dealing a kv line in two and stopping there, which pins the
    colon but leaves the value floating on the colon's rendered width."""
    built, _ = ops.run_ops(_pack(tmp_path, BIODATA), 1)
    values = [op for op in built if op["text"] in ("Ali", "Bogor", "Depok")]
    assert [op["x"] for op in values] == [106.0, 107.0, 109.0]
    # Each value starts exactly where the source's own word box starts,
    # which is the only thing a continuation line can be under.
    assert [op["w"] for op in values] == [24.0, 33.0, 36.0]


def test_the_label_keeps_its_own_x_and_is_boxed_up_to_the_column(tmp_path):
    """The label does not move -- only the colon does -- and its box runs
    to where the colon is now pinned rather than to its own ink.

    That box is what `tests/fidelity/metrics.py` scores the label's width
    against and what `ops._run_size` narrows it to fit, so a label that
    would overprint the column shrinks instead of colliding with it; in
    template mode it is also the `Cell` width that walks the cursor to the
    value with no gap cell between them.

    Catches: boxing the label at its measured ink (`overflow_cells` then
    counts every label as a defect), and moving the label with the colon."""
    built, _ = ops.run_ops(_pack(tmp_path, BIODATA), 1)
    labels = [op for op in built if op["text"] in ("Nama", "Alamat", "Kota")]
    assert [op["x"] for op in labels] == [40.0, 40.0, 40.0]
    assert [op["w"] for op in labels] == [61.5, 61.5, 61.5]
    assert [op["y"] for op in labels] == [100.0, 120.0, 140.0]


def test_the_pieces_of_a_line_carry_its_whole_text_and_one_size(tmp_path):
    """Nothing is lost at the cuts and nothing is printed twice, and every
    piece of one stretch of type keeps one size.

    Catches: dropping the colon (the Word path emits it as its own column
    and drops it from both sides -- that is right there and wrong here),
    and fitting each piece independently, which prints a label a size away
    from its value."""
    built, _ = ops.run_ops(_pack(tmp_path, BIODATA), 1)
    first = [op for op in built if op["y"] == 100.0]
    assert [op["text"] for op in first] == ["Nama", ":", "Ali"]
    assert len({op["size"] for op in first}) == 1


def test_a_lone_key_value_line_is_never_moved_onto_a_column(tmp_path):
    """`colon_columns` drops a cluster of one: a single `label : value`
    line does not prove a layout is columnar, so nothing about it MOVES.

    Its 20pt gap is still a gap the source drew (`_gap_cuts`), so the line
    is dealt there and both pieces are drawn at the x the source measured
    for them -- 40.0 and 100.0, its own, not a median of anything. The
    colon is not dealt off its value either: only a line on a column gets
    that, and this line is not on one.

    Catches: clustering on one line, which would deal every prose colon
    in the corpus into a fake column."""
    lines = [_line([("Nama", 40.0, 80.0), (":", 100.0, 103.0),
                    ("Ali", 106.0, 130.0)], 100.0)]
    built, _ = ops.run_ops(_pack(tmp_path, lines), 1)
    assert [(op["text"], op["x"], op["w"]) for op in built] == [
        ("Nama", 40.0, 60.0), (": Ali", 100.0, 30.0)]


def test_a_colon_outside_every_column_is_not_touched(tmp_path):
    """A prose line that happens to carry a colon sits beside the biodata
    block and keeps its own geometry: its colon at 200.0 is 98.5pt from
    the column and belongs to no cluster.

    Catches: snapping every colon on the page to the nearest column
    however far away it is."""
    prose = _line([("Catatan", 40.0, 95.0), (":", 200.0, 203.0),
                   ("lihat", 206.0, 240.0)], 160.0)
    built, _ = ops.run_ops(_pack(tmp_path, BIODATA + [prose]), 1)
    stray = [op for op in built if op["y"] == 160.0]
    assert [(op["text"], op["x"]) for op in stray] == [
        ("Catatan", 40.0), (": lihat", 200.0)]


def test_a_value_only_line_has_no_label_and_is_never_cut(tmp_path):
    """`line_colon_x` refuses a line whose FIRST token is the colon --
    there is no label, so there is no key/value row to build. `tes6` page
    2 prints a whole biodata block that way.

    Catches: reading the colon's x without checking a label precedes it,
    which would build a column out of lines that have nothing to put left
    of it."""
    lines = [_line([(":", 100.0, 103.0), ("Ali", 106.0, 130.0)], 100.0),
             _line([(":", 101.0, 104.0), ("Bogor", 107.0, 140.0)], 120.0)]
    built, _ = ops.run_ops(_pack(tmp_path, lines), 1)
    assert [(op["text"], op["x"]) for op in built] == [
        (": Ali", 100.0), (": Bogor", 101.0)]


def test_two_side_by_side_columns_are_pinned_independently(tmp_path):
    """`tes5` and `tes7` print TWO biodata blocks across the page. They
    are two clusters, not one, and each has to keep its own x -- pulling
    the right-hand values onto the left column's median would drag them
    across the page.

    Catches: taking a single median over every colon on the page."""
    lines = [
        _line([("Nama", 40.0, 80.0), (":", 100.0, 103.0),
               ("Ali", 106.0, 130.0)], 100.0),
        _line([("Kota", 40.0, 75.0), (":", 102.0, 105.0),
               ("Depok", 108.0, 145.0)], 120.0),
        _line([("Prodi", 300.0, 340.0), (":", 360.0, 363.0),
               ("Agribisnis", 366.0, 430.0)], 100.0, block="p0001_b02"),
        _line([("Jenjang", 300.0, 350.0), (":", 362.0, 365.0),
               ("S1", 368.0, 385.0)], 120.0, block="p0001_b02"),
    ]
    blocks = [BLOCK, dict(BLOCK, id="p0001_b02",
                          bbox=[300.0, 100.0, 440.0, 140.0])]
    built, _ = ops.run_ops(_pack(tmp_path, lines, blocks), 1)
    values = sorted(op["x"] for op in built if op["text"].startswith(":"))
    assert values == [101.0, 101.0, 361.0, 361.0]


def test_a_colon_fused_to_its_value_moves_with_it(tmp_path):
    """`tes2` page 2 reads 'Keterangan :A : Coba (4)': extraction only
    inserts a space where the gap is wide enough, so the colon and the
    'A' beside it arrive as ONE token. The whole token is the value's
    first word and is pinned by its colon, which is what puts that line in
    the same column as 'Judul Skripsi' -- both sit at 121.89 in the
    source.

    Catches: matching a bare ':' token only, which skips the label's colon
    and takes the one inside the value further along."""
    lines = [_line([("Keterangan", 40.0, 110.0), (":A", 120.0, 128.0),
                    (":", 140.0, 143.0), ("Coba", 146.0, 180.0)], 100.0),
             _line([("Judul", 40.0, 75.0), (":", 122.0, 125.0),
                    ("Efektivitas", 128.0, 200.0)], 120.0)]
    built, _ = ops.run_ops(_pack(tmp_path, lines), 1)
    pinned = [op for op in built if op["text"].startswith(":")]
    # ':A' carries one x, the colon's, so there is no value to deal off
    # it (`_value_cut`) and the whole fused token is pinned; the bare ':'
    # of the line below is pinned and its value dealt off it. Both colons
    # land on the column.
    assert [op["text"] for op in pinned] == [":A", ": Coba", ":"]
    assert [op["x"] for op in pinned] == [121.0, 140.0, 121.0]


def test_a_run_whose_text_and_positions_disagree_is_left_whole(tmp_path):
    """An index into a run whose tokens and `words` are not parallel
    reports one token's position for another, so the line is left exactly
    as the source drew it rather than cut in the wrong place.

    Catches: indexing `words` by a token index without checking the two
    are the same length."""
    broken = {"block": "p0001_b01", "bbox": [40.0, 160.0, 200.0, 174.0],
              "runs": [{"text": "Ket : nilai", "words": [[40.0, 200.0]],
                        "font": dict(FONT)}]}
    built, _ = ops.run_ops(_pack(tmp_path, BIODATA + [broken]), 1)
    stray = [op for op in built if op["y"] == 160.0]
    assert [(op["text"], op["x"]) for op in stray] == [("Ket : nilai", 40.0)]


def test_template_rows_carry_the_split_as_a_cell_chain(tmp_path):
    """Template mode groups the same run ops into flowing rows, so the
    split reaches it with no second implementation: each biodata row
    becomes a label cell, a colon cell and a value cell, and the colon
    cells all start at the column.

    Catches: fixing only the absolute path, which is half the reported
    defect -- the user's pass found it in both modes of both targets."""
    ir = common.build_ir(_pack(tmp_path, BIODATA), mode="template")
    rows = [row for row in ir["pages"][0]["rows"] if row["kind"] == "text"]
    assert [len(row["cells"]) for row in rows] == [3, 3, 3]
    assert [row["cells"][1]["x"] for row in rows] == [101.5, 101.5, 101.5]
    # Every cell ends exactly where the next one starts, so the emitted
    # Cell chain needs no gap cell to hold either column.
    assert all(cell["x"] + cell["w"] == row["cells"][index + 1]["x"]
               for row in rows
               for index, cell in enumerate(row["cells"][:-1]))


def test_a_colon_that_opens_its_own_run_is_still_pinned(tmp_path):
    """A line is split into runs at every font change, so a bold label can
    end one run and leave the colon opening the next. The colon starts no
    new piece there -- the run already starts at it -- but it still has to
    be MOVED onto the column, which is the whole point of the line.

    Catches: dropping a cut at token 0 along with the pin that came with
    it, which leaves such a colon wherever the source drew it while every
    other colon in the block moves to the median."""
    bold = dict(FONT, bold=True)
    split = {"block": "p0001_b01", "bbox": [40.0, 160.0, 145.0, 174.0],
             "runs": [{"text": "Kota", "words": [[40.0, 75.0]], "font": bold},
                      {"text": ": Depok", "words": [[100.0, 103.0],
                                                    [106.0, 145.0]],
                       "font": dict(FONT)}]}
    # Colons at 100.0, 101.5 and 103.0: one cluster, median 101.5, so the
    # colon that opens its run is the one with 1.5pt to travel.
    built, _ = ops.run_ops(_pack(tmp_path, BIODATA[1:] + [split]), 1)
    stray = [op for op in built if op["y"] == 160.0]
    assert [(op["text"], op["x"], op["w"]) for op in stray] == [
        ("Kota", 40.0, 35.0), (":", 101.5, 4.5), ("Depok", 106.0, 39.0)]


def test_a_wrapped_value_s_continuation_lands_under_the_value(tmp_path):
    """The reported defect, at the geometry that fixes it. `tes5` page 2's
    thesis title runs to a second line the source sets at the value
    column; the continuation has no colon of its own, so nothing in the
    colon machinery touches it -- it is a line, and so a `Cell`, at its
    own 104.88.

    The value it continues has to reach the SAME x, and does so by being
    dealt off its colon and placed at the source's own measurement rather
    than at wherever the substituted face draws ": " to. Measured with
    `pdftotext -bbox`, the value's first glyph moved from 106.16 to
    107.71 in the generated PDF and the continuation was already at
    107.71 (104.88 plus one `Cell` pad).

    Catches: pinning the value to the colon's column instead of to its own
    x, which leaves the two 1.55pt apart and reintroduces the defect the
    moment the face or the size changes."""
    lines = [
        _line([("Judul", 28.4, 45.3), ("Skripsi", 47.1, 68.2),
               (":", 99.2, 101.3), ("Efektivitas", 104.9, 138.4)], 267.1),
        _line([("Lifeskill", 104.9, 128.6), ("Teknologi", 130.4, 162.0)],
              275.6),
        _line([("Thesis", 28.4, 48.2), ("Title", 50.0, 64.1),
               (":", 99.2, 101.3), ("Analisa", 104.9, 128.6)], 289.8),
    ]
    built, _ = ops.run_ops(_pack(tmp_path, lines), 1)
    placed = {op["text"]: op["x"] for op in built}
    assert placed["Efektivitas"] == placed["Lifeskill Teknologi"] == 104.9
    assert placed["Analisa"] == 104.9
    # ...and the colons are still on their column, one x, left of it all.
    assert [op["x"] for op in built if op["text"] == ":"] == [99.2, 99.2]


def test_flow_mode_never_sees_the_split(tmp_path):
    """`flow` is a frozen contract: one `text` op per block, no
    coordinates, built from `page_blocks` and never from the line
    sidecar.

    Catches: hooking the split into `build_ir` instead of into the line
    path, which would change a byte-identical output."""
    block = dict(BLOCK, text="Nama : Ali\nAlamat : Bogor\nKota : Depok")
    ir = common.build_ir(_pack(tmp_path, BIODATA, [block]), mode="flow")
    assert [op["op"] for op in ir["pages"][0]["ops"]] == ["text"]
    assert ir["pages"][0]["ops"][0]["text"] == block["text"]
