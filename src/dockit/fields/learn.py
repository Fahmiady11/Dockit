"""Write a working strategy back into the schema.

Learned strategies are appended, never inserted ahead of a hand-written one,
and they carry the sample they came from so a bad generalisation is traceable.
"""

import json
from pathlib import Path

from ..errors import DockitError
from .schema import validate
from .strategies import KINDS


def record(schema_path, field: str, strategy: dict, *, sample: str) -> dict:
    path = Path(schema_path)
    if not path.is_file():
        raise DockitError("NOT_FOUND", f"no schema at {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if field not in data.get("fields", {}):
        raise DockitError("BAD_INPUT", f"schema has no field {field!r}",
                          hint=f"fields are: {', '.join(sorted(data.get('fields', {})))}")
    if not any(k in strategy for k in KINDS):
        raise DockitError("BAD_INPUT", f"not a strategy: {sorted(strategy)}",
                          hint=f"use one of {', '.join(sorted(KINDS))}")

    entry = dict(strategy)
    entry["_learned_from"] = sample
    data["fields"][field]["strategies"].append(entry)
    validate(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return data
