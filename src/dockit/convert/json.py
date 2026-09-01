"""docpack -> canonical document tree, or -> resolved field shape."""

import json as jsonlib
from pathlib import Path

TREE_VERSION = 1


def to_json(pack, out, *, schema=None) -> Path:
    out = Path(out)
    manifest = pack.manifest()

    if schema:
        from .. import fields as field_module
        from ..fields.schema import load

        loaded = load(schema)
        result = field_module.resolve(pack, loaded)
        payload = {"version": TREE_VERSION, "schema": loaded["name"],
                   "source": manifest["source"], **result}
    else:
        tables_by_page: dict[int, list[dict]] = {}
        for entry in manifest.get("tables", []):
            tables_by_page.setdefault(entry["page"], []).append(entry)
        payload = {
            "version": TREE_VERSION,
            "source": manifest["source"],
            "kind": manifest["kind"],
            "toc": manifest.get("toc", []),
            "pages": [{
                "n": page["n"],
                "blocks": pack.page_blocks(page["n"]),
                "tables": [{
                    "id": entry["id"],
                    "rows": pack.table_rows(entry["id"]),
                    "row_count": entry.get("row_count"),
                    "continues": entry.get("continues"),
                    "suspect": entry.get("suspect"),
                } for entry in tables_by_page.get(page["n"], [])],
            } for page in manifest["pages_index"]],
        }

    out.write_text(jsonlib.dumps(payload, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    return out
