"""Argument parsing and dispatch. No business logic lives here."""

import argparse
import sys

from . import backends, receipt
from .errors import DockitError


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dockit")
    parser.add_argument("--max-tokens", type=int, default=1500,
                        help="cap on content returned by retrieval commands")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="report backend availability").set_defaults(
        func=_cmd_doctor)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv if argv is not None else sys.argv[1:])
    try:
        return args.func(args)
    except DockitError as err:
        receipt.emit_error(args.cmd, err)
        return 1
