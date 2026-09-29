"""F4c (spec 2026-09-29): a word's own colour survives into `--target spec`
when the words of one run change colour -- the owner's notes H22-1 (a grey
letterhead line with two blue values), E4-3 (biodata values red, labels
black) and E4-5 (IPK/predikat values red). Ingest records it per word
(`lines.json` `colors`), `ops._run_pieces` carries it per piece
(`piece_color`, read by the spec target only), and `teks`, `teks_ganda`,
`biodata` and `rekap` write it. Synthetic fixtures only."""

from dockit.codegen import ops

GREY, LINK_BLUE, RED = "#333333", "#4288ca", "#cc0000"


# ---------- ops: colour stretches per piece ----------

def test_colour_spans_cut_where_the_colour_changes():
    tokens = ["Website:", "www.contoh.ac.id", "e-Mail:", "info@contoh.ac.id"]
    assert ops.colour_spans(tokens, [GREY, GREY, GREY, LINK_BLUE]) == [
        ["Website: www.contoh.ac.id e-Mail:", GREY], ["info@contoh.ac.id", LINK_BLUE]]
    assert ops.colour_spans(["a", "b"], [RED, RED]) == [["a b", RED]]


def test_an_unmeasured_word_joins_its_neighbours_stretch():
    assert ops.colour_spans(["a", "b", "c"], [RED, None, GREY]) == [["a b", RED], ["c", GREY]]
    assert ops.colour_spans(["a", "b", "c"], [None, RED, GREY]) == [["a b", RED], ["c", GREY]]
    assert ops.colour_spans(["a", "b"], [None, None]) == [["a b", None]]


def _line(colors=None):
    """One biodata-shaped line, 'Nama : Contoh Satu', in one run."""
    run_ = {"text": "Nama : Contoh Satu", "words": [[30.0, 52.0], [150.0, 153.0],
                                                   [160.0, 195.0], [197.0, 215.0]],
            "font": {"name": "Helvetica", "family": "Helvetica", "size": 9.0,
                     "bold": False, "italic": False, "color": "#000000"}}
    if colors is not None:
        run_["colors"] = colors
    return {"block": "b1", "bbox": [30.0, 100.0, 215.0, 110.0], "baseline": 108.0, "runs": [run_]}


def _ops(lines):
    built, _ = ops._line_runs(lines, {"b1": {"id": "b1", "role": "body"}}, 1)
    return built


def test_pieces_carry_their_colours_and_are_otherwise_unchanged():
    """Two lines so the colon is a column (`_colon_shift`): each run is dealt
    into label / ':' / value. The ops without `colors` are the ops with
    them, minus `piece_color` -- the PHP targets read the same stream."""
    second = _line()
    second["bbox"] = [30.0, 120.0, 215.0, 130.0]
    second["baseline"] = 128.0
    plain = _ops([_line(), second])
    colours = ["#000000", "#000000", RED, RED]
    coloured_second = _line(colours)
    coloured_second["bbox"], coloured_second["baseline"] = second["bbox"], second["baseline"]
    coloured = _ops([_line(colours), coloured_second])
    assert [op["text"] for op in coloured[:3]] == ["Nama", ":", "Contoh Satu"]
    assert [op["piece_color"] for op in coloured[:3]] == [
        [["Nama", "#000000"]], [[":", "#000000"]], [["Contoh Satu", RED]]]
    assert [{k: v for k, v in op.items() if k != "piece_color"} for op in coloured] == plain
    assert all("piece_color" not in op for op in plain)


def test_colours_not_parallel_to_the_words_are_ignored():
    """A docpack written by some other rule (three colours for four words)
    must not colour the wrong words: the op is the one without colours."""
    assert _ops([_line(["#000000", RED, RED])]) == _ops([_line()])


def test_a_dealt_table_cell_keeps_its_own_words_colours():
    run_ = {"text": "Jumlah SKS 24", "words": [[10.0, 40.0], [42.0, 60.0], [150.0, 160.0]],
            "font": {"name": "Helvetica", "size": 9.0, "color": "#000000"},
            "colors": ["#000000", "#000000", RED]}
    cell_ = {"bbox": [5.0, 0.0, 170.0, 12.0], "line_records": [{"bbox": [10.0, 2.0, 160.0, 11.0],
                                                             "runs": [run_]}]}
    pieces = ops._deal_cell(cell_, "Jumlah SKS 24", [(2, 100.0)], 170.0)
    runs = [piece[1]["line_records"][0]["runs"][0] for piece in pieces]
    assert [(r["text"], r["colors"]) for r in runs] == [("Jumlah SKS", ["#000000", "#000000"]),
                                                        ("24", [RED])]


def test_a_misaligned_colours_list_is_dropped_from_both_dealt_pieces():
    run_ = {"text": "Jumlah SKS 24 sks", "words": [[10.0, 40.0], [42.0, 60.0], [150.0, 160.0],
                                                  [162.0, 170.0]],
            "font": {"name": "Helvetica", "size": 9.0, "color": "#000000"},
            "colors": ["#000000", RED, RED]}
    cell_ = {"bbox": [5.0, 0.0, 175.0, 12.0], "line_records": [{"bbox": [10.0, 2.0, 170.0, 11.0],
                                                             "runs": [run_]}]}
    pieces = ops._deal_cell(cell_, "Jumlah SKS 24 sks", [(2, 100.0)], 175.0)
    runs = [piece[1]["line_records"][0]["runs"][0] for piece in pieces]
    assert len(runs) == 2 and all("colors" not in r for r in runs)


def test_a_colour_change_inside_one_piece_reaches_the_op():
    line = _line([GREY, GREY, LINK_BLUE, LINK_BLUE])
    line["runs"][0]["text"] = "Website: www.contoh.ac.id"
    line["runs"][0]["words"] = [[30.0, 60.0], [62.0, 120.0]]
    line["runs"][0]["colors"] = [GREY, LINK_BLUE]
    (op,) = _ops([line])
    assert op["piece_color"] == [["Website:", GREY], ["www.contoh.ac.id", LINK_BLUE]]


def test_a_run_whose_tokens_are_not_its_words_is_kept_whole_without_colours():
    line = _line()
    line["runs"][0]["text"] = "Nama Contoh Satu"
    line["runs"][0]["colors"] = [RED, RED, RED, RED]
    (op,) = _ops([line])
    assert "piece_color" not in op
