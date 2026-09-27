"""Argument parsing and dispatch. No business logic lives here."""

import argparse
import shutil
import sys
from pathlib import Path

from . import backends, receipt
from .errors import DockitError


def _ensure_parent(path) -> str:
    """Create the directory a user-supplied ``-o`` file will be written into.

    The pdf-ops commands already do this for their output *directories*
    (see ``ops.split``); the file-writing commands must not fail with a raw
    FileNotFoundError just because the caller named a path one level deeper
    than what exists.
    """
    path = Path(path)
    if path.parent != Path(""):
        path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


class ReceiptArgumentParser(argparse.ArgumentParser):
    """An ArgumentParser whose failures emit a JSON receipt, not plain text.

    ``--help`` is unaffected: argparse's help action prints usage and exits 0
    on its own, never reaching ``error()``. Only genuine parse failures
    (missing/invalid/unrecognized arguments) are routed through here, so
    stdout still carries exactly one JSON line for every failure case.
    """

    def error(self, message: str) -> None:
        parts = self.prog.split()
        cmd = parts[-1] if len(parts) > 1 else parts[0]
        err = DockitError("BAD_INPUT", message,
                          hint="run `dockit --help` for usage")
        receipt.emit_error(cmd, err)
        self.exit(2)


def _cmd_doctor(args) -> int:
    report = backends.probe()
    missing = sorted(n for n, r in report.items() if not r["present"])
    receipt.emit(
        "doctor",
        stats={"backends": len(report), "present": len(report) - len(missing),
               "missing": missing},
        warnings=[f"{n}: absent, loses [{report[n]['provides']}] — {report[n]['install']}"
                  for n in missing],
        next_="all backends present" if not missing else "run the install hints above",
    )
    return 0


def _cmd_ingest(args) -> int:
    from .ingest import ingest as run_ingest

    manifest = run_ingest(
        args.src, args.out, ocr=args.ocr, lang=args.lang, pages=args.pages,
        preprocess_steps=tuple(args.preprocess.split(",")) if args.preprocess else (),
        render=args.render, password=args.password)
    receipt.emit(
        "ingest", out=[str(args.out)],
        stats={"pages": manifest["pages"], "kind": manifest["kind"],
               "tables": len(manifest["tables"]),
               "est_tokens_full": manifest["totals"]["est_tokens_full"],
               "est_tokens_manifest": manifest["totals"]["est_tokens_manifest"]},
        warnings=manifest["warnings"],
        next_=f"read {args.out}/manifest.json")
    return 0


def _cmd_outline(args) -> int:
    from . import retrieve
    from .docpack import DocPack

    entries = retrieve.outline(DocPack.open(args.docpack))
    receipt.emit("outline", stats={"entries": len(entries)},
                 content=entries, max_bytes=args.max_tokens * 4 + 512)
    return 0


def _cmd_grep(args) -> int:
    from . import retrieve
    from .docpack import DocPack

    result = retrieve.grep(DocPack.open(args.docpack), args.pattern,
                           context=args.context, max_tokens=args.max_tokens,
                           ignore_case=args.ignore_case)
    receipt.emit("grep",
                 stats={"hits": len(result["hits"]),
                        "est_tokens": result["est_tokens"],
                        "truncated": result["truncated"]},
                 content=result["hits"],
                 next_="narrow the pattern" if result["truncated"] else None,
                 max_bytes=args.max_tokens * 4 + 512)
    return 0


def _cmd_slice(args) -> int:
    from . import retrieve
    from .docpack import DocPack
    from .ingest import parse_pages

    pack = DocPack.open(args.docpack)
    pages = parse_pages(args.pages, pack.page_count())
    result = retrieve.slice_pages(pack, pages, max_tokens=args.max_tokens)
    receipt.emit("slice",
                 stats={"pages": result["pages"],
                        "est_tokens": result["est_tokens"],
                        "truncated": result["truncated"]},
                 content=result["content"],
                 max_bytes=args.max_tokens * 4 + 512)
    return 0


# A table's `suspect` reason names a different defect each time, and the
# diagnosis handed to an agent must match: `duplicate_header` cells are
# intact but the table may be two merged side by side, while
# `low_token_reality` cells are shredded fragments -- not two tables, one
# damaged one. Conflating the two used to hand out the `duplicate_header`
# sentence for BOTH reasons, telling an agent to go check for a merged table
# when the real problem was that the grid cut through words. A reason with
# no entry here (future work, or a value this CLI predates) degrades to a
# generic "read the page to confirm" rather than repeating either wrong,
# specific diagnosis.
_SUSPECT_EXPLANATIONS = {
    "duplicate_header": ("read the page to confirm this is one table and "
                         "not two side by side"),
    "low_token_reality": ("its cells contain fragments rather than words, "
                          "so its rows are probably not data"),
}


def _suspect_explanation(reason: str) -> str:
    return _SUSPECT_EXPLANATIONS.get(reason, "read the page to confirm")


def _cmd_table(args) -> int:
    from . import retrieve
    from .docpack import DocPack
    from .tokens import est_tokens

    pack = DocPack.open(args.docpack)
    rendered = retrieve.table(pack, args.table_id, fmt=args.format)
    content, truncated = retrieve._budget(rendered, args.max_tokens)

    # `suspect`, `continues` and `adjacent` exist to warn a consumer; an
    # agent that fetches a table through this command must see them here,
    # not only in a manifest it may never re-read.
    entry = pack.table_entry(args.table_id) or {}
    suspect, continues = entry.get("suspect"), entry.get("continues")
    # `adjacent` is a back-pointer, set only on the RIGHT-hand member of a
    # side-by-side pair. Reading it alone would leave an agent fetching the
    # LEFT member with no hint at all that half of every row lives
    # elsewhere, which is the same silent-truncation trap from the other
    # direction, so the reverse link is resolved too.
    adjacent = entry.get("adjacent")
    adjacent_right = next(
        (other["id"] for other in pack.manifest().get("tables", [])
         if other.get("adjacent") == args.table_id), None)
    warnings = []
    if suspect:
        warnings.append(
            f"{args.table_id}: suspect ({suspect}) -- "
            f"{_suspect_explanation(suspect)}")
    if continues:
        warnings.append(
            f"{args.table_id}: continues {continues}; its header comes from "
            f"{continues} and every row here is data")
    if adjacent:
        # Reading one member of a side-by-side group in isolation is exactly
        # the situation where the rows look complete and are not: the other
        # half of every row lives in another table entirely.
        warnings.append(
            f"{args.table_id}: sits side-by-side with {adjacent} (`adjacent`); "
            f"the two are halves of one printed table, so each row here "
            f"continues in {adjacent} -- read that table too, and note "
            f"`convert --to docx` merges them into one wider table")
    if adjacent_right:
        warnings.append(
            f"{args.table_id}: table {adjacent_right} sits side-by-side to its "
            f"RIGHT (`adjacent`); the two are halves of one printed table, so "
            f"each row here continues in {adjacent_right} -- read that table "
            f"too, and note `convert --to docx` merges them into one wider "
            f"table")

    receipt.emit("table", stats={"id": args.table_id,
                                 "est_tokens": est_tokens(content),
                                 "truncated": truncated,
                                 "suspect": suspect,
                                 "continues": continues,
                                 "adjacent": adjacent,
                                 "adjacent_right": adjacent_right},
                 warnings=warnings, content=content,
                 max_bytes=args.max_tokens * 4 + 512)
    return 0


def _cmd_fields(args) -> int:
    import json as _json

    from . import fields as field_module
    from .docpack import DocPack
    from .fields.schema import load as load_schema

    pack = DocPack.open(args.docpack)
    result = field_module.resolve(pack, load_schema(args.schema),
                                  threshold=args.threshold)
    out = _ensure_parent(args.out or str(pack.root / "fields.json"))
    with open(out, "w", encoding="utf-8") as handle:
        _json.dump(result, handle, ensure_ascii=False, indent=1)
    receipt.emit("fields", out=[out], stats=result["stats"],
                 warnings=[f"unresolved: {name}" for name in result["unresolved"]],
                 next_=("read the slices named in fields.json"
                        if result["unresolved"] else "all fields resolved"))
    return 0


def _cmd_schema_new(args) -> int:
    import json as _json

    from .docpack import DocPack
    from .fields.scaffold import from_docpack

    draft = from_docpack(DocPack.open(args.from_docpack), name=args.name)
    out = _ensure_parent(args.out)
    with open(out, "w", encoding="utf-8") as handle:
        _json.dump(draft, handle, ensure_ascii=False, indent=2)
    receipt.emit("schema-new", out=[out],
                 stats={"fields": len(draft["fields"])},
                 next_="review and tighten the regexes before relying on it")
    return 0


def _cmd_fields_learn(args) -> int:
    import json as _json

    from .fields.learn import record

    hint = 'use JSON, e.g. \'{"anchor":"Tax ID","dir":"right"}\''
    try:
        strategy = _json.loads(args.strategy)
    except _json.JSONDecodeError as exc:
        raise DockitError("BAD_INPUT", f"--strategy is not valid JSON: {exc}",
                          hint=hint) from exc
    if not isinstance(strategy, dict):
        raise DockitError(
            "BAD_INPUT",
            f"--strategy must be a JSON object, got {type(strategy).__name__}",
            hint=hint)

    record(args.schema, args.field, strategy, sample=args.sample)
    receipt.emit("fields-learn", out=[args.schema],
                 stats={"field": args.field},
                 next_="rerun `dockit fields` to confirm it resolves")
    return 0


def _cmd_convert(args) -> int:
    import warnings as warnings_module

    from . import convert as convert_module
    from .docpack import DocPack

    pack = DocPack.open(args.docpack)
    # The converters disclose structural surprises (a side-by-side group
    # merged into one wider table, a manifest whose `continues`/`adjacent`
    # links drop rows, an over-wide row truncated) through stdlib
    # `warnings.warn`, which lands on stderr -- a channel the JSON receipt
    # contract says nothing about and an agent parsing stdout never sees.
    # Capture them and forward them into the receipt's `warnings` array, the
    # agent-facing API (see docs/superpowers/specs/2026-08-31-pdf-document-
    # skills-design.md 4.2). `simplefilter("always")` is set explicitly and
    # not left to catch_warnings: without it, a once-per-location default
    # filter or an inherited `PYTHONWARNINGS=ignore` would silence the
    # capture too and the receipt would report `"ok":true` with no hint that
    # rows went missing.
    with warnings_module.catch_warnings(record=True) as captured:
        warnings_module.simplefilter("always")
        out = convert_module.run(pack, args.to, _ensure_parent(args.out),
                                 embed_images=args.embed_images,
                                 schema=args.schema, source=args.source,
                                 lang=args.lang)
    receipt.emit("convert", out=[str(out)],
                 stats={"target": args.to, "bytes": out.stat().st_size,
                        "pages": pack.manifest()["pages"]},
                 warnings=[str(entry.message) for entry in captured])
    return 0


def _cmd_codegen_spec(args) -> int:
    """`--target spec`: a recipe v1 JSON for SIAKAD's PdfSpecEngine, not PHP."""
    import json

    from .codegen import spec
    from .docpack import DocPack
    from .ingest import parse_pages

    for flag, value in (("--fields", args.fields), ("--verify", args.verify),
                        ("--lib-path", args.lib_path), ("--source", args.source)):
        if value:
            raise DockitError("BAD_INPUT", f"{flag} does not apply to --target spec",
                              hint="validate the recipe with spec-validate.php instead")
    out_arg = args.out or "resep.json"
    if args.sample_data and Path(args.sample_data).resolve() == Path(out_arg).resolve():
        raise DockitError("BAD_INPUT", "--sample-data is the same file as the recipe "
                          f"({Path(out_arg).resolve()}); it would overwrite it",
                          hint="give --sample-data its own path, e.g. data.json")
    pack = DocPack.open(args.docpack)
    pages = parse_pages(args.pages, pack.page_count()) if args.pages else None
    result = spec.build(pack, pages=pages, jenis=args.jenis)
    # A receipt is printed as UTF-8 too: a lone surrogate quoted in a
    # warning must not turn a written recipe into a failed run.
    warnings = [w.encode("utf-8", "replace").decode("utf-8") for w in result.warnings]

    def write_json(path: Path, payload) -> None:
        text = json.dumps(payload, ensure_ascii=False, indent=1) + "\n"
        try:
            data = text.encode("utf-8")
        except UnicodeEncodeError:
            data = text.encode("utf-8", "replace")
            warnings.append(f"{path.name}: text not encodable as UTF-8 (lone surrogate) "
                            "written as '?'")
        path.write_bytes(data)

    out = Path(_ensure_parent(out_arg))
    write_json(out, result.recipe)
    written = [str(out)]
    if args.sample_data:
        sample = Path(_ensure_parent(args.sample_data))
        write_json(sample, result.sample)
        written.append(str(sample))
    if args.mode != "flow":
        warnings.insert(0, f"--mode {args.mode} ignored: --target spec always "
                           "reads the template IR")
    receipt.emit("codegen", out=written, stats=result.stats, warnings=warnings,
                 next_=f"php devtools/rep-harness/spec-validate.php {out.resolve()}")
    return 0


def _cmd_codegen(args) -> int:
    from .codegen import common
    from .docpack import DocPack
    from .ingest import parse_pages

    if args.target == "spec":
        return _cmd_codegen_spec(args)
    if not args.out:
        raise DockitError("BAD_INPUT", "-o/--out is required for --target "
                          f"{args.target}", hint="pass -o path/to/out.php")
    if args.sample_data:
        raise DockitError("BAD_INPUT", "--sample-data applies to --target spec only",
                          hint="drop --sample-data")
    if args.jenis:
        raise DockitError("BAD_INPUT", "--jenis applies to --target spec only",
                          hint="drop --jenis")

    if args.target == "tcpdf":
        from .codegen.tcpdf import generate as gen
    else:
        from .codegen.fpdf import generate as gen

    if args.fields and args.mode != "template":
        raise DockitError("BAD_INPUT",
                          "--fields applies to --mode template only",
                          hint=f"drop --fields, or use --mode template")

    pack = DocPack.open(args.docpack)
    pages = parse_pages(args.pages, pack.page_count()) if args.pages else None
    ir = common.build_ir(pack, pages=pages, mode=args.mode)

    bindings = declarations = None
    if args.fields:
        from .fields import resolve
        from .fields.schema import load
        from .codegen import placeholders

        outcome = resolve(pack, load(args.fields))
        runs = [op for page in ir["pages"] for op in page["ops"]
                if op["op"] == "run"]
        bindings, field_warnings = placeholders.bind(runs, outcome["resolved"])
        ir["warnings"].extend(field_warnings)
        declarations = {var: text for text, var in bindings.items()}

    source = gen(ir, lib_path=args.lib_path, bindings=bindings,
                 declarations=declarations)
    out_path = Path(_ensure_parent(args.out))
    out_path.write_text(source, encoding="utf-8")
    written = [args.out]

    # The generated Image() calls are __DIR__-relative, so the bytes have
    # to sit beside the .php or the PHP fails at run time. Absolute and
    # template mode both emit them; `flow` carries no image op at all, so
    # the op test covers every mode on its own and no mode name appears
    # here. An images/ tree beside a .php that never references it is
    # litter, which is why this is conditioned rather than unconditional.
    emits_images = any(
        op["op"] == "image" for page in ir["pages"] for op in page["ops"])
    if emits_images:
        images = Path(args.docpack) / "images"
        if images.is_dir():
            destination = out_path.parent / "images"
            shutil.copytree(images, destination, dirs_exist_ok=True)
            written.append(str(destination))

    stats = {"target": args.target, "mode": args.mode, "pages": len(ir["pages"])}
    warnings = list(ir.get("warnings") or [])
    if args.verify:
        from .codegen import verify as codegen_verify

        source_pdf = args.source or pack.manifest()["source"]
        result = codegen_verify.verify_generated(
            args.out, pack, source_pdf, pages=pages, lib_path=args.lib_path)
        stats["verify"] = result
        warnings.extend(result.get("warnings") or [])

    receipt.emit("codegen", out=written, stats=stats, warnings=warnings,
                 next_="php -l " + args.out)
    return 0


def _cmd_rasterize(args) -> int:
    from .ingest import parse_pages, raster
    from pypdf import PdfReader

    try:
        total = len(PdfReader(str(args.src)).pages)
    except FileNotFoundError as exc:
        raise DockitError("NOT_FOUND", f"no such file: {args.src}") from exc
    except Exception as exc:
        raise DockitError("DAMAGED", f"{args.src} could not be opened: {exc}",
                          hint="check the file opens in a PDF reader") from exc
    if args.dpi <= 0:
        raise DockitError("BAD_INPUT", f"--dpi must be positive, got {args.dpi}",
                          hint="use a value like 150 or 300")
    pages = parse_pages(args.pages, total) if args.pages else None
    produced = raster.render_pages(args.src, args.out, dpi=args.dpi, pages=pages,
                                   fmt=args.format)
    receipt.emit("rasterize", out=[str(args.out)],
                 stats={"images": len(produced), "dpi": args.dpi,
                        "format": args.format})
    return 0


def _cmd_compress(args) -> int:
    from .ops.compress import compress as run_compress

    report = run_compress(args.src, args.out, target=args.target)
    selectable = report["text_selectable"]
    if selectable is None:
        warnings = ["could not verify text selectability: pdftotext did not run "
                    "(install poppler-utils), so this is unknown, not confirmed"]
    elif not selectable:
        warnings = ["text is no longer selectable in the output"]
    else:
        warnings = []
    receipt.emit("compress", out=[str(args.out)], stats=report,
                 warnings=warnings)
    return 0


def _cmd_split(args) -> int:
    from .ops.split import split as run_split

    parts, warnings = run_split(
        args.src, args.out, ranges=args.ranges, every=args.every,
        at_bookmarks=args.at_bookmarks, at_blank=args.at_blank)
    receipt.emit("split", out=[str(p) for p in parts],
                 stats={"parts": len(parts)}, warnings=warnings)
    return 0


def _cmd_insert(args) -> int:
    from .ops.edit import insert as run_insert

    out = run_insert(args.base, args.out, file=args.file, at=args.at)
    receipt.emit("insert", out=[str(out)], stats={"at": args.at})
    return 0


def _cmd_merge(args) -> int:
    from .ops.edit import merge as run_merge

    out = run_merge(args.sources, args.out)
    receipt.emit("merge", out=[str(out)], stats={"inputs": len(args.sources)})
    return 0


def _cmd_compare(args) -> int:
    from .ops.compare import MAX_CHANGED_SAMPLE
    from .ops.compare import compare as run_compare

    report = run_compare(args.a, args.b, args.out, mode=args.mode)
    changed = report["changed"]
    # `compare` is not one of the four retrieval commands (outline/grep/
    # slice/table), so it carries no `content` field -- changed-page numbers
    # are numeric metadata about the diff, not document text, and belong in
    # `stats`. `stats` isn't auto-truncated by receipt._shrink, so the
    # sample kept here is capped ourselves at MAX_CHANGED_SAMPLE; the true,
    # untruncated total always stays in `changed_count`, and `report.json`
    # on disk always holds the full list regardless of what's sampled here.
    receipt.emit("compare", out=[str(args.out)],
                 stats={"pages": report["pages"],
                        "changed_count": len(changed),
                        "unchanged": report["pages"] - len(changed),
                        "changed": changed[:MAX_CHANGED_SAMPLE],
                        "changed_truncated": len(changed) > MAX_CHANGED_SAMPLE},
                 next_=(f"read {args.out}/report.json" if changed
                        else "documents are equivalent"))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = ReceiptArgumentParser(prog="dockit")
    parser.add_argument("--max-tokens", type=int, default=1500,
                        help="cap on content returned by retrieval commands")
    sub = parser.add_subparsers(dest="cmd", required=True,
                                parser_class=ReceiptArgumentParser)
    sub.add_parser("doctor", help="report backend availability").set_defaults(
        func=_cmd_doctor)

    ingest_parser = sub.add_parser("ingest", help="PDF or image -> docpack")
    ingest_parser.add_argument("src")
    ingest_parser.add_argument("-o", "--out", required=True)
    ingest_parser.add_argument("--ocr", choices=("auto", "force", "never"),
                               default="auto")
    ingest_parser.add_argument("--lang", default="eng")
    ingest_parser.add_argument("--pages", default=None)
    ingest_parser.add_argument("--preprocess", default="")
    ingest_parser.add_argument("--render", action="store_true")
    ingest_parser.add_argument("--password", default=None)
    ingest_parser.set_defaults(func=_cmd_ingest)

    outline_parser = sub.add_parser("outline", help="table of contents only")
    outline_parser.add_argument("docpack")
    outline_parser.set_defaults(func=_cmd_outline)

    grep_parser = sub.add_parser("grep", help="find a pattern, return snippets")
    grep_parser.add_argument("docpack")
    grep_parser.add_argument("pattern")
    grep_parser.add_argument("--context", type=int, default=1)
    grep_parser.add_argument("--ignore-case", action=argparse.BooleanOptionalAction,
                             default=True, help="case-insensitive match (default: on)")
    grep_parser.set_defaults(func=_cmd_grep)

    slice_parser = sub.add_parser("slice", help="return selected pages")
    slice_parser.add_argument("docpack")
    slice_parser.add_argument("--pages", required=True)
    slice_parser.set_defaults(func=_cmd_slice)

    table_parser = sub.add_parser("table", help="return one table")
    table_parser.add_argument("docpack")
    table_parser.add_argument("table_id")
    table_parser.add_argument("--format", choices=("md", "csv"), default="md")
    table_parser.set_defaults(func=_cmd_table)

    fields_parser = sub.add_parser("fields", help="resolve a schema against a docpack")
    fields_parser.add_argument("docpack")
    fields_parser.add_argument("--schema", required=True)
    fields_parser.add_argument("-o", "--out", default=None)
    fields_parser.add_argument("--threshold", type=float, default=0.6)
    fields_parser.set_defaults(func=_cmd_fields)

    schema_parser = sub.add_parser("schema-new", help="scaffold a schema from a sample")
    schema_parser.add_argument("from_docpack")
    schema_parser.add_argument("-o", "--out", required=True)
    schema_parser.add_argument("--name", default="draft")
    schema_parser.set_defaults(func=_cmd_schema_new)

    learn_parser = sub.add_parser("fields-learn", help="append a working strategy")
    learn_parser.add_argument("--schema", required=True)
    learn_parser.add_argument("--field", required=True)
    learn_parser.add_argument("--strategy", required=True,
                              help='JSON, e.g. \'{"anchor":"Tax ID","dir":"right"}\'')
    learn_parser.add_argument("--sample", required=True)
    learn_parser.set_defaults(func=_cmd_fields_learn)

    convert_parser = sub.add_parser("convert", help="docpack -> another format")
    convert_parser.add_argument("docpack")
    convert_parser.add_argument("--to", required=True,
                                choices=("docx", "docx-exact", "docx-layout",
                                        "html", "json", "pdf-searchable"))
    convert_parser.add_argument("-o", "--out", required=True)
    convert_parser.add_argument("--embed-images", action="store_true")
    convert_parser.add_argument("--schema", default=None)
    convert_parser.add_argument("--source", default=None,
                                help="original PDF, required for pdf-searchable")
    convert_parser.add_argument("--lang", default="eng")
    convert_parser.set_defaults(func=_cmd_convert)

    codegen_parser = sub.add_parser(
        "codegen", help="docpack -> TCPDF/FPDF PHP, or a SIAKAD recipe (spec)")
    codegen_parser.add_argument("docpack")
    codegen_parser.add_argument("--target", required=True,
                                choices=("tcpdf", "fpdf", "spec"))
    codegen_parser.add_argument("--mode", default="flow",
                                choices=("flow", "absolute", "template"))
    codegen_parser.add_argument("--fields", default=None,
                                help="field schema JSON; template mode only")
    codegen_parser.add_argument("-o", "--out", default=None,
                                help="required for tcpdf/fpdf; spec defaults "
                                     "to resep.json")
    codegen_parser.add_argument("--sample-data", default=None,
                                help="spec only: also write the source's table "
                                     "rows as recipe data JSON")
    codegen_parser.add_argument("--jenis", default=None,
                                help="spec only: report type code (e.g. transkrip); "
                                     "turns on its vocabulary for tables and legends")
    codegen_parser.add_argument("--pages", default=None)
    codegen_parser.add_argument("--lib-path", default=None)
    codegen_parser.add_argument("--verify", action="store_true",
                                help="execute the generated PHP and compare its "
                                     "render against the source page")
    codegen_parser.add_argument("--source", default=None,
                                help="source PDF to compare against when "
                                     "--verify is set (default: the docpack's "
                                     "recorded source)")
    codegen_parser.set_defaults(func=_cmd_codegen)

    raster_parser = sub.add_parser("rasterize", help="pages -> images")
    raster_parser.add_argument("src")
    raster_parser.add_argument("-o", "--out", required=True)
    raster_parser.add_argument("--dpi", type=int, default=200)
    raster_parser.add_argument("--pages", default=None)
    raster_parser.add_argument("--format", default="png", choices=("png", "jpeg"))
    raster_parser.set_defaults(func=_cmd_rasterize)

    compress_parser = sub.add_parser("compress", help="shrink a PDF")
    compress_parser.add_argument("src")
    compress_parser.add_argument("-o", "--out", required=True)
    compress_parser.add_argument("--target", default="screen",
                                 choices=("screen", "ebook", "prepress"))
    compress_parser.set_defaults(func=_cmd_compress)

    split_parser = sub.add_parser("split", help="split a PDF")
    split_parser.add_argument("src")
    split_parser.add_argument("-o", "--out", required=True)
    split_parser.add_argument("--ranges", default=None)
    split_parser.add_argument("--every", type=int, default=None)
    split_parser.add_argument("--at-bookmarks", action="store_true")
    split_parser.add_argument("--at-blank", action="store_true")
    split_parser.set_defaults(func=_cmd_split)

    insert_parser = sub.add_parser("insert", help="insert a PDF into another")
    insert_parser.add_argument("base")
    insert_parser.add_argument("--file", required=True)
    insert_parser.add_argument("--at", type=int, required=True)
    insert_parser.add_argument("-o", "--out", required=True)
    insert_parser.set_defaults(func=_cmd_insert)

    merge_parser = sub.add_parser("merge", help="concatenate PDFs")
    merge_parser.add_argument("sources", nargs="+")
    merge_parser.add_argument("-o", "--out", required=True)
    merge_parser.set_defaults(func=_cmd_merge)

    compare_parser = sub.add_parser("compare", help="diff two PDFs")
    compare_parser.add_argument("a")
    compare_parser.add_argument("b")
    compare_parser.add_argument("-o", "--out", required=True)
    compare_parser.add_argument("--mode", default="text+visual",
                                choices=("text", "visual", "text+visual"))
    compare_parser.set_defaults(func=_cmd_compare)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv if argv is not None else sys.argv[1:])
    try:
        return args.func(args)
    except DockitError as err:
        receipt.emit_error(args.cmd, err)
        return 1
    except Exception as exc:
        # The contract is absolute: exactly one JSON receipt on stdout, for
        # every invocation, including ones that fail in a way no handler
        # anticipated. A traceback on stderr with an empty stdout is the one
        # outcome an agent cannot parse. UNSUPPORTED -- "a valid request
        # this build cannot serve" -- is the honest code for a failure we
        # did not model; anything more specific would be a guess. Anticipated
        # failures still raise their own DockitError above and are unaffected.
        # BaseException (KeyboardInterrupt, SystemExit) deliberately passes
        # through.
        receipt.emit_error(
            args.cmd,
            DockitError("UNSUPPORTED", f"{type(exc).__name__}: {exc}",
                        hint="this is an unhandled failure; rerun with the "
                             "same arguments to reproduce it"))
        return 1
