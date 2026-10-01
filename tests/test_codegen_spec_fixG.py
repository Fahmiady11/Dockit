"""F4b fix-wave G, dockit D1/D2 (G0 diagnosis items 1 and 2): real course rows
are never printed as static text.

D1 (TP-3): a two-block lattice table whose left block runs on beside the right
block's merged footer cells -- body rows are judged per block.
D2 (TP-4): a continuation page whose table sits lower than ingest's page-top
ratio (the title and biodata repeated above it) -- chained in codegen when the
header, the column edges and the numbering say so. Synthetic fixtures only."""

import json

from dockit.codegen import spec
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures as F
from tests.spec_helpers import validate


def _build(tmp_path, maker, **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis="transkrip")


def _elements(tree):
    for element in tree or []:
        yield element
        yield from _elements(element.get("elemen"))


def _texts(elements) -> str:
    out = []
    for element in elements:
        out.append(str(element.get("isi", "")))
        out += [str(p.get("isi", "")) for p in element.get("potongan") or []]
    return " ".join(out)


def _static(result) -> list[dict]:
    recipe = result.recipe
    parts = [recipe["halaman"]["pertama"], recipe["halaman"]["lanjutan"],
             (recipe.get("penutup") or {}).get("elemen")]
    return [e for part in parts for e in _elements(part)]


def _valid(tmp_path, result):
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    checked = validate(path)
    assert checked.stdout == "VALID\n", checked.stdout


# ---------- D1: body rows per block ----------

def test_d1_left_block_courses_beside_right_footer_stay_courses(tmp_path):
    n = 5
    result = _build(tmp_path, F.make_two_block_uneven_footer_pdf, n=n)
    rows = result.sample["content"]
    assert len(rows) == 2 * n + 2
    codes = {row["kode"] for row in rows}
    assert {f"MK{100 + i}" for i in range(2 * n + 2)} == codes
    penutup = list(_elements((result.recipe.get("penutup") or {}).get("elemen")))
    footer_text = _texts(e for e in penutup if str(e.get("id", "")).startswith("footer_"))
    # the left block's last two courses are data, never penutup text
    for i in (n, n + 1):
        assert f"MK{100 + i}" not in footer_text
    assert "MK1" not in _texts(_static(result))
    # F5d TP-3: the right block's merged label | value rows are that block's own
    # footer (tabel_mk@2 `footer`); the full-width note stays in the penutup
    footer = result.recipe["tabel_mk"]["footer"]
    assert [sel["isi"] for row in footer["baris"] for sel in row["sel"]] == ["Jumlah SKS", "24", "IPK", "3.25"]
    assert "Jumlah SKS" not in footer_text and "IPK" not in footer_text
    assert "Keterangan" in footer_text
    _valid(tmp_path, result)


def test_d1_unmerged_total_row_of_one_block_is_no_course(tmp_path):
    """Review I-1: a block's own total row drawn in unmerged cells (no code)
    beside the other block's merged cells stays footer."""
    n = 5
    result = _build(tmp_path, F.make_two_block_uneven_footer_pdf, n=n, left_total=True)
    rows = result.sample["content"]
    assert len(rows) == 2 * n + 1
    assert all(row["kode"] for row in rows)
    assert not any("Jumlah" in json.dumps(row) for row in rows)


def test_d1_clamped_jarak_warning_names_its_cause(tmp_path):
    """F5d: the right block's footer rows went into tabel_mk@2; the left
    block's own total row (`left_total`) is still penutup beside the longer
    block's courses."""
    result = _build(tmp_path, F.make_two_block_uneven_footer_pdf, n=5, left_total=True)
    clamped = [w for w in result.warnings if w.startswith("penutup: jarak") and "clamped" in w]
    assert clamped and all("blok" in w for w in clamped)


def test_d1_one_block_table_footer_unchanged(tmp_path):
    """A one-block table closed by merged rows keeps them as footer."""
    result = _build(tmp_path, F.make_label_value_gap_pdf)
    assert len(result.sample["content"]) == 8
    penutup = list(_elements((result.recipe.get("penutup") or {}).get("elemen")))
    assert "Jumlah SKS" in _texts(penutup)


# ---------- D2: chains through a repeated page head ----------

def test_d2_repeated_header_continuation_is_one_chain(tmp_path):
    result = _build(tmp_path, F.make_repeated_header_continuation_pdf)
    rows = result.sample["content"]
    assert len(rows) == 42
    assert [row["no"] for row in rows] == [str(i) for i in range(1, 43)]
    assert not any("not a recognised component" in w for w in result.warnings)
    assert "MK1" not in _texts(_static(result))
    tm = result.recipe["tabel_mk"]
    # the continuation page keeps its own header, drawn under the repeated page head
    assert tm["y_lanjutan"] > 0.15 * 297
    assert result.stats["urutan_halaman"] == [1, 2]
    _valid(tmp_path, result)


def _second_document(tmp_path, maker, **kw):
    """F5f (B5): a page repeating page 1's head over a course table the
    chain did not take is a second document -- DOKUMEN_GANDA, never
    another student's (or a copy's) grades as halaman.tambahan primitives.
    The error itself shows the page was not chained (a chained page holds
    no second table)."""
    import pytest

    from dockit.errors import DockitError
    with pytest.raises(DockitError) as err:
        _build(tmp_path, maker, **kw)
    assert err.value.code == "DOKUMEN_GANDA"
    assert str(err.value).startswith("halaman 2: tabel MK kedua (halaman 2)")


def test_d2_restarted_numbering_is_not_chained(tmp_path):
    _second_document(tmp_path, F.make_repeated_header_continuation_pdf, restart=True)


def test_d2_closed_first_page_is_not_chained(tmp_path):
    _second_document(tmp_path, F.make_repeated_header_continuation_pdf, footer=True)


def test_d2_code_table_with_new_codes_is_one_chain(tmp_path):
    """No numbering column: page 2's codes are none of page 1's -> one chain."""
    result = _build(tmp_path, F.make_code_table_two_pages_pdf)
    assert len(result.sample["content"]) == 28
    assert any("menyambung" in w for w in result.warnings)


def test_d2_code_table_copy_is_not_chained(tmp_path):
    _second_document(tmp_path, F.make_code_table_two_pages_pdf, copy=True)


def test_d2_page_closed_by_signature_is_not_chained(tmp_path):
    """Review I-2: page 1 closed by its own ttd is a document of its own --
    with page 2 under the same head, the PDF holds two (F5f: DOKUMEN_GANDA)."""
    _second_document(tmp_path, F.make_code_table_two_pages_pdf, ttd_first=True)


# ---------- D3/D4 (G0 items 5, 9, 10): rows per block, h_baris_min, susunan.bawah ----------

def _render_pages(tmp_path, result):
    tmp_path.mkdir(parents=True, exist_ok=True)
    from pypdf import PdfReader

    from tests.spec_helpers import render
    _valid(tmp_path, result)
    data = tmp_path / "data.json"
    data.write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    assert render(tmp_path / "resep.json", data, tmp_path / "out.pdf") == 0
    return PdfReader(str(tmp_path / "out.pdf")).pages


def test_d3_empty_block_is_vacuous_and_fixed_row_height_is_h_baris_min(tmp_path):
    """tes3 shape: rows 8.4mm for one line or two (pitch 4.2), page 2 with one
    course beside the right block's framed empty cells."""
    result = _build(tmp_path, F.make_fixed_rows_two_block_pdf)
    tm = result.recipe["tabel_mk"]
    assert tm["komponen"] == "tabel_mk@2"
    assert abs(tm["h_baris"] - 4.2) <= 0.1
    assert abs(tm["h_baris_min"] - 8.4) <= 0.1
    assert tm["h_pad"] <= 0.1
    assert tm["susunan"].get("baris") == "sejajar"
    assert tm["susunan"].get("bawah") == "rata"
    assert tm.get("valign_isi", "T") == "T"      # the text sits at the row top
    pages = _render_pages(tmp_path, result)
    assert len(pages) == 2
    first = pages[0].extract_text()
    # 25 rows per block fit page 1 again, as in the source
    assert sum(1 for n in range(1, 51) if f"MK{100 + n}" in first) == 50
    assert "MK151" not in first


def test_d3_a_row_holding_two_courses_is_mandiri(tmp_path):
    result = _build(tmp_path, F.make_fixed_rows_two_block_pdf, double_row=True)
    tm = result.recipe["tabel_mk"]
    assert tm.get("susunan", {}).get("baris") != "sejajar"
    assert len(result.sample["content"]) == 52


def test_d4_level_frames_of_uneven_blocks_are_rata(tmp_path):
    """example7 shape: the right table's last row runs on to the left's bottom."""
    result = _build(tmp_path, F.make_side_by_side_stretched_pdf)
    tm = result.recipe["tabel_mk"]
    assert tm["susunan"].get("bawah") == "rata"
    assert tm.get("valign_isi", "T") == "T"
    _render_pages(tmp_path, result)


def test_d4_stepped_frames_write_no_bawah(tmp_path):
    """tes2 shape: each block closed at its own last row."""
    result = _build(tmp_path, F.make_mk2_side_by_side_pdf)
    assert "bawah" not in result.recipe["tabel_mk"].get("susunan", {})


def test_d4_no_h_baris_min_when_rows_grow_with_their_lines(tmp_path):
    result = _build(tmp_path, F.make_mk2_en_colour_pdf)
    assert "h_baris_min" not in result.recipe["tabel_mk"]


def test_d4_a_last_row_cut_by_the_page_keeps_the_page_capacity(tmp_path):
    """tes3: the source's last row on a full page is cut short by the page; with
    h_baris_min the break is where that row would end, so the page holds as
    many rows as the source's."""
    result = _build(tmp_path, F.make_fixed_rows_two_block_pdf, cut_last=True)
    assert abs(result.recipe["tabel_mk"]["h_baris_min"] - 8.4) <= 0.1
    # review-GD34b: the cut row's own second line, hanging under the cut frame, is
    # table text, never page content capping the break (64 + 24 x 8.4 + 8.4 + 1)
    assert result.recipe["tabel_mk"]["batas_y"]["pertama"] == 275.0
    first = _render_pages(tmp_path, result)[0].extract_text()
    assert sum(1 for n in range(1, 51) if f"MK{100 + n}" in first) == 50


# ---------- G-D34 review round 1 ----------

def test_d4_paired_wraps_are_no_row_floor_and_one_line_rows_stay_short(tmp_path):
    """Review #1: in sejajar a row is as tall as its tallest course; one-line
    courses always beside two-line ones are no evidence of h_baris_min."""
    result = _build(tmp_path, F.make_fixed_rows_two_block_pdf, pair_wraps=True)
    tm = result.recipe["tabel_mk"]
    assert tm["susunan"].get("baris") == "sejajar"
    assert "h_baris_min" not in tm
    # the reviewer's probe: short names only -- as many pages as with no floor at all
    rows = [dict(row, mata_kuliah=f"MK {i}") for i, row in enumerate(result.sample["content"] * 2)]
    result.sample["content"] = rows[:49]
    with_pages = len(_render_pages(tmp_path / "a", result))
    tm.pop("h_baris_min", None)
    assert len(_render_pages(tmp_path / "b", result)) == with_pages


def test_d4_tes3_floor_kept_with_level_rows(tmp_path):
    result = _build(tmp_path, F.make_fixed_rows_two_block_pdf)
    assert abs(result.recipe["tabel_mk"]["h_baris_min"] - 8.4) <= 0.1


def test_d4_cut_break_never_passes_the_page_content_under_the_table(tmp_path):
    """Review #2: the raised batas_y stops above what the page prints under the
    table (a page line set at 272mm; its ink a little lower): not 275 (the cut
    row's own end), but 1mm above that line's ink."""
    result = _build(tmp_path, F.make_fixed_rows_two_block_pdf, cut_last=True, footer_at=272.0)
    tm = result.recipe["tabel_mk"]
    assert abs(tm["h_baris_min"] - 8.4) <= 0.1
    assert 270.0 <= tm["batas_y"]["pertama"] < 272.0


def _stretch_facts(row_h: float, normal_dy: float, stretched_dy: float):
    """Two 2-column blocks: 4 courses left, 3 right, the right block's last row
    drawn on to the left's bottom (frames level -> rata). Each course is one
    3.6mm line `normal_dy` mm under its row top; the stretched row's line
    `stretched_dy` mm under its own top."""
    from dockit.codegen.spec import mk2, units
    pt = units.PT_PER_MM

    def course(top, bottom, dy):
        line = mk2.Line(text="X", x0=12 * pt, x1=20 * pt, top=(top + dy) * pt,
                        bottom=(top + dy + 3.6) * pt, size=9.0)
        return mk2.Course(top=top * pt, bottom=bottom * pt, cells=[[line], []])

    def block(x, courses):
        return mk2.BlockPage(page=1, cols=[(x * pt, (x + 30) * pt), ((x + 30) * pt, (x + 60) * pt)],
                             header_top=50 * pt, header_bottom=60 * pt, courses=courses)

    left = [course(60 + row_h * i, 60 + row_h * (i + 1), normal_dy) for i in range(4)]
    right = [course(60 + row_h * i, 60 + row_h * (i + 1), normal_dy) for i in range(2)]
    right.append(course(60 + row_h * 2, 60 + row_h * 4, stretched_dy))
    element = {
        "komponen": "tabel_mk@1", "y_pertama": 50.0, "y_lanjutan": 30.0,
        "batas_y": {"pertama": 270.0, "lanjutan": 270.0},
        "blok": [{"x": 10.0, "kolom": [30.0, 30.0]}, {"x": 110.0, "kolom": [30.0, 30.0]}],
        "isi": ["a", "b"], "align": ["L", "L"], "header": [["A"], ["B"]],
        "font_isi": ["Arial", "", 9.0], "font_en": ["Arial", "I", 8.0],
        "font_header": ["Arial", "B", 9.0], "font_header_en": ["Arial", "I", 8.0],
        "warna_en": "#0066ff", "h_baris": 3.6, "h_pad": 1.0, "h_header": 10.0,
    }
    return element, mk2.Facts(pages=[[block(10, left), block(110, right)]], rules={1: []})


def test_d4_rata_valign_other_rows_decide_and_a_differing_stretched_row_is_noted():
    """Review #3: other rows centred (M), the stretched row's text at its top."""
    from dockit.codegen.spec import mk2
    element, facts = _stretch_facts(8.0, 2.2, 0.5)
    warnings: list[str] = []
    out = mk2.upgrade(element, facts, warnings=warnings)
    assert out["susunan"]["bawah"] == "rata"
    assert out["valign_isi"] == "M"
    assert any("diregangkan" in w for w in warnings)


def test_d4_rata_valign_from_the_stretched_row_when_the_others_cannot_tell():
    """Rows exactly one line tall say nothing; the stretched row's text at its
    bottom decides."""
    from dockit.codegen.spec import mk2
    element, facts = _stretch_facts(4.6, 0.5, 2 * 4.6 - 0.5 - 3.6)
    warnings: list[str] = []
    out = mk2.upgrade(element, facts, warnings=warnings)
    assert out["susunan"]["bawah"] == "rata"
    assert out["valign_isi"] == "B"
    assert not any("diregangkan" in w for w in warnings)


# ---------- D5 (G0 item 7): biodata en_offset_label ----------

def _baselines(page) -> dict[str, list[float]]:
    """Each shown string's baselines (mm from the page top)."""
    height = float(page.mediabox.height)
    out: dict[str, list[float]] = {}

    def visit(text, cm, tm, font, size):
        if text.strip():
            out.setdefault(text.strip(), []).append((height - (tm[5] * cm[3] + cm[5])) / 2.8346)
    page.extract_text(visitor_text=visit)
    return out


def test_d5_en_label_offset_is_measured_and_clears_the_next_row(tmp_path):
    result = _build(tmp_path, F.make_tight_biodata_pdf)
    bio = next(e for e in result.recipe["halaman"]["pertama"] if e["tipe"] == "biodata")
    offsets = [row.get("en_offset_label") for row in bio["baris"]]
    assert all(o is not None and abs(o - 3.2) <= 0.15 for o in offsets)
    from dockit.codegen.spec import versi
    assert any(p.endswith(".en_offset_label") for p in versi.fitur_v2(result.recipe))
    page = _render_pages(tmp_path, result)[0]
    lines = _baselines(page)
    pairs = [("Name", "Program Studi"), ("Study Program", "Nomor Induk"), ("Student Number", "Angkatan")]
    for en, nxt in pairs:
        en_base, next_base = lines[en][0], lines[nxt][0]
        cap_top = next_base - 0.72 * 9 / 2.8346       # the next label's glyph top
        assert en_base < cap_top, (en, en_base, cap_top)


def test_d5_default_offset_writes_no_field(tmp_path):
    result = _build(tmp_path, F.make_tight_biodata_pdf, en_gap=4.2, pitch=9.0)
    bio = next(e for e in result.recipe["halaman"]["pertama"] if e["tipe"] == "biodata")
    assert all("en_offset_label" not in row for row in bio["baris"])


# ---------- D6 (G0 item 3): penutup spill with tabel_daftar; long numbers are text ----------

def test_d6_legend_spill_is_a_grup_and_the_upper_part_stays_on_the_table_page(tmp_path):
    result = _build(tmp_path, F.make_closing_spill_with_legend_pdf)
    penutup = result.recipe["penutup"]
    grups = [e for e in penutup["elemen"] if e["tipe"] == "grup"]
    assert grups and any(c["tipe"] == "tabel_daftar" for c in _elements(grups[-1]["elemen"]))
    assert penutup.get("bagian_atas") == len(penutup["elemen"]) - 1
    assert not any(e["tipe"] == "tabel_daftar" for e in penutup["elemen"])
    pages = _render_pages(tmp_path, result)
    assert len(pages) == 2
    assert "Indeks Prestasi" in pages[0].extract_text()
    assert "SISTEM PENILAIAN" in pages[1].extract_text()
    assert "SISTEM PENILAIAN" not in pages[0].extract_text()


def test_d6_a_long_number_on_the_spill_page_is_kept(tmp_path):
    result = _build(tmp_path, F.make_closing_spill_with_legend_pdf)
    assert "1234567890" in json.dumps(result.recipe, ensure_ascii=False)
    assert not any("1234567890" in w and "dibuang" in w for w in result.warnings)


# ---------- D7 (G0 item 4, G-S12 whole-word wrap): run-table alignment, header height ----------

def _acuan_runs():
    """Acuan A shape: grades of different widths ("A", "A-") set on one x0 under
    the centre of a wider "Nilai Huruf" heading, between SKS and Angka."""
    from tests.spec_helpers import run
    head = [(30, "No"), (60, "Kode"), (120, "Mata Kuliah"), (300, "SKS"), (330, "Nilai Huruf"),
            (400, "Angka"), (455, "Mutu")]
    runs = [run(x, 100, h, style="B") for x, h in head]
    grades = [("A", "4.00"), ("A-", "3.75"), ("B+", "3.50"), ("B", "3.00"), ("C", "2.00"), ("AB", "3.50")]
    for i in range(8):
        letter, point = grades[i % len(grades)]
        y = 115 + 13 * i
        runs += [run(30, y, str(i + 1)), run(60, y, f"MK{101 + i}" + "AB"[: i % 3]),
                 run(120, y, f"Mata Kuliah {i:02d}"), run(305, y, "3"),
                 run(352.5, y, letter),          # one x0, under the heading's centre
                 run(402.5, y, point), run(452.5, y, "12.00")]
    return runs


def test_d7_short_values_under_a_wide_heading_are_centred_and_so_are_the_headings():
    from dockit.codegen.spec import kosakata, mk2, tabel_runs
    table = tabel_runs.detect({1: _acuan_runs()}, kosakata=kosakata.load("transkrip"), page_height_mm=297.0,
                              warnings=[])
    assert table.element["align"][4] == "C"
    assert table.element["align"][1] == "L"          # codes, some wider than "Kode", stay left
    out = mk2.upgrade(table.element, table.facts, warnings=[])
    head = out.get("align_header", ["C"] * len(out["align"]))
    assert head[4] == "C" and head[5] == "C"



# ---------- G-D567 review round 1 ----------

def _left_runs(values):
    """Values of different widths starting at their heading's own x0 -- left aligned."""
    from tests.spec_helpers import run
    head = [(30, "No"), (60, "Kode"), (120, "Mata Kuliah"), (300, "SKS"), (330, "Nilai"),
            (400, "Angka"), (455, "Mutu")]
    runs = [run(x, 100, h, style="B") for x, h in head]
    for i in range(8):
        y = 115 + 13 * i
        runs += [run(30, y, str(i + 1)), run(60, y, f"MK{101 + i}AB"), run(120, y, f"Mata Kuliah {i:02d}"),
                 run(305, y, "3"), run(330, y, values[i % len(values)]), run(402.5, y, "3.50"),
                 run(452.5, y, "12.00")]
    return runs


def test_d7_values_starting_at_their_headings_x0_stay_left():
    """Review M1: narrow values set on the heading's own x0 are left aligned even
    when their median centre falls within HEAD_CENTRE_MM of the heading's."""
    from dockit.codegen.spec import kosakata, mk2, tabel_runs
    for values in (["ABCD", "ABC", "ABCD", "ABCD"], ["A", "AB"]):
        table = tabel_runs.detect({1: _left_runs(values)}, kosakata=kosakata.load("transkrip"),
                                  page_height_mm=297.0, warnings=[])
        assert table.element["align"][4] == "L", values
        out = mk2.upgrade(table.element, table.facts, warnings=[])
        assert out.get("align_header", ["C"] * 7)[5] == "C", values


def test_d6_a_short_colon_value_in_the_spill_band_is_kept(tmp_path):
    """Review M4: ": 144" in the spill page's top band is a value, not a page number."""
    result = _build(tmp_path, F.make_closing_spill_with_legend_pdf, short_value=True)
    assert ": 144" in json.dumps(result.recipe, ensure_ascii=False)
    assert not any("144" in w and "dibuang" in w for w in result.warnings)



# ---------- G-D8 (TP-R1): susunan.bawah for mandiri, read on every table page ----------

def _block_bottoms(page, x_ranges):
    """Per block (x0, x1 mm), the lowest horizontal line drawn across it."""
    from tests.test_codegen_spec_fix29b import _segments
    out = []
    for x0, x1 in x_ranges:
        ys = [y1 for a, y1, b, y2 in _segments(page)
              if abs(y1 - y2) < 0.05 and min(a, b) <= x0 + 1 and max(a, b) >= x1 - 1]
        out.append(max(ys))
    return out


def test_d8_mandiri_level_bottoms_on_a_full_page_are_rata(tmp_path):
    """gelombang3 shape: blocks with independent rows (mandiri), page 1 uneven
    counts in frames ending level, page 2 as many courses in each block."""
    result = _build(tmp_path, F.make_fixed_rows_two_block_pdf, p2_right=1, right_rows_p1=23,
                    right_pitch=25 * 8.4 / 23)
    assert result.stats["urutan_halaman"] == [1, 2]
    assert len(result.sample["content"]) == 25 + 23 + 2
    tm = result.recipe["tabel_mk"]
    assert tm["susunan"].get("baris") != "sejajar"
    assert tm["susunan"].get("bawah") == "rata"
    page = _render_pages(tmp_path, result)[0]
    blocks = [(b["x"], b["x"] + sum(b["kolom"])) for b in tm["blok"]]
    left, right = _block_bottoms(page, blocks)
    assert abs(left - right) <= 0.2


def test_d8_mandiri_stepped_bottoms_write_no_bawah(tmp_path):
    result = _build(tmp_path, F.make_fixed_rows_two_block_pdf, p2_right=1, right_rows_p1=22,
                    right_pitch=25 * 8.4 / 23)
    assert len(result.sample["content"]) == 25 + 22 + 2
    tm = result.recipe["tabel_mk"]
    assert tm["susunan"].get("baris") != "sejajar"
    assert "bawah" not in tm["susunan"]


# ---------- G-D9 (review-GD8): the row floor is read per block ----------

def test_d9_blocks_with_different_fixed_row_heights_get_no_blended_floor(tmp_path):
    """Left rows 8.4mm, right rows 9.13mm, each block's own rows fixed (1 or 2
    lines): one h_baris_min cannot stand for both -- none, never their blend."""
    result = _build(tmp_path, F.make_fixed_rows_two_block_pdf, p2_right=1, right_rows_p1=23,
                    right_pitch=25 * 8.4 / 23)
    assert "h_baris_min" not in result.recipe["tabel_mk"]


def test_d9_blocks_agreeing_on_their_floor_keep_it():
    """Hand-built: both blocks' one- and two-line rows 8.4mm -> 8.4."""
    from dockit.codegen.spec import mk2, units
    pt = units.PT_PER_MM

    def line(top):
        return mk2.Line(text="X", x0=12 * pt, x1=20 * pt, top=top * pt, bottom=(top + 3) * pt, size=8.0)

    def block(x, heights_lines):
        courses, y = [], 60.0
        for h, n in heights_lines:
            courses.append(mk2.Course(top=y * pt, bottom=(y + h) * pt,
                                      cells=[[line(y + 4.2 * k) for k in range(n)], []]))
            y += h
        return mk2.BlockPage(page=1, cols=[(x * pt, (x + 30) * pt), ((x + 30) * pt, (x + 60) * pt)],
                             header_top=50 * pt, header_bottom=60 * pt, courses=courses)

    rows = [(8.4, 1), (8.4, 2), (8.4, 1), (8.4, 2), (8.4, 1)]
    facts = mk2.Facts(pages=[[block(10, rows), block(110, rows)]], rules={1: []})
    assert mk2._row_floor(facts, 4.2) == (8.4, 0.0)
    other = [(9.2, 1), (9.2, 2), (9.2, 1), (9.2, 2), (9.2, 1)]
    facts = mk2.Facts(pages=[[block(10, rows), block(110, other)]], rules={1: []})
    assert mk2._row_floor(facts, 4.2) is None


# ---------- FW-D I-1: a second course table is never static text ----------

def test_fwd_i1_two_ruled_semester_tables_fail_with_tabel_mk_ganda(tmp_path):
    import pytest

    from dockit.errors import DockitError
    with pytest.raises(DockitError) as err:
        _build(tmp_path, F.make_semester_tables_pdf, ruled=True)
    assert err.value.code == "TABEL_MK_GANDA"
    assert "halaman 1" in str(err.value)
    # NF-2: the hint is for the admin uploading the PDF in custom-report-ai -- no CLI flags
    assert "satu tabel MK" in err.value.hint and "admin teknis" in err.value.hint
    assert "--" not in err.value.hint and "tcpdf" not in err.value.hint


def test_fwd_i1_two_unruled_semester_tables_fail_with_tabel_mk_ganda(tmp_path):
    import pytest

    from dockit.errors import DockitError
    with pytest.raises(DockitError) as err:
        _build(tmp_path, F.make_semester_tables_pdf, ruled=False)
    assert err.value.code == "TABEL_MK_GANDA"
    assert "halaman 1" in str(err.value)


def test_fwd_b5_a_course_table_on_an_extra_page_is_warned(tmp_path):
    result = _build(tmp_path, F.make_course_table_on_extra_page_pdf)
    assert len(result.sample["content"]) == 20
    assert any(w.startswith("tabel_di_halaman_tambahan") and "halaman 3" in w for w in result.warnings)


# ---------- FW-D I-2: batas_y (spec B2) never reaches halaman.* content ----------

def _lowest_top(elements, below):
    from dockit.codegen import spec as S
    tops = [S._top_mm(e) for e in elements if S._top_mm(e) > below]
    return min(tops) if tops else None


def test_fwd_i2_two_page_source_b2_and_page_number_cap(tmp_path):
    """acuan-a shape: two table pages, "Halaman n dari 2" low on each."""
    result = _build(tmp_path, F.make_page_numbers_pdf)
    tm = result.recipe["tabel_mk"]
    lanjutan_top = _lowest_top(result.recipe["halaman"]["lanjutan"], tm["y_lanjutan"] + tm["h_header"])
    pertama_top = _lowest_top(result.recipe["halaman"]["pertama"], tm["y_pertama"] + tm["h_header"])
    assert lanjutan_top is not None and pertama_top is not None
    assert tm["batas_y"]["lanjutan"] <= tm["batas_y"]["pertama"]          # B2
    assert tm["batas_y"]["lanjutan"] <= round(lanjutan_top - 1.0, 1)
    assert tm["batas_y"]["pertama"] <= round(pertama_top - 1.0, 1)
    assert not any("overlap" in w and "halaman." in w for w in result.warnings)


def test_fwd_i2_one_page_source_caps_both_at_the_page_number(tmp_path):
    """tes6 shape: one table page, the page number in halaman.pertama."""
    result = _build(tmp_path, F.make_one_page_numbered_pdf)
    tm = result.recipe["tabel_mk"]
    top = _lowest_top(result.recipe["halaman"]["pertama"], tm["y_pertama"] + tm["h_header"])
    assert top is not None and top > 280
    assert tm["batas_y"]["pertama"] == round(top - 1.0, 1)


# ---------- FW-D minors ----------

def test_fwd_m1_a_value_beside_its_label_is_never_the_page_number(tmp_path):
    result = _build(tmp_path, F.make_band_value_pdf)
    assert "{halaman}" not in json.dumps(result.recipe["halaman"], ensure_ascii=False)
    penutup = list(_elements((result.recipe.get("penutup") or {}).get("elemen")))
    assert any(str(e.get("isi", "")).strip(": ") == "1" for e in penutup)


def test_fwd_m5_a_zero_padded_page_number_is_a_page_number(tmp_path):
    result = _build(tmp_path, F.make_zero_padded_page_numbers_pdf)
    halaman = json.dumps(result.recipe["halaman"], ensure_ascii=False)
    assert "Hal. {halaman|nol:2}" in halaman     # F5a: the zero-padded width is kept
    assert "Hal. 0" not in json.dumps(result.recipe, ensure_ascii=False)


def test_fwd_m3_pages_leaving_out_the_table_head_do_not_crash(tmp_path):
    import pytest

    from dockit.errors import DockitError
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(F.make_multi_page_transkrip_pdf(tmp_path / "m.pdf", ttd_on_own_page=True, continuation_pages=1),
           tmp_path / "dp")
    pack = DocPack.open(tmp_path / "dp")
    for pages in ([2, 3], [3], [1, 3]):
        try:
            spec.build(pack, pages=pages, jenis="transkrip")
        except DockitError as err:
            assert err.code in ("BAD_INPUT", "UNSUPPORTED"), pages
        except Exception as err:        # noqa: BLE001 -- the finding: a KeyError escaped
            pytest.fail(f"{pages}: {type(err).__name__}")


def test_fwd_m5b_a_fixed_y_sibling_under_a_growing_legend_is_reported(tmp_path):
    """FW-D M-5: the legend's rows are data; what sits under it at a fixed y
    within its x range is where a longer legend runs into -- say how much room."""
    result = _build(tmp_path, F.make_closing_spill_with_legend_pdf, note_under=True)
    notes = [w for w in result.warnings if w.startswith("tabel_daftar") and "ruang" in w]
    assert len(notes) == 1 and "baris" in notes[0]
    plain = _build(tmp_path / "plain", F.make_closing_spill_with_legend_pdf)
    assert not any(w.startswith("tabel_daftar") and "ruang" in w for w in plain.warnings)


def test_fwd_table_top_reach_decides_whose_vertical_it_is(tmp_path):
    """Parked 29b-E concern 3: an unruled table's outer vertical starting within
    TABLE_TOP_REACH_MM above its header is the table's own (tabel_mk@2 draws it);
    one starting further up is page content, kept static where the source drew it."""
    assert spec.TABLE_TOP_REACH_MM == 6.0
    near = _build(tmp_path / "near", F.make_unruled_with_side_rules_pdf, reach=3.0)
    far = _build(tmp_path / "far", F.make_unruled_with_side_rules_pdf, reach=10.0)
    for result in (near, far):
        assert result.recipe["tabel_mk"]["garis"].get("isi_luar") == "samping"

    def static(result):
        return [e for e in spec._recipe_elements(result.recipe) if e["tipe"] == "garis" and e["x1"] == e["x2"]]
    assert static(near) == []
    top = far.recipe["tabel_mk"]["y_pertama"]
    assert len(static(far)) == 2 and all(min(e["y1"], e["y2"]) < top - spec.TABLE_TOP_REACH_MM
                                         for e in static(far))
