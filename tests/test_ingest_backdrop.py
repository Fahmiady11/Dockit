"""F5e task 1: a page-wide, fill-only rectangle behind the page's content
(example6 paints a white one under each page) is a backdrop, not a table
frame. Lattice detection built edges from it, so the whole page came out
as one table and the course table was lost to primitives; on the page
where the backdrop stops under the closing lines, the table ran on to its
bottom edge. A rectangle of the same size that IS stroked is a real frame
and keeps its old meaning (`ingest.tables.BACKDROP_MIN_WIDTH`).

Synthetic fixtures only (fpdf2, in the style of `tests.spec_fixtures`);
the makers live here, not in `spec_fixtures`, so the lock digests over
`spec_fixtures.make_*` keep covering exactly what they covered."""

import json

import pytest

from dockit.codegen import spec
from dockit.docpack import DocPack
from dockit.ingest import ingest
from tests.fixtures import _finish
from tests.spec_fixtures import _mk2_table, _pdf, _text, _title_and_biodata

# example6's backdrop on its F4 page: 42.7-567.7 x 42.7-893.2pt of
# 609.1 x 935.0pt, i.e. 86.2% of the width and 91.0% of the height.
# The same fractions of A4: 15mm side margins, 13.4mm top/bottom.
BACKDROP = (15.0, 13.4, 180.0, 270.2)   # x, y, w, h (mm)
# example6's course table is as wide as its backdrop: their left and right
# edges coincide, so the backdrop's sides carry every row rule to its
# top and bottom edges and lattice reads one page-high grid.
WIDTHS = [12, 25, 85, 18, 20, 20]       # 180mm, the backdrop's width


def _transkrip(path, *, backdrop: str | None = None) -> object:
    """Title, biodata and a 12-course table as wide as `BACKDROP`, every
    row ruled; drawn over a page-size rectangle in `backdrop` style (fpdf:
    "F" fill only, "DF" fill and stroke, "D" stroke only), or none."""
    pdf = _pdf("P")
    pdf.add_page()
    if backdrop:
        pdf.set_fill_color(255, 255, 255)
        pdf.set_draw_color(0, 0, 0)
        pdf.set_line_width(0.2)
        pdf.rect(*BACKDROP, style=backdrop)
    y = _title_and_biodata(pdf, 20, 20)
    _mk2_table(pdf, BACKDROP[0], y + 6, 0, 12, row_lines=True, widths=WIDTHS)
    return _finish(pdf, path)


def _ingest(tmp_path, name, **kw) -> DocPack:
    folder = tmp_path / name
    folder.mkdir()
    ingest(_transkrip(folder / "t.pdf", **kw), folder / "dp")
    return DocPack.open(folder / "dp")


def _tables(pack: DocPack) -> dict[str, object]:
    """Every table sidecar, by file name."""
    return {path.name: json.loads(path.read_text(encoding="utf-8"))
            for path in sorted((pack.root / "tables").glob("*.json"))}


def _page_table_bboxes(pack: DocPack) -> list[list[float]]:
    return [t["bbox"] for t in pack.manifest()["tables"] if t["page"] == 1]


def test_a_fill_only_page_backdrop_is_not_a_table_frame(tmp_path):
    plain = _ingest(tmp_path, "plain")
    backed = _ingest(tmp_path, "backed", backdrop="F")
    # the course table is found on its own rules, exactly as without the backdrop
    assert _page_table_bboxes(backed) == _page_table_bboxes(plain)
    assert _tables(backed) == _tables(plain)
    (bbox,) = _page_table_bboxes(backed)
    pt = 72 / 25.4
    assert bbox[1] > (BACKDROP[1] + 30) * pt          # not the backdrop's top edge
    assert bbox[0] == pytest.approx(BACKDROP[0] * pt, abs=1.0)   # the table's own left rule


def test_a_fill_only_page_backdrop_still_gives_tabel_mk(tmp_path):
    result = spec.build(_ingest(tmp_path, "backed", backdrop="F"), jenis="transkrip")
    assert "tabel_mk" in result.recipe
    assert len(result.recipe.get("halaman", {}).get("pertama", [])) < 50


@pytest.mark.parametrize("style", ["DF", "D"])
def test_a_stroked_page_size_rectangle_is_still_a_frame(tmp_path, style):
    """A real frame keeps its old reading: lattice still takes it as an
    edge, so the page's table reaches the frame's top-left corner."""
    framed = _ingest(tmp_path, f"framed{style}", backdrop=style)
    pt = 72 / 25.4
    tops = [bbox[1] for bbox in _page_table_bboxes(framed)]
    lefts = [bbox[0] for bbox in _page_table_bboxes(framed)]
    assert min(tops) == pytest.approx(BACKDROP[1] * pt, abs=1.0)
    assert min(lefts) == pytest.approx(BACKDROP[0] * pt, abs=1.0)


# example6's page 2: the backdrop stops under the closing lines, 42.7-402.0pt
# of 935.0 = 38.4% of the height; the continuation table starts on its top.
SHORT_BACKDROP = (15.0, 13.4, 180.0, 114.0)   # 38.4% of A4's height


def _continuation(path, *, backdrop: bool) -> object:
    """A full-width 8-course table at the backdrop's top, then closing lines
    inside the backdrop, below the table."""
    pdf = _pdf("P")
    pdf.add_page()
    if backdrop:
        pdf.set_fill_color(255, 255, 255)
        pdf.rect(*SHORT_BACKDROP, style="F")
    y = _mk2_table(pdf, BACKDROP[0], SHORT_BACKDROP[1], 0, 8, row_lines=True, widths=WIDTHS)
    for n, line in enumerate(["Indeks Prestasi Kumulatif : 3.50", "Predikat : Contoh",
                              "Kota Contoh, 1 Januari 2026", "Ketua Program Studi"]):
        _text(pdf, 20, y + 6 + n * 7, 4, line, size=10)
    return _finish(pdf, path)


def test_a_backdrop_ending_under_the_closing_lines_is_not_a_frame(tmp_path):
    packs = {}
    for name, backdrop in (("plain", False), ("backed", True)):
        (tmp_path / name).mkdir()
        ingest(_continuation(tmp_path / name / "t.pdf", backdrop=backdrop), tmp_path / name / "dp")
        packs[name] = DocPack.open(tmp_path / name / "dp")
    assert _page_table_bboxes(packs["backed"]) == _page_table_bboxes(packs["plain"])
    assert _tables(packs["backed"]) == _tables(packs["plain"])
    pt = 72 / 25.4
    (bbox,) = _page_table_bboxes(packs["backed"])
    assert bbox[3] < (SHORT_BACKDROP[1] + SHORT_BACKDROP[3] - 20) * pt   # not the backdrop's bottom


def _rect(x0, top, x1, bottom, *, fill=True, stroke=False):
    return {"object_type": "rect", "x0": x0, "top": top, "x1": x1, "bottom": bottom,
            "fill": fill, "stroke": stroke}


@pytest.mark.parametrize("rect, backdrop", [
    (_rect(42.7, 42.7, 567.7, 893.2), True),                  # example6 page 1
    (_rect(42.7, 42.7, 567.7, 402.0), True),                  # example6 page 2
    (_rect(0, 0, 609.1, 935.0), True),                        # the whole sheet
    (_rect(42.7, 42.7, 567.7, 893.2, stroke=True), False),    # a stroked frame
    (_rect(42.7, 42.7, 567.7, 893.2, fill=False, stroke=True), False),
    (_rect(44.2, 113.2, 566.2, 114.0), False),                # example6's letterhead rule
    (_rect(42.7, 272.0, 567.7, 470.0), False),                # a full-width band, 21% high
    (_rect(175.5, 42.7, 474.7, 893.2), False),                # tall but 49% wide
])
def test_backdrop_thresholds(rect, backdrop):
    from dockit.ingest.tables import _is_backdrop
    assert _is_backdrop(rect, 609.1, 935.0) is backdrop
