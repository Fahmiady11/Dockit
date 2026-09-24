"""Ingest orchestration: raw input in, docpack out. The only stage that
touches original files."""

import hashlib
from pathlib import Path

import pdfplumber

from .. import backends
from ..docpack import DocPack
from ..errors import DockitError
from ..tokens import est_tokens
from . import detect, fontfiles, fonts, graphics, images, preprocess, raster, tables, textlayer
from . import ocr as ocr_mod


def parse_pages(spec: str | None, total: int) -> list[int]:
    """'1-5,9' -> [1,2,3,4,5,9]. None means every page."""
    if not spec:
        return list(range(1, total + 1))
    wanted: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start, _, end = part.partition("-")
            try:
                lo, hi = int(start), int(end)
            except ValueError:
                raise DockitError("BAD_INPUT", f"bad page range: {part!r}",
                                  hint="use forms like 1-5,9")
            wanted.extend(range(lo, hi + 1))
        else:
            try:
                wanted.append(int(part))
            except ValueError:
                raise DockitError("BAD_INPUT", f"bad page number: {part!r}",
                                  hint="use forms like 1-5,9")
    out = sorted({n for n in wanted if 1 <= n <= total})
    if not out:
        raise DockitError("BAD_INPUT", f"page selection {spec!r} matches no page",
                          hint=f"document has {total} pages")
    return out


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ingest(src, out, *, ocr="auto", lang="eng", pages=None, preprocess_steps=(),
           render=False, password=None) -> dict:
    backends.require("pdfplumber")
    src, out = Path(src), Path(out)
    if not src.is_file():
        raise DockitError("NOT_FOUND", f"no such file: {src}")

    if ocr in ("auto", "force"):
        # Fail fast on an unavailable language before creating any output.
        ocr_mod.check_language(lang)

    pack = DocPack.create(out)
    page_index, table_index, toc, kinds, full_text = [], [], [], [], []
    warnings: list[str] = []
    ocr_used, ocr_confs, low_conf_pages = False, [], []
    # Every table on the most recent page that had any, in detection order,
    # for detecting a table that continues onto the next page with no
    # repeated header -- see tables.is_continuation / match_continuations.
    # The FULL set is kept, not just the last entry: on a side-by-side
    # ("sejajar") page the next page's continuation belongs to a specific
    # member, and only the whole set lets match_continuations pick the right
    # one by horizontal position. On any other multi-table page the set's
    # LAST entry is still the only candidate -- see match_continuations.
    prev_tables: list[dict] = []

    try:
        pdf = pdfplumber.open(src, password=password or "")
    except Exception as exc:
        if "password" in str(exc).lower():
            raise DockitError("ENCRYPTED", f"{src.name} is password protected",
                              hint="retry with --password <pw>")
        raise DockitError("DAMAGED", f"cannot open {src.name}: {exc}",
                          hint="try `dockit ops repair` or another source file")

    with pdf:
        selected = parse_pages(pages, len(pdf.pages))
        selected_set = set(selected)
        written_pages: list[tuple[int, str, list[dict], list[dict]]] = []
        for n in selected:
            page = pdf.pages[n - 1]
            kind = detect.page_kind(page)
            kinds.append(kind)

            if kind == "scanned" and ocr == "never":
                raise DockitError(
                    "NO_TEXT_LAYER", f"page {n} has no text layer",
                    hint="drop --ocr never, or pass --ocr force")

            # Tables must be detected BEFORE block extraction: both used to
            # read the same words on the page with zero coordination, so
            # every table's cell text also ended up duplicated inside a
            # giant, badly-ordered "body" block. Detecting tables first
            # lets the block extractors exclude table-owned words and emit
            # a short "table" role stub in their place instead -- see
            # textlayer.extract_blocks / ocr.ocr_page's table_bboxes param.
            #
            # Only lattice-strategy (ruled, 0.9 confidence) detections drive
            # that word exclusion, never stream (0.6 confidence): tables.py
            # itself documents that the stream heuristic "false-triggers
            # constantly" on ordinary prose it merely mistakes for a table
            # (e.g. a two-column paragraph's gutter reads as column
            # boundaries). Excluding words on a detection that unreliable
            # would silently delete real prose instead of just a real
            # table's duplicate; a lattice hit, from actual ruled lines on
            # the page, is not making that same kind of mistake. This does
            # NOT affect what gets written to tables/*.csv or the manifest
            # -- every detected table (any strategy) is still recorded
            # exactly as before via page_tables below.
            page_tables, table_warnings = tables.extract_tables(page, n)
            warnings.extend(table_warnings)
            table_bboxes = [{"id": t["id"], "bbox": t["bbox"]} for t in page_tables
                            if t["strategy"] == "lattice"]
            if page_tables and not table_bboxes:
                # stream-strategy tables are never used for word exclusion
                # (see the comment above), so their content is NOT excluded
                # from this page's prose blocks -- it still leaks into the
                # page's markdown/blocks.json, duplicating tables/*.csv.
                # Silently accepted as a known gap; at least tell the agent.
                for entry in page_tables:
                    warnings.append(
                        f"page {n}: table {entry['id']} detected via stream "
                        f"heuristic only; its content may also appear "
                        f"duplicated in this page's prose blocks/markdown")

            use_ocr = ocr == "force" or (kind == "scanned" and ocr == "auto")
            if use_ocr:
                ocr_dpi = 300
                image = raster.render_page_image(src, n, dpi=ocr_dpi)
                image = preprocess.apply(image, preprocess_steps or ("deskew",))
                blocks, conf = ocr_mod.ocr_page(image, n, dpi=ocr_dpi, lang=lang,
                                                table_bboxes=table_bboxes)
                ocr_used = True
                ocr_confs.append(conf)
                if conf < ocr_mod.LOW_CONFIDENCE:
                    low_conf_pages.append(n)
                page_conf = round(conf, 3)
                # No line records for a scanned page: OCR bboxes are
                # imprecise and its font sizes are glyph-height estimates
                # (see fonts.size_is_estimated). Layout-aware conversion is
                # digital-only by design.
                page_lines = []
            else:
                blocks, page_lines = textlayer.extract_blocks_with_lines(
                    page, n, table_bboxes=table_bboxes)
                page_conf = None

            markdown = textlayer.blocks_to_markdown(blocks)
            pack.write_page(n, markdown, blocks)
            pack.write_page_lines(n, page_lines)
            written_pages.append((n, markdown, blocks, page_lines))
            full_text.append(markdown)
            heading = next((b["text"] for b in blocks if b["role"] == "heading"),
                           None)
            if heading:
                heading = textlayer.normalize_heading_text(heading)
                toc.append({"page": n, "level": 1, "text": heading})
            # Continuation detection runs over the previous page's WHOLE
            # table set, so a side-by-side page's members each keep their
            # own continuation -- see tables.match_continuations. The
            # gap-warning branch below stays on a single reference table
            # (the previous page's last) because it is not trying to link
            # anything, only to say "a page in between was skipped, so this
            # could not be checked".
            prev_table = prev_tables[-1] if prev_tables else None
            matched = []
            if page_tables and prev_tables and n == prev_tables[0]["page"] + 1:
                matched = tables.match_continuations(page_tables, page.height,
                                                     prev_tables)
            for entry, parent in matched:
                entry["continues"] = parent["id"]
                entry["header"] = parent["header"]
            # Within-page side-by-side ("sejajar") detection -- a different
            # axis from the cross-page `continues` detection, and the two are
            # ordered against each other in BOTH directions, which is why
            # this sits here rather than beside extract_tables:
            #
            #   - `continues` matching (just above) consults the PREVIOUS
            #     page's `adjacent` flags, to tell a side-by-side previous
            #     page (match members by horizontal position) from an
            #     ordinary one-or-more-stacked-tables page (match the
            #     bottom-most table). Those flags were finalised on an
            #     earlier loop iteration, so they are already available.
            #
            #   - `adjacent` detection requires each table's real header,
            #     and one of its four signals is that the two halves' header
            #     TEXT is identical. A header-less continuation's `header`
            #     field holds a DATA row until the loop just above overwrites
            #     it with its parent's, and two continuation halves' data
            #     rows do not match -- so running this before that overwrite
            #     silently dropped `adjacent` on exactly the pages where a
            #     side-by-side group carries on. (The Word output survived
            #     that, because each page-1 member folds its own
            #     continuation in vertically, but the manifest field and its
            #     warning went missing.)
            #
            # See tables.py's detect_adjacent and match_continuations
            # docstrings. Nothing between extract_tables and here reads
            # `adjacent`: word exclusion uses only bbox/strategy, and the
            # manifest records are built below.
            warnings.extend(tables.detect_adjacent(page_tables, n, page.width))
            if (not matched and page_tables and prev_table is not None
                    and n != prev_table["page"] + 1
                    and len(page_tables[0]["header"]) == prev_table["cols"]
                    and any(p not in selected_set
                            for p in range(prev_table["page"] + 1, n))):
                # A real gap: at least one page between the two tables was
                # actually excluded from processing (not merely non-
                # contiguous page numbers -- those pages may simply lack a
                # table, e.g. a --pages selection that is itself contiguous
                # and covers the whole document). Continuation might have
                # been possible if the excluded page(s) were processed, so
                # warn the agent to manually verify this table's header.
                gap_start, gap_end = prev_table["page"] + 1, n - 1
                if gap_start == gap_end:
                    gap_desc = f"page {gap_start} was not processed"
                else:
                    gap_desc = f"pages {gap_start} through {gap_end} were not processed"
                warnings.append(
                    f"page {n}: table {page_tables[0]['id']} has same column "
                    f"count as the table on page {prev_table['page']}, but {gap_desc} "
                    f"(due to --pages selection); cannot verify if this is a "
                    f"continuation -- read the page directly to confirm the header "
                    f"row is correct")
            for entry in page_tables:
                pack.write_table(entry["id"], entry["rows"])
                if entry.get("cell_records") is not None:
                    # docpack v3: each cell is {"bbox": [...], "font": {...},
                    # "lines": [...]} rather than a bare bbox.
                    # DocPack.table_cell_bbox normalises it back down for
                    # docx-exact, which wants only geometry.
                    pack.write_table_cells(entry["id"], entry["cell_records"])
                table_record = {
                    "id": entry["id"], "page": n,
                    "row_count": len(entry["rows"]),
                    "cols": len(entry["header"]), "header": entry["header"],
                    "strategy": entry["strategy"],
                    "confidence": entry["confidence"],
                    "bbox": entry["bbox"],
                    "continues": entry.get("continues"),
                    "adjacent": entry.get("adjacent"),
                    "suspect": entry.get("suspect"),
                    "font": entry.get("font"),
                    "header_font": entry.get("header_font"),
                }
                if entry.get("unruled_rows"):
                    table_record["unruled_rows"] = True
                table_index.append(table_record)
            if page_tables:
                prev_tables = [{"id": entry["id"], "page": n,
                                "cols": len(entry["header"]),
                                "header": entry["header"],
                                "bbox": entry["bbox"],
                                # detect_adjacent ran on this page's entries
                                # well above, so `adjacent` is already final
                                # here. match_continuations needs it to tell a
                                # side-by-side previous page (match by
                                # horizontal position) from a merely stacked
                                # multi-table one (match the bottom-most
                                # table) -- getting that backwards attached a
                                # continuation to the wrong parent.
                                "adjacent": entry.get("adjacent")}
                               for entry in page_tables]
            # The live pdfplumber page goes in: extract_images used to
            # reopen the whole document once per page to find its content
            # images' rectangles (0.158s per page of duplicate parsing),
            # and that reopened copy was not rotation-aware, so a /Rotate
            # page's annotation rectangles landed in a different coordinate
            # space from every other bbox in the docpack.
            #
            # Images are read BEFORE graphics because a rect whose fill is
            # a tiling pattern painting a raster (tes10's crest) becomes an
            # IMAGE, and `extract_graphics` has to be told which /Pattern
            # keys were taken so it does not also keep the rect as a box.
            page_images, image_warnings = images.extract_images(src, n, page)
            warnings.extend(image_warnings)
            page_graphics, graphics_warnings = graphics.extract_graphics(
                page, n,
                pattern_images={r["pattern"] for r in page_images
                                if r.get("pattern")})
            warnings.extend(graphics_warnings)
            pack.write_page_graphics(n, page_graphics)
            for record in page_images:
                pack.write_image(record["name"], record["data"])
            pack.write_page_images(n, [
                {"name": r["name"], "bbox": r["bbox"], "src": r["src"]}
                for r in page_images])
            page_index.append({
                "n": n, "chars": len(markdown), "est_tokens": est_tokens(markdown),
                "tables": len(page_tables), "images": len(page_images), "heading": heading,
                "ocr_conf": page_conf,
                "width": round(float(page.width), 2),
                "height": round(float(page.height), 2),
            })

    if render:
        raster.render_pages(src, pack.root / "render", dpi=200, pages=selected)
    pack.write_text("\n\n".join(full_text))
    unique = set(kinds)
    kind = unique.pop() if len(unique) == 1 else "mixed"

    # A scanned page's "text" is OCR output painted over a raster image --
    # any FontFile2 in that PDF belongs to OCR's own invisible text layer
    # (if any), never to a face the source document actually set text in.
    # Skipped there so a scan never grows a spurious fonts/ entry; anything
    # else (digital, or mixed with at least one digital page) is checked.
    font_records: list[dict] = []
    if kind != "scanned":
        try:
            # `warnings` is passed through so a per-face issue extract()
            # already isolates (a stem collision, a corrupted stream on
            # one face) surfaces in the same manifest list as every other
            # ingest warning, not just this outer catch-all.
            font_records = fontfiles.extract(src, pack, warnings=warnings)
        except Exception as exc:  # noqa: BLE001 -- fonts are an aid, never a reason to fail ingest
            warnings.append(f"fonts: extraction skipped: {exc}")
            font_records = []
    _rename_anonymous_faces(pack, written_pages, font_records)

    ocr_meta = None
    if ocr_used:
        ocr_meta = {"engine": "tesseract", "lang": lang,
                    "mean_conf": round(sum(ocr_confs) / len(ocr_confs), 3),
                    "low_conf_pages": low_conf_pages}
        if low_conf_pages:
            warnings.append(
                f"low OCR confidence (< {ocr_mod.LOW_CONFIDENCE:.0%}) on "
                f"page(s) {', '.join(str(p) for p in low_conf_pages)}")

    manifest = pack.build_manifest(source=src.name, sha256=_sha256(src),
                                   kind=kind, ocr=ocr_meta, toc=toc,
                                   pages=page_index, tables=table_index,
                                   warnings=warnings, fonts=font_records)
    pack.write_manifest(manifest)
    return manifest


def _rename_anonymous_faces(pack, pages, font_records: list[dict]) -> None:
    """Give the runs set in an anonymous face (`fonts.is_anonymous`: the
    `CIDFont+F1` a producer writes for every embedded face) the family
    `fontfiles.infer_face` read off the embedded file, and rewrite the
    page records already on disk.

    The text layer names a run's face by the PDF's own font name, and
    docx-layout writes that name into the docx: a reader that meets
    `w:ascii="CIDFont+F1"` falls back to its default face -- the kop of
    `custom-report-ai` job a1d5fcd8 went from Times/Arial to DejaVu Sans
    and reflowed. With the family the file itself declares (or its PANOSE
    class), the reader's own alias for Times New Roman / Arial applies.
    Only `family`/`bold`/`italic` change; `name` keeps the PDF's string so
    the run still matches its font record.
    """
    faces = {record["base_font"]: record for record in font_records
             if record.get("inferred") and record.get("base_font")}
    if not faces:
        return

    def rename(font: dict | None) -> None:
        if not isinstance(font, dict):
            return
        record = faces.get(fonts.strip_subset_prefix(font.get("name") or ""))
        if record is None:
            record = faces.get(font.get("name") or "")
        if record is None:
            return
        font["family"] = record["family"]
        font["bold"] = bool(record["bold"])
        font["italic"] = bool(record["italic"])

    for n, markdown, blocks, page_lines in pages:
        for block in blocks:
            rename(block.get("font"))
        for line in page_lines:
            for run in line.get("runs") or []:
                rename(run.get("font"))
        pack.write_page(n, markdown, blocks)
        pack.write_page_lines(n, page_lines)
