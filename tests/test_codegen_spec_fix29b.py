"""Task 29b-D hardening: deferred review findings on the unruled-table reader
(review-3, review-23b), build() (review-4, review-23, review-25, the Task 23
post-upgrade concern) and the style/legend helpers (review-24). Synthetic
fixtures only: runs from `tests.spec_helpers.run`, PDFs from the
`tests/spec_fixtures.py` builders."""

from dockit.codegen.spec import kosakata, tabel_runs, units
from tests.spec_helpers import run

VOCAB = kosakata.load("transkrip")
PT = units.PT_PER_MM

# ---------- review-3: tabel_runs on synthetic runs ----------

COLS = [30, 60, 120, 300, 340]            # x (pt) of No | Kode | Mata Kuliah | SKS | Nilai
HEAD = ["No", "Kode", "Mata Kuliah", "SKS", "Nilai"]


def _course(n, y, *, dx=0.0, name=None, size=9.0):
    values = [str(n + 1), f"MK{101 + n}", name or f"Mata Kuliah {n + 1:02d}", "3", "AB"[n % 2]]
    return [run(x + dx, y, v, size=size) for x, v in zip(COLS, values)]


def _header(top, *, dx=0.0):
    return [run(x + dx, top, h, style="B") for x, h in zip(COLS, HEAD)]


def _table(n=6, top=100.0, pitch=13.0, *, first=0, dx=0.0):
    runs = _header(top, dx=dx)
    for i in range(n):
        runs += _course(first + i, top + 15 + i * pitch, dx=dx)
    return runs


def _cells(table):
    return [c.cells for b in table.blocks for c in b.courses]


def test_r3_1_face_with_no_size_holding_a_quarter_falls_back():
    """OCR sizes spread over 5 values (20 % each): no ValueError, a face comes back."""
    chunks = [tabel_runs.Chunk(0, 1, 0, 1, 1, s, "x", [run(0, 0, "abcd", size=s)])
              for s in (8.6, 8.8, 9.0, 9.2, 9.4)]
    family, style, size = tabel_runs._face(chunks, ("helvetica", "", 9.0), smallest=True)
    assert family == "helvetica" and style == "" and size in (8.6, 8.8, 9.0, 9.2, 9.4)


def test_r3_1_ocr_size_variance_still_reads_a_table():
    runs = _header(100.0)
    for i in range(8):
        runs += _course(i, 115 + 13 * i, size=(8.6, 8.8, 9.0, 9.2, 9.4)[i % 5])
    table = tabel_runs.detect({1: runs}, kosakata=VOCAB, page_height_mm=297.0, warnings=[])
    assert table is not None and len(table.sample) == 8


def test_r3_2_a_note_beside_the_table_is_not_read_into_an_outer_column():
    notes = [run(520, 115, "Catatan"), run(2, 141, "X")]
    table = tabel_runs.page_table(_table() + notes, 1, VOCAB)
    cells = _cells(table)
    assert cells[0][4] == ["A"]                      # not "A Catatan"
    assert cells[2][0] == ["3"]                      # not "X 3"
    assert not {id(r) for r in notes} & table.consumed     # the notes stay page content


def test_r3_3_a_vertically_centred_wrapped_name_joins_its_own_course():
    """Name line 1 above the other cells' baseline, line 2 below it (valign M)."""
    runs = _header(100.0)
    y = 115.0
    for i in range(6):
        if i == 2:
            row = _course(i, y)
            runs += [r for r in row if r["x"] != COLS[2]]
            runs += [run(COLS[2], y - 6, "Mata Kuliah Panjang"), run(COLS[2], y + 6, "Sekali")]
            y += 12
        else:
            runs += _course(i, y)
        y += 20
    table = tabel_runs.page_table(runs, 1, VOCAB)
    names = [" ".join(c[2]) for c in _cells(table)]
    assert names[1] == "Mata Kuliah 02"
    assert names[2] == "Mata Kuliah Panjang Sekali"
    assert names[3] == "Mata Kuliah 04"


def test_r3_4_a_sub_heading_inside_the_table_does_not_end_it():
    runs = _header(100.0)
    y = 115.0
    for i in range(10):
        if i == 5:
            runs.append(run(30, y, "Semester II", w=55, style="B"))
            y += 13
        runs += _course(i, y)
        y += 13
    warnings: list[str] = []
    table = tabel_runs.detect({1: runs}, kosakata=VOCAB, page_height_mm=297.0, warnings=warnings)
    assert len(table.sample) == 10
    assert any("Semester II" in w and "dilewati" in w for w in warnings)


def test_r3_4_a_new_table_header_still_ends_the_table():
    runs = _table(6) + _table(6, top=100 + 15 + 6 * 13, first=20)
    table = tabel_runs.page_table(runs, 1, VOCAB)
    assert len(_cells(table)) == 6


def test_r3_5_a_rejected_first_table_does_not_hide_a_later_one():
    """The first header reads but its table fails the score (no code or numeric
    column): the detector goes on to the real course table on page 2."""
    small = [run(x, 100, h, style="B") for x, h in zip((30, 120, 300), ("No", "Mata Kuliah", "Nilai"))]
    for i in range(4):
        small += [run(x, 115 + 13 * i, v) for x, v in zip((30, 120, 300), ("abcd"[i], f"Mata Kuliah {i:02d}", "Lulus"))]
    warnings: list[str] = []
    table = tabel_runs.detect({1: small, 2: _table(6)}, kosakata=VOCAB, page_height_mm=297.0,
                              warnings=warnings)
    assert table is not None and [m.page for m in table.members] == [2]


def test_r3_5_the_higher_scoring_table_wins_over_an_earlier_one():
    """An earlier small table with an unnamed column scores lower than the course
    table on the next page: the higher score wins (spec §3.3)."""
    cols = (30, 60, 120, 300)
    small = [run(x, 100, h, style="B") for x, h in zip(cols, ("No", "Kode", "Mata Kuliah", "Ruang"))]
    for i in range(4):
        small += [run(x, 115 + 13 * i, v) for x, v in zip(cols, (str(i + 1), f"MK{201 + i}", f"Mata Kuliah {i:02d}", "R1"))]
    table = tabel_runs.detect({1: small, 2: _table(6)}, kosakata=VOCAB, page_height_mm=297.0,
                              warnings=[])
    assert [m.page for m in table.members] == [2]


def test_r3_6_a_column_holds_its_heading_when_the_next_column_is_left_aligned():
    """A centred value column under a heading wider than its values, the next
    column left-aligned: its left edge (1mm before its text) would cut the
    heading; the heading wins, up to the next column's text (review-3 #6)."""
    cols = [30, 60, 120, 290, 350]
    head = ["No", "Kode", "Mata Kuliah", "Jumlah SKS", "Nilai"]
    runs = [run(x, 100, h, style="B", w=52 if h == "Jumlah SKS" else None) for x, h in zip(cols, head)]
    for i in range(6):
        values = [str(i + 1), f"MK{101 + i}", f"Mata Kuliah {i:02d}", "3", "A"]
        xs = cols[:3] + [312.5, 342]          # "3" centred under 290..342, "A" left at 342
        runs += [run(x, 115 + 13 * i, v) for x, v in zip(xs, values)]
    table = tabel_runs.detect({1: runs}, kosakata=VOCAB, page_height_mm=297.0, warnings=[])
    blok = table.element["blok"][0]
    starts = [blok["x"] + sum(blok["kolom"][:i]) for i in range(len(blok["kolom"]) + 1)]
    assert table.element["align"][3:] == ["C", "L"]
    assert starts[3] <= 290 / PT + 0.05 and starts[4] >= 342 / PT - 0.05


def test_r3_7_same_width_values_right_aligned_under_their_heading_are_R():
    cols = [30, 60, 120, 300, 340]
    runs = [run(x, 100, h, style="B") for x, h in zip(cols, HEAD)]
    for i in range(6):
        values = [str(i + 1), f"MK{101 + i}", f"Mata Kuliah {i:02d}", "3", "A"]
        xs = cols[:3] + [310, 340]            # "3" (310..315) ends where "SKS" (300..315) ends
        runs += [run(x, 115 + 13 * i, v) for x, v in zip(xs, values)]
    table = tabel_runs.detect({1: runs}, kosakata=VOCAB, page_height_mm=297.0, warnings=[])
    assert table.element["align"][3] == "R"


def test_r3_8_a_shifted_continuation_page_is_read_in_its_own_place():
    page1 = _table(40, top=60.0, pitch=18.0)
    page2 = _table(4, top=60.0, first=40, dx=22.0)          # duplex margin: 7.8mm to the right
    table = tabel_runs.detect({1: page1, 2: page2}, kosakata=VOCAB, page_height_mm=297.0,
                              warnings=[])
    assert [m.page for m in table.members] == [1, 2]
    assert table.sample[40] == {"no": "41", "kode": "MK141", "mata_kuliah": "Mata Kuliah 41",
                                "sks": "3", "nilai": "A"}
    assert len(table.sample) == 44


def test_r3_11_a_table_under_min_baris_is_none():
    assert tabel_runs.detect({1: _table(2)}, kosakata=VOCAB, page_height_mm=297.0,
                             warnings=[]) is None


def test_r3_11_x_jitter_keeps_every_cell():
    runs = _header(100.0)
    for i in range(8):
        runs += _course(i, 115 + 13 * i, dx=(-1.7, 0.0, 1.7)[i % 3])    # +-0.6mm
    table = tabel_runs.detect({1: runs}, kosakata=VOCAB, page_height_mm=297.0, warnings=[])
    assert [row["kode"] for row in table.sample] == [f"MK{101 + i}" for i in range(8)]
    assert all(row["nilai"] in ("A", "B") for row in table.sample)


def test_r3_11_is_copy_structurally():
    head = _table(8)
    copy = [dict(r, text={"Kode": "Code", "Mata Kuliah": "Course"}.get(r["text"], r["text"]))
            for r in _table(8)]
    other = _table(3, top=200.0)
    assert tabel_runs.is_copy(copy, head, 1, VOCAB) is True
    assert tabel_runs.is_copy(other, head, 1, VOCAB) is False


def test_r3_13_14_dead_field_and_parameter_are_gone():
    assert "chunks" not in tabel_runs.Column.__dataclass_fields__
    import inspect
    assert "page" not in inspect.signature(tabel_runs.is_copy).parameters


def test_r23b_a_centred_column_never_mirrors_against_a_mirrored_edge():
    """L | C(same width) | R: both inner edges would mirror against each other;
    the guard keeps both at the plain gap midpoint."""
    def chunk(x0, x1, top, text):
        return tabel_runs.Chunk(x0 * PT, x1 * PT, top * PT, (top + 3) * PT, (top + 3) * PT, 9.0, text, [])
    head = [tabel_runs.Column(12 * PT, 20 * PT, ["Nama"]), tabel_runs.Column(56 * PT, 64 * PT, ["SKS"]),
            tabel_runs.Column(72 * PT, 80 * PT, ["Nilai"])]
    rows = [tabel_runs.Row((t + 3) * PT, [chunk(12, 40, t, "Mata Kuliah"), chunk(59, 61, t, "3"),
                                          chunk(74, 80, t, "4.00")]) for t in (50, 55, 60)]
    regions = [(12 * PT, 40 * PT), (59 * PT, 61 * PT), (74 * PT, 80 * PT)]
    block = tabel_runs.Block(header=head, regions=regions, courses=[], rows=rows, header_rows=[])
    edges = [e / PT for e in tabel_runs._edges(block, ["L", "C", "R"])]
    assert abs(edges[1] - (40 + 59) / 2) < 0.01
    assert abs(edges[2] - (61 + 74) / 2) < 0.01
