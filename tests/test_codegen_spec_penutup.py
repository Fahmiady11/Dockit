import json

import pytest

from dockit.codegen.spec import penutup
from tests.spec_helpers import PDFSPEC_ROOT, cell, record, run_on, validate, validate_production

TAG = "judul_ta: '<' berbentuk tag diganti '['"
LOOKALIKE = "judul_ta: lookalike '<'/'>' dinormalkan"
TTD_LITERAL = "ttd: nama/nip literal dari sumber; F3 harus memetakan ke placeholder"


def _judul_box():
    """example1 page 2's title row (points)."""
    return cell(24.35, 159.8, 583.45, 202.3,
                record(156.8, 162.7, 578.0, 171.8, ("Analisa Kandungan Contoh", True, False)),
                record(52.7, 167.5, 145.7, 176.3, ("JUDUL KARYA TULIS", True, False)),
                record(109.4, 177.7, 145.7, 186.8, ("ILMIAH :", True, False)),
                record(156.8, 183.4, 578.0, 191.3, ("Analysis of Sample Content", False, True, 8.0)),
                record(60.7, 187.4, 145.7, 195.9, ("Title of Academic Paper", False, True, 8.0)))


def test_a_box_with_a_colon_label_becomes_judul_ta():
    warnings = []
    element = penutup.judul_ta(_judul_box(), warnings=warnings)
    assert element["label"] == "JUDUL KARYA TULIS ILMIAH :"
    assert element["label_en"] == "Title of Academic Paper"
    assert element["isi"] == "Analisa Kandungan Contoh"
    assert element["isi_en"] == "Analysis of Sample Content"
    assert (element["x"], element["w"], element["w_label"], element["x_isi"],
            element["min_tinggi"]) == (8.6, 197.2, 43.8, 55.3, 15.0)
    assert element["font_isi"] == ["Arial", "B", 9.0]
    assert element["font_en"] == ["Arial", "I", 8.0]
    assert element["warna_en"] == "#0066ff"
    assert (element["komponen"], element["id"]) == ("judul_ta@1", "judul_ta")
    assert warnings == ["penutup: judul_ta recognised at y 56.4mm"]


def test_a_title_ending_with_a_colon_still_becomes_judul_ta():
    """The label is the LEFTMOST colon line, not the rightmost: a title
    'Analisis Kinerja:' must not be mistaken for the label."""
    box = _judul_box()
    box["line_records"][0]["runs"][0]["text"] = "Analisis Kinerja:"
    element = penutup.judul_ta(box, warnings=[])
    assert element["label"] == "JUDUL KARYA TULIS ILMIAH :"
    assert element["isi"] == "Analisis Kinerja:"
    assert element["w_label"] == 43.8


def test_a_colon_line_in_the_right_half_only_is_refused_with_a_warning():
    box = cell(0, 0, 500, 40,
               record(10, 5, 90, 15, ("Catatan", True, False)),
               record(300, 5, 490, 15, ("Analisis Kinerja:", True, False)))
    warnings = []
    assert penutup.judul_ta(box, warnings=warnings) is None
    assert len(warnings) == 1 and "left half" in warnings[0]


def test_judul_ta_keeps_comparison_signs_and_italic_pairs_verbatim():
    """SIAKAD 3b291403f7 accepts '≤ ≥ →', 'a < b' and balanced <i>/<b>
    tokens in teks HTML, so the source text is not touched."""
    warnings = []
    for value in ("IPK ≥ 3,5 → cum laude", "p < 0.05 dan x ≤ 2", "Uji <i>in vitro</i>",
                  "<B>tebal</B> dan <i>miring</i>", "x <= y", "a <- b"):
        assert penutup.html_literal(value, warnings) == value
    assert warnings == []


def test_judul_ta_replaces_only_a_tag_shaped_lt():
    """Mirror of PdfSpecValidator::teks ($html) at 3b291403f7: balanced exact
    tokens stay, everything else tag-shaped becomes '['."""
    for value, expected in (("Satu<br>Dua", "Satu[br>Dua"),
                            # unbalanced: the orphan tokens themselves are replaced too
                            ("<b>x</i> y", "[b>x[/i> y"),
                            # balanced pair, foreign tag INSIDE it: only the foreign tag goes
                            ("<i><img src=x></i>", "<i>[img src=x></i>")):
        warnings = []
        assert penutup.html_literal(value, warnings) == expected
        assert warnings == [TAG]


def test_html_literal_checks_the_joined_remainder_like_php():
    """PHP strips the balanced tokens and checks what is LEFT, joined: a
    '<' right before a token is followed by the character after that token."""
    for value, expected in (("a <<i>b</i>", "a [<i>b</i>"),
                            ("<<b>z</b>", "[<b>z</b>"),
                            ("x<</i>y<i>", "x[</i>y<i>")):
        warnings = []
        assert penutup.html_literal(value, warnings) == expected
        assert warnings == [TAG]


def test_a_trailing_lt_is_kept():
    warnings = []
    assert penutup.html_literal("akhir <", warnings) == "akhir <"
    assert warnings == []


def test_judul_ta_normalises_lookalike_angle_brackets_first():
    """Production glibc //TRANSLIT turns these into ASCII before the validator
    looks, so the emitter must see the same string the validator will."""
    warnings = []
    # a lookalike '>' completes an exact token after translit: balanced, kept
    assert penutup.html_literal("＜i＞x</i>", warnings) == "<i>x</i>"
    assert warnings == [LOOKALIKE]

    warnings = []
    # '≪' is two '<' after translit and only the second is tag-shaped: the
    # source character is emitted as its view with just that one replaced
    assert penutup.html_literal("a ≪b", warnings) == "a <[b"
    assert warnings == [TAG]


def test_a_bracket_production_glibc_prints_as_question_mark_invents_no_italic():
    """F5d item 8: U+3008/U+3009 (and U+2329/U+232A, U+27E8/U+27E9) are '<'/'>'
    under glibc 2.43 but '?' under production's 2.31 -- the engine prints
    `?i?x?/i?`. Normalising them to `<i>x</i>` would print italics the
    source never had."""
    for value in ("\u3008i\u3009x\u3008/i\u3009", "\u3008script>", "\u27e8b\u27e9", "\u2329b\u232a"):
        warnings = []
        assert penutup.html_literal(value, warnings) == value
        assert warnings == []


def test_the_lookalike_tables_are_production_glibc_s():
    """PURE/TRANSLIT come from `cp1252_tag.json`, SIAKAD's generated table of
    production cp1252() output: exactly the four bare '<'/'>' lookalikes, and
    none of the entries glibc 2.31 turns into '?'."""
    assert penutup.PURE == {"\ufe64": "<", "\uff1c": "<", "\ufe65": ">", "\uff1e": ">"}
    for gone in ("\u2329", "\u232a", "\u3008", "\u3009", "\u27e8", "\u27e9", "\u29fc", "\u29fd",
                 "\u226e", "\u2279", "\u2665", "\u27ea", "\u2571", "\U0001f494"):
        assert gone not in penutup.PURE and gone not in penutup.TRANSLIT, ascii(gone)
    assert penutup.TRANSLIT["\u2264"] == "<=" and penutup.TRANSLIT["\u2044"] == "/"


def test_the_table_is_siakad_s_generated_file_verbatim():
    """dockit's copy equals SIAKAD's `includes/customreport/pdfspec/cp1252-tag.json`
    (made by `devtools/rep-harness/gen-cp1252-tag.py` in the siakadv1-ai
    container). Skipped without a SIAKAD checkout that has it."""
    theirs = PDFSPEC_ROOT / "includes" / "customreport" / "pdfspec" / "cp1252-tag.json"
    if not theirs.is_file():
        pytest.skip(f"{theirs} not available (set PDFSPEC_ROOT)")
    ours = penutup.Path(penutup.__file__).parent / "cp1252_tag.json"
    assert json.loads(ours.read_text(encoding="utf-8"))["peta"] == \
        json.loads(theirs.read_text(encoding="utf-8"))["peta"]


def test_a_source_char_with_several_lt_keeps_the_harmless_ones():
    """'≪' is '<<' to the validator: when the SECOND '<' opens a real token
    only the first may go, or the pair would come apart and the whole
    literal be rejected. A source character none of whose '<' offend stays
    byte-identical, even when one of them opens a token. F5d: U+27EA, U+2279
    and U+1F494 are '?' under production glibc -- they hold no '<' at all."""
    for value, expected in (("≪i>x</i>", "[<i>x</i>"), ("⟪b>z</b>", "⟪b>z[/b>"),
                            ("⋘i>x</i>", "<[<i>x</i>"), ("a ≪i>x</i> b", "a [<i>x</i> b"),
                            ("≹i>\U0001f494⋘b>q</b></i>", "≹i>\U0001f494<<[b>q[/b>[/i>")):
        warnings = []
        assert penutup.html_literal(value, warnings) == expected, value
        assert warnings == [TAG], value


def test_translit_compounds_and_unencodable_followers_are_tag_shaped():
    """Production glibc: '≪' -> '<<', '⋘' -> '<<<'; and a character the
    engine cannot encode in cp1252 may translit to a letter or '/' (ā -> a,
    ı -> i, ⁄ -> /) or vanish (//IGNORE), so a '<' before one is
    tag-shaped whatever Python can see of it."""
    for value, expected in (("a ≪b", "a <[b"), ("a ⋘b", "a <<[b"),
                            ("<ā", "[ā"), ("<ı>x", "[ı>x"),
                            ("<⁄i>", "[⁄i>"), ("<​br>", "[​br>"),
                            ("<ｉ>x</i>", "[ｉ>x[/i>")):
        warnings = []
        assert penutup.html_literal(value, warnings) == expected, value
        assert warnings == [TAG], value
    warnings = []
    # a '/' lookalike completing a real close token is a token in PHP too
    assert penutup.html_literal("<i>x<⁄i>", warnings) == "<i>x<⁄i>"
    # and a cp1252 letter after '<' is not [A-Za-z] for PHP either
    assert penutup.html_literal("<été>", warnings) == "<été>"
    assert warnings == []


HTML_EXAMPLES = ("Uji <i>in vitro</i>", "p < 0.05 dan x ≤ 2", "Satu<br>Dua", "<b>x</i> y",
                 "<i><img src=x></i>", "＜script>")
COMPARISONS = ("p < 0.05 ≤ x", "IPK ≥ 3,5 → cum laude", "x <= y", "a <- b", "akhir <")
ADVERSARIAL = ("<ā", "<ı>x", "<ｉ>x</i>", "<⁄i>", "<​br>", "a ≮b",
               "a ≹b", "\U0001f494", "a <<i>b</i>", "<<b>z</b>", "x<</i>y<i>",
               "<I>x</i>", "<b><i>x</b></i>", "<i >x</i>", "<i onclick=x>y</i>", "a </5 b",
               "<i>x<⁄i>", "a ≪b", "﹤b﹥", "<été>",
               "<i>x</i><ı>", "<i>x</ı>",
               # a source character whose translit holds several '<'
               "≪i>x</i>", "⟪b>z</b>", "⋘i>x</i>", "a ≪i>x</i> b",
               "≹i>\U0001f494⋘b>q</b></i>") + COMPARISONS
# What the validator accepts as-is, so html_literal must not touch it
# ("a </5 b" is NOT here: PHP's /<[A-Za-z\/]/ refuses any '</').
SAFE_AS_IS = ("Uji <i>in vitro</i>", "p < 0.05 dan x ≤ 2", "<I>x</i>", "<b><i>x</b></i>",
              "<i>x<⁄i>", "<été>", "a ≮b", "a ≹b", "\U0001f494") + COMPARISONS
# Accepted raw by production PHP too (glibc 2.31 makes '\uff49' into 'i', and
# PdfSpecFormat::cp1252() keeps '\u0131' as glibc's '?' where TRANSLIT_LATIN's 'i'
# would change the <i> count -- F5c), but Python cannot reproduce letter translit
# and rewrites the '<' before an unencodable character anyway: valid, not minimal.
CONSERVATIVE = ("<\u0131>x", "<\uff49>x</i>", "<i>x</i><\u0131>")


def _recipe(literals):
    elements = [{"tipe": "judul_ta", "id": f"judul_ta_{i}", "y": 0, "x": 10, "w": 190,
                 "w_label": 40, "x_isi": 55, "label": "JUDUL :", "isi": isi}
                for i, isi in enumerate(literals, 1)]
    return {"versi": 1, "kertas": {"ukuran": [210, 297], "orientasi": "P",
                                   "margin": [10, 10, 10]},
            "halaman": {"pertama": []}, "penutup": {"elemen": elements}}


def test_judul_ta_literals_pass_the_validator(tmp_path):
    """The Python rule and PdfSpecValidator under PRODUCTION glibc (F5d:
    `validate_production`, the siakadv1-ai container) agree on every example
    and on the adversarial corpus: html_literal's output validates in ONE
    recipe, comparison signs come back byte-identical, and the raw unsafe
    inputs do not validate (so the round trip proves something)."""
    box = cell(0, 0, 500, 40,
               record(10, 5, 90, 15, ("JUDUL :", True, False)),
               record(100, 5, 490, 15, ("p < 0.05 ≤ x → y<br>z", True, False)))
    element = penutup.judul_ta(box, warnings=[])
    assert element["isi"] == "p < 0.05 ≤ x → y[br>z"

    corpus = HTML_EXAMPLES + ADVERSARIAL
    safe = [penutup.html_literal(value, []) for value in corpus] + [element["isi"]]
    assert [penutup.html_literal(value, []) for value in COMPARISONS] == list(COMPARISONS)
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(_recipe(safe), ensure_ascii=False), encoding="utf-8")
    result = validate_production(path)
    assert result.returncode == 0 and result.stdout == "VALID\n", result.stdout + result.stderr

    unsafe = [value for value in corpus if penutup.html_literal(value, []) != value]
    assert unsafe == [value for value in corpus if value not in SAFE_AS_IS]
    path.write_text(json.dumps(_recipe(unsafe), ensure_ascii=False), encoding="utf-8")
    result = validate_production(path)
    assert result.returncode != 0
    # Two of them PHP accepts raw (translit makes them '<i>x</i>'); Python
    # cannot see that and rewrites them conservatively -- still valid.
    rejected = [value for value in unsafe if value not in CONSERVATIVE]
    assert result.stdout.count("isi:") == len(rejected), result.stdout
    for index, value in enumerate(unsafe):
        assert (f"elemen[{index}].isi" in result.stdout) == (value not in CONSERVATIVE), value


def _ttd_runs(x=131.0, y=160.0):
    return [run_on(x, y, "Kota Contoh, 1 Januari 2026", h_mm=4.0),
            run_on(x, y + 11.3, "Ketua Program Studi", h_mm=4.1),
            run_on(x, y + 15.4, "Head of Study Program", h_mm=3.7, size=9, style="I",
                   color="#0066ff"),
            run_on(x, y + 41.2, "Dr. Contoh Pejabat", h_mm=4.1, style="B"),
            run_on(x, y + 45.3, "NIK. 0000000000", h_mm=4.1)]


def test_a_composed_penutup_with_every_component_passes_the_validator(tmp_path):
    """judul_ta + rekap + tabel_keterangan + ttd + primitives, laid out by
    compose(), as one recipe: what Task 7 will hand the validator."""
    warnings = []
    box = cell(24.35, 159.8, 583.45, 202.3,
               record(156.8, 162.7, 578.0, 171.8, ("Analisa Kandungan Contoh", True, False)),
               record(109.4, 177.7, 145.7, 186.8, ("JUDUL :", True, False)))
    judul = penutup.judul_ta(box, warnings=warnings)
    rows = [[cell(24.35, 213.1, 451.9, 233.4,
                  record(29.8, 219.4, 209.8, 228.5, ("Jumlah Nilai /", False, False),
                         ("Total Score", False, True, 8.0))),
             cell(451.9, 213.1, 583.45, 233.4,
                  record(506.6, 219.4, 529.0, 228.5, ("406.5", True, False)))]]
    rekap = penutup.rekap({"id": "t2"}, rows, warnings=warnings)
    legend = penutup.tabel_keterangan({"id": "t4"}, _keterangan_cells(), [], warnings=warnings)
    ttd, _ = penutup.ttd_blocks(_ttd_runs(), warnings=warnings)
    teks = {"tipe": "teks", "id": "p2_l9_r1", "x": 12.5, "y": 110.0, "h": 3.7,
            "font": ["Arial", "B", 9.0], "isi": "KETERANGAN"}
    garis = {"tipe": "garis", "x1": 10.0, "y1": 112.0, "x2": 100.0, "y2": 112.0}
    block = penutup.compose([judul, rekap, legend, teks, garis] + ttd, 50.0, warnings=warnings)
    assert [e["tipe"] for e in block["elemen"]] == ["judul_ta", "rekap", "grup"]
    assert [e["tipe"] for e in block["elemen"][2]["elemen"]] == [
        "teks", "garis", "tabel_keterangan", "ttd"]
    assert sorted(w for w in warnings if "recognised" not in w) == [
        "penutup: rekap t2: font/warna EN memakai default mesin",
        "penutup: tabel_keterangan t4: font/warna EN memakai default mesin",
        TTD_LITERAL]
    recipe = {"versi": 1, "kertas": {"ukuran": [210, 297], "orientasi": "P",
                                     "margin": [10, 10, 10]},
              "halaman": {"pertama": []}, "penutup": block}
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    result = validate(path)
    assert result.returncode == 0 and result.stdout == "VALID\n", result.stdout + result.stderr


def test_a_box_without_a_colon_label_is_not_judul_ta():
    box = cell(0, 0, 500, 40, record(10, 5, 400, 15, ("Catatan", False, False)))
    warnings = []
    assert penutup.judul_ta(box, warnings=warnings) is None
    assert warnings == []


def _rekap_rows():
    return [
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


def test_label_value_rows_become_rekap():
    warnings = []
    element = penutup.rekap({"id": "t2"}, _rekap_rows(), warnings=warnings)
    assert (element["x"], element["w"], element["x_nilai"]) == (8.6, 197.2, 159.4)
    assert element["baris"][0] == {"tinggi": 7.2, "label": "Jumlah Nilai",
                                   "label_en": "Total Score", "isi": "406.5"}
    assert element["baris"][1]["isi_en"] == "Cum Laude"
    assert element["baris"][1]["tebal"] is True
    assert (element["komponen"], element["id"], element["y"]) == ("rekap@1", "rekap_t2", 75.2)
    assert warnings == ["penutup: rekap t2: font/warna EN memakai default mesin",
                        "penutup: rekap recognised from table t2"]


def test_a_table_without_en_labels_is_not_rekap():
    rows = [[cell(0, 0, 100, 20, record(5, 5, 60, 15, ("Total", False, False))),
             cell(100, 0, 200, 20, record(105, 5, 150, 15, ("12", True, False)))]]
    assert penutup.rekap({"id": "t9"}, rows, warnings=[]) is None


def _one_rekap_row():
    return [[cell(0, 0, 100, 20, record(5, 5, 60, 15, ("Total /", False, False),
                                        ("Total", False, True, 8.0))),
             cell(100, 0, 200, 20, record(105, 5, 150, 15, ("12", True, False)))]]


def test_an_id_the_validator_would_refuse_is_slugged_with_a_warning():
    warnings = []
    element = penutup.rekap({"id": "p1.t 2"}, _one_rekap_row(), warnings=warnings)
    assert element["id"] == "rekap_p1_t_2"
    assert any("id" in w and "p1.t 2" in w for w in warnings)


def test_colliding_ids_get_a_numeric_suffix_with_a_warning():
    taken: set[str] = set()
    warnings = []
    first = penutup.rekap({"id": "p1.t2"}, _one_rekap_row(), warnings=warnings, taken=taken)
    second = penutup.rekap({"id": "p1_t2"}, _one_rekap_row(), warnings=warnings, taken=taken)
    third = penutup.rekap({"id": "p1-t2"}, _one_rekap_row(), warnings=warnings, taken=taken)
    assert (first["id"], second["id"], third["id"]) == ("rekap_p1_t2", "rekap_p1_t2_2",
                                                        "rekap_p1-t2")
    assert taken == {"rekap_p1_t2", "rekap_p1_t2_2", "rekap_p1-t2"}
    assert sum("rekap_p1_t2_2" in w for w in warnings) == 1
    # a long id is cut so the suffix still fits the validator's 64 bytes
    long = penutup.rekap({"id": "x" * 80}, _one_rekap_row(), warnings=warnings, taken=taken)
    clash = penutup.rekap({"id": "x" * 80}, _one_rekap_row(), warnings=warnings, taken=taken)
    assert len(long["id"]) == 64 and len(clash["id"]) == 64 and clash["id"].endswith("_2")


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
    assert warnings == ["penutup: tabel_keterangan t4: font/warna EN memakai default mesin",
                        "penutup: tabel_keterangan recognised from table t4"]


def test_a_sebutan_cell_of_two_lines_keeps_the_en_line():
    """ID line (bold) over an italic EN line in the same cell, like a
    rekap value -- the EN line must not be dropped."""
    cells = _keterangan_cells()
    for row in cells[1:]:
        (id_, _, en), top = [run["text"] for run in row[1]["line_records"][0]["runs"]], row[1]["bbox"][1]
        row[1]["line_records"] = [record(398.5, top + 1, 480.0, top + 5, (id_, True, False)),
                                  record(398.5, top + 5.5, 470.0, top + 10, (en, False, True, 8.0))]
    warnings = []
    element = penutup.tabel_keterangan({"id": "t4"}, cells, [], warnings=warnings)
    assert element["grup"][0] == {"baris": [["3.51 - 4.00"]], "sebutan": "Dengan Pujian",
                                  "sebutan_en": "Cum Laude"}
    assert not any("sebutan" in w for w in warnings)

    cells[1][1]["line_records"].append(record(398.5, 380.0, 470.0, 383.0, ("(lagi)", True, False)))
    warnings = []
    element = penutup.tabel_keterangan({"id": "t4"}, cells, [], warnings=warnings)
    assert element["grup"][0]["sebutan"] == "Dengan Pujian (lagi)"
    assert any("sebutan" in w and "2 ID lines" in w for w in warnings)


def test_a_sebutan_cell_with_only_an_en_line_uses_it_as_sebutan():
    """`sebutan` is required by the validator; an italic-only cell must not
    leave it empty."""
    cells = _keterangan_cells()
    top = cells[1][1]["bbox"][1]
    cells[1][1]["line_records"] = [record(398.5, top + 1, 470.0, top + 10,
                                          ("Cum Laude", False, True, 8.0))]
    warnings = []
    element = penutup.tabel_keterangan({"id": "t4"}, cells, [], warnings=warnings)
    assert element["grup"][0] == {"baris": [["3.51 - 4.00"]], "sebutan": "Cum Laude"}
    assert any("sebutan hanya punya baris EN" in w for w in warnings)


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
    runs = [run_on(131.0, 100.0, "Kota Contoh, 01 Januari 2030", h_mm=4.0),
            run_on(131.0, 103.9, "Kota Contoh, January 1, 2030", h_mm=3.7, size=9, style="I",
                   color="#0066ff"),
            run_on(131.0, 111.3, "Ketua Institusi Contoh", h_mm=4.1),
            run_on(131.0, 115.4, "Chairman of Institusi Contoh", h_mm=3.7, size=9, style="I",
                   color="#097eff"),
            run_on(131.0, 141.2, "dr. Contoh Pejabat", h_mm=4.1, style="B"),
            run_on(131.0, 145.3, "NIK. 0000000000", h_mm=4.1)]
    warnings = []
    elements, consumed = penutup.ttd_blocks(runs, warnings=warnings)
    assert len(elements) == 1 and len(consumed) == 6
    assert consumed == {id(run) for run in runs}
    element = elements[0]
    assert (element["x"], element["y"]) == (130.0, 100.0)
    assert element["tanggal"] == "Kota Contoh, 01 Januari 2030"
    assert element["tanggal_en"] == "Kota Contoh, January 1, 2030"
    assert element["jabatan"] == "Ketua Institusi Contoh"
    assert element["jabatan_en"] == "Chairman of Institusi Contoh"
    assert (element["nama"], element["nip"]) == ("dr. Contoh Pejabat", "NIK. 0000000000")
    assert element["warna_en"] == "#097eff"
    assert (element["komponen"], element["id"]) == ("ttd@1", "ttd_1")
    assert warnings == [TTD_LITERAL, "penutup: ttd recognised at x 130.0mm"]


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
            run_on(129.0, 182.7, "NIP. 000000000000000000", h_mm=4.1)]
    warnings = []
    elements, consumed = penutup.ttd_blocks(runs, warnings=warnings)
    assert elements == [] and consumed == set()
    assert "ttd@1 geometry" in warnings[0]


JUDUL = {"tipe": "judul_ta", "y": 60.0, "x": 8.6, "w": 197.2, "w_label": 43.8,
         "x_isi": 55.3, "min_tinggi": 15.0, "label": "JUDUL :", "isi": "T"}
REKAP = {"tipe": "rekap", "y": 78.8, "x": 8.6, "w": 197.2, "x_nilai": 159.4,
         "baris": [{"tinggi": 7.2, "label": "A", "isi": "1"},
                   {"tinggi": 7.2, "label": "B", "isi": "2"}]}


def test_compose_chains_the_leading_components_and_groups_the_rest():
    teks = {"tipe": "teks", "x": 12.5, "y": 100.0, "h": 3.7, "isi": "KETERANGAN"}
    warnings = []
    block = penutup.compose([teks, REKAP, JUDUL], 60.0, warnings=warnings)
    assert block["jarak"] == 0.0 and block["bagian_atas"] == 2
    first, second, rest = block["elemen"]
    assert (first["tipe"], first["y"]) == ("judul_ta", 0.0)
    assert (second["tipe"], second["alir"]) == ("rekap", 3.8) and "y" not in second
    assert rest["tipe"] == "grup" and rest["alir"] == 6.8 and rest["id"] == "penutup_bawah"
    assert rest["elemen"] == [dict(teks, y=0.0)]
    assert "tinggi" not in block and "tinggi_atas" not in block
    assert warnings == []


def test_compose_reports_every_negative_gap_it_clamps():
    """A summary overlapping the title box, a title starting above the
    table bottom, a group overlapping the summary: each clamp is said."""
    teks = {"tipe": "teks", "x": 12.5, "y": 80.0, "h": 3.7, "isi": "KETERANGAN"}
    warnings = []
    block = penutup.compose([teks, dict(REKAP, y=72.0), JUDUL], 65.0, warnings=warnings)
    assert block["jarak"] == 0.0
    assert block["elemen"][1]["alir"] == 0.0 and block["elemen"][2]["alir"] == 0.0
    assert len(warnings) == 3
    assert all("clamped" in w for w in warnings)
    assert "jarak" in warnings[0] and "rekap" in warnings[1] and "penutup_bawah" in warnings[2]


def test_compose_with_one_leading_kind_writes_no_bagian_atas():
    garis = {"tipe": "garis", "x1": 10.0, "y1": 80.0, "x2": 100.0, "y2": 80.0}
    block = penutup.compose([JUDUL, garis], 55.0, warnings=[])
    assert block["jarak"] == 5.0 and "bagian_atas" not in block
    assert block["elemen"][1] == {"tipe": "grup", "id": "penutup_bawah", "alir": 5.0,
                                  "elemen": [dict(garis, y1=0.0, y2=0.0)]}


def test_compose_without_components_keeps_relative_y():
    block = penutup.compose([{"tipe": "teks", "x": 10, "y": 80.0, "h": 3.6, "isi": "a"},
                             {"tipe": "teks", "x": 10, "y": 90.0, "h": 3.6, "isi": "b"}], 70.0,
                            warnings=[])
    assert block == {"jarak": 10.0, "elemen": [
        {"tipe": "teks", "x": 10, "y": 0.0, "h": 3.6, "isi": "a"},
        {"tipe": "teks", "x": 10, "y": 10.0, "h": 3.6, "isi": "b"}]}
    assert penutup.compose([], 70.0, warnings=[]) is None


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


# ---------- final review fix wave: tabel_keterangan limits (C3) ----------

def _legend(ncols, nrows, *, col_w=30.0, every=10):
    """An ID/EN header over `nrows` rows; the last column names a group
    on every `every`-th row (the first included)."""
    head = [cell(i * col_w, 0, (i + 1) * col_w, 20,
                 record(i * col_w + 2, 2, i * col_w + 20, 10, (f"K{i}", True, False)),
                 record(i * col_w + 2, 11, i * col_w + 20, 19, (f"C{i}", False, True, 8.0)))
            for i in range(ncols)]
    body = []
    for r in range(nrows):
        top = 20 + r * 10
        row = [cell(i * col_w, top, (i + 1) * col_w, top + 10,
                    record(i * col_w + 2, top + 1, i * col_w + 20, top + 9, (f"v{r}", False, False)))
               for i in range(ncols - 1)]
        last = ([record((ncols - 1) * col_w + 2, top + 1, ncols * col_w - 2, top + 9,
                        (f"Grup {r}", False, False))] if r % every == 0 else [])
        row.append(cell((ncols - 1) * col_w, top, ncols * col_w, top + 10, *last))
        body.append(row)
    return [head] + body


def _validates(tmp_path, element):
    recipe = {"versi": 1, "kertas": {"ukuran": [210, 297], "orientasi": "P",
                                     "margin": [10, 10, 10]},
              "halaman": {"pertama": []}, "penutup": {"elemen": [element]}}
    path = tmp_path / "resep.json"
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    return validate(path)


def test_a_legend_over_12_columns_is_not_tabel_keterangan(tmp_path):
    """Final review C3: 14 columns -> primitives, with a warning; 12 still validate."""
    warnings = []
    assert penutup.tabel_keterangan({"id": "t9"}, _legend(14, 3, col_w=12.0), [],
                                    warnings=warnings) is None
    assert any("t9" in w and "14 kolom" in w for w in warnings)
    element = penutup.tabel_keterangan({"id": "t9"}, _legend(12, 3, col_w=12.0), [],
                                       warnings=[])
    assert len(element["kolom"]) == 12
    checked = _validates(tmp_path, element)
    assert checked.stdout == "VALID\n", checked.stdout


def test_a_legend_over_200_rows_is_cut_with_a_warning(tmp_path):
    warnings = []
    element = penutup.tabel_keterangan({"id": "t9"}, _legend(3, 250), [], warnings=warnings)
    assert sum(len(g["baris"]) for g in element["grup"]) == 200
    assert len(element["grup"]) == 20
    assert any("t9" in w and "250" in w and "200" in w for w in warnings)
    checked = _validates(tmp_path, element)
    assert checked.stdout == "VALID\n", checked.stdout


def test_a_legend_with_a_zero_width_column_is_not_tabel_keterangan():
    cells = _legend(3, 3)
    cells[0][1]["bbox"][2] = cells[0][1]["bbox"][0]
    warnings = []
    assert penutup.tabel_keterangan({"id": "t9"}, cells, [], warnings=warnings) is None
    assert any("t9" in w and "lebar" in w for w in warnings)


def test_a_tabel_daftar_in_the_penutup_goes_in_the_lower_grup():
    """G-D6 (G0 item 3a): tabel_daftar may sit in a grup of penutup.elemen
    (SKEMA-v2 since SIAKAD 9062e922f2) -- the elements after the leading
    judul_ta/rekap are one grup, with bagian_atas, as for any other."""
    from dockit.codegen.spec import penutup as p
    warnings = []
    elements = [
        {"tipe": "rekap", "id": "rekap_1", "y": 100.0, "x": 10.0, "w": 90.0, "x_nilai": 60.0,
         "baris": [{"tinggi": 5.0, "label": "IPK", "label_en": "GPA", "isi": "3.5"}]},
        {"tipe": "judul_ta", "id": "judul_ta", "y": 106.0, "x": 10.0, "w": 180.0, "w_label": 40.0,
         "x_isi": 52.0, "min_tinggi": 12.0, "label": "Judul", "isi": "X"},
        {"tipe": "tabel_daftar", "id": "daftar_skala_nilai", "y": 124.0, "x": 10.0, "sumber": "skala_nilai",
         "h_baris": 4.0, "h_header": 5.0, "kolom": [{"isi": "{nhuruf}", "w": 12.0}], "_tinggi": 17.0},
        {"tipe": "teks", "y": 124.0, "x": 120.0, "h": 3.7, "isi": "Kota"},
    ]
    block = p.compose(elements, 95.0, warnings=warnings)
    assert [e["tipe"] for e in block["elemen"]] == ["rekap", "judul_ta", "grup"]
    assert [e["tipe"] for e in block["elemen"][2]["elemen"]] == ["tabel_daftar", "teks"]
    assert [e["y"] for e in block["elemen"][2]["elemen"]] == [0.0, 0.0]
    assert block["bagian_atas"] == 2
    assert not any("tabel_daftar tidak boleh di dalam grup" in w for w in warnings)
    assert p._bottom(elements[2]) == 141.0
