import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests import fixtures  # noqa: E402


@pytest.fixture
def text_pdf(tmp_path):
    return fixtures.make_text_pdf(tmp_path / "text.pdf")


@pytest.fixture
def twocol_pdf(tmp_path):
    return fixtures.make_twocol_pdf(tmp_path / "twocol.pdf")


@pytest.fixture
def blank_gap_pdf(tmp_path):
    return fixtures.make_blank_gap_pdf(tmp_path / "blank_gap.pdf")


@pytest.fixture
def near_blank_gap_pdf(tmp_path):
    return fixtures.make_near_blank_gap_pdf(tmp_path / "near_blank_gap.pdf")


@pytest.fixture
def table_pdf(tmp_path):
    return fixtures.make_table_pdf(tmp_path / "table.pdf")


@pytest.fixture
def centred_table_pdf(tmp_path):
    return fixtures.make_centred_table_pdf(tmp_path / "centred_table.pdf")


@pytest.fixture
def small_table_pdf(tmp_path):
    return fixtures.make_small_table_pdf(tmp_path / "small_table.pdf")


@pytest.fixture
def merged_header_table_pdf(tmp_path):
    return fixtures.make_merged_header_table_pdf(tmp_path / "merged_header_table.pdf")


@pytest.fixture
def spanned_table_pdf(tmp_path):
    return fixtures.make_spanned_table_pdf(tmp_path / "spanned_table.pdf")


@pytest.fixture
def top_and_centred_table_pdf(tmp_path):
    return fixtures.make_top_and_centred_table_pdf(
        tmp_path / "top_and_centred_table.pdf")


@pytest.fixture
def table_only_pdf(tmp_path):
    return fixtures.make_table_only_pdf(tmp_path / "table_only.pdf")


@pytest.fixture
def heading_prose_table_pdf(tmp_path):
    return fixtures.make_heading_prose_table_pdf(
        tmp_path / "heading_prose_table.pdf")


@pytest.fixture
def borderless_table_pdf(tmp_path):
    return fixtures.make_borderless_table_pdf(tmp_path / "borderless_table.pdf")


@pytest.fixture
def airy_borderless_table_pdf(tmp_path):
    return fixtures.make_airy_borderless_table_pdf(tmp_path / "airy_borderless_table.pdf")


@pytest.fixture
def column_ruled_table_pdf(tmp_path):
    return fixtures.make_column_ruled_table_pdf(
        tmp_path / "column_ruled_table.pdf")


@pytest.fixture
def bold_prefix_table_pdf(tmp_path):
    return fixtures.make_bold_prefix_table_pdf(tmp_path / "bold_prefix_table.pdf")


@pytest.fixture
def mixed_font_row_table_pdf(tmp_path):
    return fixtures.make_mixed_font_row_table_pdf(
        tmp_path / "mixed_font_row_table.pdf")


@pytest.fixture
def continued_table_pdf(tmp_path):
    return fixtures.make_continued_table_pdf(tmp_path / "continued_table.pdf")


@pytest.fixture
def unrelated_same_cols_table_pdf(tmp_path):
    return fixtures.make_unrelated_same_cols_table_pdf(
        tmp_path / "unrelated_same_cols_table.pdf")


@pytest.fixture
def tight_ledger_pdf(tmp_path):
    return fixtures.make_tight_ledger_pdf(tmp_path / "tight_ledger.pdf")


@pytest.fixture
def image_pdf(tmp_path):
    return fixtures.make_image_pdf(tmp_path / "image.pdf")


@pytest.fixture
def invoice_pdf(tmp_path):
    return fixtures.make_invoice_pdf(tmp_path / "invoice.pdf")


@pytest.fixture
def inline_bold_pdf(tmp_path):
    return fixtures.make_inline_bold_pdf(tmp_path / "inline_bold.pdf")


@pytest.fixture
def scanned_pdf(tmp_path, text_pdf):
    return fixtures.make_scanned(text_pdf, tmp_path / "scanned.pdf")


@pytest.fixture
def tall_body_pdf(tmp_path):
    return fixtures.make_tall_body_pdf(tmp_path / "tall_body.pdf")


@pytest.fixture
def wrapped_heading_pdf(tmp_path):
    return fixtures.make_wrapped_heading_pdf(tmp_path / "wrapped_heading.pdf")


@pytest.fixture
def gapped_table_pdf(tmp_path):
    return fixtures.make_gapped_table_pdf(tmp_path / "gapped_table.pdf")


@pytest.fixture
def docx_exact_pdf(tmp_path):
    return fixtures.make_docx_exact_pdf(tmp_path / "docx_exact.pdf")


@pytest.fixture
def table_with_blank_row_pdf(tmp_path):
    return fixtures.make_table_with_blank_row_pdf(
        tmp_path / "table_with_blank_row.pdf")


@pytest.fixture
def side_by_side_tables_pdf(tmp_path):
    return fixtures.make_side_by_side_tables_pdf(
        tmp_path / "side_by_side_tables.pdf")


@pytest.fixture
def side_by_side_uneven_tables_pdf(tmp_path):
    return fixtures.make_side_by_side_uneven_tables_pdf(
        tmp_path / "side_by_side_uneven_tables.pdf")


@pytest.fixture
def stacked_tables_pdf(tmp_path):
    return fixtures.make_stacked_tables_pdf(tmp_path / "stacked_tables.pdf")


@pytest.fixture
def welded_panels_pdf(tmp_path):
    return fixtures.make_welded_panels_pdf(tmp_path / "welded_panels.pdf")


@pytest.fixture
def welded_panels_even_pdf(tmp_path):
    return fixtures.make_welded_panels_even_pdf(
        tmp_path / "welded_panels_even.pdf")


@pytest.fixture
def welded_panels_spanning_row_pdf(tmp_path):
    return fixtures.make_welded_panels_spanning_row_pdf(
        tmp_path / "welded_panels_spanning_row.pdf")


@pytest.fixture
def real_sejajar_geometry_pdf(tmp_path):
    return fixtures.make_real_sejajar_geometry_pdf(
        tmp_path / "real_sejajar_geometry.pdf")


@pytest.fixture
def summary_box_beside_tall_table_pdf(tmp_path):
    return fixtures.make_summary_box_beside_tall_table_pdf(
        tmp_path / "summary_box_beside_tall_table.pdf")


@pytest.fixture
def grade_legend_beside_courses_pdf(tmp_path):
    return fixtures.make_grade_legend_beside_courses_pdf(
        tmp_path / "grade_legend_beside_courses.pdf")


@pytest.fixture
def semester_summary_beside_courses_pdf(tmp_path):
    return fixtures.make_semester_summary_beside_courses_pdf(
        tmp_path / "semester_summary_beside_courses.pdf")


@pytest.fixture
def two_key_value_boxes_pdf(tmp_path):
    return fixtures.make_two_key_value_boxes_pdf(
        tmp_path / "two_key_value_boxes.pdf")


@pytest.fixture
def stacked_then_continued_same_cols_pdf(tmp_path):
    return fixtures.make_stacked_then_continued_pdf(
        tmp_path / "stacked_then_continued_same.pdf", same_cols=True)


@pytest.fixture
def stacked_then_continued_diff_cols_pdf(tmp_path):
    return fixtures.make_stacked_then_continued_pdf(
        tmp_path / "stacked_then_continued_diff.pdf", same_cols=False)


@pytest.fixture
def side_by_side_continued_pdf(tmp_path):
    return fixtures.make_side_by_side_continued_pdf(
        tmp_path / "side_by_side_continued.pdf")


@pytest.fixture
def landscape_pdf(tmp_path):
    return fixtures.make_landscape_pdf(tmp_path / "landscape.pdf")


@pytest.fixture
def ruled_page_pdf(tmp_path):
    return fixtures.make_ruled_page_pdf(tmp_path / "ruled_page.pdf")


@pytest.fixture
def stroked_lattice_pdf(tmp_path):
    return fixtures.make_stroked_lattice_pdf(tmp_path / "stroked_lattice.pdf")


@pytest.fixture
def form_header_table_pdf(tmp_path):
    return fixtures.make_form_header_table_pdf(tmp_path / "form_header.pdf")


@pytest.fixture
def annot_image_pdf(tmp_path):
    return fixtures.make_annot_image_pdf(tmp_path / "annot_image.pdf")


@pytest.fixture
def rotated_annot_image_pdf(tmp_path):
    return fixtures.make_rotated_annot_image_pdf(
        tmp_path / "rotated_annot_image.pdf")


@pytest.fixture
def pattern_image_pdf(tmp_path):
    return fixtures.make_pattern_image_pdf(tmp_path / "pattern_image.pdf")


@pytest.fixture
def boxed_heading_pdf(tmp_path):
    return fixtures.make_boxed_heading_pdf(tmp_path / "boxed_heading.pdf")


@pytest.fixture
def photo_placeholder_box_pdf(tmp_path):
    return fixtures.make_photo_placeholder_box_pdf(
        tmp_path / "photo_placeholder_box.pdf")


@pytest.fixture
def boxed_pair_pdf(tmp_path):
    return fixtures.make_boxed_pair_pdf(tmp_path / "boxed_pair.pdf")


@pytest.fixture
def boxed_signature_pdf(tmp_path):
    return fixtures.make_boxed_signature_pdf(tmp_path / "boxed_signature.pdf")


@pytest.fixture
def boxless_signature_pdf(tmp_path):
    return fixtures.make_boxless_signature_pdf(
        tmp_path / "boxless_signature.pdf")


@pytest.fixture
def placeholder_signature_pdf(tmp_path):
    return fixtures.make_placeholder_signature_pdf(
        tmp_path / "placeholder_signature.pdf")


@pytest.fixture
def placeholderless_signature_pdf(tmp_path):
    return fixtures.make_placeholderless_signature_pdf(
        tmp_path / "placeholderless_signature.pdf")


@pytest.fixture
def masthead_image_pdf(tmp_path):
    return fixtures.make_masthead_image_pdf(tmp_path / "masthead_image.pdf")


@pytest.fixture
def letterhead_image_pdf(tmp_path):
    return fixtures.make_letterhead_image_pdf(
        tmp_path / "letterhead_image.pdf")

@pytest.fixture
def crossed_image_names_pdf(tmp_path):
    return fixtures.make_crossed_image_names_pdf(
        tmp_path / "crossed_image_names.pdf")


@pytest.fixture
def key_value_pdf(tmp_path):
    return fixtures.make_key_value_pdf(tmp_path / "key_value.pdf")


@pytest.fixture
def mixed_columns_pdf(tmp_path):
    return fixtures.make_mixed_columns_pdf(tmp_path / "mixed_columns.pdf")


@pytest.fixture
def centered_key_value_pdf(tmp_path):
    return fixtures.make_centered_key_value_pdf(
        tmp_path / "centered_key_value.pdf"
    )
