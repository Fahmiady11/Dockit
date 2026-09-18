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


def test_an_unknown_face_falls_back_to_its_class(tmp_path):
    vendor = tmp_path / "vendor"
    vendor.mkdir()
    (vendor / "NotoSerif-Regular.ttf").write_bytes(b"\0" * 16)
    plan = fe.plan_for("PlayfairDisplay", _pack(tmp_path), vendor_dir=vendor)
    assert plan.tier == 3
    assert plan.family == "Noto Serif"
    assert plan.files == {"regular": vendor / "NotoSerif-Regular.ttf"}


def test_nothing_available_means_no_plan(tmp_path):
    assert fe.plan_for("Wholly Unknown", _pack(tmp_path), vendor_dir=tmp_path / "empty") is None
