"""Task 29b-D hardening: deferred review findings on the unruled-table reader
(review-3, review-23b), build() (review-4, review-23, review-25, the Task 23
post-upgrade concern) and the style/legend helpers (review-24). Synthetic
fixtures only: runs from `tests.spec_helpers.run`, PDFs from the
`tests/spec_fixtures.py` builders."""

import json

from pypdf import PdfReader
from pypdf.generic import ContentStream

from dockit.codegen import spec
from dockit.codegen.spec import kosakata, mk2, tabel_runs, units
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures as F
from tests.spec_helpers import render, run, validate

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


# ---------- build(): shared helpers ----------

NARROW = [8, 14, 40, 8, 10, 10]         # a 90mm ruled course table


def _build(tmp_path, maker, jenis="transkrip", **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis=jenis)


def _render(tmp_path, result, sample=None):
    recipe, data = tmp_path / "resep.json", tmp_path / "data.json"
    recipe.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    data.write_text(json.dumps(sample or result.sample, ensure_ascii=False), encoding="utf-8")
    checked = validate(recipe)
    assert checked.stdout == "VALID\n", checked.stdout
    assert render(recipe, data, tmp_path / "out.pdf") == 0
    return PdfReader(str(tmp_path / "out.pdf"))


def _segments(page):
    """The page's stroked line segments as (x1, y1, x2, y2) in mm, top origin."""
    height = float(page.mediabox.height)
    out, at = [], None
    for operands, op in ContentStream(page.get_contents(), page.pdf).operations:
        if op == b"m":
            at = [float(v) for v in operands]
        elif op == b"l" and at is not None:
            x2, y2 = (float(v) for v in operands)
            out.append(tuple(round(v, 1) for v in (at[0] / PT, (height - at[1]) / PT,
                                                    x2 / PT, (height - y2) / PT)))
            at = [x2, y2]
    return out


def _penutup_abs(result):
    return result.recipe["penutup"]["elemen"]


# ---------- review-4 #1 / #3: content beside the table ----------

def _beside_pdf(path, *, band_note=False):
    """A narrow ruled table; three note lines beside it (x 130) in its rows' band;
    a signature under the table at the same x. With `band_note`, one more line in
    the band that overlaps the table's x range (it is still dropped)."""
    pdf = F._pdf("P")
    pdf.add_page()
    y = F._title_and_biodata(pdf, 12, 15)
    bottom = F._mk2_table(pdf, 12, y + 6, 0, 10, widths=NARROW)
    for i, line in enumerate(("Catatan samping satu", "Catatan samping dua", "Catatan samping tiga")):
        F._text(pdf, 130, bottom - 30 + 5 * i, 4, line, "", 9)
    if band_note:
        F._text(pdf, 100, bottom - 12, 4, "Stempel", "", 9)     # over the table's right edge (102)
    F._ttd(pdf, 130, bottom + 4)
    return F._finish(pdf, path)


def test_r4_1_beside_content_opens_the_penutup_and_pushes_what_it_would_cover(tmp_path):
    result = _build(tmp_path, _beside_pdf)
    elements = _penutup_abs(result)
    notes = [e for e in elements if e["tipe"] == "teks" and e["isi"].startswith("Catatan samping")]
    ttd = next(e for e in elements if e["tipe"] == "ttd")
    assert [e["isi"] for e in notes] == ["Catatan samping satu", "Catatan samping dua",
                                         "Catatan samping tiga"]
    assert all(e["x"] == 130.0 for e in notes) and ttd["x"] == 130.0
    assert notes[0]["y"] == 0.0
    assert ttd["y"] >= max(e["y"] + e["h"] for e in notes)          # nothing overlaps
    assert elements.index(ttd) > max(elements.index(e) for e in notes)
    assert ("page 1: teks 'Catatan samping satu' beside the table (di_samping_tabel); moved to "
            "the top of penutup") in result.warnings
    assert any("di_samping_tabel" in w and "moved down" in w for w in result.warnings)
    _render(tmp_path, result)


def test_r4_3_band_content_over_the_table_is_still_dropped(tmp_path):
    result = _build(tmp_path, _beside_pdf, band_note=True)
    texts = [e.get("isi") for e in spec._recipe_elements(result.recipe)]
    assert "Stempel" not in texts
    assert "page 1: teks 'Stempel' inside the table band; dropped" in result.warnings


# ---------- review-4 #2 / review-25 #8: a bare NIP in the bottom band ----------

def _bare_nip_pdf(path):
    """A signature whose NIP line has no "NIP." prefix, low enough that the name
    and NIP sit in the page's bottom 15 % band; a lone total there too."""
    pdf = F._pdf("P")
    pdf.add_page()
    y = F._title_and_biodata(pdf, 12, 15)
    F._mk2_table(pdf, 12, y + 6, 0, 12)
    F._text(pdf, 120, 208, 4, "Kota Contoh, 1 Januari 2026", size=10)
    F._text(pdf, 120, 219.3, 4.1, "Ketua Program Studi", size=10)
    F._text(pdf, 120, 249.2, 4.1, "Dr. Contoh Pejabat", "B", 10)
    F._text(pdf, 120, 255, 4.1, "197001011990031001", size=10)
    F._text(pdf, 12, 262, 4.1, "144", size=10)
    F._text(pdf, 12, 268, 4.1, "( 0612345678 )", size=10)
    return F._finish(pdf, path)


def test_r4_2_a_bare_nip_in_the_bottom_band_is_kept(tmp_path):
    result = _build(tmp_path, _bare_nip_pdf)
    dumped = json.dumps(result.recipe, ensure_ascii=False)
    assert "197001011990031001" in dumped and '"144"' in dumped and "( 0612345678 )" in dumped
    assert not any("197001011990031001" in w or "'144'" in w or "0612345678" in w
                   for w in result.warnings)
    reader = _render(tmp_path, result)
    assert "197001011990031001" in reader.pages[0].extract_text()


# ---------- review-4 #4: a ttd that starts beside the table ----------

def _ttd_beside_pdf(path):
    """The table at x 45; a short date line left of it inside its rows' band,
    the rest of the signature under the table at the date's x (the block's
    width reaches over the table's x range)."""
    pdf = F._pdf("P")
    pdf.add_page()
    y = F._title_and_biodata(pdf, 12, 15)
    bottom = F._mk2_table(pdf, 45, y + 30, 0, 10, widths=NARROW)
    F._text(pdf, 12, bottom - 8, 4, "Kota, 1 Mei", size=10)
    F._text(pdf, 12, bottom + 3.3, 4.1, "Ketua Program Studi", size=10)
    F._text(pdf, 12, bottom + 33.2, 4.1, "Dr. Contoh Pejabat", "B", 10)
    F._text(pdf, 12, bottom + 37.3, 4.1, "NIK. 0000000000", size=10)
    return F._finish(pdf, path)


def test_r4_4_a_signature_reaching_under_the_table_is_never_dropped_as_band(tmp_path):
    result = _build(tmp_path, _ttd_beside_pdf)
    ttds = [e for e in spec._recipe_elements(result.recipe) if e["tipe"] == "ttd"]
    assert len(ttds) == 1 and ttds[0]["nama"] == "Dr. Contoh Pejabat"
    assert ttds[0] in result.recipe["penutup"]["elemen"]
    assert not any("ttd" in w and "dropped" in w for w in result.warnings)
    _render(tmp_path, result)


# ---------- review-4 #5: _blank counts characters, not separators ----------

def test_r4_5_whitespace_runs_do_not_make_a_page_non_blank():
    runs = [{"text": " "} for _ in range(25)] + [{"text": "."}]
    assert spec._blank(runs, [], 0, False) is True
    assert spec._blank([{"text": "x" * 20}], [], 0, False) is False


# ---------- review-23 #1: table verticals the recipe does not draw ----------

def _code_baselines(page, prefix):
    """The baselines (mm, top origin) of the shown strings starting with
    `prefix` (FPDF writes `BT x y Td (text) Tj ET`)."""
    height = float(page.mediabox.height)
    out, at = [], None
    for operands, op in ContentStream(page.get_contents(), page.pdf).operations:
        if op == b"Td":
            at = float(operands[1])
        elif op == b"Tj" and at is not None:
            raw = operands[0]
            text = raw.decode("latin-1") if isinstance(raw, bytes) else str(raw)
            if text.startswith(prefix):
                out.append(round((height - at) / PT, 1))
    return out


def _source_ruled_samping(tmp_path):
    return _build(tmp_path, F.make_mk2_lines_pdf, body_outer="samping")


def test_29be_ruled_run_table_columns_sit_on_the_source_rules(tmp_path):
    """Task 29b-E: an unruled-read table whose source rules its columns anyway --
    the recipe's edges are snapped onto those rules, so tabel_mk@2 draws them."""
    result = _source_ruled_samping(tmp_path)
    mk = result.recipe["tabel_mk"]
    blok = mk["blok"][0]
    edges = [round(blok["x"] + sum(blok["kolom"][:i]), 1) for i in range(len(blok["kolom"]) + 1)]
    assert edges == [12.0, 22.0, 42.0, 112.0, 124.0, 138.0, 152.0]
    assert mk.get("garis", {}).get("isi_vertikal", True) is True
    assert mk["garis"]["isi_luar"] == "samping"
    every = list(spec._recipe_elements(result.recipe))
    assert not any(e["tipe"] == "garis" and e["x1"] == e["x2"] for e in every)   # no static verticals
    assert not any("digambar statis" in w for w in result.warnings)


def test_29be_verticals_end_at_the_last_row_on_every_page(tmp_path):
    """Rendered through PHP with 4 and with 45 students: each page's verticals run
    from the header down to that page's last row (a row box under its text), never
    past it; the continuation page has its own."""
    result = _source_ruled_samping(tmp_path)
    mk = result.recipe["tabel_mk"]
    row = mk["h_baris"] + mk["h_pad"]
    rows = result.sample["content"]
    for n in (4, 45):
        sample = dict(result.sample, content=[dict(rows[i % len(rows)], kode=f"MK{500 + i}")
                                              for i in range(n)])
        (tmp_path / f"r{n}").mkdir()
        reader = _render(tmp_path / f"r{n}", result, sample)
        assert len(reader.pages) == (1 if n == 4 else 2)
        for number, page in enumerate(reader.pages, start=1):
            last = max(_code_baselines(page, "MK5"))
            verticals = [s for s in _segments(page) if abs(s[0] - s[2]) < 0.05]
            xs = {s[0] for s in verticals}
            assert {12.0, 22.0, 42.0, 112.0, 124.0, 138.0, 152.0} <= xs, (n, number, sorted(xs))
            low = max(max(s[1], s[3]) for s in verticals)
            assert last < low <= last + row + 0.5, (n, number, last, low)


def _partial_pdf(path):
    """The samping table with no inner body lines but one (x 112)."""
    pdf = F._pdf("P")
    pdf.add_page()
    y = F._title_and_biodata(pdf, 12, 15)
    top = y + 6
    bottom = F._mk2_table(pdf, 12, top, 0, 12, body_inner=False, body_outer="samping")
    pdf.line(112, top + 10, 112, bottom)
    return F._finish(pdf, path)


def test_29be_a_line_on_one_column_only_stays_static(tmp_path):
    """A source that rules one inner column and no other cannot be told by any
    garis_tabel value: that line stays a static garis where the source drew it."""
    result = _build(tmp_path, _partial_pdf)
    assert result.recipe["tabel_mk"].get("garis", {}).get("isi_vertikal") is False
    static = [e for e in result.recipe["halaman"]["pertama"] if e["tipe"] == "garis" and e["x1"] == e["x2"]
              and e["x1"] == 112.0]
    assert static and "page 1: garis tabel x 112.0mm tidak digambar tabel_mk (garis_tabel); digambar statis" \
        in result.warnings
    _render(tmp_path, result)


def test_r23_1_outer_verticals_beside_the_text_are_not_lifted_into_the_penutup(tmp_path):
    result = _build(tmp_path, F.make_mk2_lines_pdf, header_lines="tidak")
    penutup = (result.recipe.get("penutup") or {}).get("elemen", [])
    assert not any(e["tipe"] == "garis" and e["x1"] == e["x2"] for e in penutup)
    assert not any("garis" in w and "di_samping_tabel" in w for w in result.warnings)
    _render(tmp_path, result)


def test_r23_1_a_border_the_table_draws_still_splits_at_the_rows(tmp_path):
    """Ruled path: the footer rows' borders below the course rows are penutup."""
    result = _build(tmp_path, F.make_label_value_gap_pdf)
    penutup = result.recipe["penutup"]["elemen"]
    assert sum(1 for e in penutup if e["tipe"] == "garis" and e["x1"] == e["x2"]) == 2
    _render(tmp_path, result)


def test_r23_1_drawn_lines_follow_the_garis_tabel_upgrade_reads(tmp_path, monkeypatch):
    """drawn_lines on the build's own facts is what the recipe's tabel_mk draws."""
    seen = {}
    real = mk2.upgrade

    def spy(element, facts, **kw):
        seen["facts"] = facts
        return real(element, facts, **kw)
    monkeypatch.setattr(mk2, "upgrade", spy)
    result = _source_ruled_samping(tmp_path)
    garis = result.recipe["tabel_mk"].get("garis", {})
    expected = {**mk2.V1_GARIS, **{k: v for k, v in garis.items() if k in mk2.V1_GARIS}}
    assert mk2.drawn_lines(seen["facts"]) == expected
    assert expected["isi_luar"] == "samping" and expected["isi_vertikal"] is True


# ---------- Task 23 concern: post-upgrade y for the overlap check ----------

def test_t23_overlap_warnings_quote_the_recipe_y(tmp_path):
    """The partial-rule source keeps a static line through the table: an overlap
    warning, quoting the recipe's own y_pertama."""
    result = _build(tmp_path, _partial_pdf)
    mk = result.recipe["tabel_mk"]
    quoted = [w for w in result.warnings if "under tabel_mk.y_pertama" in w]
    assert quoted and all(f"under tabel_mk.y_pertama {mk['y_pertama']}mm" in w for w in quoted)


def test_t23_the_overlap_check_reads_the_upgraded_element(tmp_path, monkeypatch):
    real = mk2.upgrade

    def moved(element, facts, **kw):
        out = dict(real(element, facts, **kw))
        out["y_pertama"] = 20.0          # above the biodata: the overlap only the new y shows
        return out
    monkeypatch.setattr(mk2, "upgrade", moved)
    result = _build(tmp_path, F.make_mk2_lines_pdf)
    assert any("halaman.pertama: content reaches" in w and "under tabel_mk.y_pertama 20.0mm" in w
               for w in result.warnings)


# ---------- review-25 #2: teks_ganda page numbers ----------

def _styled_page_numbers_pdf(path):
    """make_page_numbers_pdf with the page number set in bold ("Halaman **n** dari 2")."""
    pdf = F._pdf("P")

    def number(n):
        # each cell starts 1mm (c_margin) before its text: the words follow on
        # one line, one space apart
        pdf.set_font("helvetica", "", 9)
        x = 85 + pdf.get_string_width("Halaman ")
        F._text(pdf, 85, 285, 4, "Halaman")
        F._text(pdf, x, 285, 4, str(n), "B")
        pdf.set_font("helvetica", "B", 9)
        x += pdf.get_string_width(f"{n} ")
        F._text(pdf, x, 285, 4, "dari 2")
    pdf.add_page()
    y = F._title_and_biodata(pdf, 12, 15)
    F._mk2_table(pdf, 12, y + 6, 0, 36)
    number(1)
    pdf.add_page()
    bottom = F._mk2_table(pdf, 12, 20, 36, 6)
    F._ttd(pdf, 120, bottom + 6)
    number(2)
    return F._finish(pdf, path)


def test_r25_2_a_styled_page_number_counts_pages_on_the_last_source_page(tmp_path):
    result = _build(tmp_path, _styled_page_numbers_pdf)
    lanjutan = result.recipe["halaman"]["lanjutan"]
    ganda = [e for e in lanjutan if e["tipe"] == "teks_ganda"]
    assert ganda, [e["tipe"] for e in lanjutan]
    assert "".join(p["isi"] for p in ganda[0]["potongan"]).endswith("dari {jumlah_halaman}")
    assert result.recipe["tabel_mk"]["komponen"] == "tabel_mk@2"      # {jumlah_halaman} forces @2
    content = result.sample["content"]
    sample = dict(result.sample, content=content + [dict(row, kode=f"MK{300 + i}")
                                                    for i, row in enumerate(content)])
    reader = _render(tmp_path, result, sample)
    total = len(reader.pages)
    assert total >= 3
    texts = [" ".join(page.extract_text().split()) for page in reader.pages]
    for i, page in enumerate(texts, start=1):
        assert f"Halaman {i} dari {total}" in page, (i, page[-80:])


def test_r25_4_the_documents_own_page_count_is_a_page_count():
    element = {"tipe": "teks", "isi": "Halaman 2 dari 3"}
    assert spec._page_placeholder(element, 2, 2, pack_total=3)["isi"] == (
        "Halaman {halaman} dari {jumlah_halaman}")
    assert spec._page_placeholder(element, 2, 2) is None


# ---------- review-25 #3: a spill page with nothing to spill ----------

def _footer_only_spill_pdf(path):
    pdf = F._pdf("P")
    pdf.add_page()
    y = F._title_and_biodata(pdf, 12, 15)
    bottom = F._mk2_table(pdf, 12, y + 6, 0, 12)
    F._ttd(pdf, 120, bottom + 6)
    F._footer(pdf)
    pdf.add_page()
    F._footer(pdf)
    return F._finish(pdf, path)


def test_r25_3_a_spill_page_holding_only_a_footer_is_not_a_rendered_page(tmp_path):
    result = _build(tmp_path, _footer_only_spill_pdf)
    reader = _render(tmp_path, result)
    assert result.stats["urutan_halaman"] == [1] and len(reader.pages) == 1
    assert {"halaman": 2, "alasan": "kosong"} in result.stats["halaman_diabaikan"]


# ---------- review-25 #5 / brief item 7: constants and the lanjutan warning ----------

def test_r25_5_page_like_uses_the_named_limits_and_v2_wording(monkeypatch):
    assert spec._page_like("Halaman 2 dari 3")
    monkeypatch.setattr(spec, "PAGE_DIGITS", 0)
    assert not spec._page_like("Halaman 2 dari 3")
    monkeypatch.undo()
    warnings: list[str] = []
    spec._lanjutan([(2, {"tipe": "teks", "isi": "Halaman 9 dari 9"})], [2], warnings)
    assert warnings and not any("SKEMA v1" in w for w in warnings)
    assert any("nomor halaman 'Halaman 9 dari 9' dibuang" in w and "{halaman}" in w for w in warnings)


def test_r4_3_x_range_of_a_garis_is_its_extent():
    assert spec._x_range({"tipe": "garis", "x1": 30.0, "y1": 1, "x2": 10.0, "y2": 1}) == (10.0, 30.0)
    assert spec._x_range({"tipe": "teks", "x": 150.0, "w": 30.0}) == (150.0, 180.0)


# ---------- review-23 #9: a border shared with the table above is clipped ----------

def test_r23_9_a_static_table_keeps_only_its_own_part_of_a_shared_border():
    """Two static tables stacked under one long left border (ingest merges such
    grids when they touch, so the entry is built here): each draws the border
    only down its own height."""
    entry = {"id": "p0001_t01", "page": 1, "bbox": [340.0, 40.0, 480.0, 80.0]}
    cells = [[{"bbox": [340.0, 40.0, 410.0, 80.0], "line_records": []},
              {"bbox": [410.0, 40.0, 480.0, 80.0], "line_records": []}]]
    rules = [{"op": "rule", "dir": "v", "x": 339.8, "y": 40.0, "w": 0.4, "h": 100.0},   # on to 140pt
             {"op": "rule", "dir": "h", "x": 340.0, "y": 39.8, "w": 140.0, "h": 0.4}]
    warnings: list[str] = []
    out, owned = spec._table_primitives(entry, cells, rules, warnings)
    verticals = [e for e in out if e["tipe"] == "garis" and e["x1"] == e["x2"]]
    assert len(verticals) == 1
    assert (verticals[0]["y1"], verticals[0]["y2"]) == (units.mm(40.0), units.mm(80.0))
    assert id(rules[0]) in owned


# ---------- review-24: warnings the style helpers used to swallow ----------

def test_r24_a_label_style_outside_the_set_is_reported(monkeypatch):
    """No real label reaches this (every style outside units.STYLES is italic,
    and italic lines are EN lines), so the set is narrowed here to show the
    warning is no longer thrown away."""
    from dockit.codegen.spec import biodata
    from tests.test_codegen_spec_biodata import _column
    rows = [("Nama", None, "Contoh Mahasiswa", None), ("Program Studi", None, "Ilmu Contoh", None),
            ("Nomor Induk", None, "0000000001", None)]
    runs = _column(12, 40, rows)
    for r in runs:
        if r["text"] in ("Nama", "Program Studi", "Nomor Induk"):
            r["style"] = "B"
    monkeypatch.setattr(units, "STYLES", ("", "I", "BI", "U"))
    warnings: list[str] = []
    found, _ = biodata.detect(runs, warnings=warnings, taken=set())
    assert found and found[0]["gaya_label"] == "B"
    assert any(w.startswith("biodata: gaya_label: font style B") for w in warnings)


def test_r24_a_legend_line_pattern_without_an_enum_value_is_reported():
    from dockit.codegen.spec import daftar

    def h(y, x0=0.0, x1=100.0):
        return {"dir": "h", "x": x0, "y": y, "w": x1 - x0, "h": 0.4}

    def v(x, y0, y1):
        return {"dir": "v", "x": x, "y": y0, "w": 0.4, "h": y1 - y0}
    # top, left and the header bottom; the right side only half-way: no enum draws that
    rules = [h(0.0), v(0.0, 0.0, 60.0), h(10.0), h(60.0), v(100.0, 25.0, 60.0)]
    warnings: list[str] = []
    out = daftar.garis(rules, 0.0, [50.0, 100.0], 0.0, 10.0, 60.0, [35.0], warnings=warnings)
    assert isinstance(out, dict)
    assert any("header daftar" in w and "garis_tidak_persis" in w for w in warnings)


def test_r24_c5_a_split_label_and_value_print_the_source_line(tmp_path):
    from dockit.codegen.spec import text
    line_record = {"bbox": [100.0, 50.0, 300.0, 60.0],
                   "runs": [{"text": "Jumlah SKS : 144", "words": [[110.0, 140.0], [142.0, 160.0],
                                                                  [220.0, 223.0], [225.0, 240.0]],
                             "font": {"family": "Arial", "size": 9.0}}],
                   "baseline": 58.0}
    runs = text.runs_from_line_record(line_record, warnings=[])
    assert len(runs) == 2 and " ".join(r["text"] for r in runs) == "Jumlah SKS : 144"
    result = _build(tmp_path, F.make_label_value_gap_pdf)
    by_text = {e["isi"]: e for e in spec._recipe_elements(result.recipe) if e["tipe"] == "teks"}
    for label, value in (("Jumlah SKS", ": 24"), ("Indeks Prestasi Kumulatif", ": 3.25")):
        assert f"{by_text[label]['isi']} {by_text[value]['isi']}" == f"{label} {value}"
        assert by_text[label]["y"] == by_text[value]["y"]


# ---------- Task 29b-F ----------

def test_29bf_a_run_tables_bottom_line_meets_its_verticals(tmp_path):
    """review-29bE #1: header_lines=tidak -- the source's bottom rule stays a penutup
    line at y 0; the penutup's jarak is measured from that rule, so, rendered with
    4 and 45 students, the line lies where the engine's verticals end (+-0.2mm)."""
    result = _build(tmp_path, F.make_mk2_lines_pdf, header_lines="tidak")
    penutup = result.recipe["penutup"]
    assert penutup["jarak"] == 0.0
    rows = result.sample["content"]
    for n in (4, 45):
        sample = dict(result.sample, content=[dict(rows[i % len(rows)], kode=f"MK{500 + i}")
                                              for i in range(n)])
        (tmp_path / f"r{n}").mkdir()
        reader = _render(tmp_path / f"r{n}", result, sample)
        page = reader.pages[-1]
        segments = _segments(page)
        ends = {max(s[1], s[3]) for s in segments if abs(s[0] - s[2]) < 0.05}
        bottom = [s[1] for s in segments if abs(s[1] - s[3]) < 0.05 and abs(s[2] - s[0]) > 100]
        assert bottom, n
        assert abs(max(ends) - max(bottom)) <= 0.2, (n, max(ends), bottom)


def test_29bf_a_run_tables_penutup_starts_at_its_row_box():
    """Without a bottom rule the base is the last row box, not the text."""
    member = spec.tabel.Member({"id": "r", "page": 1}, 1, [], [], [0], [], 0.0, 10.0,
                               100.0 * PT, 104.0 * PT, 10.0 * PT, 150.0 * PT)
    mk = spec.tabel.MkTable(element={"h_baris": 3.7, "h_pad": 0.7}, members=[member], sample=[])
    assert spec._run_table_base(mk, []) == 104.0
    line = {"tipe": "garis", "x1": 9.0, "y1": 102.0, "x2": 151.0, "y2": 102.0}
    assert spec._run_table_base(mk, [line]) == 102.0
    short = {"tipe": "garis", "x1": 9.0, "y1": 101.0, "x2": 40.0, "y2": 101.0}
    assert spec._run_table_base(mk, [short]) == 104.0


def _near_rule_pdf(path):
    """The samping table with every inner line but one: the line before the
    name column sits 0.5mm from the names (42.5), not 1mm (42)."""
    pdf = F._pdf("P")
    pdf.add_page()
    y = F._title_and_biodata(pdf, 12, 15)
    top = y + 6
    bottom = F._mk2_table(pdf, 12, top, 0, 12, body_inner=False, header_inner=False,
                          body_outer="samping")
    for x in (22, 42.5, 112, 124, 138):
        pdf.line(x, top, x, bottom)
    return F._finish(pdf, path)


def test_29bf_the_snap_keeps_the_engines_cell_padding(tmp_path):
    """review-29bE #3: an edge never moves closer to its column's text than the
    engine's 1mm cell padding -- the name column keeps its start and width."""
    result = _build(tmp_path, _near_rule_pdf)
    blok = result.recipe["tabel_mk"]["blok"][0]
    edges = [round(blok["x"] + sum(blok["kolom"][:i]), 1) for i in range(len(blok["kolom"]) + 1)]
    assert edges[1] == 22.0 and edges[3] == 112.0                 # the others still snap
    assert edges[2] == 42.0 and blok["kolom"][2] >= 70.0         # not onto 42.5
    assert "bungkus" not in " ".join(w for w in result.warnings if w.startswith("tabel_mk: tabel_mk@2"))
    _render(tmp_path, result)
