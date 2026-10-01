"""pdfplumber words -> lines -> blocks, with column-aware reading order."""

import statistics

from . import fonts
from .roles import (HEADING_MAX_LINES, HEADING_SIZE_RATIO,
                    finalize_block_order, make_table_stub_block,
                    word_in_any_table)

# ReportLab forms commonly centre a value between a bilingual label pair by
# shifting it 4pt down from the first label.  Those words share one visual row
# even though their font boxes do not share a top.  Keep a small margin above
# that observed offset without reaching the normal 9-12pt line pitch.
LINE_TOLERANCE = 4.1      # points of vertical wobble still counted one line
# F5d TP-9: one tolerance cannot tell a ReportLab value shifted 3.95pt onto its
# label's row from two source lines 2.84pt apart that `_lines` joins -- so the
# line stays one, and a word standing more than this far off the line's own
# baseline keeps its own (`baselines`, see `_runs_of_line`).
BASELINE_SPLIT_PT = 1.0
# F5g: a run whose glyphs stand this far apart inside its words (the median
# gap, over at least SPACING_MIN_GAPS gaps) was set with letter spacing (Tc)
SPACING_MIN_PT = 0.3
SPACING_STEADY_PT = 0.2          # F5g: most gaps lie within this of their median
SPACING_MIN_GAPS = 3
GUTTER_MIN_WIDTH = 18.0   # points of empty vertical band that marks a column
MIXED_GUTTER_MIN_LINES = 2  # one wide word gap is not a column section
MIXED_GUTTER_CENTER_RANGE = (1.0 / 3.0, 2.0 / 3.0)
STYLE_SIZE_TOLERANCE = 0.5  # points of font-size change that starts a block

# Where one word ends and the next begins, as a fraction of the font's own
# size (an em) rather than as a flat number of points.
#
# pdfplumber's own default is absolute: 3pt, whatever the type size. That
# number is only ever right for one size. A source that sets a space by
# moving the text cursor instead of drawing a space glyph -- routine, and
# what every PDF producer does when it justifies a line -- leaves a gap
# roughly one space-advance wide, which SCALES with the font. At 8.5pt
# body type a real space measures about 2.4pt, comfortably under 3, so
# pdfplumber welds the two words together and no consumer downstream can
# tell they were ever apart: tes8's "Beban SKS Maks Sem. yang akan Datang
# 24" arrived as "...Datang24" (real gap 2.78pt, poppler's pdftotext -bbox
# reads the same two words separately), and tes's ruled-table header pair
# "Huruf"/"Angka" arrived as "HurufAngka" (gap 2.75pt at 9pt type) -- a
# merge tables._font_of already carried a hand-written workaround for.
#
# Measured on the eight-document corpus, the two populations this
# threshold has to separate are far apart, and neither is near 3pt:
#
#   real space advance, per font:  0.184 - 0.352 em  (narrowest: tes4)
#   intra-word letter gaps:        0.000 - 0.039 em  (widest:    tes7)
#
# plus one gap that is neither -- tes3's ":FIKes/Transkrip/..." hairline
# at 0.068 em, which renders as no space at all and must stay welded.
# 0.125 em (1/8) sits near the geometric centre of the surviving band
# (0.068, 0.184]: ~3x clear of the widest real letter gap below it and
# ~1.5x clear of the narrowest real space above it. Sweeping the whole
# corpus's word lists in 0.02 steps, every value from 0.08 to 0.26 em
# produces the SAME segmentation -- a ten-step plateau this value sits in
# the middle of -- so the choice is not balanced on a knife edge. Below
# 0.04 em tes4's and tes7's words shatter into single letters; at 0.28 em
# and above the tes2 and tes8 merges come back.
WORD_GAP_EM = 0.125

# BLOCK_GAP_FACTOR (retired): the original rule compared a line's gap from
# its predecessor against median(line height) * 1.6. On real documents that
# threshold is nearly always too big to ever fire: three genuine academic
# transcripts measured median line-to-line GAPS of 1.85pt, -2.82pt (rows
# whose bounding boxes actually overlap) and 3.92pt, against derived
# thresholds of 14.4pt, 12.0pt and 9.6pt -- gaps are simply not the same
# quantity as heights, and deriving one from the other silently swallowed
# entire tables and titles into single giant blocks.
#
# The fix self-calibrates on the page's OWN observed gaps instead (see
# _gap_threshold): a median gap plus a multiple of the gaps' own median
# absolute deviation. BLOCK_GAP_MAD_FACTOR is that multiple; MIN_GAP_SPREAD
# floors the deviation term so a page of perfectly uniform gaps (spread ==
# 0) doesn't collapse the threshold onto the median itself, which would
# split on every single line (the reviewer's "uniform table" guard).
BLOCK_GAP_MAD_FACTOR = 4.0
MIN_GAP_SPREAD = 2.0     # points; floor under a page's gap-MAD

# Round 4 fix: a column with too few gaps can never split under the
# self-calibrated rule above, no matter how large the one real gap is.
# With a single gap, median(gaps) == that gap and MAD == 0 (floored to
# MIN_GAP_SPREAD), so threshold = gap + BLOCK_GAP_MAD_FACTOR * MIN_GAP_SPREAD
# is *always* bigger than the gap itself -- verified by hand with gaps of
# 5, 20, 50, 100, and 300pt: none split. Two or three gaps fail the same
# way whenever they have no clear majority "normal" value: e.g. gaps of
# [5, 300] give a median of 152.5 and a MAD of 147.5 (half their own
# difference), so the derived threshold (152.5 + 4*147.5 = 742.5) chases
# whatever produced it and can never be exceeded either. MAD only becomes
# a trustworthy dispersion estimate once a genuine "normal" value has more
# than one supporting sample -- with 1 sample it is undefined (0, floored
# away); with 2 it is by construction half the very spread it's supposed
# to describe; with 3 it can still be set entirely by one extreme, with no
# second sample to confirm the shape. MIN_GAPS_FOR_SPREAD=4 is the
# smallest count that guarantees at least one gap can neither be the
# strict min nor the strict max, giving MAD a chance to reflect actual
# central tendency instead of the extremes that define it in smaller
# samples.
#
# Below that floor, fall back to a threshold derived from the column's own
# median line height -- the same idea as the retired BLOCK_GAP_FACTOR
# rule, but tuned tighter: GAP_FALLBACK_HEIGHT_FACTOR (1.3) is below the
# retired 1.6 specifically so this fallback does not resurrect the
# original bug (a real, tight section-break gap sitting just under a
# height*1.6 threshold). This only ever applies to a short column (<=4
# lines), where a handful of ordinary reading-order gaps are reliably
# smaller than 1.3x the line height (confirmed against every existing
# fixture with a short column: the largest such gap observed is 9.45pt
# against a fallback threshold of 14.3-18.85pt), while a genuine
# cover-page-style gap (a title, then unrelated text far below it) is an
# order of magnitude larger than line height and clears it easily.
MIN_GAPS_FOR_SPREAD = 4
GAP_FALLBACK_HEIGHT_FACTOR = 1.3

# A gap this many line heights tall breaks a block whatever the page's
# gap statistic says. The statistic is a texture test between
# neighbouring lines, and a column whose gaps are half tiny and half
# huge (`holdout15` page 2: 5, 4, 344, 291pt) has a median and spread so
# large that nothing on the page clears them -- 'Catatan:' 344pt below
# a key/value block joined it, and the flow set the 393pt block as one
# paragraph. No paragraph, heading or list gap in the corpus is four
# line heights; a photo, a table or a signature's blank is.
MAX_GAP_LINE_HEIGHTS = 4.0

# A bold line after a regular one (or the reverse) with a clear gap --
# more than this many line heights -- starts a block: a section title
# under a signature ('CATATAN PERKEMBANGAN PRESTASI PER SEMESTER' 30pt
# below 'NIP. ...' on `custom-report-ai` job 4be8866f) is not the
# signature's third line, however the page's gap statistics read it.
BOLD_FLIP_GAP_LINE_HEIGHTS = 1.5

# How much wider than a candidate page-wide gutter a line's own local gap
# there may be before that line stops counting as evidence about the
# gutter (see _gutter_is_key_value_artifact). 2x comfortably separates a
# tight, row-matching gap (tes7's label/colon rows: gap 40.4pt against a
# 40pt band, ratio ~1.0) from one that is merely a narrow slice of a much
# bigger blank region (tes7's signature row: gap 433.9pt, ratio ~10.8).
GAP_TIGHTNESS_FACTOR = 2.0

# How far a translation row's first right-hand word may sit from the
# value start of the key/value row directly above it and still count as
# that row's twin (see _gutter_is_key_value_artifact). The corpus's
# bilingual forms align the two exactly (tes5 page 1: 'June' and '29'
# both at x 399.7; 'AGRIBISNIS' and 'Agribisnis' both at 399.7), so the
# tolerance only has to absorb extraction noise, not a design choice.
KV_TWIN_X_TOL = 3.0


def _is_key_value_gap(left: dict, right: dict) -> bool:
    return (
        str(left.get("text", "")).rstrip().endswith(":")
        or str(right.get("text", "")).lstrip().startswith(":")
    )


def _is_single_key_value_gap(line: list[dict], left: dict,
                             right: dict) -> bool:
    """Whether ``left``/``right`` is the one key/value split on a line.

    A bilingual two-column form can place both values on a slightly
    shifted baseline, producing ``: left value    : right value`` as one
    visual line.  The gap before the second colon is a column gutter, not
    the label/value gap of one field.  Treating every colon-led gap as a
    key/value artifact kept that whole line in the spanning group and
    interleaved the two columns during conversion.
    """
    colons = sum(str(word.get("text", "")).strip() == ":" for word in line)
    return colons == 1 and _is_key_value_gap(left, right)


def _gutter_is_key_value_artifact(gutter: tuple[int, int],
                                   lines: list[list[dict]]) -> bool:
    """True when a page-wide empty band is just every row's own
    `label` -> `:` gap lining up, not a real second column.

    `_columns`'s page-wide scan only looks for an empty vertical band; it
    has no notion of what flanks one. A form whose labels are all
    left-aligned (so every colon sits at the same x) leaves a genuinely
    empty band between the labels and their colons -- on `tes7`, x
    217-257, page-wide, well past `GUTTER_MIN_WIDTH`. `_columns` then
    took that as THE column split, so "Nomor Induk Mahasiswa" landed in
    one group and its own ": ${nim}" in another, which is not a second
    column at all: the real second column (the next label/value pair
    over, far to the right) got merged into whichever group held the
    first column's values.

    A gutter is dismissed as this artifact only when EVERY line that
    actually straddles it TIGHTLY is a `_is_key_value_gap`, or the
    translation row of one (below). "Tightly" matters on `tes7`: its
    signature line ("Rektor ... Wakil Rektor") also has words on both
    sides of x 217-257, but the words actually adjacent there (`Rektor`
    ending at 177, `Wakil` starting at 611) are 434pt apart -- this
    narrow band is a small slice of ONE big blank region, not a boundary
    the row itself observes, so it says nothing about whether 217-257 is
    a real column edge. A line only counts as evidence when its own local
    gap is close to the candidate band's own width
    (`GAP_TIGHTNESS_FACTOR`); a real, unrelated second column flanking
    the band at THAT width is still a genuine split, and the check must
    not fire on a page that never has a line straddling the band at all
    (nothing to learn from, so nothing to dismiss).

    A bilingual form prints each `label : value` row with its
    translation directly under it, at the same x positions but with no
    colon of its own: `tes5` page 1 has 'Tanggal Lulus : 29 Juni 2021'
    over 'Date of Graduation   June 29, 2021'. The band x 357.5-391.2
    between the right-hand labels and their colons is page-wide there
    (the centred title clears it), and the translation row straddles it
    tightly (gap 42.5 against a 33.7pt band) without a colon, so the
    band was called real and the page split at x 357.5 -- gluing the
    right-hand LABELS onto the left-hand column's block ('Nama : Mr. Joel
    Denesik PhD Program Studi' as one line) while the right-hand VALUES
    became a block of their own. Such a row is the same evidence as the
    row it translates: it counts as key/value when the line directly
    above it is a key/value crossing of this band and its own first
    right-hand word starts where that row's value does
    (`KV_TWIN_X_TOL`). A genuine two-column page passes this only when a
    line ends in a colon at the gutter AND the next line's right-hand
    text starts exactly under the value -- and even then only if every
    other tight crossing is one of the two shapes as well."""
    start, end = gutter
    width = end - start
    saw_crossing = False
    # Where the key/value row directly above the current line put its
    # value, or None when that line was not a key/value row of this
    # band. A key/value row sets it whether or not its own gap is tight:
    # the row is the reference for the translation under it either way.
    previous_value_x: float | None = None
    for line in lines:
        left = [word for word in line if word["x1"] <= start]
        right = [word for word in line if word["x0"] >= end]
        if not left or not right:
            previous_value_x = None
            continue
        tight = right[0]["x0"] - left[-1]["x1"] <= width * GAP_TIGHTNESS_FACTOR
        if _is_key_value_gap(left[-1], right[0]):
            saw_crossing = saw_crossing or tight
            previous_value_x = _value_x_after_colon(left[-1], right)
            continue
        if not tight:
            previous_value_x = None
            continue
        if (previous_value_x is None
                or abs(right[0]["x0"] - previous_value_x) > KV_TWIN_X_TOL):
            return False
        saw_crossing = True
    return saw_crossing


def _value_x_after_colon(left_last: dict, right: list[dict]) -> float | None:
    """Where a key/value crossing's VALUE starts: the first right-hand
    word that is not the bare colon. A colon glued to the label (`Nama:`)
    means the value is the first right-hand word itself; a bare `:` as
    that first word means the value is the word after it, or unknown
    when the row has none (a label whose value is empty)."""
    if str(left_last.get("text", "")).rstrip().endswith(":"):
        return float(right[0]["x0"])
    if str(right[0].get("text", "")).strip() == ":":
        return float(right[1]["x0"]) if len(right) > 1 else None
    return float(right[0]["x0"])


def _best_supported_core(band: tuple[int, int],
                         support: list[int]) -> tuple[int, int]:
    """Narrow a support band to the widest run at its best-supported level.

    `band` is every x that at least `MIXED_GUTTER_MIN_LINES` candidate
    gaps cover -- the UNION of those gaps, which is only the gutter when
    the gaps all sit in roughly the same place. On `tes5` page 1 they do
    not: two header lines contribute gaps of 184.6-413.9 and 142.2-413.9,
    the biodata lines contribute 218.8-294.8, 190.8-294.8, 103.7-294.8
    (their left-hand text against the right-hand labels) and 334.1-399.7,
    323.1-399.7, 357.5-399.7 (those labels against their values), and
    the union is one band x 105-414. Its midpoint 259.5 splits the
    biodata rows correctly, but a line with words on ONE side only is
    kept in that column only when it clears the band's EDGE, and
    'Fakultas : Fakultas Pertanian' (x 36.9-210.3) does not clear 105 --
    so the last two rows of the left-hand column were emitted as a
    spanning block of their own.

    The gutter is where the gaps AGREE, not where any of them reach:
    x 241-294 is covered by seven of the ten candidates, the widest run
    at the band's maximum support. That is taken when it is at least
    `GUTTER_MIN_WIDTH` wide; otherwise the level steps down until a run
    that wide exists, and the last level, `MIXED_GUTTER_MIN_LINES`, is
    the whole band, so a page whose gaps stack loosely keeps the answer
    it had. `_mixed_column_groups` splits two-sided lines at the core's
    midpoint and tests a one-sided line's continuation against the
    core's edge (see `_continues_column`); a one-sided line that clears
    the whole band still joins its column as before.
    """
    start, end = band
    for level in range(max(support[start:end]), MIXED_GUTTER_MIN_LINES - 1, -1):
        runs: list[tuple[int, int]] = []
        run_start = None
        for x in range(start, end + 1):
            covered = x < end and support[x] >= level
            if covered and run_start is None:
                run_start = x
            elif not covered and run_start is not None:
                runs.append((run_start, x))
                run_start = None
        wide = [run for run in runs if run[1] - run[0] >= GUTTER_MIN_WIDTH]
        if wide:
            return max(wide, key=lambda run: run[1] - run[0])
    return band


def _continues_column(line: list[dict], column_bottom: float | None) -> bool:
    """Does `line` sit directly under the last line placed in a column?

    A one-sided line joins a column outright only when it clears the
    whole support band (`_mixed_column_groups`), which is the UNION of
    every two-column line's gap. That is too strict where the gaps are
    ragged: on `tes5` page 1 the band starts at x 105 because two short
    left-hand rows ('Student's ID Number', 'Place & Date of Birth') end
    there, so 'Fakultas : Fakultas Pertanian' (x 36.9-210.3), the row
    directly under them in the same column, could not clear it and was
    emitted as a spanning block of its own -- below both columns in the
    output, 44pt under its source position.

    Clearing the gutter's CORE (`_best_supported_core`) instead is the
    right geometric test, but on its own it reaches too far the other
    way: on `tes7` page 1 the date line '${university_city},
    ${tglijasah}' (x 570.9-719.7) clears the core at 449 while sitting
    22.6pt below the last two-column row, above a centred photo
    placeholder, and calling it right-column content there put one more
    paragraph in the stack above 'Rektor', which moved from +23.8pt to
    +28.6pt off its source y. A line continues a column only when it
    follows that column's previous line at most one line height later --
    the same adjacency a reader uses -- and a spanning line between
    them ends the column (`last_left`/`last_right` reset to None), so a
    row of a new region never inherits a column from the region above.
    """
    if column_bottom is None:
        return False
    top = min(word["top"] for word in line)
    return top - column_bottom <= _line_height(line)


def _mixed_column_groups(words, page_width: float) -> list[list[dict]] | None:
    """Return spanning/left/right word groups for a mixed-column page."""
    visual_lines = _lines(words)
    candidates: list[tuple[float, float]] = []
    for line in visual_lines:
        for left, right in zip(line, line[1:]):
            if _is_key_value_gap(left, right):
                continue
            start, end = float(left["x1"]), float(right["x0"])
            midpoint = (start + end) / 2.0
            if (
                end - start >= GUTTER_MIN_WIDTH
                and page_width * MIXED_GUTTER_CENTER_RANGE[0]
                <= midpoint
                <= page_width * MIXED_GUTTER_CENTER_RANGE[1]
            ):
                candidates.append((start, end))

    support = [0] * (int(page_width) + 1)
    for start, end in candidates:
        for x in range(max(0, int(start) + 1), min(len(support), int(end) + 1)):
            support[x] += 1

    bands: list[tuple[int, int]] = []
    band_start = None
    for x, count in enumerate(support):
        if count >= MIXED_GUTTER_MIN_LINES and band_start is None:
            band_start = x
        elif count < MIXED_GUTTER_MIN_LINES and band_start is not None:
            bands.append((band_start, x))
            band_start = None
    if band_start is not None:
        bands.append((band_start, len(support)))
    bands = [band for band in bands if band[1] - band[0] >= GUTTER_MIN_WIDTH]
    if not bands:
        return None

    gutter = max(
        bands,
        key=lambda band: (
            max(support[band[0]:band[1]]),
            band[1] - band[0],
        ),
    )
    core = _best_supported_core(gutter, support)
    split_at = sum(core) / 2.0
    spanning: list[dict] = []
    left_column: list[dict] = []
    right_column: list[dict] = []
    # The bottom of the last line placed in each column, or None once a
    # spanning line has come between -- see `_continues_column`.
    last_left: float | None = None
    last_right: float | None = None
    for line in visual_lines:
        left = [word for word in line if word["x0"] < split_at]
        right = [word for word in line if word["x0"] >= split_at]
        gap = (
            min(word["x0"] for word in right)
            - max(word["x1"] for word in left)
            if left and right
            else 0.0
        )
        if (
            left
            and right
            and gap >= GUTTER_MIN_WIDTH
            and not _is_single_key_value_gap(line, left[-1], right[0])
        ):
            left_column.extend(left)
            right_column.extend(right)
            last_left = max(word["bottom"] for word in left)
            last_right = max(word["bottom"] for word in right)
        elif left and not right and (
            max(word["x1"] for word in left) <= gutter[0]
            or (max(word["x1"] for word in left) <= core[0]
                and _continues_column(line, last_left))
        ):
            left_column.extend(left)
            last_left = max(word["bottom"] for word in left)
        elif right and not left and (
            min(word["x0"] for word in right) >= gutter[1]
            or (min(word["x0"] for word in right) >= core[1]
                and _continues_column(line, last_right))
        ):
            right_column.extend(right)
            last_right = max(word["bottom"] for word in right)
        else:
            spanning.extend(line)
            last_left = last_right = None
    if not spanning or not left_column or not right_column:
        return None
    return [spanning, left_column, right_column]


def _columns(words, page_width: float) -> list[list[dict]]:
    """Split words into global columns or mixed spanning/column groups."""
    if not words:
        return []
    occupied = [False] * (int(page_width) + 1)
    for word in words:
        for x in range(int(word["x0"]), min(int(word["x1"]) + 1, len(occupied))):
            occupied[x] = True
    gutters, run_start = [], None
    for x, filled in enumerate(occupied):
        if not filled and run_start is None:
            run_start = x
        elif filled and run_start is not None:
            if x - run_start >= GUTTER_MIN_WIDTH:
                gutters.append((run_start, x))
            run_start = None
    inner = [g for g in gutters if g[0] > page_width * 0.2 and g[1] < page_width * 0.8]
    if inner:
        lines = _lines(words)
        inner = [g for g in inner
                 if not _gutter_is_key_value_artifact(g, lines)]
    if not inner:
        return _mixed_column_groups(words, page_width) or [words]
    split_at = max(inner, key=lambda g: g[1] - g[0])[0]
    left = [w for w in words if w["x0"] < split_at]
    right = [w for w in words if w["x0"] >= split_at]
    return [c for c in (left, right) if c]


def _lines(words) -> list[list[dict]]:
    lines, current = [], []
    for word in sorted(words, key=lambda w: (round(w["top"], 1), w["x0"])):
        if current and abs(word["top"] - current[0]["top"]) > LINE_TOLERANCE:
            lines.append(sorted(current, key=lambda w: w["x0"]))
            current = []
        current.append(word)
    if current:
        lines.append(sorted(current, key=lambda w: w["x0"]))
    return lines


def _line_bold(line) -> bool:
    """Whether most of a line's words are set bold, by their font names."""
    bold = sum(1 for w in line if fonts.describe(w.get("fontname") or "").get("bold"))
    return 2 * bold > len(line)


def _line_size(line) -> float:
    return statistics.median([float(w.get("size") or 0.0) for w in line] or [0.0])


def _line_height(line) -> float:
    return max(w["bottom"] for w in line) - min(w["top"] for w in line)


def _runs_of_line(line: list[dict], chars: list[dict], baseline: float | None = None) -> list[dict]:
    """One line's words, grouped into runs of a single face.

    A run breaks wherever `(fontname, size)` changes, which is what makes a
    bold label followed by a regular value survive into the output --
    blocks.json can only carry one font for the whole block, so that
    distinction is lost there by construction.

    Colour is measured per run from `chars`, not read off the words, for
    the reason `_assign_colors` documents at length: asking
    `extract_words` for `non_stroking_color` re-splits words and would
    silently change block segmentation.

    `words` carries each word's horizontal extent, `[x0, x1]`, in reading
    order -- one pair per whitespace-separated token of `text`, which is
    what lets the text be stored once rather than twice. The alignment is
    exact rather than approximate: this function joins with a single
    space and pdfplumber's `extract_words` never emits a word containing
    one, so `text.split(" ")` recovers this list positionally. A consumer
    that finds the two lengths disagreeing is reading a docpack written by
    a different rule and should decline rather than guess.

    Only x is stored. A word's vertical extent adds nothing a consumer can
    use: pdfplumber derives `top`/`bottom` from font metrics, not glyph
    ink, so every word on a line reports the same pair -- measured spread
    within a line on the reference page is exactly 0.000, which is why the
    predecessor branch's ascender/descender reasoning was refuted.

    `colors` (F4c) is each word's own colour, parallel to `words`, and is
    written only when the run holds MORE THAN ONE measured colour: the
    run's `font.color` is the dominant one and says everything about a
    run of one colour, so such a run -- every run of a one-colour
    document -- is written exactly as before. See `_word_colors`.

    `baselines` (F5d, TP-9) is each word's own baseline, parallel to
    `words`, written only when some word of the run stands more than
    BASELINE_SPLIT_PT off the LINE's `baseline` (`_line_record` passes it):
    `_lines` joins words whose tops lie within LINE_TOLERANCE, which is one
    visual row for a ReportLab form but two source lines for a signature
    block beside a table row. The run itself is unchanged -- text, words
    and font as before -- so no reader of runs sees another line; codegen
    ops stand each piece on its own baseline. A word nothing measurable
    lies in takes the line's baseline.

    `spasi` (F5g) is the run's letter spacing in points -- the median gap
    between consecutive non-space glyphs of the run (`_char_spacing`),
    written only when it is at least SPACING_MIN_PT: pdfminer's glyph box is
    the advance width without `Tc`, so in ordinary type the gap is ~0 and the
    run is written exactly as before. Letter-spaced type usually reaches
    here as one-glyph words (`x_tolerance_ratio` splits it), so the gaps are
    read glyph to glyph across the whole run, not inside words.
    """
    grouped: list[tuple[tuple[str, float], list[dict]]] = []
    for word in line:
        key = (word.get("fontname") or "",
               round(float(word.get("size") or 0.0), 2))
        if grouped and grouped[-1][0] == key:
            grouped[-1][1].append(word)
        else:
            grouped.append((key, [word]))

    runs = []
    for (name, size), words in grouped:
        bbox = [round(min(w["x0"] for w in words), 2),
                round(min(w["top"] for w in words), 2),
                round(max(w["x1"] for w in words), 2),
                round(max(w["bottom"] for w in words), 2)]
        run = {"text": " ".join(w["text"] for w in words),
               "words": [[round(w["x0"], 2), round(w["x1"], 2)]
                         for w in words],
               "font": {"name": name, "size": size,
                        **fonts.describe(name),
                        "color": fonts.color_in(chars, bbox)}}
        colors = _word_colors(words, chars)
        if len({c for c in colors if c is not None}) > 1:
            run["colors"] = colors
        if baseline is not None:
            bases = _word_baselines(words, chars)
            if any(b is not None and abs(b - baseline) > BASELINE_SPLIT_PT for b in bases):
                run["baselines"] = [round(b if b is not None else baseline, 2) for b in bases]
        spacing = _char_spacing(words, chars)
        if spacing is not None:
            run["spasi"] = spacing
        runs.append(run)
    return runs


def _char_spacing(words: list[dict], chars: list[dict]) -> float | None:
    """F5g: the median gap (pt) between consecutive non-space glyphs of the
    run, when it is letter spacing (>= SPACING_MIN_PT over >= SPACING_MIN_GAPS
    gaps), else None. A pair with a space glyph between is skipped; a word
    gap with no space glyph is one gap among many and leaves the median."""
    x0 = min(w["x0"] for w in words)
    top = min(w["top"] for w in words)
    x1 = max(w["x1"] for w in words)
    bottom = max(w["bottom"] for w in words)
    near = sorted((char for char in chars
                   if x0 <= (char["x0"] + char["x1"]) / 2 <= x1
                   and top <= (char["top"] + char["bottom"]) / 2 <= bottom),
                  key=lambda c: c["x0"])
    gaps = [b["x0"] - a["x1"] for a, b in zip(near, near[1:])
            if (a.get("text") or "").strip() and (b.get("text") or "").strip()]
    if len(gaps) < SPACING_MIN_GAPS:
        return None
    median = statistics.median(gaps)
    if median < SPACING_MIN_PT:
        return None
    # letter spacing is one gap repeated; a run whose gaps vary (a column gap, a
    # tab leader) was merely set wide apart
    steady = sum(1 for g in gaps if abs(g - median) <= SPACING_STEADY_PT)
    return round(median, 2) if steady * 2 > len(gaps) else None


def _word_baselines(words: list[dict], chars: list[dict]) -> list[float | None]:
    """Each word's own baseline (`fonts.baseline_in` over the word's box),
    None where nothing measurable lies in it; `chars` narrowed to the run's
    box once, as `_word_colors` does."""
    x0 = min(w["x0"] for w in words)
    top = min(w["top"] for w in words)
    x1 = max(w["x1"] for w in words)
    bottom = max(w["bottom"] for w in words)
    near = [char for char in chars
            if x0 <= (char["x0"] + char["x1"]) / 2 <= x1
            and top <= (char["top"] + char["bottom"]) / 2 <= bottom]
    return [fonts.baseline_in(near, (w["x0"], w["top"], w["x1"], w["bottom"])) for w in words]


def _word_colors(words: list[dict], chars: list[dict]) -> list[str | None]:
    """Each word's dominant fill colour (`fonts.color_in` over the word's
    own box), `None` where nothing measurable falls inside it.

    The same rule the run's `font.color` is measured by, one level down:
    a label and its value set in one face on one line are one run, and
    the run's single dominant colour is whichever of the two has more
    characters -- `holdout22`'s letterhead lost its 44 blue characters to
    57 grey ones that way. A stray glyph inside a word still cannot
    repaint the word, for the reason `color_in` states.

    `chars` is narrowed to the run's own box once, by the same centre
    test `color_in` applies, so a page's characters are scanned once per
    run rather than once per word; every word's box lies inside the
    run's, so no character a word would count is left out.
    """
    x0 = min(w["x0"] for w in words)
    top = min(w["top"] for w in words)
    x1 = max(w["x1"] for w in words)
    bottom = max(w["bottom"] for w in words)
    near = [char for char in chars
            if x0 <= (char["x0"] + char["x1"]) / 2 <= x1
            and top <= (char["top"] + char["bottom"]) / 2 <= bottom]
    return [fonts.color_in(near, (w["x0"], w["top"], w["x1"], w["bottom"]))
            for w in words]


def _line_record(line: list[dict], block_id: str, chars: list[dict]) -> dict:
    bbox = [round(min(w["x0"] for w in line), 2),
            round(min(w["top"] for w in line), 2),
            round(max(w["x1"] for w in line), 2),
            round(max(w["bottom"] for w in line), 2)]
    # Where the glyphs sit on the bbox -- see `fonts.baseline_in`. Only
    # when measurable; a consumer treats its absence as "use the bbox".
    baseline = fonts.baseline_in(chars, bbox)
    record = {"block": block_id, "bbox": bbox,
              "runs": _runs_of_line(line, chars, baseline)}
    if baseline is not None:
        record["baseline"] = baseline
    return record


def _gap_threshold(gaps: list[float], line_heights: list[float] | None = None) -> float:
    """Self-calibrate a block-break threshold from THIS page's own observed
    line-to-line gaps (see the retired BLOCK_GAP_FACTOR note above).

    center is the gaps' own median: robust to the handful of large,
    genuine section-break gaps that would drag a plain mean upward, and
    unbothered by a negative median (overlapping row bounding boxes are
    real and common in tightly-set tables -- there is nothing to
    special-case here, "gap > threshold" behaves correctly either side of
    zero).

    spread is the median absolute deviation of the gaps around that
    center -- the same robustness applied to "how much do gaps normally
    wobble". A real section break is then whatever clears center by more
    than BLOCK_GAP_MAD_FACTOR spreads.

    Guard: a page of perfectly uniform gaps (an evenly-pitched table, or
    any fixture built from multi_cell's constant leading) has spread == 0
    by construction. Without a floor, threshold would sit exactly on the
    repeating gap value, and ordinary floating-point noise between
    "equal" gaps would split some lines and not others essentially at
    random. MIN_GAP_SPREAD floors the spread so a uniform page's
    threshold sits comfortably above its one gap value instead of on top
    of it, and a page with too few lines to have any gaps at all never
    reaches a comparison (see extract_blocks).

    Fallback: with fewer than MIN_GAPS_FOR_SPREAD gaps, the statistic
    above is unreliable by construction (see the constant's docstring) and
    would always sit above the gap it's meant to judge, so a sparse
    column could never split regardless of how large its one real gap
    is. In that case, if line_heights is available, use
    GAP_FALLBACK_HEIGHT_FACTOR * median(line height) instead -- a much
    tighter, non-self-referential threshold derived from the column's own
    text size. line_heights is optional so this function stays directly
    unit-testable on gaps alone (see
    test_gap_threshold_tolerates_real_document_gap_texture); callers
    that don't pass it get the pre-fallback statistic-only behavior.
    """
    if not gaps:
        return float("inf")
    if len(gaps) < MIN_GAPS_FOR_SPREAD and line_heights:
        return statistics.median(line_heights) * GAP_FALLBACK_HEIGHT_FACTOR
    center = statistics.median(gaps)
    spread = statistics.median([abs(gap - center) for gap in gaps])
    return center + BLOCK_GAP_MAD_FACTOR * max(spread, MIN_GAP_SPREAD)


def _starts_new_block(line, previous, gap_limit: float) -> bool:
    """A block breaks on a vertical gap OR on a font-size change.

    Gap alone is not enough. A heading sitting one leading above its body
    text falls inside gap_limit, so the two merge into one block and the
    heading's size is then lost to the median in _make_block -- which is
    exactly how a heading silently becomes body text. Splitting on size
    keeps every block homogeneous, so its size means something.
    """
    gap = line[0]["top"] - previous[0]["bottom"]
    if gap > gap_limit:
        return True
    if gap > MAX_GAP_LINE_HEIGHTS * max(_line_height(previous), _line_height(line)):
        return True
    if (gap > BOLD_FLIP_GAP_LINE_HEIGHTS * max(_line_height(previous), _line_height(line))
            and _line_bold(line) != _line_bold(previous)):
        return True
    size_now = _line_size(line)
    size_prev = _line_size(previous)
    return abs(size_now - size_prev) > STYLE_SIZE_TOLERANCE


def _mixed_reading_order(
        built_by_group: list[list[tuple[dict, list[list[dict]]]]]
) -> list[tuple[dict, list[list[dict]]]]:
    """Order each mixed vertical region spanning, left, then right."""
    spanning, left, right = built_by_group
    ordered: list[tuple[dict, list[list[dict]]]] = []
    left_index = right_index = 0

    for spanning_entry in spanning:
        boundary = spanning_entry[0]["bbox"][1]
        while (
            left_index < len(left)
            and left[left_index][0]["bbox"][1] < boundary
        ):
            ordered.append(left[left_index])
            left_index += 1
        while (
            right_index < len(right)
            and right[right_index][0]["bbox"][1] < boundary
        ):
            ordered.append(right[right_index])
            right_index += 1
        ordered.append(spanning_entry)

    ordered.extend(left[left_index:])
    ordered.extend(right[right_index:])
    return ordered


def extract_blocks(page, page_no: int,
                    table_bboxes: list[dict] | None = None) -> list[dict]:
    """Blocks only. Kept as the stable entry point: every existing caller
    and test takes a bare list from here, and this returns exactly what it
    always did. `extract_blocks_with_lines` is the same work with the
    per-line geometry retained rather than discarded."""
    blocks, _lines_out = extract_blocks_with_lines(page, page_no, table_bboxes)
    return blocks


def extract_blocks_with_lines(
        page, page_no: int,
        table_bboxes: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    """`(blocks, line_records)`.

    `table_bboxes`, when given, is a list of ``{"id": ..., "bbox": [x0,
    top, x1, bottom]}`` entries for tables already detected on this page
    (see tables.extract_tables). Any word whose center falls inside one of
    these bboxes belongs to a table, not to prose, and is excluded from
    block-building; one short "table" role stub block is synthesized per
    entry instead, positioned (and later ordered) by the table's own bbox
    -- see roles.make_table_stub_block / finalize_block_order.

    Line records are emitted only for real prose blocks. A table stub owns
    no lines of its own -- its content lives in tables/<id>.csv and its
    per-cell geometry in the table's own sidecar.
    """
    words = page.extract_words(extra_attrs=["fontname", "size"],
                               x_tolerance_ratio=WORD_GAP_EM)
    chars = getattr(page, "chars", None) or []
    if table_bboxes:
        words = [w for w in words
                 if not word_in_any_table(w["x0"], w["top"], w["x1"],
                                          w["bottom"], table_bboxes)]
    if not words:
        if not table_bboxes:
            return [], []
        stubs = [make_table_stub_block(entry, page_no) for entry in table_bboxes]
        _assign_colors(stubs, chars)
        return finalize_block_order(stubs, page_no), []
    body_size = statistics.median([float(w.get("size") or 0.0) for w in words]) or 1.0

    # Each entry pairs a block with the line group it was built from, so
    # line records can be emitted after ids are assigned below -- a block's
    # id is not known until then.
    built_by_group: list[list[tuple[dict, list[list[dict]]]]] = []
    columns = _columns(words, float(page.width))
    lines_by_group = [_lines(column) for column in columns]
    for group_index, lines in enumerate(lines_by_group):
        built: list[tuple[dict, list[list[dict]]]] = []
        boundaries = []
        if len(columns) == 3:
            # Paragraphs on either side of a spanning/column transition
            # must remain separate even when font and leading are identical.
            other_groups = (
                lines_by_group[1:] if group_index == 0 else lines_by_group[:1]
            )
            boundaries = [
                line[0]["top"] for other in other_groups for line in other
            ]
        gaps = [lines[i][0]["top"] - lines[i - 1][0]["bottom"]
                for i in range(1, len(lines))]
        line_heights = [_line_height(line) for line in lines]
        gap_limit = _gap_threshold(gaps, line_heights)
        group: list[list[dict]] = []
        for line in lines:
            crosses_boundary = group and any(
                group[-1][0]["top"] < boundary <= line[0]["top"]
                for boundary in boundaries
            )
            if group and (
                crosses_boundary or _starts_new_block(line, group[-1], gap_limit)
            ):
                built.append((_make_block(group, page_no, body_size), group))
                group = []
            group.append(line)
        if group:
            built.append((_make_block(group, page_no, body_size), group))
        built_by_group.append(built)

    if len(columns) == 3:
        built = _mixed_reading_order(built_by_group)
    else:
        built = [entry for group in built_by_group for entry in group]

    blocks = [block for block, _ in built]
    groups = {id(block): group for block, group in built}

    if not table_bboxes:
        # Original, unaffected behavior: order/id follow insertion order
        # (column-major, top-to-bottom within each column).
        _assign_colors(blocks, chars)
        for order, block in enumerate(blocks):
            block["order"] = order
            block["id"] = f"p{page_no:04d}_b{order + 1:02d}"
        return blocks, _records(blocks, groups, chars)

    for entry in table_bboxes:
        blocks.append(make_table_stub_block(entry, page_no))
    _assign_colors(blocks, chars)
    ordered = finalize_block_order(blocks, page_no)
    return ordered, _records(ordered, groups, chars)


def _records(blocks: list[dict], groups: dict[int, list[list[dict]]],
             chars: list[dict]) -> list[dict]:
    """Line records for every block that has a line group, in block order.

    Keyed by `id(block)` rather than by the block's own id field because
    the mapping is built before ids are assigned; the dicts are the same
    objects throughout, so identity is stable here.
    """
    out = []
    for block in blocks:
        for line in groups.get(id(block), []):
            out.append(_line_record(line, block["id"], chars))
    return out


def _assign_colors(blocks: list[dict], chars: list[dict]) -> None:
    """Fill each block's `font["color"]` from the characters inside it.

    Colour is read from `page.chars` in a separate pass rather than added
    to `extract_words(extra_attrs=...)`. That looks like the obvious place
    for it and is a trap: `extra_attrs` splits a word wherever the
    attribute changes, so adding colour there changes word segmentation,
    which feeds _lines, _columns and the gap thresholds -- i.e. it would
    silently re-open the block-segmentation behaviour this task is not
    allowed to touch.

    A block's colour is the dominant colour of its characters, not the
    first one's: a single differently-coloured glyph must not repaint the
    run it sits in.

    Both that reasoning and the measurement itself now live in
    fonts.color_in, so this module and ingest/tables.py share one
    implementation instead of two copies that can drift.
    """
    for block in blocks:
        block["font"]["color"] = fonts.color_in(chars, block["bbox"])


def _make_block(group, page_no: int, body_size: float) -> dict:
    words = [w for line in group for w in line]
    # Blocks are style-homogeneous (see _starts_new_block), so the first
    # line's size speaks for the block. Taking a median across every word
    # would let a long body run outvote the line that defines the block.
    # Note: consecutive-line size checks allow up to STYLE_SIZE_TOLERANCE
    # drift per line, so a long block may drift past group[0]'s size, but
    # the first line still anchors its semantic role (heading vs body).
    size = _line_size(group[0])
    name = words[0].get("fontname") or ""
    # One rule, one home: the heading score's `bold` and the block's
    # reported font["bold"] are the SAME value, taken from
    # fonts.describe. They used to be computed twice from the same raw
    # name -- identical results, but a duplicated rule, which made
    # describe's docstring ("role classification consults it") read as a
    # warning about a dependency that did not exist.
    described = fonts.describe(name)
    bold = described["bold"]
    # A block spanning more than HEADING_MAX_LINES lines is never a heading,
    # regardless of its measured size -- see roles.py. Real headings run
    # 1-3 lines; a longer block is prose, and on real documents this rule
    # catches short table-adjacent lines that the size score alone
    # over-classifies as headings.
    role = "heading" if (len(group) <= HEADING_MAX_LINES and
                         (size >= body_size * HEADING_SIZE_RATIO
                          or (bold and size > body_size))) else "body"
    return {
        "page": page_no,
        "bbox": [round(min(w["x0"] for w in words), 2),
                 round(min(w["top"] for w in words), 2),
                 round(max(w["x1"] for w in words), 2),
                 round(max(w["bottom"] for w in words), 2)],
        "role": role,
        "text": "\n".join(" ".join(w["text"] for w in line) for line in group),
        "font": {"name": name, "size": round(size, 2),
                 **described, "color": None},
    }


def normalize_heading_text(text: str) -> str:
    """Collapse a block's raw multi-line text into one line.

    A heading block that pdfplumber correctly grouped from several
    physical lines (e.g. a two-line title) still carries its raw '\\n'
    separators in block["text"] -- and that raw text must be preserved
    untouched at the source (other consumers, like anchor search, expect
    real line structure). But two contexts need a single logical line out
    of it: rendering as a markdown '##' heading (a literal newline inside
    one '##' line breaks the heading, spilling the rest out as an
    orphaned paragraph) and a TOC/heading-index entry (any consumer that
    assumes one line per entry). Both call sites want the exact same
    transform, so it lives here once: split on any whitespace run
    (including the embedded newlines and each line's own leading/trailing
    space) and rejoin with single spaces, producing one coherent title
    instead of a heading followed by stray text.
    """
    return " ".join(text.split())


def blocks_to_markdown(blocks: list[dict]) -> str:
    parts = []
    for block in blocks:
        if block["role"] == "heading":
            parts.append(f"## {normalize_heading_text(block['text'])}")
        elif block["role"] == "figure":
            parts.append(f"![{block['text'] or 'figure'}]({block['id']})")
        elif block["role"] == "table":
            # Deliberately plain reference text, not a "##" heading or any
            # other special rendering -- the table's cell data lives in
            # tables/<id>.csv (see roles.make_table_stub_block) and this
            # stub is only ever meant to be a short pointer to it, not
            # content in its own right. Falls through to the same
            # plain-append as `else` below; kept as its own branch to
            # document that intent explicitly.
            parts.append(block["text"])
        else:
            parts.append(block["text"])
    return "\n\n".join(parts) + "\n"
