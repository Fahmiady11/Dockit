"""Build the sample PDFs the examples refer to."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests import fixtures  # noqa: E402

OUT = Path(__file__).resolve().parent / "samples"


def main() -> int:
    OUT.mkdir(exist_ok=True)
    fixtures.make_text_pdf(OUT / "report.pdf")
    fixtures.make_table_pdf(OUT / "tables.pdf")
    fixtures.make_invoice_pdf(OUT / "invoice.pdf")
    fixtures.make_scanned(OUT / "report.pdf", OUT / "scan.pdf")
    print(f"wrote samples to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
