import json

from dockit.codegen.spec import penutup
from tests.spec_helpers import cell, record, run_on, validate


def test_a_box_with_a_colon_label_becomes_judul_ta():
    """example1 page 2's title row (points)."""
    box = cell(24.35, 159.8, 583.45, 202.3,
               record(156.8, 162.7, 578.0, 171.8, ("Analisa Kandungan Alkohol", True, False)),
               record(52.7, 167.5, 145.7, 176.3, ("JUDUL KARYA TULIS", True, False)),
               record(109.4, 177.7, 145.7, 186.8, ("ILMIAH :", True, False)),
               record(156.8, 183.4, 578.0, 191.3, ("Analysis of Alcohol", False, True, 8.0)),
               record(60.7, 187.4, 145.7, 195.9, ("Title of Academic Paper", False, True, 8.0)))
    warnings = []
    element = penutup.judul_ta(box, warnings=warnings)
    assert element["label"] == "JUDUL KARYA TULIS ILMIAH :"
    assert element["label_en"] == "Title of Academic Paper"
    assert element["isi"] == "Analisa Kandungan Alkohol"
    assert element["isi_en"] == "Analysis of Alcohol"
    assert (element["x"], element["w"], element["w_label"], element["x_isi"],
            element["min_tinggi"]) == (8.6, 197.2, 43.8, 55.3, 15.0)
    assert element["font_isi"] == ["Arial", "B", 9.0]
    assert element["font_en"] == ["Arial", "I", 8.0]
    assert element["warna_en"] == "#0066ff"
    assert (element["komponen"], element["id"]) == ("judul_ta@1", "judul_ta")
    assert warnings == ["penutup: judul_ta recognised at y 56.4mm"]


def test_judul_ta_keeps_comparison_signs_and_italic_pairs_verbatim():
    """SIAKAD 3b291403f7 accepts '≤ ≥ →', 'a < b' and balanced <i>/<b>
    tokens in teks HTML, so the source text is not touched."""
    warnings = []
    for value in ("IPK ≥ 3,5 → cum laude", "p < 0.05 dan x ≤ 2", "Uji <i>in vitro</i>",
                  "<B>tebal</B> dan <i>miring</i>"):
        assert penutup.html_literal(value, warnings) == value
    assert warnings == []


def test_judul_ta_replaces_only_a_tag_shaped_lt():
    """Mirror of PdfSpecValidator::teks ($html) at 3b291403f7: balanced exact
    tokens stay, everything else tag-shaped becomes '['."""
    warnings = []
    assert penutup.html_literal("Satu<br>Dua", warnings) == "Satu[br>Dua"
    assert warnings == ["judul_ta: '<' berbentuk tag diganti '['"]

    warnings = []
    # unbalanced: the orphan tokens themselves are replaced too
    assert penutup.html_literal("<b>x</i> y", warnings) == "[b>x[/i> y"
    assert warnings == ["judul_ta: '<' berbentuk tag diganti '['"]

    warnings = []
    # balanced pair, foreign tag INSIDE it: the pair stays, the foreign tag goes
    assert penutup.html_literal("<i><img src=x></i>", warnings) == "<i>[img src=x></i>"
    assert warnings == ["judul_ta: '<' berbentuk tag diganti '['"]


def test_judul_ta_normalises_lookalike_angle_brackets_first():
    """glibc //TRANSLIT turns these into ASCII before the validator looks, so
    the emitter must see the same string the validator will."""
    warnings = []
    assert penutup.html_literal("〈script>", warnings) == "[script>"
    assert warnings == ["judul_ta: lookalike '<'/'>' dinormalkan",
                        "judul_ta: '<' berbentuk tag diganti '['"]

    warnings = []
    # a lookalike '>' completes an exact token after translit: balanced, kept
    assert penutup.html_literal("＜i＞x</i>", warnings) == "<i>x</i>"
    assert warnings == ["judul_ta: lookalike '<'/'>' dinormalkan"]

    warnings = []
    # '≪' is two '<' after translit; the second one is tag-shaped
    assert penutup.html_literal("a ≪b", warnings) == "a <[b"
    assert len(warnings) == 2


HTML_EXAMPLES = ("Uji <i>in vitro</i>", "p < 0.05 dan x ≤ 2", "Satu<br>Dua", "<b>x</i> y",
                 "<i><img src=x></i>", "〈script>")


def _recipe(literals):
    elements = [{"tipe": "judul_ta", "id": f"judul_ta_{i}", "y": 0, "x": 10, "w": 190,
                 "w_label": 40, "x_isi": 55, "label": "JUDUL :", "isi": isi}
                for i, isi in enumerate(literals, 1)]
    return {"versi": 1, "kertas": {"ukuran": [210, 297], "orientasi": "P",
                                   "margin": [10, 10, 10]},
            "halaman": {"pertama": []}, "penutup": {"elemen": elements}}


def test_judul_ta_literals_pass_the_validator(tmp_path):
    """The Python rule and PdfSpecValidator (3b291403f7) agree on every example:
    html_literal's output validates, and the raw unsafe inputs do not (so the
    round trip proves something)."""
    box = cell(0, 0, 500, 40,
               record(10, 5, 90, 15, ("JUDUL :", True, False)),
               record(100, 5, 490, 15, ("p < 0.05 ≤ x → y<br>z", True, False)))
    element = penutup.judul_ta(box, warnings=[])
    assert element["isi"] == "p < 0.05 ≤ x → y[br>z"

    safe = [penutup.html_literal(value, []) for value in HTML_EXAMPLES] + [element["isi"]]
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(_recipe(safe), ensure_ascii=False), encoding="utf-8")
    result = validate(path)
    assert result.returncode == 0 and result.stdout == "VALID\n", result.stdout + result.stderr

    unsafe = [value for value in HTML_EXAMPLES if penutup.html_literal(value, []) != value]
    assert len(unsafe) == 4
    path.write_text(json.dumps(_recipe(unsafe), ensure_ascii=False), encoding="utf-8")
    result = validate(path)
    assert result.returncode != 0
    assert result.stdout.count("isi:") == 4, result.stdout


def test_a_composed_penutup_with_every_component_passes_the_validator(tmp_path):
    """judul_ta + rekap + tabel_keterangan + ttd + primitives, laid out by
    compose(), as one recipe: what Task 7 will hand the validator."""
    warnings = []
    box = cell(24.35, 159.8, 583.45, 202.3,
               record(156.8, 162.7, 578.0, 171.8, ("Analisa Kandungan Alkohol", True, False)),
               record(109.4, 177.7, 145.7, 186.8, ("JUDUL :", True, False)))
    judul = penutup.judul_ta(box, warnings=warnings)
    rows = [[cell(24.35, 213.1, 451.9, 233.4,
                  record(29.8, 219.4, 209.8, 228.5, ("Jumlah Nilai /", False, False),
                         ("Total Score", False, True, 8.0))),
             cell(451.9, 213.1, 583.45, 233.4,
                  record(506.6, 219.4, 529.0, 228.5, ("406.5", True, False)))]]
    rekap = penutup.rekap({"id": "t2"}, rows, warnings=warnings)
    legend = penutup.tabel_keterangan({"id": "t4"}, _keterangan_cells(), [], warnings=warnings)
    runs = [run_on(131.0, 160.0, "Kota Contoh, 1 Januari 2026", h_mm=4.0),
            run_on(131.0, 171.3, "Ketua Program Studi", h_mm=4.1),
            run_on(131.0, 175.4, "Head of Study Program", h_mm=3.7, size=9, style="I",
                   color="#0066ff"),
            run_on(131.0, 201.2, "Dr. Contoh Pejabat", h_mm=4.1, style="B"),
            run_on(131.0, 205.3, "NIK. 0000000000", h_mm=4.1)]
    ttd, _ = penutup.ttd_blocks(runs, warnings=warnings)
    teks = {"tipe": "teks", "id": "p2_l9_r1", "x": 12.5, "y": 110.0, "h": 3.7,
            "font": ["Arial", "B", 9.0], "isi": "KETERANGAN"}
    garis = {"tipe": "garis", "x1": 10.0, "y1": 112.0, "x2": 100.0, "y2": 112.0}
    block = penutup.compose([judul, rekap, legend, teks, garis] + ttd, 50.0)
    assert [e["tipe"] for e in block["elemen"]] == ["judul_ta", "rekap", "grup"]
    assert [e["tipe"] for e in block["elemen"][2]["elemen"]] == [
        "teks", "garis", "tabel_keterangan", "ttd"]
    assert [w for w in warnings if "recognised" not in w] == []
    recipe = {"versi": 1, "kertas": {"ukuran": [210, 297], "orientasi": "P",
                                     "margin": [10, 10, 10]},
              "halaman": {"pertama": []}, "penutup": block}
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    result = validate(path)
    assert result.returncode == 0 and result.stdout == "VALID\n", result.stdout + result.stderr


def test_a_box_without_a_colon_label_is_not_judul_ta():
    box = cell(0, 0, 500, 40, record(10, 5, 400, 15, ("Catatan", False, False)))
    assert penutup.judul_ta(box, warnings=[]) is None


def test_label_value_rows_become_rekap():
    rows = [
        [cell(24.35, 213.1, 451.9, 233.4,
              record(29.8, 219.4, 209.8, 228.5, ("Jumlah Nilai /", False, False),
                     ("Total Score", False, True, 8.0))),
         cell(451.9, 213.1, 583.45, 233.4, record(506.6, 219.4, 529.0, 228.5, ("406.5", True, False)))],
        [cell(24.35, 233.4, 451.9, 258.1,
              record(29.8, 240.0, 171.5, 249.1, ("Predikat Yudisium", True, False),
                     ("/", False, False), ("Degree Citation", False, True, 8.0))),
         cell(451.9, 233.4, 583.45, 258.1,
              record(486.4, 234.5, 549.0, 243.6, ("Dengan Pujian", True, False)),
              record(495.8, 245.0, 539.4, 253.0, ("Cum Laude", True, True, 8.0)))],
    ]
    warnings = []
    element = penutup.rekap({"id": "t2"}, rows, warnings=warnings)
    assert (element["x"], element["w"], element["x_nilai"]) == (8.6, 197.2, 159.4)
    assert element["baris"][0] == {"tinggi": 7.2, "label": "Jumlah Nilai",
                                   "label_en": "Total Score", "isi": "406.5"}
    assert element["baris"][1]["isi_en"] == "Cum Laude"
    assert element["baris"][1]["tebal"] is True
    assert (element["komponen"], element["id"], element["y"]) == ("rekap@1", "rekap_t2", 75.2)
    assert warnings == ["penutup: rekap recognised from table t2"]


def test_a_table_without_en_labels_is_not_rekap():
    rows = [[cell(0, 0, 100, 20, record(5, 5, 60, 15, ("Total", False, False))),
             cell(100, 0, 200, 20, record(105, 5, 150, 15, ("12", True, False)))]]
    assert penutup.rekap({"id": "t9"}, rows, warnings=[]) is None


def test_an_id_the_validator_would_refuse_is_slugged_with_a_warning():
    rows = [[cell(0, 0, 100, 20, record(5, 5, 60, 15, ("Total /", False, False),
                                        ("Total", False, True, 8.0))),
             cell(100, 0, 200, 20, record(105, 5, 150, 15, ("12", True, False)))]]
    warnings = []
    element = penutup.rekap({"id": "p1.t 2"}, rows, warnings=warnings)
    assert element["id"] == "rekap_p1_t_2"
    assert any("id" in w and "p1.t 2" in w for w in warnings)


def _keterangan_cells():
    head = [cell(336.2, 349.7, 392.5, 372.9,
                 record(341.4, 351.5, 364.0, 360.5, ("I.P.K.", True, False)),
                 record(341.4, 362.8, 364.8, 370.7, ("G.P.A.", False, True, 8.0))),
            cell(392.5, 349.7, 561.2, 372.9,
                 record(398.5, 351.5, 433.8, 360.5, ("Sebutan", True, False)),
                 record(398.5, 362.8, 425.7, 370.7, ("Citation", False, True, 8.0)))]
    body = []
    for index, (range_, id_, en) in enumerate([("3.51 - 4.00", "Dengan Pujian", "Cum Laude"),
                                               ("2.75 - 3.50", "Sangat Memuaskan", "Very Satisfactory"),
                                               ("2.00 - 2.75", "Memuaskan", "Satisfactory")]):
        top = 372.9 + index * 10.8
        body.append([cell(336.2, top, 392.5, top + 10.8,
                          record(341.4, top + 1, 385.3, top + 10, (range_, True, False))),
                     cell(392.5, top, 561.2, top + 10.8,
                          record(398.5, top + 1, 550.0, top + 10, (id_, True, False),
                                 ("/", False, False), (en, False, True, 8.0)))])
    return [head] + body


def test_a_grade_legend_without_group_rules_becomes_tabel_keterangan():
    warnings = []
    element = penutup.tabel_keterangan({"id": "t4"}, _keterangan_cells(), [], warnings=warnings)
    assert element["header"] == [["I.P.K.", "G.P.A."], ["Sebutan", "Citation"]]
    assert element["grup"][1] == {"baris": [["2.75 - 3.50"]], "sebutan": "Sangat Memuaskan",
                                  "sebutan_en": "Very Satisfactory"}
    assert element["garis_grup"] is False and element["tebal_sel"] is True
    assert element["h_header"] == 8.2 and element["h_baris"] == 3.81
    assert element["kolom"] == [19.9, 59.5] and element["x"] == 118.6
    assert (element["komponen"], element["id"]) == ("tabel_keterangan@1", "keterangan_t4")
    assert warnings == ["penutup: tabel_keterangan recognised from table t4"]


def _letter_grade_cells():
    """Two groups of two rows each; the group label only on the first row."""
    head = [cell(0, 0, 60, 20, record(4, 2, 30, 10, ("Nilai", True, False)),
                 record(4, 11, 30, 19, ("Grade", False, True, 8.0))),
            cell(60, 0, 100, 20, record(64, 2, 90, 10, ("Bobot", True, False)),
                 record(64, 11, 90, 19, ("Weight", False, True, 8.0))),
            cell(100, 0, 200, 20, record(104, 2, 190, 10, ("Sebutan", True, False)),
                 record(104, 11, 190, 19, ("Citation", False, True, 8.0)))]
    body = []
    for index, (grade, weight, name) in enumerate([("A", "4", "Sangat Baik"), ("A-", "3.7", ""),
                                                   ("B", "3", "Baik"), ("B-", "2.7", "")]):
        top = 20 + index * 10
        last = [record(104, top + 1, 190, top + 9, (name, False, False), ("/", False, False),
                       (name + " EN", False, True, 8.0))] if name else []
        body.append([cell(0, top, 60, top + 10, record(4, top + 1, 30, top + 9, (grade, False, False))),
                     cell(60, top, 100, top + 10, record(64, top + 1, 90, top + 9, (weight, False, False))),
                     cell(100, top, 200, top + 10, *last)])
    return [head] + body


def test_group_rules_cut_the_legend_into_groups():
    rules = [{"op": "rule", "dir": "h", "x": 0, "y": 39.8, "w": 200, "h": 0.4, "width": 0}]
    warnings = []
    element = penutup.tabel_keterangan({"id": "t5"}, _letter_grade_cells(), rules,
                                       warnings=warnings)
    assert [g["baris"] for g in element["grup"]] == [[["A", "4"], ["A-", "3.7"]],
                                                     [["B", "3"], ["B-", "2.7"]]]
    assert [g["sebutan"] for g in element["grup"]] == ["Sangat Baik", "Baik"]
    assert element["grup"][0]["sebutan_en"] == "Sangat Baik EN"
    assert "garis_grup" not in element and "tebal_sel" not in element
    assert element["kolom"] == [21.2, 14.1, 35.3]


def test_without_rules_every_named_row_starts_a_group():
    element = penutup.tabel_keterangan({"id": "t6"}, _letter_grade_cells(), [], warnings=[])
    assert [g["sebutan"] for g in element["grup"]] == ["Sangat Baik", "Baik"]
    assert [len(g["baris"]) for g in element["grup"]] == [2, 2]
    assert element["garis_grup"] is False


def test_a_legend_whose_first_group_has_no_name_is_not_tabel_keterangan():
    """The first body row carries no sebutan, so its group can never be
    named: the table is left as primitives."""
    cells = _letter_grade_cells()
    cells[1][2]["line_records"] = []
    assert penutup.tabel_keterangan({"id": "t6"}, cells, [], warnings=[]) is None


def test_a_signature_block_on_ttd_offsets_becomes_ttd():
    runs = [run_on(131.0, 100.0, "Denpasar, 05 Januari 2026", h_mm=4.0),
            run_on(131.0, 103.9, "Denpasar, January 5, 2026", h_mm=3.7, size=9, style="I",
                   color="#0066ff"),
            run_on(131.0, 111.3, "Ketua STIKES Contoh", h_mm=4.1),
            run_on(131.0, 115.4, "Chairman of STIKES Contoh", h_mm=3.7, size=9, style="I",
                   color="#097eff"),
            run_on(131.0, 141.2, "dr. Contoh Pejabat", h_mm=4.1, style="B"),
            run_on(131.0, 145.3, "NIK. 2.04.13.695", h_mm=4.1)]
    warnings = []
    elements, consumed = penutup.ttd_blocks(runs, warnings=warnings)
    assert len(elements) == 1 and len(consumed) == 6
    assert consumed == {id(run) for run in runs}
    element = elements[0]
    assert (element["x"], element["y"]) == (130.0, 100.0)
    assert element["tanggal"] == "Denpasar, 05 Januari 2026"
    assert element["tanggal_en"] == "Denpasar, January 5, 2026"
    assert element["jabatan"] == "Ketua STIKES Contoh"
    assert element["jabatan_en"] == "Chairman of STIKES Contoh"
    assert (element["nama"], element["nip"]) == ("dr. Contoh Pejabat", "NIK. 2.04.13.695")
    assert element["warna_en"] == "#097eff"
    assert (element["komponen"], element["id"]) == ("ttd@1", "ttd_1")
    assert warnings == ["penutup: ttd recognised at x 130.0mm"]


def test_a_signature_block_without_a_date_still_becomes_ttd():
    runs = [run_on(131.0, 111.3, "Ketua Program Studi", h_mm=4.1),
            run_on(131.0, 141.2, "Dr. Contoh Pejabat", h_mm=4.1, style="B"),
            run_on(131.0, 145.3, "NIP. 000000000000000000", h_mm=4.1)]
    elements, consumed = penutup.ttd_blocks(runs, warnings=[])
    assert len(elements) == 1 and len(consumed) == 3
    assert elements[0]["y"] == 100.0
    assert "tanggal" not in elements[0] and "jabatan_en" not in elements[0]


def test_a_signature_block_off_ttd_geometry_stays_primitive():
    """KHS shape: nama 24mm under jabatan, not ttd@1's 29.9."""
    runs = [run_on(129.0, 154.4, "Ketua Jurusan", h_mm=4.1),
            run_on(129.0, 178.6, "DR. CONTOH, M.T.", h_mm=4.1, style="B"),
            run_on(129.0, 182.7, "NIP. 197805102005011003", h_mm=4.1)]
    warnings = []
    elements, consumed = penutup.ttd_blocks(runs, warnings=warnings)
    assert elements == [] and consumed == set()
    assert "ttd@1 geometry" in warnings[0]


def test_compose_chains_the_leading_components_and_groups_the_rest():
    judul = {"tipe": "judul_ta", "y": 60.0, "x": 8.6, "w": 197.2, "w_label": 43.8,
             "x_isi": 55.3, "min_tinggi": 15.0, "label": "JUDUL :", "isi": "T"}
    rekap = {"tipe": "rekap", "y": 78.8, "x": 8.6, "w": 197.2, "x_nilai": 159.4,
             "baris": [{"tinggi": 7.2, "label": "A", "isi": "1"},
                       {"tinggi": 7.2, "label": "B", "isi": "2"}]}
    teks = {"tipe": "teks", "x": 12.5, "y": 100.0, "h": 3.7, "isi": "KETERANGAN"}
    block = penutup.compose([teks, rekap, judul], 60.0)
    assert block["jarak"] == 0.0 and block["bagian_atas"] == 2
    first, second, rest = block["elemen"]
    assert (first["tipe"], first["y"]) == ("judul_ta", 0.0)
    assert (second["tipe"], second["alir"]) == ("rekap", 3.8) and "y" not in second
    assert rest["tipe"] == "grup" and rest["alir"] == 6.8 and rest["id"] == "penutup_bawah"
    assert rest["elemen"] == [dict(teks, y=0.0)]
    assert "tinggi" not in block and "tinggi_atas" not in block


def test_compose_with_one_leading_kind_writes_no_bagian_atas():
    judul = {"tipe": "judul_ta", "y": 60.0, "x": 8.6, "w": 197.2, "w_label": 43.8,
             "x_isi": 55.3, "min_tinggi": 15.0, "label": "JUDUL :", "isi": "T"}
    garis = {"tipe": "garis", "x1": 10.0, "y1": 80.0, "x2": 100.0, "y2": 80.0}
    block = penutup.compose([judul, garis], 55.0)
    assert block["jarak"] == 5.0 and "bagian_atas" not in block
    assert block["elemen"][1] == {"tipe": "grup", "id": "penutup_bawah", "alir": 5.0,
                                  "elemen": [dict(garis, y1=0.0, y2=0.0)]}


def test_compose_without_components_keeps_relative_y():
    block = penutup.compose([{"tipe": "teks", "x": 10, "y": 80.0, "h": 3.6, "isi": "a"},
                             {"tipe": "teks", "x": 10, "y": 90.0, "h": 3.6, "isi": "b"}], 70.0)
    assert block == {"jarak": 10.0, "elemen": [
        {"tipe": "teks", "x": 10, "y": 0.0, "h": 3.6, "isi": "a"},
        {"tipe": "teks", "x": 10, "y": 10.0, "h": 3.6, "isi": "b"}]}
    assert penutup.compose([], 70.0) is None


def test_top_and_bottom_measure_like_the_engine():
    """SKEMA `penutup`: tinggi hasil ukur per elemen."""
    assert penutup._bottom({"tipe": "ttd", "y": 10.0, "x": 1, "jabatan": "j", "nama": "n"}) == 59.4
    legend = {"tipe": "tabel_keterangan", "y": 5.0, "h_header": 8.2, "h_baris": 3.81,
              "grup": [{"baris": [["a"], ["b"]], "sebutan": "s"}, {"baris": [["c"]], "sebutan": "t"}]}
    assert penutup._bottom(legend) == round(5.0 + 8.2 + 3 * 3.81, 2)
    assert penutup._bottom(dict(legend, garis_grup=False)) == round(5.0 + 8.2 + 3 * 3.81 + 0.2, 2)
    assert penutup._bottom({"tipe": "kotak", "x": 0, "y": 3.0, "w": 5, "h": 7.0}) == 10.0
    assert penutup._bottom({"tipe": "teks", "x": 0, "y": 3.0, "isi": "x"}) == 6.6
    garis = {"tipe": "garis", "x1": 0, "y1": 9.0, "x2": 5, "y2": 4.0}
    assert (penutup._top(garis), penutup._bottom(garis)) == (4.0, 9.0)
    grup = {"tipe": "grup", "elemen": [garis, {"tipe": "teks", "x": 0, "y": 20.0, "isi": "x"}]}
    assert (penutup._top(grup), penutup._bottom(grup)) == (4.0, 23.6)
