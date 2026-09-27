import json

from pypdf import PdfReader

from dockit.cli import main
from dockit.codegen import common, spec
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests import spec_fixtures
from tests.spec_helpers import render, validate


def _pack(tmp_path, pdf):
    ingest(pdf, tmp_path / "dp")
    return DocPack.open(tmp_path / "dp")


def _write(tmp_path, result):
    recipe, data = tmp_path / "resep.json", tmp_path / "data.json"
    recipe.write_text(json.dumps(result.recipe, ensure_ascii=False), encoding="utf-8")
    data.write_text(json.dumps(result.sample, ensure_ascii=False), encoding="utf-8")
    return recipe, data


def _all_elements(recipe):
    """Every element of the recipe, `grup` children included."""
    def walk(elements):
        for element in elements:
            yield element
            if element["tipe"] == "grup":
                yield from walk(element["elemen"])
    yield from walk(recipe["halaman"]["pertama"])
    yield from walk(recipe["halaman"].get("lanjutan", []))
    for extra in recipe["halaman"].get("tambahan", []):
        yield from walk(extra["elemen"])
    yield from walk((recipe.get("penutup") or {}).get("elemen", []))


def _ids(recipe):
    return [e["id"] for e in _all_elements(recipe) if "id" in e]


def test_a_transcript_becomes_a_recipe_with_its_components(tmp_path):
    result = spec.build(_pack(tmp_path, spec_fixtures.make_mini_transkrip_pdf(tmp_path / "t.pdf")))
    recipe = result.recipe
    assert recipe["versi"] == 1 and recipe["kop"] == "preprinted"
    assert recipe["kertas"] == {"ukuran": [210.0, 297.0], "orientasi": "P",
                                "margin": [10.0, 10.0, 10.0]}
    assert recipe["font_default"] == ["Arial", "", 9.0]
    assert [e["tipe"] for e in recipe["halaman"]["pertama"]] == ["teks", "biodata"]
    assert recipe["halaman"]["lanjutan"] == []
    assert recipe["tabel_mk"]["komponen"] == "tabel_mk@1"
    assert [e["tipe"] for e in recipe["penutup"]["elemen"]] == ["ttd"]
    assert "bagian_atas" not in recipe["penutup"]
    assert result.stats == {"target": "spec", "pages": 1,
                            "elements": {"biodata": 1, "tabel_mk": 1, "teks": 1, "ttd": 1},
                            "urutan_halaman": [1]}
    assert len(result.sample["content"]) == 4
    assert validate(_write(tmp_path, result)[0]).stdout == "VALID\n"


def test_landscape_recipe_validates_and_renders_landscape(tmp_path):
    """Review Focus 1: FPDF swaps width/height for 'L'; ukuran stays
    (short, long) and the engine's paper check must accept it."""
    pdf = spec_fixtures.make_mini_transkrip_pdf(tmp_path / "t.pdf", orientation="L")
    result = spec.build(_pack(tmp_path, pdf))
    assert result.recipe["kertas"]["ukuran"] == [210.0, 297.0]
    assert result.recipe["kertas"]["orientasi"] == "L"
    recipe, data = _write(tmp_path, result)
    assert validate(recipe).returncode == 0
    assert render(recipe, data, tmp_path / "out.pdf") == 0
    box = PdfReader(str(tmp_path / "out.pdf")).pages[0].mediabox
    assert float(box.width) > float(box.height)


def test_a_document_without_a_table_keeps_page_one_as_text(tmp_path):
    """Review Focus 3: no tabel_mk, no penutup -- and the prose ingest read as
    a stream table is not dropped as 'inside a table'. F4b amendment B5:
    page 2 is no longer skipped; it is halaman.tambahan[0] (recipe v2)."""
    result = spec.build(_pack(tmp_path, spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf")))
    assert "tabel_mk" not in result.recipe and "penutup" not in result.recipe
    assert len(result.recipe["halaman"]["pertama"]) == 6
    assert result.recipe["versi"] == 2
    assert [len(t["elemen"]) for t in result.recipe["halaman"]["tambahan"]] == [6]
    assert result.stats["urutan_halaman"] == [1, 2]
    assert not any("page 2: skipped" in w for w in result.warnings)
    assert not any("inside the table band" in w for w in result.warnings)
    assert result.sample == {"content": []}
    assert validate(_write(tmp_path, result)[0]).returncode == 0


def test_a_multi_page_transcript_validates_renders_and_keeps_its_running_header(tmp_path):
    """Controller note: end to end on a three-page table -- page-1 head,
    a continuation header repeated on pages 2 and 3 (the page number on
    its line is never a header, and says so), ttd under the table
    on the last page; ids unique across the whole recipe."""
    pdf = spec_fixtures.make_multi_page_transkrip_pdf(tmp_path / "t.pdf")
    result = spec.build(_pack(tmp_path, pdf))
    recipe = result.recipe
    assert [e["tipe"] for e in recipe["halaman"]["pertama"]] == ["teks", "biodata"]
    # F4b amendment B1: the page number repeats on pages 2 and 3 as {halaman}
    assert [e["isi"] for e in recipe["halaman"]["lanjutan"]] == ["Halaman {halaman}",
                                                                 "Transkrip Akademik - lanjutan"]
    assert recipe["versi"] == 2
    assert [e["tipe"] for e in recipe["penutup"]["elemen"]] == ["ttd"]
    assert result.stats["pages"] == 3
    assert result.stats["elements"] == {"biodata": 1, "tabel_mk": 1, "teks": 3, "ttd": 1}
    assert len(result.sample["content"]) == 62
    ids = _ids(recipe)
    assert len(ids) == len(set(ids)), ids
    recipe_path, data_path = _write(tmp_path, result)
    checked = validate(recipe_path)
    assert checked.stdout == "VALID\n", checked.stdout
    assert render(recipe_path, data_path, tmp_path / "out.pdf") == 0
    assert len(PdfReader(str(tmp_path / "out.pdf")).pages) == 3


def test_content_after_the_tables_last_page_is_its_penutup_on_a_page_of_its_own(tmp_path):
    """F4b amendment B4: the page after the table's last page is the penutup
    the source spilled -- drawn on a new page (jarak keeps it off the table
    page), rendered as the source's four pages."""
    pdf = spec_fixtures.make_multi_page_transkrip_pdf(tmp_path / "t.pdf", ttd_on_own_page=True)
    result = spec.build(_pack(tmp_path, pdf))
    assert [e["tipe"] for e in result.recipe["penutup"]["elemen"]] == ["ttd"]
    assert result.recipe["penutup"]["elemen"][0]["y"] == 0.0
    assert result.stats["urutan_halaman"] == [1, 2, 3, 4]
    assert "penutup: seluruhnya di halaman berikut sumber; mulai di y_lanjutan (B4)" in result.warnings
    recipe_path, data_path = _write(tmp_path, result)
    assert validate(recipe_path).stdout == "VALID\n"
    assert render(recipe_path, data_path, tmp_path / "out.pdf") == 0
    assert len(PdfReader(str(tmp_path / "out.pdf")).pages) == 4


def test_colliding_ids_are_suffixed_with_a_warning():
    warnings = []
    recipe = {"halaman": {"pertama": [{"tipe": "teks", "id": "a", "x": 0, "isi": "x"}],
                          "lanjutan": [{"tipe": "teks", "id": "a", "x": 0, "isi": "y"}]},
              "penutup": {"elemen": [{"tipe": "grup", "id": "g", "elemen": [
                  {"tipe": "teks", "id": "a", "x": 0, "isi": "z"}]}]}}
    spec._unique_ids(recipe, warnings=warnings)
    assert _ids(recipe) == ["a", "a_2", "g", "a_3"]
    assert sum("id 'a' already used" in w for w in warnings) == 2


def test_graphics_off_the_paper_are_clamped_with_a_warning():
    warnings = []
    garis = spec._on_paper({"tipe": "garis", "x1": -1.0, "y1": 5.0, "x2": 215.0, "y2": 5.0},
                           210.0, 297.0, warnings=warnings)
    assert (garis["x1"], garis["x2"]) == (0.0, 210.0)
    kotak = spec._on_paper({"tipe": "kotak", "x": 200.0, "y": 290.0, "w": 20.0, "h": 400.0},
                           210.0, 297.0, warnings=warnings)
    assert kotak["h"] == 297.0
    assert len(warnings) == 2 and all("off the paper" in w for w in warnings)
    assert spec._on_paper({"tipe": "garis", "x1": 1.0, "y1": 1.0, "x2": 2.0, "y2": 1.0},
                          210.0, 297.0, warnings=warnings) is not None
    assert len(warnings) == 2


def test_cli_writes_recipe_and_sample_and_points_at_the_validator(tmp_path, capsys):
    pdf = spec_fixtures.make_mini_transkrip_pdf(tmp_path / "t.pdf")
    ingest(pdf, tmp_path / "dp")
    out, data = tmp_path / "out" / "resep.json", tmp_path / "out" / "data.json"
    code = main(["codegen", str(tmp_path / "dp"), "--target", "spec", "-o", str(out),
                 "--sample-data", str(data)])
    receipt = json.loads(capsys.readouterr().out)
    assert code == 0 and receipt["ok"] is True and receipt["cmd"] == "codegen"
    assert receipt["out"] == [str(out), str(data)]
    assert receipt["stats"]["target"] == "spec"
    assert receipt["next"] == f"php devtools/rep-harness/spec-validate.php {out.resolve()}"
    assert json.loads(out.read_text())["versi"] == 1
    assert len(json.loads(data.read_text())["content"]) == 4


def test_cli_warns_that_mode_is_ignored_for_spec(tmp_path, capsys):
    ingest(spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    out = tmp_path / "resep.json"
    code = main(["codegen", str(tmp_path / "dp"), "--target", "spec", "--mode", "absolute",
                 "-o", str(out)])
    receipt = json.loads(capsys.readouterr().out)
    assert code == 0 and receipt["warnings"][0].startswith("--mode absolute ignored")


def test_cli_refuses_php_only_flags_for_spec(tmp_path, capsys):
    ingest(spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    code = main(["codegen", str(tmp_path / "dp"), "--target", "spec", "--verify"])
    receipt = json.loads(capsys.readouterr().out)
    assert code != 0 and receipt["error"]["code"] == "BAD_INPUT"
    assert "--verify" in receipt["error"]["message"]


def test_php_targets_still_require_out(tmp_path, capsys):
    ingest(spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    code = main(["codegen", str(tmp_path / "dp"), "--target", "fpdf"])
    receipt = json.loads(capsys.readouterr().out)
    assert code != 0 and receipt["error"]["code"] == "BAD_INPUT"


def test_php_targets_refuse_sample_data(tmp_path, capsys):
    ingest(spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    code = main(["codegen", str(tmp_path / "dp"), "--target", "fpdf", "-o",
                 str(tmp_path / "o.php"), "--sample-data", str(tmp_path / "d.json")])
    receipt = json.loads(capsys.readouterr().out)
    assert code != 0 and "--sample-data" in receipt["error"]["message"]


def test_run_ops_carry_their_ink_width_beside_the_room(tmp_path):
    """Review T7 #3: on page 2 the header run's `w` reaches the page
    number (room); `ink_w` is the header's own type, the same on both pages."""
    pack = _pack(tmp_path, spec_fixtures.make_multi_page_transkrip_pdf(tmp_path / "t.pdf"))
    ir = common.build_ir(pack, mode="template")
    header = {page["n"]: next(op for op in page["ops"] if op["op"] == "run"
                              and op["text"] == "Transkrip Akademik - lanjutan")
              for page in ir["pages"][1:]}
    assert header[2]["w"] > header[2]["ink_w"]
    assert abs(header[2]["ink_w"] - header[3]["ink_w"]) < 0.5
    for page in ir["pages"]:
        for op in page["ops"]:
            if op["op"] == "run":
                assert 0 < op["ink_w"] <= op["w"] + 0.01


# ---------- fix round 1 (Task 7 review) ----------

def _multi(tmp_path, **kwargs):
    return _pack(tmp_path, spec_fixtures.make_multi_page_transkrip_pdf(tmp_path / "t.pdf",
                                                                        **kwargs))


def test_pages_subset_keeps_the_table_and_says_what_is_left_out(tmp_path):
    """Review #1: `eligible` must come from the whole document, and a
    penutup must not be built from a last table page that is not selected."""
    result = spec.build(_multi(tmp_path), pages=[1, 2])
    assert result.recipe["tabel_mk"]["komponen"] == "tabel_mk@1"
    assert any("--pages leaves out table page(s) [3]" in w for w in result.warnings)
    assert "penutup" not in result.recipe
    assert any("penutup: the table's last page (3) is not selected" in w
               for w in result.warnings)
    assert validate(_write(tmp_path, result)[0]).stdout == "VALID\n"


def test_a_repeat_is_matched_without_its_room_width_or_float_noise():
    """Review #2: the same header drawn with a different `w` (room) and
    y 0.1mm apart on pages 2 and 3 is one repeat."""
    warnings = []
    two = {"tipe": "teks", "id": "p2_l1_r1", "x": 11.9, "y": 11.4, "w": 160.0, "h": 3.7,
           "font": ["Arial", "", 9.0], "isi": "Kepala"}
    three = dict(two, id="p3_l1_r1", x=12.0, y=11.5, w=43.0)
    assert spec._lanjutan([(2, two), (3, three)], [2, 3], warnings) == [two]
    assert warnings == []


def test_page_numbers_become_the_halaman_placeholder_in_halaman_lanjutan(tmp_path):
    """Review #4 (ruling), F4b amendment B1: on a two-page transcript the only
    continuation page's header is kept (with its warning), and its page
    number is now {halaman} (recipe v2), never the literal "Halaman 2"."""
    result = spec.build(_multi(tmp_path, continuation_pages=1))
    assert [e["isi"] for e in result.recipe["halaman"]["lanjutan"]] == [
        "Halaman {halaman}", "Transkrip Akademik - lanjutan"]
    assert result.recipe["versi"] == 2
    assert any("taken from the only continuation page" in w for w in result.warnings)
    assert validate(_write(tmp_path, result)[0]).stdout == "VALID\n"


def test_page_number_shapes():
    for value in ("Halaman 2", "hal. 3", "Hal 4", "Page 5", "2 dari 7", "3 of 9"):
        assert spec._page_number(value), value
    for value in ("Transkrip Akademik", "Semester 2", "Halaman Pengesahan"):
        assert not spec._page_number(value), value


def test_biodata_is_read_on_the_tables_first_page_after_a_cover(tmp_path):
    """Review #5: a cover page before the table -- biodata still found."""
    result = spec.build(_multi(tmp_path, cover=True))
    assert [e["tipe"] for e in result.recipe["halaman"]["pertama"]] == ["teks", "biodata"]
    assert any("page 1: halaman.awal[0]" in w for w in result.warnings)


def test_halaman_pertama_reaching_under_the_table_top_is_warned():
    """Review #6."""
    warnings = []
    pertama = [{"tipe": "teks", "x": 10.0, "y": 50.0, "h": 3.7, "isi": "x"},
               {"tipe": "biodata", "id": "biodata_1", "w_isi": 40.0,
                "baris": [{"y": 52.0, "label": "A", "isi": "B", "label_en": "C"}]}]
    spec._check_overlap(pertama, 55.0, "halaman.pertama", "tabel_mk.y_pertama", warnings)
    assert warnings == ["halaman.pertama: content reaches 59.4mm, under "
                        "tabel_mk.y_pertama 55.0mm (overlap)"]
    warnings.clear()
    spec._check_overlap(pertama, 60.0, "halaman.pertama", "tabel_mk.y_pertama", warnings)
    assert warnings == []


def test_a_grup_over_the_list_limit_fails_instead_of_being_cut():
    """Review #8, F4b §3.6: the validator's 200-item limit holds for every
    list, grup children included -- and going over it is an error, never
    a silent cut (this test replaced "grup children are capped too")."""
    child = {"tipe": "teks", "x": 0.0, "isi": "x"}
    penutup = {"elemen": [{"tipe": "grup", "elemen": [dict(child) for _ in range(250)]}]}
    try:
        spec._cap_tree(penutup["elemen"], "penutup.elemen")
    except spec.DockitError as err:
        assert err.code == "TOO_MANY_ELEMENTS"
        assert err.message == "penutup.elemen[0].elemen: 250 elemen, melebihi batas resep 200"
    else:
        raise AssertionError("no DockitError")
    assert len(penutup["elemen"][0]["elemen"]) == 250


def test_lanjutan_warnings_say_where_the_repeat_is_missing():
    """Review #9: only on the reference page vs missing on it."""
    warnings = []
    head = {"tipe": "teks", "x": 12.0, "y": 11.5, "h": 3.7, "isi": "Kepala"}
    only_two = {"tipe": "teks", "x": 150.0, "y": 11.5, "h": 3.7, "isi": "Sekali"}
    three_four = {"tipe": "teks", "x": 150.0, "y": 16.0, "h": 3.7, "isi": "Tanpa dua"}
    items = [(2, head), (2, only_two), (3, head), (3, three_four), (4, head), (4, three_four)]
    assert spec._lanjutan(items, [2, 3, 4], warnings) == [head]
    assert any("'Sekali'" in w and "only on page 2" in w for w in warnings)
    assert sum("'Tanpa dua'" in w and "missing on page 2" in w for w in warnings) == 1


def test_band_and_non_final_page_drops_are_warned(tmp_path):
    result = spec.build(_multi(tmp_path, strays=True))
    assert any("page 1: teks 'Catatan samping' inside the table band; dropped" in w
               for w in result.warnings)
    assert any("page 1: teks 'Catatan kaki halaman pertama' under the table on a "
               "non-final table page; dropped" in w for w in result.warnings)


def test_footer_title_and_static_table_under_the_table(tmp_path):
    """A merged footer row becomes judul_ta; an unrecognised small table
    becomes garis + teks with table-prefixed ids, both in penutup."""
    result = spec.build(_pack(tmp_path, spec_fixtures.make_closing_extras_pdf(tmp_path / "t.pdf")))
    elements = result.recipe["penutup"]["elemen"]
    assert elements[0]["tipe"] == "judul_ta" and elements[0]["isi"] == "Analisis Contoh Data"
    assert elements[0]["label"] == "Judul Tugas Akhir :"
    group = elements[1]
    assert group["tipe"] == "grup"
    texts = [e for e in group["elemen"] if e["tipe"] == "teks"]
    assert [e["isi"] for e in texts] == ["Catatan", "Isi satu", "Nomor", "Isi dua"]
    assert all(e["id"].startswith("p0001_t02_") for e in texts)
    assert sum(e["tipe"] == "garis" for e in group["elemen"]) == 6
    assert any("not a recognised component; drawn as garis + teks" in w
               for w in result.warnings)
    recipe_path, data_path = _write(tmp_path, result)
    assert validate(recipe_path).stdout == "VALID\n"
    assert render(recipe_path, data_path, tmp_path / "out.pdf") == 0


def test_a_penutup_taller_than_a_fresh_page_is_warned():
    warnings = []
    tall = [{"tipe": "ttd", "y": 0.0}, {"tipe": "teks", "y": 270.0, "h": 3.7, "isi": "x"}]
    spec._check_penutup_fits(tall, 297.0, 25.0, warnings)
    assert warnings == ["penutup: 273.7mm tall, more than the 264.0mm a fresh page "
                        "holds; the engine may refuse it (PdfSpecOverflowException)"]
    warnings.clear()
    spec._check_penutup_fits(tall[:1], 297.0, 25.0, warnings)
    assert warnings == []


def test_cli_next_hint_names_the_recipe_by_its_absolute_path(tmp_path, capsys, monkeypatch):
    """Review #7: the hint is run from the SIAKAD checkout, not from here."""
    ingest(spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    monkeypatch.chdir(tmp_path)
    assert main(["codegen", "dp", "--target", "spec"]) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["next"] == ("php devtools/rep-harness/spec-validate.php "
                               f"{(tmp_path / 'resep.json').resolve()}")


# ---------- final review fix wave ----------

def _probe(**fields):
    return dict({"tipe": "teks", "h": 3.7, "font": ["Arial", "", 9.0], "isi": "Probe"}, **fields)


def test_elements_off_the_paper_are_clamped_or_dropped_in_every_part(tmp_path, monkeypatch):
    """Final review C1: the validator's probes -- teks x 250 on A4, y 300,
    a run wider than the page (w 678.6) -- plus a kotak past the right
    edge and a teks_ganda off it, in halaman.pertama and in penutup."""
    real_detect, real_ttd = spec.biodata.detect, spec.penutup.ttd_blocks

    def detect(runs, *, warnings, taken):
        found, consumed = real_detect(runs, warnings=warnings, taken=taken)
        return found + [
            _probe(id="probe_x", x=250.0, y=20.0),
            _probe(id="probe_y", x=20.0, y=300.0),
            _probe(id="probe_w", x=10.0, y=25.0, w=678.6),
            {"tipe": "kotak", "x": 200.0, "y": 30.0, "w": 20.0, "h": 5.0},
            {"tipe": "teks_ganda", "id": "probe_ganda", "x": 250.0, "y": 20.0, "h": 3.7,
             "potongan": [{"isi": "a"}, {"isi": "b", "font": ["Arial", "B", 9.0]}]},
        ], consumed

    def ttd_blocks(runs, *, warnings):
        out, consumed = real_ttd(runs, warnings=warnings)
        return out + [_probe(id="probe_penutup_w", x=100.0, y=out[0]["y"], w=678.6),
                      _probe(id="probe_penutup_x", x=260.0, y=out[0]["y"])], consumed

    monkeypatch.setattr(spec.biodata, "detect", detect)
    monkeypatch.setattr(spec.penutup, "ttd_blocks", ttd_blocks)
    pdf = spec_fixtures.make_mini_transkrip_pdf(tmp_path / "t.pdf")
    result = spec.build(_pack(tmp_path, pdf))
    by_id = {e["id"]: e for e in _all_elements(result.recipe) if "id" in e}
    for gone in ("probe_x", "probe_y", "probe_ganda", "probe_penutup_x"):
        assert gone not in by_id, gone
        assert any(gone in w and "entirely off the paper" in w for w in result.warnings), gone
    assert by_id["probe_w"]["w"] == 200.0          # x 10 + w <= 210
    assert by_id["probe_penutup_w"]["w"] == 110.0  # x 100 + w <= 210
    kotak = next(e for e in result.recipe["halaman"]["pertama"] if e["tipe"] == "kotak")
    assert (kotak["x"], kotak["w"]) == (200.0, 10.0)
    assert sum("off the paper, clamped" in w for w in result.warnings) == 3
    checked = validate(_write(tmp_path, result)[0])
    assert checked.stdout == "VALID\n", checked.stdout


def test_the_paper_pass_walks_grup_children_and_landscape_width():
    """C1: grup children are fitted too, against the page as oriented (a
    landscape A4 is 297 wide, 210 high); a grup left empty is dropped."""
    warnings = []
    recipe = {"kertas": {"ukuran": [210.0, 297.0], "orientasi": "L"},
              "halaman": {"pertama": [_probe(id="a", x=250.0, y=20.0, w=100.0)]},
              "penutup": {"jarak": 2.0, "elemen": [
                  {"tipe": "grup", "id": "g", "y": 0.0, "elemen": [
                      _probe(id="b", x=10.0, y=220.0),
                      {"tipe": "garis", "x1": 300.0, "y1": 5.0, "x2": 310.0, "y2": 5.0}]},
                  _probe(id="c", x=10.0, y=5.0)]}}
    spec._fit_paper(recipe, 297.0, 210.0, warnings=warnings)
    assert recipe["halaman"]["pertama"][0]["w"] == 47.0
    assert [e["id"] for e in recipe["penutup"]["elemen"]] == ["c"]
    assert any("'g'" in w and "empty" in w for w in warnings)


def test_pages_after_the_table_are_its_spilled_penutup_and_then_extra_pages(tmp_path):
    """Final review C2, replaced by F4b amendment B4/B5: nothing after the
    table's last page is dropped any more -- page 2 is the penutup's spilled
    part (a grup the engine moves to a new page), page 3 a halaman.tambahan."""
    pdf = spec_fixtures.make_table_then_dense_pages_pdf(tmp_path / "t.pdf")
    result = spec.build(_pack(tmp_path, pdf))
    penutup = result.recipe["penutup"]
    assert [e["tipe"] for e in penutup["elemen"]] == ["ttd", "grup"]
    assert penutup["bagian_atas"] == 1 and penutup["elemen"][1]["id"] == "penutup_lanjut"
    texts = [e.get("isi", "") for e in _all_elements(result.recipe)]
    assert "Baris isi nomor 40 halaman 2." in texts
    assert "Baris isi nomor 40 halaman 3." in [e.get("isi") for e in
                                               result.recipe["halaman"]["tambahan"][0]["elemen"]]
    assert result.stats["urutan_halaman"] == [1, 2, 3]
    assert not any("dibuang" in w and "halaman" in w for w in result.warnings)
    assert not any("PdfSpecOverflowException" in w for w in result.warnings)
    recipe_path, data_path = _write(tmp_path, result)
    checked = validate(recipe_path)
    assert checked.stdout == "VALID\n", checked.stdout
    assert render(recipe_path, data_path, tmp_path / "out.pdf") == 0


def test_a_paper_size_outside_the_recipe_range_is_bad_input(tmp_path):
    """Final review M5: the validator takes 50-1500mm per side."""
    pack = _pack(tmp_path, spec_fixtures.make_small_paper_pdf(tmp_path / "t.pdf"))
    try:
        spec.build(pack)
    except spec.DockitError as err:
        assert err.code == "BAD_INPUT"
        assert "50-1500" in err.message and "40.0" in err.message
    else:
        raise AssertionError("no DockitError")


def test_more_page_number_shapes():
    """Final review M7."""
    for value in ("Hal: 2", "- 2 -", "2/3", "Halaman ii", "page iv", "3", "(4)"):
        assert spec._page_number(value), value
    for value in ("Halaman ini", "Tahun 2030/2031", "Semester 2", "Halaman Pengesahan"):
        assert not spec._page_number(value), value


def test_cli_refuses_sample_data_on_the_recipe_path(tmp_path, capsys):
    """Final review M4: the sample would overwrite the recipe."""
    ingest(spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    out = tmp_path / "resep.json"
    code = main(["codegen", str(tmp_path / "dp"), "--target", "spec", "-o", str(out),
                 "--sample-data", str(tmp_path / "sub" / ".." / "resep.json")])
    receipt = json.loads(capsys.readouterr().out)
    assert code != 0 and receipt["error"]["code"] == "BAD_INPUT"
    assert "--sample-data" in receipt["error"]["message"]
    assert not out.exists()


def test_cli_writes_unencodable_text_replaced_with_a_warning(tmp_path, capsys, monkeypatch):
    """Final review M6: a lone surrogate reaching the writer is replaced
    and reported -- one receipt, no UNSUPPORTED traceback text."""
    ingest(spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    bad = spec.SpecResult(
        recipe={"versi": 1, "halaman": {"pertama": [_probe(x=1.0, isi="a\ud800b")]}},
        sample={"content": [{"nama": "\udcff"}]}, warnings=["teks 'a\ud800b' odd"],
        stats={"target": "spec"})
    monkeypatch.setattr(spec, "build", lambda pack, pages=None, jenis=None: bad)
    out, data = tmp_path / "resep.json", tmp_path / "data.json"
    code = main(["codegen", str(tmp_path / "dp"), "--target", "spec", "-o", str(out),
                 "--sample-data", str(data)])
    receipt = json.loads(capsys.readouterr().out)
    assert code == 0 and receipt["ok"] is True
    assert json.loads(out.read_text(encoding="utf-8"))["halaman"]["pertama"][0]["isi"] == "a?b"
    assert json.loads(data.read_text(encoding="utf-8")) == {"content": [{"nama": "?"}]}
    assert sum("not encodable" in w for w in receipt["warnings"]) == 2
    assert "teks 'a?b' odd" in receipt["warnings"]


# ---------- F4b: unruled tables, pages, penutup, limits ----------

def _f4b(tmp_path, maker, **kwargs):
    return spec.build(_pack(tmp_path, maker(tmp_path / "t.pdf")), jenis="transkrip", **kwargs)


def test_an_unruled_transcript_over_two_pages_validates_and_renders_both(tmp_path):
    """Shape A end to end: page 1 is halaman.pertama (never skipped for a
    page-2 legend), the chain continues on page 2, the signature beside the
    legend reaches the penutup, the running footer does not."""
    result = _f4b(tmp_path, spec_fixtures.make_unruled_two_page_transkrip_pdf)
    recipe = result.recipe
    assert [e["tipe"] for e in recipe["halaman"]["pertama"]] == ["teks", "biodata"]
    assert recipe["tabel_mk"]["y_lanjutan"] == 24.9
    tipes = [e["tipe"] for e in recipe["penutup"]["elemen"]]
    assert "ttd" in tipes
    assert not any(spec_fixtures.FOOTER_TEXT in (e.get("isi") or "") for e in _all_elements(recipe))
    assert ("page 2: footer/nomor halaman 'Dicetak dari sistem akademik contoh' bukan penutup; "
            "dibuang") in result.warnings
    assert result.stats["urutan_halaman"] == [1, 2]
    assert len(result.sample["content"]) == 45
    recipe_path, data_path = _write(tmp_path, result)
    assert validate(recipe_path).stdout == "VALID\n"
    assert render(recipe_path, data_path, tmp_path / "out.pdf") == 0
    assert len(PdfReader(str(tmp_path / "out.pdf")).pages) == 2


def test_without_jenis_an_unruled_table_is_not_read(tmp_path):
    """F4b §3.1: no --jenis, no run detector -- page 1 as loose teks, which
    for shape B is over the 200 limit: an error that says why, not a cut."""
    try:
        spec.build(_pack(tmp_path, spec_fixtures.make_unruled_two_block_pdf(tmp_path / "t.pdf")))
    except spec.DockitError as err:
        assert (err.code, err.hint) == ("TOO_MANY_ELEMENTS", spec.NO_TABLE_HINT)
    else:
        raise AssertionError("no DockitError")


def test_a_small_ruled_legend_never_becomes_tabel_mk(tmp_path):
    result = _f4b(tmp_path, spec_fixtures.make_ruled_legend_with_unruled_table_pdf)
    assert result.recipe["tabel_mk"]["isi"][1] == "kode"
    assert "table p0001_t01: header legenda (skala/predikat), bukan tabel_mk" in result.warnings
    assert len(result.sample["content"]) == 20


def test_two_unruled_blocks_become_two_tabel_mk_blocks(tmp_path):
    result = _f4b(tmp_path, spec_fixtures.make_unruled_two_block_pdf)
    assert len(result.recipe["tabel_mk"]["blok"]) == 2
    recipe_path, data_path = _write(tmp_path, result)
    assert validate(recipe_path).stdout == "VALID\n"
    assert render(recipe_path, data_path, tmp_path / "out.pdf") == 0


def test_run_text_inside_the_table_is_not_repeated_as_teks(tmp_path):
    result = _f4b(tmp_path, spec_fixtures.make_unruled_two_block_pdf)
    texts = [e.get("isi") for e in _all_elements(result.recipe)]
    assert "MK101" not in texts and "Mata Kuliah 01" not in texts


def test_content_beside_the_table_on_its_last_page_opens_the_penutup():
    """F4b §3.4 / §13.12: inside the table's y band but wholly outside its x
    range, on the last table page -- moved to the top of penutup, x kept."""
    warnings = []
    element = {"tipe": "teks", "id": "samping", "x": 150.0, "y": 60.0, "w": 30.0, "h": 3.7, "isi": "Catatan"}
    lifted = spec.graphics.shift(element, 60.0 - 50.0)
    assert (lifted["x"], lifted["y"]) == (150.0, 50.0)
    assert spec._x_range(element) == (150.0, 180.0)
    assert spec._x_range({"tipe": "garis", "x1": 30.0, "y1": 1, "x2": 10.0, "y2": 1}) == (10.0, 30.0)
    assert warnings == []


def test_a_cover_before_the_table_is_halaman_awal(tmp_path):
    """Owner decision 2026-09-27: a content page before the table is no longer
    `sebelum_tabel` (reported, left out) but halaman.awal (reproduced)."""
    result = spec.build(_multi(tmp_path, cover=True))
    assert "halaman_diabaikan" not in result.stats
    assert [e["isi"] for e in result.recipe["halaman"]["awal"][0]["elemen"]] == ["HALAMAN SAMPUL CONTOH"]
    assert result.recipe["versi"] == 2
    assert result.stats["urutan_halaman"] == [1, 2, 3, 4]
    assert not any("sebelum_tabel" in w for w in result.warnings)


def test_blank_and_copy_pages_are_left_out_and_named(tmp_path):
    """F4b §3.5 (shape B pages 2-4): the recipe is page 1 only."""
    result = _f4b(tmp_path, spec_fixtures.make_blank_and_copy_pages_pdf)
    assert result.stats["halaman_diabaikan"] == [
        {"halaman": 2, "alasan": "kosong"}, {"halaman": 3, "alasan": "salinan"},
        {"halaman": 4, "alasan": "kosong"}]
    assert "page 3: diabaikan (salinan; tidak masuk resep)" in result.warnings
    texts = [e.get("isi") or "" for e in _all_elements(result.recipe)]
    assert not any("ACADEMIC TRANSCRIPT" in t for t in texts)
    assert [e["tipe"] for e in result.recipe["penutup"]["elemen"]][-1] == "ttd"
    recipe_path, data_path = _write(tmp_path, result)
    assert validate(recipe_path).stdout == "VALID\n"
    assert render(recipe_path, data_path, tmp_path / "out.pdf") == 0
    assert len(PdfReader(str(tmp_path / "out.pdf")).pages) == 1


def test_a_document_that_reads_blank_everywhere_keeps_its_pages(tmp_path):
    """Nothing to ignore into: every page blank keeps F2's behaviour."""
    from fpdf import FPDF
    from tests.fixtures import _finish
    pdf = FPDF()
    for _ in range(2):
        pdf.add_page()
    result = spec.build(_pack(tmp_path, _finish(pdf, tmp_path / "t.pdf")), jenis="transkrip")
    assert "halaman_diabaikan" not in result.stats
    assert "every selected page reads as blank; none ignored" in result.warnings


def test_over_200_elements_is_an_error_never_a_cut(tmp_path):
    """F4b §3.6 / D5, fixture 5: no table, 210 teks on page 1."""
    pack = _pack(tmp_path, spec_fixtures.make_dense_text_page_pdf(tmp_path / "t.pdf"))
    try:
        spec.build(pack, jenis="transkrip")
    except spec.DockitError as err:
        assert err.code == "TOO_MANY_ELEMENTS"
        assert err.message == "halaman.pertama: 210 elemen, melebihi batas resep 200"
        assert err.hint == spec.NO_TABLE_HINT
    else:
        raise AssertionError("no DockitError")


def test_the_cli_fails_with_the_error_receipt_and_writes_no_recipe(tmp_path, capsys):
    ingest(spec_fixtures.make_dense_text_page_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    out = tmp_path / "resep.json"
    code = main(["codegen", str(tmp_path / "dp"), "--target", "spec", "--jenis", "transkrip",
                 "-o", str(out)])
    receipt = json.loads(capsys.readouterr().out)
    assert code == 1 and receipt["ok"] is False
    assert receipt["error"]["code"] == "TOO_MANY_ELEMENTS"
    assert receipt["hint"].startswith("tabel mata kuliah tidak terdeteksi")
    assert not out.exists()


def test_the_cli_checks_jenis_and_keeps_it_to_spec(tmp_path, capsys):
    ingest(spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf"), tmp_path / "dp")
    assert main(["codegen", str(tmp_path / "dp"), "--target", "spec", "--jenis", "../x"]) != 0
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "BAD_INPUT"
    assert main(["codegen", str(tmp_path / "dp"), "--target", "fpdf", "-o", str(tmp_path / "o.php"),
                 "--jenis", "transkrip"]) != 0
    assert "--jenis" in json.loads(capsys.readouterr().out)["error"]["message"]
    assert main(["codegen", str(tmp_path / "dp"), "--target", "spec", "--jenis", "khs",
                 "-o", str(tmp_path / "r.json")]) == 0   # a kind with no vocabulary yet: as before
