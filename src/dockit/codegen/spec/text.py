"""Run ops -> `teks` / `teks_ganda` elements.

The runs are codegen's own (`ops.run_ops` via `common.build_ir`): font
already mapped to a core face and narrowed to the width the source gave
it, baseline recorded, table text already left out. This module only
chooses the element and solves its box from the baseline.

`elements()` numbers its ids `p{page}_l{line}_r{run}` starting fresh
from 1 on every call -- it has no memory of a previous call. A caller
that invokes it more than once for the same page (the orchestrator,
Task 7, calling it once for page prose and again per table cell) must
pass a `page` value or otherwise namespace the ids itself, or ids from
different sources will collide.
"""

from ..fonts import map_font
from . import mk2, units

# Two runs of one source line closer than this (mm) are one stretch of
# type set in several styles -- "No. Seri Transkrip / Transcript Serial
# No. : 0000..." -- and become one `teks_ganda`. Wider is a column gap.
JOIN_GAP_MM = 1.5

# PdfSpecValidator::MAKS_DAFTAR: every list, `potongan` included.
MAX_POTONGAN = 200
SPASI_MAX_PT = 5.0      # PdfSpecValidator `spasi_huruf`: -2..5pt


def visible(run: dict) -> bool:
    """F0 report M7: drop specks under 2pt and white text."""
    return (float(run.get("size") or 0) >= units.MIN_TEXT_PT
            and not units.is_white(run.get("color"))
            and bool((run.get("text") or "").strip()))


def runs_from_line_record(record: dict, *, warnings: list[str]) -> list[dict]:
    """A table cell's `line_records` entry -> run dicts shaped like
    `ops.run_ops` output, so cell text goes through the same emitter.

    A run with no visible text (blank, or whitespace only) is left out --
    it would otherwise become an empty `teks` further down the pipeline.
    """
    x0, top, x1, bottom = (float(v) for v in record["bbox"])
    out = []
    for run in record.get("runs") or []:
        text = run.get("text") or ""
        if not text.strip():
            continue
        words = run.get("words") or [[x0, x1]]
        family, style, warning = map_font(run.get("font"))
        if warning:
            warnings.append(warning)
        size = float((run.get("font") or {}).get("size") or 9.0)
        for piece, span in _split_at_gaps(text, words, size):
            out.append({
                "op": "run", "x": float(span[0]), "y": top,
                "w": float(span[1]) - float(span[0]), "h": bottom - top,
                "text": piece, "family": family, "style": style,
                "size": size, "color": (run.get("font") or {}).get("color"),
                "baseline": record.get("baseline") or bottom - 0.2 * size,
            })
    return out


SPLIT_SPACES = 2.0       # C5: a word gap wider than this many spaces parts a label from its value
SPACE_EM = 0.278         # a space's width in the core faces, per point of size


def _split_at_gaps(text: str, words: list, size: float) -> list[tuple[str, tuple[float, float]]]:
    """F4b amendment C5: one cell line whose words are set apart by more than
    SPLIT_SPACES spaces ("Jumlah SKS        : 144") is several pieces, each
    at its own x -- never one `teks` that closes the gap."""
    tokens = text.split()
    if len(tokens) != len(words) or len(words) < 2:
        return [(text, (words[0][0], words[-1][1]))]
    limit = SPLIT_SPACES * SPACE_EM * size
    out, start = [], 0
    for k in range(1, len(words)):
        if float(words[k][0]) - float(words[k - 1][1]) > limit:
            out.append((" ".join(tokens[start:k]), (words[start][0], words[k - 1][1])))
            start = k
    out.append((" ".join(tokens[start:]), (words[start][0], words[-1][1])))
    return out


def lines_of(runs: list[dict]) -> list[list[dict]]:
    """Runs grouped by source line (same top and baseline), top to bottom,
    each line left to right."""
    lines: dict[tuple, list[dict]] = {}
    for run in runs:
        key = (round(run["y"], 1), round(run.get("baseline") or run["y"], 1))
        lines.setdefault(key, []).append(run)
    return [sorted(group, key=lambda r: r["x"])
            for _, group in sorted(lines.items())]


def ink(run: dict) -> float:
    """Where a run's own type ends, as a width from its x. The template
    IR's `w` is the ROOM up to the next piece on the line (`ops._run_pieces`);
    `ink_w` is the type itself. A run without it (a table cell's line
    record, a hand-built run) has only its ink as `w` anyway."""
    return float(run.get("ink_w", run["w"]))


def chunks(line: list[dict]) -> list[list[dict]]:
    """One line cut at its column gaps -- measured ink to ink, since room
    to the next piece leaves no gap to measure."""
    out: list[list[dict]] = []
    for run in line:
        if out and units.mm(run["x"] - (out[-1][-1]["x"] + ink(out[-1][-1])), 2) < JOIN_GAP_MM:
            out[-1].append(run)
        else:
            out.append([run])
    return out


def _baseline(run: dict) -> float:
    return run.get("baseline") or run["y"] + 0.8 * run["h"]


def colour_of(run: dict):
    """A run's colour: its own, measured word by word, when every word of
    it shares one (`piece_color`, F4c -- `ops._run_pieces`). A run whose
    words change colour has no single colour (`_joined` draws it stretch
    by stretch); a caller that needs one gets the colour of the span with
    the most characters, the first on a tie. With no measured span colour
    it is the run colour ingest measured as the dominant one."""
    spans = run.get("piece_color")
    if spans:
        weight: dict = {}
        order: list = []
        for text, colour in spans:
            if colour is None:
                continue
            if colour not in weight:
                weight[colour] = 0
                order.append(colour)
            weight[colour] += len(text)
        if order:
            return max(order, key=lambda c: weight[c])
    return run.get("color")


def _stretches(run: dict) -> list[tuple[str, object]]:
    """A run's text as ``(text, colour)`` stretches: the `piece_color`
    stretches when its words change colour, else the whole (stripped) text
    in `colour_of`. A stretch with no measured colour takes the run's."""
    spans = run.get("piece_color")
    if not spans or len(spans) < 2:
        return [(run["text"].strip(), colour_of(run))]
    merged: list[tuple[str, object]] = []
    for text, colour in spans:
        colour = colour if colour is not None else run.get("color")
        if merged and mk2.is_black(merged[-1][1]) and mk2.is_black(colour):
            # black and near-black look alike: one stretch, so the line stays one `teks`
            merged[-1] = (merged[-1][0] + " " + text, merged[-1][1])
        else:
            merged.append((text, colour))
    return merged


def teks(run: dict, *, align: str = "L", ident: str | None = None,
         warnings: list[str]) -> dict:
    """One run -> `teks`, its Cell box solved from the source baseline."""
    # F5g: a letter-spaced run prints its joined words (`ops.spaced_text`) with Tc,
    # at the size that text fits at (`ops.spaced_size`)
    spaced = run.get("spasi_text") if run.get("spasi") else None
    size = run.get("spasi_size", run["size"]) if spaced else run["size"]
    face, warning = units.font(run["family"], run["style"], size)
    if warning:
        warnings.append(warning)
    text, warning = units.literal((spaced or run["text"]).strip())
    if warning:
        warnings.append(warning)
    h = units.text_height(size)
    element = {"tipe": "teks"}
    if ident:
        element["id"] = ident
    label = ident or "teks"
    x = units.mm(run["x"]) - units.CMARGIN_MM
    if x < 0.0:
        warnings.append(f"{label}: x {x}mm -> 0.0mm (off the left edge)")
        x = 0.0
    y = units.cell_top(_baseline(run), h, size)
    if y < 0.0:
        warnings.append(f"{label}: y {y}mm -> 0.0mm (off the top edge)")
        y = 0.0
    element.update({
        "x": x, "y": y,
        "w": max(units.mm(ink(run)) + 2 * units.CMARGIN_MM, 0.1),
        "h": h, "font": face,
    })
    if align != "L":
        element["align"] = align
    if run.get("spasi"):
        # F5g: letter spacing as the engine's Tc (pt, recipe v2; PdfSpecValidator -2..5)
        spacing = round(float(run["spasi"]), 1)
        if spacing > SPASI_MAX_PT:
            # more than the engine takes is not letter spacing but a wide gap: no field
            warnings.append(f"{label}: spasi huruf {spacing}pt melebihi batas {SPASI_MAX_PT}pt; dibuang")
        elif "U" in str(face[1]).upper():
            # the engine rejects spasi_huruf together with an underlined style
            warnings.append(f"{label}: spasi huruf {spacing}pt dibuang (gaya {face[1]} bergaris bawah)")
        else:
            element["spasi_huruf"] = spacing
    tint = units.colour(colour_of(run))
    if tint:
        element["warna"] = tint
    element["isi"] = text
    return element


def _joined(chunk: list[dict]) -> list[tuple[str, dict]]:
    """A chunk's pieces, each with the space the source left after it,
    adjacent pieces of one face merged. A run whose words change colour
    (F4c) is cut into its colour stretches first, each stretch followed by
    the one space the source set between its words; `meta["color"]` is the
    piece's colour as measured (before `units.colour`)."""
    pieces: list[tuple[str, dict]] = []
    for index, run in enumerate(chunk):
        trail = ""
        if index + 1 < len(chunk):
            gap = chunk[index + 1]["x"] - (run["x"] + ink(run))
            if gap > 0.15 * float(run["size"]):
                trail = " "
        stretches = _stretches(run)
        for k, (text, colour) in enumerate(stretches):
            text += " " if k + 1 < len(stretches) else trail
            face = (run["family"], run["style"], round(float(run["size"]), 1),
                    units.colour(colour))
            if pieces and pieces[-1][1]["face"] == face:
                pieces[-1] = (pieces[-1][0] + text, pieces[-1][1])
            else:
                pieces.append((text, {"face": face, "run": run, "color": colour}))
    return pieces


def chunk_element(chunk: list[dict], *, align: str, ident: str,
                  warnings: list[str]) -> dict:
    """One chunk -> `teks` (one face) or `teks_ganda` (several)."""
    pieces = _joined(chunk)
    first, last = chunk[0], chunk[-1]
    if len(pieces) == 1:
        extent = last["x"] + ink(last) - first["x"]
        run = dict(first, w=extent, ink_w=extent, text=pieces[0][0],
                   color=pieces[0][1]["color"], piece_color=None)
        if len(chunk) > 1:
            run.pop("spasi", None)      # F5g: one run's letter spacing is not the joined chunk's
        return teks(run, align=align, ident=ident, warnings=warnings)

    size = max(float(run["size"]) for run in chunk)
    h = units.text_height(size)
    potongan = []
    for text, meta in pieces:
        family, style, piece_size, tint = meta["face"]
        face, warning = units.font(family, style, piece_size)
        if warning:
            warnings.append(warning)
        literal, warning = units.literal(text)
        if warning:
            warnings.append(warning)
        piece = {"isi": literal, "font": face}
        if tint:
            piece["warna"] = tint
        potongan.append(piece)
    element = {
        "tipe": "teks_ganda", "id": ident,
        "x": max(units.mm(first["x"]) - units.CMARGIN_MM, 0.0),
        "y": max(units.cell_top(_baseline(first), h, size), 0.0),
        "h": h,
    }
    if align == "C":
        # SKEMA: `w` is required for a centred teks_ganda -- it is the
        # box the engine centres the pieces' total width in.
        element["w"] = max(units.mm(last["x"] + ink(last) - first["x"])
                           + 2 * units.CMARGIN_MM, 0.1)
        element["align"] = "C"
    elif align == "R":
        # SKEMA: `teks_ganda` only supports L/C -- R silently draws as L,
        # so the degradation has to be said out loud instead.
        warnings.append(f"{ident}: teks_ganda align R -> L (recipe v1 has no R)")
    element["potongan"] = potongan
    return element


def chunk_elements(chunk: list[dict], *, align: str, ident: str,
                   warnings: list[str]) -> list[dict]:
    """`chunk_element`, held to the validator's 200-item list limit: a
    chunk of more than `MAX_POTONGAN` pieces is cut, at a piece's first
    run, into several `teks_ganda` on the same baseline, each starting
    at its own first run's x (ids `ident`, `ident_2`, ...)."""
    pieces = _joined(chunk)
    if len(pieces) <= MAX_POTONGAN:
        return [chunk_element(chunk, align=align, ident=ident, warnings=warnings)]
    starts = [next(i for i, run in enumerate(chunk) if run is meta["run"])
              for _, meta in pieces[::MAX_POTONGAN]]
    parts = [chunk[a:b] for a, b in zip(starts, starts[1:] + [len(chunk)])]
    warnings.append(f"{ident}: {len(pieces)} potongan, dipecah menjadi {len(parts)} "
                    f"teks_ganda (recipe v1 list limit {MAX_POTONGAN})")
    return [chunk_element(part, align=align, ident=ident if k == 0 else f"{ident}_{k + 1}",
                          warnings=warnings) for k, part in enumerate(parts)]


def elements(runs: list[dict], *, page: int, align_of,
             warnings: list[str]) -> list[dict]:
    """A list of runs -> recipe elements, one per chunk, ids `p{page}_l{line}_r{run}`.

    `align_of(run)` returns codegen's inferred row alignment for a run
    ("left"/"center"/"right"/"justify"), or None.
    """
    out = []
    for line_index, line in enumerate(lines_of([r for r in runs if visible(r)]), 1):
        run_index = 1
        for chunk in chunks(line):
            ident = f"p{page}_l{line_index}_r{run_index}"
            align = units.align(align_of(chunk[0]), warnings)
            if len(line) > 1 and align == "C" and len(chunks(line)) > 1:
                # A centred ROW of several columns is centred as a whole;
                # each column piece keeps its own measured x instead.
                align = "L"
            out += chunk_elements(chunk, align=align, ident=ident, warnings=warnings)
            run_index += len(chunk)
    return out
