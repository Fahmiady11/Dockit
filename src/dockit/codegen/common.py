"""docpack blocks -> a drawing IR both PHP generators consume.

Both generators (tcpdf.py, and fpdf.py in a later task) emit a document in
points on A4, matching pdfplumber's coordinate space -- bbox is
``[x0, top, x1, bottom]`` measured from the page top -- so a block's
bounding box transfers into ``SetXY``/``Cell`` calls with no conversion.
This was locked down during Task 7's OCR work (72/300 DPI scale factor) and
re-confirmed here: textlayer.py and ocr.py both still emit that exact shape.

Role handling is deliberately defensive: "heading", "body", and "table"
(the ingest layer's own placeholder-block role -- see
ingest/roles.py:make_table_stub_block) are the roles in use today. A
"table"-role block is skipped here entirely: its text is a short
ingest-internal reference ("[table ... -- see tables/....csv]"), never
renderable content, and the real table data is already emitted below as
its own "table" op from the manifest/CSV. Any other role this module has
no special-case for (e.g. some future "figure" block role) still gets a
"text" op emitted for it -- it just doesn't get the heading's implicit
bold -- rather than being skipped or raising.
"""

from ..errors import DockitError
from .fonts import map_font

MODES = ("flow", "absolute")
DEFAULT_SIZE = 11.0


def build_ir(pack, *, pages=None, mode: str = "flow") -> dict:
    if mode not in MODES:
        raise DockitError("BAD_INPUT", f"unknown codegen mode: {mode}",
                          hint=f"use one of {', '.join(MODES)}")
    manifest = pack.manifest()
    wanted = set(pages) if pages else {p["n"] for p in manifest["pages_index"]}
    tables_by_page: dict[int, list[str]] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry["id"])

    out_pages = []
    for page in manifest["pages_index"]:
        if page["n"] not in wanted:
            continue
        ops = []
        for block in pack.page_blocks(page["n"]):
            if block["role"] == "table":
                # Ingest-internal placeholder text (see
                # ingest/roles.py:make_table_stub_block) -- the real table
                # is emitted separately below as its own "table" op.
                continue
            if not block["text"].strip():
                continue
            family, style = map_font(block["font"]["name"])
            size = block["font"]["size"] or DEFAULT_SIZE
            if block["role"] == "heading" and not style:
                style = "B"
            x0, top, x1, bottom = block["bbox"]
            ops.append({
                "op": "text",
                "x": x0 if mode == "absolute" else None,
                "y": top if mode == "absolute" else None,
                "w": round(x1 - x0, 2) if mode == "absolute" else 0,
                "h": round(min(bottom - top, size * 1.4), 2),
                "text": block["text"],
                "family": family, "style": style, "size": round(size, 2),
                "role": block["role"],
            })
        for table_id in tables_by_page.get(page["n"], []):
            rows = pack.table_rows(table_id)
            if not rows:
                continue
            width = 515.0 / len(rows[0])
            ops.append({"op": "table", "x": 40 if mode == "absolute" else None,
                        "y": None, "rows": rows,
                        "widths": [round(width, 2)] * len(rows[0])})
        out_pages.append({"n": page["n"], "ops": ops})

    return {"format": "A4", "unit": "pt", "mode": mode, "pages": out_pages,
            "source": manifest["source"]}
