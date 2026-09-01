"""docpack -> one semantic, self-contained HTML file."""

import base64
import html
from pathlib import Path

from ..docpack import table_with_header

_CSS = """
:root { color-scheme: light dark; }
body { margin: 0 auto; max-width: 46rem; padding: 2rem 1rem;
       font: 16px/1.6 system-ui, sans-serif; }
h1, h2 { line-height: 1.25; }
table { border-collapse: collapse; width: 100%; margin: 1rem 0;
        display: block; overflow-x: auto; }
th, td { border: 1px solid currentColor; padding: .35rem .5rem; text-align: left; }
figure { margin: 1.5rem 0; }
img { max-width: 100%; }
.page { border-top: 1px dashed currentColor; margin-top: 2rem; padding-top: 1rem; }
.page:first-of-type { border-top: 0; }
"""


def _table_html(entry, rows) -> str:
    # The header comes from the manifest entry, never blindly from rows[0]:
    # a continuation table's CSV is entirely data rows.
    header, body = table_with_header(entry, rows)
    if not header and not body:
        return ""
    head = "".join(f"<th>{html.escape(c)}</th>" for c in header)
    body_html = "".join(
        "<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in row) + "</tr>"
        for row in body)
    return (f"<table><thead><tr>{head}</tr></thead>"
            f"<tbody>{body_html}</tbody></table>")


def to_html(pack, out, *, embed_images: bool = False) -> Path:
    manifest = pack.manifest()
    tables_by_page: dict[int, list[dict]] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry)

    parts = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             f"<title>{html.escape(str(manifest['source']))}</title>",
             f"<style>{_CSS}</style></head><body>"]

    for page in manifest["pages_index"]:
        parts.append(f'<section class="page" id="page-{page["n"]}">')
        for block in pack.page_blocks(page["n"]):
            if block["role"] == "table":
                # Ingest-internal placeholder text (see
                # ingest/roles.py:make_table_stub_block) -- the real table
                # is rendered separately below from the manifest/CSV data.
                continue
            text = html.escape(block["text"])
            if block["role"] == "heading":
                parts.append(f"<h2>{text}</h2>")
            elif block["text"].strip():
                parts.append("<p>" + text.replace("\n", "<br>") + "</p>")
        for entry in tables_by_page.get(page["n"], []):
            parts.append(_table_html(entry, pack.table_rows(entry["id"])))
        for image in sorted((pack.root / "images").glob(f"p{page['n']:04d}_*")):
            if embed_images:
                data = base64.b64encode(image.read_bytes()).decode("ascii")
                src = f"data:image/png;base64,{data}"
            else:
                src = f"images/{image.name}"
            parts.append(f'<figure><img src="{src}" alt="{html.escape(image.stem)}"></figure>')
        parts.append("</section>")

    parts.append("</body></html>")
    out = Path(out)
    out.write_text("\n".join(parts), encoding="utf-8")
    return out
