"""docpack -> a drawing IR both PHP generators consume.

Both generators emit in points, matching pdfplumber's coordinate space --
`bbox` is `[x0, top, x1, bottom]` measured from the page top -- so a
block's bounding box transfers into `SetXY`/`Cell` calls with no
conversion.

Two modes, two op vocabularies:

`flow` emits one `text` op per block, in block order, with no
coordinates, and the generators turn each into a `MultiCell` that the
library wraps and paginates itself. It is the starting point for a
hand-edited template, and its output is deliberately frozen.

`absolute` emits placed ops -- `run`, `rule`, `box`, `image`, `table` --
built by `ops.py` from the per-line, graphics, image and per-cell table
sidecars, ordered by `geometry.order_ops` into a background layer and a
content layer. It is the mode `--verify` measures.

Nothing here raises except `BAD_INPUT` on an unknown mode. Every
shortfall in the docpack -- a missing sidecar, an unmapped font, a page
with no recorded size -- becomes a string in `ir["warnings"]`, which
`_cmd_codegen` puts on the receipt. `codegen` always has to leave a
runnable .php behind.
"""

from ..errors import DockitError
from . import geometry, ops, rows
from ..convert.docx_layout import ALIGN_TOL, infer_alignment, text_column
from .fonts import map_font

MODES = ("flow", "absolute", "template")
DEFAULT_SIZE = ops.DEFAULT_SIZE


def build_ir(pack, *, pages=None, mode: str = "flow") -> dict:
    if mode not in MODES:
        raise DockitError("BAD_INPUT", f"unknown codegen mode: {mode}",
                          hint=f"use one of {', '.join(MODES)}")

    manifest = pack.manifest()
    wanted = set(pages) if pages else {p["n"] for p in manifest["pages_index"]}
    tables_by_page: dict[int, list[dict]] = {}
    for entry in manifest.get("tables", []):
        tables_by_page.setdefault(entry["page"], []).append(entry)

    warnings: list[str] = []
    out_pages = []
    for page in manifest["pages_index"]:
        if page["n"] not in wanted:
            continue
        orient, width, height, warning = geometry.page_setup(page)
        if warning:
            warnings.append(warning)

        if mode == "flow":
            page_ops, page_warnings = _flow_ops(
                pack, page["n"], tables_by_page.get(page["n"], []))
        else:
            page_ops, page_warnings = _absolute_ops(
                pack, page["n"], tables_by_page.get(page["n"], []))
        warnings.extend(page_warnings)

        entry = {"n": page["n"], "width": width, "height": height,
                 "orient": orient, "ops": page_ops}
        if mode == "template":
            entry["rows"] = _template_rows(pack, page["n"], page_ops)
            warnings.extend(_dropped_op_warnings(page["n"], page_ops))
        out_pages.append(entry)

    if mode == "template":
        warnings.extend(_margin_drift_warnings(out_pages))

    return {"unit": "pt", "mode": mode, "pages": out_pages,
            "source": manifest["source"], "warnings": _dedupe(warnings)}


def _absolute_ops(pack, n, entries) -> tuple[list[dict], list[str]]:
    """One page's placed ops, with each table's own rules drawn once.

    A rule that some emitted table takes as a cell border is removed from
    the stream: `emit.page_ops` would otherwise draw it as a `Line` and the
    `Cell` border would draw it again. Absolute and template mode both
    arrive here -- `build_ir` routes every non-`flow` mode through this
    function -- so the two modes cannot disagree about who owns a rule.
    `flow` never calls this and never emitted a rule.
    """
    warnings: list[str] = []
    built: list[dict] = []
    for builder in (ops.graphic_ops, ops.run_ops, ops.image_ops):
        page_ops, page_warnings = builder(pack, n)
        built.extend(page_ops)
        warnings.extend(page_warnings)

    rules = [op for op in built if op["op"] == "rule"]
    has_stub = any(block.get("role") == "table" for block in pack.page_blocks(n))
    emitted_text = any(op["op"] == "run" for op in built)
    skip_tables = emitted_text and not has_stub
    consumed: set[int] = set()
    for entry in entries:
        suspect = entry.get("suspect")
        # The two reasons a table gets skipped are independent and both
        # get their own warning when they apply, rather than one hiding
        # the other -- a stream table can be BOTH stub-less (its content
        # never gets excluded from prose; see ingest/__init__.py) AND
        # flagged suspect, and a reader of the receipt needs to see the
        # real reason (suspect), not just that the no-stub rule also
        # happened to fire.
        #
        # Only `low_token_reality` justifies withholding the grid: it
        # means the cells are not page words at all (see
        # ingest/tables.py). `duplicate_header` is a different, milder
        # claim -- "this may be two tables merged into one" -- and the
        # table is still real, ruled content that a reader can go check;
        # gating on any truthy `suspect` would delete it. Named
        # explicitly (rather than "any suspect") so a third reason added
        # later does not silently start suppressing tables too.
        skip = False
        if skip_tables:
            warnings.append(
                f"table {entry['id']}: text is already in the page text stream "
                "(no table stub block); table skipped to avoid duplication")
            skip = True
        if suspect == "low_token_reality":
            warnings.append(
                f"table {entry['id']}: flagged suspect ({suspect}); table "
                "skipped to avoid drawing a garbage grid over prose")
            skip = True
        if skip:
            continue
        table, table_warnings = ops.table_ops(pack, entry, rules)
        built.extend(table)
        warnings.extend(table_warnings)
        if not table:
            continue
        # Collected AFTER the skip checks, and per emitted table: a table
        # nobody draws leaves its rules to be drawn as rules, or the lines
        # disappear from the page entirely.
        #
        # The guard above keys on an emitted table op, not on the skip
        # flags, because there is a THIRD non-emission path they do not
        # cover: `ops.table_ops` returns ([], []) when `table_rows` is
        # empty or all-blank. Do not replace it with `if skip: continue`
        # -- that reads as redundant and is not.
        taken = ops.consumed_rules(pack.table_cells(entry["id"]), rules)
        if taken:
            consumed.update(taken)
            warnings.append(
                f"table {entry['id']}: {len(taken)} rule"
                f"{'' if len(taken) == 1 else 's'} drawn as cell borders; "
                "not emitted separately")

    # By object identity, not by value: `graphic_ops` builds each rule dict
    # once per page and hands those same objects to `table_ops`, while two
    # rules on one page can be geometrically identical -- dropping by value
    # would take a rule no table draws along with the one it does.
    if consumed:
        owned = {id(rules[index]) for index in consumed}
        built = [op for op in built if id(op) not in owned]

    return geometry.order_ops(built), warnings


def _flow_ops(pack, n, entries) -> tuple[list[dict], list[str]]:
    """The frozen pre-fidelity op stream, block-level and unordered.

    Kept byte-for-byte compatible: one `text` op per non-table block with
    `x`/`y` of None, then one `table` op per table, in manifest order. The
    only change is that a font fallback now surfaces as a warning instead
    of being discarded.
    """
    built: list[dict] = []
    warnings: list[str] = []
    for block in pack.page_blocks(n):
        if block["role"] == "table" or not block["text"].strip():
            continue
        family, style, warning = map_font(block["font"])
        if warning:
            warnings.append(warning)
        size = block["font"]["size"] or DEFAULT_SIZE
        if block["role"] == "heading" and not style:
            style = "B"
        _, top, _, _ = geometry.to_rect(block["bbox"])
        bottom = float(block["bbox"][3])
        built.append({
            "op": "text", "x": None, "y": None, "w": 0,
            "h": round(min(bottom - top, size * 1.4), 2),
            "text": block["text"], "family": family, "style": style,
            "size": round(size, 2), "role": block["role"],
        })

    for entry in entries:
        rows = pack.table_rows(entry["id"])
        if not rows:
            continue
        width = ops.UNIFORM_TABLE_WIDTH / len(rows[0])
        built.append({"op": "table", "x": None, "y": None, "rows": rows,
                      "widths": [round(width, 2)] * len(rows[0])})
    return built, warnings


def _template_rows(pack, n, page_ops) -> list[dict]:
    """The page's runs as aligned visual rows.

    Alignment is inferred per BLOCK, because a block is the unit that has
    enough lines for the inference to mean anything, and then applied to the
    rows those lines fall in. `infer_alignment` and `text_column` are
    imported from the docx converter unchanged -- one alignment rule for the
    whole project, and the Word path must stay untouched.

    `infer_alignment` no longer takes `page_center`: it deliberately tests a
    line only against its own COLUMN's margins, never the physical page.
    On ijazah1 that column is `[71.04, 877.81]` -- centre ~474.4 -- while
    the page itself centres at 467.76, a gap wide enough on its own to fail
    every masthead block's margin check. Recovering a page-centred verdict
    is therefore done locally, with `rows.resolve_center`, which only ever
    promotes a block `infer_alignment` called "left"; a "center", "right"
    or "justify" verdict is left exactly as returned.
    """
    runs = [op for op in page_ops if op["op"] == "run"]
    tables = [op for op in page_ops if op["op"] == "table"]
    if not runs and not tables:
        return []

    built: list[dict] = []
    if runs:
        blocks = pack.page_blocks(n)
        column = text_column(blocks)
        page_center = None
        for entry in pack.manifest()["pages_index"]:
            if entry["n"] == n and entry.get("width"):
                page_center = float(entry["width"]) / 2
                break

        lines = pack.page_lines(n)
        lines_by_block: dict[str, list[list[float]]] = {}
        for line in lines:
            lines_by_block.setdefault(line.get("block"), []).append(line["bbox"])
        align_by_block = {
            block_id: rows.resolve_center(
                bboxes, infer_alignment(bboxes, column), column,
                page_center, ALIGN_TOL)
            for block_id, bboxes in lines_by_block.items()}

        def _line_for(run):
            """The line a run was built from, by (top, x-range) -- exact.

            `ops._line_runs` copies the owning line's own top into every run it
            emits from that line, and derives the run's x from that same
            line's words, so this match is not a heuristic on the preferred
            path.
            """
            for line in lines:
                x0, top, x1, _bottom = line["bbox"]
                if abs(top - run["y"]) <= 0.01 and x0 - 0.01 <= run["x"] <= x1 + 0.01:
                    return line
            return None

        def block_id_for(run):
            """A run's owning block id.

            Two blocks can share a y-range -- on ijazah1 page 1, `b10` (DEKAN)
            and `b12` (REKTOR) both cover 456.62-470.3pt, one to the left of
            the column and one to the right -- so picking the first block
            whose vertical span contains the run is ambiguous and order-
            dependent. Binding through the run's own line sidesteps that
            entirely, since the line already carries the correct block id.

            The fallback -- vertical containment over blocks -- only fires
            when `page_lines` was empty and `ops._block_runs` built the runs
            instead (one run per block segment, evenly dividing the block's
            height): there is exactly one run per block there, so the
            overlap ambiguity above cannot arise on that path.
            """
            line = _line_for(run)
            if line is not None:
                return line.get("block")
            for block in blocks:
                x0, top, x1, bottom = block["bbox"]
                if top - 1.0 <= run["y"] <= bottom + 1.0:
                    return block["id"]
            return None

        tol = rows.tolerance(runs)
        built = rows.group(runs, tol=tol)
        for row in built:
            row["cells"] = [{**cell, "block": block_id_for(cell)}
                            for cell in row["cells"]]
            block_id = row["cells"][0]["block"]
            block_align = align_by_block.get(block_id, "left")
            row["align"] = rows.resolve_align(row, block_align, column)
            row["anchor"] = row["gap_before"] > rows.ANCHOR_GAP
            row["block"] = block_id

    for row in built:
        row["kind"] = "text"

    if tables:
        merged = built + [{"kind": "table", "op": op, "top": op["y"],
                           "bottom": op["y"] + sum(op["heights"]),
                           "cells": [], "align": "left", "anchor": False,
                           "gap_before": 0.0} for op in tables]
        merged.sort(key=lambda r: r["top"])
        previous_bottom = None
        for row in merged:
            if previous_bottom is None:
                row["gap_before"] = 0.0
            else:
                gap = row["top"] - previous_bottom
                row["gap_before"] = round(gap, 2) if gap >= rows.GAP_EPSILON else 0.0
            row["anchor"] = row["gap_before"] > rows.ANCHOR_GAP
            previous_bottom = row["bottom"]
        built = merged
    return built


DROPPED_KINDS = ("image", "rule", "box")

# Two pages laid out to the same grid can still differ by a fraction of a
# millimetre in their measured minimum x. Only a real difference is worth a
# warning.
MARGIN_DRIFT_MM = 1.0


def _dropped_op_warnings(n: int, page_ops: list[dict]) -> list[str]:
    """One warning per kind of non-text op template mode does not emit.

    `_template_rows` keeps `run` and `table` and discards the rest. Placing
    a rule or a box in a FLOWING document is a design question this mode
    never answered -- there is no cursor-relative meaning for a line drawn
    at an absolute y -- so the ops stay dropped. What must not happen is
    dropping them in silence: on `dp_tes` page 1 that is an image, 52 rules
    and 2 boxes gone from a receipt that reported nothing at all.
    """
    out: list[str] = []
    for kind in DROPPED_KINDS:
        count = sum(1 for op in page_ops if op["op"] == kind)
        if count:
            out.append(f"page {n}: {count} {kind} op"
                       f"{'' if count == 1 else 's'} dropped; template mode "
                       "emits text and tables only")
    return out


def _margin_drift_warnings(out_pages: list[dict]) -> list[str]:
    """Pages whose own derived left margin disagrees with page 1's.

    The generated config block is derived from page 1 and is deliberately
    the only one: per-page layout variables would destroy the single
    editable surface that is the point of this mode. So a later page that
    was laid out to a different margin flows against the wrong `$mar_side`,
    and the receipt has to say so.
    """
    from . import template

    def has_text(page):
        # A page with no runs derives a 0.0 margin, which is the absence of
        # a measurement, not a disagreement with one.
        return any(op["op"] == "run" for op in page["ops"])

    # The reference is page 1 unconditionally, because page 1 is what the
    # config block was derived from -- that is the value later pages
    # actually flow against.
    first = template.layout_vars(out_pages[0])["mar_side"]
    out: list[str] = []
    for page in [p for p in out_pages[1:] if has_text(p)]:
        mar = template.layout_vars(page)["mar_side"]
        if abs(mar - first) > MARGIN_DRIFT_MM:
            out.append(f"page {page['n']}: derived left margin {mar:.2f}mm "
                       f"differs from page 1's {first:.2f}mm; the config "
                       "block uses page 1's")
    return out


def _dedupe(warnings: list[str]) -> list[str]:
    """First-seen order, no repeats -- a receipt reporting the same font
    fallback once per run is unreadable."""
    seen: set[str] = set()
    out = []
    for warning in warnings:
        if warning not in seen:
            seen.add(warning)
            out.append(warning)
    return out
