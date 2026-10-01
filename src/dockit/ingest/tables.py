"""Table detection: ruled tables first, then whitespace-aligned ones.

Which strategy fired is recorded, because stream results are markedly less
trustworthy and the agent needs to know when to go read the page instead.
"""

import re
from collections import Counter

from . import fonts
from .textlayer import WORD_GAP_EM

_LATTICE = {"vertical_strategy": "lines", "horizontal_strategy": "lines"}
_STREAM = {"vertical_strategy": "text", "horizontal_strategy": "text",
           "intersection_tolerance": 5}

MIN_ROWS = 2
MIN_COLS = 2

# Stream detection infers columns from whitespace and therefore needs a
# density gate to keep ordinary aligned prose from becoming a table.  A
# lattice candidate has a materially stronger signal: the source actually
# drew the cell boundaries.  Sparse ruled forms are still tables, so applying
# the stream gate to lattice candidates discards legitimate half-empty grids.
_STREAM_FILL_RATIO = 0.5

# Continuation detection: a page's first table is treated as continuing the
# previous page's last table when both (a) its column count matches and (b)
# its bbox sits within this fraction of the page height from the top -- i.e.
# there is little or no content above it, consistent with a table that simply
# carries on from the prior page with no repeated header.
#
# Measured on a real two-page academic transcript (doc2, "Transkrip
# Akademik - 1674201165.pdf"): the genuine continuation's table bbox top was
# y=56.69 on a 941.10pt-tall page -- ratio 0.060, and literally nothing
# (empty crop) above it. The same document's page-1 table, which is NOT a
# continuation, starts at y=227.9 (ratio 0.242) below a multi-line header
# block. 0.15 sits with real margin between the two observed values: well
# above the genuine continuation's 0.060, well below the unrelated table's
# 0.242.
PAGE_TOP_RATIO = 0.15

# A page-wide rectangle that is only filled, never stroked, is a backdrop
# painted behind the page's content, not a table frame: it draws no edge
# of its own. pdfplumber's `lines` strategy makes edges from every rect,
# fill-only ones included, so a backdrop whose sides coincide with a
# table's outer rules carries every row rule out to its own top and bottom
# and lattice reads the whole page as one grid.
#
# Measured on gelombang3's example6 (F4 page, 609.1 x 935.0pt), which
# paints a white fill-only rect behind each page's content, as wide as its
# course table:
#   page 1: 42.7-567.7 x 42.7-893.2pt = 86.2% of the width, 91.0% of the
#           height (the page inside its 15mm margins). With it, lattice
#           found one 62-row table over the whole page and the course
#           table was lost to primitives.
#   page 2: 42.7-567.7 x 42.7-402.0pt = 86.2% x 38.4% (it stops under the
#           closing lines). With it, the continuation table's bbox ran on
#           over the closing lines to the backdrop's bottom edge.
# The rules of that same table are fill-only rects too (0.7pt bars, 49% of
# the width), so "fill-only" alone is no test; a rule is thin and a cell or
# shaded header band is a row high, a few percent of the page. 0.8 of the
# width sits below example6's 0.862 with room for wider margins; 0.3 of the
# height below page 2's 0.384, and is some twenty of its course rows --
# more than any band a table shades. The investigation's patch (fill-only rects over
# 30% of the page's area) gave the same tables on both pages.
# A stroked rect of any size is a real frame and still counts.
BACKDROP_MIN_WIDTH = 0.8
BACKDROP_MIN_HEIGHT = 0.3


def is_continuation(entry: dict, page_height: float, prev_cols: int) -> bool:
    """True when `entry` (a page's first detected table) looks like it
    continues the previous page's last table.

    Both signals are required -- column count alone is too easy to satisfy
    by coincidence:
      - same column count as the table it would continue
      - positioned near the top of its page (see PAGE_TOP_RATIO)

    If this later proves too eager (unrelated same-width tables near a page
    top get merged) or too shy (genuine continuations start a bit lower, or
    a header block sits between the notional top and the table), the fix is
    to add a third signal rather than re-tune this ratio -- e.g. comparing
    the continuation candidate's column *widths* against the table it would
    continue, not just its count.
    """
    if not page_height:
        return False
    cols = len(entry["header"])
    if cols != prev_cols:
        return False
    top = entry["bbox"][1]
    return (top / page_height) <= PAGE_TOP_RATIO


def match_continuations(page_tables: list[dict], page_height: float,
                        prev_tables: list[dict]) -> list[tuple[dict, dict]]:
    """Pair this page's tables with the previous page's table each one
    continues. Returns a list of (entry, prev_entry) pairs; `prev_entry`
    items are the caller's own lightweight records and must carry `bbox`,
    `cols`, `id` and `adjacent` (the last one is what tells a side-by-side
    previous page apart from a merely multi-table one -- see below).

    Two distinct cases, deliberately kept apart, and what separates them is
    NOT how many tables the previous page had -- it is whether those tables
    form a side-by-side ("sejajar") group, which `detect_adjacent` has
    already decided by the time this runs (at least one member of such a
    group carries an `adjacent` back-pointer):

    - The previous page's tables were NOT an adjacency group: either it had
      a single table (the overwhelmingly common shape, and the one every
      existing continuation test covers) or several STACKED ones, which is
      just as ordinary a page. Only this page's FIRST detected table is
      considered, against the previous page's LAST/BOTTOM-most table --
      because a table that carries on across a page break is by definition
      the last thing on its page, and reading order puts it last in the
      detection list. Matching a stacked page by position instead would be
      actively wrong: two vertically stacked tables share the same x0, so
      "nearest x0" ties and (`min` being stable) picks the TOP table, i.e.
      the one that demonstrably did NOT run out of page.

    - The previous page's tables WERE an adjacency group. Attaching this
      page's continuation to whichever of them happened to be detected last
      is simply wrong -- on the real two-member layout both members carry
      on, and pairing by detection order silently welds the left column's
      rows onto the right column's. Members are matched by horizontal
      position instead: each of this page's tables takes the previous
      page's still-unclaimed table whose x0 is nearest its own. A
      side-by-side group keeps its left/right identity across the page
      break, which is exactly the property the pairing needs (and unlike a
      stacked page, its members have genuinely DIFFERENT x0 values, so
      "nearest x0" discriminates), and each previous table can be claimed
      only once so two continuations can never collapse onto one parent.

    Header text cannot help disambiguate here and is deliberately not
    consulted: a genuine continuation has no repeated header row, so its
    `header` field holds a DATA row until this function's caller overwrites
    it with the parent's -- comparing it against the parent's header would
    reject every real continuation.
    """
    if not page_tables or not prev_tables:
        return []
    if not any(prev.get("adjacent") for prev in prev_tables):
        prev = prev_tables[-1]
        first = page_tables[0]
        if is_continuation(first, page_height, prev["cols"]):
            return [(first, prev)]
        return []

    available = list(prev_tables)
    pairs: list[tuple[dict, dict]] = []
    for entry in sorted(page_tables, key=lambda e: e["bbox"][0]):
        if not available:
            break
        best = min(available,
                   key=lambda prev: abs(prev["bbox"][0] - entry["bbox"][0]))
        if not is_continuation(entry, page_height, best["cols"]):
            continue
        available.remove(best)
        pairs.append((entry, best))
    return pairs


# Side-by-side ("sejajar") detection: two tables on the SAME page,
# positioned left/right of each other -- e.g. a KHS document's two
# half-width grade tables that a human reads as one wider table. This is a
# WITHIN-page relationship, unrelated to (and never confused with) the
# cross-page `continues` field above; it gets its own `adjacent` field on
# the table entry (the id of the table immediately to its LEFT, or None),
# so a chain of 2+ side-by-side tables can be walked left-to-right the same
# way a `continues` chain is walked.
#
# All FOUR signals below are required, following is_continuation's
# convention: no single one of them is sufficient, and the docstring names
# which and why. This heuristic is more dangerous than is_continuation or
# the duplicate-header check above: those only affect what a consumer
# should *trust*, while this one changes STRUCTURE -- wrongly merging two
# unrelated tables silently scrambles real content into the wrong columns,
# and the result looks plausible rather than broken. Being conservative
# here matters more than catching every real case.
#
# Measurements below come from the real "sejajar" document in this
# project's sample set, example_dokumen/79d7470c-7a04-456b-8cc7-
# b8a903840ba8.pdf -- a one-page A4 (595.30 x 841.89pt) academic record
# whose course list is laid out as two genuinely side-by-side tables:
#
#   t01  bbox [38.30, 287.75, 282.20, 645.85]  w 243.90  h 358.10  33 rows
#   t02  bbox [296.70, 287.75, 555.20, 634.95]  w 258.50  h 347.20  32 rows
#
# both headed ['No.', 'Mata Kuliah', 'sks', 'Nilai'], t01 numbering its
# rows 1..32 and t02 continuing 33..63. This is the unambiguous target
# case, and every threshold has to fire on it.
#
#   - substantial VERTICAL overlap, measured against the TALLER table:
#     the two tables occupy (most of) the same vertical band, the way two
#     side-by-side columns of one logical layout do. Dividing by the taller
#     table's height is the load-bearing detail. Dividing by the SHORTER
#     one (as this originally did) scores 1.0 for ANY short table that
#     merely sits inside a tall table's vertical band -- e.g. a small
#     2-column "Total SKS / IPK" summary box beside a long grade list,
#     which is a perfectly ordinary layout in exactly these transcript and
#     KHS documents. That merged the summary's two values onto the first
#     course row and blank-padded the rest: plausible-looking garbage.
#     Measured values, all as overlap / taller height, all re-measured off
#     the generated fixture PDFs rather than computed by hand:
#       real document above ...................................... 0.970
#       fixture, both members sharing one y-band ................. 1.000
#       fixture, legitimate member with half the rows ............ 0.500
#       summary box (h 60) beside a tall list (h 260) ............ 0.231
#       two ordinary *stacked* tables on one page ................ 0.000
#     0.4 sits below the legitimate short-member case and well above the
#     summary-box false positive. Note this threshold does NOT reject the
#     three adversarial cases described under the header signal below --
#     they score 0.667, 0.583 and 1.000. Geometry gets this heuristic only
#     as far as "these two could be halves of one table"; it is the header
#     text that decides whether they are.
#
#   - a real, non-trivial HORIZONTAL gutter between them, with no
#     horizontal overlap, expressed as a fraction of the PAGE WIDTH rather
#     than as raw points. The original 18pt constant was borrowed from
#     textlayer.GUTTER_MIN_WIDTH, which separates a real empty column from
#     kerning noise *in prose*, where inter-column whitespace is wide;
#     table borders sit far closer together, and 18pt rejected the real
#     document above outright. Measured gutters:
#       real document above ................. 14.50pt = 0.0244 of 595.30
#       fixture pair ........................ 100.0pt = 0.1680 of 595.28
#       near-touching tables, 5pt apart ...... 5.00pt = 0.0084 of 595.28
#       touching or horizontally overlapping .. <= 0pt = <= 0
#     0.015 (8.93pt on this A4 page) clears the real document's gutter by
#     1.6x while still rejecting the 5pt near-touch, and scales with the
#     page instead of assuming A4. A page-relative ratio is used because a
#     gutter is a typographic gap that scales with the paper, not a fixed
#     number of points.
#
#   - the two tables have the SAME COLUMN COUNT. Free, and it separates a
#     legitimately shorter side-by-side member (same columns, 0.500
#     overlap) from the summary-box false positive (different columns) when
#     geometry alone cannot. It is a NECESSARY condition and nothing more:
#     a genuine "one logical table split into two columns" layout does
#     repeat its column structure, but the converse -- which an earlier
#     calibration comment here effectively claimed -- is false, and that
#     inverted implication is what left the next false-positive class open.
#     It does cost the detection of side-by-side members with genuinely
#     different column counts; that trade is deliberate, and `--to docx`
#     still merges such a group coherently if a manifest declares one by
#     hand.
#
#   - the two tables have IDENTICAL HEADER TEXT (normalised for case and
#     surrounding whitespace). This is the signal that actually closes the
#     false-positive class, and it is free. Three fresh adversarial PDFs
#     built at the real document's own 14.5pt gutter pass all THREE signals
#     above and used to merge into plausible-looking garbage:
#       4-col grade-scale legend (Nilai/Huruf/Bobot/Predikat)
#         beside a 4-col course list ........ overlap 0.667, cols 4 = 4
#       4-col Semester/SKS/IPS/IPK summary
#         beside a 4-col course list ........ overlap 0.583, cols 4 = 4
#       two unrelated 2-col key/value boxes
#         (Keterangan/Nilai | Biaya/Jumlah) . overlap 1.000, cols 2 = 2
#     The first produced rows like ['1','Mata Kuliah 1','2','A','80-100',
#     'A','4.00','Sangat Baik'] with the tail blank-padded on the right --
#     and a grade-scale legend beside a course list is an ordinary layout
#     in exactly these transcript/KHS documents. All three have DIFFERENT
#     header text, and the target corpus (re-measured directly off the
#     files, not taken on report) reads:
#       79d7470c-...pdf (the real sejajar PDF) . ['No.','Mata Kuliah',
#                                                 'sks','Nilai'] x 2
#                                                 -- identical
#       khs/KHS Template (2 tabel, sejajar).docx  16 cols = 8 x 2,
#                                                 identical
#       transkrip akademik/*(2 tabel, sejajar*)   14 cols = 7 x 2,
#         (all 6 files) ......................... identical
#       transkrip 1 (potrait, 2 tabel, sejajar,
#         header tidak berulang).docx ..........  10 cols = 5 x 2, NOT
#         quite identical -- see below
#     ("header tidak berulang" in those filenames means the header is not
#     repeated on the next PAGE, not across the two halves.)
#
#     That last file is the one honest caveat, and it is recorded rather
#     than rounded off: its halves are ['NO.', 'MATA KULIAH/COURSE',
#     'SKS/ CREDIT', 'NILAI/ GRADE', ':'] and the same four names followed
#     by ''. The two halves' REAL columns match exactly; what differs is a
#     narrow fifth separator column, printed as ':' on the left half and
#     empty on the right. The comparison is deliberately left strict
#     anyway: loosening it to ignore empty or punctuation-only header cells
#     would make two headers that are ENTIRELY empty or punctuation compare
#     equal, which is a much easier accident than a separator column and
#     would reopen the door this signal exists to shut. Those files are
#     Word templates rather than ingest inputs (ingest reads PDFs), so the
#     miss is not currently reachable; if a PDF of that layout ever needs
#     detecting, the right fix is to teach the comparison about separator
#     columns specifically, not to weaken it in general -- and `--to docx`
#     still merges the group if a manifest declares `adjacent` by hand.
#
#     The reason this signal works is structural, not statistical: two
#     halves of one printed table repeat that table's own header verbatim,
#     while two different tables cannot, because they are about different
#     things.
VERTICAL_OVERLAP_RATIO = 0.4
ADJACENT_GUTTER_MIN_RATIO = 0.015


def _vertical_overlap_ratio(a_bbox, b_bbox) -> float:
    """Shared vertical extent as a fraction of the TALLER box's own height.

    Dividing by the taller box (not the shorter, not the union) is what
    makes "a short thing parked inside a tall thing's band" score low --
    see the module comment above for why that mattered.
    """
    top = max(a_bbox[1], b_bbox[1])
    bottom = min(a_bbox[3], b_bbox[3])
    overlap = max(0.0, bottom - top)
    tallest = max(a_bbox[3] - a_bbox[1], b_bbox[3] - b_bbox[1])
    if tallest <= 0:
        return 0.0
    return overlap / tallest


def _normalized_header(entry: dict) -> list[str]:
    """`entry`'s header with per-cell case and surrounding whitespace
    flattened, for comparing two side-by-side halves' headers.

    Normalisation is deliberately shallow -- case and edge whitespace only.
    Two halves of ONE printed table carry the same header words in the same
    order; anything looser (dropping punctuation, sorting, fuzzy matching)
    would start letting genuinely different headers through, which is the
    whole failure mode this signal exists to close.
    """
    return [str(cell).strip().lower() for cell in entry["header"]]


def is_adjacent(left: dict, right: dict, page_width: float) -> bool:
    """True when table entry `right` sits immediately to the right of table
    entry `left` on the same page, as one logical table split into two
    columns rather than two unrelated tables.

    All FOUR signals are required, and no three of them are enough -- see
    the module comment above for the measured numbers behind each:
      - vertical overlap >= VERTICAL_OVERLAP_RATIO of the TALLER table's
        height (not the shorter table's: that scored 1.0 for any short box
        parked inside a tall table's band)
      - a real horizontal gutter, >= ADJACENT_GUTTER_MIN_RATIO of the page
        width, with no horizontal overlap
      - identical column counts
      - identical header TEXT, compared case- and whitespace-insensitively

    Why each one alone, and each combination short of all four, is
    insufficient:
      - Geometry alone is not enough because the dangerous false positive (a
        small summary box beside a long list) is geometrically
        indistinguishable from a legitimately shorter side-by-side member.
      - The column count alone is trivially satisfied by coincidence, and --
        this is the part the first calibration got backwards -- "a genuine
        side-by-side layout repeats its column structure" is a NECESSARY
        condition, not a sufficient one. Geometry + equal column counts
        still merged three ordinary transcript layouts at the real
        document's own 14.5pt gutter: a 4-column grade-scale legend
        (Nilai/Huruf/Bobot/Predikat) beside a 4-column course list, a
        4-column per-semester Semester/SKS/IPS/IPK summary beside the same
        list, and two unrelated 2-column key/value boxes. All three produce
        exactly the plausible-looking garbage this heuristic must not
        produce.
      - The header text is what actually distinguishes "one logical table
        printed in two columns" from "two different tables that happen to
        line up": the former repeats its own header verbatim in each half,
        the latter cannot, because two different tables are about different
        things. It is free, and it kills all three false positives above
        while accepting every real target case (see the module comment's
        corpus measurements). Header text alone is not enough either -- two
        genuinely stacked instances of the same table shape share a header
        and must never be merged horizontally, which is what the geometry
        signals reject.

    The header-text check strictly implies the column-count one; the count
    is kept as its own explicit early reject because it is O(1) and states
    the structural requirement independently of the text.

    Entries need `bbox` (the usual pdfplumber (x0, top, x1, bottom)
    4-tuple) and `header`.
    """
    if not page_width:
        return False
    left_bbox, right_bbox = left["bbox"], right["bbox"]
    gutter = right_bbox[0] - left_bbox[2]
    if gutter <= 0 or (gutter / page_width) < ADJACENT_GUTTER_MIN_RATIO:
        return False
    if len(left["header"]) != len(right["header"]):
        return False
    if _normalized_header(left) != _normalized_header(right):
        return False
    return _vertical_overlap_ratio(left_bbox, right_bbox) >= VERTICAL_OVERLAP_RATIO


def detect_adjacent(page_tables: list[dict], page_no: int,
                    page_width: float) -> list[str]:
    """Set `adjacent` on entries in `page_tables` (mutated in place) that
    sit side-by-side with an earlier (by x0) entry on the same page, and
    return warnings naming every pair found -- this changes STRUCTURE (see
    module comment above), so it stays disclosed rather than a silent
    change, mirroring this project's warning philosophy for every other
    geometry-based judgment call.

    Pairing walks left-to-right by bbox x0 and links each table to the
    NEAREST table on its right that satisfies is_adjacent, skipping ones
    that do not. Strictly-consecutive pairing (the original rule) looked
    safer but silently missed genuine pairs whenever a third, unrelated
    table's x0 happened to sort between them -- e.g. a left member at
    x0=40, an unrelated box lower down the page at x0=150, and the right
    member at x0=340: both consecutive pairs fail and the real pair is
    never found. Safety comes from is_adjacent's three signals, not from
    the pairing order.

    Each table is claimed at most once as a left neighbour and at most once
    as a right neighbour, and links only ever point leftward in x0 order,
    so the resulting `adjacent` graph is always a set of acyclic
    left-to-right chains with no duplicate targets.
    """
    warnings: list[str] = []
    if len(page_tables) < 2:
        return warnings
    ordered = sorted(page_tables, key=lambda entry: entry["bbox"][0])
    claimed: set[str] = set()
    for index, left in enumerate(ordered):
        for right in ordered[index + 1:]:
            if right["id"] in claimed:
                continue
            if not is_adjacent(left, right, page_width):
                continue
            right["adjacent"] = left["id"]
            claimed.add(right["id"])
            warnings.append(
                f"page {page_no}: table {right['id']} sits side-by-side with "
                f"table {left['id']} -- they will be merged into one wider "
                f"table when converting to docx; verify the columns line up "
                f"as expected")
            break
    return warnings


def _clean(rows) -> list[list[str]]:
    return [[(cell or "").replace("\n", " ").strip() for cell in row]
            for row in rows]


# A stream table is accepted on whitespace alignment alone, so pdfplumber
# will happily lay a grid over ordinary prose and cut through words --
# "PENDIDIKAN," becomes "PENDIDIKA" and "N,". Neither fragment is a word on
# the page, and that is the signal: a real table's cells contain real words.
#
# Measured over this repo's corpus, legitimate stream tables score exactly
# 1.000 (borderless_table, airy_borderless_table) while damaged ones score
# 0.691 (tight_ledger -- "c"+"ol" fifty times) and 0.576 (file_input/tes4.pdf
# -- a 20x6 grid over a page of prose). 0.90 sits inside that gap at the
# conservative end: it tolerates one token in ten being unmatched, which
# absorbs a stray hyphenation without flagging, and still catches a table
# that has begun to fragment.
#
# DELIBERATELY NOT shared with convert/layout_ir.accept_stream_table. That
# function is handed the candidate table's own lines and asks whether the
# cells explain the region they claim, so LOW coverage there means the table
# under-explains. Here the input is the whole page's words and LOW reality
# means the table invented tokens. Opposite sign, different input; the two
# thresholds share a number and nothing else. `ingest` must also never
# import from `convert`, which is downstream of it.
TOKEN_REALITY_MIN = 0.90

# Lattice tables are never measured: ingest removes their text from the page
# (see ingest/__init__.py's table_bboxes), so the same ratio reads 0.000 to
# 0.091 for perfectly good tables.
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def _page_tokens(words) -> Counter:
    """Case-folded word-token multiplicities over pdfplumber word dicts."""
    counter: Counter = Counter()
    for word in words:
        counter.update(_TOKEN_RE.findall((word.get("text") or "").casefold()))
    return counter


def _token_reality(rows, page_words) -> float | None:
    """What fraction of this table's tokens are real words on the page.

    `page_words` must come from a PLAIN `page.extract_words()` -- no
    `extra_attrs` -- never from the `extra_attrs=["fontname", "size"]` list
    `extract_tables` also builds for font measurement. pdfplumber starts a
    new word wherever a requested extra attribute changes mid-run, so a
    bolded "Wi" inside "Widget" splits that ONE page word into two, "Wi" and
    "dget", while `extract_table` reads the cell's text as the intact
    "widget" (`extract_table` walks characters, not words, and never sees
    the split). Measuring reality against the attributed list then makes
    "widget" un-matchable no matter how correct the table is -- it is
    flagging a tokenisation artefact, not real damage. A plain word list has
    no such attribute boundaries, so it starts and ends a word exactly where
    `extract_table` does: on whitespace. Reproduced on a 4x4 borderless
    stream table with a two-character bold prefix on three body rows --
    reality against the attributed list measured 0.8636 (flagged); against
    the plain list, 1.0000 (correct). Roughly one word in ten carrying any
    mid-word font or size change crosses TOKEN_REALITY_MIN this way:
    superscript footnote markers, ordinals, currency glyphs in another face,
    small caps, subscripts in scientific tables -- none of them damage.

    None -- not 0.0 -- when there is nothing to measure: a table of empty
    cells, or a page whose words could not be extracted. Absence of evidence
    is not evidence of fabrication, and returning 0.0 there would flag every
    such table.

    Multiplicities, not sets: tight_ledger's damage is the same two fragments
    repeated fifty times, which a set would score as two misses.

    What this measures, precisely, is WORD-BOUNDARY VIOLATION, not
    tabularity. It answers "did this grid's cell boundaries land inside a
    word", nothing more. A grid laid over ordinary prose whose column
    gutters happen to fall on space characters is exactly as bogus a table
    as one that cuts words in half, but it scores 1.000 here and passes
    unflagged -- the metric has no opinion on whether the cells it measured
    are columns of data or just prose that got lucky about where the lines
    fell. `ijazah1` is caught only because its cuts happened to land
    mid-word; a differently-spaced grid over the same prose could dodge this
    signal entirely. It is a real, useful signal with this stated limit, not
    a table detector.
    """
    table: Counter = Counter()
    for row in rows:
        for cell in row:
            if cell:
                table.update(_TOKEN_RE.findall(str(cell).casefold()))
    if not table:
        return None
    page = _page_tokens(page_words)
    if not page:
        return None
    return sum((table & page).values()) / sum(table.values())


def _duplicate_header_values(header) -> list[str]:
    """Return the distinct non-empty values that appear more than once in
    `header`, in first-seen order. Empty-string cells are common in real
    headers (merged sub-header columns) and must never count as
    duplicates -- only a repeated *non-empty* name is a real signal that
    the table is, e.g., two side-by-side tables merged into one."""
    seen: set[str] = set()
    dupes: list[str] = []
    for value in header:
        if not value:
            continue
        if value in seen and value not in dupes:
            dupes.append(value)
        seen.add(value)
    return dupes


def _usable(rows, strategy: str = "stream") -> tuple[bool, str | None]:
    """Return (ok, reason). reason is None when ok, else a short human
    explanation with the observed numbers, for the caller to turn into a
    warning."""
    n_rows = len(rows)
    n_cols = len(rows[0]) if rows else 0
    if n_rows < MIN_ROWS:
        return False, f"too few rows (got {n_rows}, need >= {MIN_ROWS})"
    if n_cols < MIN_COLS:
        return False, f"too few columns (got {n_cols}, need >= {MIN_COLS})"
    if strategy == "stream":
        filled = sum(1 for row in rows for cell in row if cell)
        total = n_rows * n_cols
        ratio = filled / total if total else 0.0
        if ratio < _STREAM_FILL_RATIO:
            return False, (f"fill ratio {ratio:.2f} below threshold "
                            f"{_STREAM_FILL_RATIO:.2f} "
                            f"({filled}/{total} cells filled)")
    return True, None


def _words_in(words, bbox) -> list[dict]:
    """Words whose centre falls inside `bbox`.

    Filters an already-extracted word list rather than calling
    `page.crop(bbox).extract_words()`: crop raises when a bbox strays a
    hair outside the page box, and a table's bbox comes from
    find_tables rather than from a guaranteed-inside rectangle.
    """
    x0, top, x1, bottom = bbox
    return [w for w in words
            if x0 <= (w["x0"] + w["x1"]) / 2 <= x1
            and top <= (w["top"] + w["bottom"]) / 2 <= bottom]


def _chars_in(chars, bbox) -> list[dict]:
    """Characters whose centre falls inside `bbox`.

    The same test `_words_in` applies to words and `fonts.color_in`
    applies to colour, kept here as its own name because `_font_of`
    needs the characters themselves rather than a colour derived from
    them. Deliberately not merged with `color_in`: that one answers
    "what colour is this region", this one answers "which glyphs are
    in it", and collapsing the two would put a font concern inside a
    colour helper.
    """
    x0, top, x1, bottom = bbox
    return [c for c in chars
            if x0 <= (c["x0"] + c["x1"]) / 2 <= x1
            and top <= (c["top"] + c["bottom"]) / 2 <= bottom]


def _font_of(words, chars=(), bbox=None) -> dict | None:
    """One font dict for a set of words, or None if there are none.

    Same six keys as a block's font (see textlayer._make_block) so a
    consumer reads tables and prose through one shape -- `color`
    included: it is measured from `chars` (a page's `page.chars`) inside
    `bbox`, via the same fonts.color_in that textlayer._assign_colors
    uses. Colour is deliberately NOT read off the words: pdfplumber only
    emits the extra attributes you ask for, and asking for
    `non_stroking_color` in extract_words re-splits words (see
    fonts.color_in). A missing/empty `chars` simply yields color None,
    the same "not measurable" answer a region with no glyphs gives.

    Both the name and the size are the DOMINANT values, not the first
    word's: a table's body is many words and one oddity must not speak
    for it.
    """
    measured = words
    if not measured:
        # A cell can hold text and still own no word. pdfplumber merges
        # two adjacent cell texts into ONE word wherever the source draws
        # them with no gap: the reference transcript's "Huruf"/"Angka"
        # header pair arrives as a single `HurufAngka` whose centre falls
        # 0.32pt past the "Huruf" cell's right edge, so `_words_in` gives
        # it to "Angka" and leaves "Huruf" with nothing.
        #
        # The cell's TEXT is right regardless, because extract_table
        # assigns CHARACTERS to cells -- so the two halves of one cell's
        # description were arriving on different bases, and the converter
        # saw a cell with text but no font and fell back to Word's own
        # default face. Falling back to the characters puts the font on
        # the same basis as the text it describes. Same centre-inside-bbox
        # test as fonts.color_in, so a neighbour's glyphs cannot speak for
        # this cell.
        measured = _chars_in(chars, bbox) if bbox is not None else []
    if not measured:
        return None
    name = fonts.dominant([w.get("fontname") or "" for w in measured]) or ""
    size = fonts.dominant([round(float(w.get("size") or 0.0), 2)
                           for w in measured])
    color = fonts.color_in(chars, bbox) if bbox is not None else None
    return {"name": name, "size": size, **fonts.describe(name),
            "color": color}


def _cell_lines(chars, bbox, font_size) -> list[list[float]]:
    """The bounding box of each line of text inside `bbox`, in reading
    order, or `[]` for a region with no glyphs.

    Measured from CHARACTERS, never words. A word is the wrong unit
    here for the same reason it was the wrong unit for a cell's font
    (see `_font_of`): pdfplumber merges two adjacent cell texts into one
    word wherever the source draws them with no gap, so a cell can hold
    text and own no word at all. Characters are also what extract_table
    assigns to cells, so text, font and extent all rest on one basis.

    Whitespace is excluded via `str.strip()`, which is Unicode-whitespace
    semantics rather than zero-ink semantics: it drops NBSP (the case
    that matters -- a trailing one is exactly the failure this guards
    against), but not U+200B, U+FEFF, U+00AD, nor a space a subset font
    with no ToUnicode surfaces as `(cid:3)`. None of those occur in the
    reference corpus, so this is a stated limitation, not a fix for
    every way a "blank" character can arrive.

    Two characters share a line when their vertical centres differ by
    less than HALF the font size: 4.5pt in the reference document's 9pt
    header and 3.5pt in its 7pt body, against a real line pitch of 11pt
    and 8.5pt respectively -- measured headroom of 2.4x and up, because
    pdfplumber derives a character's top/bottom from font metrics rather
    than glyph ink, so every character on one line reports the same
    pair and the within-line spread this band has to absorb is exactly
    zero. A font size of zero counts as unmeasurable, the same as no
    font size at all -- `_font_of` can report a `size` of `0.0` when its
    source lacks a `size` key, and treating that as a real (zero-width)
    band would put every character on its own line. Membership is tested
    against the group's FIRST member rather than its last, the same rule
    `graphics.merge_collinear` uses for its lanes -- the safer of the two
    choices, not one the reference geometry is known to need, since a
    within-line spread of zero makes the two anchors agree on every real
    line measured so far. Without a measurable font size there is no
    pitch to reason from, so the whole cell is one line.

    No consumer distinguishes this per-line decomposition today: both
    `cell_alignment` and `cell_vertical` (in `convert/docx_layout.py`)
    reduce `lines` with `min`/`max` across every line, which is exactly
    the union box -- collapsing this to one union line leaves the
    emitted alignment byte-identical. So the band above, the
    reading-order sort and the first-member anchor affect no current
    output; they exist for the sidecar's own future consumers.
    """
    inside = [c for c in _chars_in(chars, bbox)
              if (c.get("text") or "").strip()]
    if not inside:
        return []
    inside.sort(key=lambda c: ((c["top"] + c["bottom"]) / 2, c["x0"]))
    band = (float(font_size) / 2.0) if font_size else None
    groups = [[inside[0]]]
    for char in inside[1:]:
        centre = (char["top"] + char["bottom"]) / 2
        first = (groups[-1][0]["top"] + groups[-1][0]["bottom"]) / 2
        if band is not None and abs(centre - first) >= band:
            groups.append([char])
        else:
            groups[-1].append(char)
    return [[round(min(c["x0"] for c in g), 2),
             round(min(c["top"] for c in g), 2),
             round(max(c["x1"] for c in g), 2),
             round(max(c["bottom"] for c in g), 2)]
            for g in groups]


def _cell_record(words, chars, bbox) -> dict:
    """One cell's geometry, face and text extent.

    The font is measured first because the line-grouping band is
    derived from its size. Computing them in one place keeps the two
    from being computed on visibly different regions -- it does NOT
    make them agree: `_font_of` prefers a WORD-derived size (falling
    back to characters only when no word lands in the cell), while the
    band it hands to `_cell_lines` bands CHARACTER positions. A merged
    cross-cell word could in principle lend a cell a neighbour's size.
    Measured across every lattice cell of the reference corpus the two
    never disagree, and the band's own headroom (2.4x and up, see
    `_cell_lines`) means a word-derived size would have to be wrong by
    at least that factor to mis-band a real line -- so this is accepted
    as harmless in practice, not proven impossible.

    `chars` is filtered to `bbox` once, here, and the result handed to
    both `_font_of` (for its own no-word fallback and its colour
    measurement) and `_cell_lines`, rather than each independently
    re-scanning the full page character list.

    `line_records` is the cell's text in the SAME shape as one entry of
    `pages/*.lines.json` -- ``{"bbox", "runs": [{"text", "words",
    "font"[, "colors"]}]}`` (`colors` optional, as in a
    prose line: each word's colour, present only when they differ) -- and
    exists because that file deliberately carries no
    line for a table (see `textlayer.extract_blocks_with_lines`: table
    words are removed before prose lines are built). The CSV keeps one
    space per gap, so a cell laid out by whitespace -- `tes3` page 2's
    "Jumlah Bobot Kredit (SKS)        :  144" -- loses its column; the
    word x-extents here are what `convert/docx_layout.py` restates that
    spacing from, through the same `expand_wide_gaps` /
    `run_lead_spaces` pair its paragraphs already use. Built from WORDS,
    unlike `lines` above, because it is word extents that are needed; a
    cell whose words pdfplumber merged with a neighbour's is exactly
    the case the converter's text-equality guard declines.
    """
    from .textlayer import _line_record, _lines

    chars_in = _chars_in(chars, bbox)
    words_in = _words_in(words, bbox)
    font = _font_of(words_in, chars_in, bbox)
    records = []
    for line in _lines(words_in):
        # Same builder as the prose file, minus `block`: a cell record
        # is already inside its table, so a block id would only name
        # what the sidecar's own path names.
        record = _line_record(line, "", chars_in)
        del record["block"]
        records.append(record)
    return {
        "bbox": [round(float(v), 2) for v in bbox],
        "font": font,
        "lines": _cell_lines(chars_in, bbox, (font or {}).get("size")),
        "line_records": records,
    }


# A lattice row is re-read as several unruled rows only when at least this
# many text bands agree, and only when at least this fraction of the row's
# occupied cells report exactly that many lines.
#
# Both bounds exist to tell two things apart that look alike from a line
# count alone: a row the source never ruled, and an ordinary ruled row
# whose cells happen to wrap. The discriminator is AGREEMENT. Wrapping is
# driven by text length, so a ruled row's cells wrap to different counts
# -- 1, 2, 1, 3 -- while an unruled row's narrow columns all carry exactly
# one line per logical row and therefore report the same count.
#
# `tes3` page 1 is the case: 11 vertical rules and 3 horizontal ones for
# 25 courses, so lattice reports 2 rows and the body arrives as one cell
# holding 25 lines. Eight of its ten cells report exactly 25; the other
# two are the "Mata Kuliah" columns, at 28 and 27, where a long course
# name wrapped.
#
# Three rather than two because two is where a genuine wrapped row lives:
# a ruled row of two-line addresses in every column would agree at 2, and
# nothing else in the record would separate it from a real split.
UNRULED_MIN_BANDS = 3
UNRULED_AGREEMENT = 0.5


def _cell_band_count(bbox, page_words, page_chars) -> int:
    """How many lines of text `bbox` holds, 0 for an empty region."""
    chars_in = _chars_in(page_chars, bbox)
    font = _font_of(_words_in(page_words, bbox), chars_in, bbox)
    return len(_cell_lines(chars_in, bbox, (font or {}).get("size")))


def _row_bands(cells, page_words, page_chars) -> list[tuple[float, float]] | None:
    """One lattice row's own vertical bands, or None if it is just a row.

    The band boundaries come from the cell that reports the modal line
    count -- the one carrying exactly one line per logical row. Each
    boundary sits HALF A LINE ABOVE the anchor line that opens the next
    band, not midway between the two, so a cell that wrapped keeps its
    continuation.

    Midway is the obvious choice and it is wrong by a hair's breadth.
    `tes3`'s "KEPERAWATAN KOMPLEMENTER DAN / ALTERNATIF ISLAMI" wraps to
    843.49, its anchor lines are at 831.58 and 855.39, and the midpoint
    between them falls at 846.735 against a wrap centre of 846.74 -- the
    continuation lands in the following course by five thousandths of a
    point. Hugging the next anchor instead leaves 5.4pt of clearance on
    the wrap and 6.5pt on the anchor itself.
    """
    present = [bbox for bbox in cells if bbox is not None]
    if not present:
        return None
    counts = [(_cell_band_count(bbox, page_words, page_chars), bbox)
              for bbox in present]
    occupied = [pair for pair in counts if pair[0]]
    if not occupied:
        return None
    modal, votes = Counter(n for n, _ in occupied).most_common(1)[0]
    if modal < UNRULED_MIN_BANDS:
        return None
    if votes < len(occupied) * UNRULED_AGREEMENT:
        return None

    anchor = next(bbox for n, bbox in occupied if n == modal)
    chars_in = _chars_in(page_chars, anchor)
    font = _font_of(_words_in(page_words, anchor), chars_in, anchor)
    lines = _cell_lines(chars_in, anchor, (font or {}).get("size"))
    top = min(bbox[1] for bbox in present)
    bottom = max(bbox[3] for bbox in present)
    edges = [top]
    for below in lines[1:]:
        edges.append(below[1] - (below[3] - below[1]) / 2.0)
    edges.append(bottom)
    return list(zip(edges, edges[1:]))


def _band_text(page_words, x0, x1, top, bottom) -> str:
    """The words whose centre falls in one band of one column, in
    reading order: top to bottom, then left to right within a line.

    Centres rather than containment: a lattice cell's boundary runs
    through the gutter, and a word that overhangs it by a hair still
    belongs to the column it is mostly in.

    A band usually holds one row of the grid's one visual line, but not
    always -- `column_ruled_table`'s wrapped course name puts a real
    second line in the same band, and a plain sort by vertical centre
    (top to bottom) is right for that case. It is WRONG when a row pairs
    a course CODE at one font size with a course NAME shrunk to a
    smaller one to fit the column: pdfplumber derives a word's
    `top`/`bottom` from font metrics, not glyph ink, so the smaller
    word's centre lands a hair off the larger one's even though both
    sit on the same baseline (measured on the reference transcript: the
    code's centre is 66.063pt, the name's 66.049pt, 0.014pt apart --
    nothing a reader could see, but enough to sort the name first). The
    two cases are told apart the same way `_cell_lines` tells a genuine
    new line from font-size jitter on one: words within half the
    smallest font size of a line's first member stay on that line and
    sort by `x0`; anything further down starts a new line.
    """
    inside = [word for word in page_words
              if x0 <= (float(word["x0"]) + float(word["x1"])) / 2 <= x1
              and top <= (float(word["top"]) + float(word["bottom"])) / 2
              <= bottom]
    if not inside:
        return ""

    def centre(word) -> float:
        return (float(word["top"]) + float(word["bottom"])) / 2.0

    inside.sort(key=centre)
    sizes = [float(word["size"]) for word in inside if word.get("size")]
    band = min(sizes) / 2.0 if sizes else None
    lines = [[inside[0]]]
    for word in inside[1:]:
        first = centre(lines[-1][0])
        if band is not None and abs(centre(word) - first) >= band:
            lines.append([word])
        else:
            lines[-1].append(word)
    ordered = [word for line in lines
               for word in sorted(line, key=lambda w: float(w["x0"]))]
    return " ".join(word["text"] for word in ordered)


def _split_unruled_rows(extracted, bbox_rows, page_words, page_chars):
    """`(extracted, bbox_rows)` with unruled rows opened out, or None.

    A source that draws its column separators but not its row separators
    gives lattice a table whose columns are exactly right and whose body
    is one row. The rows are still in the record -- as text baselines
    rather than as rules -- so they are read back off the text.

    Returns None when every row is a single band, which is the ordinary
    ruled table and by far the common case: nothing downstream sees a
    different value than it did before.
    """
    bands_by_row = [_row_bands(cells, page_words, page_chars)
                    for cells in bbox_rows]
    if not any(bands is not None and len(bands) > 1 for bands in bands_by_row):
        return None

    out_text: list[list[str]] = []
    out_bbox: list[list[list[float] | None]] = []
    for row_index, cells in enumerate(bbox_rows):
        bands = bands_by_row[row_index]
        if bands is None or len(bands) < 2:
            out_text.append(list(extracted[row_index]))
            out_bbox.append(list(cells))
            continue
        for top, bottom in bands:
            out_text.append([
                None if bbox is None
                else _band_text(page_words, bbox[0], bbox[2], top, bottom)
                for bbox in cells])
            out_bbox.append([
                None if bbox is None else [bbox[0], top, bbox[2], bottom]
                for bbox in cells])
    return out_text, out_bbox


# A form header drawn INSIDE the ruled box of the table below it: every one
# of its rows is ruled top and bottom and at the outer edges, and none of
# them is ruled between its own fields. Lattice hands such a band to us as
# one cell per row spanning the whole table width, which then renders as a
# single run-together line -- `tes6` page 1's biodata ("Nomor Pokok
# Perguruan Tinggi : 101007   Nomor PIN : 542012021000400" and three more
# like it) sat on top of a 49-course grid that way.
#
# Two rows minimum. One spanning row is an ordinary merged title or total
# and has no second row to agree with about where its columns are; two is
# the least that can carry the agreement this reads.
SPANNING_BAND_MIN_ROWS = 2

# How far a lone cell's edges may sit from the table's own before it stops
# counting as spanning the whole width. The corpus's spanning cells land on
# the table box exactly; 2pt only absorbs rule-width rounding.
SPANNING_EDGE_TOL = 2.0

# How closely the rows of a band must agree on a word's start x before that
# x is read as a column. The bands this fires on are machine-set forms whose
# columns agree to the hundredth of a point (`tes6`'s four rows all start a
# field at 155.91 and another at 263.62), so this only has to absorb
# extraction noise, never a design choice.
COLUMN_START_TOL = 1.0

# How much wider than the band's own inter-word space the blank before a
# column must be, so one row's ordinary space landing under another row's
# cannot pass for a column. The space width is the NARROWEST gap between
# two words of the same field -- nothing in a line of set text is tighter
# than a single space -- and never the median, which is not a space at all:
# `tes6`'s band is 38 gaps of which 18 are its 2.25pt space and the rest
# are field padding, so the median reads 5.50pt and would have rejected the
# real 5.64pt and 5.88pt boundaries this is meant to admit. 1.5 x 2.25pt =
# 3.4pt clears them both and still refuses a lone space.
COLUMN_GAP_FACTOR = 1.5
COLUMN_GAP_FLOOR = 3.0


def _spanning_row_flags(bbox_rows, x0: float, x1: float) -> list[bool]:
    """Which rows are one cell wide enough to span the whole table."""
    flags = []
    for cells in bbox_rows:
        present = [cell for cell in cells if cell is not None]
        flags.append(len(present) == 1
                     and abs(float(present[0][0]) - x0) <= SPANNING_EDGE_TOL
                     and abs(float(present[0][2]) - x1) <= SPANNING_EDGE_TOL)
    return flags


def _band_column_edges(band_cells, page_words, x0: float,
                       x1: float) -> list[float] | None:
    """Column boundaries a spanning band rules with its text, or None.

    The evidence is LEFT ALIGNMENT ACROSS EVERY ROW OF THE BAND: an x
    where each row starts a word, with blank space in front of it in each
    row, and no row's word straddling it. A band whose rows only agree on
    where they begin yields one column and is refused -- `tes3` page 2's
    four-row totals band ("Jumlah Bobot Kredit (SKS) : 144", "JUDUL :",
    ...) agrees on x 34.02 and nothing else, which is a run of
    full-width lines, not a grid.

    A column never opens between a colon and the value it introduces.
    The colon belongs to the value's cell -- it is drawn at the value
    column's left edge, which is exactly where a reader sees the column
    start -- so `tes6` reads as `label | ": value" | label | ": value"`
    and not as six columns two of which hold nothing but ":". This is
    `textlayer._is_key_value_gap`'s left-hand half, applied for the same
    reason it exists there.
    """
    rows_words = []
    for cell in band_cells:
        words = sorted(_words_in(page_words, cell), key=lambda w: w["x0"])
        if not words:
            return None
        rows_words.append(words)

    starts: list[float] = []
    for word in rows_words[0]:
        candidate = float(word["x0"])
        if any(abs(candidate - seen) <= COLUMN_START_TOL for seen in starts):
            continue
        if not all(any(abs(float(other["x0"]) - candidate) <= COLUMN_START_TOL
                       for other in words) for words in rows_words):
            continue
        starts.append(candidate)
    starts.sort()
    if not starts:
        return None
    if any(float(word["x0"]) < starts[0] - COLUMN_START_TOL
           for words in rows_words for word in words):
        return None

    # The band's space width, measured on the gaps that are NOT up for
    # election as columns -- the words inside a field. Measuring every gap
    # instead would hand the answer to the candidates themselves: a band
    # whose only gaps ARE its column gaps would set the bar at 1.5x its own
    # widest evidence and reject it.
    spaces = [float(right["x0"]) - float(left["x1"])
              for words in rows_words
              for left, right in zip(words, words[1:])
              if float(right["x0"]) > float(left["x1"])
              and not any(abs(float(right["x0"]) - start) <= COLUMN_START_TOL
                          for start in starts)]
    space = min(spaces) if spaces else 0.0
    min_gap = max(COLUMN_GAP_FLOOR, space * COLUMN_GAP_FACTOR)

    edges = [x0]
    for start in starts[1:]:
        preceding = []
        for words in rows_words:
            if any(float(word["x0"]) < start - COLUMN_START_TOL
                   and float(word["x1"]) > start + COLUMN_START_TOL
                   for word in words):
                return None
            before = [word for word in words
                      if float(word["x1"]) <= start + COLUMN_START_TOL]
            if not before:
                return None
            preceding.append(max(before, key=lambda w: float(w["x1"])))
        if any(str(word.get("text", "")).rstrip().endswith(":")
               for word in preceding):
            continue
        widest = max(float(word["x1"]) for word in preceding)
        if start - widest < min_gap:
            return None
        edges.append((widest + start) / 2.0)
    edges.append(x1)
    if len(edges) - 1 < MIN_COLS:
        return None
    if any(later - earlier <= 0 for earlier, later in zip(edges, edges[1:])):
        return None
    return edges


# An empty full-width row this short is a sliver between two hairlines,
# not a blank row of the table.
SLICED_EMPTY_MAX_PT = 6.0


def _merge_sliced_bands(extracted, bbox_rows, table_bbox, page_words,
                        page_chars):
    """`(extracted, bbox_rows)` with every run of SLICED rows merged into
    one row, or None when the table has none.

    A sliced row is a full-width single cell shorter than its own type:
    Word rules a hairline under every text line of gelombang3's
    example1's "JUDUL KARYA TULIS ILMIAH : <title>" band, and lattice
    read the band as seven rows 3 to 6pt tall, each holding one line of
    the label or one line of the title. Emitted as rows they can only
    grow to their type's height, seven times over, and every row under
    them moved 28pt. The run becomes ONE row of the band's full extent,
    with the columns the band's text rules (`_region_column_edges`,
    label left and title right) and each column's lines in one cell.
    """
    x0, _top, x1, _bottom = table_bbox
    flags = []
    for cells in bbox_rows:
        present = [cell for cell in cells if cell is not None]
        if len(present) != 1:
            flags.append(False)
            continue
        cell = present[0]
        spanning = (abs(float(cell[0]) - x0) <= SPANNING_EDGE_TOL
                    and abs(float(cell[2]) - x1) <= SPANNING_EDGE_TOL)
        words = _words_in(page_words, cell)
        size = max((float(w.get("size") or 0) for w in words), default=0.0)
        height = float(cell[3]) - float(cell[1])
        if not spanning:
            flags.append(False)
        elif not words:
            # An empty sliver between two slices is part of the band.
            flags.append(height < SLICED_EMPTY_MAX_PT)
        else:
            # Shorter than the lines it holds need: one line under its
            # type's size, or two lines in a row that fits one.
            count = max(1, _cell_band_count(cell, page_words, page_chars))
            flags.append(height < size * count)
    if not any(flags):
        return None
    out_text, out_bbox = [], []
    index = 0
    changed = False
    while index < len(bbox_rows):
        if not flags[index]:
            out_text.append(list(extracted[index]))
            out_bbox.append(list(bbox_rows[index]))
            index += 1
            continue
        stop = index
        while stop < len(bbox_rows) and flags[stop]:
            stop += 1
        if stop - index < 2:
            out_text.append(list(extracted[index]))
            out_bbox.append(list(bbox_rows[index]))
            index += 1
            continue
        run = [next(c for c in bbox_rows[i] if c is not None)
               for i in range(index, stop)]
        top, bottom = float(run[0][1]), float(run[-1][3])
        width = len(bbox_rows[index])
        edges = _region_column_edges([[cell] for cell in run], page_words,
                                     x0, x1)
        # The band's text columns are cells only where they stand on
        # the table's own grid: a Word table cannot open a cell edge
        # between two grid lines, and example1's label/title boundary
        # (x 150, inside the 73-238 name column) put the label 432pt
        # to the right. Off the grid, the band is one cell whose lines
        # keep their own x through their line records.
        grid = sorted({round(float(v), 2)
                       for i, cells in enumerate(bbox_rows)
                       if not (index <= i < stop)
                       for cell in cells if cell is not None
                       for v in (cell[0], cell[2])})
        if edges is not None:
            snapped = [x0]
            for edge in edges[1:-1]:
                near = [g for g in grid if abs(g - edge) <= SPANNING_EDGE_TOL]
                if not near:
                    snapped = None
                    break
                snapped.append(min(near, key=lambda g: abs(g - edge)))
            edges = snapped + [x1] if snapped else None
        if edges is None:
            edges = [x0, x1]
        columns = list(zip(edges, edges[1:]))
        texts = [_band_text(page_words, left, right, top, bottom)
                 for left, right in columns]
        cells = [[left, top, right, bottom] for left, right in columns]
        # The row keeps the table's column count: the band's cells come
        # first and the rest of the positions are covered.
        row_text = (texts + [""] * width)[:width]
        row_bbox = (cells + [None] * width)[:width]
        if len(columns) > width:
            # More text columns than the table has: one cell, its text
            # in reading order, is still one row of the right height.
            row_text = [_band_text(page_words, x0, x1, top, bottom)] + [""] * (width - 1)
            row_bbox = [[x0, top, x1, bottom]] + [None] * (width - 1)
        out_text.append(row_text)
        out_bbox.append(row_bbox)
        changed = True
        index = stop
    return (out_text, out_bbox) if changed else None


def _split_spanning_band(extracted, bbox_rows, table_bbox, page_words):
    """`[(rows, bbox_rows, bbox), ...]`, or None when nothing splits off.

    A leading or trailing spanning band that rules columns of its own with
    its text becomes a table in its own right, so the grid below keeps the
    column widths it actually has and the band gets the ones it actually
    has. Only the OUTERMOST maximal run is considered, and never a shorter
    slice of it: a band is trusted because every one of its rows agrees,
    and picking the subset that happens to agree would be reading the
    answer out of the noise.
    """
    x0, top, x1, bottom = table_bbox
    flags = _spanning_row_flags(bbox_rows, x0, x1)
    total = len(bbox_rows)
    lead = 0
    while lead < total and flags[lead]:
        lead += 1
    trail = 0
    while trail < total - lead and flags[total - 1 - trail]:
        trail += 1

    def _edges(start: int, stop: int) -> list[float] | None:
        if stop - start < SPANNING_BAND_MIN_ROWS:
            return None
        band = [next(cell for cell in bbox_rows[index] if cell is not None)
                for index in range(start, stop)]
        return _band_column_edges(band, page_words, x0, x1)

    lead_edges = _edges(0, lead)
    trail_edges = _edges(total - trail, total)
    if lead_edges is None:
        lead = 0
    if trail_edges is None:
        trail = 0
    if lead_edges is None and trail_edges is None:
        return None

    body = list(range(lead, total - trail))
    if len(body) < MIN_ROWS:
        return None
    body_cols = max((len(bbox_rows[index]) for index in body), default=0)
    if body_cols < MIN_COLS:
        return None

    def _bbox_of(indexes) -> list[float]:
        cells = [cell for index in indexes
                 for cell in bbox_rows[index] if cell is not None]
        return [x0, min(float(c[1]) for c in cells), x1,
                max(float(c[3]) for c in cells)]

    def _band_part(start: int, stop: int, edges: list[float]):
        columns = list(zip(edges, edges[1:]))
        rows_text, rows_bbox = [], []
        for index in range(start, stop):
            cell = next(c for c in bbox_rows[index] if c is not None)
            cell_top, cell_bottom = float(cell[1]), float(cell[3])
            rows_text.append([
                _band_text(page_words, left, right, cell_top, cell_bottom)
                for left, right in columns])
            rows_bbox.append([[left, cell_top, right, cell_bottom]
                              for left, right in columns])
        return rows_text, rows_bbox, _bbox_of(range(start, stop))

    parts = []
    if lead_edges is not None:
        parts.append(_band_part(0, lead, lead_edges))
    parts.append(([list(extracted[index]) for index in body],
                  [list(bbox_rows[index]) for index in body],
                  _bbox_of(body)))
    if trail_edges is not None:
        parts.append(_band_part(total - trail, total, trail_edges))
    return parts


# Side-by-side panels drawn INSIDE one lattice box.
#
# `detect_adjacent` above handles the case where pdfplumber returns the two
# halves as two tables. A source that shares one border between the halves
# -- the left panel's right edge IS the right panel's left edge, no gutter
# at all -- gets no such chance: lattice sees one connected grid and
# returns a single table whose header is its own column names printed
# twice, which `_duplicate_header_values` already flags as suspect.
#
# That merged grid is geometrically faithful and structurally wrong. Its
# rows are the UNION of both panels' row bands, so wherever one panel
# prints a two-line row beside the other panel's two one-line rows, the
# taller cell occupies two bands and the band it does not start in comes
# back with `None` for that whole half. `example_input/tes.pdf` (a KHS
# transcript, courses 1-31 on the left, 32-57 on the right) has four of
# them: one 34-band grid for a 31-row list beside a 28-row list. Every
# consumer then reads a row that does not exist in either printed list,
# and a renderer that gives each row its natural height -- html, Word --
# lays the two-line cell out over two line-heights and STILL spends a
# whole row on its blank partner, so the table grows a line per span and
# runs past the block printed under it.
#
# The two panels are not one table's rows: they are two independently
# numbered lists that happen to share a y range and a border. Split them
# and each keeps its own row cadence, no band is invented, and the
# `adjacent` link (the same field `detect_adjacent` sets, honoured by
# every converter already) records that they were printed side by side.
#
# Four signals are required, and the geometry is what makes it safe:
#   - LATTICE ONLY, and only with per-cell geometry: the boundary has to
#     be PROVEN, not guessed. A stream table's cell boxes are text
#     extents, which prove nothing about where a column is drawn.
#   - the header repeats with a period that divides the column count, and
#     every panel's header is the same text (case- and
#     whitespace-insensitively, like `_normalized_header`) -- the same
#     signal `is_adjacent` relies on to tell "one layout printed twice"
#     from "two different tables that happen to line up".
#   - NO CELL CROSSES a panel boundary, in any row. One cell spanning the
#     boundary means the halves are ruled into each other and are one
#     table after all; a summary row running the full width is exactly
#     that, and it keeps the grid whole.
#   - at least one band is entirely blank inside some panel. That is the
#     defect's own signature -- the panels disagree about where their rows
#     start. When every band carries content in every panel the two halves
#     really do share one cadence, splitting buys nothing, and the
#     structure is left alone.
PANEL_EDGE_TOL = 1.0
PANEL_HEADER_MIN_NAMES = 2


def _panel_period(header) -> int | None:
    """The smallest column count a repeated-panel header repeats with, or
    None when `header` is not one layout's column names printed N times.

    A panel must be a usable table in its own right (>= MIN_COLS columns)
    and must carry at least PANEL_HEADER_MIN_NAMES named columns -- a
    period found among blank or single-name headers is arithmetic, not
    evidence.
    """
    names = [str(cell or "").replace("\n", " ").strip().lower()
             for cell in header]
    count = len(names)
    for period in range(MIN_COLS, count // 2 + 1):
        if count % period:
            continue
        if len({name for name in names[:period] if name}) \
                < PANEL_HEADER_MIN_NAMES:
            continue
        if all(names[i] == names[i % period] for i in range(count)):
            return period
    return None


def _panel_boundaries(bbox_rows, period: int, count: int) -> list[float] | None:
    """The x of each panel boundary, or None when the panels are ruled
    into each other.

    Each boundary must be one x that every row agrees on, and no cell
    anywhere in the grid may straddle it.
    """
    edges: list[float] = []
    for column in range(period, count, period):
        xs = [float(row[column][0]) for row in bbox_rows
              if column < len(row) and row[column] is not None]
        if not xs or max(xs) - min(xs) > PANEL_EDGE_TOL:
            return None
        edges.append(min(xs))
    for row in bbox_rows:
        for cell in row:
            if cell is None:
                continue
            if any(float(cell[0]) < edge - PANEL_EDGE_TOL
                   and float(cell[2]) > edge + PANEL_EDGE_TOL
                   for edge in edges):
                return None
    return edges


def _split_repeated_panels(extracted, bbox_rows):
    """`[(rows, bbox_rows, bbox), ...]` when one lattice box holds two or
    more side-by-side panels, else None. See the module comment above for
    every signal and why each one is needed.

    Rows that belong only to another panel are left in place here, holding
    blanks; `extract_tables`'s own entirely-blank-row filter drops them,
    which is what gives each panel back its own row cadence.
    """
    if not extracted or not bbox_rows or len(extracted) != len(bbox_rows):
        return None
    count = len(extracted[0])
    if count < MIN_COLS * 2 or any(len(row) != count for row in extracted) \
            or any(len(row) != count for row in bbox_rows):
        return None
    period = _panel_period(extracted[0])
    if period is None:
        return None
    if _panel_boundaries(bbox_rows, period, count) is None:
        return None

    panels = []
    disagree = False
    for start in range(0, count, period):
        stop = start + period
        rows_text = [list(row[start:stop]) for row in extracted]
        rows_bbox = [list(row[start:stop]) for row in bbox_rows]
        cleaned = _clean(rows_text)
        if not _usable([row for row in cleaned if any(row)], "lattice")[0]:
            return None
        if any(not any(row) for row in cleaned):
            disagree = True
        cells = [cell for row in rows_bbox for cell in row if cell is not None]
        if not cells:
            return None
        panels.append((rows_text, rows_bbox,
                       [min(float(c[0]) for c in cells),
                        min(float(c[1]) for c in cells),
                        max(float(c[2]) for c in cells),
                        max(float(c[3]) for c in cells)]))
    if not disagree:
        return None
    return panels


# A horizontal rule's two ends agree with another's to this many points
# for the two to bound the same region.
REGION_EDGE_TOL = 3.0
# A region is at least this many rules tall (two bands) and wide.
REGION_MIN_RULES = 3
REGION_MIN_WIDTH = 100.0
# A column start is one that at least this share of the region's rows
# with text start a word at -- a continuation row ("DAN K3") has a word
# in the name column only, and must not veto the columns beside it, and
# a legend's third column (example1's "Sangat Baik" beside "A"/"A-") is
# set once per band, not once per row.
REGION_COLUMN_AGREEMENT = 0.4
REGION_COLUMN_MIN_ROWS = 2
# The share of a region's rows that may overhang a column start the
# rest agree on: a centred two-word header, a name run one word long.
REGION_OVERHANG_SHARE = 0.2


def _ruled_row_regions(page, page_no: int) -> list[tuple[list[float], list[float]]]:
    """`[(bbox, rule_ys), ...]`: the regions of the page whose rows are
    ruled and whose columns are not.

    Three of the corpus's transcripts draw a horizontal rule under every
    row (or under the header and the foot) and no vertical rule between
    the columns: gelombang3's example1 (a grading legend), example2 (two
    panels of courses sharing one stack of full-width rules, split by a
    single vertical rule) and gelombang2's example7 (two panels, each
    with its own three rules). Lattice needs both directions and finds
    nothing, or a one-column box `_usable` refuses; stream lays one grid
    across every panel and cuts through words. The rules themselves say
    where each panel is: a stack of horizontal rules of one x-extent is
    a region, and a vertical rule running its whole height splits it.
    """
    from .graphics import extract_graphics

    graphics, _warnings = extract_graphics(page, page_no)
    horizontal = [r for r in graphics["rules"] if r["dir"] == "h"]
    vertical = [r for r in graphics["rules"] if r["dir"] == "v"]
    groups: list[dict] = []
    for rule in sorted(horizontal, key=lambda r: r["bbox"][1]):
        x0, y, x1 = rule["bbox"][0], rule["bbox"][1], rule["bbox"][2]
        for group in groups:
            if (abs(group["x0"] - x0) <= REGION_EDGE_TOL
                    and abs(group["x1"] - x1) <= REGION_EDGE_TOL):
                group["ys"].append(y)
                break
        else:
            groups.append({"x0": x0, "x1": x1, "ys": [y]})
    regions = []
    for group in groups:
        ys = sorted({round(y, 2) for y in group["ys"]})
        ys = [y for i, y in enumerate(ys) if not i or y - ys[i - 1] > 1.0]
        if len(ys) < REGION_MIN_RULES or group["x1"] - group["x0"] < REGION_MIN_WIDTH:
            continue
        x0, x1, top, bottom = group["x0"], group["x1"], ys[0], ys[-1]
        splits = sorted({round(r["bbox"][0], 2) for r in vertical
                         if x0 + REGION_EDGE_TOL < r["bbox"][0] < x1 - REGION_EDGE_TOL
                         and r["bbox"][1] <= top + REGION_EDGE_TOL
                         and r["bbox"][3] >= bottom - REGION_EDGE_TOL})
        xs = [x0] + splits + [x1]
        for left, right in zip(xs, xs[1:]):
            if right - left >= REGION_MIN_WIDTH:
                regions.append(([left, top, right, bottom], ys))
    return regions


# Word starts within this many points are one column start: a centred
# value's x0 moves with its own width ("B" against "B+", "7" against
# "10.5"), and `COLUMN_START_TOL` is too tight for that.
REGION_START_TOL = 2.5
# A text face's space, as a share of its size (Helvetica 0.278 em).
REGION_SPACE_EM = 0.35


def _region_column_edges(rows_bbox, page_words, x0: float, x1: float
                         ) -> list[float] | None:
    """Column boundaries for a region's rows, or None.

    `_band_column_edges` with a majority instead of unanimity, and with
    every word sorted to a side by its CENTRE rather than its ends: a
    start is an x where at least `REGION_COLUMN_AGREEMENT` of the rows
    that hold text start a word (clustered to `REGION_START_TOL`, since
    a centred column's values do not share an exact x0); the words whose
    centre lies left of it are the columns before, those right of it
    the columns from it on -- so a header centred over the column and a
    value wider than its neighbours are the column's own, not
    straddlers. The boundary is the midpoint of the real gap between the
    two sides, which must be a gap in every row (`COLUMN_GAP_FLOOR`,
    `COLUMN_GAP_FACTOR`). The colon rule is `_band_column_edges`'s: no
    column opens between a label's colon and its value.
    """
    rows_words = []
    for cells in rows_bbox:
        cell = next((c for c in cells if c is not None), None)
        words = sorted(_words_in(page_words, cell), key=lambda w: w["x0"]) if cell else []
        if words:
            rows_words.append(words)
    if len(rows_words) < REGION_COLUMN_MIN_ROWS:
        return None
    needed = max(REGION_COLUMN_MIN_ROWS, len(rows_words) * REGION_COLUMN_AGREEMENT)
    clusters: list[list[float]] = []
    for value in sorted(float(w["x0"]) for words in rows_words for w in words):
        if clusters and value - clusters[-1][-1] <= REGION_START_TOL:
            clusters[-1].append(value)
        else:
            clusters.append([value])
    starts = []
    for cluster in clusters:
        centre = sum(cluster) / len(cluster)
        votes = sum(1 for words in rows_words
                    if any(abs(float(w["x0"]) - centre) <= REGION_START_TOL
                           for w in words))
        if votes >= needed:
            starts.append(centre)
    if len(starts) < MIN_COLS:
        return None
    spaces = [float(right["x0"]) - float(left["x1"])
              for words in rows_words
              for left, right in zip(words, words[1:])
              if float(right["x0"]) > float(left["x1"])
              and not any(abs(float(right["x0"]) - start) <= REGION_START_TOL
                          for start in starts)]
    # The space unit is the narrowest gap inside a field -- or, in a
    # table whose cells are all one word and so has no such gap, the
    # face's own space (`REGION_SPACE_EM` of the median size): the gaps
    # that remain there are between columns, and measuring a space from
    # them would ask every column for a column's worth of clearance.
    sizes = sorted(float(w.get("size") or 0) for words in rows_words for w in words)
    size = sizes[len(sizes) // 2] if sizes else 0.0
    space = min(spaces) if spaces else float("inf")
    if size > 0:
        space = min(space, size * REGION_SPACE_EM)
    if space == float("inf"):
        space = 0.0
    min_gap = max(COLUMN_GAP_FLOOR, space * COLUMN_GAP_FACTOR)
    edges = [x0]
    for start in starts[1:]:
        # Per row, where the words left of the start end and the words
        # from it on begin. A word whose centre is within
        # `REGION_START_TOL` of the start is the column's own (a centred
        # header a hair left of its values). A row whose two sides
        # leave no gap is a conflict -- a header word centred over two
        # columns ("Angka Mutu" over "4.0", example1), a name run under
        # the next column ("KAMAR", example2) -- and a minority of them
        # (`REGION_OVERHANG_SHARE`) is left out of the measurement
        # rather than vetoing a start the other rows agree on.
        sides = []
        for words in rows_words:
            left = [w for w in words
                    if (float(w["x0"]) + float(w["x1"])) / 2 < start - REGION_START_TOL]
            right = [w for w in words if w not in left]
            end = max((float(w["x1"]) for w in left), default=None)
            begin = min((float(w["x0"]) for w in right), default=None)
            last = max(left, key=lambda w: float(w["x1"])) if left else None
            sides.append((end, begin, last))
        # Measured against where the column's words TYPICALLY begin,
        # not the start cluster's centre: a centred column's median x0
        # is the column's own left extent, and a name that runs to
        # within a space of it ("KAMAR", example2) is an overhang even
        # when it stops short of the cluster centre.
        begins = sorted(s[1] for s in sides if s[1] is not None)
        ends = sorted(s[0] for s in sides if s[0] is not None)
        reference = begins[len(begins) // 2] if begins else start
        typical_end = ends[len(ends) // 2] if ends else reference - min_gap
        # The gutter is what lies between where the left column's words
        # typically end and where this column's typically begin; a word
        # ending in its far half has crossed it.
        midpoint = (typical_end + reference) / 2.0
        conflicts = [s for s in sides
                     if (s[0] is not None and s[0] > midpoint)
                     or (s[0] is not None and s[1] is not None
                         and s[1] - s[0] < min_gap)]
        if len(conflicts) > REGION_OVERHANG_SHARE * len(sides):
            continue
        clear = [s for s in sides if s not in conflicts]
        left_end = max((s[0] for s in clear if s[0] is not None), default=None)
        right_start = min((s[1] for s in clear if s[1] is not None), default=None)
        if left_end is None or right_start is None:
            continue
        if any(str(s[2].get("text", "")).rstrip().endswith(":")
               for s in clear if s[2] is not None):
            continue
        if right_start - left_end < min_gap:
            continue
        edge = (left_end + right_start) / 2.0
        if edge - edges[-1] < min_gap:
            continue
        edges.append(edge)
    edges.append(x1)
    if len(edges) - 1 < MIN_COLS:
        return None
    return edges


def _overlaps(a, b, tol: float = 1.0) -> bool:
    return (a[0] < b[2] - tol and b[0] < a[2] - tol
            and a[1] < b[3] - tol and b[1] < a[3] - tol)


def _ruled_row_candidates(page, page_no: int, page_words, page_chars) -> list:
    """The page's ruled-rows regions as `extract_tables` candidates:
    `(bbox, rows, cell_bbox, unruled_rows, panel_of_previous)`.

    Each region's rule bands are its rows; a band holding several text
    lines -- gelombang2's example7 prints every course inside one band
    under the header's rule -- is opened out to one row per line by
    `_split_unruled_rows`, the instrument a column-ruled table's body
    already uses. Columns come from `_region_column_edges`, and every
    cell's text is read back off the page's own words.
    """
    candidates = []
    for bbox, ys in _ruled_row_regions(page, page_no):
        x0, _top, x1, _bottom = bbox
        bands = [(a, b) for a, b in zip(ys, ys[1:])]
        rows_bbox = [[[x0, top, x1, bottom]] for top, bottom in bands]
        rows_text = [[_band_text(page_words, x0, x1, top, bottom)]
                     for top, bottom in bands]
        unruled = False
        split = _split_unruled_rows(rows_text, rows_bbox, page_words, page_chars)
        if split is not None:
            rows_text, rows_bbox = split
            unruled = True
        edges = _region_column_edges(rows_bbox, page_words, x0, x1)
        if edges is None:
            continue
        columns = list(zip(edges, edges[1:]))
        cells, texts = [], []
        for (cell,) in rows_bbox:
            top, bottom = float(cell[1]), float(cell[3])
            row_text = [_band_text(page_words, left, right, top, bottom)
                        for left, right in columns]
            if not any(row_text):
                continue
            texts.append(row_text)
            cells.append([[left, top, right, bottom] for left, right in columns])
        if not _usable(texts, "lattice")[0]:
            continue
        if _is_key_value_region(texts):
            # A form's label/value rows ruled one under the other (tes12
            # page 2: "Indeks Prestasi : 3.43" over "Predikat :") are a
            # key/value block, which the converters already set at the
            # source's own colon column; as a two-column table they lost
            # that and moved by 4pt.
            continue
        candidates.append(([x0, cells[0][0][1], x1, cells[-1][0][3]],
                           texts, cells, unruled, False))
    return candidates


def _is_key_value_region(texts) -> bool:
    """Whether a region's rows are `label | : value` pairs: two columns,
    and the second cell of most rows opens with a colon."""
    if not texts or len(texts[0]) != 2:
        return False
    colons = sum(1 for row in texts if str(row[1]).lstrip().startswith(":"))
    return colons * 2 > len(texts)


def _is_backdrop(obj, page_width: float, page_height: float) -> bool:
    """A fill-only rect spanning the page -- see BACKDROP_MIN_WIDTH."""
    return (obj.get("object_type") == "rect" and bool(obj.get("fill"))
            and not obj.get("stroke")
            and obj["x1"] - obj["x0"] >= BACKDROP_MIN_WIDTH * page_width
            and obj["bottom"] - obj["top"] >= BACKDROP_MIN_HEIGHT * page_height)


def _without_backdrops(page):
    """`page` with its backdrop rects filtered out, for lattice detection;
    `page` itself when it has none (or is a test double without rects)."""
    rects = getattr(page, "rects", None) or []
    width, height = getattr(page, "width", 0), getattr(page, "height", 0)
    if not any(_is_backdrop(r, width, height) for r in rects):
        return page
    return page.filter(lambda obj: not _is_backdrop(obj, width, height))


def extract_tables(page, page_no: int) -> tuple[list[dict], list[str]]:
    found: list[dict] = []
    warnings: list[str] = []
    # Same font-relative word gap textlayer segments prose with (see
    # textlayer.WORD_GAP_EM). A cell's words and a paragraph's words come
    # off the same page and must break in the same places, or a table's
    # reconstructed text and the prose around it disagree about where the
    # spaces are.
    page_words = page.extract_words(extra_attrs=["fontname", "size"],
                                    x_tolerance_ratio=WORD_GAP_EM)
    # Colour comes from the characters, not from extra_attrs -- see
    # fonts.color_in. `getattr` tolerates the test doubles that stand in
    # for a real pdfplumber Page (same tolerance as `table.rows` below);
    # without chars, colour simply reports None.
    page_chars = getattr(page, "chars", None) or []
    # A SEPARATE, plain word list -- no extra_attrs -- for `_token_reality`
    # only. `page_words` above cannot be reused for that: pdfplumber starts
    # a new word wherever an extra attribute changes mid-word, so an
    # attributed list disagrees with how `extract_table` reads a cell's
    # text. See `_token_reality`'s docstring for the reproduction. Computed
    # once per page rather than once per stream table, since every stream
    # table on a page would otherwise re-extract it identically.
    #
    # Deliberately NOT given `page_words`' x_tolerance_ratio either. This
    # list exists to agree with `extract_table`, and `extract_table` reads
    # a cell with pdfplumber's own default gap. Tightening one side alone
    # would make a page word list that splits where the cell text does not,
    # which is the very mismatch this separate list was added to avoid --
    # only now inverted, and scoring a correct table as unreal.
    page_words_plain = page.extract_words()
    for strategy, settings, confidence in (("lattice", _LATTICE, 0.9),
                                           ("rows", None, 0.8),
                                           ("stream", _STREAM, 0.6)):
        if strategy == "rows":
            # Rows ruled, columns not -- see `_ruled_row_candidates`.
            # Tried where lattice found nothing, and before stream,
            # which lays one grid over every panel on the page.
            raw = []
            candidates = _ruled_row_candidates(page, page_no, page_words,
                                               page_chars)
        else:
            try:
                # Lattice reads edges, so a page-size backdrop is left out
                # of it (see BACKDROP_MIN_WIDTH); stream reads text only.
                source = _without_backdrops(page) if strategy == "lattice" else page
                raw = source.find_tables(table_settings=settings)
            except Exception as exc:
                detail = str(exc)
                if len(detail) > 200:
                    detail = detail[:200] + "..."
                warnings.append(
                    f"page {page_no}: {strategy} table detection raised "
                    f"{type(exc).__name__}: {detail}")
                continue
            candidates = []
        for table in raw:
            extracted = table.extract()
            unruled_rows = False
            table_rows = getattr(table, "rows", None)
            bbox_rows = None
            if table_rows is not None:
                bbox_rows = [[list(cell) if cell is not None else None
                              for cell in row.cells] for row in table_rows]
            if strategy == "lattice" and bbox_rows is not None:
                # A source can rule its columns and not its rows. Lattice
                # then returns one row per RULE, which is not one row per
                # course, and every consumer downstream reads a table
                # whose body is a single cell holding the whole page.
                split = _split_unruled_rows(extracted, bbox_rows,
                                            page_words, page_chars)
                if split is not None:
                    extracted, bbox_rows = split
                    unruled_rows = True
            # A source can also draw a form header INSIDE the table's box,
            # ruled across but never down: lattice gives each of its rows
            # one full-width cell, which renders as a run-together line.
            # Such a band becomes a table of its own so the grid below
            # keeps its column widths -- see _split_spanning_band.
            parts = None
            if strategy == "lattice" and bbox_rows is not None:
                # A band of hairline-sliced rows is one row -- see
                # `_merge_sliced_bands` -- before the spanning-band
                # split reads it.
                merged = _merge_sliced_bands(extracted, bbox_rows,
                                             table.bbox, page_words,
                                             page_chars)
                if merged is not None:
                    extracted, bbox_rows = merged
                parts = _split_spanning_band(extracted, bbox_rows,
                                             table.bbox, page_words)
            if parts is None:
                parts = [(extracted, bbox_rows, list(table.bbox))]
            # And a source can share ONE border between two side-by-side
            # panels, so lattice returns them welded into a single grid
            # whose rows are the union of both panels' row bands -- see
            # _split_repeated_panels for why that has to come apart.
            expanded = []
            for part in parts:
                panels = None
                if strategy == "lattice" and part[1] is not None:
                    panels = _split_repeated_panels(part[0], part[1])
                if panels is None:
                    expanded.append((*part, False, False))
                else:
                    expanded.extend((*panel, index > 0, True)
                                    for index, panel in enumerate(panels))
            for (part_extracted, part_bbox_rows, part_bbox,
                 panel_of_previous, split_panel) in expanded:
                cleaned = _clean(part_extracted)
                # A lattice row has explicit cell geometry: an entirely
                # blank one is still a real, ruled row and must survive for
                # position-faithful/editable output.  Stream extraction has
                # no such evidence and routinely invents phantom blank rows
                # from generous line pitch, so keep filtering those.
                keep_mask = ([True] * len(cleaned) if strategy == "lattice"
                             and part_bbox_rows is not None
                             and not split_panel
                             else [any(row) for row in cleaned])
                rows = [row for row, keep in zip(cleaned, keep_mask) if keep]
                cell_bbox = None
                if part_bbox_rows is not None:
                    # table.rows[i].cells[j] is a (x0, top, x1, bottom)
                    # 4-tuple or None, in the same row/column order as
                    # table.extract() -- this is the alignment hazard: the
                    # the row policy above may shift row indices in `rows`, so
                    # the identical keep_mask (by index, derived from the SAME
                    # `cleaned` rows) must be applied here too, or text and
                    # bbox silently misalign (text for row N ends up paired
                    # with the bbox of a different physical row).
                    # `getattr(..., None)` above also tolerates test doubles
                    # (e.g. _FakeTable in test_ingest_tables.py) that stand in
                    # for pdfplumber's real Table but don't model `.rows` --
                    # those simply get no cell_bbox.
                    # `cell_bbox` rides on this in-memory entry until ingest
                    # writes it to a tables/<id>.bbox.json sidecar, never into
                    # the manifest -- see DocPack.write_table_cell_bbox.
                    cell_bbox = [br for br, keep
                                 in zip(part_bbox_rows, keep_mask) if keep]
                ok, reason = _usable(rows, strategy)
                if ok:
                    candidates.append((part_bbox, rows, cell_bbox,
                                       unruled_rows, panel_of_previous))
                elif reason is not None and reason.startswith("fill ratio"):
                    # Only the fill-ratio rejection is worth a warning: that
                    # candidate had a plausible table shape (>= MIN_ROWS rows,
                    # >= MIN_COLS cols) and only failed on sparseness, which is
                    # genuinely worth telling the agent to go check.
                    # Too-few-rows and too-few-columns rejections never had a
                    # plausible table shape to begin with -- on ordinary prose,
                    # pdfplumber's stream heuristic false-triggers on this
                    # constantly (e.g. aligned text lines mistaken for a
                    # 1-column "table"), and warning about every one of those
                    # is noise, not signal.
                    warnings.append(
                        f"page {page_no}: {strategy} candidate table rejected "
                        f"({reason})")
        if strategy == "lattice" and candidates:
            # A page can rule one table fully and another's rows only:
            # gelombang3's example1 sets its grading legend under two
            # lattice tables. The regions clear of every lattice box are
            # added here, in page order, since the loop stops at lattice.
            taken = [candidate[0] for candidate in candidates]
            extra = [candidate for candidate
                     in _ruled_row_candidates(page, page_no, page_words,
                                              page_chars)
                     if not any(_overlaps(candidate[0], box) for box in taken)]
            if extra:
                candidates = sorted(candidates + extra,
                                    key=lambda c: (c[0][1], c[0][0]))
        if candidates:
            for index, (table_bbox, rows, cell_bbox, unruled_rows,
                        panel_of_previous) in enumerate(candidates, start=1):
                table_id = f"p{page_no:04d}_t{index:02d}"
                header = rows[0]
                entry = {
                    "id": table_id,
                    "page": page_no,
                    "rows": rows,
                    "header": header,
                    # A ruled-rows table has cell geometry every consumer
                    # can read like a lattice's: its rows are the
                    # source's rules and its columns the text's own edges.
                    "strategy": "lattice" if strategy == "rows" else strategy,
                    "confidence": confidence,
                    "bbox": [round(v, 2) for v in table_bbox],
                }
                if unruled_rows:
                    entry["unruled_rows"] = True
                if panel_of_previous:
                    # The panel to the left is the candidate immediately
                    # before this one -- _split_repeated_panels emits a
                    # group left-to-right and nothing is interleaved
                    # between them. This is the SAME `adjacent`
                    # back-pointer detect_adjacent sets, and it is set
                    # here because detect_adjacent can never find this
                    # pair: these panels share a border, so there is no
                    # gutter for `is_adjacent` to measure.
                    left_id = f"p{page_no:04d}_t{index - 1:02d}"
                    entry["adjacent"] = left_id
                    warnings.append(
                        f"page {page_no}: table {table_id} was printed as a "
                        f"side-by-side panel of table {left_id} inside one "
                        f"ruled box and has been split out into its own "
                        f"table (`adjacent`); each panel keeps its own rows, "
                        f"and converting to docx merges them back into one "
                        f"wider table pairing rows by index")
                if cell_bbox is not None:
                    # Per-cell fonts, measured and stored for a FUTURE
                    # converter. They are ADDITIONAL data, not a
                    # replacement: `entry["font"]` and
                    # `entry["header_font"]` are still computed below and
                    # still shipped on the manifest, and the docx and
                    # docx-exact converters still read only those two, so
                    # nothing about today's Word output changes because of
                    # the FONT this measures and stores here.
                    #
                    # What the extra resolution is for: two per-table
                    # scalars cannot express a bold summary row sitting
                    # inside the body -- "Jumlah SKS", an IPK total --
                    # because the body measurement is one dominant value
                    # for the whole band, so such a row renders regular.
                    # Fixing that is rendering work and belongs to
                    # sub-project 2; this branch only measures and stores
                    # the font. _font_of is reused unchanged; only the
                    # region it measures gets smaller.
                    #
                    # Each record also now carries `lines`, the cell's own
                    # text extent -- riding along with the font it was
                    # measured beside, but NOT covered by the three claims
                    # above: `docx-layout` reads `lines` today (the
                    # per-cell alignment spec), and today's Word output
                    # does change because of it.
                    entry["cell_records"] = [
                        [None if cell is None
                         else _cell_record(page_words, page_chars, cell)
                         for cell in row]
                        for row in cell_bbox]
                # The header row's own band. With per-cell geometry the
                # first row's cells give it exactly; when pdfplumber gives
                # no row geometry, fall back to the top 1/nrows of the table
                # box. This is the best available estimate and is only used
                # for a table whose structure is already distrusted.
                # Computed BEFORE the body font because the body band is
                # defined by subtracting it.
                header_bbox = None
                if cell_bbox and cell_bbox[0]:
                    present = [c for c in cell_bbox[0] if c is not None]
                    if present:
                        header_bbox = [min(c[0] for c in present),
                                       min(c[1] for c in present),
                                       max(c[2] for c in present),
                                       max(c[3] for c in present)]
                if header_bbox is None and rows:
                    x0, top, x1, bottom = table_bbox
                    header_bbox = [x0, top, x1,
                                   top + (bottom - top) / max(1, len(rows))]
                # The BODY font is measured on the table box MINUS the
                # header band, never on the table box whole. The header row
                # sits inside that box, fonts.dominant breaks ties by
                # first appearance and extract_words returns words
                # top-down, so measuring the whole box hands the body
                # measurement to the header whenever the header's word
                # count merely ties the body's -- e.g. a grade card or
                # diploma, a wordy bold header over short values, which
                # then converted to an entirely bold Word table. Only a
                # large transcript escaped, and only by majority.
                # Two consequences accepted deliberately: a two-row table
                # measures its body on its single data row, and a table
                # whose body carries no words yields font: None. None is
                # the honest answer ("not measurable") and both
                # converters already handle it -- better than falling
                # back to the contaminated whole-box measurement.
                x0, top, x1, bottom = table_bbox
                body_bbox = ([x0, header_bbox[3], x1, bottom]
                             if header_bbox else [x0, top, x1, bottom])
                entry["font"] = _font_of(
                    _words_in(page_words, body_bbox), page_chars, body_bbox)
                entry["header_font"] = _font_of(
                    _words_in(page_words, header_bbox), page_chars,
                    header_bbox) if header_bbox else None
                # Stream only: a lattice table's text has been removed from
                # the page by the time anything reads it, so this ratio would
                # read near zero for a perfectly good ruled table.
                if strategy == "stream":
                    reality = _token_reality(rows, page_words_plain)
                    if reality is not None and reality < TOKEN_REALITY_MIN:
                        entry["suspect"] = "low_token_reality"
                        warnings.append(
                            f"page {page_no}: table {table_id} has low token "
                            f"reality ({reality:.2f}) -- {1 - reality:.0%} of "
                            "its cell tokens are not words on the page, which "
                            "usually means the grid cut through words rather "
                            "than finding real columns; read the page "
                            "directly rather than trusting its rows")
                dupes = _duplicate_header_values(header)
                if dupes:
                    # low_token_reality (set above, if it fired) outranks
                    # duplicate_header: cells that are not words at all are a
                    # more fundamental problem than a repeated column name,
                    # and it is the flag the docx-exact converter keys off.
                    # The warning still fires regardless -- both problems
                    # are worth telling the reader about even when only one
                    # reason is recorded on the entry.
                    if "suspect" not in entry:
                        entry["suspect"] = "duplicate_header"
                    warnings.append(
                        f"page {page_no}: table {table_id} header contains "
                        f"duplicate column name(s) ({', '.join(dupes)}) -- "
                        "this table may be two side-by-side tables merged "
                        "into one; read the page directly rather than "
                        "trusting its row/column structure")
                found.append(entry)
            break  # lattice results win outright; never mix strategies
    return found, warnings
