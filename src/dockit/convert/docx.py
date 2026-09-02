"""docpack -> Word. Tables become Word tables, never tab-aligned text.

This is the primary, recommended conversion target: a normal, flowing,
easily-editable Word document a human (or a later AI step) turns into a
mail-merge template. Position-exact fidelity is a different, separate goal
-- see convert/docx_exact.py.
"""

from pathlib import Path

from .. import backends
from ..docpack import table_with_header

_LEVEL = {"heading": 2}


def _resolve_member(pack, all_tables, index_by_id, entry):
    """Full (header, rows) for one table entry, folding in every later
    page's entry that chains back to it via `continues`.

    Mirrors fields/strategies.py's `_table_with_header` chain walk: a
    continuation entry's header is already copied onto its manifest entry
    by ingest (docpack.table_with_header knows to trust that copy, not the
    continuation's own CSV rows), so only its DATA rows need appending.
    """
    index = index_by_id[entry["id"]]
    header, body = table_with_header(entry, pack.table_rows(entry["id"]))
    body = list(body)
    chain = {entry["id"]}
    for later in all_tables[index + 1:]:
        # Continuations follow their parent immediately in page order; the
        # first table that does not chain back ends the run.
        if later.get("continues") not in chain:
            break
        chain.add(later["id"])
        _, later_body = table_with_header(later, pack.table_rows(later["id"]))
        body.extend(later_body)
    return header, body


def _resolve_group(pack, all_tables, index_by_id, adjacent_next, head):
    """One head table's full row set, combined with any tables detected
    side-by-side to its right (ingest/tables.py's `adjacent` chain).

    Order matters: each member is resolved VERTICALLY first (its own
    `continues` chain, via _resolve_member) -- a side-by-side member can
    itself span multiple pages -- and only then are the resolved row sets
    concatenated HORIZONTALLY. A shorter member is padded with empty cells
    rather than dropping the taller member's extra rows.
    """
    members = [head]
    cursor = head
    while cursor["id"] in adjacent_next:
        cursor = adjacent_next[cursor["id"]]
        members.append(cursor)

    resolved = [_resolve_member(pack, all_tables, index_by_id, member)
               for member in members]
    if len(resolved) == 1:
        return resolved[0]

    header = [cell for member_header, _ in resolved for cell in member_header]
    row_count = max((len(body) for _, body in resolved), default=0)
    rows = []
    for i in range(row_count):
        row = []
        for member_header, body in resolved:
            row.extend(body[i] if i < len(body) else [""] * len(member_header))
        rows.append(row)
    return header, rows


def _set_repeat_header(table) -> None:
    """Mark `table`'s first row to repeat on every page it spans (native
    Word `<w:tblHeader/>`) -- cosmetic/harmless when a table fits on one
    page, since Word never triggers the repeat then.

    python-docx exposes no high-level API for this; `w:tblHeader` isn't
    even a settable property on its CT_TrPr (only read via child-element
    tag order), so it's appended directly onto the row's oxml trPr.
    """
    if not table.rows:
        return
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def to_docx(pack, out) -> Path:
    backends.require("docx")
    from docx import Document
    from docx.enum.section import WD_ORIENT, WD_SECTION
    from docx.shared import Pt

    document = Document()
    manifest = pack.manifest()
    all_tables = manifest.get("tables", [])
    index_by_id = {entry["id"]: i for i, entry in enumerate(all_tables)}
    # entry id -> the table entry immediately to its right, i.e. the entry
    # whose `adjacent` points back at it (see ingest/tables.py.detect_adjacent).
    adjacent_next = {entry["adjacent"]: entry for entry in all_tables
                     if entry.get("adjacent")}

    tables_by_page: dict[int, list[dict]] = {}
    for entry in all_tables:
        # A "head" table starts a new Word table: no `continues` (it isn't
        # a vertical continuation of an earlier page's table -- those are
        # folded in by _resolve_member) and no `adjacent` (it isn't the
        # right-hand member of a side-by-side group -- those are folded in
        # by _resolve_group). Every other table entry is reached only
        # through one of those two walks.
        if entry.get("continues") or entry.get("adjacent"):
            continue
        tables_by_page.setdefault(entry["page"], []).append(entry)

    first_section = True
    for page in manifest["pages_index"]:
        width, height = page.get("width"), page.get("height")
        section = document.sections[0] if first_section else \
            document.add_section(WD_SECTION.NEW_PAGE)
        first_section = False
        if width and height:
            section.page_width = Pt(width)
            section.page_height = Pt(height)
            if width > height:
                section.orientation = WD_ORIENT.LANDSCAPE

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

        for entry in tables_by_page.get(page["n"], []):
            header, rows = _resolve_group(pack, all_tables, index_by_id,
                                          adjacent_next, entry)
            all_rows = ([header] + rows) if header else rows
            if not all_rows:
                continue
            table = document.add_table(rows=len(all_rows), cols=len(all_rows[0]))
            table.style = "Table Grid"
            for r, row in enumerate(all_rows):
                for c, cell in enumerate(row):
                    if c < len(table.rows[r].cells):
                        table.rows[r].cells[c].text = cell
            _set_repeat_header(table)

    out = Path(out)
    document.save(str(out))
    return out
