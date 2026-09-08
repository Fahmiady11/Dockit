"""Resolved field values -> PHP variables in template output.

Binding is by EXACT text equality after stripping, never substring. A
substring match on a short value -- a year, a two-digit day -- would rewrite
fragments of unrelated sentences, and a wrong placeholder in a template is
harder to notice than a missing one.

Position is not used because it is not reliably available: `fields.resolve`
fills `source.bbox` only from a bbox strategy, so regex, anchor and
table-cell strategies leave it None.
"""


def bind(run_ops: list[dict], resolved: dict) -> tuple[dict[str, str], list[str]]:
    """`({run text: "$name"}, warnings)` for the fields that bind cleanly."""
    bindings: dict[str, str] = {}
    warnings: list[str] = []
    for name, hit in sorted(resolved.items()):
        wanted = str(hit["value"]).strip()
        matches = [op["text"] for op in run_ops if op["text"].strip() == wanted]
        if not matches:
            warnings.append(f"field {name}: value not found in page text; "
                            "no placeholder emitted")
            continue
        if len(matches) > 1:
            warnings.append(f"field {name}: value matches {len(matches)} runs; "
                            "left as a literal")
            continue
        bindings[matches[0]] = f"${name}"
    return bindings, warnings
