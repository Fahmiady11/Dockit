"""F5g (spec 2026-10-02): what `--target spec` now writes for graphics,
images and text layout.

W1. TP-10: a closed axis-aligned path pdfminer reports as a curve is a box
    (`ingest.graphics.closed_box`), so a photo frame drawn that way is a
    `kotak`. A box filled with a colour is a `kotak` with `isi_warna`
    (`tepi: false` when the source strokes no border), drawn first in its
    list; a heavy rule carries `garis.tebal`.
W2. Every image is a `gambar` slot naming a SIAKAD asset key by its role
    (logo in the letterhead band, square/3:4 photo, a signature scan inside
    a ttd block), or left out with a warning; the docpack image a slot came
    from is in `stats["gambar"]`, never in the recipe.

Synthetic fixtures only (`tests.f5g_fixtures`)."""

import json

import pytest

from dockit.codegen import fit, spec
from dockit.codegen.spec import gambar, graphics, paragraf, units, versi
from dockit.docpack import DocPack
from dockit.ingest import graphics as ingest_graphics
from dockit.ingest import ingest
from tests import f5g_fixtures as G
from tests.spec_helpers import render, validate

PT = units.PT_PER_MM


def _build(tmp_path, maker, **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis="transkrip")


def _valid_and_renders(tmp_path, result):
    (tmp_path / "resep.json").write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "data.json").write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    checked = validate(tmp_path / "resep.json")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert render(tmp_path / "resep.json", tmp_path / "data.json", tmp_path / "out.pdf") == 0


# ---------- W1. TP-10: a closed path reported as a curve ----------

def _curve(pts, ops=None, **kw):
    path = [("m", pts[0])] + [("l", p) for p in pts[1:]] + [("h",)] if ops is None else ops
    return {"pts": pts, "path": path, **kw}


FRAME = [(100.0, 50.0), (200.0, 50.0), (200.0, 150.0), (100.0, 150.0), (100.0, 50.0), (100.0, 50.0)]


def test_a_closed_path_that_repeats_its_last_corner_is_a_box():
    assert ingest_graphics.closed_box(_curve(FRAME)) == [100.0, 50.0, 200.0, 150.0]


@pytest.mark.parametrize("name, item", [
    ("bezier", _curve(FRAME[:4], ops=[("m", FRAME[0]), ("c", FRAME[1], FRAME[2], FRAME[3]), ("h",)])),
    ("diagonal", _curve([(100.0, 50.0), (200.0, 60.0), (200.0, 150.0), (100.0, 150.0), (100.0, 50.0)])),
    ("five corners", _curve([(100.0, 50.0), (150.0, 50.0), (150.0, 80.0), (200.0, 80.0), (200.0, 150.0),
                             (100.0, 150.0), (100.0, 50.0)])),
    ("thin (a rule)", _curve([(100.0, 50.0), (200.0, 50.0), (200.0, 52.0), (100.0, 52.0), (100.0, 50.0)])),
    ("two subpaths", _curve(FRAME, ops=[("m", FRAME[0]), ("l", FRAME[1]), ("m", FRAME[2]), ("l", FRAME[3]), ("h",)])),
    ("open bracket", _curve(FRAME[:4], ops=[("m", FRAME[0]), ("l", FRAME[1]), ("l", FRAME[2]), ("l", FRAME[3])],
                            stroke=True)),
    ("degenerate L", _curve([(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (100.0, 0.0)])),
    ("no geometry", {"x0": 1, "top": 1, "x1": 2, "bottom": 2}),
])
def test_anything_but_a_closed_axis_aligned_rectangle_stays_a_curve(name, item):
    assert ingest_graphics.closed_box(item) is None, name


def test_a_path_that_starts_half_way_along_a_side_is_a_box():
    # holdout05: m at the middle of the bottom edge, round the corners, back to it
    pts = [(150.0, 150.0), (100.0, 150.0), (100.0, 50.0), (200.0, 50.0), (200.0, 150.0), (150.0, 150.0)]
    assert ingest_graphics.closed_box(_curve(pts)) == [100.0, 50.0, 200.0, 150.0]


def test_the_photo_frame_is_ingested_as_a_box_and_becomes_a_kotak(tmp_path):
    result = _build(tmp_path, G.make_photo_frame_curve_pdf)
    boxes = DocPack.open(tmp_path / "dp").page_graphics(1)["boxes"]
    frame = [b for b in boxes if abs(b["bbox"][0] - 160 * PT) < 0.5 and abs(b["bbox"][1] - 22 * PT) < 0.5]
    assert len(frame) == 1
    assert frame[0]["stroke"] is True and frame[0]["width"] == 0.25
    kotak = [e for e in result.recipe["halaman"]["pertama"] if e["tipe"] == "kotak"]
    assert [(e["x"], e["y"], e["w"], e["h"]) for e in kotak] == [(160.0, 22.0, 30.0, 40.0)]
    assert "isi_warna" not in kotak[0]           # a white fill draws nothing on paper


def test_a_frame_pdfminer_already_reads_as_a_rect_is_unchanged(tmp_path):
    a = _build(tmp_path / "a", G.make_photo_frame_curve_pdf, repeat_last=True)
    b = _build(tmp_path / "b", G.make_photo_frame_curve_pdf, repeat_last=False)
    assert a.recipe == b.recipe


# ---------- W1. filled boxes: background, band ----------

def test_a_filled_box_becomes_a_kotak_with_its_fill_and_no_border_when_the_source_has_none():
    box = {"op": "box", "x": 0.0, "y": 0.0, "w": 595.28, "h": 841.89, "width": 0.0, "stroke": False, "fill": "#fbe4d5"}
    assert graphics.kotak(box, warnings=[]) == {"tipe": "kotak", "x": 0.0, "y": 0.0, "w": 210.0, "h": 297.0,
                                                "isi_warna": "#fbe4d5", "tepi": False}
    assert graphics.kotak(dict(box, stroke=True), warnings=[])["isi_warna"] == "#fbe4d5"
    assert "tepi" not in graphics.kotak(dict(box, stroke=True), warnings=[])
    assert graphics.kotak(dict(box, fill="#000000"), warnings=[])["isi_warna"] == "#000000"
    assert graphics.kotak(dict(box, fill="#ffffff"), warnings=[]) is None
    assert graphics.kotak(dict(box, fill=None), warnings=[]) is None


def test_the_background_and_the_band_are_drawn_first_and_the_recipe_is_v2(tmp_path):
    result = _build(tmp_path, G.make_background_band_pdf)
    pertama = result.recipe["halaman"]["pertama"]
    assert pertama[0] == {"tipe": "kotak", "x": 0.0, "y": 0.0, "w": 210.0, "h": 297.0,
                          "isi_warna": "#fbe4d5", "tepi": False}
    assert pertama[1] == {"tipe": "kotak", "x": 12.0, "y": 8.0, "w": 186.0, "h": 4.0,
                          "isi_warna": "#800080", "tepi": False}
    assert all(e["tipe"] != "kotak" or "isi_warna" not in e for e in pertama[2:])
    assert result.recipe["versi"] == 2
    assert not any("stroke-only" in w for w in result.warnings)
    assert not any("halaman.pertama: content reaches" in w for w in result.warnings)
    _valid_and_renders(tmp_path, result)


def test_latar_dulu_keeps_the_rest_in_order():
    a, b = {"tipe": "teks", "isi": "a"}, {"tipe": "garis"}
    fill = {"tipe": "kotak", "isi_warna": "#eeeeee"}
    assert graphics.latar_dulu([a, fill, b]) == [fill, a, b]


# ---------- W1. heavy rules ----------

def test_a_heavy_rule_carries_its_thickness():
    rule = {"op": "rule", "x": 34.0, "y": 25.0, "w": 527.0, "h": 3.0, "width": 3.0, "dir": "h"}
    assert graphics.garis(rule, warnings=[])["tebal"] == 1.06
    assert graphics.garis(dict(rule, h=1.5, width=1.5), warnings=[])["tebal"] == 0.53
    assert "tebal" not in graphics.garis(dict(rule, h=0.5, width=0.57), warnings=[])
    warnings = []
    assert graphics.garis(dict(rule, h=8.0, width=8.0), warnings=warnings)["tebal"] == 2.0
    assert "garis.tebal maximum" in warnings[0]


def test_the_masthead_rules_keep_their_thickness_in_the_recipe(tmp_path):
    result = _build(tmp_path, G.make_heavy_rules_pdf)
    tebal = sorted(e["tebal"] for e in result.recipe["halaman"]["pertama"] if e["tipe"] == "garis" and "tebal" in e)
    assert tebal == [0.53, 1.06]
    assert not any("recipe v1 has no line width" in w for w in result.warnings)
    _valid_and_renders(tmp_path, result)


# ---------- versi: the twin of fiturV2 ----------

def test_fitur_v2_names_the_w1_fields():
    recipe = {"halaman": {"pertama": [{"tipe": "kotak", "isi_warna": "#fbe4d5", "tepi": False},
                                      {"tipe": "garis", "tebal": 1.06}, {"tipe": "kotak"}, {"tipe": "garis"}]},
              "penutup": {"elemen": [{"tipe": "grup", "elemen": [{"tipe": "kotak", "isi_warna": "#eeeeee"}]}]}}
    assert versi.fitur_v2(recipe) == ["halaman.pertama[0].isi_warna", "halaman.pertama[0].tepi",
                                      "halaman.pertama[1].tebal", "penutup.elemen[0].elemen[0].isi_warna"]


def test_a_stroked_open_bracket_is_not_a_box_but_a_fill_only_one_is():
    open_pts = FRAME[:4]
    ops = [("m", open_pts[0]), ("l", open_pts[1]), ("l", open_pts[2]), ("l", open_pts[3])]
    assert ingest_graphics.closed_box(_curve(open_pts, ops=ops, stroke=True)) is None
    assert ingest_graphics.closed_box(_curve(open_pts, ops=ops, fill=True, stroke=False)) == [100.0, 50.0, 200.0, 150.0]


def test_an_identical_kotak_painted_twice_is_written_once():
    box = {"op": "box", "x": 28.35, "y": 56.69, "w": 283.46, "h": 28.35, "width": 0.0, "stroke": False,
           "fill": "#eeeeee"}
    assert len(graphics.elements([box, dict(box), dict(box, fill="#dddddd")], warnings=[])) == 2


def test_a_full_page_box_has_no_negative_zero():
    box = {"op": "box", "x": -0.01, "y": -0.02, "w": 595.28, "h": 841.89, "width": 0.0, "stroke": False,
           "fill": "#fbe4d5"}
    element = graphics.kotak(box, warnings=[])
    assert str(element["x"]) == "0.0" and str(element["y"]) == "0.0"


def test_a_filled_kotak_in_penutup_comes_before_the_text_on_it():
    from dockit.codegen.spec import penutup
    text = {"tipe": "teks", "x": 20.0, "y": 100.0, "isi": "a", "ukuran": 10}
    fill = {"tipe": "kotak", "x": 10.0, "y": 98.0, "w": 100.0, "h": 10.0, "isi_warna": "#eeeeee", "tepi": False}
    result = penutup._compose([text, fill], 90.0, warnings=[])
    assert [e["tipe"] for e in result["elemen"]] == ["kotak", "teks"]


# ---------- W2. images -> gambar slots ----------

def test_each_image_becomes_a_slot_by_its_role_and_never_carries_the_image(tmp_path):
    result = _build(tmp_path, G.make_image_roles_pdf)
    slots = {e["sumber"]: e for e in _walk_all(result.recipe) if e["tipe"] == "gambar"}
    assert sorted(slots) == ["foto_mahasiswa", "logo_institusi", "ttd:kaprodi"]
    assert {k: (e["x"], e["w"], e["h"]) for k, e in slots.items()} == {
        "logo_institusi": (95.0, 20.0, 20.0), "foto_mahasiswa": (112.0, 30.0, 40.0), "ttd:kaprodi": (120.0, 40.0, 15.0)}
    assert set(slots["logo_institusi"]) == {"tipe", "id", "x", "y", "w", "h", "sumber"}
    text = json.dumps(result.recipe)
    assert ".png" not in text and "images/" not in text and "base64" not in text
    assert sorted(s["sumber"] for s in result.stats["gambar"]) == sorted(slots)
    assert all(s["gambar"].startswith("p0001_i") and s["gambar"].endswith(".png") for s in result.stats["gambar"])
    assert sum("peran tidak dikenali" in w for w in result.warnings) == 1      # the small square
    assert result.recipe["versi"] == 2
    _valid_and_renders(tmp_path, result)


def test_without_a_signature_block_around_it_a_wide_scan_is_no_slot(tmp_path):
    result = _build(tmp_path, G.make_image_roles_pdf, signature=False)
    assert sorted(e["sumber"] for e in _walk_all(result.recipe) if e["tipe"] == "gambar") == [
        "foto_mahasiswa", "logo_institusi"]


@pytest.mark.parametrize("jabatan, key", [
    ("Dekan,", "dekan"), ("Ketua Program Studi", "kaprodi"), ("Koordinator Prodi", "kaprodi"),
    ("Rektor", "rektor"), ("Ketua", "ketua"), ("Ketua STIKES Contoh", "ketua"), ("Wakil Ketua I", "pembantu1"),
    ("Pembantu Rektor 1", "pembantu1"), ("Wakil Dekan I", None), ("Wakil Rektor II", None),
    ("Kepala Bagian Akademik", None), ("", None),
])
def test_the_jabatan_names_one_official_or_none(jabatan, key):
    assert gambar.jabatan_key(jabatan) == key


@pytest.mark.parametrize("box, page_h, sumber", [
    ((95, 2, 20, 20), 297, "logo_institusi"),        # T1674 / tes3: top centre, 20mm
    ((12, 15, 16.3, 20), 330, "logo_institusi"),     # example4: 16x20mm, top left
    ((144, 155, 30, 30), 210, None),                 # holdout10: square, but nothing says it is a photo
    ((73, 54, 23.2, 30.7), 297, None),               # holdout14: 3:4 at 18%, same
    ((150, 100, 8, 8), 297, None),                   # too small for a photo
    ((10, 100, 60, 60), 297, None),                  # too big for a photo
    ((10, 100, 40, 15), 297, None),                  # a wide scan with no ttd block
])
def test_roles_from_geometry(box, page_h, sumber):
    x, y, w, h = (v * PT for v in box)
    assert gambar.role({"x": x, "y": y, "w": w, "h": h}, page_h_pt=page_h * PT, signatures=[]) == sumber


def _op(x, y, w, h):
    return {"x": x * PT, "y": y * PT, "w": w * PT, "h": h * PT, "name": "i.png"}


def _role(op, **kw):
    return gambar.role(op, page_h_pt=297 * PT, signatures=kw.pop("signatures", []), **kw)


TTD = {"x": 120.0, "y": 200.0, "w": 60.0, "jabatan": "Dekan"}
FRAME_BOX = {"op": "box", "x": 158 * PT, "y": 28 * PT, "w": 34 * PT, "h": 44 * PT}


def test_a_photo_needs_a_frame_a_label_or_the_biodata():
    photo = _op(160, 30, 30, 40)
    assert _role(photo) is None
    assert _role(photo, frames=[FRAME_BOX]) == "foto_mahasiswa"
    assert _role(photo, runs=[{"text": "Pas Foto 3x4", "x": 150 * PT, "y": 72 * PT}]) == "foto_mahasiswa"
    assert _role(photo, runs=[{"text": "Nama", "x": 150 * PT, "y": 72 * PT}]) is None
    assert _role(photo, biodata=(20.0, 60.0), runs=_rows(130, 140)) == "foto_mahasiswa"      # beside, level
    assert _role(photo, biodata=(100.0, 130.0), runs=_rows(130, 140)) is None


def test_a_stamp_in_the_ttd_block_or_a_qr_in_the_penutup_is_no_photo():
    stamp = _op(130, 205, 35, 35)
    assert _role(stamp, signatures=[TTD], frames=[dict(FRAME_BOX, x=125 * PT, y=200 * PT, w=50 * PT, h=50 * PT)],
                 biodata=(190.0, 260.0)) is None
    qr = _op(20, 230, 22, 22)
    assert _role(qr, frames=[dict(FRAME_BOX, x=18 * PT, y=228 * PT, w=26 * PT, h=26 * PT)], closing=True) is None


def test_at_most_one_logo_and_one_photo_per_page_and_a_portrait_is_no_logo():
    small, big = _op(10, 5, 15, 15), _op(90, 5, 22, 22)
    kept, dropped = gambar.choose([(small, "logo_institusi"), (big, "logo_institusi")], [])
    assert kept == [(big, "logo_institusi")] and dropped == [(small, "logo_institusi")]
    a, b = _op(10, 5, 20, 20), _op(150, 5, 20, 20)
    kept, _ = gambar.choose([(a, "logo_institusi"), (b, "logo_institusi")],
                            [{"x": 160 * PT, "y": 8 * PT}])
    assert kept == [(b, "logo_institusi")]
    kept, dropped = gambar.choose([(_op(1, 30, 30, 40), "foto_mahasiswa"), (_op(50, 30, 30, 40), "foto_mahasiswa")], [])
    assert len(kept) == 1 and len(dropped) == 1
    assert _role(_op(95, 2, 24, 32)) is None            # 3:4 in the kop band: not a logo


@pytest.mark.parametrize("jabatan, key", [
    ("Ketua Yayasan", None), ("Senat Universitas", None), ("Rektor dan Dekan", None),
    ("Dekan Fakultas Ekonomi", "dekan"), ("Wakil Ketua I", "pembantu1"), ("Ketua Program Studi", "kaprodi"),
])
def test_jabatan_key_refuses_a_second_match_or_an_outside_body(jabatan, key):
    assert gambar.jabatan_key(jabatan) == key


def test_the_recipe_holds_at_most_twenty_gambar(tmp_path, monkeypatch):
    monkeypatch.setattr(gambar, "MAKS_GAMBAR", 0)
    result = _build(tmp_path, G.make_image_roles_pdf)
    assert not [e for e in _walk_all(result.recipe) if e["tipe"] == "gambar"]
    assert any("melebihi batas" in w for w in result.warnings)


def test_fitur_v2_names_every_gambar():
    recipe = {"halaman": {"pertama": [{"tipe": "gambar", "sumber": "logo_institusi"}]},
              "penutup": {"elemen": [{"tipe": "grup", "elemen": [{"tipe": "gambar", "sumber": "ttd:dekan"}]}]}}
    assert versi.fitur_v2(recipe) == ["halaman.pertama[0]", "penutup.elemen[0].elemen[0]"]


def _walk_all(recipe):
    from dockit.codegen.spec import _recipe_elements
    return list(_recipe_elements(recipe))


def test_only_a_tight_frame_counts_not_a_page_border():
    qr = _op(100, 100, 22, 22)
    border = {"op": "box", "x": 10 * PT, "y": 10 * PT, "w": 190 * PT, "h": 277 * PT}
    assert _role(_op(100, 100, 30, 40), frames=[border]) is None
    assert _role(_op(100, 100, 30, 40), frames=[dict(border, x=98 * PT, y=98 * PT, w=34 * PT, h=44 * PT)]) \
        == "foto_mahasiswa"
    assert _role(qr, frames=[border]) is None


def _rows(*ends):
    """Biodata-like runs at y 30..80mm, each from x 12mm to `ends` mm (ink)."""
    return [{"text": "Nama", "x": 12 * PT, "y": (30 + 10 * i) * PT, "w": (e - 12) * PT} for i, e in enumerate(ends)]


def test_biodata_evidence_is_beside_level_and_near():
    bio, rows = (30.0, 80.0), _rows(130, 140, 135)
    assert _role(_op(160, 30, 30, 40), biodata=bio, runs=rows) == "foto_mahasiswa"
    assert _role(_op(190, 40, 20, 20), biodata=bio, runs=rows) is None        # 70mm past the ink: far right
    assert _role(_op(160, 5, 30, 40), biodata=bio, runs=rows) is None          # top right, above the rows
    assert _role(_op(100, 30, 30, 40), biodata=bio, runs=rows) is None         # on top of the text
    assert _role(_op(160, 30, 30, 40), biodata=None, runs=rows) is None        # not the first table page


def test_a_stamp_on_a_page_without_a_table_needs_a_frame_or_a_label(tmp_path):
    stamp = _op(160, 30, 30, 40)
    assert _role(stamp, biodata=None) is None
    assert _role(stamp, frames=[FRAME_BOX]) == "foto_mahasiswa"


@pytest.mark.parametrize("text, near", [
    ("Foto", True), ("PAS FOTO 3x4", True), ("Photo", True), ("Foto copy KTP", False),
    ("fotokopi ijazah", False), ("Pas foto copy", False), ("Fotografer", False),
])
def test_the_label_is_a_whole_word_foto_and_not_a_copy(text, near):
    photo = _op(160, 30, 30, 40)
    assert (_role(photo, runs=[{"text": text, "x": 150 * PT, "y": 75 * PT}]) == "foto_mahasiswa") is near


def test_a_label_beyond_25mm_is_too_far():
    assert _role(_op(160, 30, 30, 40), runs=[{"text": "Foto", "x": 100 * PT, "y": 120 * PT}]) is None


@pytest.mark.parametrize("jabatan, key", [
    ("Dekan / Ketua Program Studi", None), ("Kaprodi / Dekan", None), ("Wakil Ketua I / Dekan", None),
    ("Wakil Rektor I dan Rektor", None), ("Wakil Rektor I", "pembantu1"),
])
def test_jabatan_with_two_officials_is_none(jabatan, key):
    assert gambar.jabatan_key(jabatan) == key


# ---------- W3. letter spacing ----------

def test_a_letter_spaced_title_keeps_its_spacing(tmp_path):
    result = _build(tmp_path, G.make_heavy_rules_pdf)
    lines = DocPack.open(tmp_path / "dp").page_lines(1)
    spaced = [run for line in lines for run in line["runs"] if "spasi" in run]
    assert [round(run["spasi"], 1) for run in spaced] == [1.5]
    title = [e for e in result.recipe["halaman"]["pertama"] if e.get("spasi_huruf")]
    assert len(title) == 1 and title[0]["tipe"] == "teks" and title[0]["spasi_huruf"] == 1.5
    assert title[0]["isi"] == "UNIVERSITAS CONTOH"      # one-glyph words joined back
    _valid_and_renders(tmp_path, result)


def test_ordinary_type_carries_no_spacing(tmp_path):
    from tests.spec_fixtures import make_mini_transkrip_pdf
    _build(tmp_path, make_mini_transkrip_pdf)
    lines = DocPack.open(tmp_path / "dp").page_lines(1)
    assert not any("spasi" in run for line in lines for run in line["runs"])


# ---------- W3. a numbered legend: justified, hanging indent ----------

def test_the_numbered_legend_is_one_justified_teks_multi_with_its_hanging_indent(tmp_path):
    result = _build(tmp_path, G.make_hanging_legend_pdf)
    multi = [e for e in result.recipe["halaman"]["pertama"] if e["tipe"] == "teks_multi"]
    assert len(multi) == 1
    legend = multi[0]
    assert (legend["align"], legend["inden_gantung"], legend["h"]) == ("J", 4.0, 3.0)
    assert legend["isi"] == "\n".join(G.LEGEND)
    assert abs(legend["x"] - 11.0) <= 0.1 and abs(legend["w"] - 122.0) <= 0.2
    assert not any(e["tipe"] == "teks" and e["isi"].startswith(("1.", "2.", "3.")) for e in result.recipe["halaman"]["pertama"])
    assert result.recipe["versi"] == 2
    _valid_and_renders(tmp_path, result)


def test_a_legend_without_a_hanging_indent_stays_teks_per_line(tmp_path):
    result = _build(tmp_path, G.make_hanging_legend_pdf, indent=0.0)
    assert not any(e["tipe"] == "teks_multi" for e in result.recipe["halaman"]["pertama"])


def _line(x0, x1, baseline, text, *, size=7.0):
    return {"runs": [{"text": text}], "face": ("helvetica", "", size, None), "text": text, "x0": x0, "x1": x1,
            "baseline": baseline, "mark": bool(paragraf.LIST_MARK.match(text.split(" ")[0]))}


def test_a_group_that_would_wrap_otherwise_is_not_built():
    items = [[_line(34.0, 374.0, 100.0, "1. kata"), _line(45.3, 374.0, 108.5, "lain")]]
    assert paragraf._wraps_back(items, 34.0, 374.0, 11.3, 7.0) is False     # "1. kata lain" is one line in 340pt
    assert paragraf._wrap_size(items, 34.0, 374.0, 11.3) is None           # at any size up to 1.25 x


def test_a_wider_source_face_is_matched_by_a_larger_size():
    """A source line broke where Helvetica at the run's size would not: the
    smallest size (0.1pt steps) that breaks it there is used."""
    first = "1. " + " ".join(["kata"] * 12)
    room = fit.width(first + " kata", "helvetica", "", 7.0) + 0.5    # at 7.0pt the item is ONE line
    items = [[_line(0.0, room, 100.0, first), _line(11.3, room, 108.5, "kata")]]
    assert paragraf._wraps_back(items, 0.0, room, 11.3, 7.0) is False
    size = paragraf._wrap_size(items, 0.0, room, 11.3)
    assert size is not None and 7.0 < size <= 7.2
    assert paragraf._wraps_back(items, 0.0, room, 11.3, size)


def test_fitur_v2_names_the_w3_fields():
    recipe = {"halaman": {"pertama": [{"tipe": "teks", "spasi_huruf": 1.5, "isi": "x"},
                                      {"tipe": "teks_multi", "align": "J", "inden_gantung": 4.0, "isi": "x"},
                                      {"tipe": "teks_multi", "align": "C", "isi": "x"}]}}
    assert versi.fitur_v2(recipe) == ["halaman.pertama[0].spasi_huruf", "halaman.pertama[1].align",
                                      "halaman.pertama[1].inden_gantung"]


# ---------- W3. what the SIAKAD engine refuses is never emitted ----------

def _spaced_run(style):
    return {"text": "ABC", "x": 30.0, "y": 50.0, "w": 80.0, "h": 10.0, "size": 12.0, "family": "helvetica",
            "style": style, "baseline": 58.0, "spasi": 1.5, "spasi_text": "ABC", "spasi_size": 12.0}


def test_letter_spacing_is_left_out_of_an_underlined_text():
    from dockit.codegen.spec import text
    warnings = []
    plain = text.teks(_spaced_run(""), warnings=warnings)
    assert plain["spasi_huruf"] == 1.5 and warnings == []
    for style in ("U", "BU"):
        warnings = []
        element = text.teks(_spaced_run(style), warnings=warnings)
        assert "spasi_huruf" not in element and any("garis bawah" in w for w in warnings)


def test_a_hanging_indent_must_leave_room_for_the_text():
    assert paragraf.hang_fits(4.0, 120.0)
    assert not paragraf.hang_fits(14.0, 16.0)
    assert not paragraf.hang_fits(10.0, 12.0)
    assert paragraf.hang_fits(9.9, 12.0)


# ---------- W3 hardening ----------

def _glyphs(xs, width=5.0):
    chars = [{"text": "a", "x0": x, "x1": x + width, "top": 10.0, "bottom": 20.0} for x in xs]
    words = [{"x0": xs[0], "x1": xs[-1] + width, "top": 10.0, "bottom": 20.0}]
    return words, chars


def test_only_steady_gaps_are_letter_spacing():
    from dockit.ingest import textlayer
    steady = [i * 6.5 for i in range(8)]                        # 1.5pt between glyphs
    assert textlayer._char_spacing(*_glyphs(steady)) == 1.5
    column = [0.0, 5.0, 10.0, 15.0, 20.0, 60.0, 65.0, 70.0]    # one wide column gap among 0pt ones
    assert textlayer._char_spacing(*_glyphs(column)) is None
    ragged = [0.0, 7.0, 16.0, 22.0, 33.0, 38.0, 52.0, 58.0]     # every gap different
    assert textlayer._char_spacing(*_glyphs(ragged)) is None


def test_a_spacing_over_the_engine_range_is_dropped_not_clamped():
    from dockit.codegen.spec import text
    warnings = []
    element = text.teks(dict(_spaced_run(""), spasi=17.35), warnings=warnings)
    assert "spasi_huruf" not in element and any("melebihi batas" in w for w in warnings)
    assert text.teks(_spaced_run(""), warnings=[])["spasi_huruf"] == 1.5


def test_spaced_size_fits_the_ink_and_the_trailing_tc():
    from dockit.codegen import ops
    free = ops.spaced_size("ABC", "helvetica", "", 12.0, 1.0, 400.0)
    assert free == 12.0
    assert ops.spaced_size("ABC", "helvetica", "", 12.0, 1.0, 400.0, ink=20.0) < 12.0
    assert ops.spaced_size("ABC", "helvetica", "", 12.0, 1.0, 400.0, ink=400.0) == 12.0
