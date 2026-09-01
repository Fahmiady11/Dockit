"""Minimal excerpts for the fields deterministic rules could not reach.

A slice is the smallest region plausibly containing the field: blocks near
any anchor the strategy mentions, or the highest-signal page otherwise.
"""

import re

from ..tokens import est_tokens

DEFAULT_MAX_TOKENS = 250


def _hints(spec: dict) -> list[str]:
    """Words worth searching for, drawn from the field's own strategies."""
    words: list[str] = []
    for strategy in spec.get("strategies", []):
        if "anchor" in strategy:
            words.append(strategy["anchor"])
        if "regex" in strategy:
            words += re.findall(r"[A-Za-z]{3,}", strategy["regex"])
        if "table_cell" in strategy:
            words.append(strategy["table_cell"].get("row_contains", ""))
    return [w for w in dict.fromkeys(words) if w]


def _score(text: str, hints: list[str], name: str) -> int:
    lowered = text.lower()
    score = sum(3 for hint in hints if hint.lower() in lowered)
    score += sum(1 for part in name.split("_") if part and part in lowered)
    return score


def _wrapped(block: dict) -> str:
    """The block as it actually appears in the written slice body, comment
    marker included -- what the budget must be measured against, not just
    the bare block text."""
    return f"<!-- page {block['page']} block {block['id']} -->\n{block['text']}"


def write_slices(pack, schema: dict, unresolved: list[str], ctx, *,
                 max_tokens_each: int = DEFAULT_MAX_TOKENS) -> dict[str, str]:
    written: dict[str, str] = {}
    for name in unresolved:
        spec = schema["fields"][name]
        hints = _hints(spec)
        header = (f"# slice for field: {name}\n"
                  f"type: {spec['type']}\n"
                  f"hints tried: {', '.join(hints) or 'none'}\n\n")
        # The header (and each block's own comment marker) is real content
        # that counts against the field's token budget -- reserve room for
        # it up front instead of only budgeting the bare block text, or the
        # written file can land over max_tokens_each.
        budget = max(max_tokens_each - est_tokens(header), 0)
        ranked = sorted(ctx.blocks,
                        key=lambda b: _score(b["text"], hints, name),
                        reverse=True)
        chosen, used = [], 0
        for block in ranked:
            score = _score(block["text"], hints, name)
            if chosen and score <= 0:
                # Once we've picked up at least one plausibly-relevant
                # block, stop padding the slice with blocks that carry no
                # signal at all just because there's budget left.
                break
            cost = est_tokens(_wrapped(block))
            if used + cost > budget:
                continue
            chosen.append(block)
            used += cost
            if used >= budget * 0.8:
                break
        if not chosen and ranked:
            chosen = ranked[:1]
        body = "\n\n".join(_wrapped(b)
                           for b in sorted(chosen, key=lambda b: (b["page"], b["order"])))
        pack.write_slice(name, header + body + "\n")
        written[name] = f"{pack.root}/slices/{name}.md"
    return written
