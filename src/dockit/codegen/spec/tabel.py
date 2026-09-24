"""The document's main table -> one `tabel_mk@1` component.

The table is the docpack's own (`manifest.tables`, `tables/<id>.bbox.json`):
cell geometry and fonts are read from the bbox sidecar, rule ownership
from `ops.table_owned_rules`, cell alignment from `ops._cell_aligns` --
the measurements codegen already makes. A table continued on later pages
(`continues`) is folded into the same component.

The recipe's `isi` wants data keys, which only F3 can know, so each
column gets the slug of its header text (`KODE` -> `kode`) and F3's
RuleMapper maps slugs to catalog keys. `sample_rows` returns the source's
own rows under those slugs, so a recipe can be rendered before F3.
"""

import statistics
from collections import Counter
from dataclasses import dataclass, field

from .. import ops
from ..fonts import map_font
from . import units

H_PAD_MM = 1.0          # extra height per course, as in the reference recipe
DEFAULT_Y_LANJUTAN = 25.0
BREAK_SLACK_MM = 1.0    # batas_y above a measured break, so rounding keeps it
EDGE_TOL_PT = 1.5


@dataclass
class Member:
    """One manifest table of the chain, on one page."""
    entry: dict
    page: int
    cells: list
    header_rows: list[int]
    body_rows: list[int]
    footer_rows: list[int]
    top: float
    header_bottom: float
    body_bottom: float
    bottom: float


@dataclass
class MkTable:
    element: dict
    members: list[Member]
    sample: list[dict]
    consumed: dict[int, set[int]] = field(default_factory=dict)  # page -> id(rule)
    footer_cells: list[dict] = field(default_factory=list)
    footer_rules: list[dict] = field(default_factory=list)

    @property
    def first_page(self) -> int:
        return self.members[0].page

    @property
    def last(self) -> Member:
        return self.members[-1]


def _row_span(row) -> tuple[float, float]:
    boxes = [cell["bbox"] for cell in row if cell]
    return min(b[1] for b in boxes), max(b[3] for b in boxes)


def _split_rows(cells) -> tuple[list[int], list[int], list[int]] | None:
    """(header, body, footer) row indices.

    Header: row 0, plus every row that starts inside row 0's cells (a
    two-level header -- NILAI over ABSOLUT/MUTU). Body: the complete rows
    after it (every column its own cell). Footer: everything from the
    first merged row on (JUMLAH, a title box spanning the table).
    """
    rows = [index for index, row in enumerate(cells) if any(row)]
    if len(rows) < 2:
        return None
    _, head_bottom = _row_span(cells[rows[0]])
    header = [rows[0]] + [r for r in rows[1:]
                          if _row_span(cells[r])[0] < head_bottom - EDGE_TOL_PT]
    rest = [r for r in rows if r not in header]
    body = []
    for r in rest:
        if not all(cells[r]):
            break
        body.append(r)
    footer = [r for r in rest if r not in body]
    return (header, body, footer) if body else None


def _member(pack, entry) -> Member | None:
    cells = pack.table_cells(entry["id"])
    if not cells or not any(cell for row in cells for cell in row):
        return None
    split = _split_rows(cells)
    if split is None:
        return None
    header, body, footer = split
    top = min(_row_span(cells[r])[0] for r in header)
    header_bottom = max(_row_span(cells[r])[1] for r in header)
    body_bottom = max(_row_span(cells[r])[1] for r in body)
    bottom = max(_row_span(cells[r])[1] for r in header + body + footer)
    return Member(entry, entry["page"], cells, header, body, footer,
                  top, header_bottom, body_bottom, bottom)


def chains(manifest: dict) -> list[list[dict]]:
    """Manifest tables as `continues` chains, head first."""
    entries = manifest.get("tables", [])
    by_id = {entry["id"]: entry for entry in entries}
    nexts = {entry["continues"]: entry for entry in entries
             if entry.get("continues") in by_id}
    out = []
    for entry in entries:
        if entry.get("continues") in by_id:
            continue
        chain = [entry]
        while chain[-1]["id"] in nexts:
            chain.append(nexts[chain[-1]["id"]])
        out.append(chain)
    return out


def _lines(cell) -> list[dict]:
    return [record for record in (cell or {}).get("line_records") or []
            if "".join(run.get("text") or "" for run in record.get("runs") or []).strip()]


def _italic(record) -> bool:
    runs = [run for run in record.get("runs") or [] if (run.get("text") or "").strip()]
    return bool(runs) and all((run.get("font") or {}).get("italic") for run in runs)


def _text(record) -> str:
    """A line's runs joined, with a space only where the source left one."""
    out, last_x1 = "", None
    for run in record.get("runs") or []:
        text = (run.get("text") or "").strip()
        if not text:
            continue
        words = run.get("words") or []
        x0 = float(words[0][0]) if words else None
        if out and (x0 is None or last_x1 is None or x0 - last_x1 > 0.5):
            out += " "
        out += text
        last_x1 = float(words[-1][1]) if words else None
    return out


def _face(record) -> tuple:
    run = next(run for run in record["runs"] if (run.get("text") or "").strip())
    family, style, _ = map_font(run.get("font"))
    return (family, style, float((run.get("font") or {}).get("size") or 9.0),
            units.colour((run.get("font") or {}).get("color")))


def _modal(faces: list[tuple], fallback: tuple) -> tuple:
    return Counter(faces).most_common(1)[0][0] if faces else fallback


def _edges(member: Member) -> list[float]:
    row = member.cells[member.body_rows[0]]
    return [float(row[0]["bbox"][0])] + [float(cell["bbox"][2]) for cell in row]


def _covering(cells, r: int, c: int, edges: list[float]):
    """The cell of row `r` that covers column `c` -- itself, or a colspan
    starting to its left."""
    centre = (edges[c] + edges[c + 1]) / 2
    for index in range(c, -1, -1):
        cell = cells[r][index]
        if cell:
            return cell if float(cell["bbox"][2]) >= centre else None
    return None


def _header_text(member: Member, c: int, edges) -> tuple[list[str], list[str], list, list[str]]:
    """Column `c`'s heading: `(ID lines, EN lines, their records, parents)`.

    A two-level header (NILAI over ABSOLUT | MUTU) keeps the lowest
    level: tabel_mk has one ID line per column, and "NILAI ABSOLUT" in
    a 22mm column overprints its neighbours. `parents` names what was
    dropped, for the receipt.
    """
    levels = []
    for r in member.header_rows:
        cell = _covering(member.cells, r, c, edges)
        if cell is None:
            continue
        records = _lines(cell)
        ids = [_text(x) for x in records if not _italic(x)]
        ens = [_text(x) for x in records if _italic(x)]
        levels.append((ids, ens, records))
    with_ids = [level for level in levels if level[0]]
    if not with_ids:
        return [], [], [], []
    ids, _, records = with_ids[-1]
    ens = [text for level in levels for text in level[1]]
    records = records + [x for level in levels for x in level[2] if _italic(x)
                         and x not in records]
    parents = [text for level in with_ids[:-1] for text in level[0]]
    return ids, ens, records, parents


def _name_column(member: Member, columns: list[int]) -> int | None:
    """The column whose cells stack ID lines over italic EN lines."""
    best, best_count = None, 0
    for c in columns:
        count = sum(1 for r in member.body_rows
                    if any(_italic(x) for x in _lines(member.cells[r][c]))
                    and any(not _italic(x) for x in _lines(member.cells[r][c])))
        if count > best_count:
            best, best_count = c, count
    return best if best_count * 2 >= len(member.body_rows) else None


def _segments(member: Member, columns: list[int], name: int | None) -> list[dict]:
    """The courses of one block of one member, in reading order.

    A course starts at an ID line that follows an EN line in the name
    column (or at each line of the first column when there is no name
    column); every other column's line goes to the course whose band
    holds its centre, since codes and grades are centred against a
    course name of several lines.
    """
    anchor = name if name is not None else columns[0]
    starts: list[float] = []
    previous_en = True
    for r in member.body_rows:
        for record in _lines(member.cells[r][anchor]):
            italic = _italic(record)
            if name is None or (not italic and previous_en):
                starts.append(float(record["bbox"][1]))
            previous_en = italic if name is not None else True
    if not starts:
        return []
    segments = [{"top": top, "cols": {c: {"id": [], "en": []} for c in columns}}
                for top in starts]
    bounds = [top - EDGE_TOL_PT for top in starts[1:]] + [float("inf")]
    for c in columns:
        for r in member.body_rows:
            for record in _lines(member.cells[r][c]):
                centre = (float(record["bbox"][1]) + float(record["bbox"][3])) / 2
                index = next(i for i, bound in enumerate(bounds) if centre < bound)
                key = "en" if (c == name and _italic(record)) else "id"
                segments[index]["cols"][c][key].append(_text(record))
    for index, segment in enumerate(segments):
        segment["pitch"] = (starts[index + 1] - starts[index]
                            if index + 1 < len(starts) else None)
        if name is not None:
            segment["lines"] = (len(segment["cols"][name]["id"])
                                + len(segment["cols"][name]["en"]))
        else:
            segment["lines"] = max(len(v["id"]) for v in segment["cols"].values())
    return segments


def _column_align(member: Member, c: int) -> str:
    aligns = ops._cell_aligns(member.cells, len(member.cells[0]))
    votes = Counter(aligns[r][c] for r in member.body_rows if _lines(member.cells[r][c]))
    return units.ALIGN.get(votes.most_common(1)[0][0] if votes else "center", "C")


def _underlines(member: Member, rules: list[dict], edges) -> list[int]:
    """Header rules drawn under an ID heading: the heading is underlined."""
    hits = []
    for index, rule in enumerate(rules):
        if rule.get("dir") != "h" or not (member.top <= rule["y"] <= member.header_bottom):
            continue
        for c in range(len(edges) - 1):
            _, _, records, _ = _header_text(member, c, edges)
            for record in records:
                x0, _t, x1, bottom = (float(v) for v in record["bbox"])
                if (not _italic(record) and abs(rule["y"] - bottom) < 2.5
                        and rule["x"] >= x0 - 2 and rule["x"] + rule["w"] <= x1 + 2):
                    hits.append(index)
                    break
            else:
                continue
            break
    return hits


def detect(pack, *, page_rules: dict[int, list[dict]], page_height_mm: float,
           eligible: set[str], warnings: list[str]) -> MkTable | None:
    """The chain with the most body rows as `tabel_mk`, or None.

    `eligible` is the ids of the tables codegen's own IR drew: a table
    it skipped (its text is already in the page's text stream, or it is
    flagged `low_token_reality`) is prose, not a course table.
    """
    manifest = pack.manifest()
    best = None
    for chain in chains(manifest):
        if any(entry["id"] not in eligible for entry in chain):
            continue
        members = [m for m in (_member(pack, entry) for entry in chain) if m]
        if not members or len(members[0].cells[members[0].body_rows[0]]) < 2:
            continue
        size = sum(len(m.body_rows) for m in members)
        if best is None or size > best[0]:
            best = (size, members)
    if best is None:
        return None
    members = best[1]
    head = members[0]
    edges = _edges(head)
    ncols = len(edges) - 1

    blocks = [list(range(ncols))]
    if head.entry.get("suspect") == "duplicate_header" and ncols % 2 == 0:
        half = ncols // 2
        left = [_header_text(head, c, edges)[:2] for c in range(half)]
        right = [_header_text(head, c + half, edges)[:2] for c in range(half)]
        if left == right:
            blocks = [list(range(half)), list(range(half, ncols))]
        else:
            warnings.append(f"table {head.entry['id']}: duplicate_header but halves "
                            "differ; emitted as one block")
    columns = blocks[0]

    name = _name_column(head, columns)
    taken: set[str] = set()
    isi, header, header_faces, header_en_faces = [], [], [], []
    for c in columns:
        ids, ens, records, parents = _header_text(head, c, edges)
        if parents:
            warnings.append(f"table {head.entry['id']}: two-level header "
                            f"{' '.join(parents)!r} over {' '.join(ids)!r} kept as "
                            f"{' '.join(ids)!r} (tabel_mk has one heading line)")
        id_text, _ = units.literal(" ".join(ids))
        slug = units.slug(id_text, taken, f"kolom{c + 1}")
        if c == name:
            en_key = units.slug(slug + "_en", taken, slug + "_en")
            isi.append({"id": slug, "en": en_key, "mode": "tumpuk"})
        else:
            isi.append(slug)
        pair = [id_text]
        if ens:
            pair.append(units.literal(" ".join(ens))[0])
        header.append(pair)
        header_faces += [_face(r) for r in records if not _italic(r)]
        header_en_faces += [_face(r) for r in records if _italic(r)]

    body_faces, en_faces = [], []
    for member in members:
        for r in member.body_rows:
            for c in columns:
                for record in _lines(member.cells[r][c]):
                    (en_faces if (c == name and _italic(record)) else body_faces).append(_face(record))
    f_isi = _modal(body_faces, ("helvetica", "", 9.0, None))
    f_en = _modal(en_faces, (f_isi[0], "I", max(f_isi[2] - 1, 4.0), "#0066ff"))
    f_head = _modal(header_faces, (f_isi[0], "B", f_isi[2], None))
    f_head_en = _modal(header_en_faces, (f_en[0], "I", f_en[2], f_en[3]))

    underline = {}
    for member in members:
        rules = page_rules.get(member.page, [])
        underline[member.page] = _underlines(member, rules, _edges(member))
    head_style = f_head[1] + ("U" if underline.get(head.page) else "")

    segments = [s for member in members for block in blocks
                for s in _segments(member, block, name if block is columns else
                                   (None if name is None else name + len(columns)))]
    samples = [(units.mm(s["pitch"], 3) - H_PAD_MM) / max(s["lines"], 1)
               for s in segments if s.get("pitch")]
    h_baris = round(min(20.0, max(2.0, statistics.median(samples)
                                  if samples else 3.6)), 2)

    def face(values):
        result, warning = units.font(values[0], values[1], values[2])
        if warning:
            warnings.append(warning)
        return result

    page_h = page_height_mm
    last_limit = round(page_h - 8, 1)
    batas_pertama = (min(units.mm(head.body_bottom) + BREAK_SLACK_MM, last_limit)
                     if len(members) > 1 else last_limit)
    batas_lanjutan = (min(units.mm(members[1].body_bottom) + BREAK_SLACK_MM, last_limit)
                      if len(members) > 2 else last_limit)
    element = {
        "komponen": "tabel_mk@1",
        "y_pertama": units.mm(head.top),
        "y_lanjutan": units.mm(members[1].top) if len(members) > 1 else DEFAULT_Y_LANJUTAN,
        "batas_y": {"pertama": batas_pertama, "lanjutan": batas_lanjutan},
        "blok": [{"x": units.mm(edges[block[0]]),
                  "kolom": [round(units.mm(edges[c + 1], 2) - units.mm(edges[c], 2), 1)
                            for c in block]} for block in blocks],
        "isi": isi,
        "align": ["L" if c == name else _column_align(head, c) for c in columns],
        "header": header,
        "font_isi": face(f_isi),
        "font_en": face(f_en),
        "font_header": face((f_head[0], head_style, f_head[2])),
        "font_header_en": face(f_head_en),
        "warna_en": f_en[3] or f_head_en[3] or "#0066ff",
        "h_baris": h_baris,
        "h_pad": H_PAD_MM,
        "h_header": units.mm(head.header_bottom - head.top),
    }
    if head.entry.get("unruled_rows"):
        element["garis_baris"] = False
    else:
        warnings.append(f"table {head.entry['id']}: rows are ruled; recipe v1 "
                        "tabel_mk draws no row rules (garis_baris false only)")
    element["susunan"] = {"halaman_penuh": "isi_kiri_dulu", "halaman_akhir": "bagi_rata"}

    table = MkTable(element=element, members=members, sample=[])
    for s in segments:
        row = {}
        for position, c in enumerate(s["cols"]):
            key = isi[position % len(isi)]
            values = s["cols"][c]
            if isinstance(key, dict):
                row[key["id"]] = " ".join(values["id"])
                row[key["en"]] = " ".join(values["en"])
            else:
                row[key] = " ".join(values["id"])
        table.sample.append(row)

    for member in members:
        rules = page_rules.get(member.page, [])
        owned = set(ops.table_owned_rules(member.cells, rules)) | set(underline[member.page])
        taken_ids = set()
        for index in owned:
            rule = rules[index]
            if member is table.last and member.footer_rows:
                clipped = _clip(rule, member.body_bottom, member.bottom)
                if clipped is not None:
                    table.footer_rules.append(clipped)
            taken_ids.add(id(rule))
        table.consumed[member.page] = taken_ids
    last = table.last
    for r in last.footer_rows:
        table.footer_cells += [cell for cell in last.cells[r] if cell]
    for member in members[:-1]:
        if member.footer_rows:
            warnings.append(f"table {member.entry['id']}: merged rows on a "
                            "non-final page dropped (tabel_mk repeats only its header)")
    return table


def _clip(rule: dict, top: float, bottom: float) -> dict | None:
    """The part of a table rule inside the footer band [top, bottom]."""
    if rule.get("dir") == "v":
        y0, y1 = max(rule["y"], top), min(rule["y"] + rule["h"], bottom)
        return dict(rule, y=y0, h=y1 - y0) if y1 - y0 > EDGE_TOL_PT else None
    centre = rule["y"] + rule["h"] / 2
    return dict(rule) if top - EDGE_TOL_PT <= centre <= bottom + EDGE_TOL_PT else None
