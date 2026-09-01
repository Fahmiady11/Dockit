"""The four commands allowed to hand document text back to the agent.

Everything they return is bounded by max_tokens, and every result says
whether it was truncated so the agent knows to narrow its query rather
than raise the budget.
"""

import csv
import io
import re

from .docpack import table_with_header
from .errors import DockitError
from .tokens import est_tokens


_TRUNCATION_MARKER = "\n…[truncated]"


def _budget(text: str, max_tokens: int) -> tuple[str, bool]:
    if est_tokens(text) <= max_tokens:
        return text, False
    # Reserve room for the marker itself so the returned content -- marker
    # included -- never exceeds max_tokens; appending it after a naive
    # full-budget slice can push est_tokens past the cap.
    marker_tokens = est_tokens(_TRUNCATION_MARKER)
    budget_chars = max(0, (max_tokens - marker_tokens) * 4)
    result = text[:budget_chars].rstrip() + _TRUNCATION_MARKER
    if est_tokens(result) > max_tokens:
        result = result[: max_tokens * 4]
    return result, True


def outline(pack) -> list[dict]:
    return pack.manifest().get("toc", [])


def grep(pack, pattern: str, *, context: int = 1, max_tokens: int = 1500,
         ignore_case: bool = True) -> dict:
    try:
        regex = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise DockitError("BAD_INPUT", f"bad pattern {pattern!r}: {exc}",
                          hint="escape regex metacharacters, or quote the string")

    hits, used, truncated = [], 0, False
    for page in pack.manifest()["pages_index"]:
        lines = pack.page_md(page["n"]).splitlines()
        for index, line in enumerate(lines):
            if not regex.search(line):
                continue
            lo, hi = max(0, index - context), min(len(lines), index + context + 1)
            snippet = "\n".join(lines[lo:hi]).strip()
            cost = est_tokens(snippet)
            if used + cost > max_tokens:
                truncated = True
                break
            hits.append({"page": page["n"], "line": index + 1, "snippet": snippet})
            used += cost
        if truncated:
            break
    return {"pattern": pattern, "hits": hits, "est_tokens": used,
            "truncated": truncated}


def slice_pages(pack, pages, *, max_tokens: int = 1500) -> dict:
    parts = []
    for n in pages:
        parts.append(f"<!-- page {n} -->\n{pack.page_md(n)}")
    content, truncated = _budget("\n".join(parts), max_tokens)
    return {"pages": list(pages), "content": content,
            "est_tokens": est_tokens(content), "truncated": truncated}


def table(pack, table_id: str, *, fmt: str = "md") -> str:
    if fmt not in ("md", "csv"):
        raise DockitError("BAD_INPUT", f"unknown table format: {fmt}",
                          hint="use md or csv")
    rows = pack.table_rows(table_id)
    # The manifest, not rows[0], is the authority on the header: a
    # continuation table's CSV is all data. See docpack.table_with_header.
    header, body = table_with_header(pack.table_entry(table_id), rows)
    if fmt == "csv":
        # Round-trippable output. A bare ",".join would corrupt any cell
        # holding a comma or a quote -- the same discipline docpack.
        # write_table already applies when the CSV is written.
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerows(([header] if header else []) + body)
        return buffer.getvalue().rstrip("\n")
    if not header and not body:
        return ""
    out = ["| " + " | ".join(header) + " |",
           "| " + " | ".join("---" for _ in header) + " |"]
    out += ["| " + " | ".join(row) + " |" for row in body]
    return "\n".join(out)
