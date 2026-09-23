"""A table cell's lines are the source's own -- the gelombang2 pass.

Seven transcripts and certificates under `example_input/gelombang2/`
showed the same defect in three converters: a cell the source set over
two lines ("Kode" over "Code", a four-line summary block, a legend) came
out as ONE line whenever the joined text fit the column, because the
CSV joins a cell's lines with a space and every emitter wrapped that
string for itself. These tests pin the rule that replaced it -- the
source's breaks are kept wherever each line fits its column in the
substitute face -- and the smaller fixes found on the same sweep.
"""

from dockit.codegen import emit, ops
from dockit.convert import docx_layout as dl
from dockit.convert import html as html_convert


def _font(size=8.0, italic=False):
    return {"name": "Helvetica", "family": "Helvetica", "size": size,
            "bold": False, "italic": italic, "color": "#000000"}


def _record(bbox, lines, *, size=8.0):
    """A `table_cells` record with one line record per `(text, x0, x1,
    top, bottom)` entry, each holding one run of one word per token."""
    records = []
    for text, x0, x1, top, bottom in lines:
        tokens = text.split()
        width = (x1 - x0) / max(len(tokens), 1)
        words = [[round(x0 + i * width, 2), round(x0 + (i + 1) * width - 2, 2)]
                 for i in range(len(tokens))]
        records.append({"bbox": [x0, top, x1, bottom],
                        "runs": [{"text": text, "words": words,
                                  "font": _font(size)}],
                        "baseline": bottom - 0.2 * size})
    return {"bbox": list(bbox), "font": _font(size),
            "lines": [[x0, top, x1, bottom] for _t, x0, x1, top, bottom in lines],
            "line_records": records}


# --- codegen ---------------------------------------------------------------

def test_a_cell_s_source_lines_are_read_back_with_their_gaps():
    """example3's summary cell: four "label : value" lines whose colons
    share an x. The lines come back one string each, the wide gap
    before the colon as that many spaces of the substitute face."""
    record = {"line_records": [
        {"bbox": [300.0, 430.0, 420.0, 437.0],
         "runs": [{"text": "Indeks Prestasi : 2.84",
                   "words": [[300.0, 322.0], [324.0, 350.0], [400.0, 402.0],
                             [404.0, 420.0]], "font": _font(7.0)}]},
        {"bbox": [300.0, 440.0, 420.0, 447.0],
         "runs": [{"text": "Predikat :",
                   "words": [[300.0, 330.0], [400.0, 402.0]],
                   "font": _font(7.0)}]}]}
    lines = ops._cell_source_lines(record, "Indeks Prestasi : 2.84 Predikat :",
                                   "helvetica", "", 7.0)
    assert len(lines) == 2
    assert lines[0].startswith("Indeks Prestasi ") and lines[0].endswith(": 2.84")
    assert lines[1].startswith("Predikat ") and lines[1].endswith(":")
    # Both colons stand at about the same column: the gap is written in
    # spaces of the face, the labels in its letters, so a few apart.
    assert abs(lines[0].index(":") - lines[1].index(":")) <= 4
    assert lines[0].index(":") > 20


def test_source_lines_are_refused_when_they_are_not_the_csv_s_words():
    record = {"line_records": [
        {"bbox": [0, 0, 10, 8], "runs": [{"text": "Kode", "words": [[0, 10]],
                                          "font": _font()}]},
        {"bbox": [0, 10, 10, 18], "runs": [{"text": "Code", "words": [[0, 10]],
                                            "font": _font()}]}]}
    assert ops._cell_source_lines(record, "Kode Kuliah", "helvetica", "", 8.0) is None
    assert ops._cell_source_lines({}, "Kode", "helvetica", "", 8.0) is None


def test_a_two_line_header_that_fits_one_line_keeps_its_two_lines():
    """example2's "Kode" over "Code": the joined text fits the 62pt
    column, so `fit.wrap` wanted one line and the header printed as one.
    The row is subdivided for the source's two lines instead."""
    header = _record([79.37, 338.74, 141.73, 363.12],
                     [("Kode", 98.29, 122.81, 339.65, 350.15),
                      ("Code", 99.2, 121.91, 352.34, 361.84)], size=10.5)
    row = ["Kode Code"]
    parts = ops._row_parts(row, [62.36], 24.38, [[1, 1]],
                           [["helvetica", "", 10.5]], [header])
    assert parts == 2


def test_a_position_covered_by_the_row_s_own_colspan_does_not_freeze_the_row():
    """example3's summary block is one cell over five columns; the four
    covered positions are `[0, 0]` spans, and `_row_parts` used to read
    any `[0, 0]` as a rowspan from above and leave the row alone."""
    cell = _record([296.16, 424.69, 564.09, 494.14],
                   [("Indeks Prestasi", 300.47, 350.0, 427.0, 434.0),
                    ("Predikat", 300.47, 330.0, 437.0, 444.0),
                    ("Tanggal Yudisium", 300.47, 360.0, 447.0, 454.0)],
                   size=7.0)
    row = ["Indeks Prestasi Predikat Tanggal Yudisium", "", "", "", ""]
    spans = [[5, 1], [0, 0], [0, 0], [0, 0], [0, 0]]
    faces = [["helvetica", "", 7.0]] * 5
    parts = ops._row_parts(row, [58.17, 136.06, 19.85, 25.51, 28.34], 69.45,
                           spans, faces, [cell, None, None, None, None])
    assert parts == 3


def test_sub_row_bands_follow_the_source_s_lines_and_never_undercut_the_em():
    """Bands are centred on the lines, the last running to the row's
    bottom, so a four-line block at the top of a tall cell stays at the
    top; a band the type would not fit is deepened from the one above."""
    cell = _record([0.0, 100.0, 100.0, 160.0],
                   [("a", 2.0, 10.0, 102.0, 110.0),
                    ("b", 2.0, 10.0, 112.0, 120.0)], size=8.0)
    offsets = ops._line_bands([cell], 2, 100.0, 60.0, [["helvetica", "", 8.0]])
    assert offsets[0] == 0.0 and offsets[-1] == 60.0
    assert 10.0 <= offsets[1] <= 12.0            # the seam between the lines
    tight = _record([0.0, 100.0, 100.0, 120.97],
                    [("a", 2.0, 10.0, 104.0, 112.0),
                     ("b", 2.0, 10.0, 114.49, 122.49)], size=8.0)
    offsets = ops._line_bands([tight], 2, 100.0, 20.97, [["helvetica", "", 8.0]])
    assert offsets is None or offsets[2] - offsets[1] >= 8.0 - 1e-6


def test_a_lattice_keeps_its_grid_when_the_pack_skipped_an_empty_ruled_row():
    """example3's right-hand table: an empty ruled row between "JUMLAH"
    and the summary block has no cell in the pack, so its two y-edges
    outnumber the rows. That used to fail the lattice check and send
    the table down the ragged path, whose first column became the
    full-width summary cell's 268pt."""
    cells = [[{"bbox": [0.0, 0.0, 50.0, 10.0]}, {"bbox": [50.0, 0.0, 100.0, 10.0]}],
             [{"bbox": [0.0, 10.0, 50.0, 20.0]}, {"bbox": [50.0, 10.0, 100.0, 20.0]}],
             # the row 20..30 is ruled but unrecorded
             [{"bbox": [0.0, 30.0, 100.0, 60.0]}, None]]
    edges = ops._lattice_edges(cells, 2)
    assert edges is not None
    assert edges[0] == [0.0, 50.0, 100.0]
    assert edges[1] == [0.0, 10.0, 20.0, 30.0, 60.0]


def test_a_run_stands_on_the_source_baseline_in_both_libraries():
    """TCPDF is told the y IS the baseline (`$calign='L'`); FPDF, whose
    `Cell` puts the baseline at `y + .5h + .3size`, has y solved for it.
    A run without a baseline keeps the box-top placement."""
    op = {"op": "run", "x": 215.37, "y": 214.78, "w": 164.54, "h": 10.5,
          "text": "KETERANGAN", "family": "helvetica", "style": "",
          "size": 10.5, "color": None, "align": "L", "baseline": 223.1}
    tcpdf = emit.run_lines(op)
    assert tcpdf[0] == "$pdf->SetXY(215.37, 223.1);"
    assert tcpdf[1].endswith("'L', false, '', 0, true, 'L', 'M');")
    fpdf = emit.run_lines(op, transliterate=True, library="fpdf")
    assert fpdf[0] == f"$pdf->SetXY(215.37, {round(223.1 - 5.25 - 3.15, 2)});"
    assert fpdf[1].endswith("'L');")
    plain = emit.run_lines({**op, "baseline": None})
    assert plain[0] == "$pdf->SetXY(215.37, 214.78);"
    assert plain[1].endswith("'L');")


# --- docx-layout -----------------------------------------------------------

def test_source_breaks_are_kept_when_every_line_fits_the_cell():
    header = _record([79.37, 338.74, 141.73, 363.12],
                     [("Kode", 98.29, 122.81, 339.65, 350.15),
                      ("Code", 99.2, 121.91, 352.34, 361.84)], size=10.5)
    pieces = dl.cell_pieces_from_lines("Kode Code", header["bbox"],
                                       header["line_records"])
    assert pieces is not None and len(pieces) == 2
    assert dl.cell_breaks_fit(pieces, header)


def test_source_breaks_are_dropped_when_a_line_would_wrap_again():
    """A line wider than the cell in the substitute face is one Word
    would wrap again; a hard break there turns two lines into three, so
    such a cell keeps the one-space join and lets Word wrap."""
    narrow = _record([0.0, 0.0, 30.0, 20.0],
                     [("KEPERAWATAN PALIATIF", 1.0, 29.0, 1.0, 9.0),
                      ("LANJUT", 1.0, 20.0, 11.0, 19.0)], size=8.0)
    pieces = dl.cell_pieces_from_lines("KEPERAWATAN PALIATIF LANJUT",
                                       narrow["bbox"], narrow["line_records"])
    assert pieces is not None and len(pieces) == 2
    assert not dl.cell_breaks_fit(pieces, narrow)


def test_a_continuation_line_keeps_the_indent_the_source_gave_it():
    """example3's "Judul Tugas Akhir : RESPON ..." wraps under the value
    column; the continuation is indented by spaces from the cell's own
    left-most line, and the cell is set left because most of its lines
    share that edge."""
    cell = _record([296.16, 424.69, 564.09, 494.14],
                   [("Indeks Prestasi", 300.47, 350.0, 427.0, 434.0),
                    ("Predikat", 300.47, 330.0, 437.0, 444.0),
                    ("Tanggal Yudisium", 300.47, 360.0, 447.0, 454.0),
                    ("TERHADAP PEMBERIAN", 411.02, 500.0, 457.0, 464.0)],
                   size=7.0)
    pieces = dl.cell_pieces_from_lines(
        "Indeks Prestasi Predikat Tanggal Yudisium TERHADAP PEMBERIAN",
        cell["bbox"], cell["line_records"])
    indents = dl.cell_line_indents(pieces, cell)
    assert indents[:3] == ["", "", ""]
    assert len(indents[3]) > 20
    assert dl.cell_lines_share_left(cell)


def test_a_centred_two_line_header_gets_no_indent():
    header = _record([79.37, 338.74, 141.73, 363.12],
                     [("Kode", 98.29, 122.81, 339.65, 350.15),
                      ("Code", 99.2, 121.91, 352.34, 361.84)], size=10.5)
    pieces = dl.cell_pieces_from_lines("Kode Code", header["bbox"],
                                       header["line_records"])
    assert dl.cell_line_indents(pieces, header) == ["", ""]


def test_a_one_line_cell_wider_than_its_column_is_shrunk_not_wrapped():
    """example3's bold "147.00" fills its 19.85pt column to the last
    hundredth and wrapped to "147.0" / "0" in Word."""
    cell = {"bbox": [490.39, 404.85, 510.24, 414.77],
            "font": {**_font(6.5), "bold": True, "name": "Helvetica-Bold"},
            "lines": [[490.38, 407.04, 510.25, 413.54]],
            "line_records": [{"bbox": [490.38, 407.04, 510.25, 413.54],
                              "runs": [{"text": "147.00",
                                        "words": [[490.38, 510.25]],
                                        "font": {**_font(6.5), "bold": True}}]}]}
    pieces = dl.cell_pieces_from_lines("147.00", cell["bbox"],
                                       cell["line_records"])
    shrink = dl.cell_shrink(pieces, "147.00", cell, cell["font"])
    assert dl.CELL_MIN_SCALE <= shrink < 1.0
    wide = {**cell, "bbox": [480.0, 404.85, 530.0, 414.77]}
    assert dl.cell_shrink(pieces, "147.00", wide, cell["font"]) == 1.0


def test_a_hair_of_overflow_is_not_shrunk():
    """A half-percent shrink rounds to the same half-point size and only
    disturbs the width fitting beside it -- on `tes` it broke "Angka"."""
    cell = {"bbox": [0.0, 0.0, 30.0, 10.0], "font": _font(9.0),
            "lines": [[0.0, 1.0, 30.0, 9.0]],
            "line_records": [{"bbox": [0.0, 1.0, 30.0, 9.0],
                              "runs": [{"text": "Angka", "words": [[0.0, 30.0]],
                                        "font": _font(9.0)}]}]}
    measured = dl._substitute_width("Angka", _font(9.0))
    just_over = {**cell, "bbox": [0.0, 0.0, measured / 1.005 + dl.FIT_MARGIN_PT, 10.0]}
    assert dl.cell_shrink(None, "Angka", just_over, _font(9.0)) == 1.0


def test_a_short_run_s_wide_gap_is_measured_against_its_face_s_space():
    """example6's "Jumlah Mutu   418": two gaps, one of them the 90pt the
    source left before the value. No median to speak of, so the face's
    own space is the unit."""
    run = {"text": "Jumlah Mutu 418",
           "words": [[20.09, 42.39], [44.5, 60.0], [150.0, 165.0]],
           "font": _font(6.5)}
    out = dl.expand_wide_gaps(run)
    assert out.startswith("Jumlah Mutu ") and out.endswith("418")
    assert out.count(" ") > 20


def test_a_lone_word_far_from_its_line_is_cut_into_its_own_block():
    """example6's signature row: 'NIP.' at x 133 and 'NIP. 0001183' at
    x 440 on one baseline under the signatory's name, in one block of
    two lines. The name keeps the block; the two texts become parts."""
    name = {"block": "b8", "bbox": [393.0, 777.19, 551.01, 785.63],
            "runs": [{"text": "Dr. Kirsten Johnston",
                      "words": [[393.0, 410.0], [412.0, 450.0], [452.0, 551.01]],
                      "font": _font(8.44)}]}
    nip = {"block": "b8", "bbox": [133.07, 786.93, 496.96, 795.37],
           "runs": [{"text": "NIP. NIP. 0001183",
                     "words": [[133.07, 150.0], [440.0, 456.0], [458.0, 496.96]],
                     "font": _font(8.44)}]}
    block = {"id": "b8", "role": "heading", "bbox": [133.07, 777.19, 551.01, 795.37],
             "text": "Dr. Kirsten Johnston\nNIP. NIP. 0001183", "font": _font(8.44)}
    blocks, lines = dl.split_wide_gap_blocks([block], [name, nip])
    assert [b["id"] for b in blocks] == ["b8", "b8__part1", "b8__part2"]
    assert blocks[0]["bbox"] == [393.0, 777.19, 551.01, 785.63]
    assert [l["runs"][0]["text"] for l in lines] == \
        ["Dr. Kirsten Johnston", "NIP.", "NIP. 0001183"]


def test_a_phrase_with_a_merely_wide_gap_is_not_cut():
    """`tes9`'s 'Born on   June 03, 1999': 7 em, under the lone-word
    bar, and fewer than three words on the left of the ordinary one."""
    born = {"block": "b1", "bbox": [10.0, 10.0, 120.0, 19.0],
            "runs": [{"text": "Born on June 03, 1999",
                      "words": [[10.0, 25.0], [27.0, 35.0], [92.0, 105.0],
                                [107.0, 114.0], [116.0, 120.0]],
                      "font": _font(8.0)}]}
    block = {"id": "b1", "role": "body", "bbox": born["bbox"],
             "text": born["runs"][0]["text"], "font": _font(8.0)}
    blocks, lines = dl.split_wide_gap_blocks([block], [born])
    assert blocks == [block] and lines == [born]


def test_a_uniformly_pitched_body_row_holding_two_lines_is_two_lines_tall():
    """example6's legend: four 9.5pt rows, the last holding "AM : Angka
    Mutu" over "M : Mutu". Held EXACTLY at the pitch, the second line
    was clipped away."""
    def cell(top, bottom, line_tops, x0=0.0, x1=100.0):
        return {"bbox": [x0, top, x1, bottom],
                "lines": [[x0 + 2.0, t, x1 - 10.0, t + 7.0] for t in line_tops]}
    cells = [[cell(0.0, 10.0, [1.5]), cell(0.0, 10.0, [1.5], 100.0, 200.0)],
             [cell(10.0, 19.5, [11.5]), cell(10.0, 19.5, [11.5], 100.0, 200.0)],
             [cell(19.5, 29.0, [21.0]), cell(19.5, 29.0, [21.0], 100.0, 200.0)],
             [cell(29.0, 38.5, [30.5]), cell(29.0, 38.5, [30.5], 100.0, 200.0)],
             [cell(38.5, 60.0, [40.0]), cell(38.5, 60.0, [40.0, 49.5], 100.0, 200.0)]]
    heights = dl.uniform_unruled_row_heights(cells)
    assert heights is not None
    assert heights[:3] == [9.5, 9.5, 9.5]
    assert heights[3] == 19.0


# --- html ------------------------------------------------------------------

def test_the_html_page_rules_make_a_print_page_for_page():
    """Chrome prints on Letter with margins by default, which spilt every
    A4 page onto a second sheet. `@page` sets the sheet to the page,
    and a page of another size gets a named page of its own."""
    css = html_convert._page_css([{"n": 1, "width": 595.28, "height": 841.89},
                                  {"n": 2, "width": 595.28, "height": 841.89},
                                  {"n": 3, "width": 841.89, "height": 595.28}])
    assert "@page { size: 595.28pt 841.89pt; margin: 0; }" in css
    assert "@page size1 { size: 841.89pt 595.28pt; margin: 0; }" in css
    assert "#page-3 { page: size1; }" in css
    assert "#page-2 {" not in css
    assert html_convert._page_css([]) == ""
