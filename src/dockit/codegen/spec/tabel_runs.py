"""An unruled course table read from text runs -> `tabel_mk@1` (F4b).

Many transcripts draw their course table with no rules at all. Ingest
then keeps it only as a stream table that codegen's IR skips (stub-less,
`low_token_reality`), so `tabel.detect` never sees it and the recipe
falls back to one page of loose `teks`. This module reads such a table
from the page's own runs, and only runs when `tabel.detect` found no
ruled course table and a vocabulary (`--jenis`) is given:

1. rows: runs grouped by baseline (half the smallest size in the row);
   each row cut into chunks at its column gaps (`text.chunks`);
2. header: one to three rows whose chunks name >= 3 course-table roles
   (`kolom_mk`), a code or name column among them; a heading over two
   sub-headings ("Nilai" over "Huruf | Angka") is their parent line;
3. blocks: a header whose role sequence repeats is two tables side by
   side, read separately (their rows need not line up: shape B);
4. columns: the gaps no full course row crosses ("rivers"); a course row
   is one whose cells mostly match their column's `pola_isi`, a row with
   only a name-column chunk right under one continues its name, anything
   else ends the table;
5. pages: a later page whose header has the same signature (roles and
   relative x) continues the chain, even with a single row left.

The result is the same `MkTable` shape `tabel.detect` returns, with
`consumed_runs` naming the runs the table took, so `build()`, `_lanjutan`
and `penutup.compose` do not care where the table came from.
"""

import statistics
from collections import Counter
from dataclasses import dataclass, field

from . import mk2, tabel, text, units

ROW_TOL = 0.5            # x the smallest size in the row: one baseline
HEADER_GAP_LINES = 1.8   # header lines at most this many line heights apart
MAX_HEADER_ROWS = 3
MIN_HEADER_ROLES = 3
RIVER_SLACK_MM = 0.3     # chunks this close still share a column
SIGNATURE_TOL_MM = 2.0   # header x pattern match across pages
CONT_GAP_LINES = 1.6     # a wrapped name line is at most this far below
END_GAP_PITCH = 2.5      # a row this many pitches below the last ends the table
ROW_MATCH = 0.6          # share of a row's cells matching their column
ALIGN_TOL_MM = 0.4       # spread under which a column is left/right/centre aligned
HEAD_CENTRE_MM = 1.0     # A3a: same-width values centred under their heading this close are centred
H_PAD_RUNS = 1.0
MAX_UNREAD = 2           # rows right under the header that may be unreadable (overprinted)
SMALL_FACE_SHARE = 0.25  # body text mixing sizes is drawn at the smallest one with this share
COPY_TOL_MM = tabel.COPY_TOL_MM   # a copy page's header row: same y and column starts, this close
COPY_ABOVE_TOL_MM = 10.0  # the rows above it: as many (+-1), baselines this close (job B: 9.2)
COPY_ROWS = tabel.COPY_ROWS       # ... and as many table rows, within this share
OUTER_SLACK_MM = 3.0     # a chunk wholly this far outside the header's x extent is not the table's
MAX_SKIP = 2             # non-course lines inside the table (a sub-heading) skipped when rows resume
SEED_ROWS = 40           # rows the column regions and the cell checks are read from
SEED_SCAN = (4, 8)       # ... among the first a x columns + b rows under the header
FIRST_PITCH_LINES = 1.6  # the pitch before two courses are seen, in line heights
DEFAULT_PITCH_MM = 4.6   # no two one-line courses to measure a pitch from
H_BARIS_RANGE_MM = units.H_BARIS_RANGE_MM
HEADER_CELL_MM = 3.6     # tabel_mk@1 header ID cell: Cell(h 3.6) at y + 0.3 (V1_ID_DY_MM)
HEADER_CELL_DY_MM = 0.3
Y_MAXPAGE_MM = units.Y_MAXPAGE_MM   # the last page's batas_y floor
LABEL_TEXT = 40          # characters of a skipped line quoted in its warning


@dataclass
class Chunk:
    x0: float
    x1: float
    top: float
    bottom: float
    baseline: float
    size: float
    text: str
    runs: list
    synthetic: bool = False

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Row:
    baseline: float
    chunks: list[Chunk]

    @property
    def top(self) -> float:
        return min(c.top for c in self.chunks)

    @property
    def bottom(self) -> float:
        return max(c.bottom for c in self.chunks)

    @property
    def height(self) -> float:
        return max(c.size for c in self.chunks)


@dataclass
class Column:
    x0: float
    x1: float
    lines: list[str]
    role: str | None = None

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2


@dataclass
class Course:
    cells: dict[int, list[str]]      # column -> text lines
    baseline: float
    lines: int = 1
    first: float | None = None       # baseline of its first row, when a name line opens it above


@dataclass
class Block:
    header: list[Column]
    regions: list[tuple[float, float]]
    courses: list[Course]
    rows: list[Row]
    header_rows: list[Row]
    unread: int = 0
    skipped: list[str] = field(default_factory=list)   # non-course lines inside the table


@dataclass
class PageTable:
    page: int
    blocks: list[Block]
    signature: tuple
    consumed: set[int]
    start: int = 0           # index of its header's first row among the page's rows
    x_head: float = 0.0      # its first header column's x0 (pt): where a continuation is laid

    @property
    def top(self) -> float:
        return min(r.top for b in self.blocks for r in b.header_rows)

    @property
    def header_bottom(self) -> float:
        return max(r.bottom for b in self.blocks for r in b.header_rows)

    @property
    def body_bottom(self) -> float:
        return max(r.bottom for b in self.blocks for r in (b.rows or b.header_rows))

    @property
    def x0(self) -> float:
        return min(b.regions[0][0] for b in self.blocks)

    @property
    def x1(self) -> float:
        return max(b.regions[-1][1] for b in self.blocks)


_mm = units.mm_exact


def rows_of(runs: list[dict]) -> list[Row]:
    """Runs grouped into rows by baseline, top to bottom, each cut into
    chunks at its column gaps."""
    ordered = sorted(runs, key=lambda r: (r.get("baseline") or r["y"], r["x"]))
    groups: list[list[dict]] = []
    for run in ordered:
        base = run.get("baseline") or run["y"]
        if groups:
            last = groups[-1]
            ref = last[0].get("baseline") or last[0]["y"]
            tol = ROW_TOL * min(min(float(r["size"]) for r in last), float(run["size"]))
            if abs(base - ref) <= tol:
                last.append(run)
                continue
        groups.append([run])
    out = []
    for group in groups:
        line = sorted(group, key=lambda r: r["x"])
        chunks = []
        for chunk in text.chunks(line):
            joined = "".join(piece for piece, _ in text._joined(chunk)).strip()
            if not joined:
                continue
            chunks.append(Chunk(
                x0=float(chunk[0]["x"]), x1=float(chunk[-1]["x"]) + text.ink(chunk[-1]),
                top=min(float(r["y"]) for r in chunk),
                bottom=max(float(r["y"]) + float(r["h"]) for r in chunk),
                baseline=float(chunk[0].get("baseline") or chunk[0]["y"]),
                size=max(float(r["size"]) for r in chunk), text=joined, runs=chunk))
        if chunks:
            out.append(Row(baseline=chunks[0].baseline, chunks=chunks))
    return out


def _overlap(a0, a1, b0, b1) -> float:
    return min(a1, b1) - max(a0, b0)


def header_columns(rows: list[Row], kosakata) -> list[Column]:
    """The header rows' chunks as columns: a chunk that sits over chunks of
    a lower header row is their parent line, not a column of its own."""
    columns: list[Column] = []
    for depth, row in enumerate(rows):
        lower = [c for r in rows[depth + 1:] for c in r.chunks]
        for chunk in row.chunks:
            if any(_overlap(chunk.x0, chunk.x1, c.x0, c.x1) > 0 for c in lower):
                continue
            parents = [p.text for r in rows[:depth] for p in r.chunks
                       if _overlap(p.x0, p.x1, chunk.x0, chunk.x1) > 0]
            columns.append(Column(chunk.x0, chunk.x1, parents + [chunk.text]))
    columns.sort(key=lambda c: c.x0)
    for column in columns:
        column.role = kosakata.role_of(column.lines)
    return columns


def find_header(rows: list[Row], start: int, kosakata) -> tuple[int, list[Column]] | None:
    """Rows [start, start + k) as a course-table header: the k (1-3) that
    names the most roles, >= MIN_HEADER_ROLES with a code or name column."""
    if sum(1 for chunk in rows[start].chunks if kosakata.role_of([chunk.text])) < 2:
        return None     # a header's top line names columns itself (not a title over them)
    best = None
    for k in range(1, MAX_HEADER_ROWS + 1):
        group = rows[start:start + k]
        if len(group) < k:
            break
        if k > 1:
            gap = group[-1].baseline - group[-2].baseline
            if gap > HEADER_GAP_LINES * group[-2].height:
                break
        columns = header_columns(group, kosakata)
        roles = [c.role for c in columns if c.role]
        if len(roles) < MIN_HEADER_ROLES or not {"kode", "nama"} & set(roles):
            continue
        rank = (len(roles), len(set(roles)))
        if best is None or rank > best[2]:
            best = (k, columns, rank)
    if best is None:
        return None
    k, columns = best[0], best[1]
    # sub-headings ("T | P" under "Jam Pembelajaran") belong to the header
    # even when they name no role: fewer chunks than columns, each one
    # under a wider heading chunk just above
    names = [c for c in columns if c.role == "nama"]
    while k < MAX_HEADER_ROWS and start + k < len(rows):
        above, below = rows[start + k - 1], rows[start + k]
        if (below.baseline - above.baseline > HEADER_GAP_LINES * above.height
                or any(_overlap(c.x0, c.x1, n.x0, n.x1) > 0 for c in below.chunks for n in names)
                or not all(any(_overlap(c.x0, c.x1, p.x0, p.x1) > 0 for p in above.chunks)
                           for c in below.chunks)):
            break
        k += 1
        columns = header_columns(rows[start:start + k], kosakata)
    return k, columns


def split_blocks(columns: list[Column]) -> list[list[Column]]:
    """Two tables side by side repeat the same role sequence (shape B)."""
    roles = [c.role for c in columns]
    n = len(roles)
    for p in range(tabel.MIN_KOLOM, n - tabel.MIN_KOLOM + 1):
        if roles[:p] == roles[p:] and roles[0] is not None:
            return [columns[:p], columns[p:]]
    return [columns]


def signature(blocks: list[list[Column]]) -> tuple:
    head = blocks[0]
    return tuple((c.role, round(_mm(c.xc - head[0].xc), 1)) for b in blocks for c in b)


def same_signature(a: tuple, b: tuple) -> bool:
    return len(a) == len(b) and all(
        ra == rb and abs(xa - xb) <= SIGNATURE_TOL_MM for (ra, xa), (rb, xb) in zip(a, b))


def rivers(rows: list[Row]) -> list[tuple[float, float]]:
    """Column regions: the x ranges the given rows' chunks cover, merged
    where they touch (within RIVER_SLACK_MM)."""
    spans = sorted((c.x0, c.x1) for r in rows for c in r.chunks)
    slack = RIVER_SLACK_MM * units.PT_PER_MM
    out: list[list[float]] = []
    for x0, x1 in spans:
        if out and x0 <= out[-1][1] + slack:
            out[-1][1] = max(out[-1][1], x1)
        else:
            out.append([x0, x1])
    return [(a, b) for a, b in out]


def _region_of(chunk: Chunk, regions) -> int | None:
    """The column a chunk belongs to: the region it overlaps most (or, in a
    gap, the nearest), provided it reaches into neither neighbour's ink --
    a longer name than any seen still fits its own column."""
    slack = RIVER_SLACK_MM * units.PT_PER_MM
    best, best_key = None, None
    for i, (x0, x1) in enumerate(regions):
        overlap = _overlap(chunk.x0, chunk.x1, x0, x1)
        key = (overlap > 0, overlap if overlap > 0 else -abs((x0 + x1) / 2 - chunk.xc))
        if best_key is None or key > best_key:
            best, best_key = i, key
    lo = regions[best - 1][1] - slack if best > 0 else -float("inf")
    hi = regions[best + 1][0] + slack if best + 1 < len(regions) else float("inf")
    return best if chunk.x0 >= lo and chunk.x1 <= hi else None


def _split(chunk: Chunk, regions) -> list[tuple[int, Chunk]] | None:
    """A chunk that straddles columns (set too close for `text.chunks` to
    part, often one run: "12 MK112"): one word to each column it covers,
    the last column the rest. Its parts carry the column's own x, so they
    say nothing about alignment (`synthetic`)."""
    covered = [i for i, (x0, x1) in enumerate(regions) if _overlap(chunk.x0, chunk.x1, x0, x1) > 0]
    words = chunk.text.split()
    if len(covered) < 2 or covered != list(range(covered[0], covered[-1] + 1)) \
            or len(words) < len(covered):
        return None
    groups = [[w] for w in words[:len(covered) - 1]] + [words[len(covered) - 1:]]
    out = []
    for i, group in zip(covered, groups):
        x0, x1 = regions[i]
        out.append((i, Chunk(x0=x0, x1=x1, top=chunk.top, bottom=chunk.bottom,
                             baseline=chunk.baseline, size=chunk.size, text=" ".join(group),
                             runs=chunk.runs if i == covered[0] else [], synthetic=True)))
    return out


def place(row: Row, regions) -> list[tuple[int, Chunk]] | None:
    """Every chunk of a row in its column, a chunk that straddles two
    columns split between them; None when something still fits no column."""
    out = []
    for chunk in row.chunks:
        i = _region_of(chunk, regions)
        if i is not None:
            out.append((i, chunk))
            continue
        parts = _split(chunk, regions)
        if parts is None:
            return None
        out += parts
    return out


def header_for_regions(header: list[Column], regions) -> list[Column]:
    """The header column over each region: one to one, left to right, when
    there are as many of each (a centred heading over a left-aligned
    column need not overlap its cells); else the most overlapping one,
    or the nearest by centre."""
    if len(header) == len(regions):
        return list(header)
    out = []
    for x0, x1 in regions:
        best, best_overlap = None, 0.0
        for column in header:
            overlap = _overlap(x0, x1, column.x0, column.x1)
            if overlap > best_overlap:
                best, best_overlap = column, overlap
        if best is None:
            centre = (x0 + x1) / 2
            best = min(header, key=lambda c: abs(c.xc - centre))
        out.append(best)
    return out


def _roles_of_regions(header: list[Column], regions) -> list[str | None]:
    return [column.role for column in header_for_regions(header, regions)]


def _inside(rows: list[Row], header: list[Column]) -> list[Row]:
    """The rows with every chunk wholly outside the header's x extent (plus
    OUTER_SLACK_MM) left out -- a margin note, a stamp beside the table is
    page content, not a cell of its first or last column (review-3 #2)."""
    slack = OUTER_SLACK_MM * units.PT_PER_MM
    lo = min(c.x0 for c in header) - slack
    hi = max(c.x1 for c in header) + slack
    out = []
    for row in rows:
        chunks = [c for c in row.chunks if c.x1 >= lo and c.x0 <= hi]
        if chunks:
            out.append(row if len(chunks) == len(row.chunks) else Row(row.baseline, chunks))
    return out


def read_body(rows: list[Row], header: list[Column], kosakata, *, regions=None,
              min_rows: int = tabel.MIN_BARIS) -> Block | None:
    """The course rows under a header, or None when fewer than `min_rows`.
    `regions` (a continuation page) reuses the head page's columns."""
    patterns = kosakata.pola_isi
    width = len(header)
    rows = _inside(rows, header)
    full = [r for r in rows[:SEED_SCAN[0] * width + SEED_SCAN[1]] if len(r.chunks) >= width - 1]
    if regions is None:
        seed = [r for r in full if len(r.chunks) == Counter(len(x.chunks) for x in full)
                .most_common(1)[0][0]] if full else []
        regions = rivers(seed[:SEED_ROWS])
    if len(regions) < tabel.MIN_KOLOM:
        return None
    roles = _roles_of_regions(header, regions)
    name = roles.index("nama") if "nama" in roles else None
    # the role a row's cell is checked against: the header's, unless the
    # seed rows' cells say otherwise ("Nilai" over numbers, "T | P" under
    # "Jam Pembelajaran")
    seen: dict[int, list[str]] = {}
    for row in full[:SEED_ROWS]:
        for i, chunk in place(row, regions) or []:
            seen.setdefault(i, []).append(chunk.text)
    checks = []
    for i, role in enumerate(roles):
        texts = seen.get(i, [])
        own = tabel.column_role(role, texts, patterns)
        fit = tabel.column_role(None, texts, patterns)
        checks.append(own[0] if own[1] >= tabel.MIN_POLA or fit[1] < tabel.MIN_POLA else fit[0])

    def course_row(placed) -> bool:
        hits = sum(1 for i, c in placed if checks[i] in patterns and patterns[checks[i]].search(c.text))
        return len(placed) >= tabel.MIN_KOLOM and hits >= ROW_MATCH * len(placed)

    def name_only(placed) -> bool:
        return name is not None and bool(placed) and all(i == name for i, _ in placed)

    courses: list[Course] = []
    accepted: list[Row] = []
    pitches: list[float] = []
    pending: list[Row] = []     # name lines above the course they open (valign M)
    skipped: list[str] = []
    unread = 0

    def pitch_now(last: Row) -> float:
        return statistics.median(pitches) if pitches else FIRST_PITCH_LINES * last.height

    def resumes(k: int) -> int | None:
        """review-3 #4: rows[k] is no course row; the index of the course row
        that resumes the table within MAX_SKIP lines and END_GAP_PITCH of
        the last course (none of the lines between a new table's header)."""
        last = accepted[-1]
        for j in range(k + 1, min(k + 1 + MAX_SKIP, len(rows))):
            if find_header(rows, j - 1, kosakata) is not None:
                return None
            placed = place(rows[j], regions)
            if placed is None or name_only(placed) or not course_row(placed):
                continue
            if rows[j].baseline - last.baseline > END_GAP_PITCH * pitch_now(last):
                return None
            return j
        return None

    k = 0
    while k < len(rows):
        row = rows[k]
        placed = place(row, regions)
        last = accepted[-1] if accepted else None
        if placed is not None and last is not None and \
                row.baseline - last.baseline > END_GAP_PITCH * pitch_now(last):
            break
        if placed is not None and name_only(placed):
            nxt = rows[k + 1] if k + 1 < len(rows) else None
            below = place(nxt, regions) if nxt is not None else None
            gap_prev = row.baseline - last.baseline if last is not None else float("inf")
            if (below is not None and not any(i == name for i, _ in below) and course_row(below)
                    and nxt.baseline - row.baseline <= CONT_GAP_LINES * row.height
                    and nxt.baseline - row.baseline < gap_prev):
                # review-3 #3: a name line just above a course row that has no name
                # of its own opens that course (the other cells centred on it)
                pending.append(row)
                accepted.append(row)
                k += 1
                continue
            if courses and row.baseline - last.baseline <= CONT_GAP_LINES * last.height:
                course = courses[-1]
                course.cells.setdefault(name, []).extend(c.text for _, c in placed)
                course.lines += 1
                accepted.append(row)
                k += 1
                continue
        if placed is None or not course_row(placed):
            if not courses and unread < MAX_UNREAD:
                unread += 1     # a heading line overprinting the first row (shape B)
                k += 1
                continue
            j = resumes(k) if courses else None
            if j is None:
                break
            skipped += [" ".join(c.text for c in r.chunks) for r in rows[k:j]]
            k = j
            continue
        if courses:
            pitches.append(row.baseline - courses[-1].baseline)
        cells: dict[int, list[str]] = {}
        for i, chunk in placed:
            cells.setdefault(i, []).append(chunk.text)
        course = Course(cells=cells, baseline=row.baseline)
        if pending:
            lines = [c.text for r in pending for _, c in place(r, regions)]
            cells[name] = lines + cells.get(name, [])
            course.lines += len(pending)
            course.first = pending[0].baseline
            pending = []
        courses.append(course)
        accepted.append(row)
        k += 1
    if len(courses) < min_rows:
        return None
    return Block(header=header, regions=regions, courses=courses, rows=accepted, header_rows=[],
                 unread=unread, skipped=skipped)


def page_table(runs: list[dict], page: int, kosakata, *, like: tuple | None = None,
               regions: list | None = None, x_head: float | None = None,
               from_row: int = 0) -> PageTable | None:
    """The course table on one page: the first header at or after row
    `from_row` that reads (or, for a continuation page, the first whose
    signature is `like`). A continuation page reuses the head page's
    `regions`, moved by where its header starts against `x_head` (a duplex
    margin shifts the whole page: review-3 #8)."""
    rows = rows_of(runs)
    for start in range(from_row, len(rows)):
        found = find_header(rows, start, kosakata)
        if found is None:
            continue
        k, columns = found
        blocks_cols = split_blocks(columns)
        sig = signature(blocks_cols)
        if like is not None and not same_signature(sig, like):
            continue
        moved = regions
        if regions is not None and x_head is not None:
            dx = blocks_cols[0][0].x0 - x_head
            moved = [[(a + dx, b + dx) for a, b in block] for block in regions]
        header_rows = rows[start:start + k]
        below = rows[start + k:]
        blocks = []
        for b, cols in enumerate(blocks_cols):
            lo = -float("inf") if b == 0 else (blocks_cols[b - 1][-1].x1 + cols[0].x0) / 2
            hi = float("inf") if b == len(blocks_cols) - 1 else (cols[-1].x1 + blocks_cols[b + 1][0].x0) / 2
            mine = [r for r in (Row(r.baseline, [c for c in r.chunks if lo <= c.xc < hi]) for r in below)
                    if r.chunks]
            mine = rows_of([run for r in mine for c in r.chunks for run in c.runs])
            body = read_body(mine, cols, kosakata,
                             regions=None if moved is None else moved[b],
                             min_rows=tabel.MIN_BARIS if like is None else 1)
            if body is None:
                blocks = []
                break
            body.header_rows = [Row(r.baseline, [c for c in r.chunks if lo <= c.xc < hi]) for r in header_rows]
            body.header_rows = [r for r in body.header_rows if r.chunks]
            blocks.append(body)
        if not blocks:
            continue
        consumed = {id(run) for b in blocks for r in b.header_rows + b.rows
                    for c in r.chunks for run in c.runs}
        return PageTable(page=page, blocks=blocks, signature=sig, consumed=consumed,
                         start=start, x_head=blocks_cols[0][0].x0)
    return None


def _closed(table: PageTable, runs: list[dict], is_footer) -> bool:
    """A chain page is closed when anything but a running footer or a page
    number sits under its body (a summary, a signature): the next page
    is then not a continuation, even if its header looks the same."""
    bottom = table.body_bottom
    return any(float(run["y"]) > bottom and id(run) not in table.consumed and not is_footer(run)
               for run in runs)


def _face(chunks: list[Chunk], fallback: tuple, *, smallest: bool = False) -> tuple:
    """The face most of the text is set in, by character count -- or, with
    `smallest`, the smallest size that still sets SMALL_FACE_SHARE of it
    (rows alternating 9/11pt: at 11pt every name re-wraps in the engine)."""
    faces: Counter = Counter()
    for chunk in chunks:
        for run in chunk.runs:
            faces[(run["family"], run["style"], round(float(run["size"]), 1))] += len(run["text"])
    if not faces:
        return fallback
    if smallest:
        total = sum(faces.values())
        sizes: Counter = Counter()
        for (_, _, size), n in faces.items():
            sizes[size] += n
        common = [s for s, n in sizes.items() if n >= SMALL_FACE_SHARE * total]
        # review-3 #1: OCR sizes (bbox heights) can spread so no size holds the
        # share -- then the most common size, never an empty min()
        size = min(common) if common else sizes.most_common(1)[0][0]
        family, style, _ = max((f for f in faces if f[2] == size), key=faces.get)
        return family, style, size
    return faces.most_common(1)[0][0]


def _rata_left(heights: list[float]) -> int:
    """How many rows the engine's `bagi_rata` puts in the left block
    (PdfSpecTabelMk::bagiKolom: left until it holds half the height)."""
    total, left, i = sum(heights), 0.0, 0
    while i < len(heights) and left < total / 2:
        left += heights[i]
        i += 1
    return i


def _spread(values: list[float]) -> float:
    return _mm(max(values) - min(values)) if values else 0.0


def _column_chunks(block: Block, i: int) -> list[Chunk]:
    return [c for row in block.rows for j, c in (place(row, block.regions) or [])
            if j == i and not c.synthetic]


def _same_width_centre(block: Block, i: int) -> float | None:
    """The median centre (pt) of a column whose values are all the same
    width (a digit, a grade: A3a) -- None for any other column."""
    chunks = _column_chunks(block, i)
    if chunks and _spread([c.x0 for c in chunks]) <= ALIGN_TOL_MM and _spread([c.x1 for c in chunks]) <= ALIGN_TOL_MM:
        return statistics.median(c.xc for c in chunks)
    return None


def _narrow_centre(block: Block, i: int) -> float | None:
    """G-D7 (G0 item 4): the median centre (pt) of a column whose every value is
    narrower than its heading (a grade under "Nilai Huruf") -- None otherwise."""
    chunks = _column_chunks(block, i)
    head = header_for_regions(block.header, block.regions)[i]
    if chunks and all(c.x1 - c.x0 < head.x1 - head.x0 for c in chunks):
        return statistics.median(c.xc for c in chunks)
    return None


def _align(block: Block, i: int) -> str:
    chunks = _column_chunks(block, i)
    x0 = _spread([c.x0 for c in chunks])
    x1 = _spread([c.x1 for c in chunks])
    xc = _spread([c.xc for c in chunks])
    centre = _same_width_centre(block, i)
    if centre is not None:
        # F4b amendment A3a: every value the same width (a digit, a grade) -- the
        # spreads cannot tell; centred under its heading is centred
        head = header_for_regions(block.header, block.regions)[i]
        if abs(_mm(centre - head.xc)) <= HEAD_CENTRE_MM:
            return "C"
        # review-3 #7: ... and ending where its heading ends (not starting there) is right-aligned
        if (abs(_mm(statistics.median(c.x1 for c in chunks) - head.x1)) <= HEAD_CENTRE_MM
                and abs(_mm(statistics.median(c.x0 for c in chunks) - head.x0)) > HEAD_CENTRE_MM):
            return "R"
    narrow = _narrow_centre(block, i) if centre is None else None
    if narrow is not None:
        # G-D7 (G0 item 4, A3a extended): short values set on one x0 whose median
        # centre sits under their wider heading's centre -- from x alone "left" and
        # "centred" cannot be told apart; under the heading's centre is centred
        # -- but values starting where the heading starts are left aligned
        # (review-GD567 M1, as review-3 #7's R rule)
        head = header_for_regions(block.header, block.regions)[i]
        if (abs(_mm(narrow - head.xc)) <= HEAD_CENTRE_MM
                and abs(_mm(statistics.median(c.x0 for c in chunks) - head.x0)) > HEAD_CENTRE_MM):
            return "C"
    if x0 <= ALIGN_TOL_MM or (x0 <= x1 and x0 <= xc):
        return "L"
    if x1 <= ALIGN_TOL_MM or x1 < xc:
        return "R"
    return "C"


def _edges(block: Block, aligns: list[str]) -> list[float]:
    """Column edges (pt): each left-aligned column starts 1mm (the FPDF
    cell margin) left of its text, each right-aligned one ends 1mm right
    of it, anything else splits the gap. A centred column of same-width
    values (A3a) beside a left- or right-aligned one mirrors its other edge
    around its values instead: that neighbour's short text says nothing
    about where the column starts."""
    margin = units.CMARGIN_MM * units.PT_PER_MM
    regions = block.regions
    heads = header_for_regions(block.header, regions)
    edges = [regions[0][0] - margin]
    mirrored: dict[int, tuple[int, float]] = {}   # edge -> (its column's other edge, value centre)
    for i in range(1, len(regions)):
        left, right = regions[i - 1][1], regions[i][0]
        own = heads[i - 1] is not heads[i]
        if aligns[i] == "L":
            edge = max(left, right - margin)
            if own:     # review-3 #6: never through the heading on the left (up to this text)
                edge = max(edge, min(heads[i - 1].x1, right))
            edges.append(edge)
        elif aligns[i - 1] == "R":
            edge = min(right, left + margin)
            if own:     # ... nor through the heading on the right
                edge = min(edge, max(heads[i].x0, left))
            edges.append(edge)
        else:
            edges.append((left + right) / 2)
            if aligns[i] == "C" and aligns[i - 1] == "L":
                centre = _same_width_centre(block, i)
                if centre is not None:
                    mirrored[i] = (i + 1, centre)
            elif aligns[i - 1] == "C" and aligns[i] == "R":
                centre = _same_width_centre(block, i - 1)
                if centre is not None:
                    mirrored[i] = (i - 1, centre)
    for i, (other, centre) in mirrored.items():
        # only against an inner edge fixed by the rules above (not the outer
        # edge, not one mirrored itself), clamped by the neighbours' text
        if 0 < other < len(regions) and other not in mirrored:
            edges[i] = min(max(2 * centre - edges[other], regions[i - 1][1]), regions[i][0])
    # F4b amendment: the outer columns reach as far as their heading does
    edges[0] = min(edges[0], heads[0].x0 - margin)
    edges.append(max(regions[-1][1], heads[-1].x1) + margin)
    return edges


def _header_lines(block: Block, i: int) -> list[str]:
    return header_for_regions(block.header, block.regions)[i].lines


def _cell_top_of(baseline_pt: float, h_mm: float, size_pt: float, offset: float = 0.0) -> float:
    """The y an FPDF Cell(h) must start at (minus `offset`) for its text to
    stand on `baseline_pt` -- `units.cell_top`, unrounded."""
    return _mm(baseline_pt) - 0.5 * h_mm - units.FPDF_BASELINE_FACTOR * _mm(size_pt) - offset


def detect(page_runs: dict[int, list[dict]], *, kosakata, page_height_mm: float,
           warnings: list[str], is_footer=lambda run: False) -> tabel.MkTable | None:
    """The best unruled course table and its continuation pages, as a
    `tabel_mk` with `consumed_runs`, or None.

    Every header that reads, on every page, is a candidate chain; the
    highest score wins, a tie (`tabel.SKOR_SERI`) going to the earliest
    page, then the most rows (spec §3.3, review-3 #5) -- a small earlier
    table with a vocabulary header no longer hides the course table.

    `consumed_runs` holds the `id()`s of the very run dicts in `page_runs`:
    the caller must look them up in those same objects, never in copies."""
    if kosakata is None:
        return None
    pages = sorted(page_runs)
    candidates = []
    for n in pages:
        start = 0
        while True:
            head = page_table(page_runs[n], n, kosakata, from_row=start)
            if head is None:
                break
            start = head.start + 1
            chain = [head]
            regions = [b.regions for b in head.blocks]
            for m in pages[pages.index(n) + 1:]:
                if _closed(chain[-1], page_runs[chain[-1].page], is_footer):
                    break
                nxt = page_table(page_runs[m], m, kosakata, like=head.signature, regions=regions,
                                 x_head=head.x_head)
                if nxt is None:
                    break
                chain.append(nxt)
            notes: list[str] = []
            found = _table(chain, kosakata, page_height_mm, notes)
            candidates.append((found, notes, {(t.page, t.start) for t in chain}))
    best = None
    accepted = [(found, notes, keys) for found, notes, keys in candidates if found is not None]
    if accepted:
        top = max(found[1] for found, _, _ in accepted)
        tied = [c for c in accepted if c[0][1] >= top - tabel.SKOR_SERI]
        best = max(tied, key=lambda c: (-c[0][0].first_page, len(c[0][0].sample), c[0][1]))
    for found, notes, keys in candidates:
        if found is None and (best is None or not keys & best[2]):
            warnings.extend(notes)      # a table elsewhere that did not qualify: why
    if best is None:
        return None
    warnings.extend(best[1])
    table = best[0][0]
    # FW-D I-1: every other chain that qualified (a second course table), for build()
    table.rivals = [[m.page for m in found[0].members] for found, _, keys in accepted
                    if found is not best[0] and not keys & best[2]]
    return table


def _table(chain: list[PageTable], kosakata, page_height_mm: float,
           warnings: list[str]) -> tuple[tabel.MkTable, float] | None:
    """The chain as `tabel_mk` with its score, or None (with a note)."""
    head = chain[0]
    first = head.blocks[0]
    ncols = len(first.regions)
    label = f"tabel_mk (run teks, halaman {head.page})"
    if any(len(b.regions) != ncols for t in chain for b in t.blocks):
        warnings.append(f"{label}: blok berbeda jumlah kolom; tabel dilewati")
        return None
    if ncols > tabel.MAX_KOLOM:
        warnings.append(f"tabel_mk: {ncols} kolom melebihi {tabel.MAX_KOLOM}, tabel dilewati")
        return None
    patterns = kosakata.pola_isi
    roles = _roles_of_regions(first.header, first.regions)
    notes: list[str] = []
    columns = []
    for i, role in enumerate(roles):
        texts = [" ".join(c.cells.get(i, [])) for t in chain for b in t.blocks for c in b.courses]
        columns.append(tabel.column_role(role, texts, patterns))
    rows = sum(len(b.courses) for t in chain for b in t.blocks)
    legend = any(kosakata.is_legend(_header_lines(first, i)) for i in range(ncols))
    value = tabel.score(roles, columns, rows, kosakata, legend, label, notes)
    if value is None:
        warnings.extend(notes)
        return None

    aligns = [_align(first, i) for i in range(ncols)]
    name = roles.index("nama") if "nama" in roles else None
    if name is not None:
        aligns[name] = "L"
    body_chunks = [c for t in chain for b in t.blocks for r in b.rows for c in r.chunks]
    header_chunks = [c for b in head.blocks for r in b.header_rows for c in r.chunks]
    f_isi = _face(body_chunks, ("helvetica", "", 9.0), smallest=True)
    f_head = _face(header_chunks, (f_isi[0], "B", f_isi[2]))

    def face(values):
        result, warning = units.font(*values)
        if warning:
            warnings.append(warning)
        return result

    pitches = [b.courses[k + 1].baseline - b.courses[k].baseline
               for t in chain for b in t.blocks for k in range(len(b.courses) - 1)
               if b.courses[k].lines == 1]
    pitch = _mm(statistics.median(pitches)) if pitches else DEFAULT_PITCH_MM
    size_isi = float(f_isi[2])
    # the engine's row is lines x h_baris + h_pad: keep h_pad only while a
    # line still has the room its text needs, so the rows keep the pitch
    line = max(H_BARIS_RANGE_MM[0], units.text_height(size_isi))
    h_pad = H_PAD_RUNS if pitch - H_PAD_RUNS >= line else max(0.0, round(pitch - line, 2))
    h_baris = round(min(H_BARIS_RANGE_MM[1], max(H_BARIS_RANGE_MM[0], pitch - h_pad)), 2)
    size_head = float(f_head[2])

    def tops(table: PageTable) -> tuple[float, float]:
        block = table.blocks[0]
        head_base = min(c.baseline for r in block.header_rows for c in r.chunks)
        y_header = _cell_top_of(head_base, HEADER_CELL_MM, size_head, HEADER_CELL_DY_MM)
        y_body = _cell_top_of(block.courses[0].baseline, h_baris, size_isi, h_pad / 2)
        return round(y_header, 1), round(max(y_body - y_header, 1.0), 1)

    def filled(table: PageTable, y_header: float, h_header: float) -> float:
        used = sum(c.lines * h_baris + h_pad for c in table.blocks[0].courses)
        return round(y_header + h_header + used + tabel.BREAK_SLACK_MM, 1)

    y_pertama, h_header = tops(head)
    last_limit = round(page_height_mm - Y_MAXPAGE_MM, 1)
    if len(chain) > 1:
        y_lanjutan, h_lanj = tops(chain[1])
        if abs(h_lanj - h_header) > tabel.PAGE_DRIFT_TOL_MM:
            warnings.append(f"{label}: tinggi header halaman {chain[1].page} berbeda "
                            "(h_header memakai halaman pertama)")
    else:
        y_lanjutan = tabel.DEFAULT_Y_LANJUTAN
    batas_pertama = min(filled(head, y_pertama, h_header), last_limit) if len(chain) > 1 else last_limit
    batas_lanjutan = (min(filled(chain[1], y_lanjutan, h_header), last_limit)
                      if len(chain) > 2 else last_limit)
    if len(chain) == 2:
        batas_lanjutan = batas_pertama      # spec B2, as tabel._build
    # the last page of a two-block table: when the source did not split it
    # the way `bagi_rata` would, fill left first up to where the source's
    # left block ends (only while that page's batas is its own)
    halaman_akhir = "bagi_rata"
    last = chain[-1]
    if len(last.blocks) == 2 and len(chain) <= 2:
        heights = [c.lines * h_baris + h_pad for b in last.blocks for c in b.courses]
        left = len(last.blocks[0].courses)
        if _rata_left(heights) != left:
            halaman_akhir = "isi_kiri_dulu"
            y_top = y_pertama if len(chain) == 1 else y_lanjutan
            end = min(filled(last, y_top, h_header), last_limit)
            if len(chain) == 1:
                batas_pertama = end
            else:
                batas_lanjutan = end
            warnings.append(f"{label}: halaman terakhir diisi kiri dulu ({left} baris kiri, "
                            f"seperti sumber)")

    taken: set[str] = set()
    isi, header = [], []
    for i in range(ncols):
        lines = [units.literal(line)[0] for line in _header_lines(first, i)]
        slug = units.slug(" ".join(lines), taken, f"kolom{i + 1}")
        isi.append({"id": slug, "mode": "tumpuk"} if i == name else slug)
        header.append([lines[0]] if len(lines) == 1 else [lines[0], " ".join(lines[1:])])
    blok = []
    for block in head.blocks:
        edges = _edges(block, aligns)
        blok.append({"x": units.mm(edges[0]),
                     "kolom": [round(units.mm(edges[i + 1], 2) - units.mm(edges[i], 2), 1)
                               for i in range(ncols)]})
    element = {
        "komponen": "tabel_mk@1",
        "y_pertama": y_pertama, "y_lanjutan": y_lanjutan,
        "batas_y": {"pertama": batas_pertama, "lanjutan": batas_lanjutan},
        "blok": blok, "isi": isi, "align": aligns, "header": header,
        "font_isi": face(f_isi),
        "font_en": face((f_isi[0], "I", max(size_isi - 1, 4.0))),
        "font_header": face(f_head),
        "font_header_en": face(f_head),
        "warna_en": "#000000",
        "h_baris": h_baris, "h_pad": h_pad, "h_header": h_header,
        "garis_baris": False,
        "susunan": {"halaman_penuh": "isi_kiri_dulu", "halaman_akhir": halaman_akhir},
    }
    def box_bottom(table: PageTable) -> float:
        """Where the last course's row box ends (pt): its first line's cell top
        (as `tops` solves it) plus its lines x h_baris + h_pad -- the bottom
        the engine's rows end at, a little under the text (Task 29b-F)."""
        ends = [table.body_bottom]
        for block in table.blocks:
            if block.courses:
                last = block.courses[-1]
                base = last.first if last.first is not None else last.baseline
                top = _cell_top_of(base, h_baris, size_isi, h_pad / 2)
                ends.append((top + last.lines * h_baris + h_pad) * units.PT_PER_MM)
        return max(ends)

    members = [tabel.Member({"id": f"runs_p{t.page:04d}", "page": t.page}, t.page, [], [],
                            list(range(sum(len(b.courses) for b in t.blocks))), [],
                            t.top, t.header_bottom, t.body_bottom, box_bottom(t), t.x0, t.x1)
               for t in chain]
    sample = []
    for t in chain:
        for block in t.blocks:
            for course in block.courses:
                row = {}
                for i, key in enumerate(isi):
                    row[key["id"] if isinstance(key, dict) else key] = " ".join(course.cells.get(i, []))
                sample.append(row)
    warnings.append(f"{label}: tabel tanpa garis dibaca dari run teks, "
                    f"{len(chain)} halaman, {rows} baris")
    for text_ in (line for t in chain for b in t.blocks for line in b.skipped):
        warnings.append(f"{label}: baris {text_[:LABEL_TEXT]!r} di tengah tabel bukan baris MK; "
                        "dilewati -- baris MK sesudahnya tetap dibaca, baris ini tidak masuk "
                        "tabel_mk (di pita tabel: dibuang)")
    unread = sum(b.unread for t in chain for b in t.blocks)
    if unread:
        warnings.append(f"{label}: {unread} baris tepat di bawah header tidak terbaca "
                        "(teks bertumpuk); dibuang")
    table = tabel.MkTable(element=element, members=members, sample=sample)
    table.consumed_runs = {t.page: t.consumed for t in chain}
    table.sample_pages = [t.page for t in chain for block in t.blocks for _ in block.courses]
    table.facts = _facts(chain, aligns, name, y_pertama, y_lanjutan, element["h_header"])
    table.facts.faces = _column_faces(chain, name, f_isi, face)
    return table, value


def _column_faces(chain: list[PageTable], name: int | None, f_isi: tuple, face) -> list | None:
    """F5d items 5-6 (unruled): per column, the recipe face of the face most
    of its text is set in (`_face`, `smallest` as `font_isi`'s), the name
    column's italic EN chunks left out, where it differs from `f_isi`; None
    where it does not, and None when no column differs."""
    ncols = len(chain[0].blocks[0].regions)

    def kept(i):
        return [c for t in chain for b in t.blocks for c in _column_chunks(b, i)
                if not (i == name and c.runs and all("I" in (r.get("style") or "") for r in c.runs))]

    # the baseline is measured over the same chunks (the name column's italic EN left out)
    base = units.font(*_face([c for i in range(ncols) for c in kept(i)], tuple(f_isi), smallest=True)[:3])[0]
    out = []
    for i in range(ncols):
        found = _face(kept(i), tuple(f_isi), smallest=True)
        out.append(face(found) if units.font(*found[:3])[0] != base else None)
    return out if any(out) else None


def _run_line(chunk: Chunk) -> mk2.Line:
    italic = all("I" in (r.get("style") or "") for r in chunk.runs) if chunk.runs else False
    colours = Counter(r.get("color") or "#000000" for r in chunk.runs)
    return mk2.Line(text=chunk.text, x0=chunk.x0, x1=chunk.x1, top=chunk.top, bottom=chunk.bottom,
                    size=chunk.size, italic=italic,
                    colour=colours.most_common(1)[0][0] if colours else None)


def _facts(chain: list[PageTable], aligns: list[str], name: int | None, y_pertama: float,
           y_lanjutan: float, h_header: float) -> mk2.Facts:
    """The source geometry of an unruled table (mk2.Facts): column edges as
    the recipe draws them, the header zone the recipe gives it, header cells
    from the header chunks (a chunk over >= 2 columns is a parent), and every
    course with the chunks of its rows."""
    pt = units.PT_PER_MM
    pages = []
    for index, table in enumerate(chain):
        y_head = (y_pertama if index == 0 else y_lanjutan) * pt
        page = []
        for block in table.blocks:
            edges = _edges(block, aligns)
            cols = [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]
            courses = []
            starts = {c.first if c.first is not None else c.baseline for c in block.courses}
            current = None
            for row in block.rows:
                placed = place(row, block.regions) or []
                if row.baseline not in starts and current is None:
                    continue      # above the first course (unread rows under the header)
                if row.baseline in starts:
                    current = mk2.Course(top=row.top, bottom=row.bottom, cells=[[] for _ in cols])
                    courses.append(current)
                current.bottom = max(current.bottom, row.bottom)
                for i, chunk in placed:
                    if i >= len(cols) or chunk.synthetic:
                        continue
                    line = _run_line(chunk)
                    if name is not None and i == name and line.italic:
                        current.en.append(line)
                    else:
                        current.cells[i].append(line)
            for k, course in enumerate(courses):   # a course's box reaches halfway to its neighbours
                if k + 1 < len(courses):
                    mid = (course.bottom + courses[k + 1].top) / 2
                    course.bottom, courses[k + 1].top = mid, mid
            bp = mk2.BlockPage(page=table.page, cols=cols, header_top=y_head,
                               header_bottom=y_head + h_header * pt, courses=courses)
            if index == 0:
                bp.cells = _head_cells(block, cols, y_head, y_head + h_header * pt)
            page.append(bp)
        pages.append(page)
    return mk2.Facts(pages=pages, rules={}, name=name, aligns=list(aligns), unruled=True)


def _head_cells(block: Block, cols, top: float, bottom: float) -> list:
    chunks = [c for r in block.header_rows for c in r.chunks]
    out, parents = [], []
    for chunk in chunks:
        spans = [i for i, (x0, x1) in enumerate(cols) if _overlap(chunk.x0, chunk.x1, x0, x1) > 0.3 * (x1 - x0)]
        if len(spans) >= 2 and any(o is not chunk and o.top > chunk.bottom - 0.5
                                   and _overlap(o.x0, o.x1, chunk.x0, chunk.x1) > 0 for o in chunks):
            parents.append((min(spans), max(spans), chunk))
    parent_ids = {id(c) for _, _, c in parents}
    splits = {}      # (dari, sampai) -> the line between that parent and its children
    for dari, sampai, chunk in parents:
        kids = [o for o in chunks if id(o) not in parent_ids and o.top > chunk.bottom - 0.5
                and _overlap(o.x0, o.x1, chunk.x0, chunk.x1) > 0]
        low = min((o.top for o in kids), default=chunk.bottom)
        split = splits[(dari, sampai)] = (chunk.bottom + low) / 2
        out.append(mk2.HeadCell(dari=dari, sampai=sampai, x0=cols[dari][0], x1=cols[sampai][1], top=top,
                                bottom=split, lines=[_run_line(chunk)], level="induk"))
    for i, (x0, x1) in enumerate(cols):
        mine = [c for c in chunks if id(c) not in parent_ids and x0 <= c.xc <= x1]
        under = next(((d, s_) for d, s_, _ in parents if d <= i <= s_), None)
        cell_top = splits[under] if under is not None else top
        out.append(mk2.HeadCell(dari=i, sampai=i, x0=x0, x1=x1, top=cell_top, bottom=bottom,
                                lines=[_run_line(c) for c in mine],
                                level="anak" if under is not None else "penuh"))
    return out


def layout_above(runs: list[dict], top: float) -> list[tuple[float, float]]:
    """The rows above a table as (baseline, first x) in mm: the biodata
    block's shape, whatever language its labels are in."""
    return [(_mm(row.baseline), _mm(row.chunks[0].x0))
            for row in rows_of([run for run in runs if float(run["y"]) < top])]


def _header_row(rows: list[Row], kosakata) -> int | None:
    for i in range(len(rows)):
        if find_header(rows, i, kosakata) is not None:
            return i
    return None


def _table_rows(rows: list[Row], top: float, bottom: float) -> int:
    """Text rows between a header and a table bottom -- wrapped name lines
    included, so a translation that wraps differently still counts alike."""
    return sum(1 for row in rows if top < row.baseline <= bottom)


def is_copy(runs: list[dict], head_runs: list[dict], head_page: int, kosakata) -> bool:
    """F4b §3.5: a page after the chain closed that repeats the head page is
    a copy (a translated transcript) -- structurally, without reading its
    language: a header row at the same place with its columns starting at
    the same x (COPY_TOL_MM), about as many rows above it in about the
    same places (COPY_ABOVE_TOL_MM: a translated letterhead and biodata
    wrap differently), and about as many table rows (COPY_ROWS) down to
    the head table's bottom."""
    if kosakata is None:
        return False
    head_rows = rows_of(head_runs)
    at = _header_row(head_rows, kosakata)
    head = page_table(head_runs, head_page, kosakata)
    if at is None or head is None:
        return False
    header = head_rows[at]
    rows = rows_of(runs)
    for row in rows:
        # a column heading in another language is another width: it lines
        # up by its left edge, its centre or its right edge, whichever holds
        if (len(row.chunks) != len(header.chunks)
                or abs(_mm(row.baseline - header.baseline)) > COPY_TOL_MM
                or any(min(abs(_mm(c.x0 - h.x0)), abs(_mm(c.xc - h.xc)), abs(_mm(c.x1 - h.x1))) > COPY_TOL_MM
                       for c, h in zip(row.chunks, header.chunks))):
            continue
        a, b = layout_above(head_runs, header.top), layout_above(runs, row.top)
        if abs(len(a) - len(b)) > 1 or any(abs(ya - yb) > COPY_ABOVE_TOL_MM
                                           for (ya, _), (yb, _) in zip(a, b)):
            return False
        n_head = _table_rows(head_rows, header.baseline, head.body_bottom)
        n_copy = _table_rows(rows, row.baseline, head.body_bottom)
        return abs(n_copy - n_head) <= COPY_ROWS * max(n_head, 1)
    return False
