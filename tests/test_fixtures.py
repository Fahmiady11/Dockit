import datetime as dt

import pdfplumber
import pytest
import fpdf.fpdf as fpdf_module

from tests import fixtures


def test_text_pdf_has_known_text(text_pdf):
    with pdfplumber.open(text_pdf) as pdf:
        assert len(pdf.pages) == 2
        text = pdf.pages[0].extract_text()
    assert fixtures.GROUND_TRUTH["text"]["heading"] in text


def test_table_pdf_exposes_its_rows(table_pdf):
    with pdfplumber.open(table_pdf) as pdf:
        tables = pdf.pages[0].extract_tables()
    assert tables and tables[0][0] == fixtures.GROUND_TRUTH["table"]["header"]


def test_scanned_pdf_has_no_text_layer(scanned_pdf):
    with pdfplumber.open(scanned_pdf) as pdf:
        assert all(len(page.chars) == 0 for page in pdf.pages)


def test_generation_is_deterministic(tmp_path):
    a = fixtures.make_text_pdf(tmp_path / "a.pdf").read_bytes()
    b = fixtures.make_text_pdf(tmp_path / "b.pdf").read_bytes()
    assert a == b


_DETERMINISTIC_GENERATORS = [
    fixtures.make_text_pdf,
    fixtures.make_twocol_pdf,
    fixtures.make_table_pdf,
    fixtures.make_small_table_pdf,
    fixtures.make_table_only_pdf,
    fixtures.make_borderless_table_pdf,
    fixtures.make_airy_borderless_table_pdf,
    fixtures.make_continued_table_pdf,
    fixtures.make_unrelated_same_cols_table_pdf,
    fixtures.make_tight_ledger_pdf,
    fixtures.make_image_pdf,
    fixtures.make_invoice_pdf,
    fixtures.make_inline_bold_pdf,
    fixtures.make_gapped_table_pdf,
    fixtures.make_near_blank_gap_pdf,
    fixtures.make_tall_body_pdf,
    fixtures.make_wrapped_heading_pdf,
]


@pytest.mark.parametrize(
    "make", _DETERMINISTIC_GENERATORS, ids=lambda f: f.__name__
)
def test_generation_is_deterministic_across_a_second_boundary(
    make, tmp_path, monkeypatch
):
    """Regression test for a real bug: FPDF._default_file_id() hashes the
    page-content buffer plus self.creation_date at second granularity, and
    pypdf's clone_from carries that /ID through verbatim. Back-to-back calls
    in the same wall-clock second (as in test_generation_is_deterministic
    above) can't see this -- they never straddle a second boundary. Freeze
    fpdf's clock to two timestamps two seconds apart, one per generation
    call, so this test would have failed before _strip_variable_metadata
    pinned the trailer /ID.
    """
    timestamps = iter([
        dt.datetime(2026, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc),
        dt.datetime(2026, 1, 1, 0, 0, 2, tzinfo=dt.timezone.utc),
    ])

    class _FrozenDateTime(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return next(timestamps)

    monkeypatch.setattr(fpdf_module, "datetime", _FrozenDateTime)

    a = make(tmp_path / "a.pdf").read_bytes()
    b = make(tmp_path / "b.pdf").read_bytes()
    assert a == b
