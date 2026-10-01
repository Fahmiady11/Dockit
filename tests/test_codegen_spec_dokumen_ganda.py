"""F5e task 2: a PDF holding more than one document -- two students'
transcripts printed back to back (holdout31) -- fails `--target spec` with
DOKUMEN_GANDA, not TABEL_MK_GANDA: the second course table opens on a page
that repeats page 1's head (same text, up to NEW_DOCUMENT_MM lower; holdout31's
is 8.5mm lower, past B4's HEAD_REPEAT_MM). A second course table under any
other heading still fails with TABEL_MK_GANDA, and B4 (`_repeats_head`)
keeps its 1mm tolerance for its own callers.

Synthetic fixtures only; the makers live here, not in `spec_fixtures`, so
the lock digests over `spec_fixtures.make_*` keep covering what they did."""

import pytest

from dockit.codegen import spec
from dockit.docpack import DocPack
from dockit.errors import CODES, DockitError
from dockit.ingest import ingest
from tests import spec_fixtures as F
from tests.fixtures import _finish
from tests.spec_fixtures import _mk2_table, _pdf, _text, _title_and_biodata, _ttd


def _document(pdf, *, top: float, first: int, counts: list[int], head: bool = True) -> None:
    """One transcript: title and biodata at `top` (mm) over a course table of
    `counts[0]` courses from course `first`, continued on one page per further
    count, closed by the signature. With `head=False` its first page opens
    with another heading and lines of the biodata's height."""
    pdf.add_page()
    if head:
        y = _title_and_biodata(pdf, 12, top)
    else:
        _text(pdf, 12, top, 6, "LAMPIRAN NILAI PILIHAN", "B", 12)
        for i in range(3):     # as tall as the biodata: the table is no continuation
            _text(pdf, 12, top + 10 + 9 * i, 4, f"Keterangan lampiran nomor {i + 1}", size=9)
        y = top + 37
    bottom = _mk2_table(pdf, 12, y + 6, first, counts[0])
    first += counts[0]
    for count in counts[1:]:
        pdf.add_page()
        bottom = _mk2_table(pdf, 12, 15, first, count)
        first += count
    _ttd(pdf, 120, bottom + 6)


def make_two_documents_pdf(path, *, shift: float = 8.5, head: bool = True):
    """holdout31's shape: document A on pages 1-2 (36 + 6 courses), document
    B on page 3 (12 other courses, so no copy of A), its head `shift` mm
    lower than page 1's."""
    pdf = _pdf("P")
    _document(pdf, top=15, first=0, counts=[36, 6])
    _document(pdf, top=15 + shift, first=50, counts=[12], head=head)
    return _finish(pdf, path)


def _build(tmp_path, maker, **kw):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ingest(maker(tmp_path / "t.pdf", **kw), tmp_path / "dp")
    return spec.build(DocPack.open(tmp_path / "dp"), jenis="transkrip")


def test_dokumen_ganda_is_a_registered_code():
    assert "DOKUMEN_GANDA" in CODES


def test_two_documents_back_to_back_fail_with_dokumen_ganda(tmp_path):
    with pytest.raises(DockitError) as err:
        _build(tmp_path, make_two_documents_pdf)
    assert err.value.code == "DOKUMEN_GANDA"
    assert "halaman 3" in str(err.value)
    assert err.value.hint == ("PDF memuat lebih dari satu dokumen (mis. transkrip beberapa "
                              "mahasiswa, atau salinan dokumen yang sama); unggah contoh satu "
                              "dokumen satu mahasiswa saja")


@pytest.mark.parametrize("kw", [{"head": False}, {"shift": 20.0}])
def test_a_second_table_without_the_repeated_head_stays_tabel_mk_ganda(tmp_path, kw):
    """Another heading -- or page 1's, but further down than NEW_DOCUMENT_MM --
    is not another copy of the document's head."""
    with pytest.raises(DockitError) as err:
        _build(tmp_path, make_two_documents_pdf, **kw)
    assert err.value.code == "TABEL_MK_GANDA"


def test_semester_tables_on_the_head_page_stay_tabel_mk_ganda(tmp_path):
    """Both tables on page 1: that page trivially 'repeats' its own head."""
    with pytest.raises(DockitError) as err:
        _build(tmp_path, F.make_semester_tables_pdf, ruled=True)
    assert err.value.code == "TABEL_MK_GANDA"


def test_a_continuation_repeating_the_head_still_builds(tmp_path):
    """G-D2: page 2 repeats title and biodata over the rest of the SAME table
    -- one tabel_mk, no error."""
    result = _build(tmp_path, F.make_repeated_header_continuation_pdf)
    assert result.recipe["tabel_mk"]
    assert result.stats["elements"]["tabel_mk"] == 1


def test_b4_keeps_its_own_tolerance(tmp_path):
    """`_repeats_head` (B4) still needs the head at the same y within
    HEAD_REPEAT_MM; only the error choice looks NEW_DOCUMENT_MM down."""
    from dockit.codegen.spec import HEAD_REPEAT_MM, NEW_DOCUMENT_MM, _repeats_head
    assert HEAD_REPEAT_MM == 1.0 and NEW_DOCUMENT_MM == 15.0

    def page(y):
        return ([{"text": t, "x": 30.0, "y": (y + 5 * i) * 72 / 25.4, "w": 50.0, "size": 10.0}
                 for i, t in enumerate(["TRANSKRIP AKADEMIK", "Nama : Contoh", "Program Studi : Contoh"])],)
    parts = {1: page(15.0), 3: page(23.5)}
    assert _repeats_head(parts, 3, 1) is False
    assert _repeats_head(parts, 3, 1, tol_mm=NEW_DOCUMENT_MM) is True
    assert _repeats_head({1: page(15.0), 3: page(15.5)}, 3, 1) is True
