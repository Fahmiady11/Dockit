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
                            "elements": {"biodata": 1, "tabel_mk": 1, "teks": 1, "ttd": 1}}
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
    """Review Focus 3: no tabel_mk, no penutup, page 2 reported -- and the
    prose ingest read as a stream table is not dropped as 'inside a table'."""
    result = spec.build(_pack(tmp_path, spec_fixtures.make_text_only_pdf(tmp_path / "t.pdf")))
    assert "tabel_mk" not in result.recipe and "penutup" not in result.recipe
    assert len(result.recipe["halaman"]["pertama"]) == 6
    assert any("page 2: skipped" in w for w in result.warnings)
    assert not any("inside the table band" in w for w in result.warnings)
    assert result.sample == {"content": []}
    assert validate(_write(tmp_path, result)[0]).returncode == 0


def test_a_multi_page_transcript_validates_renders_and_keeps_its_running_header(tmp_path):
    """Controller note: end to end on a three-page table -- page-1 head,
    a continuation header repeated on pages 2 and 3 (the page number that
    differs per page is not a header, and says so), ttd under the table
    on the last page; ids unique across the whole recipe."""
    pdf = spec_fixtures.make_multi_page_transkrip_pdf(tmp_path / "t.pdf")
    result = spec.build(_pack(tmp_path, pdf))
    recipe = result.recipe
    assert [e["tipe"] for e in recipe["halaman"]["pertama"]] == ["teks", "biodata"]
    assert [e["isi"] for e in recipe["halaman"]["lanjutan"]] == ["Transkrip Akademik - lanjutan"]
    assert any("'Halaman 2'" in w and "does not repeat" in w for w in result.warnings)
    assert [e["tipe"] for e in recipe["penutup"]["elemen"]] == ["ttd"]
    assert result.stats["pages"] == 3
    assert result.stats["elements"] == {"biodata": 1, "tabel_mk": 1, "teks": 2, "ttd": 1}
    assert len(result.sample["content"]) == 62
    ids = _ids(recipe)
    assert len(ids) == len(set(ids)), ids
    recipe_path, data_path = _write(tmp_path, result)
    checked = validate(recipe_path)
    assert checked.stdout == "VALID\n", checked.stdout
    assert render(recipe_path, data_path, tmp_path / "out.pdf") == 0
    assert len(PdfReader(str(tmp_path / "out.pdf")).pages) >= 2


def test_content_after_the_tables_last_page_is_stacked_into_penutup(tmp_path):
    pdf = spec_fixtures.make_multi_page_transkrip_pdf(tmp_path / "t.pdf", ttd_on_own_page=True)
    result = spec.build(_pack(tmp_path, pdf))
    assert [e["tipe"] for e in result.recipe["penutup"]["elemen"]] == ["ttd"]
    assert any("page 4: content after the table's last page stacked" in w
               for w in result.warnings)
    recipe_path, data_path = _write(tmp_path, result)
    assert validate(recipe_path).stdout == "VALID\n"
    assert render(recipe_path, data_path, tmp_path / "out.pdf") == 0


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
    assert receipt["next"] == f"php devtools/rep-harness/spec-validate.php {out}"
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
