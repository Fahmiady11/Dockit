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

Known limitations:
- `h_baris` is one global value, derived from the source's own line
  pitch and line count. The engine re-wraps each name from scratch at
  `blok['kolom'][i] - 2` in `font_isi` (Arial), so a given row's actual
  line count at render time can differ from what informed `h_baris`
  here -- recipe v1 has no per-row height.
- A chain is chosen by score (`_evaluate`: header words from the
  `--jenis` vocabulary plus cell shapes), never by size, and only when it
  passes `_evaluate`'s minimum (>= 3 columns, a code or numeric column,
  >= 3 body rows): a small legend is never `tabel_mk` because a longer
  chain was skipped (F4b; before, a chain-skip could let an unrelated
  table win).
"""

import statistics
from collections import Counter
from dataclasses import dataclass, field

from .. import ops
from ..fonts import map_font
from . import kosakata as vocab
from . import units

H_PAD_MM = 1.0          # extra height per course, as in the reference recipe
DEFAULT_Y_LANJUTAN = 25.0
BREAK_SLACK_MM = 1.0    # batas_y above a measured break, so rounding keeps it
EDGE_TOL_PT = 1.5
MAX_KOLOM = 12          # PdfSpecValidator::MAKS_KOLOM -- over this, the whole recipe is rejected
PAGE_DRIFT_TOL_MM = 0.5  # a continuation page's own top/body_bottom vs. page 2's
MIN_KOLOM = 3           # F4b minimum per block: columns ...
MIN_BARIS = 3           # ... and body rows over the whole chain
MIN_POLA = 0.6          # a column "is" a role when this share of its cells matches it
MIN_ISI = 0.6           # the body part of the score a course table must reach
MIN_HEADER = 0.4        # with a vocabulary, the header part it must reach
SKOR_SERI = 0.05        # scores this close are a tie: the earliest page wins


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
    x0: float = 0.0     # the table's left and right edges (pt): what classify()
    x1: float = 0.0     # tells "beside the table" by (F4b)


@dataclass
class MkTable:
    element: dict
    members: list[Member]
    sample: list[dict]
    consumed: dict[int, set[int]] = field(default_factory=dict)  # page -> id(rule)
    footer_cells: list[dict] = field(default_factory=list)
    footer_rules: list[dict] = field(default_factory=list)
    consumed_runs: dict[int, set[int]] = field(default_factory=dict)  # page -> id(run), run tables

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


def _header_row_texts(cells, header_rows: list[int]) -> list[str]:
    """The first header row's own text, one per column, normalised
    (every line of the cell joined, whitespace collapsed, casefolded) --
    used only to check that a continuation page repeats the head's
    header well enough, not to build the recipe's own `header` (that
    only ever looks at the head member, via `_header_text`). Comparing
    normalised text -- not the exact line split -- means a header that
    happens to wrap its words differently on a later page (still the
    same words) is not misfiled as a data row."""
    row = cells[header_rows[0]]
    out = []
    for c in row:
        lines = _lines(c) if c else []
        text = " ".join(_text(x) for x in lines)
        out.append(" ".join(text.split()).casefold())
    return out


def _member(pack, entry, *, header_texts: list[str] | None = None,
            warnings: list[str] | None = None) -> Member | None:
    cells = pack.table_cells(entry["id"])
    if not cells or not any(cell for row in cells for cell in row):
        return None
    split = _split_rows(cells)
    if split is None:
        return None
    header, body, footer = split
    if header_texts is not None and header:
        if _header_row_texts(cells, header) != header_texts:
            # This continuation page never repeated the head's header --
            # its first row is data, not a header, and must not be
            # dropped on the floor.
            (warnings if warnings is not None else []).append(
                f"tabel_mk: halaman {entry['page']} tanpa header berulang")
            body = header + body
            header = []
    if not body:
        return None
    if header:
        top = min(_row_span(cells[r])[0] for r in header)
        header_bottom = max(_row_span(cells[r])[1] for r in header)
    else:
        # No repeated header row on this page to anchor the header rule
        # on -- fall back to the first body row's own top.
        top = _row_span(cells[body[0]])[0]
        header_bottom = top
    body_bottom = max(_row_span(cells[r])[1] for r in body)
    bottom = max(_row_span(cells[r])[1] for r in header + body + footer)
    boxes = [cell["bbox"] for row in cells for cell in row if cell]
    return Member(entry, entry["page"], cells, header, body, footer,
                  top, header_bottom, body_bottom, bottom,
                  min(float(b[0]) for b in boxes), max(float(b[2]) for b in boxes))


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


def _wrap_name_column(member: Member, columns: list[int],
                      edges: list[float]) -> tuple[int | None, bool]:
    """When no ID/EN pair column exists, the column whose cells wrap
    into >= 2 lines in >= half the body rows -- a name column with no
    English translation at all, still meant to be drawn `tumpuk` so the
    engine wraps it instead of squashing both lines into one Cell.

    Returns `(column, ambiguous)`; `ambiguous` is true when more than
    one column qualifies and the widest was picked."""
    candidates = []
    if not member.body_rows:
        return None, False
    for c in columns:
        counts = [len(_lines(member.cells[r][c])) for r in member.body_rows]
        wrapped = sum(1 for n in counts if n >= 2)
        if wrapped > 0 and wrapped * 2 >= len(member.body_rows):
            candidates.append((edges[c + 1] - edges[c], c))
    if not candidates:
        return None, False
    candidates.sort(key=lambda item: -item[0])
    return candidates[0][1], len(candidates) > 1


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
        new_row = True
        for record in _lines(member.cells[r][anchor]):
            italic = _italic(record)
            if name is None or (not italic and (previous_en or new_row)):
                starts.append(float(record["bbox"][1]))
            previous_en = italic if name is not None else True
            new_row = False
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


@dataclass
class _Candidate:
    """One chain that passed `_evaluate`, with what it said about itself."""
    members: list[Member]
    blocks: list[list[int]]
    score: float
    notes: list[str]

    @property
    def first_page(self) -> int:
        return self.members[0].page


def _cell_text(cell) -> str:
    return " ".join(_text(record) for record in _lines(cell)).strip()


def _blocks(head: Member, edges: list[float], notes: list[str]) -> list[list[int]]:
    """Column blocks: one, or two when a `duplicate_header` table repeats
    its heading exactly on both halves."""
    ncols = len(edges) - 1
    if head.entry.get("suspect") == "duplicate_header" and ncols % 2 == 0:
        half = ncols // 2
        left = [_header_text(head, c, edges)[:2] for c in range(half)]
        right = [_header_text(head, c + half, edges)[:2] for c in range(half)]
        if left == right:
            return [list(range(half)), list(range(half, ncols))]
        notes.append(f"table {head.entry['id']}: duplicate_header but halves "
                     "differ; emitted as one block")
    return [list(range(ncols))]


def column_role(role: str | None, texts: list[str], patterns: dict) -> tuple[str | None, float]:
    """`(role, share)`: the share of a column's non-empty cells its role's
    pattern matches -- the header's role when there is one, else the role
    that fits the cells best (first in vocabulary order on a tie)."""
    texts = [text for text in texts if text]
    if not texts:
        return role, 0.0

    def share(name: str) -> float:
        return sum(1 for text in texts if patterns[name].search(text)) / len(texts)

    if role is not None and role in patterns:
        return role, share(role)
    best = max(patterns, key=share)
    return best, share(best)


def score(header_roles: list[str | None], columns: list[tuple[str | None, float]],
          rows: int, kosakata, legend: bool, label: str,
          notes: list[str]) -> float | None:
    """The course-table score of one block (header share + cell share), or
    None when it fails the F4b minimum or the threshold -- with a note
    saying which. Shared by the ruled chains (`_evaluate`) and the run
    detector (`tabel_runs`)."""
    if len(columns) < MIN_KOLOM or rows < MIN_BARIS:
        notes.append(f"{label}: {len(columns)} kolom x {rows} baris isi, di bawah minimum "
                     f"tabel_mk ({MIN_KOLOM} kolom, {MIN_BARIS} baris); bukan tabel_mk")
        return None
    if kosakata is not None and legend and not {"kode", "nama"} & set(header_roles):
        notes.append(f"{label}: header legenda (skala/predikat), bukan tabel_mk")
        return None
    if not any((role == "kode" or role in vocab.NUMERIC_ROLES) and share >= MIN_POLA
               for role, share in columns):
        notes.append(f"{label}: tanpa kolom kode atau angka; bukan tabel_mk")
        return None
    isi = sum(share for _, share in columns) / len(columns)
    header = (sum(1 for role in header_roles if role is not None) / len(header_roles)
              if kosakata is not None else 0.0)
    if isi < MIN_ISI or (kosakata is not None and header < MIN_HEADER):
        notes.append(f"{label}: skor tabel_mk {header + isi:.2f} (header {header:.2f}, "
                     f"isi {isi:.2f}) di bawah ambang; bukan tabel_mk")
        return None
    return round(header + isi, 3)


def _evaluate(members: list[Member], kosakata, notes: list[str]) -> _Candidate | None:
    """A ruled chain as a course-table candidate, or None (with a note)."""
    head = members[0]
    edges = _edges(head)
    blocks = _blocks(head, edges, notes)
    if any(len(block) > MAX_KOLOM for block in blocks):
        n = max(len(block) for block in blocks)
        notes.append(f"tabel_mk: {n} kolom melebihi {MAX_KOLOM}, tabel dilewati")
        return None
    patterns = vocab.pola(kosakata)
    header_roles, columns, legend = [], [], False
    for position, c in enumerate(blocks[0]):
        ids, ens, _, parents = _header_text(head, c, edges)
        lines = parents + ids + ens
        role = kosakata.role_of(lines) if kosakata is not None else None
        legend = legend or (kosakata is not None and kosakata.is_legend(lines))
        header_roles.append(role)
        texts = [_cell_text(row[block[position]]) for member in members
                 for row in (member.cells[r] for r in member.body_rows)
                 for block in blocks if block[position] < len(row)]
        columns.append(column_role(role, texts, patterns))
    rows = sum(len(member.body_rows) for member in members)
    value = score(header_roles, columns, rows, kosakata, legend,
                  f"table {head.entry['id']}", notes)
    return None if value is None else _Candidate(members, blocks, value, notes)


def pick(candidates: list):
    """The highest score; on a tie (within `SKOR_SERI`) the chain that
    starts on the earliest page, then the one with more body rows (F4b
    §3.3). Cell shapes alone rarely separate a course table from a
    legend by more than a few hundredths (a code column read as words),
    so "equal" is a band, not float equality."""
    if not candidates:
        return None
    top = max(c.score for c in candidates)
    tied = [c for c in candidates if c.score >= top - SKOR_SERI]
    return max(tied, key=lambda c: (-c.first_page, sum(len(m.body_rows) for m in c.members),
                                    c.score))


def detect(pack, *, page_rules: dict[int, list[dict]], page_height_mm: float,
           eligible: set[str], warnings: list[str], kosakata=None) -> MkTable | None:
    """The best-scoring ruled chain as `tabel_mk`, or None.

    `eligible` is the ids of the tables codegen's own IR drew: a table
    it skipped (its text is already in the page's text stream, or it is
    flagged `low_token_reality`) is prose, not a course table. With a
    vocabulary (`--jenis`) the header words count towards the score and
    a legend-shaped header never qualifies; without one only the cells do.
    """
    manifest = pack.manifest()
    candidates = []
    for chain in chains(manifest):
        if any(entry["id"] not in eligible for entry in chain):
            continue
        head_member = _member(pack, chain[0])
        if head_member is None:
            warnings.append(f"tabel_mk: anggota rantai halaman {chain[0]['page']} "
                            "tidak bisa dibaca, tabel dilewati")
            continue
        expected_header = (_header_row_texts(head_member.cells, head_member.header_rows)
                           if head_member.header_rows else None)
        members = [head_member]
        notes: list[str] = []
        broken = False
        for entry in chain[1:]:
            m = _member(pack, entry, header_texts=expected_header, warnings=notes)
            if m is None:
                warnings.append(f"tabel_mk: anggota rantai halaman {entry['page']} "
                                "tidak bisa dibaca, tabel dilewati")
                broken = True
                break
            members.append(m)
        if broken:
            continue
        candidate = _evaluate(members, kosakata, notes)
        if candidate is None:
            warnings.extend(notes)
        else:
            candidates.append(candidate)
    best = pick(candidates)
    if best is None:
        return None
    warnings.extend(best.notes)
    members = best.members
    blocks = best.blocks
    head = members[0]
    edges = _edges(head)

    if len(members) > 2:
        ref = members[1]
        tol_pt = PAGE_DRIFT_TOL_MM * units.PT_PER_MM
        for m in members[2:]:
            # `top` must match page 2 on every continuation page -- every
            # one of them is drawn at `y_lanjutan`. `body_bottom` is only
            # comparable on a page that is itself full (not the chain's
            # last member, which legitimately ends early once the rows
            # run out).
            top_drift = abs(m.top - ref.top) > tol_pt
            bottom_drift = (m is not members[-1]
                            and abs(m.body_bottom - ref.body_bottom) > tol_pt)
            if top_drift or bottom_drift:
                warnings.append(f"tabel_mk: halaman lanjutan {m.page} berbeda dari "
                                "halaman 2 (y_lanjutan/batas_y memakai halaman 2)")

    columns = blocks[0]

    name = _name_column(head, columns)
    wrap_name = False
    if name is None:
        wrap_c, ambiguous = _wrap_name_column(head, columns, edges)
        if wrap_c is not None:
            name, wrap_name = wrap_c, True
            warnings.append("tabel_mk: kolom nama tanpa baris EN "
                            "(deteksi dari nama 2 baris)")
            if ambiguous:
                warnings.append(f"tabel_mk: beberapa kolom nama 2-baris tanpa EN; "
                                f"kolom {name + 1} (terlebar) dipilih")

    taken: set[str] = set()
    isi, header, header_faces, header_en_faces = [], [], [], []
    for c in columns:
        ids, ens, records, parents = _header_text(head, c, edges)
        if parents:
            warnings.append(f"table {head.entry['id']}: two-level header "
                            f"{' '.join(parents)!r} over {' '.join(ids)!r} kept as "
                            f"{' '.join(ids)!r} (tabel_mk has one heading line)")
        id_text, warning = units.literal(" ".join(ids))
        if warning:
            warnings.append(warning)
        slug = units.slug(id_text, taken, f"kolom{c + 1}")
        if c == name:
            if wrap_name:
                isi.append({"id": slug, "mode": "tumpuk"})
            else:
                en_key = units.slug(slug + "_en", taken, slug + "_en")
                isi.append({"id": slug, "en": en_key, "mode": "tumpuk"})
        else:
            isi.append(slug)
        pair = [id_text]
        if ens:
            en_text, warning = units.literal(" ".join(ens))
            if warning:
                warnings.append(warning)
            pair.append(en_text)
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
                if "en" in key:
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
