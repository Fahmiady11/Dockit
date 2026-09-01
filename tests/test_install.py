import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAMES = {"doc-ingest", "doc-extract", "doc-convert", "pdf-codegen", "pdf-ops"}


def test_dry_run_changes_nothing(tmp_path):
    done = subprocess.run(["bash", str(ROOT / "install.sh"), "--dry-run",
                           "--home", str(tmp_path)],
                          capture_output=True, text=True)
    assert done.returncode == 0
    assert not (tmp_path / ".claude").exists()
    assert "doc-ingest" in done.stdout


def test_install_symlinks_into_both_roots(tmp_path):
    subprocess.run(["bash", str(ROOT / "install.sh"), "--home", str(tmp_path)],
                   capture_output=True, text=True, check=True)
    for root in (tmp_path / ".claude" / "skills", tmp_path / ".agents" / "skills"):
        assert {p.name for p in root.iterdir()} == NAMES
        assert all(p.is_symlink() for p in root.iterdir())


def test_install_is_idempotent(tmp_path):
    for _ in range(2):
        subprocess.run(["bash", str(ROOT / "install.sh"), "--home", str(tmp_path)],
                       capture_output=True, text=True, check=True)
    assert len(list((tmp_path / ".claude" / "skills").iterdir())) == 5


def test_project_mode_installs_locally(tmp_path):
    subprocess.run(["bash", str(ROOT / "install.sh"), "--project",
                    "--target", str(tmp_path)],
                   capture_output=True, text=True, check=True)
    assert {p.name for p in (tmp_path / ".claude" / "skills").iterdir()} == NAMES
    assert {p.name for p in (tmp_path / ".agents" / "skills").iterdir()} == NAMES


def test_uninstall_removes_only_our_symlinks(tmp_path):
    subprocess.run(["bash", str(ROOT / "install.sh"), "--home", str(tmp_path)],
                   check=True, capture_output=True)
    stranger = tmp_path / ".claude" / "skills" / "someone-elses"
    stranger.mkdir()
    subprocess.run(["bash", str(ROOT / "install.sh"), "--uninstall",
                    "--home", str(tmp_path)], check=True, capture_output=True)
    assert {p.name for p in (tmp_path / ".claude" / "skills").iterdir()} == \
        {"someone-elses"}


def test_plugin_manifest_is_valid_json():
    manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] and manifest["version"]


def test_agents_md_points_at_the_cli_without_duplicating_the_skills():
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "bin/dockit" in text
    assert "manifest.json" in text
    assert len(text.splitlines()) < 60


def test_every_documented_command_line_puts_max_tokens_before_the_subcommand():
    """`--max-tokens` is a top-level argument. A quickstart line that shows
    it after the subcommand fails with BAD_INPUT -- and AGENTS.md is read by
    exactly the agents with no other documentation to fall back on."""
    known = {"ingest", "outline", "grep", "slice", "table", "fields",
             "fields-learn", "schema-new", "convert", "codegen", "split",
             "insert", "merge", "compare", "compress", "rasterize", "doctor"}
    docs = [ROOT / "AGENTS.md", ROOT / "README.md"]
    docs += sorted((ROOT / "examples").glob("*.md"))
    docs += sorted((ROOT / "skills").glob("*/SKILL.md"))
    for doc in docs:
        for line in doc.read_text(encoding="utf-8").splitlines():
            words = line.strip().split()
            if "--max-tokens" not in words:
                continue
            if not any(w.endswith("dockit") for w in words):
                continue  # prose, not an invocation
            binary = next(i for i, w in enumerate(words) if w.endswith("dockit"))
            subcommands = [i for i, w in enumerate(words[binary + 1:], binary + 1)
                           if w in known]
            if not subcommands:
                continue
            assert words.index("--max-tokens") < subcommands[0], \
                f"{doc.name}: --max-tokens must precede the subcommand: {line.strip()}"


def test_the_mit_claim_is_backed_by_a_licence_file():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License")
    assert "Copyright (c)" in text
    assert "WITHOUT WARRANTY OF ANY KIND" in text
    assert "MIT-licensed" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_pyproject_declares_the_same_licence():
    import tomllib

    project = tomllib.loads(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["license"] == "MIT"
    assert "LICENSE" in project["license-files"]


def test_every_example_names_a_real_command():
    known = {"ingest", "outline", "grep", "slice", "table", "fields",
             "fields-learn", "schema-new", "convert", "codegen", "split",
             "insert", "merge", "compare", "compress", "rasterize", "doctor"}
    for example in (ROOT / "examples").glob("*.md"):
        for line in example.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("dockit "):
                assert stripped.split()[1] in known, f"{example.name}: {stripped}"
