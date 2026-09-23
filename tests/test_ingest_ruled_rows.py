"""Rows ruled, columns not: the ruled-rows table strategy.

Three corpus transcripts (gelombang3's example1 and example2, gelombang2's
example7) rule a line under every row -- or under the header and the foot
-- and no line between the columns. Lattice finds nothing there, and
stream lays one grid across every panel on the page. `_ruled_row_regions`
reads the panels off the rules and `_region_column_edges` the columns
off the rows' words.
"""

import pdfplumber
import pytest

from dockit.ingest import tables
from tests import fixtures


@pytest.fixture
def row_ruled_panels_pdf(tmp_path):
    return fixtures.make_row_ruled_panels_pdf(tmp_path / "row_ruled.pdf")


def _tables(pdf_path, n=1):
    with pdfplumber.open(str(pdf_path)) as pdf:
        return tables.extract_tables(pdf.pages[n - 1], n)


def test_two_panels_under_one_stack_of_rules_are_two_tables(row_ruled_panels_pdf):
    """The vertical rule splits the region; each panel gets its own rows
    and its own four columns, read from where its words start."""
    found, _warnings = _tables(row_ruled_panels_pdf)
    panels = [t for t in found if t["bbox"][1] < 200]
    assert len(panels) == 2
    for table in panels:
        assert table["strategy"] == "lattice"
        assert len(table["rows"]) == 5
        assert table["header"] == ["NO", "KODE", "MATAKULIAH", "SKS"]
    assert panels[0]["rows"][3] == ["3", "TB1103", "KOMPUTER DASAR", "3"]
    assert panels[1]["rows"][4] == ["8", "TB2104", "TUGAS AKHIR", "6"]
    assert panels[0]["bbox"][2] <= panels[1]["bbox"][0] + 1.0


def test_a_ruled_label_value_block_is_not_a_table(row_ruled_panels_pdf):
    """Two rows of `label | : value` ruled one under the other are a
    key/value block, which the converters set at the source's colon
    column; as a table they lost it (tes12 page 2)."""
    found, _warnings = _tables(row_ruled_panels_pdf)
    assert not [t for t in found if t["bbox"][1] > 200]


def test_cell_geometry_is_recorded_for_every_cell(row_ruled_panels_pdf):
    found, _warnings = _tables(row_ruled_panels_pdf)
    table = found[0]
    records = table["cell_records"]
    assert len(records) == 5 and all(len(row) == 4 for row in records)
    assert all(cell is not None and cell["bbox"] for row in records for cell in row)
    # Row bands are the source's rules: 16pt apart.
    tops = [row[0]["bbox"][1] for row in records]
    assert all(abs((b - a) - 16.0) < 1.0 for a, b in zip(tops, tops[1:]))


def test_a_fully_ruled_lattice_is_untouched(stroked_lattice_pdf):
    """A table lattice already reads is lattice's, exactly as before."""
    found, _warnings = _tables(stroked_lattice_pdf)
    assert [(t["strategy"], len(t["rows"]), len(t["rows"][0])) for t in found] == \
        [("lattice", 3, 3)]


def test_region_columns_tolerate_a_centred_header_and_a_continuation_row():
    """`_region_column_edges` with rows given as word dicts: the header
    word centred over a value column and the one row whose name runs
    into the next column are overhangs, not vetoes."""
    def word(text, x0, x1, top=0.0):
        return {"text": text, "x0": x0, "x1": x1, "top": top, "bottom": top + 8,
                "size": 8.0}
    rows = []
    top = 0.0
    # header: "NAMA" centred over a column whose values start at 100
    rows.append([word("NO", 10, 22, top), word("NAMA", 90, 120, top), word("SKS", 200, 218, top)])
    for i in range(1, 8):
        top += 10
        rows.append([word(str(i), 10, 16, top), word("KULIAH", 100, 140, top),
                     word("2", 202, 208, top)])
    top += 10
    rows.append([word("LANJUTAN", 100, 205, top)])   # runs into the SKS column
    rows_bbox = [[[0.0, r[0]["top"], 300.0, r[0]["top"] + 8]] for r in rows]
    words = [w for r in rows for w in r]
    edges = tables._region_column_edges(rows_bbox, words, 0.0, 300.0)
    assert edges is not None and len(edges) - 1 == 3
    assert 22 < edges[1] < 100 and 140 < edges[2] < 202
