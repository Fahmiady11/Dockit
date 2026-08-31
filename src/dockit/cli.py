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


def build_parser() -> argparse.ArgumentParser:
    parser = ReceiptArgumentParser(prog="dockit")
    parser.add_argument("--max-tokens", type=int, default=1500,
                        help="cap on content returned by retrieval commands")
    sub = parser.add_subparsers(dest="cmd", required=True,
                                parser_class=ReceiptArgumentParser)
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
