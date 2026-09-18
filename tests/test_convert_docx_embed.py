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


def _dejavu():
    path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    if not path.is_file():
        pytest.skip("DejaVuSans.ttf not installed")
    return path


def test_obfuscation_is_its_own_inverse_and_touches_32_bytes_only():
    data = bytes(range(256)) * 2
    key = "{" + str(uuid.uuid4()).upper() + "}"
    out = fe.obfuscate(data, key)
    assert out[32:] == data[32:]
    assert out[:32] != data[:32]
    assert fe.obfuscate(out, key) == data


def test_a_plan_is_embedded_under_the_source_face_name(tmp_path):
    document = Document()
    run = document.add_paragraph().add_run("x")
    run.font.name = "Segoe UI"
    plans = {"Segoe UI": fe.Plan(2, "Selawik", {"regular": _dejavu(), "bold": _dejavu()})}

    mapping = dx.embed_fonts(document, plans)
    out = tmp_path / "e.docx"
    document.save(str(out))

    assert mapping == {"Segoe UI": "Segoe UI"}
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


def test_the_fallback_embeds_under_the_clone_name_and_rewrites_runs(tmp_path):
    document = Document()
    run = document.add_paragraph().add_run("x")
    run.font.name = "Segoe UI"
    plans = {"Segoe UI": fe.Plan(2, "Selawik", {"regular": _dejavu()})}

    mapping = dx.embed_fonts(document, plans, embed_under_source_name=False)
    out = tmp_path / "e.docx"
    document.save(str(out))

    assert mapping == {"Segoe UI": "Selawik"}
    assert run.font.name == "Selawik"
    with zipfile.ZipFile(out) as z:
        table = etree.fromstring(z.read("word/fontTable.xml"))
        assert table.find("w:font[@w:name='Selawik']/w:embedRegular", NS) is not None


def test_two_source_families_sharing_a_clone_embed_the_cut_once(tmp_path):
    document = Document()
    document.add_paragraph().add_run("x").font.name = "Calibri"
    document.add_paragraph().add_run("y").font.name = "Cambria"
    plans = {
        "Calibri": fe.Plan(2, "Carlito", {"regular": _dejavu()}),
        "Cambria": fe.Plan(2, "Carlito", {"regular": _dejavu()}),
    }

    mapping = dx.embed_fonts(document, plans, embed_under_source_name=False)
    out = tmp_path / "e.docx"
    document.save(str(out))

    assert mapping == {"Calibri": "Carlito", "Cambria": "Carlito"}
    with zipfile.ZipFile(out) as z:
        odttf = [n for n in z.namelist() if n.startswith("word/fonts/")]
        assert len(odttf) == 1
        table = etree.fromstring(z.read("word/fontTable.xml"))
        entries = table.findall("w:font[@w:name='Carlito']/w:embedRegular", NS)
        assert len(entries) == 1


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
