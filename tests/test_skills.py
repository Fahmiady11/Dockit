import re
from pathlib import Path

import pytest

from dockit.tools import validate_skills

SKILLS = Path(__file__).resolve().parent.parent / "skills"
NAMES = ["doc-ingest", "doc-extract", "doc-convert", "pdf-codegen", "pdf-ops"]
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


@pytest.mark.parametrize("name", NAMES)
def test_every_skill_validates(name):
    assert validate_skills.validate_skill(SKILLS / name) == []


@pytest.mark.parametrize("name", NAMES)
def test_frontmatter_matches_the_spec(name):
    front = validate_skills.parse_frontmatter(SKILLS / name / "SKILL.md")
    assert front["name"] == name
    assert NAME_RE.match(front["name"]) and len(front["name"]) <= 64
    assert 1 <= len(front["description"]) <= 1024
    assert "compatibility" in front


@pytest.mark.parametrize("name", NAMES)
def test_body_stays_under_the_progressive_disclosure_budget(name):
    body = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    assert len(body.splitlines()) < 500


@pytest.mark.parametrize("name", NAMES)
def test_descriptions_carry_trigger_keywords(name):
    description = validate_skills.parse_frontmatter(
        SKILLS / name / "SKILL.md")["description"].lower()
    assert "use when" in description or "use for" in description


def test_referenced_files_all_exist():
    for name in NAMES:
        body = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
        for target in re.findall(r"\]\((references/[^)]+)\)", body):
            assert (SKILLS / name / target).is_file(), f"{name} -> {target}"


def test_no_skill_mentions_an_agpl_backend():
    for name in NAMES:
        text = " ".join(p.read_text(encoding="utf-8")
                        for p in (SKILLS / name).rglob("*.md"))
        assert "ghostscript" not in text.lower()
        assert "pymupdf" not in text.lower() or "AGPL" in text


def test_validator_rejects_a_broken_skill(tmp_path):
    bad = tmp_path / "Bad-Name"
    bad.mkdir()
    (bad / "SKILL.md").write_text("---\nname: mismatch\n---\nbody\n")
    problems = validate_skills.validate_skill(bad)
    assert any("name" in p for p in problems)
    assert any("description" in p for p in problems)
