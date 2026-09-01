"""Propose a schema from a sample docpack.

Output is a starting point for a human, not a finished schema: every label
that looks like `Something: value` becomes a candidate field.
"""

import re

from .strategies import Context

_LABEL = re.compile(r"^\s*([A-Za-z][A-Za-z /]{2,30}?)\s*[:\-]\s*(\S.*)$")
_DATEISH = re.compile(r"\d{1,4}[-/ ][A-Za-z0-9]{1,9}[-/ ]\d{2,4}")
_MONEYISH = re.compile(r"[A-Z$€£]{0,3}\s*\d[\d.,]*\d")


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_")


def _guess_type(value: str) -> str:
    if _DATEISH.search(value):
        return "date"
    if _MONEYISH.fullmatch(value.strip()):
        return "money"
    return "string"


def from_docpack(pack, *, name: str = "draft") -> dict:
    ctx = Context(pack)
    fields: dict[str, dict] = {}

    for block in ctx.blocks:
        for line in block["text"].splitlines():
            match = _LABEL.match(line)
            if not match:
                continue
            label, value = match.group(1), match.group(2)
            key = _slug(label)
            if not key or key in fields:
                continue
            fields[key] = {
                "type": _guess_type(value),
                "strategies": [
                    {"regex": rf"{re.escape(label)}\s*[:\-]?\s*(.+)"},
                    {"anchor": label, "dir": "right"},
                ],
            }

    for entry in ctx.tables:
        key = _slug("_".join(entry["header"][:2]) or "table")
        fields.setdefault(key, {
            "type": "table",
            "strategies": [{"table_with_header": entry["header"][:2]}],
        })

    if not fields:
        fields["title"] = {"type": "string",
                           "strategies": [{"regex": r"^#+\s*(.+)$", "page": "first"}]}
    return {"name": name, "description": f"scaffolded from {pack.manifest()['source']}",
            "fields": fields}
