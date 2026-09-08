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
    """`({run text: "$name"}, warnings)` for the fields that bind cleanly.

    A run text can be claimed by at most one field. Two fields that each,
    independently, match exactly one (the same) run would otherwise both
    "succeed" and the second assignment into `bindings` would silently
    overwrite the first -- the field that lost would vanish with nothing
    reported, which is worse than the multi-match case because there the
    ambiguity is at least surfaced. So claims are tracked across the whole
    call, not per field, and the loser is warned, not dropped quietly.
    """
    bindings: dict[str, str] = {}
    warnings: list[str] = []
    claimed_by: dict[str, str] = {}  # run text -> "$name" that already claimed it
    for name, hit in sorted(resolved.items()):
        wanted = str(hit["value"]).strip()
        if not wanted:
            warnings.append(f"field {name}: value is empty; no placeholder "
                            "emitted")
            continue
        matches = [op["text"] for op in run_ops if op["text"].strip() == wanted]
        if not matches:
            warnings.append(f"field {name}: value not found in page text; "
                            "no placeholder emitted")
            continue
        if len(matches) > 1:
            warnings.append(f"field {name}: value matches {len(matches)} runs; "
                            "left as a literal")
            continue
        text = matches[0]
        if text in claimed_by:
            warnings.append(f"field {name}: value already bound to "
                            f"{claimed_by[text]}; left as a literal")
            continue
        bindings[text] = f"${name}"
        claimed_by[text] = f"${name}"
    return bindings, warnings
