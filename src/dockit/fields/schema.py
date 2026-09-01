"""Load and validate a field schema."""

import json
from pathlib import Path

from ..errors import DockitError
from .coerce import TYPES
from .strategies import KINDS


def validate(data: dict) -> None:
    if not isinstance(data, dict) or "fields" not in data:
        raise DockitError("BAD_INPUT", "schema must be an object with a 'fields' key",
                          hint="see schemas/generic.json for a template")
    for name, spec in data["fields"].items():
        if spec.get("type") not in TYPES:
            raise DockitError(
                "BAD_INPUT", f"field {name!r} has type {spec.get('type')!r}",
                hint=f"use one of {', '.join(TYPES)}")
        if not spec.get("strategies"):
            raise DockitError("BAD_INPUT", f"field {name!r} has no strategies",
                              hint=f"add at least one of {', '.join(sorted(KINDS))}")
        for strategy in spec["strategies"]:
            if not any(k in strategy for k in KINDS):
                raise DockitError(
                    "BAD_INPUT",
                    f"field {name!r} has a strategy with no known kind: {sorted(strategy)}",
                    hint=f"use one of {', '.join(sorted(KINDS))}")


def load(path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise DockitError("NOT_FOUND", f"no schema at {path}",
                          hint="list bundled schemas with `ls schemas/`")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DockitError("BAD_INPUT", f"{path.name} is not valid JSON: {exc}")
    validate(data)
    return data
