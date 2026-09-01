"""docpack -> Word. Tables become Word tables, never tab-aligned text."""

from pathlib import Path

from .. import backends

_LEVEL = {"heading": 2}


def to_docx(pack, out) -> Path:
    backends.require("docx")
    from docx import Document

    document = Document()
    manifest = pack.manifest()
    tables_by_page: dict[int, list[str]] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry["id"])

    for page in manifest["pages_index"]:
        for block in pack.page_blocks(page["n"]):
            if block["role"] == "table":
                # Ingest-internal placeholder text (see
                # ingest/roles.py:make_table_stub_block) -- the real table
                # is rendered separately below as a Word table.
                continue
            if block["role"] == "heading":
                document.add_heading(block["text"], level=_LEVEL["heading"])
            elif block["text"].strip():
                document.add_paragraph(block["text"])
        for table_id in tables_by_page.get(page["n"], []):
            rows = pack.table_rows(table_id)
            if not rows:
                continue
            table = document.add_table(rows=len(rows), cols=len(rows[0]))
            table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    if c < len(table.rows[r].cells):
                        table.rows[r].cells[c].text = cell
        document.add_page_break()

    out = Path(out)
    document.save(str(out))
    return out
