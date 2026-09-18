"""docpack -> Word. Tables become Word tables, never tab-aligned text.

This is the primary, recommended conversion target: a normal, flowing,
easily-editable Word document a human (or a later AI step) turns into a
mail-merge template. Position-exact fidelity is a different, separate goal
-- see convert/docx_exact.py.
"""

import warnings
from pathlib import Path

from .. import backends
from ..docpack import table_with_header
from ..ingest import fonts

_LEVEL = {"heading": 2}


def _link_map(all_tables, field: str, label: str) -> dict:
    """`{target id: entry}` for every entry whose `field` names another
    table, i.e. the reverse of a `continues`/`adjacent` back-pointer.

    Both fields are back-pointers written by ingest, so a well-formed
    manifest has at most one entry pointing at any given target. This
    function reads a manifest FROM DISK, though, and this project's whole
    model is agents reading and editing docpack artifacts -- a hand-edited
    or future-buggy manifest that points two tables at the same target must
    say so out loud instead of having one of them silently vanish into a
    dict-comprehension overwrite.
    """
    linked: dict = {}
    for entry in all_tables:
        target = entry.get(field)
        if not target:
            continue
        if target in linked:
            warnings.warn(
                f"docpack manifest: tables {linked[target]['id']} and "
                f"{entry['id']} both claim table {target} as their {label}; "
                f"only {linked[target]['id']} will be used, so "
                f"{entry['id']}'s rows are not merged into it -- fix the "
                f"manifest's `{field}` fields",
                stacklevel=3)
            continue
        linked[target] = entry
    return linked


def _walk_chain(head, links: dict, field: str) -> list[dict]:
    """`head` followed by every entry reachable through `links`, stopping on
    a cycle with a warning.

    The `seen` guard is not reachable from ingest's own output (both link
    graphs it builds are acyclic by construction) but is not optional: the
    manifest is read from disk, and a manifest saying A links to B and B
    links back to A used to spin this walk forever with the member list
    growing without bound. A tool that hangs on a malformed artifact is
    worse than one that warns and carries on with what it can read.
    """
    chain = [head]
    seen = {head["id"]}
    cursor = head
    while cursor["id"] in links:
        nxt = links[cursor["id"]]
        if nxt["id"] in seen:
            warnings.warn(
                f"docpack manifest: `{field}` chain starting at table "
                f"{head['id']} loops back to table {nxt['id']}; the loop is "
                f"cut there, so some rows may be missing -- fix the "
                f"manifest's `{field}` fields",
                stacklevel=3)
            break
        seen.add(nxt["id"])
        chain.append(nxt)
        cursor = nxt
    return chain


def _resolve_member(pack, continuations_by_parent, entry, consumed):
    """Full (header, rows) for one table entry, folding in every entry that
    chains back to it via `continues`.

    Mirrors fields/strategies.py's `_table_with_header` chain walk: a
    continuation entry's header is already copied onto its manifest entry
    by ingest (docpack.table_with_header knows to trust that copy, not the
    continuation's own CSV rows), so only its DATA rows need appending.

    The chain is followed by ID, never by position in the manifest. This
    used to scan forward from the entry's own index and stop at the first
    table that did not chain back, on the assumption that continuations
    follow their parent immediately in page order. Side-by-side groups
    break that assumption by construction: when both members of a
    left|right pair carry on onto the next page, the sibling sits between a
    head and its own continuation, the positional scan stopped at the
    sibling, and the continuation's rows were dropped with no warning at
    all.
    """
    header, body = table_with_header(entry, pack.table_rows(entry["id"]))
    body = list(body)
    consumed.add(entry["id"])
    for later in _walk_chain(entry, continuations_by_parent, "continues")[1:]:
        consumed.add(later["id"])
        _, later_body = table_with_header(later, pack.table_rows(later["id"]))
        body.extend(later_body)
    return header, body


def _fit(rows, width: int, table_id: str = "?") -> list[list[str]]:
    """Every row truncated/padded to exactly `width` cells.

    Only needed before HORIZONTAL concatenation: pdfplumber's grid
    extraction returns rectangular rows today, but nothing downstream of
    _clean enforces that, and a single over-wide data row in a left-hand
    member would shift every right-hand member's cells one column across
    and push the last one off the end of the Word table entirely.

    Truncation is real data loss, so it warns. Padding does not -- an empty
    cell where a row simply ran short is a faithful rendering. This mirrors
    the widened `add_table` call in to_docx, which exists precisely so a
    ragged row set does not lose its overflow silently; here the cells
    cannot be kept (the group's column layout is fixed by the members'
    headers), so the only honest option left is to say so.
    """
    fitted, dropped = [], []
    for index, row in enumerate(rows):
        row = list(row)
        if len(row) > width:
            dropped.append((index, row[width:]))
        fitted.append(row[:width] + [""] * max(0, width - len(row)))
    if dropped:
        detail = "; ".join(
            f"row {index} lost {len(cells)} cell(s) ({', '.join(repr(c) for c in cells)})"
            for index, cells in dropped[:3])
        if len(dropped) > 3:
            detail += f"; and {len(dropped) - 3} more row(s)"
        warnings.warn(
            f"docpack table {table_id}: {len(dropped)} row(s) are wider than "
            f"its {width}-column header, and the overflow cannot be placed in "
            f"the merged side-by-side table, so those cells are missing from "
            f"the Word output -- {detail}; read the table with `dockit table` "
            f"and check its column structure",
            stacklevel=3)
    return fitted


def _resolve_group(pack, continuations_by_parent, adjacent_next, head,
                   consumed):
    """One head table's full row set, combined with any tables detected
    side-by-side to its right (ingest/tables.py's `adjacent` chain).

    Order matters: each member is resolved VERTICALLY first (its own
    `continues` chain, via _resolve_member) -- a side-by-side member can
    itself span multiple pages -- and only then are the resolved row sets
    concatenated HORIZONTALLY. A shorter member is padded with empty cells
    rather than dropping the taller member's extra rows.
    """
    members = _walk_chain(head, adjacent_next, "adjacent")
    resolved = [_resolve_member(pack, continuations_by_parent, member, consumed)
                for member in members]
    if len(resolved) == 1:
        return resolved[0]

    # Merging is a STRUCTURAL change: the agent asked for a conversion of N
    # tables and is getting one wider table with concatenated headers. Ingest
    # discloses `adjacent` in its own receipt when it sets the field, but
    # `convert` runs standalone on docpacks this process never ingested (and
    # on hand-edited manifests), so the merge has to be disclosed here too --
    # otherwise the only channel that mentions it is one the agent may never
    # have seen.
    warnings.warn(
        f"docpack manifest: tables {', '.join(m['id'] for m in members)} are "
        f"marked side-by-side (`adjacent`) and were merged left-to-right into "
        f"ONE wider Word table of "
        f"{sum(len(member_header) for member_header, _ in resolved)} columns; "
        f"rows are paired by index and a shorter member is blank-padded -- "
        f"verify the columns line up as expected",
        stacklevel=3)

    resolved = [(member_header, _fit(body, len(member_header), member["id"]))
                for member, (member_header, body) in zip(members, resolved)]
    header = [cell for member_header, _ in resolved for cell in member_header]
    row_count = max((len(body) for _, body in resolved), default=0)
    rows = []
    for i in range(row_count):
        row = []
        for member_header, body in resolved:
            row.extend(body[i] if i < len(body) else [""] * len(member_header))
        rows.append(row)
    return header, rows


# `w:family` for each CSS generic `webfonts` ends a stack in: the
# classification a reader substitutes by when the named face is missing.
_FAMILY_CLASS = {"serif": "roman", "sans-serif": "swiss",
                 "monospace": "modern", "cursive": "script"}
_FONT_TABLE_PARTNAME = "/word/fontTable.xml"


def declare_fonts(document) -> None:
    """Add a `w:font` entry to `word/fontTable.xml` for every face the
    document's runs name and the table does not yet declare.

    A run's `w:rFonts` is only a NAME. What a reader does without that
    face is decided from the font table: Word reads `w:altName`, and
    LibreOffice reads `w:family` (measured on `tes12`, set in Segoe UI:
    with no entry every run came out in Noto Serif, 9.6% wider than the
    source's ink word for word; `w:family="swiss"` alone moved them all
    to Noto Sans, and `w:altName` alone moved nothing). python-docx's
    template table declares eight faces of its own and nothing else, so
    every face the corpus embeds arrived undeclared. The class and the
    named substitute both come from `webfonts.substitutes_for`, the same
    priority the html converter writes, so the two targets degrade the
    same way on the same machine.

    Faces the table already declares are left exactly as they are.
    """
    from docx.oxml.ns import qn
    from lxml import etree

    from . import webfonts

    body = document.element.body
    ascii_attr = qn("w:ascii")
    used: list[str] = []
    for rfonts in body.iter(qn("w:rFonts")):
        name = rfonts.get(ascii_attr)
        if name and name not in used:
            used.append(name)
    if not used:
        return
    part = next((p for p in document.part.package.iter_parts()
                 if str(p.partname) == _FONT_TABLE_PARTNAME), None)
    if part is None:
        return
    table = etree.fromstring(part.blob)
    declared = {font.get(qn("w:name")) for font in table.iter(qn("w:font"))}
    for name in used:
        if name in declared:
            continue
        substitutes = webfonts.substitutes_for(name)
        if not substitutes:
            continue
        font = etree.SubElement(table, qn("w:font"))
        font.set(qn("w:name"), name)
        generic = substitutes[-1]
        if len(substitutes) > 1:
            etree.SubElement(font, qn("w:altName")).set(
                qn("w:val"), substitutes[0])
        etree.SubElement(font, qn("w:family")).set(
            qn("w:val"), _FAMILY_CLASS.get(generic, "auto"))
        etree.SubElement(font, qn("w:pitch")).set(
            qn("w:val"), "fixed" if generic == "monospace" else "variable")
    part._blob = etree.tostring(table, xml_declaration=True,
                                encoding="UTF-8", standalone=True)


_FONT_REL_TYPE = ("http://schemas.openxmlformats.org/officeDocument/2006/"
                  "relationships/font")
_ODTTF_CONTENT_TYPE = ("application/vnd.openxmlformats-officedocument."
                       "obfuscatedFont")
_EMBED_TAGS = {"regular": "w:embedRegular", "bold": "w:embedBold",
               "italic": "w:embedItalic", "bolditalic": "w:embedBoldItalic"}


def embed_fonts(document, plans: dict) -> dict[str, str]:
    """Put each planned font file into the package and point the font
    table at it. Returns `{source family: family the runs now name}`.

    The name an entry is declared under is decided PER PLAN, by tier
    (spec §3.2). A tier 1 or 2 file sets the source's own widths, so it
    goes under the SOURCE name: a Word that has the real face uses it, one
    that does not -- and LibreOffice -- uses the embedded file, and all
    set the same widths (Task 1's spike: Carlito embedded under "Segoe UI"
    rendered as Carlito in LibreOffice). A tier 3 file does NOT set the
    source's widths -- its runs carry `w:w`/`w:spacing` computed against
    the fallback's advances (`apply_width_fit`) -- and Word prefers an
    INSTALLED face of a name over an embedded one, so under the source
    name every Windows Word would set `tes12`'s Segoe UI runs in real
    Segoe UI scaled to the 87-90% the fits chose for Noto Sans. It goes
    under the fallback's OWN name instead, and every `w:rFonts` that named
    the source family is rewritten to it, so the face the fits were
    measured against is the face every reader sets.

    One package part per FILE, not per entry: two source families can
    plan the same file (`tes9`: Cinzel and Montserrat both fall back to
    Noto Sans; Arial and Helvetica both clone to Liberation Sans), and
    before this each got its own copy -- `tes9` shipped 16 odttf parts
    for 6 distinct files, 3.8 MB from a 23 KB pdf. A part's `fontKey` is
    the key its bytes were obfuscated with, so a second entry over the
    same part carries the same key and the same `r:id`
    (`relate_to` on a target already related returns the existing rId).

    A `w:font` entry this function creates fresh carries only `w:name`
    plus its `w:embed*` children, no `w:altName`/`w:family`/`w:pitch` --
    callers that want those run `declare_fonts` first (or after; either
    order leaves both sets of children on the same entry).
    """
    import docx.opc.pkgwriter as pkgwriter
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from lxml import etree

    from . import fonts_embed

    if not plans:
        return {}
    # python-docx's own content-types writer (opc/pkgwriter.py
    # `_ContentTypesItem._add_content_type`) only emits a `Default`
    # element for an (extension, content-type) pair it already knows --
    # anything else it writes per-part as an `Override` instead. "odttf"
    # is not in its `default_content_types` table (checked directly:
    # only "fntdata"/x-fontdata is there, for the unobfuscated embed
    # form), so without this every font part would get its own Override
    # rather than the single shared Default the OOXML samples use.
    # Extending python-docx's own table -- not hand-writing
    # `[Content_Types].xml` -- keeps the part's content type as the one
    # source of truth `_ContentTypesItem` already reads it from.
    odttf_default = ("odttf", _ODTTF_CONTENT_TYPE)
    if odttf_default not in pkgwriter.default_content_types:
        pkgwriter.default_content_types = (
            pkgwriter.default_content_types + (odttf_default,))
    package = document.part.package
    table_part = next(p for p in package.iter_parts()
                      if str(p.partname) == _FONT_TABLE_PARTNAME)
    table = etree.fromstring(table_part.blob)
    mapping: dict[str, str] = {}
    counter = sum(1 for p in package.iter_parts()
                  if str(p.partname).startswith("/word/fonts/"))
    embedded: dict[Path, tuple[str, str]] = {}   # file -> (rId, fontKey)
    for source_family, plan in plans.items():
        name = plan.family if plan.tier == 3 else source_family
        mapping[source_family] = name
        entry = next((f for f in table.iter(qn("w:font"))
                      if f.get(qn("w:name")) == name), None)
        if entry is None:
            entry = etree.SubElement(table, qn("w:font"))
            entry.set(qn("w:name"), name)
        for cut, path in plan.files.items():
            # Same "leave what's declared alone" rule as declare_fonts's
            # `if name in declared: continue`: two tier-3 families with
            # one fallback land on the SAME entry above, and
            # `embed_fonts` can be called again over fonts a prior call
            # already embedded. CT_Font's embed elements are singular
            # per cut -- a second `w:embedRegular` on one entry is
            # schema-invalid -- so a cut already present on this entry is
            # skipped outright, including not spending a part/counter on
            # it (no orphan .odttf left unreferenced in the package).
            if entry.find(qn(_EMBED_TAGS[cut])) is not None:
                continue
            path = Path(path).resolve()
            if path not in embedded:
                counter += 1
                key = fonts_embed.new_font_key()
                blob = fonts_embed.obfuscate(path.read_bytes(), key)
                part = Part(PackURI(f"/word/fonts/font{counter}.odttf"),
                            _ODTTF_CONTENT_TYPE, blob, package)
                embedded[path] = (table_part.relate_to(part, _FONT_REL_TYPE), key)
            rel_id, key = embedded[path]
            embed = etree.SubElement(entry, qn(_EMBED_TAGS[cut]))
            embed.set(qn("r:id"), rel_id)
            embed.set(qn("w:fontKey"), key)
            embed.set(qn("w:subsetted"), "0")
    table_part._blob = etree.tostring(table, xml_declaration=True,
                                      encoding="UTF-8", standalone=True)
    # settings: <w:embedTrueTypeFonts/> as the first child. `settings` is
    # a live node in python-docx's own oxml tree (unlike `table` above,
    # parsed standalone from the blob), so the new child has to be built
    # with OxmlElement and placed with insert(0, ...) -- etree.SubElement
    # both creates AND appends in one call, which would leave it last.
    settings = document.settings.element
    if settings.find(qn("w:embedTrueTypeFonts")) is None:
        settings.insert(0, OxmlElement("w:embedTrueTypeFonts"))
    renamed = {source: name for source, name in mapping.items() if source != name}
    if renamed:
        for rfonts in document.element.body.iter(qn("w:rFonts")):
            for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
                current = rfonts.get(qn(attr))
                if current in renamed:
                    rfonts.set(qn(attr), renamed[current])
    return mapping


# `CT_RPr`'s child sequence after `w:w` (ECMA-376 17.3.2.28), the
# successors `apply_width_fit` inserts before.
_RPR_AFTER_W = ("w:kern", "w:position", "w:sz", "w:szCs", "w:highlight",
                "w:u", "w:effect", "w:bdr", "w:shd", "w:fitText",
                "w:vertAlign", "w:rtl", "w:cs", "w:em", "w:lang",
                "w:eastAsianLayout", "w:specVanish", "w:oMath")


def apply_width_fit(run, fit) -> None:
    """`w:w` (character scaling, percent) and `w:spacing` (twips per
    character) on a run -- the pair `fonts_embed.width_fit` computed to
    set the run at the source's ink width in the embedded fallback face.
    Nothing for None.

    Both are written whenever there IS a fit, a `w:w` of 100 and a
    `w:spacing` of 0 included: the fit was measured against an unscaled,
    untracked setting of the text, and an explicit value is what keeps a
    style's own scaling or tracking from being added on top. `tes12`'s
    'Hal 1 dari 2' in DejaVu Sans fits at (87, 0) -- the scale alone
    lands within 0.02pt of the 45.44pt of ink, and the zero says so.

    Placed by schema position rather than appended: `CT_RPr`'s sequence
    puts `w:spacing` and `w:w` BEFORE `w:sz`, which `_apply_font` has
    already written by the time a fit is applied, and Word rejects an
    `rPr` whose children are out of sequence. `_RPR_AFTER_W` is the tail
    of python-docx's own `CT_RPr._tag_seq` (which it deletes after the
    class body, so it cannot be imported) from `w:kern` on; `w:spacing`
    immediately precedes `w:w`.
    """
    if fit is None:
        return
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    w_percent, spacing_twips = fit
    r_pr = run._r.get_or_add_rPr()
    spacing = OxmlElement("w:spacing")
    spacing.set(qn("w:val"), str(int(spacing_twips)))
    r_pr.insert_element_before(spacing, "w:w", *_RPR_AFTER_W)
    scale = OxmlElement("w:w")
    scale.set(qn("w:val"), str(int(w_percent)))
    r_pr.insert_element_before(scale, *_RPR_AFTER_W)


def _apply_font(run, font: dict | None) -> None:
    """Set a run's face from a docpack font dict.

    Every field is optional and a missing or None value means UNKNOWN, in
    which case nothing is set and Word's own default stands. That
    distinction matters: an OCR'd page genuinely does not know its font
    (ingest/ocr.py reports None, not False), and writing a guess there
    would be indistinguishable from a measurement.

    `family` is used, never `name`: `name` is the raw PDF string, often
    subset-prefixed ("BAAAAA+LiberationSerif"), which names no installed
    font and makes Word substitute silently.
    """
    if not font:
        return
    from docx.shared import Pt, RGBColor

    family = font.get("family")
    if family:
        run.font.name = family
    size = font.get("size")
    # An OCR'd page's `size` is a glyph-height estimate, not a point size
    # (see fonts.size_is_estimated) -- left unset, exactly like its
    # unknown family/bold/italic. docx_exact._text_region applies the
    # same rule, so the two converters agree on scanned input.
    if size and not fonts.size_is_estimated(font):
        run.font.size = Pt(size)
    if font.get("bold") is not None:
        run.font.bold = bool(font["bold"])
    if font.get("italic") is not None:
        run.font.italic = bool(font["italic"])
    color = font.get("color")
    if color:
        try:
            run.font.color.rgb = RGBColor.from_string(
                color.lstrip("#").upper())
        except (ValueError, AttributeError, TypeError):
            # A malformed colour is not worth failing a conversion. The
            # manifest is read off disk and may be hand-edited (see
            # _link_map/_walk_chain), so `color` is not guaranteed to be
            # a string: `"color": 255` raises AttributeError on
            # .lstrip, and a list raises TypeError -- neither is a
            # ValueError, and either used to kill the whole conversion.
            pass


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
    # entry id -> the table entry immediately to its right, i.e. the entry
    # whose `adjacent` points back at it (see ingest/tables.py.detect_adjacent).
    adjacent_next = _link_map(all_tables, "adjacent", "left neighbour")
    # entry id -> the table entry that carries on from it on a later page.
    continuations_by_parent = _link_map(all_tables, "continues", "parent")
    consumed: set[str] = set()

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

        page_blocks = pack.page_blocks(page["n"])
        has_stub = any(block["role"] == "table" for block in page_blocks)
        emitted_text = False
        for block in page_blocks:
            if block["role"] == "table":
                # Ingest-internal placeholder text (see
                # ingest/roles.py:make_table_stub_block) -- the real table
                # is rendered separately below as a Word table.
                continue
            if block["role"] == "heading":
                paragraph = document.add_heading(block["text"],
                                                 level=_LEVEL["heading"])
            elif block["text"].strip():
                paragraph = document.add_paragraph(block["text"])
            else:
                continue
            emitted_text = True
            # Applying an explicit face over add_heading's style is
            # deliberate: the source document's own heading font is a
            # measurement, and Word resolves a direct run property over a
            # style.
            for run in paragraph.runs:
                _apply_font(run, block.get("font"))

        # Same policy as codegen/common.py's identically-reasoned gate,
        # ported here rather than shared because the two converters read
        # a table's rows into entirely different shapes (ops vs. Word
        # table cells): a STREAM-strategy table's content is never
        # excluded from prose the way a real, ruled table's is (no stub
        # block is synthesized for it -- see ingest/__init__.py), so if
        # this page already emitted the text as ordinary paragraphs,
        # rendering the table too duplicates it; and `low_token_reality`
        # means the table's own cells are not page words at all (see
        # ingest/tables.py) -- rendering it draws a garbage grid over
        # prose that already carries the real text, e.g. "DEKAN" split
        # into 6 columns as "DEK A N" on `tes4`/ijazah1, confirmed
        # directly against the table's own CSV. `duplicate_header` is a
        # different, milder claim ("this may be two tables merged into
        # one") about a table that is still real, ruled content, so it
        # does NOT gate here -- named explicitly rather than "any
        # suspect" so a future third reason does not silently start
        # suppressing tables too.
        skip_tables = emitted_text and not has_stub

        for entry in tables_by_page.get(page["n"], []):
            header, rows = _resolve_group(pack, continuations_by_parent,
                                          adjacent_next, entry, consumed)
            all_rows = ([header] + rows) if header else rows
            if not all_rows:
                continue
            if skip_tables:
                warnings.warn(
                    f"docpack table {entry['id']}: text is already in the "
                    "page text stream (no table stub block); table skipped "
                    "to avoid duplication",
                    stacklevel=2)
                continue
            if entry.get("suspect") == "low_token_reality":
                warnings.warn(
                    f"docpack table {entry['id']}: flagged suspect "
                    "(low_token_reality); table skipped to avoid drawing a "
                    "garbage grid over prose",
                    stacklevel=2)
                continue
            # Widest row, not all_rows[0]: a ragged row set (see _fit) would
            # otherwise have its overflow cells silently dropped.
            table = document.add_table(rows=len(all_rows),
                                       cols=max(len(row) for row in all_rows))
            table.style = "Table Grid"
            # A side-by-side group (see _resolve_group) renders as ONE Word
            # table, so it has one body font and one header font to give --
            # both taken from the group's head entry, not per-member. A
            # missing header_font falls back to the body font rather than
            # leaving the header face unset.
            body_font = entry.get("font")
            header_font = entry.get("header_font") or body_font
            for r, row in enumerate(all_rows):
                row_font = header_font if (header and r == 0) else body_font
                for c, cell in enumerate(row):
                    if c < len(table.rows[r].cells):
                        target = table.rows[r].cells[c]
                        target.text = cell
                        for paragraph in target.paragraphs:
                            for run in paragraph.runs:
                                _apply_font(run, row_font)
            _set_repeat_header(table)

    # Every table entry should have been reached exactly once, either as a
    # head or through one of the two chain walks. Anything left over is a
    # manifest whose `continues`/`adjacent` links do not agree with each
    # other -- e.g. a side-by-side member marked as continuing a table that
    # is itself only reachable as somebody's continuation. Dropping its rows
    # is the only thing this converter can do with it, but doing so in
    # silence is how half a document's data used to disappear unnoticed.
    orphans = [entry["id"] for entry in all_tables
               if entry["id"] not in consumed]
    if orphans:
        warnings.warn(
            f"docpack manifest: table(s) {', '.join(orphans)} were not "
            f"reachable from any table's `continues`/`adjacent` chain, so "
            f"their rows are missing from the Word output -- read them with "
            f"`dockit table` and fix the manifest's link fields",
            stacklevel=2)

    out = Path(out)
    document.save(str(out))
    return out
