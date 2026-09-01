"""Validate skills against the Agent Skills specification.

Checked: name pattern and directory match, description length, body length,
and that every referenced file exists. No YAML dependency; the frontmatter
we author is flat key/value with an optional nested metadata block.
"""

import re
import sys
from pathlib import Path

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_BODY_LINES = 500


def parse_frontmatter(path) -> dict:
    text = Path(path).read_text(encoding="utf-8")
    if not text.startswith("---"):
        return {}
    _, _, rest = text.partition("---\n")
    block, _, _ = rest.partition("\n---")
    front: dict = {}
    current_key = None
    for line in block.splitlines():
        if not line.strip():
            continue
        if line.startswith("  ") and current_key:
            front.setdefault(current_key, {})
            sub_key, _, sub_value = line.strip().partition(":")
            if isinstance(front[current_key], dict):
                front[current_key][sub_key.strip()] = sub_value.strip().strip('"')
            continue
        key, _, value = line.partition(":")
        current_key = key.strip()
        front[current_key] = value.strip().strip('"')
    return front


def validate_skill(path) -> list[str]:
    path = Path(path)
    problems: list[str] = []
    skill_md = path / "SKILL.md"
    if not skill_md.is_file():
        return [f"{path}: no SKILL.md"]

    front = parse_frontmatter(skill_md)
    name = front.get("name", "")
    if not name:
        problems.append("missing name")
    else:
        if not NAME_RE.match(name):
            problems.append(f"name {name!r} must be lowercase, hyphen-separated")
        if len(name) > MAX_NAME:
            problems.append(f"name exceeds {MAX_NAME} characters")
        if name != path.name:
            problems.append(f"name {name!r} does not match directory {path.name!r}")

    description = front.get("description", "")
    if not description:
        problems.append("missing description")
    elif len(description) > MAX_DESCRIPTION:
        problems.append(f"description exceeds {MAX_DESCRIPTION} characters")

    body = skill_md.read_text(encoding="utf-8")
    if len(body.splitlines()) >= MAX_BODY_LINES:
        problems.append(f"SKILL.md is {len(body.splitlines())} lines; "
                        f"keep it under {MAX_BODY_LINES}")

    for target in re.findall(r"\]\((references/[^)]+)\)", body):
        if not (path / target).is_file():
            problems.append(f"broken reference: {target}")
    return problems


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    root = Path(argv[0]) if argv else Path("skills")
    failed = False
    for skill in sorted(p for p in root.iterdir() if p.is_dir()):
        problems = validate_skill(skill)
        status = "ok" if not problems else "FAIL"
        print(f"{status} {skill.name}")
        for problem in problems:
            print(f"     - {problem}")
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
