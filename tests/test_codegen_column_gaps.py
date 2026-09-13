"""A line laid out as columns is emitted as columns, not as a sentence.

`tes5` page 2 prints a grade legend beside the biodata -- "Nilai Huruf |
Bobot Nilai | Level" over "Grade | Point | Level", "A | 4 | Coba" and
"B | 3 | Coba 2" -- with its three fields 35 to 66pt apart. Extraction
writes ONE space between two words however far apart they were, so the
legend arrives as one run of text, and both generators draw a run as a
single `Cell`: the columns collapsed into "Nilai Huruf Bobot Nilai Level"
and "A 4 Coba", which is what the user reported as a legend with no
column structure.

The positions were in the record all along. `ops._gap_cuts` deals the run
at every gap at least `WIDE_GAP_FACTOR` of the drawing face's own spaces
wide, and each piece is then a `Cell` at the x the source measured for
it. The same cut puts "With Distinction" back under "Memuaskan" on the
left-hand block of the same page.

Measured against the face's SPACE rather than against the run's own
median gap: a legend row is half column gaps, so its median IS a column
gap and no gap in such a row ever looks wide -- which is exactly the row
this has to cut.
"""

from dockit.codegen import common, ops
from dockit.docpack import DocPack

FONT = {"name": "AAAA+Calibri", "family": "Calibri", "size": 8.0,
        "bold": False, "italic": False, "color": "#000000"}

BLOCK = {"id": "p0001_b01", "page": 1, "bbox": [360.0, 180.0, 530.0, 230.0],
         "role": "body", "text": "", "order": 0, "font": dict(FONT)}


def _line(tokens, top, block="p0001_b01"):
    return {"block": block,
            "bbox": [tokens[0][1], top, tokens[-1][2], top + 11.0],
            "runs": [{"text": " ".join(t[0] for t in tokens),
                      "words": [[t[1], t[2]] for t in tokens],
                      "font": dict(FONT)}]}


def _pack(tmp_path, lines, blocks=None, name="dp"):
    pack = DocPack.create(tmp_path / name)
    pack.write_page(1, "", blocks or [BLOCK])
    pack.write_page_lines(1, lines)
    pack.write_manifest(pack.build_manifest(
        source="x", sha256="y", kind="digital", ocr=None, toc=[],
        pages=[{"n": 1, "chars": 1, "est_tokens": 1, "tables": 0, "images": 0,
                "heading": None, "ocr_conf": None, "width": 595.28,
                "height": 841.89}],
        tables=[]))
    return pack


# `tes5` page 2's legend, at its own coordinates. Word gaps inside a
# field are 1.8pt; the gaps between fields are 35.4 and 44.5pt.
LEGEND = [
    _line([("Nilai", 361.0, 375.5), ("Huruf", 377.3, 395.9),
           ("Bobot", 431.3, 451.0), ("Nilai", 452.8, 467.3),
           ("Level", 511.8, 528.5)], 186.3),
    _line([("Grade", 368.5, 388.4), ("Point", 440.9, 457.7),
           ("Level", 511.9, 528.4)], 197.7),
    _line([("A", 376.1, 380.7), ("4", 447.3, 451.3),
           ("Coba", 510.5, 527.0)], 208.3),
    _line([("B", 376.2, 380.6), ("3", 447.3, 451.3),
           ("Coba", 507.6, 524.1), ("2", 525.9, 529.9)], 218.2),
]


def test_a_legend_row_is_emitted_as_one_op_per_field(tmp_path):
    """The defect itself: four rows, each one `Cell` of run-together text,
    become one op per field at the field's own x.

    Catches: leaving the run whole, which is what printed "Nilai Huruf
    Bobot Nilai Level" with three columns' worth of spacing lost."""
    built, _ = ops.run_ops(_pack(tmp_path, LEGEND), 1)
    by_row = {}
    for op in built:
        by_row.setdefault(op["y"], []).append((op["text"], op["x"]))
    assert by_row[186.3] == [("Nilai Huruf", 361.0), ("Bobot Nilai", 431.3),
                             ("Level", 511.8)]
    assert by_row[208.3] == [("A", 376.1), ("4", 447.3), ("Coba", 510.5)]
    assert by_row[218.2] == [("B", 376.2), ("3", 447.3), ("Coba 2", 507.6)]


def test_every_field_keeps_the_source_s_own_x(tmp_path):
    """The point of the fix, stated as the geometry it restores: each
    field is drawn where the source drew it, gaps and all. The source
    centres each field in its column, so the columns are an offset
    relationship rather than one x -- which is precisely what a
    single `Cell` cannot reproduce and only a per-field x can.

    Catches: a cut that keeps the pieces in order but re-flows them from
    the run's left edge, which lines the fields up on nothing."""
    built, _ = ops.run_ops(_pack(tmp_path, LEGEND), 1)
    placed = {}
    for op in built:
        placed.setdefault(round(op["y"], 1), []).append(op["x"])
    assert placed == {186.3: [361.0, 431.3, 511.8],
                      197.7: [368.5, 440.9, 511.9],
                      208.3: [376.1, 447.3, 510.5],
                      218.2: [376.2, 447.3, 507.6]}


def test_a_word_space_is_never_a_column_gap(tmp_path):
    """The negative half. An ordinary sentence's word gaps are one space
    each and must leave it one op, or every line in the corpus would be
    dealt into a cell per word.

    Catches: a threshold measured in points instead of in the face's own
    spaces, and a factor small enough to catch the wider gap either side
    of a justified line's stretched space."""
    prose = _line([("Sebuah", 360.0, 383.0), ("kalimat", 385.0, 412.0),
                   ("biasa", 414.0, 434.0), ("saja", 436.0, 452.0)], 186.3)
    built, _ = ops.run_ops(_pack(tmp_path, [prose]), 1)
    assert [(op["text"], op["x"]) for op in built] == [
        ("Sebuah kalimat biasa saja", 360.0)]


def test_a_piece_is_boxed_by_the_piece_beside_it(tmp_path):
    """A piece's width is the room it really has -- up to where the next
    piece is drawn -- not its own ink, because that is what `ops._run_size`
    narrows a substituted face against and what
    `tests/fidelity/metrics.py` scores an overflow against. The last piece
    of the run keeps its own measured width, which is where the run ends.

    Catches: boxing every piece at its ink, which reports the two thirds
    of a legend row that is deliberate white space as room the text does
    not have."""
    built, _ = ops.run_ops(_pack(tmp_path, LEGEND), 1)
    row = [op for op in built if op["y"] == 186.3]
    assert [op["w"] for op in row] == [70.3, 80.5, 16.7]
    assert row[0]["x"] + row[0]["w"] == row[1]["x"]


def test_a_run_whose_text_and_positions_disagree_is_left_whole(tmp_path):
    """No gap can be measured on a run whose tokens and `words` are not
    parallel, so it is left exactly as the source drew it rather than cut
    in the wrong place -- the same answer the colon path gives.

    Catches: indexing `words` by a token index without checking the two
    are the same length."""
    broken = {"block": "p0001_b01", "bbox": [360.0, 186.3, 530.0, 197.3],
              "runs": [{"text": "Nilai Huruf Bobot", "words": [[360.0, 530.0]],
                        "font": dict(FONT)}]}
    built, _ = ops.run_ops(_pack(tmp_path, [broken]), 1)
    assert [(op["text"], op["x"]) for op in built] == [
        ("Nilai Huruf Bobot", 360.0)]


def test_template_rows_carry_the_columns_as_a_cell_chain(tmp_path):
    """Template mode groups the same run ops into flowing rows, so the cut
    reaches it with no second implementation: a legend row becomes a chain
    of three cells with the source's own gaps between them.

    Catches: fixing only the absolute path, which is half the reported
    defect."""
    ir = common.build_ir(_pack(tmp_path, LEGEND), mode="template")
    rows = [row for row in ir["pages"][0]["rows"] if row["kind"] == "text"]
    assert [len(row["cells"]) for row in rows] == [3, 3, 3, 3]
    assert [cell["x"] for cell in rows[0]["cells"]] == [361.0, 431.3, 511.8]


def test_flow_mode_never_sees_the_cut(tmp_path):
    """`flow` is a frozen contract: one `text` op per block, no
    coordinates, built from `page_blocks` and never from the line sidecar.

    Catches: hooking the cut into `build_ir` instead of into the line
    path, which would change a byte-identical output."""
    block = dict(BLOCK, text="Nilai Huruf Bobot Nilai Level\nA 4 Coba")
    ir = common.build_ir(_pack(tmp_path, LEGEND, [block]), mode="flow")
    assert [op["op"] for op in ir["pages"][0]["ops"]] == ["text"]
    assert ir["pages"][0]["ops"][0]["text"] == block["text"]
