"""The document's main table -> one `tabel_mk@1` component.

The table is the docpack's own (`manifest.tables`, `tables/<id>.bbox.json`):
cell geometry and fonts are read from the bbox sidecar, rule ownership
from `ops.table_owned_rules`, cell alignment from `ops._cell_aligns` --
the measurements codegen already makes. A table continued on later pages
(`continues`) is folded into the same component -- as is one ingest left
unchained because a repeated page head pushed it down the page (`_link`).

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

import re
import statistics
from collections import Counter
from dataclasses import dataclass, field

from .. import ops
from ..fonts import map_font
from . import kosakata as vocab
from . import mk2, units

H_PAD_MM = 1.0          # extra height per course, as in the reference recipe
DEFAULT_Y_LANJUTAN = 25.0
BREAK_SLACK_MM = mk2.BREAK_SLACK_MM    # batas_y above a measured break, so rounding keeps it
EDGE_TOL_PT = mk2.EDGE_TOL_PT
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
    # G-D1: per column, the body rows of its block when that block runs on into
    # rows the other block closes with merged cells (`_block_rows`); a column
    # not in it has `body_rows`
    col_rows: dict[int, list[int]] = field(default_factory=dict)


@dataclass
class MkTable:
    element: dict
    members: list[Member]
    sample: list[dict]
    consumed: dict[int, set[int]] = field(default_factory=dict)  # page -> id(rule)
    footer_cells: list[dict] = field(default_factory=list)
    footer_rules: list[dict] = field(default_factory=list)
    consumed_runs: dict[int, set[int]] = field(default_factory=dict)  # page -> id(run), run tables
    sample_pages: list[int] = field(default_factory=list)   # page of each sample row (B3 merge)
    facts: object = None     # mk2.Facts: the source geometry tabel_mk@2 is read from
    extra_ids: set = field(default_factory=set)   # manifest tables merged in as a block (B3)
    copy_pages: list[int] = field(default_factory=list)   # pages of a later chain copying this one (B6)
    rivals: list[list[int]] = field(default_factory=list)  # FW-D I-1: pages of every other chain that
                                                           # qualified -- no partner, no copy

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
    reach = [0.0] * len(cells[rows[0]])   # per column: bottom of the last cell seen
    for r in header:
        for c, cell in enumerate(cells[r]):
            if cell and c < len(reach):
                reach[c] = max(reach[c], float(cell["bbox"][3]))
    for r in rest:
        top = _row_span(cells[r])[0]
        # F4b amendment: a column covered by a taller cell from the row above
        # (two blocks whose rows do not line up, TA) still makes the row complete
        if not all(cell or (c < len(reach) and reach[c] > top + EDGE_TOL_PT)
                   for c, cell in enumerate(cells[r])):
            break
        for c, cell in enumerate(cells[r]):
            if cell and c < len(reach):
                reach[c] = max(reach[c], float(cell["bbox"][3]))
        body.append(r)
    footer = [r for r in rest if r not in body]
    return (header, body, footer) if body else None


def body_of(member: Member, columns: list[int]) -> list[int]:
    """The body rows of the block holding `columns` (G-D1)."""
    if columns and member.col_rows:
        return member.col_rows.get(columns[0], member.body_rows)
    return member.body_rows


def _key_column(member: Member, block: list[int]) -> int:
    """A block's key column: its leftmost short-value column over the body rows
    (a course number or code, as in `rows_are_courses`), else its first."""
    for c in block:
        lines = [_text(x) for r in member.body_rows if c < len(member.cells[r])
                 for x in _lines(member.cells[r][c])]
        if lines and statistics.median(len(t) for t in lines) <= SHORT_CELL:
            return c
    return block[0]


def _block_rows(member: Member, blocks: list[list[int]]) -> dict[int, list[int]]:
    """G-D1 (TP-3): in a table of two blocks, a footer row is still a body row
    of block k when every column of block k has its own cell there (or one
    reaching down from the row above, as in `_split_rows`), none of them
    reaching past the block, and the block's key column (`_key_column`: the
    course number or code) holds text -- a left block that runs on beside the
    right block's merged total cells; a block's own total row ("| Jumlah | 12 |",
    no code) is no course. `_split_rows` judges a row across the whole table;
    this judges it per block, from the first footer row on, stopping at the
    first row the block does not own. Returns `Member.col_rows` (pure: the
    member is not touched -- `_apply_blocks` does that for the chosen chain)."""
    out: dict[int, list[int]] = {}
    if len(blocks) < 2 or not member.footer_rows or not member.body_rows:
        return out
    cells, edges = member.cells, _edges(member)
    for block in blocks:
        end = edges[block[-1] + 1]
        key = _key_column(member, block)
        reach = {c: 0.0 for c in block}
        for r in member.header_rows + member.body_rows:
            for c in block:
                cell = cells[r][c] if c < len(cells[r]) else None
                if cell:
                    reach[c] = max(reach[c], float(cell["bbox"][3]))
        rows = list(member.body_rows)
        for r in member.footer_rows:
            row = cells[r]
            own = [row[c] for c in block if c < len(row) and row[c]]
            if not own:
                break
            top = min(float(cell["bbox"][1]) for cell in own)
            if not all((c < len(row) and row[c]) or reach[c] > top + EDGE_TOL_PT for c in block):
                break
            if float(own[-1]["bbox"][2]) > end + EDGE_TOL_PT:
                break
            if not (key < len(row) and row[key] and _lines(row[key])):
                break
            for c in block:
                if c < len(row) and row[c]:
                    reach[c] = max(reach[c], float(row[c]["bbox"][3]))
            rows.append(r)
        if len(rows) > len(member.body_rows):
            for c in block:
                out[c] = rows
    return out


def _apply_blocks(member: Member, col_rows: dict[int, list[int]]) -> None:
    """The chosen chain's member takes its per-block body rows (`_block_rows`)
    and the lower body bottom they give."""
    if not col_rows:
        return
    member.col_rows = col_rows
    cells = member.cells
    member.body_bottom = max(member.body_bottom, max(
        float(cells[r][c]["bbox"][3]) for c, rows in col_rows.items() for r in rows
        if c < len(cells[r]) and cells[r][c]))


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
        count = sum(1 for r in body_of(member, columns)
                    if any(_italic(x) for x in _lines(member.cells[r][c]))
                    and any(not _italic(x) for x in _lines(member.cells[r][c])))
        if count > best_count:
            best, best_count = c, count
    return best if best_count * 2 >= len(body_of(member, columns)) else None


def _wrap_name_column(member: Member, columns: list[int],
                      edges: list[float]) -> tuple[int | None, bool]:
    """When no ID/EN pair column exists, the column whose cells wrap
    into >= 2 lines in >= half the body rows -- a name column with no
    English translation at all, still meant to be drawn `tumpuk` so the
    engine wraps it instead of squashing both lines into one Cell.

    Returns `(column, ambiguous)`; `ambiguous` is true when more than
    one column qualifies and the widest was picked."""
    candidates = []
    body = body_of(member, columns)
    if not body:
        return None, False
    for c in columns:
        counts = [len(_lines(member.cells[r][c])) for r in body]
        wrapped = sum(1 for n in counts if n >= 2)
        if wrapped > 0 and wrapped * 2 >= len(body):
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
    if rows_are_courses(member, columns):
        return _row_segments(member, columns, name)
    anchor = name if name is not None else columns[0]
    starts: list[float] = []
    previous_en = True
    body = body_of(member, columns)
    for r in body:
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
        for r in body:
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


SHORT_CELL = 8           # a column of values this short (a number, a code, a grade) ...


def rows_are_courses(member: Member, columns: list[int]) -> bool:
    """F4b amendment: is every lattice body row one course? It is when the
    leftmost short-value column (a course number or code) never holds more
    than one line in a row -- a row holding several courses stacks them there."""
    body = body_of(member, columns)
    if member.entry.get("strategy", "lattice") != "lattice" or not body:
        return False
    if not any(_lines(member.cells[r][c]) for r in body for c in columns if c < len(member.cells[r])):
        return True     # G-D3 (item 9): a block with no text on this page says nothing -- vacuous
    short = []
    for c in columns:
        lines = [_text(x) for r in body if c < len(member.cells[r])
                 for x in _lines(member.cells[r][c])]
        if lines and statistics.median(len(t) for t in lines) <= SHORT_CELL:
            short.append(c)
    if not short:
        return False
    first = short[0]      # the leftmost one: a course number or code
    return all(len(_lines(member.cells[r][first])) <= 1 for r in body
               if first < len(member.cells[r]))


def course_rows(member: Member, columns: list[int]) -> list[list[int]]:
    """F4b amendment: the body rows of one block grouped per course. In a
    lattice every body row is one course -- each cell's lines are that
    course's, however the source centred them -- except a row whose only
    text is in the block's main text column (a name the source wrapped onto
    a row of its own, tes3), which continues the course above."""
    rows = [r for r in body_of(member, columns)
            if any(_lines(member.cells[r][c]) for c in columns if c < len(member.cells[r]))]
    lengths = {c: sum(len(_cell_text(member.cells[r][c])) for r in rows if c < len(member.cells[r]))
               for c in columns}
    main = max(columns, key=lambda c: lengths[c]) if columns else None
    groups: list[list[int]] = []
    for r in rows:
        filled = [c for c in columns if c < len(member.cells[r]) and _lines(member.cells[r][c])]
        if groups and filled == [main]:
            groups[-1].append(r)
        else:
            groups.append([r])
    return groups


def _row_segments(member: Member, columns: list[int], name: int | None) -> list[dict]:
    """One segment per course (`course_rows`), in reading order."""
    segments = []
    for group in course_rows(member, columns):
        cols = {c: {"id": [], "en": []} for c in columns}
        for r in group:
            for c in columns:
                lines = _lines(member.cells[r][c]) if c < len(member.cells[r]) else []
                cols[c]["id"] += [_text(x) for x in lines if not (c == name and _italic(x))]
                cols[c]["en"] += [_text(x) for x in lines if c == name and _italic(x)]
        top = _row_span(member.cells[group[0]])[0]
        segments.append({"top": top, "cols": cols})
    for k, segment in enumerate(segments):
        segment["pitch"] = segments[k + 1]["top"] - segment["top"] if k + 1 < len(segments) else None
        if name is not None:
            segment["lines"] = len(segment["cols"][name]["id"]) + len(segment["cols"][name]["en"])
        else:
            segment["lines"] = max(len(v["id"]) for v in segment["cols"].values())
    return segments


def _column_align(member: Member, c: int) -> str:
    aligns = ops._cell_aligns(member.cells, len(member.cells[0]))
    votes = Counter(aligns[r][c] for r in body_of(member, [c]) if _lines(member.cells[r][c]))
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
    col_rows: list[dict] = field(default_factory=list)   # per member: `_block_rows`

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
    if not texts or not patterns:   # a vocabulary with no cell shapes (ijazah) matches nothing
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
    col_rows = [_block_rows(member, blocks) for member in members]

    def rows_of(index: int, block: list[int]) -> list[int]:
        return col_rows[index].get(block[0], members[index].body_rows)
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
        texts = [_cell_text(row[block[position]]) for index, member in enumerate(members)
                 for block in blocks for row in (member.cells[r] for r in rows_of(index, block))
                 if block[position] < len(row)]
        columns.append(column_role(role, texts, patterns))
    rows = sum(max(len(rows_of(index, block)) for block in blocks) for index in range(len(members)))
    value = score(header_roles, columns, rows, kosakata, legend,
                  f"table {head.entry['id']}", notes)
    return None if value is None else _Candidate(members, blocks, value, notes, col_rows)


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
           eligible: set[str], warnings: list[str], kosakata=None,
           closed=None) -> MkTable | None:
    """The best-scoring ruled chain as `tabel_mk`, or None.

    `eligible` is the ids of the tables codegen's own IR drew: a table
    it skipped (its text is already in the page's text stream, or it is
    flagged `low_token_reality`) is prose, not a course table. With a
    vocabulary (`--jenis`) the header words count towards the score and
    a legend-shaped header never qualifies; without one only the cells do.
    """
    manifest = pack.manifest()
    candidates = []
    for chain in _link(pack, chains(manifest), eligible, kosakata, warnings, closed=closed):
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
    partner = _partner(best, candidates, kosakata)
    if partner is not None and partner.members[0].x0 < best.members[0].x0:
        best, partner = partner, best      # the left table is the first block
    table = _build(best, page_rules, page_height_mm, warnings)
    if partner is not None:
        # F4b amendment B3: a second table beside it on the same page(s), same roles and
        # column pattern, is its right block -- never a chain of its own
        own: list[str] = []
        right = _build(partner, page_rules, page_height_mm, own)
        warnings.extend(w for w in own if w not in warnings)   # the right table's own findings
        table = _merge(table, right, warnings)
    table.copy_pages = _copies(best, partner, candidates, kosakata, warnings)
    if kosakata is not None:
        # without a vocabulary a legend's cells alone can pass the score: only with one
        # is another qualifying chain a second course table
        table.rivals = [[m.page for m in c.members] for c in candidates
                        if c is not best and c is not partner
                        and not {m.page for m in c.members} <= set(table.copy_pages)]
    return table


COPY_TOL_MM = 2.5        # B6: a copy chain's header top and column starts, this close
COPY_ROWS = 0.10         # B6: ... and as many body rows, within this share
NOMOR = re.compile(r"(\d{1,4})\.?")


def _numbers(member: Member) -> dict[int, list[int]]:
    """Per column, the course numbers of a member's body rows, when every
    text of that column is a number and they run on by one (1, 2, 3 ...) --
    a numbering column, never SKS or a grade."""
    out = {}
    ncols = max((len(member.cells[r]) for r in member.body_rows), default=0)
    for c in range(ncols):
        texts = [_cell_text(member.cells[r][c]) for r in body_of(member, [c])
                 if c < len(member.cells[r])]
        texts = [t for t in texts if t]
        found = [NOMOR.fullmatch(t) for t in texts]
        if len(found) < 2 or not all(found):
            continue
        values = [int(m.group(1)) for m in found]
        if all(b == a + 1 for a, b in zip(values, values[1:])):
            out[c] = values
    return out


def _numbering(member: Member) -> list[int] | None:
    """A member's course numbers in reading order: its numbering columns
    (`_numbers`) left to right, which must run on by one across them too
    (left block 1..29, right block 30..58) -- a column that only looks
    numbered (two SKS values 2, 3) breaks that, and then there is none."""
    columns = _numbers(member)
    if not columns:
        return None
    values = [v for c in sorted(columns) for v in columns[c]]
    return values if all(b == a + 1 for a, b in zip(values, values[1:])) else None


def _link(pack, chain_list: list[list[dict]], eligible: set[str], kosakata,
          warnings: list[str], *, closed=None) -> list[list[dict]]:
    """G-D2 (TP-4): ingest chains a page's table only when it starts near the
    page top (`ingest.tables.PAGE_TOP_RATIO`); a continuation page that repeats
    the page head (title, biodata) above the table is missed. Chain B goes on
    chain A when B starts on the page after A ends, repeats A's header row,
    has A's column edges (within COPY_TOL_MM), A's last page is not closed by
    footer rows nor anything else under the table (a penutup, a signature: A's
    page is a document of its own -- `closed(page, y_pt)`, the caller's reading
    of the page's text, and any other table under it), and B is no copy: its
    numbering goes on from A's (or, with no numbering column, its course codes
    are none of A's)."""
    tables = pack.manifest().get("tables", [])

    def shut(entry, tail: Member | None) -> bool:
        if tail is None:
            return True
        if any(t["page"] == entry["page"] and t["id"] != entry["id"]
               and float(t["bbox"][1]) >= tail.bottom - EDGE_TOL_PT for t in tables):
            return True
        return closed is not None and closed(entry["page"], tail.bottom)
    heads: dict[str, Member | None] = {}

    def member(entry):
        if entry["id"] not in heads:
            heads[entry["id"]] = _member(pack, entry)
        return heads[entry["id"]]

    out = [list(chain) for chain in chain_list]
    k = 0
    while k < len(out):
        a = out[k]
        linked = None
        if all(entry["id"] in eligible for entry in a):
            for b in out:
                if b is a or b[0]["page"] != a[-1]["page"] + 1:
                    continue
                if any(entry["id"] not in eligible for entry in b):
                    continue
                if shut(a[-1], member(a[-1])):
                    break
                if _continues(member(a[0]), member(a[-1]), member(b[0]),
                              [member(e) for e in a], kosakata):
                    linked = b
                    break
        if linked is None:
            k += 1
            continue
        warnings.append(f"tabel_mk: tabel {linked[0]['id']} halaman {linked[0]['page']} "
                        f"menyambung tabel {a[-1]['id']} (header berulang, kolom sama, "
                        "nomor bersambung)")
        a.extend(linked)
        out.remove(linked)
        k = out.index(a)      # a again: the next page may go on too
    return out


def _continues(head: Member | None, tail: Member | None, nxt: Member | None,
               members: list, kosakata) -> bool:
    if head is None or tail is None or nxt is None or None in members:
        return False
    if not head.header_rows or not nxt.header_rows or tail.footer_rows:
        return False
    if _header_row_texts(nxt.cells, nxt.header_rows) != _header_row_texts(head.cells, head.header_rows):
        return False
    ea, eb = _edges(tail), _edges(nxt)
    if len(ea) != len(eb) or any(abs(units.mm(x - y)) > COPY_TOL_MM for x, y in zip(ea, eb)):
        return False
    before, after = _numbering(tail), _numbering(nxt)
    if before is not None and after is not None:
        return after[0] == before[-1] + 1
    if kosakata is None:
        return False
    codes = [c for c in range(len(ea) - 1) if _roles(head, [c], kosakata) == ["kode"]]
    if not codes:
        return False
    seen = {_cell_text(m.cells[r][c]) for m in members for r in m.body_rows for c in codes
            if c < len(m.cells[r])} - {""}
    new = {_cell_text(nxt.cells[r][c]) for r in nxt.body_rows for c in codes
           if c < len(nxt.cells[r])} - {""}
    return bool(new) and not (new & seen)


def _copies(best, partner, candidates: list, kosakata, warnings: list[str]) -> list[int]:
    """B6: the pages of every later chain that repeats the chosen one page by
    page (a translated copy): same header roles in the same order, header top
    and column starts within COPY_TOL_MM, as many body rows (COPY_ROWS)."""
    last = max(m.page for m in best.members + (partner.members if partner else []))
    head = best.members[0]
    roles = _roles(head, best.blocks[0], kosakata)
    pages = []
    for other in candidates:
        if other is best or other is partner or other.first_page <= last:
            continue
        if len(other.members) != len(best.members) or len(other.blocks) != len(best.blocks):
            continue
        ok = True
        for a, b in zip(best.members, other.members):
            ea, eb = _edges(a), _edges(b)
            if (len(ea) != len(eb) or abs(units.mm(a.top - b.top)) > COPY_TOL_MM
                    or any(abs(units.mm(x - y)) > COPY_TOL_MM for x, y in zip(ea, eb))
                    or abs(len(a.body_rows) - len(b.body_rows)) > COPY_ROWS * max(len(a.body_rows), 1)):
                ok = False
                break
        if ok and _roles(other.members[0], other.blocks[0], kosakata) == roles:
            pages += [m.page for m in other.members]
            warnings.append(f"tabel_mk: rantai halaman {[m.page for m in other.members]} mengulang "
                            f"tabel halaman {[m.page for m in best.members]}; salinan (B6)")
    return pages


def course_header_only(pack, kosakata, eligible: set[str]) -> bool:
    """§14.5 E: does a table of the document carry a course-table header (the
    vocabulary's roles, a code or name column among >= MIN_KOLOM) but no
    course rows -- a KHS/KRS printed without course data?"""
    if kosakata is None or not kosakata.kolom_mk:
        return False
    for entry in pack.manifest().get("tables", []):
        cells = pack.table_cells(entry["id"]) or []
        rows = [row for row in cells if any(row)]
        if not rows:
            continue
        head = [_cell_text(c) for c in rows[0] if c]
        roles = [kosakata.role_of([h]) for h in head]
        found = [r for r in roles if r]
        if len(found) >= MIN_KOLOM and {"kode", "nama"} & set(found):
            split = _split_rows(cells)
            if split is None or len(split[1]) < MIN_BARIS:
                return True
    return False


def _build(best, page_rules, page_height_mm, warnings) -> MkTable:
    warnings.extend(best.notes)
    members = best.members
    for member, col_rows in zip(members, best.col_rows):
        _apply_blocks(member, col_rows)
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
        for r in body_of(member, columns):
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

    paired = [(member.page, s) for member in members for block in blocks
              for s in _segments(member, block, name if block is columns else
                                 (None if name is None else name + len(columns)))]
    segments = [s for _, s in paired]
    samples = [(units.mm(s["pitch"], 3) - H_PAD_MM) / max(s["lines"], 1)
               for s in segments if s.get("pitch")]
    h_baris = round(min(units.H_BARIS_RANGE_MM[1], max(units.H_BARIS_RANGE_MM[0], statistics.median(samples)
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
    if len(members) == 2:
        # spec B2: the only continuation page is also the last -- its bottom margin is the
        # first page's (a short last page's own base says nothing about a full one)
        batas_lanjutan = batas_pertama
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
    table.sample_pages = [page for page, _ in paired]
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
        footer_top = (max(_row_span(member.cells[r])[1] for r in member.body_rows)
                      if member.col_rows else member.body_bottom)
        for index in owned:
            rule = rules[index]
            if member is table.last and member.footer_rows:
                clipped = _clip(rule, footer_top, member.bottom)
                if clipped is not None:
                    table.footer_rules += _outside_blocks(clipped, member, blocks, footer_top)
            taken_ids.add(id(rule))
        table.consumed[member.page] = taken_ids
    last = table.last
    for r in last.footer_rows:
        table.footer_cells += [cell for c, cell in enumerate(last.cells[r])
                               if cell and r not in body_of(last, [c])]
    for member in members[:-1]:
        if member.footer_rows:
            warnings.append(f"table {member.entry['id']}: merged rows on a "
                            "non-final page dropped (tabel_mk repeats only its header)")
    table.facts = _facts(members, blocks, name, page_rules)
    table.facts.page_limit_mm = last_limit
    table.facts.faces = _column_faces(members, blocks, name, f_isi, face)
    return table


def _column_faces(members: list[Member], blocks: list[list[int]], name: int | None,
                  f_isi: tuple, face) -> list | None:
    """F5d items 5-6: per column position, the recipe face (`face`, i.e.
    `units.font`) of the modal (family, style, size) of its body lines over
    every block and page -- the name column's italic EN lines left out, as
    `font_en` sets them -- where it differs from the table's modal body face
    `f_isi`; None where it does not. None when no column differs (a one-face
    table: `mk2.upgrade` writes no `font_kolom`)."""
    per: list[list[tuple]] = [[] for _ in blocks[0]]
    for member in members:
        for block in blocks:
            for position, c in enumerate(block):
                for r in body_of(member, block):
                    if c >= len(member.cells[r]):
                        continue
                    for record in _lines(member.cells[r][c]):
                        if not (position == name and _italic(record)):
                            per[position].append(_face(record)[:3])
    base = units.font(f_isi[0], f_isi[1], f_isi[2])[0]       # the mapped faces are compared
    out = []                                                 # (8.99 vs 9.0, two raw families
    for faces in per:                                        # of one recipe family: no font_kolom)
        modal = _modal(faces, None)
        out.append(face(modal) if modal is not None and units.font(*modal[:3])[0] != base else None)
    return out if any(out) else None


MAKS_FOOTER = 5          # PdfSpecValidator::MAKS_FOOTER -- footer.baris of tabel_mk@2 (F5d)


def block_footer(mk: MkTable, warnings: list[str]) -> tuple[dict | None, list[dict]]:
    """F5d TP-3: the footer rows of the table's last page that belong to its
    LAST block -- `tabel_mk@2.footer`, drawn by the engine inside that block
    under its last course and counted in `bagi_rata` -- and the footer cells
    they take (the rest stay `penutup`, as before).

    A footer cell wholly beside the last block (another block's, e.g. its
    total row) is no part of the scan and stays penutup. A row (the other
    cells of one top, EDGE_TOL_PT) is a block footer row when it has at
    least two cells (a label and its value: one merged cell is a
    note, a judul_ta or a `label : value` line whose gap `text.elements`
    keeps), every cell lies inside the last block with both sides on its
    column edges, no two cells share a column (PdfSpecValidator rejects an
    overlap), and every cell holds at most one text line (a footer cell is
    one Cell, never wrapped). Rows are taken from the top while they qualify,
    at most MAKS_FOOTER: a row with a cell reaching outside the block (a note
    across the table) ends the scan, so the footer is the block's contiguous
    bottom rows. `garis` is true when the source rules the
    first row's top across the block (`mk2._side`); `font` is the rows'
    modal face; a cell's `align` is written when not L.

    F5f: no footer when the last page does not hold every block (a B3
    merged table whose last page fills fewer blocks): the engine draws the
    footer in the LAST block, which that page's last block is not."""
    if mk.facts is None or not mk.footer_cells:
        return None, []
    if len(mk.facts.pages[-1]) != len(mk.facts.pages[0]):
        return None, []
    bp = mk.facts.pages[-1][-1]
    edges = [bp.cols[0][0]] + [x1 for _, x1 in bp.cols]

    def column(x: float, starts: bool) -> int | None:
        candidates = edges[:-1] if starts else edges[1:]
        best = min(range(len(candidates)), key=lambda i: abs(candidates[i] - x))
        return best if abs(candidates[best] - x) <= EDGE_TOL_PT else None

    def inside(c) -> bool:
        return float(c["bbox"][0]) >= edges[0] - EDGE_TOL_PT and float(c["bbox"][2]) <= edges[-1] + EDGE_TOL_PT

    # review fix 1: only a cell wholly beside the block is left out; one across it stops the scan
    reaching = [c for c in mk.footer_cells if float(c["bbox"][2]) > edges[0] + EDGE_TOL_PT
                and float(c["bbox"][0]) < edges[-1] - EDGE_TOL_PT]
    rows: list[list[dict]] = []
    for cell in sorted(reaching, key=lambda c: (float(c["bbox"][1]), float(c["bbox"][0]))):
        if rows and abs(float(rows[-1][0]["bbox"][1]) - float(cell["bbox"][1])) <= EDGE_TOL_PT:
            rows[-1].append(cell)
        else:
            rows.append([cell])
    def check(row: list[dict]) -> tuple[list, str | None]:
        """The row's cells placed on the block's columns, in x order (review
        round 2: tops within EDGE_TOL_PT group in y order), and why it is no
        footer row: "keluar" (a cell reaches outside the block), "bentuk"
        (one cell, a cell off the column edges, a wrapped cell), "bertumpuk"
        (cells sharing a column, PdfSpecValidator::footerMk), "inden" (a cell's
        text on no L/C/R rule of its cell, FT-1) -- None: it is."""
        if not all(inside(c) for c in row):
            return [], "keluar"
        row = sorted(row, key=lambda c: float(c["bbox"][0]))
        placed = [(column(float(c["bbox"][0]), True), column(float(c["bbox"][2]), False), c) for c in row]
        if (len(row) < 2 or any(dari is None or sampai is None or sampai < dari for dari, sampai, _ in placed)
                or any(len(_lines(c)) > 1 for c in row)):
            return placed, "bentuk"
        if any(placed[i][0] <= placed[i - 1][1] for i in range(1, len(placed))):
            return placed, "bertumpuk"
        # FT-1: a cell's text the engine's L/C/R cannot place (a label set at an inner
        # column edge of its merged cell) -- the row stays penutup, where it keeps its x
        if any(_lines(c) and mk2.align_measured([(float(r["bbox"][0]), float(r["bbox"][2]),
                                                  float(c["bbox"][0]), float(c["bbox"][2]))
                                                 for r in _lines(c)]) is None
               for c in row):     # an empty cell has no text to place
            return placed, "inden"
        return placed, None

    baris, taken, records = [], [], []
    for k, row in enumerate(rows[:MAKS_FOOTER]):
        placed, problem = check(row)
        if problem == "keluar":
            # only when a block row under it was left out of the footer (a note across the
            # table between footer rows); a closing note under the footer is the normal case
            if any(check(below)[1] is None for below in rows[k + 1:]):
                warnings.append(f"tabel_mk: baris footer ({len(baris) + 1}) dengan sel menjangkau keluar blok "
                                "terakhir; baris ini dan di bawahnya tetap di penutup")
            break
        if problem == "bertumpuk":
            warnings.append(f"tabel_mk: baris footer blok terakhir dengan sel bertumpuk ({len(baris) + 1}); "
                            "baris ini dan di bawahnya tetap di penutup")
        if problem is not None:
            break
        row = [cell for _, _, cell in placed]
        sel = []
        for dari, sampai, cell in placed:
            lines = _lines(cell)
            isi, warning = units.literal(" ".join(_text(r) for r in lines))
            if warning:
                warnings.append(warning)
            item = {"isi": isi, "dari": dari, "sampai": sampai}
            align = mk2.align_of([(float(r["bbox"][0]), float(r["bbox"][2]),
                                   float(cell["bbox"][0]), float(cell["bbox"][2])) for r in lines])
            if align and align != "L":
                item["align"] = align
            sel.append(item)
            records += lines
        top = min(float(c["bbox"][1]) for c in row)
        bottom = max(float(c["bbox"][3]) for c in row)
        baris.append({"tinggi": round(units.mm(bottom - top, 2), 1), "sel": sel})
        taken += row
    if not baris:
        return None, []
    footer = {"baris": baris}
    modal = _modal([_face(r) for r in records], None)
    if modal is not None:
        font, warning = units.font(modal[0], modal[1], modal[2])
        if warning:
            warnings.append(warning)
        footer["font"] = font
    top = min(float(c["bbox"][1]) for c in taken)
    if mk2._side(mk.facts.rules.get(bp.page, []), True, top, edges[0], edges[-1]):
        footer["garis"] = True
    warnings.append(f"tabel_mk: {len(baris)} baris footer di blok terakhir (tabel_mk@2 footer)")
    return footer, taken


def footer_starts(footer: dict | None, taken: list[dict]) -> list[tuple[int, float]]:
    """F5f: (dari, left of its text, pt) of each `block_footer` cell that
    holds text -- `taken` is in `footer`'s sel order, row by row -- for
    `mk2._widen_prose`'s neighbour bound."""
    if not footer:
        return []
    sel = [s for b in footer["baris"] for s in b["sel"]]
    return [(s["dari"], min(float(r["bbox"][0]) for r in _lines(cell)))
            for s, cell in zip(sel, taken) if _lines(cell)]


def outside_footer(rules: list[dict], cells: list[dict]) -> list[dict]:
    """F5d TP-3: the table's footer rules less what the block footer (`cells`,
    `block_footer`'s) draws itself: a horizontal rule inside the footer's box
    goes, a vertical one keeps only its part under the footer (a side line
    running on beside a note row under the table)."""
    if not cells:
        return rules
    x0 = min(float(c["bbox"][0]) for c in cells) - EDGE_TOL_PT
    x1 = max(float(c["bbox"][2]) for c in cells) + EDGE_TOL_PT
    top = min(float(c["bbox"][1]) for c in cells) - EDGE_TOL_PT
    bottom = max(float(c["bbox"][3]) for c in cells)
    out = []
    for rule in rules:
        if rule.get("dir") == "v":
            if not (x0 <= rule["x"] <= x1) or rule["y"] + rule["h"] <= top:
                out.append(rule)
            elif rule["y"] + rule["h"] - bottom > EDGE_TOL_PT:
                out.append(dict(rule, y=bottom, h=rule["y"] + rule["h"] - bottom))
            continue
        centre = rule["y"] + rule["h"] / 2
        inside = x0 <= rule["x"] and rule["x"] + rule["w"] <= x1 and top <= centre <= bottom + EDGE_TOL_PT
        if not inside:
            out.append(rule)
    return out


# ---------- F4b amendment: source geometry for tabel_mk@2 (mk2.Facts) ----------

def _mk2_line(record) -> mk2.Line:
    x0, top, x1, bottom = (float(v) for v in record["bbox"])
    runs = [r for r in record.get("runs") or [] if (r.get("text") or "").strip()]
    font = (runs[0].get("font") or {}) if runs else {}
    colours = Counter((r.get("font") or {}).get("color") or "#000000" for r in runs)
    return mk2.Line(text=_text(record), x0=x0, x1=x1, top=top, bottom=bottom,
                    size=float(font.get("size") or 9.0), italic=_italic(record),
                    colour=colours.most_common(1)[0][0] if colours else None)


def _facts(members: list[Member], blocks: list[list[int]], name: int | None,
           page_rules: dict[int, list[dict]]) -> mk2.Facts:
    pages = []
    for index, member in enumerate(members):
        edges = _edges(member)
        page = []
        for b, block in enumerate(blocks):
            cols = [(edges[c], edges[c + 1]) for c in block]
            courses = []
            for group in course_rows(member, block):
                cells = [[] for _ in block]
                en = []
                boxes = []
                for r in group:
                    row = member.cells[r]
                    for position, c in enumerate(block):
                        lines = _lines(row[c]) if c < len(row) else []
                        if name is not None and position == name:
                            cells[position] += [_mk2_line(x) for x in lines if not _italic(x)]
                            en += [_mk2_line(x) for x in lines if _italic(x)]
                        else:
                            cells[position] += [_mk2_line(x) for x in lines]
                    boxes += [cell["bbox"] for cell in (row[c] for c in block if c < len(row)) if cell]
                if not boxes:
                    continue
                courses.append(mk2.Course(top=min(float(x[1]) for x in boxes),
                                          bottom=max(float(x[3]) for x in boxes), cells=cells, en=en))
            has_header = bool(member.header_rows)
            frame = [float(row[c]["bbox"][3]) for row in (member.cells[r] for r in body_of(member, block))
                     for c in block if c < len(row) and row[c]]
            bp = mk2.BlockPage(page=member.page, cols=cols,
                               header_top=member.top if has_header else None,
                               header_bottom=member.header_bottom if has_header else None,
                               courses=courses, exact=rows_are_courses(member, block),
                               frame_bottom=max(frame) if frame else None)
            if index == 0 and has_header:
                bp.cells = _head_cells(member, block, edges)
            page.append(bp)
        pages.append(page)
    exact = all(bp.exact for page in pages for bp in page)
    return mk2.Facts(pages=pages, rules={m.page: page_rules.get(m.page, []) for m in members},
                     name=name, exact_rows=exact)


def _head_cells(member: Member, block: list[int], edges: list[float]) -> list:
    """The header cells of one block, columns numbered within the block: the
    lowest cell with text per column (`anak` under a parent, else `penuh`) and
    each parent spanning >= 2 columns (`induk`)."""
    out, parents = [], {}
    for position, c in enumerate(block):
        chosen, level = None, "penuh"
        for depth, r in enumerate(member.header_rows):
            cell = _covering(member.cells, r, c, edges)
            if cell is None or not _lines(cell):
                continue
            spans = [q for q in block if float(cell["bbox"][0]) - EDGE_TOL_PT <= edges[q]
                     and edges[q + 1] <= float(cell["bbox"][2]) + EDGE_TOL_PT]
            lower = any(_covering(member.cells, r2, c, edges) not in (None, cell)
                        and _lines(_covering(member.cells, r2, c, edges))
                        for r2 in member.header_rows[depth + 1:])
            if len(spans) >= 2 and lower:
                entry = parents.setdefault(id(cell), [cell, []])
                entry[1].append(position)
                continue
            chosen, level = cell, ("anak" if any(position in v[1] for v in parents.values()) else "penuh")
        if chosen is None:
            continue
        x0, top, x1, bottom = (float(v) for v in chosen["bbox"])
        out.append(mk2.HeadCell(dari=position, sampai=position, x0=x0, x1=x1, top=top, bottom=bottom,
                                lines=[_mk2_line(x) for x in _lines(chosen)], level=level))
    for cell, positions in parents.values():
        x0, top, x1, bottom = (float(v) for v in cell["bbox"])
        out.append(mk2.HeadCell(dari=min(positions), sampai=max(positions), x0=x0, x1=x1, top=top,
                                bottom=bottom, lines=[_mk2_line(x) for x in _lines(cell)], level="induk"))
    return out


PARTNER_TOL_MM = 1.5     # B3: the other table's column starts, relative to its first, this close
                         # (spec 1.0; example7's two halves differ by 1.3mm -- ledger)
PARTNER_TOP_MM = 15.0    # B3: its header may start this much lower (-> geser_y)


def _partner(best: _Candidate, candidates: list, kosakata):
    """B3: the chain beside `best` on its pages -- same header roles in the
    same order, the same relative column pattern, on the same pages, to its
    right -- or None."""
    if len(best.blocks) != 1:
        return None
    head = best.members[0]
    edges = _edges(head)
    widths = [units.mm(edges[c] - edges[best.blocks[0][0]]) for c in best.blocks[0]]   # relative starts
    roles = _roles(head, best.blocks[0], kosakata)
    for other in candidates:
        if other is best or len(other.blocks) != 1 or other.first_page != best.first_page:
            continue
        o_head = other.members[0]
        o_edges = _edges(o_head)
        o_widths = [units.mm(o_edges[c] - o_edges[other.blocks[0][0]]) for c in other.blocks[0]]
        beside = o_edges[0] >= edges[-1] - EDGE_TOL_PT or o_edges[-1] <= edges[0] + EDGE_TOL_PT
        if (len(o_widths) != len(widths) or not beside
                or any(abs(a - b) > PARTNER_TOL_MM for a, b in zip(widths, o_widths))
                or _roles(o_head, other.blocks[0], kosakata) != roles
                or abs(units.mm(o_head.top - head.top)) > PARTNER_TOP_MM
                or not _same_pages(best, other)):
            continue
        return other
    return None


def _same_pages(a: _Candidate, b: _Candidate) -> bool:
    """The shorter chain's pages are the first pages of the longer one,
    whichever of the two is picked and whichever side it is on."""
    pa, pb = [m.page for m in a.members], [m.page for m in b.members]
    short, long_ = (pa, pb) if len(pa) <= len(pb) else (pb, pa)
    return long_[:len(short)] == short


def _roles(member: Member, block: list[int], kosakata) -> list:
    edges = _edges(member)
    out = []
    for c in block:
        ids, ens, _, parents = _header_text(member, c, edges)
        out.append(kosakata.role_of(parents + ids + ens) if kosakata is not None else
                   vocab.normalise(" ".join(ids)))
    return out


def _merge(left: MkTable, right: MkTable, warnings: list[str]) -> MkTable:
    """Two one-block tables side by side (B3) as one two-block tabel_mk: the
    left element with the right block added, the sample in the engine's order
    (per page: left rows, then right rows), members and rules of both."""
    element = dict(left.element)
    element["blok"] = left.element["blok"] + right.element["blok"]
    key_map = dict(zip([k["id"] if isinstance(k, dict) else k for k in right.element["isi"]],
                       [k["id"] if isinstance(k, dict) else k for k in left.element["isi"]]))
    for r_key, l_key in zip(right.element["isi"], left.element["isi"]):
        if isinstance(r_key, dict) and isinstance(l_key, dict) and "en" in r_key and "en" in l_key:
            key_map[r_key["en"]] = l_key["en"]
    pages = sorted(set(left.sample_pages) | set(right.sample_pages))
    sample, sample_pages = [], []
    for n in pages:
        for table in (left, right):
            for row, page in zip(table.sample, table.sample_pages):
                if page == n:
                    sample.append({key_map.get(k, k) if table is right else k: v for k, v in row.items()})
                    sample_pages.append(n)
    element["h_baris"] = round((left.element["h_baris"] + right.element["h_baris"]) / 2, 2)
    by_page = {m.page: m for m in right.members}
    members = []
    for m in left.members:
        o = by_page.get(m.page)
        if o is None:
            members.append(m)
            continue
        members.append(Member(m.entry, m.page, m.cells, m.header_rows, m.body_rows, m.footer_rows,
                              min(m.top, o.top), max(m.header_bottom, o.header_bottom),
                              max(m.body_bottom, o.body_bottom), max(m.bottom, o.bottom),
                              min(m.x0, o.x0), max(m.x1, o.x1), m.col_rows))
    table = MkTable(element=element, members=members, sample=sample,
                    consumed={n: left.consumed.get(n, set()) | right.consumed.get(n, set())
                              for n in set(left.consumed) | set(right.consumed)},
                    footer_cells=left.footer_cells + right.footer_cells,
                    footer_rules=left.footer_rules + right.footer_rules)
    table.sample_pages = sample_pages
    table.extra_ids = {m.entry["id"] for m in right.members}
    if left.facts is not None and right.facts is not None:
        pages_f = []
        by_page_f = {page[0].page: page for page in right.facts.pages}
        for page in left.facts.pages:
            pages_f.append(page + by_page_f.get(page[0].page, []))
        table.facts = mk2.Facts(pages=pages_f, rules=left.facts.rules, name=left.facts.name,
                                notes=left.facts.notes + right.facts.notes,
                                aligns=left.facts.aligns or right.facts.aligns,
                                exact_rows=left.facts.exact_rows and right.facts.exact_rows,
                                page_limit_mm=left.facts.page_limit_mm)
    warnings.append(f"tabel_mk: tabel {right.members[0].entry['id']} di samping tabel "
                    f"{left.members[0].entry['id']} dibaca sebagai blok kanan (B3)")
    return table


def _outside_blocks(rule: dict, member: Member, blocks: list[list[int]],
                    footer_top: float) -> list[dict]:
    """G-D1: a footer rule less its part inside a block that runs on as body
    rows (`_block_rows`) -- that block's own row lines, which tabel_mk
    draws. A vertical line stays whole where a footer cell of the other block
    ends on it (the boundary between the blocks)."""
    pieces = [rule]
    edges = _edges(member)
    for block in blocks:
        if block[0] not in member.col_rows:
            continue
        x0, x1 = edges[block[0]], edges[block[-1] + 1]
        low = max(float(member.cells[r][c]["bbox"][3]) for r in member.col_rows[block[0]]
                  for c in block if c < len(member.cells[r]) and member.cells[r][c])
        footer = [cell for r in member.footer_rows for c, cell in enumerate(member.cells[r])
                  if cell and r not in body_of(member, [c]) and float(cell["bbox"][1]) < low - EDGE_TOL_PT]
        out = []
        for piece in pieces:
            if piece.get("dir") == "v":
                x = piece["x"]
                inside = x0 - EDGE_TOL_PT <= x <= x1 + EDGE_TOL_PT
                shared = any(abs(float(cell["bbox"][0]) - x) <= EDGE_TOL_PT
                             or abs(float(cell["bbox"][2]) - x) <= EDGE_TOL_PT for cell in footer)
                if inside and not shared and piece["y"] < low - EDGE_TOL_PT:
                    bottom = piece["y"] + piece["h"]
                    if bottom - low > EDGE_TOL_PT:
                        out.append(dict(piece, y=low, h=bottom - low))
                    continue
                out.append(piece)
                continue
            centre = piece["y"] + piece["h"] / 2
            if not (footer_top - EDGE_TOL_PT <= centre < low - EDGE_TOL_PT):
                out.append(piece)
                continue
            a, b = piece["x"], piece["x"] + piece["w"]
            if x0 - a > EDGE_TOL_PT:
                out.append(dict(piece, w=min(b, x0) - a))
            if b - x1 > EDGE_TOL_PT:
                start = max(a, x1)
                out.append(dict(piece, x=start, w=b - start))
        pieces = out
    return pieces


def _clip(rule: dict, top: float, bottom: float) -> dict | None:
    """The part of a table rule inside the footer band [top, bottom]."""
    if rule.get("dir") == "v":
        y0, y1 = max(rule["y"], top), min(rule["y"] + rule["h"], bottom)
        return dict(rule, y=y0, h=y1 - y0) if y1 - y0 > EDGE_TOL_PT else None
    centre = rule["y"] + rule["h"] / 2
    return dict(rule) if top - EDGE_TOL_PT <= centre <= bottom + EDGE_TOL_PT else None
