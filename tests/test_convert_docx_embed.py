import uuid
import zipfile
from pathlib import Path

import pytest
from docx import Document
from docx.oxml.ns import qn
from lxml import etree

from dockit.convert import docx as dx
from dockit.convert import fonts_embed as fe

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W, "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def _dejavu(cut="Regular"):
    path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if cut == "Bold":
        path = path.with_name("DejaVuSans-Bold.ttf")
    if not path.is_file():
        pytest.skip(f"{path.name} not installed")
    return path


def _font_parts(archive):
    return sorted(n for n in archive.namelist() if n.startswith("word/fonts/"))


def test_obfuscation_is_its_own_inverse_and_touches_32_bytes_only():
    data = bytes(range(256)) * 2
    key = "{" + str(uuid.uuid4()).upper() + "}"
    out = fe.obfuscate(data, key)
    assert out[32:] == data[32:]
    assert out[:32] != data[:32]
    assert fe.obfuscate(out, key) == data


def test_a_tier_two_plan_is_embedded_under_the_source_face_name(tmp_path):
    document = Document()
    run = document.add_paragraph().add_run("x")
    run.font.name = "Segoe UI"
    plans = {"Segoe UI": fe.Plan(2, "Selawik", {"regular": _dejavu(), "bold": _dejavu("Bold")})}

    mapping = dx.embed_fonts(document, plans)
    out = tmp_path / "e.docx"
    document.save(str(out))

    assert mapping == {"Segoe UI": "Segoe UI"}
    assert run.font.name == "Segoe UI"
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert "word/fonts/font1.odttf" in names and "word/fonts/font2.odttf" in names
        table = etree.fromstring(z.read("word/fontTable.xml"))
        entry = table.find("w:font[@w:name='Segoe UI']", NS)
        regular = entry.find("w:embedRegular", NS)
        bold = entry.find("w:embedBold", NS)
        assert regular is not None and bold is not None
        assert regular.get(qn("w:fontKey")).startswith("{")
        rels = z.read("word/_rels/fontTable.xml.rels").decode()
        assert regular.get(qn("r:id")) in rels and "fonts/font1.odttf" in rels
        assert b"embedTrueTypeFonts" in z.read("word/settings.xml")
        assert b'Extension="odttf"' in z.read("[Content_Types].xml")
        # The stored file is the obfuscated font: de-obfuscating gives the original.
        stored = z.read("word/fonts/font1.odttf")
        assert fe.obfuscate(stored, regular.get(qn("w:fontKey"))) == _dejavu().read_bytes()


def test_a_tier_three_plan_embeds_under_the_fallback_name_and_rewrites_runs(tmp_path):
    """Word prefers an INSTALLED face of a name over an embedded one, and
    every Windows Word has Segoe UI: under the source name the fitted
    runs would be set in real Segoe UI at Noto Sans's scale."""
    document = Document()
    run = document.add_paragraph().add_run("Hal 1 dari 2")
    run.font.name = "Segoe UI"
    dx.apply_width_fit(run, (87, 0))
    plans = {"Segoe UI": fe.Plan(3, "Noto Sans", {"regular": _dejavu()})}

    mapping = dx.embed_fonts(document, plans)
    out = tmp_path / "e.docx"
    document.save(str(out))

    assert mapping == {"Segoe UI": "Noto Sans"}
    assert run.font.name == "Noto Sans"
    rpr = run._r.rPr
    assert rpr.find(qn("w:w")).get(qn("w:val")) == "87"
    with zipfile.ZipFile(out) as z:
        table = etree.fromstring(z.read("word/fontTable.xml"))
        assert table.find("w:font[@w:name='Noto Sans']/w:embedRegular", NS) is not None
        assert table.find("w:font[@w:name='Segoe UI']/w:embedRegular", NS) is None


def test_the_tier_decides_the_name_per_plan_not_per_document(tmp_path):
    document = Document()
    two = document.add_paragraph().add_run("x")
    two.font.name = "Calibri"
    three = document.add_paragraph().add_run("y")
    three.font.name = "Garamond"
    plans = {"Calibri": fe.Plan(2, "Carlito", {"regular": _dejavu()}),
             "Garamond": fe.Plan(3, "Noto Serif", {"regular": _dejavu("Bold")})}

    mapping = dx.embed_fonts(document, plans)

    assert mapping == {"Calibri": "Calibri", "Garamond": "Noto Serif"}
    assert two.font.name == "Calibri" and three.font.name == "Noto Serif"


def test_two_source_families_sharing_a_clone_embed_the_file_once(tmp_path):
    """Arial and Helvetica both clone to Liberation Sans: two entries
    (each under its source name), ONE part, the same rId and fontKey."""
    document = Document()
    document.add_paragraph().add_run("x").font.name = "Arial"
    document.add_paragraph().add_run("y").font.name = "Helvetica"
    plans = {
        "Arial": fe.Plan(2, "Liberation Sans", {"regular": _dejavu()}),
        "Helvetica": fe.Plan(2, "Liberation Sans", {"regular": _dejavu()}),
    }

    mapping = dx.embed_fonts(document, plans)
    out = tmp_path / "e.docx"
    document.save(str(out))

    assert mapping == {"Arial": "Arial", "Helvetica": "Helvetica"}
    with zipfile.ZipFile(out) as z:
        assert _font_parts(z) == ["word/fonts/font1.odttf"]
        table = etree.fromstring(z.read("word/fontTable.xml"))
        arial = table.find("w:font[@w:name='Arial']/w:embedRegular", NS)
        helvetica = table.find("w:font[@w:name='Helvetica']/w:embedRegular", NS)
        assert arial is not None and helvetica is not None
        assert arial.get(qn("r:id")) == helvetica.get(qn("r:id"))
        assert arial.get(qn("w:fontKey")) == helvetica.get(qn("w:fontKey"))


def test_two_tier_three_families_sharing_a_fallback_collapse_to_one_entry(tmp_path):
    """tes9: Cinzel and Montserrat both fall back to Noto Sans -- one
    entry, one part, both families' runs renamed to it."""
    document = Document()
    cinzel = document.add_paragraph().add_run("x")
    cinzel.font.name = "Cinzel"
    montserrat = document.add_paragraph().add_run("y")
    montserrat.font.name = "Montserrat"
    plans = {
        "Cinzel": fe.Plan(3, "Noto Sans", {"regular": _dejavu(), "bold": _dejavu("Bold")}),
        "Montserrat": fe.Plan(3, "Noto Sans", {"regular": _dejavu(), "bold": _dejavu("Bold")}),
    }

    mapping = dx.embed_fonts(document, plans)
    out = tmp_path / "e.docx"
    document.save(str(out))

    assert mapping == {"Cinzel": "Noto Sans", "Montserrat": "Noto Sans"}
    assert cinzel.font.name == montserrat.font.name == "Noto Sans"
    with zipfile.ZipFile(out) as z:
        assert _font_parts(z) == ["word/fonts/font1.odttf", "word/fonts/font2.odttf"]
        table = etree.fromstring(z.read("word/fontTable.xml"))
        assert len(table.findall("w:font[@w:name='Noto Sans']", NS)) == 1
        assert len(table.findall("w:font[@w:name='Noto Sans']/w:embedRegular", NS)) == 1
        assert len(table.findall("w:font[@w:name='Noto Sans']/w:embedBold", NS)) == 1


def test_a_second_entry_over_the_same_part_can_be_deobfuscated_with_its_key(tmp_path):
    document = Document()
    document.add_paragraph().add_run("x").font.name = "Arial"
    document.add_paragraph().add_run("y").font.name = "Helvetica"
    plans = {"Arial": fe.Plan(2, "Liberation Sans", {"regular": _dejavu()}),
             "Helvetica": fe.Plan(2, "Liberation Sans", {"regular": _dejavu()})}
    dx.embed_fonts(document, plans)
    out = tmp_path / "e.docx"
    document.save(str(out))
    with zipfile.ZipFile(out) as z:
        table = etree.fromstring(z.read("word/fontTable.xml"))
        embed = table.find("w:font[@w:name='Helvetica']/w:embedRegular", NS)
        rels = etree.fromstring(z.read("word/_rels/fontTable.xml.rels"))
        target = next(r.get("Target") for r in rels if r.get("Id") == embed.get(qn("r:id")))
        stored = z.read("word/" + target)
        assert fe.obfuscate(stored, embed.get(qn("w:fontKey"))) == _dejavu().read_bytes()


def test_embedding_the_same_plans_twice_does_not_duplicate_the_embed(tmp_path):
    document = Document()
    run = document.add_paragraph().add_run("x")
    run.font.name = "Segoe UI"
    plans = {"Segoe UI": fe.Plan(2, "Selawik", {"regular": _dejavu()})}

    dx.embed_fonts(document, plans)
    dx.embed_fonts(document, plans)
    out = tmp_path / "e.docx"
    document.save(str(out))

    with zipfile.ZipFile(out) as z:
        odttf = [n for n in z.namelist() if n.startswith("word/fonts/")]
        assert len(odttf) == 1
        table = etree.fromstring(z.read("word/fontTable.xml"))
        entries = table.findall("w:font[@w:name='Segoe UI']/w:embedRegular", NS)
        assert len(entries) == 1


def test_no_plans_leaves_the_package_untouched(tmp_path):
    document = Document()
    document.add_paragraph().add_run("x").font.name = "Segoe UI"
    assert dx.embed_fonts(document, {}) == {}
    out = tmp_path / "e.docx"
    document.save(str(out))
    with zipfile.ZipFile(out) as z:
        assert not any(n.startswith("word/fonts/") for n in z.namelist())
