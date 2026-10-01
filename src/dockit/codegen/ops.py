"""docpack sidecars -> the drawing ops both PHP emitters consume.

One builder per op kind, each reading its own sidecar and returning
`(ops, warnings)`. Nothing here raises: a missing sidecar, an unmapped
font, a run without word geometry and an image without a placement all
degrade with a warning, because `codegen` has to leave a runnable .php
behind whatever the docpack turns out to be missing.
"""

import math

from . import fit, geometry
from ..convert.docx_layout import (CELL_LINE_AGREE_TOL, KV_COLON_TOL,
                                   WIDE_GAP_FACTOR, cell_alignment,
                                   colon_columns, line_colon_x)
from .fonts import map_font

DEFAULT_SIZE = 11.0


def run_ops(pack, n: int) -> tuple[list[dict], list[str]]:
    """One page's text, placed per run where the geometry allows it.

    Prefers `page_lines`, which carries a bbox per line and a font per
    run. Falls back to `page_blocks` when that sidecar is empty -- an
    OCR'd page has no line geometry (OCR recovers text, not positions)
    and a pack older than v4 has none at all. Both paths split on
    newlines, because neither library honours `\\n` inside `Cell`.
    """
    blocks = pack.page_blocks(n)
    lines = pack.page_lines(n)
    if lines:
        return _line_runs(lines, {block["id"]: block for block in blocks}, n)
    return _block_runs(blocks, n)


def _run_size(text, family, style, size, width) -> float:
    """A run's size, narrowed if the substituted face overruns its width.

    Measured against the run's own `w` rather than `w - 2*fit.PAD`: `w` is
    the extent the line really covered on the page, and it is what
    `tests/fidelity/metrics.py` scores an overflow against. A `Cell` used
    to shift the whole line right by `fit.PAD` on top of that; absolute
    mode now zeroes that padding for everything but a table grid
    (`emit.cell_padding`), so the ink starts at the run's own x and this
    width is the whole of the room it has.
    """
    if not width or not text.strip():
        return size
    return fit.fitted_size(text, family, style, size, width)


def _line_runs(lines, blocks, n) -> tuple[list[dict], list[str]]:
    built: list[dict] = []
    warnings: list[str] = []
    renderable = [line for line in lines
                  if (blocks.get(line.get("block")) or {}).get("role") != "table"]
    columns = _colon_columns(renderable)
    for line in renderable:
        _, top, _, height = geometry.to_rect(line["bbox"])
        shift = _colon_shift(line, columns)
        line_runs = line.get("runs") or []
        for index, run in enumerate(line_runs):
            text = run.get("text") or ""
            if not text.strip():
                continue
            words = run.get("words") or []
            if not words:
                warnings.append(f"page {n}: run without word geometry "
                                f"skipped: {text.strip()!r}")
                continue
            font = run.get("font") or {}
            family, style, warning = map_font(font)
            if warning:
                warnings.append(warning)
            size = round(float(font.get("size") or DEFAULT_SIZE), 2)
            pieces = _run_pieces(text, words, index, shift,
                                 _space_width(family, style, size),
                                 _next_run_x(line_runs, index),
                                 colors=word_colors(run, words),
                                 baselines=word_baselines(run, words))
            # `room` is the width this piece REALLY had on the page, in
            # the font the page used. `map_font` may have had to
            # substitute a core font for it, and the substitute's advance
            # widths are its own: the same string at the same size
            # measures wider, and `Cell` prints the excess over whatever
            # is drawn to the right instead of wrapping. The run is one
            # real source line, so wrapping it is not the answer either --
            # everything below it would have to re-flow. Narrow the face
            # just enough to put the line back inside the width it had.
            #
            # One size for the whole run, the SMALLEST its pieces allow.
            # A run dealt at its colon or at a column gap is still one
            # stretch of type the source set at one size, and must not
            # print its label a size away from its value or one column of
            # a legend a size away from the next; and every piece's room
            # is measured to where the piece beside it is pinned -- or,
            # for the run's last piece, to where the next RUN on the line
            # starts (`_next_run_x`, `_capped`) -- so a piece that would
            # overprint its neighbour shrinks instead of colliding with it.
            #
            # F5d TP-9: "one stretch of type" is one SOURCE line -- pieces
            # standing on their own baseline (`baselines`) are sized apart
            # from the rest of the run, so a signature line joined to a
            # table row keeps its own size.
            fitted: dict = {}
            for piece, _x0, _x1, room, _ink, _spans, own in pieces:
                fitted[own] = min(fitted.get(own, size), _run_size(piece, family, style, size, room))
            baseline = line.get("baseline")
            for piece, x0, x1, _room, ink, spans, own in pieces:
                if own is not None:
                    piece_baseline = own
                else:
                    piece_baseline = float(baseline) if baseline is not None else None
                op = {
                    "op": "run", "x": round(x0, 2), "y": top,
                    "w": round(x1 - x0, 2), "h": height, "text": piece,
                    # The piece's own type, not its room: `w` runs to the
                    # next piece; the spec target reads the gap from this.
                    # The PHP emitters never read it.
                    "ink_w": round(max(ink - x0, 0.0), 2),
                    "family": family, "style": style,
                    "size": fitted[own],
                    "color": font.get("color"), "align": "L",
                    # The source's own baseline, when the line sidecar
                    # recorded one. `emit.page_ops` stands the type on it
                    # instead of letting each library centre the text in
                    # the box its own way -- see `emit.run_lines`.
                    "baseline": (round(piece_baseline, 2)
                                 if piece_baseline is not None else None),
                }
                if isinstance(run.get("spasi"), (int, float)) and len(pieces) == 1:
                    # F5g: the source's letter spacing (pt) and the run's text with the
                    # letters of each spaced word joined again (ingest splits letter-
                    # spaced type into one-glyph words) -- read by the spec target only
                    # (`spec.text.teks`); the PHP emitters never read either.
                    op["spasi"] = float(run["spasi"])
                    op["spasi_text"] = spaced_text(text, words, op["spasi"], size)
                    op["spasi_size"] = spaced_size(op["spasi_text"], family, style, size,
                                                   op["spasi"], pieces[0][3],
                                                   ink=pieces[0][4] - pieces[0][1])
                if spans is not None:
                    # F4c: the piece's own colours, stretch by stretch --
                    # read by the spec target only (`spec.text.colour_of`,
                    # `spec.text._joined`); the PHP emitters never read it.
                    op["piece_color"] = spans
                built.append(op)
    return built, warnings


def word_colors(run, words) -> list | None:
    """The run's per-word colours (`lines.json` `colors`, F4c), or None.

    None -- the op then carries no `piece_color` and is exactly what it
    was before F4c -- for a run ingest wrote without them (a run of one
    colour) and for a list that is not parallel to `words`, which is a
    docpack written by some other rule: indexing it would colour the
    wrong words.
    """
    colors = run.get("colors")
    if not isinstance(colors, list) or len(colors) != len(words):
        return None
    return colors


def word_baselines(run, words) -> list | None:
    """The run's per-word baselines (`lines.json` `baselines`, F5d TP-9), or
    None -- for a run ingest wrote without them (every word on the line's
    baseline) and for a list not parallel to `words`, as `word_colors`."""
    baselines = run.get("baselines")
    if not isinstance(baselines, list) or len(baselines) != len(words):
        return None
    return baselines


BASELINE_CUT_PT = 1.0    # F5d: words whose own baselines differ by more are two source lines
SPACED_WORD_EM = 0.15    # F5g: a gap this much (x size) over the letter spacing parts two words


def spaced_size(text: str, family: str, style: str, size: float, spasi: float, room: float,
                ink: float | None = None) -> float:
    """F5g: the run's size for the spec target's spaced text -- the source size
    when the text plus its letter spacing fits the run's own ink (never more
    than `room`), else narrowed like `fit.fitted_size` (never under
    `fit.MIN_SCALE`). `size` is the SOURCE size the caller passes, not the
    run's fitted one (which was fitted to a space between every letter)."""
    if not text or not fit.measurable(text) or size <= 0:
        return size
    natural = fit.width(text, family, style, size)
    extra = len(text) * round(spasi, 1)     # Tc after every byte (the recipe keeps one decimal)
    if ink is not None:
        room = min(room, ink + round(spasi, 1))     # the ink has no trailing Tc; the engine counts one
    if natural + extra <= room + fit.TOLERANCE:
        return size
    scale = max((room - extra) / natural, fit.MIN_SCALE) if natural > 0 else 1.0
    return round(math.floor(size * min(scale, 1.0) * 100) / 100, 2)


def spaced_text(text: str, words: list, spasi: float, size: float) -> str:
    """F5g: a letter-spaced run's text with its one-glyph "words" joined back:
    tokens closer than `spasi` + SPACED_WORD_EM x size are one word. The text
    as it is when `words` is not parallel to its tokens."""
    tokens = text.strip().split(" ")
    if len(tokens) != len(words):
        return text.strip()
    out = tokens[0]
    for k in range(1, len(tokens)):
        gap = float(words[k][0]) - float(words[k - 1][1])
        out += ("" if gap <= spasi + SPACED_WORD_EM * size else " ") + tokens[k]
    return out


def colour_spans(tokens, colors) -> list[list]:
    """``[[text, colour], ...]``: `tokens` cut where their colour changes.

    `colors` is parallel to `tokens`. A word whose colour was not measured
    (None) joins the stretch before it, or -- at the start -- the one after
    it, so an unmeasured word never opens a stretch of its own; a piece
    with no measured word at all is one stretch of colour None. Colours
    are compared as ingest wrote them: nothing near-equal is merged.
    """
    stretches: list[list] = []
    leading: list[str] = []
    for token, colour in zip(tokens, colors):
        if colour is None:
            (stretches[-1][0] if stretches else leading).append(token)
        elif stretches and stretches[-1][1] == colour:
            stretches[-1][0].append(token)
        else:
            stretches.append([leading + [token], colour])
            leading = []
    if leading:
        stretches.append([leading, None])
    return [[" ".join(part), colour] for part, colour in stretches]


def _colon_columns(lines) -> list[dict]:
    """The page's colon columns, from the lines that actually get drawn.

    `convert.docx_layout.colon_columns` unchanged -- one rule for the
    whole project, the same way `common.py` reuses `infer_alignment` --
    fed only the renderable lines, because a colon inside a table cell is
    drawn by `table_ops` at its own grid geometry and has no business
    voting on where a prose block's column sits.
    """
    lines_by_block: dict[str, list[dict]] = {}
    for line in lines:
        lines_by_block.setdefault(line.get("block"), []).append(line)
    return colon_columns(lines_by_block)


def _colon_token(line):
    """``(run_index, token_index, x0, label_x1)`` of `line`'s label colon.

    The same rule `line_colon_x` states -- the first token beginning with
    a colon, and only when a non-empty token precedes it -- carried back
    to the run and token INDEX that `_run_pieces` has to cut at, plus the
    right edge of the label that precedes it.

    None rather than a skip when a run's `text` and `words` disagree:
    `line_colon_x` can skip such a run because it only reports a
    position, while an index into a run whose tokens and positions are
    not parallel would cut the line in the wrong place.
    """
    label_x1 = None
    for run_index, run in enumerate(line.get("runs") or []):
        tokens = (run.get("text") or "").split(" ")
        words = run.get("words") or []
        if len(tokens) != len(words):
            return None
        for token_index, token in enumerate(tokens):
            if token.startswith(":"):
                if label_x1 is None:
                    return None
                return (run_index, token_index,
                        float(words[token_index][0]), label_x1)
            if token:
                label_x1 = float(words[token_index][1])
    return None


def _colon_shift(line, columns):
    """``(run_index, token_index, delta)`` putting `line`'s colon on its
    column, or None to leave the line exactly as it is.

    None for every line that is not part of a real column: no colon, a
    colon that is the line's first token (no label, so no key/value row),
    a colon too far from every column, or a `colon_columns` that found no
    column at all. `colon_columns` has already dropped a cluster of one,
    so an ordinary sentence containing a colon is never touched.

    Also None when the column sits at or left of the label's own right
    edge. The correction is at most `KV_COLON_TOL`, so this is a guard
    against a pathological line rather than a common case, but pulling a
    colon back over the label it belongs to would be worse than leaving
    it where the source put it.
    """
    if not columns:
        return None
    x = line_colon_x(line)
    if x is None:
        return None
    column = min(columns, key=lambda c: abs(c["x"] - x))
    if abs(column["x"] - x) > KV_COLON_TOL:
        return None
    found = _colon_token(line)
    if found is None:
        return None
    run_index, token_index, token_x, label_x1 = found
    if abs(token_x - x) > 0.01 or column["x"] <= label_x1:
        return None
    return run_index, token_index, column["x"] - x


def _whole(text, words, limit=None):
    x0 = float(words[0][0])
    ink = float(words[-1][1])
    x1 = _capped(x0, ink, limit)
    return (text, x0, x1, round(x1 - x0, 2), ink, None, None)


def _capped(x0, edge, limit):
    """`edge`, cut back to where the next run on the line starts.

    A run's last piece ends at its own ink, which is the room it has ONLY
    when nothing is drawn after it on that line. `tes9` page 1's
    "Direktur,/Director," line is the case where something is: it arrives
    as two runs, "Director" inking 146.76-187.29 at size 9 and a "," at
    184.02-190.04 at size 10.5 -- a differently sized trailing mark the
    source glued 3.27pt INSIDE the word's own ink. Each run is measured
    and placed on its own, so "Director" claimed all 40.53pt of its ink
    while the comma was pinned at 184.02 regardless, and in template
    mode, where a row is a chain of `Cell`s and a cell's width is what
    walks the cursor to the next one, the comma was pushed to 187.29 --
    3.27pt right of where the page put it, with the gap left over showing.

    This is the rule `_run_pieces` already applies WITHIN a run (a piece's
    room runs to where the next piece is pinned, not to its own ink),
    reaching one level up to the run boundary. It only ever cuts: a limit
    at or beyond the edge is ordinary word-spaced text, where the next run
    genuinely starts after this one ends, and nothing is changed for it.
    A limit at or left of `x0` is left alone too -- runs that overlap that
    far are not a gap to close, and a piece cannot be given negative room.
    """
    if limit is None or not x0 < limit < edge:
        return edge
    return limit


def _next_run_x(runs, index) -> float | None:
    """Where the next run on this line starts, or None if there is none.

    Only the runs that are actually DRAWN count: a blank run and a run
    without word geometry are both skipped by `_line_runs`, so neither can
    be overprinted and neither may cut the run before it short.
    """
    for run in runs[index + 1:]:
        words = run.get("words") or []
        if not (run.get("text") or "").strip() or not words:
            continue
        try:
            return float(words[0][0])
        except (TypeError, ValueError, IndexError):
            return None
    return None


def _space_width(family, style, size) -> float:
    """One space of the face the page will really be drawn in, in points.

    The gap rule has to be stated in the SUBSTITUTED face's spaces, not
    the source's: it decides whether printing a gap as one space loses
    the layout, and the space that gets printed is this one. It is also
    the only space width available -- the embedded face is gone by the
    time `map_font` has answered -- and it errs the safe way, because a
    core font's space (0.278em in helvetica) is wider than the Calibri
    and Times the corpus sets these pages in.
    """
    if size <= 0:
        return 0.0
    return fit.width(" ", family, style, size)


def _gap_cuts(tokens, words, space) -> set[int]:
    """The token indices a deliberately wide gap starts a new piece at.

    Extraction writes ONE space between two words however far apart they
    were, so a line laid out as columns arrives as a sentence:
    `tes5` page 2's grade legend is recorded as "Nilai Huruf Bobot Nilai
    Level" over "A 4 Coba", three columns 35 to 66pt apart, and both
    generators printed it as one `Cell` -- one string, one space per gap
    -- which is the run-together "Nilai Huruf Bobot Nilai Level" the user
    reported. The positions that say otherwise are in the record; a piece
    with its own `Cell` at its own x is the only thing that can use them.

    `WIDE_GAP_FACTOR` spaces, the constant `convert.docx_layout` already
    calls a deliberate gap by (`expand_wide_gaps`, `run_lead_spaces`),
    measured here against `_space_width` rather than against the run's
    own MEDIAN gap: a legend row is half column gaps, so its median IS a
    column gap and no gap in it ever looks wide. A page's space width
    does not have that problem -- it is the same however the line is laid
    out.

    Never at an empty token: `text.split(" ")` yields one for every
    double space, its recorded box is degenerate, and a piece starting
    there would be placed by a position that measures nothing.
    """
    if space <= 0:
        return set()
    wide = space * WIDE_GAP_FACTOR
    return {index for index in range(1, len(tokens))
            if tokens[index]
            and float(words[index][0]) - float(words[index - 1][1]) >= wide}


def _value_cut(tokens, words, token_index, colon_x, space) -> int | None:
    """The token index `line`'s VALUE starts at, or None.

    The colon is pinned to its column, but a value left glued to it is
    still placed by the substituted face: `tes5` page 2 draws ": " 1.55pt
    narrower than the source did, so "Efektivitas" landed at 106.16 while
    the wrapped continuation the source set under it ("Lifeskill ...",
    its own line and so its own `Cell`) landed at 107.71. A value that
    starts its own piece is placed by the source's own measurement, and
    the two agree by construction -- which is the run-level form of the
    hanging indent `convert.docx_layout.hanging_value_lines` gives the
    same shape of block on the Word path.

    None when the value's x is simply not in the record -- a colon fused
    to its value (`_label_colon`'s ":A") carries one x, the colon's --
    and None when the colon would be left less than a space of room,
    since a piece narrower than its own glyph only makes `_run_size`
    shrink the whole run to fit it.
    """
    if tokens[token_index] != ":":
        return None
    for index in range(token_index + 1, len(tokens)):
        if not tokens[index]:
            continue
        return index if float(words[index][0]) - colon_x >= space else None
    return None


def _cut_points(tokens, words, index, shift, space):
    """``(cuts, pinned)`` for the run at `index`: where it is dealt, and
    the x any piece is moved to rather than drawn at its own."""
    cuts = _gap_cuts(tokens, words, space)
    pinned: dict[int, float] = {}
    if shift is None or index != shift[0]:
        return cuts, pinned
    _run_index, token_index, delta = shift
    cuts.add(token_index)
    colon_x = float(words[token_index][0]) + delta
    pinned[token_index] = colon_x
    value_index = _value_cut(tokens, words, token_index, colon_x, space)
    if value_index is not None:
        cuts.add(value_index)
    return cuts, pinned


def _run_pieces(text, words, index, shift, space, limit=None, colors=None, baselines=None):
    """``(text, x0, x1, room, ink_x1, spans, baseline)`` for each piece the run at `index` is drawn as.

    `baseline` (F5d TP-9) is the piece's own baseline, from `baselines` --
    the run's per-word baselines -- and None without them. The run is also
    cut wherever two neighbouring words stand more than BASELINE_CUT_PT
    apart: they are two source lines `_lines` joined, and a piece is drawn
    on one baseline. Without `baselines` nothing here changes.

    `spans` (F4c) is the piece's text cut where its words' colour changes
    (`colour_spans`), from `colors` -- the run's per-word colours, parallel
    to `words` -- and None without them. It changes no piece: the cuts
    below are the same with or without it, which is what keeps every
    PHP target byte-identical; only the spec target reads it.

    `ink_x1` is where the piece's own type ends (carried by its pin, like
    the last piece's edge): `x1` is the ROOM, which runs to the next
    piece. Nothing the PHP emitters read uses `ink_x1`; it is recorded on
    the op as `ink_w` for readers that need the real gap between pieces
    (the spec target's `text.chunks`).

    Both libraries draw a run as one `Cell` at an explicit `x`, so every
    position INSIDE it is surrendered to the substituted face's advance
    widths: `tes` page 1's seven biodata colons, one x in the source,
    came out at seven different x from 83.03 to 168.01, and `tes5` page
    2's three-column grade legend came out as one run of words. A piece
    with its own `Cell` is the only thing a position can be held by, so
    the run is dealt at every x the source put something at and could not
    otherwise keep: a colon column (`_colon_shift`), the value beside it
    (`_value_cut`) and a deliberately wide gap (`_gap_cuts`).

    Every piece is drawn at the x the SOURCE measured for it. Only the
    colon moves, by `_colon_shift`'s correction onto its column's median;
    a wrapped continuation line is a line of its own and so already a
    `Cell` of its own, so a value pinned at its own x lands under its
    continuation without either being told about the other.

    A piece's `room` runs to where the NEXT piece is pinned, not to its
    own ink -- that is the space it really has before it would overprint
    the piece beside it, it is what `tests/fidelity/metrics.py` scores it
    against, and in template mode it is the `Cell` width that walks the
    cursor to the next piece with no gap cell in between. The last piece
    keeps its own measured width, which is where the run ends -- unless
    `limit`, the x the next RUN on the line starts at, falls inside it,
    which is the same rule one level up. See `_capped`.
    """
    tokens = text.split(" ")
    if len(tokens) != len(words):
        # `_colon_shift` already refused a line with a run like this, so
        # the colon path is unreachable through it; keeping the run whole
        # rather than indexing anyway is the same answer `_colon_token`
        # gives, and the gap rule needs the same parallelism.
        return [_whole(text, words, limit)]

    cuts, pinned = _cut_points(tokens, words, index, shift, space)
    if baselines is not None:
        cuts |= {i for i in range(1, len(tokens))
                 if abs(float(baselines[i]) - float(baselines[i - 1])) > BASELINE_CUT_PT}
    # A cut at token 0 starts no new piece -- the run already starts
    # there -- but it can still PIN that piece, which is the case of a
    # colon that opens its run because the label ran out in the one
    # before it. Dropping the index without keeping the pin would leave
    # that colon off its column.
    starts = sorted({0} | {cut for cut in cuts if 0 < cut < len(tokens)})

    pieces = []
    for order, start in enumerate(starts):
        stop = starts[order + 1] if order + 1 < len(starts) else len(tokens)
        x0 = pinned.get(start, float(words[start][0]))
        ink = float(words[stop - 1][1]) + x0 - float(words[start][0])
        if order + 1 < len(starts):
            nxt = starts[order + 1]
            edge = pinned.get(nxt, float(words[nxt][0]))
        else:
            # The run's own end, carried by however far this piece was
            # pinned: a piece that is MOVED keeps the width it measured,
            # the same string over the same stretch of page. Reading the
            # unmoved ink edge here instead shrank `tes` page 1's pinned
            # colon from 2.60pt to 1.51pt -- under the 2.76pt the
            # substituted face needs for it -- and overprinted the value
            # beside it.
            #
            # This is the piece the NEXT run can cut short, because it is
            # the only one whose room is not already bounded by a piece of
            # its own run.
            edge = _capped(
                x0, float(words[stop - 1][1]) + x0 - float(words[start][0]),
                limit)
        spans = (colour_spans(tokens[start:stop], colors[start:stop])
                 if colors is not None else None)
        own = float(baselines[start]) if baselines is not None else None
        pieces.append((" ".join(tokens[start:stop]), x0, edge,
                       round(max(edge - x0, 0.0), 2), ink, spans, own))
    return pieces


def _block_runs(blocks, n) -> tuple[list[dict], list[str]]:
    """The degraded path: one op per newline-separated segment of a block.

    The block's measured height is divided evenly across its segments.
    That is an estimate, but it is a far better one than the old
    `min(bottom - top, size * 1.4)` single Cell, which put every line of
    a seven-line block on one baseline.

    A heading with no style keeps today's implicit bold. That guess is
    worth making where nothing better is recorded, and worth dropping on
    the preferred path where the run's real face is known.
    """
    renderable = [block for block in blocks if block.get("role") != "table"]
    if not renderable:
        # A page with no blocks is blank, not degraded.
        return [], []

    built: list[dict] = []
    warnings = [f"page {n}: no line geometry; emitted block-level"]
    for block in renderable:
        segments = (block.get("text") or "").split("\n")
        x, top, width, height = geometry.to_rect(block["bbox"])
        step = round(height / max(len(segments), 1), 2)
        font = block.get("font") or {}
        family, style, warning = map_font(font)
        if warning:
            warnings.append(warning)
        if block.get("role") == "heading" and not style:
            style = "B"
        for index, segment in enumerate(segments):
            if not segment.strip():
                continue
            built.append({
                "op": "run", "x": x, "y": round(top + index * step, 2),
                "w": width, "h": step, "text": segment,
                "family": family, "style": style,
                "size": _run_size(segment, family, style,
                                  round(float(font.get("size")
                                              or DEFAULT_SIZE), 2), width),
                "color": font.get("color"), "align": "L",
            })
    return built, warnings


# The 0.2mm hairline both libraries default to. pdfplumber reports a
# stroked line's width as 0 when the PDF sets none, and a 0 passed to
# SetLineWidth would draw the thinnest line the device can manage --
# device-dependent, so pin it instead.
HAIRLINE = 0.567


def graphic_ops(pack, n: int) -> tuple[list[dict], list[str]]:
    """One page's vector rules and boxes.

    `dir` is trusted when present and inferred from the aspect when not,
    matching `ingest.graphics.orientation`'s own rule: thin in height and
    wider than tall is horizontal.
    """
    data = pack.page_graphics(n)
    built: list[dict] = []

    for rule in data.get("rules") or []:
        x, y, width, height = geometry.to_rect(rule["bbox"])
        built.append({
            "op": "rule", "x": x, "y": y, "w": width, "h": height,
            "width": round(float(rule.get("width") or 0.0), 2),
            "dir": rule.get("dir") or ("h" if width >= height else "v"),
        })

    for box in data.get("boxes") or []:
        stroke, fill = bool(box.get("stroke")), box.get("fill")
        if not stroke and not fill:
            continue
        x, y, width, height = geometry.to_rect(box["bbox"])
        built.append({
            "op": "box", "x": x, "y": y, "w": width, "h": height,
            "width": round(float(box.get("width") or 0.0), 2),
            "stroke": stroke, "fill": fill,
        })

    return built, []


def image_ops(pack, n: int) -> tuple[list[dict], list[str]]:
    """One page's image placements.

    `name` is the file `write_image` wrote into the docpack's `images/`
    directory; `_cmd_codegen` copies that directory next to the generated
    .php so the emitted path resolves.
    """
    built: list[dict] = []
    warnings: list[str] = []
    for record in pack.page_images(n):
        if not record.get("bbox"):
            warnings.append(f"page {n}: image {record.get('name')} has no "
                            "recorded placement; skipped")
            continue
        x, y, width, height = geometry.to_rect(record["bbox"])
        built.append({"op": "image", "name": record["name"], "x": x, "y": y,
                      "w": width, "h": height})
    return built, warnings


# The pre-geometry fallback constants, kept verbatim from the original
# build so a pack without cell geometry generates exactly what it did
# before -- 515pt is A4 portrait's width between 40pt margins.
UNIFORM_TABLE_WIDTH = 515.0
UNIFORM_ROW_HEIGHT = 18.0
FALLBACK_CELL_FONT = ("helvetica", 10.0)

# A rule and the cell edge it draws are measured independently, so they
# agree to within about a point rather than exactly.
BORDER_TOL = 1.0
# Coordinates emitted into PHP are rounded to two decimal places.  A border
# only replaces a source rule when it lands on that same rounded axis and its
# segments cover the rule end-to-end; BORDER_TOL is intentionally looser for
# recognising imperfectly measured cell edges.
EMITTED_BORDER_TOL = 0.01


def table_ops(pack, entry: dict, rules: list[dict]) -> tuple[list[dict], list[str]]:
    """One table, as a single grid op.

    `rules` is the `op == "rule"` subset of this page's `graphic_ops`
    output -- exactly what `common._absolute_ops` passes -- not that
    return value whole; it still mixes in `"box"` ops, which have no
    `dir` and are not single edges. Passing the unfiltered list is a
    caller error. A cell edge with a rule along it is drawn as a `Cell`
    border, which is how the reference reports in `example_report/fpdf`
    draw their lattices and underlines.
    """
    rows = pack.table_rows(entry["id"])
    if not rows or not any(rows):
        return [], []

    cells = pack.table_cells(entry["id"])
    if not cells or not any(cell for row in cells for cell in row):
        built, warnings = _uniform_table(entry, rows)
    else:
        built, warnings = _measured_table(entry, rows, cells, rules)
    # The manifest entry's own identity, carried onto the op. Nothing in
    # `absolute` reads it; `common._side_by_side_bands` does, so that
    # template mode can honour the `adjacent` link ingest already
    # measured instead of re-deriving the same geometry a second way.
    for op in built:
        op["id"] = entry["id"]
        op["adjacent"] = entry.get("adjacent")
    return built, warnings


def _edges(values: list[float]) -> list[float]:
    """Sorted distinct grid lines from a flat list of cell boundaries.

    Two cells meeting at one printed rule report that rule's position
    independently, and the two measurements agree to about a point rather
    than exactly, so boundaries within `BORDER_TOL` are one edge. The same
    tolerance `_rule_covers` uses, for the same reason, rather than a
    second constant that could drift away from it.
    """
    edges: list[float] = []
    for value in sorted(values):
        if not edges or value - edges[-1] > BORDER_TOL:
            edges.append(round(value, 2))
    return edges


def _ragged_grid(cells, ncols: int):
    """The pre-reconstruction geometry, for cells that do not share edges.

    A column is as wide as its WIDEST measured cell and a row as tall as
    its tallest. That over-counts wherever a cell spans -- which is why
    `_grid` reconstructs from the edges when it can -- but it is the right
    answer for a stream table, whose bboxes are text extents rather than
    ruled cells and so have no shared edges to reconstruct from.

    Every cell reports a `[1, 1]` span here: without a reconstructed grid
    there is nothing for a span to be measured against.
    """
    widths = []
    for column in range(ncols):
        measured = [geometry.to_rect(cells[r][column]["bbox"])[2]
                    for r in range(len(cells))
                    if column < len(cells[r]) and cells[r][column]]
        widths.append(round(max(measured), 2) if measured
                      else round(UNIFORM_TABLE_WIDTH / ncols, 2))

    heights = []
    for row in cells:
        measured = [geometry.to_rect(cell["bbox"])[3] for cell in row if cell]
        heights.append(round(max(measured), 2) if measured
                       else UNIFORM_ROW_HEIGHT)

    first = next((cell for row in cells for cell in row if cell), None)
    x, y, _, _ = geometry.to_rect(first["bbox"])

    tops = []
    for index, row in enumerate(cells):
        measured = [geometry.to_rect(cell["bbox"])[1] for cell in row if cell]
        if measured:
            tops.append(round(min(measured), 2))
        elif index == 0:
            tops.append(round(y, 2))
        else:
            tops.append(round(tops[index - 1] + heights[index - 1], 2))

    spans = [[[0, 0] if not cell else [1, 1] for cell in row] for row in cells]
    return x, y, widths, heights, tops, spans


def _lattice_edges(cells, ncols: int) -> tuple[list[float], list[float]] | None:
    """The table's `(x_edges, y_edges)` when its cells share boundaries.

    None when they do not. Reconstruction is only meaningful for a
    lattice table, where every bbox is a ruled cell. A stream table's
    bboxes are text extents that stop wherever the text does, so two
    cells in one column end at different x and every such mismatch would
    become its own column. The declared shape is the check: `ncols`
    columns and `len(cells)` rows must come back out.

    Split out of `_grid` because `_cell_aligns` needs the same answer,
    and for the same underlying reason -- whether a cell's measured bbox
    is the box it will actually be drawn in. One test, so the two cannot
    disagree about a table.
    """
    xs = [value for row in cells for cell in row if cell
          for value in (cell["bbox"][0], cell["bbox"][2])]
    ys = [value for row in cells for cell in row if cell
          for value in (cell["bbox"][1], cell["bbox"][3])]
    x_edges, y_edges = _edges(xs), _edges(ys)
    if len(x_edges) - 1 != ncols or len(y_edges) - 1 < len(cells):
        return None
    # MORE y edges than recorded rows is still a lattice: a ruled row that
    # holds no text is not in the pack's rows at all (example3's right-hand
    # table prints an empty row between "JUMLAH" and its summary block),
    # but its rules are, so the cells above and below it report its two
    # edges. Demanding an exact count sent that table down the ragged
    # path, where a column is as wide as its widest cell -- and its
    # full-width summary cell made the first column the whole table.
    # `_grid` reads each row's own top from the edges, so a row the pack
    # skipped simply leaves its band unclaimed.
    return x_edges, y_edges


def _cell_aligns(cells, ncols: int) -> list[list[str]]:
    """Each cell's horizontal alignment, read from the source's own ink.

    `Cell` was emitted 'L' for every cell of every table, but the source
    documents centre nearly all of theirs: the column headings ("No",
    "SKS", "Nilai", "Huruf"...) and every short body value, leaving only
    the course-name column ("Mata Kuliah" / "Nama Matakuliah") ranged
    left, because it is prose. That is not a rule to hardcode -- "the
    widest column stays left" is a guess that misfires the first time a
    document puts a long column anywhere else -- so it is MEASURED,
    per cell, from where the ingest recorded the cell's text lines
    inside the cell's own box.

    `cell_alignment` is the convert pipeline's reader for exactly this
    question and is reused unchanged, the same way `common.py` reuses
    `infer_alignment`/`text_column`. It already handles what makes this
    hard on real PDFs: several lines are asked which edge they AGREE on,
    and a single line's margins are allowed to disagree in proportion to
    the slack they sit in, because centred ink is not exactly centred
    (`tes5`'s header is centred by its UNSPACED width and sits 1.4pt
    left of centre; `tes6`'s grade column is a constant 1.2pt off).

    A cell is not asked on its own where its column has ALREADY answered
    -- see `_column_aligns`. One cell's margins are genuinely ambiguous
    when its text nearly fills the box, and a column of them is not:
    `tes6`'s biodata grid puts "Nomor Pokok Mahasiswa" 12.73pt from its
    cell's left edge and 2.94pt from its right, which reads right-aligned
    and rendered 10pt right of the three labels it is stacked with, while
    all four of them start at exactly x=263.62.

    ONLY for a lattice table. A ragged table's cell bbox is a text
    extent, not the box the cell is drawn in -- `_ragged_grid` gives the
    column the WIDEST cell's width -- so a margin measured against it
    says nothing about where the text sits in the drawn column, and
    re-aligning inside that wider box would move text the source never
    moved. `tes4`, whose certificate body is read as one 20x6 stream
    table, is the case: its cells read left/centre/right from what are
    really line fragments. Those keep 'L', which is where they render
    today.
    """
    edges = _lattice_edges(cells, ncols)
    if edges is None:
        return [["left" for _ in row] for row in cells]
    x_edges = edges[0]
    by_column = _column_aligns(cells, x_edges)
    out = []
    for row in cells:
        row_out = []
        for column, cell in enumerate(row):
            if not cell:
                row_out.append("left")
            elif column in by_column and _in_column(cell, x_edges, column):
                row_out.append(by_column[column])
            else:
                row_out.append(
                    cell_alignment(cell.get("lines") or [], cell["bbox"]))
        out.append(row_out)
    return out


def _in_column(cell, x_edges: list[float], column: int) -> bool:
    """Whether this cell occupies exactly column `column` and no other.

    A cell that spans columns is drawn across their combined width, so
    its text sits at a different centre from the single-column cells
    below it and belongs to no column's consensus. `tes`'s "Nilai"
    heading, spanning "Huruf" and "Angka", is one.
    """
    return (column + 1 < len(x_edges)
            and abs(cell["bbox"][0] - x_edges[column]) <= BORDER_TOL
            and abs(cell["bbox"][2] - x_edges[column + 1]) <= BORDER_TOL)


def _column_aligns(cells, x_edges: list[float]) -> dict[int, str]:
    """The columns whose cells AGREE on an edge, and which edge it is.

    The column-level counterpart of `cell_alignment`'s several-lines
    branch, and the same rule for the same reason: cells of different
    widths stacked in one column can share their left edge, their centre
    or their right edge, but not two of them, so whichever one they do
    share is the alignment -- and it is evidence a single cell's own
    margins cannot provide. Sharing all three (equal widths) or none (a
    centred heading over a ranged-left body, which is most of this
    corpus's course-name columns) settles nothing, and those columns are
    left to `cell_alignment` cell by cell, where a heading reads centre
    and the prose under it reads left, which is what the sources print.

    A column of one cell is no agreement either: one extent trivially
    agrees with itself on all three edges.

    Keyed by column, absent where there is no single answer.
    """
    extents: dict[int, list[tuple[float, float]]] = {}
    for row in cells:
        for column, cell in enumerate(row):
            lines = (cell or {}).get("lines") or []
            if not lines or not _in_column(cell, x_edges, column):
                continue
            extents.setdefault(column, []).append(
                (min(line[0] for line in lines),
                 max(line[2] for line in lines)))

    answers: dict[int, str] = {}
    for column, spans in extents.items():
        if len(spans) < 2:
            continue
        spreads = {
            "left": max(lo for lo, _ in spans) - min(lo for lo, _ in spans),
            "center": (max((lo + hi) / 2.0 for lo, hi in spans)
                       - min((lo + hi) / 2.0 for lo, hi in spans)),
            "right": max(hi for _, hi in spans) - min(hi for _, hi in spans),
        }
        agreeing = [edge for edge, spread in spreads.items()
                    if spread <= CELL_LINE_AGREE_TOL]
        if len(agreeing) == 1:
            answers[column] = agreeing[0]
    return answers


def _grid(cells, ncols: int):
    """`(x, y, widths, heights, tops, spans)` -- the geometry the grid is
    drawn at, reconstructed from the cells' own boundaries.

    Widths and heights come from the DISTINCT edges, not from a per-column
    or per-row maximum. The maximum is wrong wherever a cell spans, because
    pdfplumber reports that cell's whole bbox at every index it covers, so
    summing the maxima counts the span once per column it crosses. On
    `dp_tes` page 1 -- 7 cells spanning columns and 32 spanning rows -- the
    maxima summed to 881.58pt of width against a 555.59pt printed table and
    346.52pt of height against 299.06pt, which put the right edge 326pt off
    the sheet and left five rows overprinting the row below. The distinct
    edges reproduce both printed extents exactly.

    `spans` carries each cell's `[colspan, rowspan]` so a spanning cell can
    be drawn at its real extent, with `[0, 0]` where another cell covers
    the position. A covered position is already `None` here and `''` in
    `table_rows`, but the op does not carry `cells`, so the generators need
    this to tell "empty cell" from "not a cell at all".

    A row with no measured cell keeps the previous behaviour: its top
    follows the row above, so `tops` is always exactly `len(cells)` long.
    """
    edges = _lattice_edges(cells, ncols)
    if edges is None:
        return _ragged_grid(cells, ncols)
    x_edges, y_edges = edges

    widths = [round(x_edges[i + 1] - x_edges[i], 2)
              for i in range(len(x_edges) - 1)]

    def _extent(edges: list[float], low: float, high: float) -> tuple[int, int]:
        """The half-open range of `edges` cells that `low`..`high` covers."""
        covered = [i for i in range(len(edges) - 1)
                   if low <= edges[i] + BORDER_TOL
                   and high >= edges[i + 1] - BORDER_TOL]
        return (covered[0], covered[-1] + 1) if covered else (0, 0)

    heights, tops, spans = [], [], []
    for index, row in enumerate(cells):
        measured = [cell for cell in row if cell]
        if measured:
            top = round(min(cell["bbox"][1] for cell in measured), 2)
            start, _ = _extent(y_edges, top, top)
            start = next((i for i in range(len(y_edges) - 1)
                          if abs(y_edges[i] - top) <= BORDER_TOL), start)
            tops.append(y_edges[start])
            heights.append(round(y_edges[start + 1] - y_edges[start], 2)
                           if start + 1 < len(y_edges) else UNIFORM_ROW_HEIGHT)
        elif index == 0:
            tops.append(round(y_edges[0], 2) if y_edges else 0.0)
            heights.append(UNIFORM_ROW_HEIGHT)
        else:
            tops.append(round(tops[index - 1] + heights[index - 1], 2))
            heights.append(UNIFORM_ROW_HEIGHT)

        row_spans = []
        for cell in row:
            if not cell:
                row_spans.append([0, 0])
                continue
            c0, c1 = _extent(x_edges, cell["bbox"][0], cell["bbox"][2])
            r0, r1 = _extent(y_edges, cell["bbox"][1], cell["bbox"][3])
            row_spans.append([max(1, c1 - c0), max(1, r1 - r0)])
        spans.append(row_spans)

    x = x_edges[0] if x_edges else 0.0
    y = tops[0] if tops else 0.0
    return x, y, widths, heights, tops, spans


def _cell_source_lines(record, text, family, style, size) -> list[str] | None:
    """The cell's lines as the source printed them, or None.

    One string per line record, its words spaced by their own geometry:
    a gap of `WIDE_GAP_FACTOR` spaces or more is written as that many
    spaces of the substitute face, so a key/value block set inside one
    cell (example3's summary cell: four "label : value" lines whose
    colons share an x) keeps its colon column to within a space.

    None -- and the caller re-wraps the CSV text as it always did --
    when the cell has no line records, or when the records' words are
    not the CSV's words. Line records and the lattice's cell
    assignment are two independent readings of one page; where they
    disagree, nothing here changes a cell's words.
    """
    records = (record or {}).get("line_records") or []
    if not records:
        return None
    space = _space_width(family, style, size)
    lines: list[str] = []
    for line in records:
        pieces: list[str] = []
        previous = None
        for run in line.get("runs") or []:
            run_text = run.get("text") or ""
            tokens = run_text.split()
            words = run.get("words") or []
            if len(tokens) != len(words):
                if pieces:
                    pieces.append(" ")
                pieces.append(run_text.strip())
                previous = None
                continue
            for token, (x0, x1) in zip(tokens, words):
                if pieces:
                    count = 1
                    if previous is not None and space > 0:
                        gap = float(x0) - previous
                        if gap >= space * WIDE_GAP_FACTOR:
                            count = max(1, round(gap / space))
                    pieces.append(" " * count)
                pieces.append(token)
                previous = float(x1)
        lines.append("".join(pieces).strip())
    if " ".join(lines).split() != (text or "").split():
        return None
    return lines


def _source_lines_fit(lines, family, style, size, room) -> bool:
    return all(fit.width(line, family, style, size) <= room + fit.TOLERANCE
               for line in lines if line)


def _row_parts(row, widths, height, row_spans, row_faces,
               row_records=None) -> int:
    """How many lines the row's neediest cell wants, and the row has room for.

    1 means "leave this row alone": either nothing in it wraps, or a span
    already crosses it -- `_fit_cells` has rows to work with there, and
    subdividing would have to re-measure every span over the new boundary.

    A line of type needs at least its own point size of vertical room --
    the em box -- so `height // size` is how many lines the row can hold.
    That is deliberately the loosest honest test: tes2's transcript rows
    are 22.68pt and set 8pt type over two lines, which is 1.42 times the
    size per line, and a stricter leading factor invented here would
    refuse exactly the rows this is for.
    """
    wanted, tallest = 1, 0.0
    limit = min(len(row), len(row_spans), len(row_faces))
    # A `[0, 0]` position is covered by SOME cell. Covered by a colspan
    # of this row's own -- example3's summary block is one cell over
    # all five columns -- it is this row's to subdivide; covered from a
    # row above, it is a span crossing this row, and the row is left.
    own = set()
    for column in range(limit):
        colspan, _rowspan = row_spans[column]
        for covered in range(column + 1, column + max(colspan, 1)):
            own.add(covered)
    for column in range(limit):
        colspan, rowspan = row_spans[column]
        if not colspan and column in own:
            continue
        if not colspan or rowspan != 1:
            return 1
        family, style, size = row_faces[column]
        tallest = max(tallest, size)
        text = row[column]
        if not text or not fit.measurable(text):
            continue
        room = sum(widths[column:column + colspan]) - 2 * fit.PAD
        # The source's own line count first: "Kode" over "Code" fits one
        # line of its column and so wanted nothing from `fit.wrap`, which
        # is how a two-line header printed as one. A source line that
        # does not fit the substitute face falls back to the re-wrap.
        record = row_records[column] if row_records and column < len(row_records) else None
        source = _cell_source_lines(record, text, family, style, size)
        if source and _source_lines_fit(source, family, style, size, room):
            wanted = max(wanted, len(source))
        else:
            wanted = max(wanted, len(fit.wrap(text, family, style, size, room)))
    if wanted < 2 or tallest <= 0:
        return 1
    return max(1, min(wanted, int(height // tallest)))


def _line_bands(row_records, parts, top, height, row_faces):
    """Sub-row offsets for a row set over `parts` lines, read from the
    lines themselves, or None for an even tiling. `parts + 1` offsets,
    or one more when the lines leave a whole line's room under them.

    The cell whose records hold exactly `parts` lines says where they
    are: each band is centred on its line, the seams halfway between
    neighbouring lines, the first band starting at the row's top and
    the last running to its bottom. That is what puts a four-line
    summary block at the TOP of its 69pt cell, where the source set it,
    instead of spreading its lines evenly down it.

    None when no cell has that many lines, or when a band would be
    shallower than the row's largest type -- a line needs its em, and
    TCPDF raises a shorter `Cell` to its own minimum, which would draw
    the band's border past the seam.
    """
    if not row_records:
        return None
    tallest = max((float(face[2]) for face in row_faces if face), default=0.0)
    for record in row_records:
        lines = [line.get("bbox") for line in (record or {}).get("line_records") or []]
        if len(lines) != parts or any(not box for box in lines):
            continue
        centres = sorted((float(box[1]) + float(box[3])) / 2 - top for box in lines)
        seams = [(centres[i] + centres[i + 1]) / 2 for i in range(parts - 1)]
        offsets = [0.0] + [round(seam, 2) for seam in seams]
        # The last line's band is as deep below its centre as above it,
        # and the rest of the row -- when a whole line's worth is left
        # -- is an EMPTY band of its own, so a four-line block at the
        # top of a 69pt cell (example3) ends where its last line does
        # instead of that line being centred in the 31pt left over.
        last_bottom = round(2 * centres[-1] - offsets[-1], 2)
        if parts > 1 and height - last_bottom >= tallest:
            offsets.append(last_bottom)
        offsets.append(height)
        bands = len(offsets) - 1
        # A band shallower than the type's em is deepened by moving its
        # seam into the band above -- the last line of example2's row 13
        # sits 7.7pt under its seam where its 8pt type needs 8 -- and
        # the row is tiled evenly when no seam can give that much.
        for i in range(bands - 1, 0, -1):
            short = tallest - (offsets[i + 1] - offsets[i])
            if short > 0:
                offsets[i] = round(offsets[i] - short, 2)
        if any(offsets[i + 1] - offsets[i] < tallest - fit.TOLERANCE
               for i in range(bands)):
            return None
        if offsets != sorted(offsets):
            return None
        return offsets
    return None


def _split_rows(rows, widths, heights, tops, spans, faces, borders, colors,
                aligns, records=None) -> set[int]:
    """Give a row the sub-rows its cells were really set over.

    `_fit_cells` re-distributes a wrapped cell down the rows it ALREADY
    spans -- the shape `dp_tes` hands it, where a two-line cell arrives as
    one rowspan-2 cell over a covered row. A plain lattice hands it
    nothing to work with: pdfplumber recovers one ruled row per printed
    row, so on `dp_tes2` "NILAI HURUF", "FPT21 03" and "DASAR-DASAR
    PERLINDUNGAN TANAMAN" -- each set over two lines inside one 22.68pt
    row -- arrive as plain rowspan-1 cells. The only answer left there is
    to shrink, and these need far more than `fit.MIN_SCALE` allows: 65
    cells still overprinted the column beside them by 528pt in total.

    So the rows that need them are given their sub-rows here, BEFORE
    `_fit_cells` runs. A row whose neediest cell wants N lines and whose
    own height has room for N becomes N sub-rows tiling exactly the same
    extent, with every cell in it a rowspan-N cell at the first sub-row.
    `_fit_cells` then does exactly what it already does and nothing new:
    the wrapped cells split down their span one line per sub-row, and a
    one-line cell keeps the whole span and is drawn at the row's full
    height, unchanged.

    Mutates all eight lists in place, by slice assignment, because
    `_measured_table` holds its own references to them. They are left
    untouched unless they all agree about the table's shape --
    `table_rows` and `table_cells` are two independent readings and a
    malformed pack can disagree.
    """
    if records is None:
        records = [None] * len(rows)
    lists = (rows, heights, tops, spans, faces, borders, colors, aligns,
             records)
    if len({len(each) for each in lists}) != 1:
        return set()

    # First pass: how many sub-rows each row becomes, and where its seams
    # are. A row is cut for its OWN cells' lines (`_row_parts`), or for
    # the lines of a cell spanning down INTO it that holds more lines
    # than rows -- example5's four boxed panels are one 447pt row each,
    # column-ruled and never row-ruled, and the left panel's 35 course
    # lines were handed nine rows and printed as one line. Such a cell's
    # lines are dealt to the rows they fall in, and each row is cut at
    # the midpoints between the lines it received (`_centre_bands`).
    # Offsets are cut from the row's own height and the last one is the
    # height itself, so the sub-rows tile the original extent exactly --
    # `tops[i] + heights[i] == tops[i + 1]` still holds, which is what
    # `metrics.row_overruns` scores.
    spanned = _spanned_line_centres(records, spans, tops, heights)
    offsets_of: list[list[float]] = []
    for index, row in enumerate(rows):
        height, top = heights[index], tops[index]
        centres = spanned.get(index)
        if centres:
            offsets = _centre_bands(centres, top, height)
        else:
            parts = _row_parts(row, widths, height, spans[index],
                               faces[index], records[index])
            offsets = None
            if parts >= 2:
                offsets = _line_bands(records[index], parts, top, height,
                                      faces[index])
                if offsets is None:
                    offsets = [round(height * part / parts, 2)
                               for part in range(parts)]
                    offsets.append(height)
        offsets_of.append(offsets if offsets and len(offsets) > 2
                          else [0.0, height])
    parts_of = [len(offsets) - 1 for offsets in offsets_of]

    synthetic: set[int] = set()
    out = tuple([] for _ in lists)
    for index, row in enumerate(rows):
        offsets, parts = offsets_of[index], parts_of[index]
        if parts < 2:
            # Unchanged, but a cell spanning rows that WERE cut has to
            # span their sub-rows too.
            for bucket, source in zip(out, lists):
                bucket.append(source[index])
            out[3][-1] = [[colspan, sum(parts_of[index:index + rowspan])]
                          if colspan and rowspan > 1 else [colspan, rowspan]
                          for colspan, rowspan in spans[index]]
            continue
        synthetic.add(len(out[0]))
        top = tops[index]
        for part in range(parts):
            first = part == 0
            out[0].append(list(row) if first else [""] * len(row))
            out[1].append(round(offsets[part + 1] - offsets[part], 2))
            out[2].append(round(top + offsets[part], 2))
            # A cell's span becomes the sum of its rows' parts: the whole
            # of this row's, and every row below that it covered.
            out[3].append([[colspan, sum(parts_of[index:index + max(rowspan, 1)])]
                           if first and colspan else [0, 0]
                           for colspan, rowspan in spans[index]])
            out[4].append([list(face) for face in faces[index]])
            out[5].append(list(borders[index]) if first
                          else [""] * len(borders[index]))
            out[6].append(list(colors[index]))
            # A sub-row is the same cells set over more lines, so every
            # one of them keeps the column's measured alignment -- like
            # the colours above, and unlike the borders, whose edges are
            # split between the first sub-row and the last.
            out[7].append(list(aligns[index]))
            # The cell records stay with the first sub-row, which is
            # where the cells themselves now are.
            out[8].append(records[index] if first
                          else [None] * len(records[index] or []))

    for target, source in zip(lists, out):
        target[:] = source
    return synthetic


def _spanned_line_centres(records, spans, tops, heights) -> dict[int, list[float]]:
    """`{row index: [line centre y, ...]}` for the rows a spanning cell
    with more line records than rows covers, each row receiving the
    centres of the lines that fall in its band. Empty for the ordinary
    table, whose spanning cells hold no more lines than rows."""
    out: dict[int, list[float]] = {}
    for index, row in enumerate(spans):
        for column, (colspan, rowspan) in enumerate(row):
            if not colspan or rowspan < 2:
                continue
            record = (records[index][column]
                      if records[index] and column < len(records[index]) else None)
            lines = [line.get("bbox") for line in (record or {}).get("line_records") or []]
            if len(lines) <= rowspan or any(not box for box in lines):
                continue
            for box in lines:
                centre = (float(box[1]) + float(box[3])) / 2
                last = min(index + rowspan, len(tops)) - 1
                for target in range(index, last + 1):
                    if (tops[target] <= centre < tops[target] + heights[target]
                            or target == last):
                        out.setdefault(target, []).append(centre)
                        break
    return out


# Two line centres closer than this are one band: a line of one column
# and a line of the next printed on the same baseline.
CENTRE_MERGE_PT = 1.0


def _centre_bands(centres, top, height) -> list[float]:
    """Sub-row offsets for a row cut at the midpoints between `centres`
    (absolute y), the first band from the row's top and the last to
    its bottom; `[0, height]` when there is only one distinct centre."""
    distinct: list[float] = []
    for centre in sorted(centres):
        if not distinct or centre - distinct[-1] > CENTRE_MERGE_PT:
            distinct.append(centre)
    if len(distinct) < 2:
        return [0.0, height]
    seams = [(distinct[i] + distinct[i + 1]) / 2 - top
             for i in range(len(distinct) - 1)]
    offsets = [0.0] + [round(seam, 2) for seam in seams]
    # A whole band's worth of room under the last line is an empty band
    # of its own, as `_line_bands` gives it.
    pitch = seams[-1] - (seams[-2] if len(seams) > 1 else 0.0)
    last_bottom = round((distinct[-1] - top) + pitch / 2, 2)
    if pitch > 0 and height - last_bottom >= pitch:
        offsets.append(last_bottom)
    offsets.append(height)
    if any(offsets[i + 1] <= offsets[i] for i in range(len(offsets) - 1)):
        return [0.0, height]
    return offsets


def _line_sub_rows(record, count, tops, heights, index, rowspan,
                   clearance=0.0):
    """Which sub-row of `index`'s span each of the record's `count` lines
    sits in, by the line's vertical centre, or None.

    None unless the record has exactly `count` line records, every one of
    them lands inside the span, and they land in strictly rising
    sub-rows -- the shape a cell printed over several lines has, and the
    only shape a placement can be read off. With a `clearance`, a centre
    within that many points of an INTERNAL boundary is no placement
    either: "No." centred over a two-line header sits exactly on the
    seam between its sub-rows, and belongs to neither.
    """
    lines = [line.get("bbox") for line in (record or {}).get("line_records") or []]
    if len(lines) != count or any(not box for box in lines):
        return None
    placed = []
    for box in lines:
        centre = (float(box[1]) + float(box[3])) / 2
        target = None
        # The band the centre lies in exactly, before one it lies within
        # `BORDER_TOL` of: a line whose centre is ON a seam (example5's
        # second course line, at the ruled edge of the panel beside it)
        # belongs to the band below the seam, and a tolerance applied
        # top-down handed it to the band above, where the first line
        # already was.
        for slack in (0.0, BORDER_TOL):
            for offset in range(rowspan):
                row = index + offset
                if row >= min(len(tops), len(heights)):
                    break
                low, high = tops[row], tops[row] + heights[row]
                if low - slack <= centre < high + slack:
                    if ((offset and centre < low + clearance)
                            or (offset < rowspan - 1 and centre > high - clearance)):
                        return None
                    target = offset
                    break
            if target is not None:
                break
        if target is None or (placed and target <= placed[-1]):
            return None
        placed.append(target)
    return placed


def _fit_cells(rows, widths, tops, spans, faces, borders, colors, aligns,
               heights=None, records=None, synthetic=frozenset()):
    """Make every cell's text fit the box its column and row give it.

    `Cell` never wraps, so a string wider than its column prints straight
    over the column beside it. Two shapes of answer, in this order:

    * **Split down the rows the cell already spans.** A cell the source
      printed over two lines arrives here as ONE rowspan-2 cell holding
      both lines' text -- the row beneath it is a covered `[0, 0]`
      position with nothing of its own to draw. So the wrapped lines are
      handed back to those rows as ordinary rowspan-1 cells, one line
      each. Nothing about the drawn result changes except where the text
      sits: the border codes are split with the text, `T` staying with
      the first line and `B` with the last, so the same four edges are
      stroked over the same total extent and no rule appears between the
      lines. Both generators then draw it with no change at all -- no
      `MultiCell`, no cursor arithmetic, and nothing that template mode's
      SetXY-free contract would forbid.
    * **Shrink to fit**, when there are no rows to split into -- a
      single-row cell, or a line that needs more lines than the cell has
      rows. `fit.MIN_SCALE` floors it.

    Between those two, a cell whose rowspan is at least 2 but whose FULL
    size wraps into more lines than that rowspan holds gets one more try:
    the same floor-shrink the single-line fallback would apply, re-wrapped.
    `dp_tes5`'s "Kode Matakuliah Code" header is the case this is for --
    at its recorded 9pt it wraps to 3 lines ("Kode" / "Matakuliah" /
    "Code") but only spans 2 rows, so without this it fell straight to a
    single squashed line that still overflowed its column at the floor
    (7.56pt measures 81.07pt in a 76.54pt box). Shrunk first, the same
    text wraps to exactly 2 lines ("Kode Matakuliah" / "Code") that split
    across the rows normally. If the shrink still does not get it under
    the rowspan, the single-line fallback below is unchanged.

    Mutates the per-cell lists in place; `rows` must already be a copy.
    `table_rows` and `table_cells` are two independent readings of one
    table and a malformed pack can disagree about the shape, so every
    index is checked rather than assumed.
    """
    for index, row in enumerate(rows):
        if index >= min(len(spans), len(tops), len(faces), len(borders)):
            break
        for column, text in enumerate(row):
            if column >= min(len(spans[index]), len(widths),
                             len(faces[index]), len(borders[index])):
                break
            colspan, rowspan = spans[index][column]
            if not colspan or not text or not fit.measurable(text):
                continue
            family, style, size = faces[index][column]
            room = sum(widths[column:column + colspan]) - 2 * fit.PAD
            rowspan = min(rowspan, len(tops) - index, len(rows) - index)
            while rowspan > 1 and len(rows[index + rowspan - 1]) <= column:
                rowspan -= 1
            record = (records[index][column]
                      if records and index < len(records)
                      and column < len(records[index]) else None)
            source = _cell_source_lines(record, text, family, style, size)
            if (source and 2 <= len(source) <= rowspan
                    and (_source_lines_fit(source, family, style, size, room)
                         or rowspan > 2)):
                # The source's own lines, where they fit: the break is
                # the source's and is kept as written, whether or not
                # the substitute face would have wrapped there. A cell
                # of three lines or more keeps them even when one does
                # not fit -- that one is narrowed on its own below --
                # because re-wrapping a column of 35 course lines
                # (example5) puts every line after the long one on the
                # wrong row.
                lines = source
            elif (source and len(source) == 1
                    and _source_lines_fit(source, family, style, size, room)):
                # One line, spaced as the source spaced it: a label and
                # its value 90pt apart in one unruled cell (example6's
                # "Jumlah Kredit Kumulatif" / "151") keep their distance
                # to within a space instead of closing up to one.
                text = source[0]
                rows[index][column] = text
                lines = [text]
            else:
                lines = fit.wrap(text, family, style, size, room)
            if (len(lines) == 1 and rowspan > 1 and index in synthetic
                    and heights is not None):
                # A one-line cell in a row that `_split_rows` subdivided:
                # the source set it on ONE of those lines, not centred
                # over the row. example2's "13" and its code stand on
                # the first line of a two-line row, beside the first
                # line of the course name that made the row two lines.
                placed = _line_sub_rows(record, 1, tops, heights, index,
                                        rowspan, clearance=0.25 * size)
                if placed and placed[0] < rowspan:
                    _place_cell_lines(rows, spans, faces, borders, colors,
                                      aligns, index, column, colspan,
                                      rowspan, [text], placed, size)
                continue
            if rowspan > 1 and len(lines) > rowspan:
                shrunk = fit.fitted_size(text, family, style, size, room)
                retry = fit.wrap(text, family, style, shrunk, room)
                if 2 <= len(retry) <= rowspan:
                    lines, size = retry, shrunk
            if len(lines) < 2 or len(lines) > rowspan:
                faces[index][column][2] = fit.fitted_size(
                    text, family, style, size, room)
                continue
            # Splitting found enough lines, but `fit.wrap` will not break
            # a single word: a word wider than `room` comes back as a line
            # of its own that still overflows, and the split path used to
            # take it at face value. tes2's KODE column is the instance --
            # "AGR42 01" wraps to exactly the two rows it spans, but
            # "AGR42" measures 26.23pt in 22.67pt of room, so the code was
            # drawn hard against the rule and into the MATA KULIAH column
            # beside it. Shrunk to the widest line, it measures 22.65.
            #
            # The line breaks are kept rather than re-wrapped: they are
            # the source's own, and they already fit the rowspan.
            placed = None
            line_aligns = None
            if lines is source and heights is not None:
                placed = _line_sub_rows(record, len(lines), tops, heights,
                                        index, rowspan)
                lines, line_aligns = _source_line_layout(
                    record, lines, family, style, size)
            # Fitted AFTER the layout: a left-set line carries the spaces
            # of its indent, and a line measured before them was fitted
            # to a width it no longer has -- example1's "Judul Skripsi :
            # RESPON ... PUPUK" ran through its right border by them.
            if lines is source or line_aligns is not None:
                # Each source line fitted on its own: one long line must
                # not shrink the thirty beside it.
                size = [fit.fitted_size(line, family, style, size, room)
                        for line in lines]
            else:
                widest = max(lines, key=lambda line: fit.width(line, family,
                                                               style, size))
                size = fit.fitted_size(widest, family, style, size, room)
            if placed is None:
                placed = list(range(len(lines)))
            _place_cell_lines(rows, spans, faces, borders, colors, aligns,
                              index, column, colspan, rowspan, lines, placed,
                              size, line_aligns)


def _source_line_layout(record, lines, family, style, size):
    """`(lines, aligns)` for a cell's source lines, each set where the
    source set it: centred when its margins agree, else against its
    nearer edge, with a left-set line indented by spaces of the
    substitute face when it stood clear of the cell's edge.

    A multi-line cell's ONE measured alignment cannot hold for lines
    that disagree -- example3's summary block sets four lines flush left
    and a continuation under the value column -- and `cell_alignment`
    answered "centre" for it, which is what nobody wrote. None for the
    aligns when the record's lines cannot be matched to `lines`, and the
    caller keeps the cell's alignment for all of them.
    """
    boxes = [line.get("bbox") for line in (record or {}).get("line_records") or []]
    cell = (record or {}).get("bbox")
    if not cell or len(boxes) != len(lines) or any(not box for box in boxes):
        return lines, None
    space = _space_width(family, style, size)
    tolerance = 1.5 + 0.1 * size
    out_lines, out_aligns = [], []
    for text, box in zip(lines, boxes):
        left = float(box[0]) - float(cell[0])
        right = float(cell[2]) - float(box[2])
        if abs(left - right) <= tolerance:
            out_aligns.append("center")
            out_lines.append(text)
        elif left <= right:
            out_aligns.append("left")
            indent = left - fit.PAD
            count = round(indent / space) if (space > 0 and indent >= space * WIDE_GAP_FACTOR) else 0
            out_lines.append(" " * count + text if text else text)
        else:
            out_aligns.append("right")
            out_lines.append(text)
    return out_lines, out_aligns


def _place_cell_lines(rows, spans, faces, borders, colors, aligns, index,
                      column, colspan, rowspan, lines, placed, size,
                      line_aligns=None):
    """Deal `lines` down the `rowspan` rows from `index`, line `i` into
    sub-row `placed[i]`, the rest of the span as empty cells.

    Every sub-row of the span becomes a rowspan-1 cell of its own, so the
    border codes are split with the text: `T` stays with the first
    sub-row and `B` with the last, whether or not those hold a line, and
    the same four edges are stroked over the same total extent with no
    rule between the lines. The last sub-row keeps whatever the span
    has left below the rows that exist, so a three-row cell dealt into
    two still stops at its own bottom edge.
    """
    family, style, _size = faces[index][column]
    border = borders[index][column]
    by_row = {offset: line for offset, line in zip(placed, lines)}
    align_by_row = ({offset: align for offset, align in zip(placed, line_aligns)}
                    if line_aligns else {})
    # `size` is one size for every line, or one per line.
    sizes = list(size) if isinstance(size, (list, tuple)) else [size] * len(lines)
    size_by_row = {offset: line_size for offset, line_size in zip(placed, sizes)}
    default_size = sizes[0] if sizes else size
    last_offset = rowspan - 1
    for offset in range(rowspan):
        target = index + offset
        if target >= len(rows) or column >= len(rows[target]):
            break
        rows[target][column] = by_row.get(offset, "")
        spans[target][column] = [colspan, 1]
        edges = border
        if offset:
            edges = edges.replace("T", "")
        if offset != last_offset:
            edges = edges.replace("B", "")
        borders[target][column] = edges
        faces[target][column] = [family, style,
                                 size_by_row.get(offset, default_size)]
        colors[target][column] = colors[index][column]
        aligns[target][column] = align_by_row.get(offset, aligns[index][column])


def _cell_cuts(cell, text, x_edges, space) -> list[tuple[int, float]]:
    """`(token index, edge x)` a wide cell is dealt at, in reading order.

    A cell that spans columns can hold a line the source laid out ACROSS
    those columns. tes3 page 2's summary rows are the instance: each is
    one full-width cell of the lattice -- the source draws no vertical
    rule under the course table -- holding "Jumlah Bobot Kredit (SKS)" at
    x=34.02 and ": 144" at x=201.26, 82pt of deliberate white between
    them. Emitted as one string from the cell's left edge, the three
    summary colons came out at 119.25, 110.59 and 132.27 against one
    column at 201.26 in the source.

    The rule is `_gap_cuts`' -- `WIDE_GAP_FACTOR` spaces of the
    SUBSTITUTED face -- plus one more condition that keeps this off every
    other spanning cell in the corpus: a GRID EDGE has to fall inside the
    gap. That is what says the white is the table's own column structure
    rather than wide word spacing, and it is also what gives the piece
    after the gap somewhere to be drawn: the edge is a boundary the grid
    already has, so dealing there adds no column and moves no other cell.

    The LAST edge in the gap, not the first: it is the one nearest the
    ink the source put after the gap, so the piece lands as close to its
    own x as the grid can put it. A centred caption spanning a whole
    table has no wide gap in it and is never dealt.
    """
    records = cell.get("line_records") or []
    if len(records) != 1:
        # A multi-line cell's lines can want different cuts, and a cut
        # is a cell boundary for the WHOLE cell. Left whole.
        return []
    runs = records[0].get("runs") or []
    if len(runs) != 1:
        return []
    words = runs[0].get("words") or []
    tokens = text.split(" ")
    # The same parallelism guard `_run_pieces` states: without it the
    # token and the box beside it are not the same piece of type.
    if len(tokens) != len(words) or len(tokens) < 2 or space <= 0:
        return []
    x0, x1 = cell["bbox"][0], cell["bbox"][2]
    inner = [edge for edge in x_edges if x0 + BORDER_TOL < edge < x1 - BORDER_TOL]
    if not inner:
        return []
    wide = space * WIDE_GAP_FACTOR
    cuts: list[tuple[int, float]] = []
    for index in range(1, len(tokens)):
        if not tokens[index]:
            continue
        low, high = float(words[index - 1][1]), float(words[index][0])
        if high - low < wide:
            continue
        inside = [edge for edge in inner if low <= edge <= high]
        if inside:
            cuts.append((index, max(inside)))
    return cuts


def _deal_cell(cell, text, cuts, x1):
    """One cell -> the `(column x, cell, text)` pieces `cuts` deals it into.

    Each piece is a cell in its own right, with its own box running to the
    next cut and its own words, so everything downstream reads it the way
    it reads any other cell: `_grid` gives it a colspan from its box,
    `_cell_border` asks the page's rules which of ITS edges were drawn --
    the inner ones were not, so the halves still draw one box between them
    -- and `_cell_aligns` measures where its own ink sits inside it.
    """
    records = cell["line_records"]
    run = records[0]["runs"][0]
    tokens, words = text.split(" "), run["words"]
    top, bottom = cell["bbox"][1], cell["bbox"][3]
    starts = [0] + [index for index, _edge in cuts]
    bounds = [cell["bbox"][0]] + [edge for _index, edge in cuts] + [x1]
    out = []
    for order, start in enumerate(starts):
        stop = starts[order + 1] if order + 1 < len(starts) else len(tokens)
        piece_text = " ".join(tokens[start:stop])
        box = [bounds[order], top, bounds[order + 1], bottom]
        piece_run = {**run, "text": piece_text, "words": words[start:stop]}
        if word_colors(run, words) is not None:
            # F4c: the per-word colours travel with their words, or the
            # dealt piece would read the whole run's list against its own.
            # A list not parallel to the words is dropped from both pieces.
            piece_run["colors"] = run["colors"][start:stop]
        else:
            piece_run.pop("colors", None)
        if word_baselines(run, words) is not None:
            piece_run["baselines"] = run["baselines"][start:stop]     # F5d, as `colors`
        else:
            piece_run.pop("baselines", None)
        out.append((bounds[order], {
            **cell, "bbox": box,
            "lines": [[float(words[start][0]), records[0]["bbox"][1],
                       float(words[stop - 1][1]), records[0]["bbox"][3]]],
            "line_records": [{"bbox": [float(words[start][0]),
                                       records[0]["bbox"][1],
                                       float(words[stop - 1][1]),
                                       records[0]["bbox"][3]],
                              "runs": [piece_run]}],
        }, piece_text))
    return out


def _deal_wide_cells(rows, cells, ncols):
    """`(rows, cells)` with every wide cell dealt at its own column gaps.

    Lattice tables only: the cut has to land on a real grid edge, and a
    stream table's "edges" are wherever its text happened to stop. The
    inputs are never mutated -- `rows` is the docpack's own table reading
    and `cells` is the pack's -- so a table with nothing to deal comes
    back as the same two objects it went in as.
    """
    edges = _lattice_edges(cells, ncols)
    if edges is None:
        return rows, cells
    x_edges, _y_edges = edges
    if len(x_edges) - 1 != ncols:
        return rows, cells

    dealt_rows, dealt_cells, changed = [], [], False
    for index, row in enumerate(cells):
        new_row = list(row)
        new_text = list(rows[index]) if index < len(rows) else [""] * ncols
        new_text += [""] * (ncols - len(new_text))
        for column, cell in enumerate(row):
            if not cell or column >= len(new_text):
                continue
            text = new_text[column]
            if not text:
                continue
            font = cell.get("font") or {}
            family, style, _warning = map_font(font)
            size = round(float(font.get("size") or FALLBACK_CELL_FONT[1]), 2)
            cuts = _cell_cuts(cell, text, x_edges, _space_width(family, style,
                                                                size))
            if not cuts:
                continue
            pieces = _deal_cell(cell, text, cuts, cell["bbox"][2])
            placed = []
            for bound, piece, piece_text in pieces:
                target = next((i for i in range(ncols)
                               if abs(x_edges[i] - bound) <= BORDER_TOL), None)
                # Every piece must land on a free column of its own, or
                # the deal would overwrite a cell that is really there.
                if target is None or (target != column and new_row[target]):
                    placed = []
                    break
                placed.append((target, piece, piece_text))
            if not placed:
                continue
            for target, piece, piece_text in placed:
                new_row[target] = piece
                new_text[target] = piece_text
            changed = True
        dealt_rows.append(new_text)
        dealt_cells.append(new_row)
    return (dealt_rows, dealt_cells) if changed else (rows, cells)


def _measured_table(entry, rows, cells, rules) -> tuple[list[dict], list[str]]:
    ncols = max((len(row) for row in cells), default=0) or len(rows[0])
    rows, cells = _deal_wide_cells(rows, cells, ncols)
    x, y, widths, heights, tops, spans = _grid(cells, ncols)
    # Copied before `_fit_cells` rewrites a wrapped cell's text into the
    # rows below it: `rows` is the docpack's own table reading, and the
    # pack is read by more than this.
    rows = [list(row) for row in rows]

    warnings: list[str] = []
    aligns = _cell_aligns(cells, ncols)
    faces, borders, colors = [], [], []
    for row in cells:
        row_default = next((cell["font"] for cell in row
                            if cell and cell.get("font")), {})
        face_row, border_row, color_row = [], [], []
        for cell in row:
            font = (cell or {}).get("font") or row_default or {}
            family, style, warning = map_font(font)
            if warning:
                warnings.append(warning)
            face_row.append([family, style,
                             round(float(font.get("size")
                                         or FALLBACK_CELL_FONT[1]), 2)])
            border_row.append(_cell_border(cell, rules) if cell else "")
            color_row.append(font.get("color"))
        faces.append(face_row)
        borders.append(border_row)
        colors.append(color_row)

    records = [list(row) for row in cells]
    synthetic = _split_rows(rows, widths, heights, tops, spans, faces,
                            borders, colors, aligns, records)
    _fit_cells(rows, widths, tops, spans, faces, borders, colors, aligns,
               heights, records, synthetic)

    return ([{"op": "table", "x": x, "y": y, "rows": rows, "widths": widths,
              "heights": heights, "fonts": faces, "borders": borders,
              "tops": tops, "colors": colors, "spans": spans,
              "aligns": aligns}],
            warnings)


def _uniform_table(entry, rows) -> tuple[list[dict], list[str]]:
    """Today's geometry-free behaviour, kept exactly, plus a warning.

    The only change is position: the grid starts at the manifest entry's
    own bbox rather than a hardcoded x=40 with no y, so it can sort into
    document position with everything else on the page.
    """
    ncols = len(rows[0])
    width = round(UNIFORM_TABLE_WIDTH / ncols, 2)
    bbox = entry.get("bbox") or [40.0, 0.0, 40.0 + UNIFORM_TABLE_WIDTH, 0.0]
    x, y, _, _ = geometry.to_rect(bbox)
    family, size = FALLBACK_CELL_FONT
    faces = [[[family, "B" if index == 0 else "", size] for _ in row]
             for index, row in enumerate(rows)]
    tops = [round(y + index * UNIFORM_ROW_HEIGHT, 2) for index in range(len(rows))]
    return ([{"op": "table", "x": x, "y": y, "rows": rows,
              "widths": [width] * ncols,
              "heights": [UNIFORM_ROW_HEIGHT] * len(rows),
              "fonts": faces,
              "borders": [["LTRB" for _ in row] for row in rows],
              "tops": tops,
              "colors": [[None for _ in row] for row in rows],
              # No cell geometry at all, so nothing to read an alignment
              # from -- the same "left" the generators emitted before
              # any of this was measured.
              "aligns": [["left" for _ in row] for row in rows]}],
            [f"table {entry['id']}: no cell geometry; emitted with "
             "uniform widths"])


def _cell_edges(cell) -> tuple[tuple[str, tuple[float, float, float, float]], ...]:
    """A cell's four ("L"/"T"/"R"/"B", segment) pairs, in that order.

    The single definition of a cell's edge geometry, used by `_cell_border`
    to ask which of the cell's edges have a rule along them. That answers
    which border CODES the cell carries; it does not say where the border
    is drawn, because `emit._table_lines` strokes it at the grid geometry
    `_grid` computes, not at the cell's bbox. `_emitted_borders` is what
    knows the difference, and `consumed_rules` suppresses against that --
    a rule suppressed without its edge being drawn is a line that vanishes
    from the output.

    Segments are `(ax, ay, bx, by)` in pdfplumber's top-down space, which
    is what `_rule_covers` expects.
    """
    x, y, width, height = geometry.to_rect(cell["bbox"])
    return (("L", (x, y, x, y + height)),
            ("T", (x, y, x + width, y)),
            ("R", (x + width, y, x + width, y + height)),
            ("B", (x, y + height, x + width, y + height)))


def _cell_border(cell, rules) -> str:
    """The subset of "LTRB" whose edges have a rule along them."""
    return "".join(code for code, segment in _cell_edges(cell)
                   if any(_rule_covers(rule, segment) for rule in rules))


def _emitted_borders(cells, rules) -> list[tuple[float, float, float, float]]:
    """Every segment a `Cell` border of this table will actually stroke.

    Two geometries are in play and they are not the same one. `_cell_border`
    reads a cell's own bbox edges to decide which of "LTRB" that cell
    carries; `emit._table_lines` then strokes those codes against the GRID
    -- column left at `x + sum(widths[:c])`, column right a whole
    `widths[c]` further on, row top at `tops[r]` and row bottom
    `heights[r]` below it -- where a width is the per-column MAXIMUM cell
    width. On `dp_tes` page 1 the two disagree by hundreds of points, so a
    rule can sit on a cell edge while no border is stroked anywhere near
    it. This yields the stroked segments, in `_rule_covers`' `(ax, ay, bx,
    by)` form, so `consumed_rules` can prove what is drawn end-to-end.

    A `None` cell draws no border (`_measured_table` records `""` for it)
    and contributes nothing.
    """
    # `table_ops`' own guard, repeated: a grid with no non-null cell has no
    # measured geometry, so it is drawn by `_uniform_table`, which never
    # consults `rules` and so redraws none of them.
    if not any(cell for row in cells for cell in row):
        return []
    x, _y, widths, heights, tops, spans = _grid(
        cells, max(len(row) for row in cells))

    edges = [x]
    for width in widths:
        edges.append(round(edges[-1] + width, 2))

    segments: list[tuple[float, float, float, float]] = []
    for index, row in enumerate(cells):
        for column, cell in enumerate(row):
            if not cell:
                continue
            # A spanning cell's border is stroked around its whole extent,
            # so the segment reaches to the far edge of the last column and
            # row it covers -- not one cell on.
            colspan, rowspan = spans[index][column]
            border = _cell_border(cell, rules)
            top = tops[index]
            last = min(index + rowspan - 1, len(tops) - 1)
            bottom = round(tops[last] + heights[last], 2)
            left = edges[column]
            right = edges[min(column + colspan, len(edges) - 1)]
            if "L" in border:
                segments.append((left, top, left, bottom))
            if "T" in border:
                segments.append((left, top, right, top))
            if "R" in border:
                segments.append((right, top, right, bottom))
            if "B" in border:
                segments.append((left, bottom, right, bottom))
    return segments


def consumed_rules(cells, rules: list[dict]) -> list[int]:
    """Indices into `rules` of every rule a border of this table redraws.

    Suppression has to be guarded on the segments that are STROKED, not the
    cell edge that was measured: `_cell_border` derives a cell's border
    codes from its own bbox, while `emit._table_lines` draws them at the
    grid `_grid` builds from per-column maximum widths and per-row
    `tops`/`heights`. `_emitted_borders` supplies those real segments, then
    `_segments_cover_rule` requires their co-linear union to cover the
    source rule end-to-end. Merely landing one short border on a long rule
    is not replacement, nor is drawing the border on a nearby axis.

    `common._absolute_ops` drops what is reported here from the page's op
    stream: emitting them as `Line` calls as well draws the lattice twice
    -- 35 of `dp_tes` page 1's 52 rules, and all 14 of `dp_tes3` page 1's.

    Indices, not the dicts: rule dicts are unhashable, and the caller
    removes by object identity, for which an index into the list it already
    holds is the direct answer.

    `cells` is `pack.table_cells(...)`'s return value -- `None` when the
    pack captured no cell geometry, and possibly holding `None` cells. Both
    yield `[]`, which is correct rather than merely safe: without cell
    geometry `table_ops` takes the `_uniform_table` path, which never
    consults `rules`, so nothing it emits would redraw a suppressed rule.
    """
    if not cells:
        return []
    segments = _emitted_borders(cells, rules)
    return [index for index, rule in enumerate(rules)
            if _segments_cover_rule(rule, segments)]


def table_owned_rules(cells, rules: list[dict]) -> list[int]:
    """Indices of rules that describe at least one measured table edge.

    This is deliberately broader than :func:`consumed_rules`.  A flowing
    template delegates its lattice to the generated table even when that
    table's normalized grid will stroke the edge at a slightly different
    coordinate.  Absolute output cannot make that trade-off and continues
    to require exact end-to-end replacement through ``consumed_rules``.
    """
    if not cells:
        return []
    edges = [segment for row in cells for cell in row if cell
             for _code, segment in _cell_edges(cell)]
    return [index for index, rule in enumerate(rules)
            if any(_rule_covers(rule, edge) for edge in edges)]


def _segments_cover_rule(rule, segments) -> bool:
    """Whether co-linear emitted segments replace all of ``rule``.

    ``_rule_covers`` answers the opposite question: whether a source rule is
    close and long enough to assign one cell-edge border code.  Suppression
    needs stronger evidence.  The border segments must be on the same rounded
    axis and their union must cover the source rule without gaps.
    """
    horizontal = rule["dir"] == "h"
    axis = rule["y"] if horizontal else rule["x"]
    start = rule["x"] if horizontal else rule["y"]
    length = rule["w"] if horizontal else rule["h"]
    end = start + length
    if end < start:
        start, end = end, start

    intervals = []
    for ax, ay, bx, by in segments:
        if horizontal:
            if ay != by or abs(ay - axis) > EMITTED_BORDER_TOL:
                continue
            intervals.append((min(ax, bx), max(ax, bx)))
        else:
            if ax != bx or abs(ax - axis) > EMITTED_BORDER_TOL:
                continue
            intervals.append((min(ay, by), max(ay, by)))

    covered = start
    for left, right in sorted(intervals):
        if right < covered - EMITTED_BORDER_TOL:
            continue
        if left > covered + EMITTED_BORDER_TOL:
            break
        covered = max(covered, right)
        if covered >= end - EMITTED_BORDER_TOL:
            return True
    return False


# How far short of a cell edge's END a rule may stop and still be that
# edge's border. Separate from `BORDER_TOL`, which places the rule ON the
# edge: two tables that share a seam (example3) each stop their rules
# 1.48pt inside the shared cell edge, so the right-hand table's code
# column had no top or bottom border of its own and its row separators
# ended short of its left border by that much.
COVER_TOL = 1.5


def _rule_covers(rule, segment) -> bool:
    ax, ay, bx, by = segment
    rx, ry, rw, rh = rule["x"], rule["y"], rule["w"], rule["h"]
    if rule["dir"] == "h":
        if ay != by:
            return False
        return (abs(ry - ay) <= BORDER_TOL
                and rx <= ax + COVER_TOL and rx + rw >= bx - COVER_TOL)
    if ax != bx:
        return False
    return (abs(rx - ax) <= BORDER_TOL
            and ry <= ay + COVER_TOL and ry + rh >= by - COVER_TOL)
