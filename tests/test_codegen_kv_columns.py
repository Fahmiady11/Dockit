"""A biodata block's colons are one column in the generated PDF too.

The source of `tes`, `tes2`, `tes3`, `tes5` and `tes7` prints every
`label : value` line of a biodata header with its colon at ONE x. Both
generators draw a source line as a single `Cell` at an explicit x, so
everything inside that cell lands wherever the SUBSTITUTED core font's
advance widths put it: `tes` page 1's seven colons, all at 205.62 in the
source, came out (measured with `pdftotext -bbox`) at 83.03, 100.37,
115.20, 129.37, 147.34, 158.03 and 168.01.

The fix deals such a line in two at its colon and pins the right-hand
piece to the column, which is the only thing a `Cell` at an explicit x
can be pinned by. The column detection itself is
`convert.docx_layout.colon_columns`, imported unchanged -- the same
function the Word path lays these values into a table column with -- so
the two converters cannot disagree about where a column is or whether
there is one.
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
    """The defect itself. Each line becomes a label op at its own x and a
    value op starting AT the colon, and every value op starts at the
    column's median.

    Catches: pinning the value's first glyph instead of the colon (which
    leaves the colons scattered by whatever the label happens to measure),
    and picking an endpoint instead of the median."""
    built, warnings = ops.run_ops(_pack(tmp_path, BIODATA), 1)
    values = [op for op in built if op["text"].startswith(":")]
    assert [op["text"] for op in values] == [": Ali", ": Bogor", ": Depok"]
    assert [op["x"] for op in values] == [101.5, 101.5, 101.5]
    assert warnings == []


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
    labels = [op for op in built if not op["text"].startswith(":")]
    assert [op["text"] for op in labels] == ["Nama", "Alamat", "Kota"]
    assert [op["x"] for op in labels] == [40.0, 40.0, 40.0]
    assert [op["w"] for op in labels] == [61.5, 61.5, 61.5]
    assert [op["y"] for op in labels] == [100.0, 120.0, 140.0]


def test_the_two_pieces_of_a_line_carry_its_whole_text_and_one_size(tmp_path):
    """Nothing is lost at the cut and nothing is printed twice, and both
    halves of one stretch of type keep one size.

    Catches: dropping the colon (the Word path emits it as its own column
    and drops it from both sides -- that is right there and wrong here),
    and fitting each piece independently, which prints a label a size away
    from its value."""
    built, _ = ops.run_ops(_pack(tmp_path, BIODATA), 1)
    first = [op for op in built if op["y"] == 100.0]
    assert len(first) == 2
    assert " ".join(op["text"] for op in first) == "Nama : Ali"
    assert first[0]["size"] == first[1]["size"]


def test_a_lone_key_value_line_is_left_exactly_as_it_was(tmp_path):
    """`colon_columns` drops a cluster of one: a single `label : value`
    line does not prove a layout is columnar, and an ordinary sentence
    containing a colon must not be cut in two.

    Catches: clustering on one line, which would deal every prose colon
    in the corpus into a fake column."""
    lines = [_line([("Nama", 40.0, 80.0), (":", 100.0, 103.0),
                    ("Ali", 106.0, 130.0)], 100.0)]
    built, _ = ops.run_ops(_pack(tmp_path, lines), 1)
    assert [(op["text"], op["x"], op["w"]) for op in built] == [
        ("Nama : Ali", 40.0, 90.0)]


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
        ("Catatan : lihat", 40.0)]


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
    values = [op for op in built if op["text"].startswith(":")]
    assert [op["text"] for op in values] == [":A : Coba", ": Efektivitas"]
    assert [op["x"] for op in values] == [121.0, 121.0]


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


def test_template_rows_carry_the_split_as_two_cells(tmp_path):
    """Template mode groups the same run ops into flowing rows, so the
    split reaches it with no second implementation: each biodata row
    becomes a label cell and a value cell, and the value cells all start
    at the column.

    Catches: fixing only the absolute path, which is half the reported
    defect -- the user's pass found it in both modes of both targets."""
    ir = common.build_ir(_pack(tmp_path, BIODATA), mode="template")
    rows = [row for row in ir["pages"][0]["rows"] if row["kind"] == "text"]
    assert [len(row["cells"]) for row in rows] == [2, 2, 2]
    assert [row["cells"][1]["x"] for row in rows] == [101.5, 101.5, 101.5]
    # The label cell ends exactly where the value cell starts, so the
    # emitted Cell chain needs no gap cell to hold the column.
    assert all(row["cells"][0]["x"] + row["cells"][0]["w"]
               == row["cells"][1]["x"] for row in rows)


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
