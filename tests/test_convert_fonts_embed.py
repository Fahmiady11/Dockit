from pathlib import Path

import pytest

from dockit.convert import fonts_embed as fe
from dockit.docpack import DocPack


def _pack(tmp_path, fonts=()):
    pack = DocPack.create(tmp_path / "dp")
    for record in fonts:
        (pack.root / "fonts").mkdir(exist_ok=True)
        (pack.root / record["file"]).write_bytes(b"\0" * 16)
    pack.write_manifest({"version": 4, "source": "x.pdf", "sha256": "x", "pages": 0,
                         "kind": "pdf", "ocr": None, "toc": [], "pages_index": [],
                         "tables": [], "warnings": [], "fonts": list(fonts)})
    return pack


def test_a_free_face_the_pdf_carried_is_tier_one(tmp_path):
    pack = _pack(tmp_path, [{"family": "NotoSans", "bold": False, "italic": False,
                             "file": "fonts/NotoSans.ttf", "glyphs": 120,
                             "ascii_coverage": 0.95, "fs_type": 0}])
    plan = fe.plan_for("NotoSans", pack, vendor_dir=None)
    assert plan.tier == 1
    assert plan.files["regular"] == pack.root / "fonts/NotoSans.ttf"


def test_a_thin_subset_is_not_tier_one(tmp_path):
    pack = _pack(tmp_path, [{"family": "NotoSans", "bold": False, "italic": False,
                             "file": "fonts/NotoSans.ttf", "glyphs": 20,
                             "ascii_coverage": 0.3, "fs_type": 0}])
    plan = fe.plan_for("NotoSans", pack, vendor_dir=None)
    assert plan is None or plan.tier != 1


def test_a_proprietary_face_is_never_tier_one_even_when_carried(tmp_path):
    pack = _pack(tmp_path, [{"family": "Segoe UI", "bold": False, "italic": False,
                             "file": "fonts/SegoeUI.ttf", "glyphs": 200,
                             "ascii_coverage": 1.0, "fs_type": 0}])
    plan = fe.plan_for("Segoe UI", pack, vendor_dir=None)
    assert plan is None or plan.tier != 1


def test_a_restricted_fs_type_is_not_embedded(tmp_path):
    pack = _pack(tmp_path, [{"family": "NotoSans", "bold": False, "italic": False,
                             "file": "fonts/NotoSans.ttf", "glyphs": 200,
                             "ascii_coverage": 1.0, "fs_type": 2}])
    plan = fe.plan_for("NotoSans", pack, vendor_dir=None)
    assert plan is None or plan.tier != 1


def test_segoe_ui_maps_to_selawik_from_the_vendor_dir(tmp_path):
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    for cut in ("Regular", "Bold", "Italic", "BoldItalic"):
        (vendor / f"Selawik-{cut}.ttf").write_bytes(b"\0" * 16)
    plan = fe.plan_for("Segoe UI", _pack(tmp_path), vendor_dir=vendor)
    assert plan.tier == 2
    assert plan.family == "Selawik"
    assert plan.files["regular"] == vendor / "Selawik-Regular.ttf"
    assert plan.files["bolditalic"] == vendor / "Selawik-BoldItalic.ttf"


def test_a_free_face_the_pdf_subsetted_is_embedded_as_itself_from_the_vendor_dir(tmp_path):
    """tes8 carries LiberationSans at ascii_coverage 0.65: too thin for
    tier 1, but the full face is in vendor/fonts and IS the source's
    widths -- tier 2 as itself, never the class fallback."""
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    (vendor / "LiberationSans-Regular.ttf").write_bytes(b"\0" * 16)
    (vendor / "LiberationSans-Bold.ttf").write_bytes(b"\0" * 16)
    pack = _pack(tmp_path, [{"family": "LiberationSans", "bold": False, "italic": False,
                             "file": "fonts/LiberationSans.ttf", "glyphs": 60,
                             "ascii_coverage": 0.6, "fs_type": 0}])
    plan = fe.plan_for("LiberationSans", pack, vendor_dir=vendor)
    assert plan.tier == 2
    assert plan.family == "LiberationSans"
    assert plan.files["regular"] == vendor / "LiberationSans-Regular.ttf"
    assert plan.files["bold"] == vendor / "LiberationSans-Bold.ttf"


def test_a_free_face_is_embedded_as_itself_from_fontconfig_under_the_pdf_spelling(tmp_path, monkeypatch):
    """The PDF spells it 'LiberationSans'; fontconfig answers 'Liberation
    Sans'. The two are one `webfonts._key`, and the answer is accepted."""
    real = tmp_path / "LiberationSans-Regular.ttf"
    real.write_bytes(b"\0" * 16)

    class _Out:
        stdout = f"Liberation Sans|{real}"

    monkeypatch.setattr(fe.shutil, "which", lambda name: "/usr/bin/fc-match")
    monkeypatch.setattr(fe.subprocess, "run", lambda *a, **k: _Out())
    plan = fe.plan_for("LiberationSans", _pack(tmp_path), vendor_dir=tmp_path / "empty")
    assert plan.tier == 2 and plan.files["regular"] == real


def _fc_answers(monkeypatch, stdout):
    class _Out:
        pass
    _Out.stdout = stdout
    monkeypatch.setattr(fe.shutil, "which", lambda name: "/usr/bin/fc-match")
    monkeypatch.setattr(fe.subprocess, "run", lambda *a, **k: _Out())


def test_fontconfig_s_answer_must_be_the_whole_family_not_a_superstring(tmp_path, monkeypatch):
    """'Noto Sans CJK JP' contains 'Noto Sans' and is a different face
    in a collection no docx can carry; a substring test took it."""
    real = tmp_path / "NotoSansCJK-Regular.ttc"
    real.write_bytes(b"\0" * 16)
    _fc_answers(monkeypatch, f"Noto Sans CJK JP|{real}")
    assert fe.vendor_font("Noto Sans", tmp_path / "empty") == {}


def test_fontconfig_s_answer_is_matched_per_listed_name(tmp_path, monkeypatch):
    """`%{family}` lists every name the face has, comma-separated."""
    real = tmp_path / "NotoSansMono-Regular.ttf"
    real.write_bytes(b"\0" * 16)
    _fc_answers(monkeypatch, f"Noto Sans Mono,Noto Mono|{real}")
    files = fe.vendor_font("Noto Mono", tmp_path / "empty")
    assert files["regular"] == real


def test_a_collection_file_is_never_taken_from_fontconfig(tmp_path, monkeypatch):
    real = tmp_path / "NotoSans.ttc"
    real.write_bytes(b"\0" * 16)
    _fc_answers(monkeypatch, f"Noto Sans|{real}")
    assert fe.vendor_font("Noto Sans", tmp_path / "empty") == {}


def test_a_file_fonttools_cannot_open_measures_nothing_and_warns_once(tmp_path):
    import warnings
    bad = tmp_path / "NotoSans-Regular.ttf"
    bad.write_bytes(b"\0" * 16)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assert fe.text_width("abc", 9.0, bad) is None
        assert fe.width_fit("abc", 9.0, 10.0, bad) is None
        assert fe.text_width("abc", 9.0, bad) is None
    ours = [w for w in caught if "cannot be measured" in str(w.message)]
    assert len(ours) == 1 and len(caught) == 1, [str(w.message) for w in caught]


def test_a_proprietary_face_is_never_embedded_as_itself(tmp_path, monkeypatch):
    """Even when fontconfig has the real Segoe UI: it is not on
    FREE_FAMILIES, so tier 2a does not apply, and with no Selawik and a
    fontconfig that answers Segoe UI for everything nothing else does."""
    real = tmp_path / "segoeui.ttf"
    real.write_bytes(b"\0" * 16)

    class _Out:
        stdout = f"Segoe UI|{real}"

    monkeypatch.setattr(fe.shutil, "which", lambda name: "/usr/bin/fc-match")
    monkeypatch.setattr(fe.subprocess, "run", lambda *a, **k: _Out())
    plan = fe.plan_for("Segoe UI", _pack(tmp_path), vendor_dir=tmp_path / "empty")
    assert plan is None or (plan.family != "Segoe UI" and real not in plan.files.values())


def test_an_unknown_face_falls_back_to_its_class(tmp_path):
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    (vendor / "NotoSerif-Regular.ttf").write_bytes(b"\0" * 16)
    plan = fe.plan_for("PlayfairDisplay", _pack(tmp_path), vendor_dir=vendor)
    assert plan.tier == 3
    assert plan.family == "Noto Serif"
    # Vendor file takes precedence for regular; other cuts may come from fontconfig
    # if the system has Noto Serif installed -- we assert the paths exist, not the dict size.
    assert plan.files["regular"] == vendor / "NotoSerif-Regular.ttf"
    assert all(p.is_file() for p in plan.files.values())


def test_vendor_dir_partial_fill_fontconfig_fills_gaps(tmp_path):
    # Vendor dir has only regular; fontconfig should fill bold/italic/bolditalic
    # if available and the family matches (not a substitute).
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    (vendor / "NotoSans-Regular.ttf").write_bytes(b"\0" * 16)
    files = fe.vendor_font("Noto Sans", vendor)
    assert files["regular"] == vendor / "NotoSans-Regular.ttf"
    # Check if fontconfig is available and answers "Noto Sans" for bold
    import shutil
    import subprocess
    if shutil.which("fc-match"):
        out = subprocess.run(
            ["fc-match", "-f", "%{family}|%{file}", "Noto Sans:bold"],
            capture_output=True, text=True)
        answered, _, path = out.stdout.partition("|")
        if "noto sans" in answered.lower():
            # fontconfig found it, so bold should be present
            assert "bold" in files
        else:
            pytest.skip(f"fc-match answered {answered} (not Noto Sans), skipping bold assertion")
    else:
        pytest.skip("fc-match not available")


def test_nothing_available_means_no_plan(tmp_path, monkeypatch):
    """With no vendor files and no fontconfig, an unknown family has
    nothing to embed. fontconfig is removed rather than trusted absent:
    every developer box has Noto Sans, which is exactly tier 3's answer."""
    monkeypatch.setattr(fe.shutil, "which", lambda name: None)
    assert fe.plan_for("Wholly Unknown", _pack(tmp_path), vendor_dir=tmp_path / "empty") is None


def test_an_unknown_face_takes_the_system_fallback_when_fontconfig_has_it(tmp_path):
    """The same family on a box whose fontconfig answers 'Noto Sans': tier 3."""
    if fe.shutil.which("fc-match") is None:
        pytest.skip("fc-match not installed")
    answered = fe.vendor_font("Noto Sans", None)
    if "regular" not in answered:
        pytest.skip("fontconfig has no Noto Sans")
    plan = fe.plan_for("Wholly Unknown", _pack(tmp_path), vendor_dir=tmp_path / "empty")
    assert plan is not None and plan.tier == 3 and plan.family == "Noto Sans"


def test_vendor_dir_is_the_repo_s_vendor_fonts():
    assert fe.VENDOR_DIR.name == "fonts" and fe.VENDOR_DIR.parent.name == "vendor"


def _dejavu():
    path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not path.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    return path


def test_text_width_reads_the_files_own_advances():
    width = fe.text_width("Hal 1 dari 2", 9.0, _dejavu())
    assert width is not None
    # DejaVu Sans is a wide face: 'Hal 1 dari 2' at 9pt is ~54pt there
    # against 45.4pt of Segoe UI ink; the exact figure is the file's.
    assert 50.0 < width < 60.0


def test_a_ratio_within_half_a_percent_writes_nothing():
    width = fe.text_width("Hal 1 dari 2", 9.0, _dejavu())
    assert fe.width_fit("Hal 1 dari 2", 9.0, width * 1.003, _dejavu()) is None


def test_a_narrower_ink_scales_the_run_down_and_spends_the_rest_as_spacing():
    width = fe.text_width("Hal 1 dari 2", 9.0, _dejavu())
    w_pct, spacing = fe.width_fit("Hal 1 dari 2", 9.0, width * 0.85, _dejavu())
    assert w_pct == 85
    # 12 characters; the remainder after whole-percent scaling is spread
    # over 11 gaps, in twips (20 per pt), and is small.
    assert -6 <= spacing <= 6


def test_a_character_the_file_lacks_makes_the_run_unmeasurable():
    assert fe.text_width("中", 9.0, _dejavu()) is None
    assert fe.width_fit("中", 9.0, 10.0, _dejavu()) is None
