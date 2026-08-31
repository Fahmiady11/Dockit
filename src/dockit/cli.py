"""Argument parsing and dispatch. No business logic lives here."""

import argparse
import sys

from . import backends, receipt
from .errors import DockitError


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

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv if argv is not None else sys.argv[1:])
    try:
        return args.func(args)
    except DockitError as err:
        receipt.emit_error(args.cmd, err)
        return 1
