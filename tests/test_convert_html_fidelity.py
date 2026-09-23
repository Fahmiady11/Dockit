import re
import warnings

import pytest

from dockit import convert
from dockit.docpack import DocPack
from dockit.errors import DockitError

# A font name out of a PDF is never a font a browser is guaranteed to have,
# so `convert/html.py` emits the whole fallback stack `convert/webfonts.py`
# holds for it, not the bare name. Spelled out once here, HTML-escaped
# exactly as it lands in the attribute, because the POINT of these
# assertions is that the bare `font-family:"Garamond"` -- which silently
# resolved to a face 5.4% wider than Garamond, wrapped the title and
# overprinted the line below it -- can never come back.
GARAMOND = ('font-family:&quot;Garamond&quot;,&quot;Garamond MT&quot;,'
            '&quot;EB Garamond&quot;,&quot;Adobe Garamond Pro&quot;,'
            '&quot;Cormorant Garamond&quot;,&quot;Times New Roman&quot;,'
            '&quot;Liberation Serif&quot;,&quot;Nimbus Roman&quot;,serif')


def _html_pack(tmp_path, blocks, *, tables=(), images=(), graphics=None,
               lines=(), width=200.0, height=300.0, ocr_conf=None):
    pack = DocPack.create(tmp_path / "html-dp")
    pack.write_page(1, "", blocks)
    if lines:
        pack.write_page_lines(1, list(lines))
    pack.write_page_graphics(
        1, graphics or {"rules": [], "boxes": []})
    table_index = []
    for table in tables:
        pack.write_table(table["id"], table["rows"])
        if table.get("cells") is not None:
            pack.write_table_cells(table["id"], table["cells"])
        table_index.append({k: v for k, v in table.items()
                            if k not in {"rows", "cells"}})
    if images:
        pack.write_page_images(1, list(images))
        for image in images:
            pack.write_image(image["name"], b"test-image")
    pack.write_manifest(pack.build_manifest(
        source="fixture.pdf",
        sha256="fixture",
        kind="scanned" if ocr_conf is not None else "digital",
        ocr=({"engine": "tesseract", "lang": "eng"}
             if ocr_conf is not None else None),
        toc=[],
        pages=[{
            "n": 1,
            "chars": 0,
            "est_tokens": 0,
            "tables": len(table_index),
            "images": len(images),
            "heading": None,
            "ocr_conf": ocr_conf,
            "width": width,
            "height": height,
        }],
        tables=table_index,
    ))
    return pack


def _block(block_id, role, text, bbox, **extra):
    return {
        "id": block_id,
        "page": 1,
        "role": role,
        "text": text,
        "bbox": list(bbox),
        "font": {
            "name": "Garamond",
            "family": "Garamond",
            "size": 11.0,
            "bold": False,
            "italic": False,
            "color": "#000000",
        },
        **extra,
    }


# The same font  gives a block, so a piece never carries a style
# of its own and the assertions below read as positions rather than as
# font stacks.
_FONT = {
    "name": "Garamond",
    "family": "Garamond",
    "size": 11.0,
    "bold": False,
    "italic": False,
    "color": "#000000",
}


def _line(block_id, bbox, words, *, font=None):
    """One line record: `words` is ``[(token, x0, x1), ...]`` in reading
    order, laid into a single run the way ingest writes an unbroken run
    of one face."""
    return {
        "block": block_id,
        "bbox": list(bbox),
        "runs": [{
            "text": " ".join(token for token, _x0, _x1 in words),
            "words": [[x0, x1] for _token, x0, x1 in words],
            "font": dict(font or _FONT),
        }],
    }


def _kv_line(block_id, top, label, label_x1, colon_x, value, value_x):
    """A ``label : value`` line whose colon sits at `colon_x`.

    `label` and `value` are one token each: ingest writes one `words`
    entry per space-separated token, and a helper that broke that would
    be testing a docpack shape that never exists."""
    return _line(block_id, [10.0, top, value_x + 40.0, top + 10.0], [
        (label, 10.0, label_x1),
        (":", colon_x, colon_x + 2.0),
        (value, value_x, value_x + 40.0),
    ])


def test_table_is_emitted_at_its_source_stub_not_after_following_text(tmp_path):
    blocks = [
        _block("b1", "body", "before", (10, 10, 190, 30)),
        _block("b2", "table", "[table t1]", (10, 40, 190, 90),
               table_id="t1"),
        _block("b3", "body", "after", (10, 100, 190, 120)),
    ]
    pack = _html_pack(
        tmp_path,
        blocks,
        tables=[{
            "id": "t1",
            "page": 1,
            "header": ["Column"],
            "rows": [["Column"], ["value"]],
        }],
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert (markup.index("<p>before</p>")
            < markup.index("<table")
            < markup.index("<p>after</p>"))


def test_table_cell_line_breaks_are_preserved(tmp_path):
    blocks = [
        _block("b1", "table", "[table t1]", (10, 40, 190, 90),
               table_id="t1"),
    ]
    pack = _html_pack(
        tmp_path,
        blocks,
        tables=[{
            "id": "t1",
            "page": 1,
            "header": ["Column"],
            "rows": [["Column"], ["first line\nsecond line"]],
        }],
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "<td>first line<br>second line</td>" in markup


def test_page_and_block_visual_metadata_become_safe_css(tmp_path):
    heading = _block("b1", "heading", "Centred title", (50, 20, 150, 40))
    heading["font"] = {
        "name": "Garamond-BoldItalic",
        "family": "Garamond",
        "size": 14.0,
        "bold": True,
        "italic": True,
        "color": "#123456",
    }
    pack = _html_pack(tmp_path, [heading], width=200.0, height=300.0)

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert ('<section class="page" id="page-1" '
            'style="--page-width:200pt;--page-height:300pt">') in markup
    assert ('<div class="block align-center" '
            f'style="{GARAMOND};font-size:14pt;'
            'font-weight:700;font-style:italic;color:#123456;'
            'position:absolute;left:50pt;top:20pt;width:100pt;'
            'min-height:20pt">'
            '<h2>Centred title</h2></div>') in markup


def test_table_uses_measured_column_widths_and_fonts(tmp_path):
    blocks = [
        _block("b1", "table", "[table t1]", (10, 40, 190, 90),
               table_id="t1"),
    ]
    cells = [[
        {"bbox": [10, 40, 55, 55]},
        {"bbox": [55, 40, 190, 55]},
    ], [
        {"bbox": [10, 55, 55, 90]},
        {"bbox": [55, 55, 190, 90]},
    ]]
    pack = _html_pack(
        tmp_path,
        blocks,
        tables=[{
            "id": "t1",
            "page": 1,
            "bbox": [10, 40, 190, 90],
            "header": ["Code", "Description"],
            "rows": [["Code", "Description"], ["A", "Long value"]],
            "cells": cells,
            "font": {
                "family": "Garamond", "size": 7.0,
                "bold": False, "italic": False, "color": "#000000",
            },
            "header_font": {
                "family": "Garamond", "size": 9.0,
                "bold": True, "italic": False, "color": "#000000",
            },
        }],
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert ('<div class="table-wrap" '
            f'style="{GARAMOND};font-size:7pt;'
            'color:#000000;position:absolute;left:10pt;top:40pt;'
            'width:180pt;min-height:50pt">') in markup
    assert '<col style="width:25%"><col style="width:75%">' in markup
    assert (f'<thead style="{GARAMOND};font-size:9pt;'
            'font-weight:700;color:#000000">') in markup


def test_a_table_strokes_only_the_edges_the_source_drew(tmp_path):
    """`tes12` page 2's grade legend: pdfplumber found a 14x2 lattice from
    two stroked boxes standing side by side -- an outer frame and one
    vertical between them, and NOT ONE horizontal rule between rows. The
    stylesheet's `th, td { border: 1px solid }` then drew a full grid over
    it: thirteen ruled lines the source never printed.

    Every cell reads its four sides off the page's rules and box edges
    through the same `match_borders` the docx converter uses, so the two
    targets agree on which lines exist. Here: a box round the whole table
    and one vertical down the middle, so the outer edges and the middle
    are stroked and the row boundary is not.
    """
    cells = [[{"bbox": [10, 40, 100, 60]}, {"bbox": [100, 40, 190, 60]}],
             [{"bbox": [10, 60, 100, 80]}, {"bbox": [100, 60, 190, 80]}]]
    pack = _html_pack(
        tmp_path,
        [_table_stub()],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 80],
                 "header": ["Nilai", "Bobot"],
                 "rows": [["Nilai", "Bobot"], ["A", "4.00"]],
                 "cells": cells}],
        graphics={"rules": [{"bbox": [100, 40, 100, 80], "width": 0.5,
                             "dir": "v"}],
                  "boxes": [{"bbox": [10, 40, 190, 80], "width": 0.75,
                             "stroke": True, "fill": None}]},
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert ('<th style="border-top:0.75pt solid #222;border-bottom:none;'
            'border-left:0.75pt solid #222;border-right:0.5pt solid #222">'
            'Nilai</th>') in markup
    assert ('<th style="border-top:0.75pt solid #222;border-bottom:none;'
            'border-left:0.5pt solid #222;border-right:0.75pt solid #222">'
            'Bobot</th>') in markup
    assert ('<td style="border-top:none;border-bottom:0.75pt solid #222;'
            'border-left:0.75pt solid #222;border-right:0.5pt solid #222">'
            'A</td>') in markup
    # The lattice the table now draws itself is not drawn again as graphics.
    assert 'class="graphic' not in markup


def test_a_table_on_a_measured_page_that_draws_no_line_has_no_border(
        tmp_path):
    """`tes9`'s biodata: a lattice pdfplumber read off white FILLED
    rectangles, on a page that strokes nothing. The stylesheet's grid
    drew thirteen lines the page never printed. Where the page's
    graphics were captured and hold no rule, the table is `unruled`
    and no cell carries a border, geometry or not."""
    pack = _html_pack(
        tmp_path,
        [_table_stub()],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 80],
                 "header": ["A", "B"], "rows": [["A", "B"], ["1", "2"]]}],
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "table.unruled th, table.unruled td { border: none; }" in markup
    # Nor does the browser's own bold for <th> stand in for a weight the
    # header font did not measure.
    assert "th { font-weight: inherit; }" in markup
    assert '<table class="unruled">' in markup
    assert "<th>A</th>" in markup and "<td>1</td>" in markup
    assert "border-top" not in markup.split("<table")[1]


def test_a_table_on_a_page_without_captured_graphics_keeps_the_grid(
        tmp_path):
    """A pack written without graphics (by hand, or before they were
    recorded) has nothing to measure: the stylesheet's grid stands, as
    it always has, and so it does on a scan."""
    pack = _html_pack(
        tmp_path,
        [_table_stub()],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 80],
                 "header": ["A", "B"], "rows": [["A", "B"], ["1", "2"]]}],
    )
    (pack.root / "pages" / "0001.graphics.json").unlink()

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "<table>" in markup and "unruled" not in markup.split("<table>")[1]


def test_a_seal_beside_a_title_stays_beside_it(tmp_path):
    """A logo the page printed BESIDE text must not stack above it.

    `tes8`'s letterhead -- the seal at x 22.75-90.8, y 57.71-127.17 with
    'UNIVERSITAS PASUNDAN' at x 245.65, y 61.39 -- came out of the docx
    converter stacked, because a Word flow puts one thing under the next
    and an image was one entry in that flow. HTML has no such flow: a
    figure and a block are each `position:absolute` at their own bbox, so
    the two land abreast for free. Pinned because the docx fix
    deliberately did NOT change this file, and the reason it did not is
    exactly this property.
    """
    title = _block("b1", "heading", "UNIVERSITAS PASUNDAN",
                   (245.65, 61.39, 434.9, 76.5))
    pack = _html_pack(
        tmp_path,
        [title],
        images=[{
            "name": "p0001_i01.png",
            "bbox": [22.75, 57.71, 90.8, 127.17],
            "src": "content",
        }],
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert ('<figure class="image" style="position:absolute;left:22.75pt;'
            'top:57.71pt;width:68.05pt;min-height:69.46pt">') in markup
    # The title keeps its own left and its own top: nothing about the
    # figure preceding it in the markup pushes it down or across.
    assert "position:absolute;left:245.65pt;top:61.39pt" in markup


def test_image_uses_its_bbox_size_and_source_order(tmp_path):
    heading = _block("b1", "heading", "Heading", (50, 80, 150, 100))
    pack = _html_pack(
        tmp_path,
        [heading],
        images=[{
            "name": "p0001_i01.png",
            "bbox": [80, 10, 120, 50],
            "src": "content",
        }],
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    image = ('<figure class="image" '
             'style="position:absolute;left:80pt;top:10pt;width:40pt;'
             'min-height:40pt">'
             '<img src="images/p0001_i01.png" '
             'alt="p0001_i01" style="width:40pt;height:40pt"></figure>')
    assert image in markup
    assert markup.index(image) < markup.index("<h2>Heading</h2>")


def test_linked_image_is_copied_next_to_html_output(tmp_path):
    pack = _html_pack(
        tmp_path,
        [],
        images=[{
            "name": "p0001_i01.png",
            "bbox": [80, 10, 120, 50],
            "src": "content",
        }],
    )

    out = convert.to_html(pack, tmp_path / "out.html")

    copied = out.parent / "images" / "p0001_i01.png"
    assert copied.read_bytes() == b"test-image"


def test_scanned_page_shows_the_scan_under_an_invisible_ocr_layer(tmp_path):
    """A scanned page IS its scan. The full-page image is drawn first,
    as `figure.scan` filling the page, and the page is classed `ocr`
    so the OCR text laid over it -- still in the markup, selectable
    and searchable -- is invisible: printed visibly in a substitute
    face it doubled every line of gelombang3's example3. `render/`
    (the page raster ingest keeps for its own use) is still never
    used: the scan is the CONTENT image the page records."""
    body = _block("b1", "body", "Recovered OCR text", (10, 20, 190, 40))
    pack = _html_pack(
        tmp_path,
        [body],
        images=[{
            "name": "p0001_i01.png",
            "bbox": [0, 0, 200, 300],
            "src": "content",
        }],
        ocr_conf=0.72,
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "Recovered OCR text" in markup
    assert "page-render" not in markup
    assert '<section class="page ocr"' in markup
    assert '<figure class="image scan"' in markup
    assert 'src="images/p0001_i01.png"' in markup
    assert markup.index('class="image scan"') < markup.index("Recovered OCR text")
    assert ".page.ocr .page-content > :not(.scan) { opacity: 0; }" in markup
    assert '<div class="page-content native-layout">' in markup


def test_a_digital_page_keeps_a_full_page_image_in_the_flow(tmp_path):
    """The scan treatment is for OCR pages only: a digital page whose
    image happens to fill it (a certificate background) is not classed
    `ocr`, so its text stays visible."""
    body = _block("b1", "body", "Digital text", (10, 20, 190, 40))
    pack = _html_pack(
        tmp_path,
        [body],
        images=[{
            "name": "p0001_i01.png",
            "bbox": [0, 0, 200, 300],
            "src": "content",
        }],
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert '<section class="page ocr"' not in markup
    assert "image scan" not in markup


def test_rendered_page_is_never_embedded_in_native_html(tmp_path):
    body = _block("b1", "body", "Searchable text", (10, 20, 190, 40))
    pack = _html_pack(tmp_path, [body])
    (pack.root / "render" / "0001.png").write_bytes(b"rendered-page")

    markup = convert.to_html(
        pack, tmp_path / "out.html", embed_images=True).read_text()

    assert "page-render" not in markup
    assert "cmVuZGVyZWQtcGFnZQ==" not in markup
    assert '<div class="page-content native-layout">' in markup
    assert "Searchable text" in markup


def test_linked_page_render_is_not_copied_next_to_html(tmp_path):
    pack = _html_pack(tmp_path, [])
    (pack.root / "render" / "0001.png").write_bytes(b"rendered-page")

    out = convert.to_html(pack, tmp_path / "site" / "out.html")

    markup = out.read_text()
    assert "render/0001.png" not in markup
    assert not (out.parent / "render" / "0001.png").exists()


def test_page_keeps_visible_native_layout(tmp_path):
    body = _block("b1", "body", "Visible fallback", (10, 20, 190, 40))
    pack = _html_pack(tmp_path, [body])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "page-render" not in markup
    assert '<div class="page-content native-layout">' in markup
    assert "Visible fallback" in markup


def test_unused_page_render_symlink_is_ignored(tmp_path):
    pack = _html_pack(tmp_path, [])
    secret = tmp_path / "secret.txt"
    secret.write_text("must-not-leak")
    (pack.root / "render" / "0001.png").symlink_to(secret)

    markup = convert.to_html(
        pack, tmp_path / "out.html", embed_images=True).read_text()

    assert "must-not-leak" not in markup


def test_linked_assets_reject_a_symlinked_output_directory(tmp_path):
    pack = _html_pack(tmp_path, [], images=[{
        "name": "p0001_i01.png",
        "bbox": [80, 10, 120, 50],
        "src": "content",
    }])
    outside = tmp_path / "outside"
    outside.mkdir()
    site = tmp_path / "site"
    site.mkdir()
    (site / "images").symlink_to(outside, target_is_directory=True)

    with pytest.raises(DockitError, match="unsafe asset destination"):
        convert.to_html(pack, site / "out.html")


def test_duplicate_image_records_are_emitted_once(tmp_path):
    image = {
        "name": "p0001_i01.png",
        "bbox": [80, 10, 120, 50],
        "src": "content",
    }
    pack = _html_pack(tmp_path, [], images=[image, image])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert markup.count("<img ") == 1


def test_page_render_does_not_suppress_real_orphan_images(tmp_path):
    pack = _html_pack(tmp_path, [])
    (pack.root / "render" / "0001.png").write_bytes(b"rendered-page")
    pack.write_image("p0001_orphan.png", b"orphan")

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "render/0001.png" not in markup
    assert markup.count("<img ") == 1
    assert 'src="images/p0001_orphan.png"' in markup


def test_tall_half_width_scan_is_not_mistaken_for_a_full_page(tmp_path):
    body = _block("b1", "body", "Visible OCR fallback", (10, 20, 190, 40))
    pack = _html_pack(
        tmp_path,
        [body],
        images=[{
            "name": "p0001_i01.png",
            "bbox": [0, -150, 100, 450],
            "src": "content",
        }],
        ocr_conf=0.72,
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "page-render" not in markup
    assert '<div class="page-content native-layout">' in markup


def test_blocks_use_absolute_pdf_coordinates(tmp_path):
    blocks = [
        _block("b1", "body", "first", (20, 10, 180, 30)),
        _block("b2", "body", "second", (40, 80, 160, 100)),
    ]
    pack = _html_pack(tmp_path, blocks, width=200.0, height=300.0)

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "position:absolute;left:20pt;top:10pt;width:160pt;min-height:20pt" in markup
    assert "position:absolute;left:40pt;top:80pt;width:120pt;min-height:20pt" in markup


def test_page_uses_fixed_source_dimensions(tmp_path):
    pack = _html_pack(tmp_path, [])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "height: var(--page-height)" in markup
    assert "overflow: hidden; background: #fff" in markup


def test_source_rules_and_boxes_are_rebuilt_as_native_css(tmp_path):
    pack = _html_pack(
        tmp_path,
        [_block("b1", "body", "inside", (20, 60, 180, 80))],
        graphics={
            "rules": [
                {"bbox": [10, 40, 190, 40], "width": 0.5, "dir": "h"},
                {"bbox": [30, 20, 30, 100], "width": 1.0, "dir": "v"},
            ],
            "boxes": [{
                "bbox": [15, 50, 185, 90],
                "width": 0.75,
                "stroke": True,
                "fill": None,
            }],
        },
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert ('class="graphic rule horizontal" aria-hidden="true" '
            'style="left:10pt;top:39.75pt;width:180pt;height:0.5pt"') in markup
    assert ('class="graphic rule vertical" aria-hidden="true" '
            'style="left:29.5pt;top:20pt;width:1pt;height:80pt"') in markup
    assert ('class="graphic box" aria-hidden="true" '
            'style="left:15pt;top:50pt;width:170pt;height:40pt;'
            'border-width:0.75pt"') in markup
    assert (markup.index('class="graphic box"')
            < markup.index('class="graphic rule horizontal"'))


def test_zero_width_rule_uses_cross_axis_bbox_thickness(tmp_path):
    pack = _html_pack(tmp_path, [], graphics={
        "rules": [{
            "bbox": [10, 40, 190, 41.42],
            "width": 0.0,
            "dir": "h",
        }],
        "boxes": [],
    })

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert ('style="left:10pt;top:40pt;width:180pt;height:1.42pt"'
            in markup)


def test_a_rule_is_as_thick_as_the_wider_of_its_stroke_and_its_extent(
        tmp_path):
    """`tes`'s masthead is a 1.42pt band over a 0.57pt hairline; ingest
    merged the band's parallel strokes into one rule with the stroke of
    one (0.57) and the extent of all (1.42), and the recorded stroke
    alone drew both lines the same. A bare line (zero extent) still
    takes its stroke."""
    pack = _html_pack(tmp_path, [], graphics={
        "rules": [{"bbox": [10, 40, 190, 41.42], "width": 0.57, "dir": "h"},
                  {"bbox": [10, 45, 190, 45], "width": 0.57, "dir": "h"}],
        "boxes": [],
    })

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert 'style="left:10pt;top:40pt;width:180pt;height:1.42pt"' in markup
    assert ('style="left:10pt;top:44.715pt;width:180pt;height:0.57pt"'
            in markup)


def test_boxes_preserve_fill_and_stroke_semantics(tmp_path):
    pack = _html_pack(tmp_path, [], graphics={
        "rules": [],
        "boxes": [
            {"bbox": [10, 10, 50, 30], "width": 0.5,
             "stroke": True, "fill": "#eeeeee"},
            {"bbox": [10, 40, 50, 60], "width": 0.0,
             "stroke": False, "fill": "#ff0000"},
            {"bbox": [10, 70, 50, 90], "width": 0.0,
             "stroke": False, "fill": None},
        ],
    })

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "border-width:0.5pt;background:#eeeeee" in markup
    assert "border:none;background:#ff0000" in markup
    assert markup.count('class="graphic box"') == 2


def test_source_geometry_is_not_shifted_by_synthetic_spacing(tmp_path):
    pack = _html_pack(tmp_path, [])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "margin: 0 auto 2rem; padding: 0;" in markup
    assert ".block { margin: 0; }" in markup
    assert ".table-wrap { margin: 0; overflow: hidden; }" in markup
    assert "figure { margin: 0; text-align: center; }" in markup


def test_every_font_family_ends_in_a_generic_css_keyword(tmp_path):
    """No `font-family` may end on a named face.

    A named face can be absent, and when the last one is, the browser falls
    back to its own default -- which is how a Garamond block came to be
    rendered in a face 5.4% wider than Garamond. A generic keyword is the
    one entry that is guaranteed to resolve, so every stack has to end in
    one and no stack may consist of the PDF's own name alone.
    """
    blocks = [_block("b1", "body", "Body", (10, 10, 190, 24)),
              _block("b2", "heading", "Head", (10, 30, 190, 44))]
    blocks[0]["font"] = {"family": "Metropolis", "size": 9.0}
    # A family no table entry covers: the generic still has to be there.
    blocks[1]["font"] = {"family": "Wholly Unknown", "size": 9.0}
    pack = _html_pack(tmp_path, blocks)

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    families = re.findall(r"font-family:(.*?);font-size", markup)
    assert len(families) == 2
    for family in families:
        assert family.split(",")[-1] in {
            "serif", "sans-serif", "monospace", "cursive"}, family
        assert family.count(",") >= 1, family
    assert families[1].startswith("&quot;Wholly Unknown&quot;,")


def test_font_family_leads_with_the_source_face_then_metric_substitutes(
        tmp_path):
    """The PDF's own face first, a metric clone of it straight after.

    Leading with the embedded name is what keeps this a fallback rather
    than a substitution: a viewer who really has Calibri still gets
    Calibri. Carlito has to come next specifically, not merely some sans --
    it is a metric clone (measured 0.9999 of Calibri's own advance widths
    over tes5.pdf's 1678-glyph run), so a block laid out from a Calibri
    bbox keeps its line breaks in it.
    """
    block = _block("b1", "body", "Body", (10, 10, 190, 24))
    block["font"] = {"family": "Calibri", "size": 9.0}
    pack = _html_pack(tmp_path, [block])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert ('font-family:&quot;Calibri&quot;,&quot;Carlito&quot;,'
            '&quot;Lato&quot;,&quot;Segoe UI&quot;,'
            '&quot;Liberation Sans&quot;,sans-serif;font-size:9pt') in markup


def test_a_v1_font_record_is_read_through_its_embedded_name(tmp_path):
    """A pack that carries only the raw PDF name still gets a family.

    `AAAAAN+Garamond-Bold` is not a CSS family and is not even accepted by
    the attribute sanitiser (the '+' is out of its allowed set), so such a
    record used to emit no `font-family` at all. Running it through the
    same `ingest/fonts.describe` every other converter uses recovers the
    family `Garamond` -- prefix, style suffix and all.
    """
    block = _block("b1", "body", "Body", (10, 10, 190, 24))
    block["font"] = {"name": "AAAAAN+Garamond-Bold", "size": 9.0}
    pack = _html_pack(tmp_path, [block])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert f"{GARAMOND};font-size:9pt" in markup


def test_block_text_never_rewraps_over_the_block_below_it(tmp_path):
    """Block text is `white-space: nowrap`.

    Each block is `position:absolute` at its own bbox, so it does not push
    its siblings: a line that re-wraps grows the block DOWNWARD and
    overprints whatever is positioned under it. The bbox is the ink extent
    with no slack, so a substitute font that is a fraction of a percent
    wide is enough to trigger it -- `UNIVERSITAS SEMBILANBELAS NOVEMBER
    KOLAKA` (tes.pdf, one line in the source, a 498.1pt box) needs 505.7pt
    in the nearest substitute for Garamond that exists, and its tail landed
    on the address line below. The source's own line breaks survive because
    ingest stores them in the text and `_text_html` emits them as <br>,
    which nowrap does not suppress.
    """
    block = _block("b1", "body", "first line\nsecond line", (10, 10, 40, 24))
    pack = _html_pack(tmp_path, [block])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "white-space: nowrap; }" in markup
    assert "<p>first line<br>second line</p>" in markup


def test_block_without_geometry_uses_normal_document_flow(tmp_path):
    block = _block("b1", "body", "No geometry", (0, 0, 0, 0))
    block["bbox"] = None
    pack = _html_pack(tmp_path, [block])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert '<div class="block" style="font-family:' in markup
    assert "<p>No geometry</p>" in markup


def test_a_manifest_table_without_a_stub_is_still_placed_from_its_bbox(tmp_path):
    """A stream-strategy table gets no `role == "table"` stub block -- its
    words stay in the prose stream by design (ingest/__init__.py) -- so
    `to_html` renders it through the end-of-page fallback loop rather than
    in block order. That loop dropped the layout style, while the stub path
    kept it, so in the absolute layout the table fell to the container
    origin and could overprint the prose. The manifest carries the bbox
    either way, and both paths must use it.

    bbox [20, 30, 180, 110] -> left 20, top 30, width 160, min-height 80.

    Catches: calling `_table_html(entry, rows, cells)` in the fallback loop
    without the fourth argument, which leaves `layout_style` at its ""
    default and emits a `table-wrap` carrying font styles only."""
    pack = _html_pack(
        tmp_path,
        [_block("b1", "body", "Prose above the table", (20, 10, 180, 24))],
        tables=[{
            "id": "t1",
            "page": 1,
            "bbox": [20, 30, 180, 110],
            "header": ["Code", "Description"],
            "rows": [["Code", "Description"], ["A", "Long value"]],
            "cells": None,
            "font": {
                "family": "Garamond", "size": 7.0,
                "bold": False, "italic": False, "color": "#000000",
            },
        }],
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert markup.count('<div class="table-wrap"') == 1
    assert ('<div class="table-wrap" '
            f'style="{GARAMOND};font-size:7pt;'
            'color:#000000;position:absolute;left:20pt;top:30pt;'
            'width:160pt;min-height:80pt">') in markup


def test_a_low_token_reality_table_stub_is_skipped_not_garbled(tmp_path):
    """The `tes4`/ijazah1 defect, isolated: a STREAM-strategy table
    flagged `low_token_reality` means its own cells are not page words
    at all (see ingest/tables.py) -- on the real document this rendered
    a phantom five-column grid on top of every prose block on the
    certificate. `to_html` had no gate at all for this flag (codegen's
    `common.py` and docx's `to_docx` already did, for the same reason),
    so it drew the garbage grid unconditionally.

    A real table-stub block is present here (so the OTHER, independent
    no-stub gate stays quiet), isolating `suspect` as the only reason
    this table gets skipped.

    Catches: rendering the table regardless of `suspect`, which would
    still produce a `<table>` here."""
    blocks = [
        _block("b1", "table", "[table t1]", (20, 30, 180, 60),
               table_id="t1"),
    ]
    pack = _html_pack(
        tmp_path,
        blocks,
        tables=[{
            "id": "t1",
            "page": 1,
            "strategy": "stream",
            "suspect": "low_token_reality",
            "header": ["DEK A N"],
            "rows": [["DEK A N", "", "", "", ""]],
        }],
    )

    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "<table>" not in markup
    assert "DEK A N" not in markup
    assert any("low_token_reality" in str(w.message) for w in record)


def test_a_low_token_reality_stub_less_table_is_skipped_not_garbled(tmp_path):
    """The same defect, but through the fallback loop that renders a
    table with no owning stub block (see
    `test_table_uses_its_own_bbox_when_it_has_no_stub_block` above) --
    that loop has its own `entry.get("suspect")` check, added alongside
    the stub-block one, and needs its own regression so the two gates
    cannot silently drift apart."""
    pack = _html_pack(
        tmp_path,
        [_block("b1", "body", "Prose already holding the words",
                (20, 10, 180, 24))],
        tables=[{
            "id": "t1",
            "page": 1,
            "bbox": [20, 30, 180, 60],
            "strategy": "stream",
            "suspect": "low_token_reality",
            "header": ["DEK A N"],
            "rows": [["DEK A N", "", "", "", ""]],
        }],
    )

    with warnings.catch_warnings(record=True) as record:
        warnings.simplefilter("always")
        markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "<table>" not in markup
    assert "DEK A N" not in markup
    assert any("low_token_reality" in str(w.message) for w in record)


# --- a table's own lattice must be drawn once, by the table ------------
#
# A table reached the page twice: as a real <table>, whose rows the
# browser flows to its own metrics and whose grid it then strokes at
# those flowed boundaries, and again as `.graphic` rules positioned at
# the SOURCE lattice's co-ordinates. The two never agree, so every
# lattice rule landed mid-row -- a line struck through the text of every
# row of every table in every document.

_GRID_TABLE = {
    "id": "t1",
    "page": 1,
    "bbox": [10, 40, 190, 80],
    "header": ["A", "B"],
    "rows": [["A", "B"], ["c", "d"]],
    "cells": [
        [{"bbox": [10, 40, 100, 60]}, {"bbox": [100, 40, 190, 60]}],
        [{"bbox": [10, 60, 100, 80]}, {"bbox": [100, 60, 190, 80]}],
    ],
}

# The source lattice of `_GRID_TABLE`: three full-width horizontals on
# the row boundaries, three full-height verticals on the column ones.
_GRID_RULES = [
    {"bbox": [10, 40, 190, 40], "width": 0.5, "dir": "h"},
    {"bbox": [10, 60, 190, 60], "width": 0.5, "dir": "h"},
    {"bbox": [10, 80, 190, 80], "width": 0.5, "dir": "h"},
    {"bbox": [10, 40, 10, 80], "width": 0.5, "dir": "v"},
    {"bbox": [100, 40, 100, 80], "width": 0.5, "dir": "v"},
    {"bbox": [190, 40, 190, 80], "width": 0.5, "dir": "v"},
]

# A rule with nothing to do with the table: the underline under a
# heading, well clear of it.
_DECORATION = {"bbox": [10, 200, 190, 200], "width": 0.5, "dir": "h"}
_DECORATION_CSS = 'style="left:10pt;top:199.75pt;width:180pt;height:0.5pt"'


def _table_stub(table_id="t1", bbox=(10, 40, 190, 80)):
    return _block("b1", "table", f"[table {table_id}]", bbox,
                  table_id=table_id)


def test_a_table_s_own_grid_rules_are_not_drawn_over_the_flowed_table(
        tmp_path):
    """Catches: emitting `page_graphics` unfiltered, which redraws the
    table's lattice at source co-ordinates the flowed table no longer
    uses -- a strikethrough through every row."""
    pack = _html_pack(
        tmp_path,
        [_table_stub()],
        tables=[dict(_GRID_TABLE)],
        graphics={"rules": [*_GRID_RULES, _DECORATION], "boxes": []},
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "<table>" in markup
    assert markup.count('class="graphic rule') == 1
    assert _DECORATION_CSS in markup


def test_a_rule_the_table_only_partly_redraws_is_still_drawn(tmp_path):
    """The frame vertical of tes6 page 2: it runs from y=114.8 to 347.24
    while the biodata table covers only 148.82..194.17 of that, so the
    table's border replaces a slice of it and nothing draws the rest.

    Catches: suppressing on a bare cell-edge match (the looser test
    `codegen/ops.py:table_owned_rules` can afford), which deletes the
    page frame."""
    pack = _html_pack(
        tmp_path,
        [_table_stub()],
        tables=[dict(_GRID_TABLE)],
        graphics={"rules": [{"bbox": [10, 20, 10, 120], "width": 0.5,
                             "dir": "v"}], "boxes": []},
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert ('style="left:9.75pt;top:20pt;width:0.5pt;height:100pt"'
            in markup)


def test_a_rule_inside_the_table_is_dropped_off_the_measured_cell_edge(
        tmp_path):
    """tes6's IPK/Predikat table draws its left border 2.4pt inside the
    measured cell edge -- too far for any sane edge tolerance, and
    reported as "bordernya tumpang tindih". Nothing inside a flowed
    table's area can be drawn at source co-ordinates, so containment
    suppresses it.

    Catches: matching cell edges only, which leaves that line doubling
    the table's own border a few points to its right."""
    pack = _html_pack(
        tmp_path,
        [_table_stub()],
        tables=[dict(_GRID_TABLE)],
        graphics={"rules": [{"bbox": [12.4, 40, 12.4, 80], "width": 0.5,
                             "dir": "v"},
                            _DECORATION], "boxes": []},
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert markup.count('class="graphic rule') == 1
    assert _DECORATION_CSS in markup


def test_a_lattice_drawn_as_stroked_rects_is_not_drawn_again(tmp_path):
    """tes2 draws its table grid as 505 stroked rects rather than lines,
    so the identical defect arrives through `boxes`.

    Catches: filtering rules only -- the strikethrough simply comes back
    as box borders. A filled box is never suppressed: no table border
    reproduces the paint it lays down."""
    cell_boxes = [{"bbox": cell["bbox"], "width": 0.5, "stroke": True,
                   "fill": None}
                  for row in _GRID_TABLE["cells"] for cell in row]
    shaded = {"bbox": [10, 40, 100, 60], "width": 0.5, "stroke": True,
              "fill": "#eeeeee"}
    decoration = {"bbox": [10, 200, 60, 220], "width": 0.5,
                  "stroke": True, "fill": None}
    pack = _html_pack(
        tmp_path,
        [_table_stub()],
        tables=[dict(_GRID_TABLE)],
        graphics={"rules": [], "boxes": [*cell_boxes, shaded, decoration]},
    )

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert markup.count('class="graphic box"') == 2
    assert 'style="left:10pt;top:200pt;width:50pt;height:20pt' in markup
    assert "background:#eeeeee" in markup


def test_a_skipped_suspect_table_still_leaves_its_rules_drawn(tmp_path):
    """A `low_token_reality` table is not rendered at all (see above), so
    it draws no borders and may not suppress anything.

    Catches: crediting every manifest table with the lattice, which
    deletes lines with nothing left to draw them."""
    pack = _html_pack(
        tmp_path,
        [_table_stub()],
        tables=[{**_GRID_TABLE, "suspect": "low_token_reality"}],
        graphics={"rules": list(_GRID_RULES), "boxes": []},
    )

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "<table>" not in markup
    assert markup.count('class="graphic rule') == len(_GRID_RULES)


def test_a_blocks_colons_are_pinned_to_their_shared_column(tmp_path):
    """tes's seven biodata lines put their colons at one x. Rendered as
    one text node the browser lays each label out in a face whose widths
    are not the source's, and the seven colons land at seven different x
    -- the whole of the user's "the colons should line up".

    Catches: leaving a colon-led block as one `<p>`, and pinning the
    colon without dealing the value away from it (a value glued to the
    moved colon starts wherever the reader's own ":" happens to end)."""
    block = _block("b1", "body", "Nama : Ani\nFakultas : Sains",
                   (10, 20, 160, 40))
    lines = [
        _kv_line("b1", 20.0, "Nama", 30.0, 60.0, "Ani", 70.0),
        _kv_line("b1", 30.0, "Fakultas", 55.0, 61.0, "Sains", 71.0),
    ]

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=lines),
        tmp_path / "out.html").read_text()

    assert '<div class="block placed"' in markup
    # The cluster's median x (60.5), not either line's own colon.
    assert markup.count('class="at" style="left:50.5pt') == 2
    # ... and each value at the x the source measured for it.
    assert '<span class="at" style="left:60pt;top:0pt">Ani</span>' in markup
    assert '<span class="at" style="left:61pt;top:10pt">Sains</span>' in markup


def test_a_lone_colon_is_not_a_column_and_moves_nothing(tmp_path):
    """`colon_columns` drops a cluster of one, so an ordinary sentence
    containing a colon is never dealt at it.

    Catches: treating any colon as a column, which turns prose into a
    two-piece key/value row. Every line is placed where it was measured
    (see `_placed_lines`), so what this pins is that each line stays ONE
    piece at its own x, colon and all."""
    block = _block("b1", "body", "Note: see overleaf\nfor the rest",
                   (10, 20, 160, 40))
    lines = [
        _line("b1", [10, 20, 90, 30], [("Note:", 10.0, 30.0),
                                       ("see", 32.0, 44.0),
                                       ("overleaf", 46.0, 90.0)]),
        _line("b1", [10, 30, 80, 40], [("for", 10.0, 22.0),
                                       ("the", 24.0, 36.0),
                                       ("rest", 38.0, 80.0)]),
    ]

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=lines),
        tmp_path / "out.html").read_text()

    assert ('<span class="at" style="left:0pt;top:0pt">Note: see overleaf'
            '</span><br><span class="at" style="left:0pt;top:10pt">for the '
            'rest</span>') in markup


def test_a_deliberately_wide_gap_becomes_a_real_column_gap(tmp_path):
    """tes5's grade legend is three columns 35-66pt apart that extraction
    wrote as one space each, and HTML renders any run of spaces as one --
    so the legend arrived as a sentence. tes3 page 1's top line is the
    same defect: a number at the left margin and one at the right, 152pt
    apart, printed touching.

    Catches: measuring the gap against the line's own median (a legend
    row is half gutters, so its median IS a gutter and nothing in it ever
    looks wide)."""
    block = _block("b1", "body", "A 4 Coba", (10, 20, 160, 30))
    lines = [_line("b1", [10, 20, 160, 30], [("A", 10.0, 15.0),
                                             ("4", 80.0, 85.0),
                                             ("Coba", 150.0, 160.0)])]

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=lines),
        tmp_path / "out.html").read_text()

    assert '<span class="at" style="left:0pt;top:0pt">A</span>' in markup
    assert '<span class="at" style="left:70pt;top:0pt">4</span>' in markup
    assert '<span class="at" style="left:140pt;top:0pt">Coba</span>' in markup


def test_an_ordinary_word_gap_is_not_a_column_gap(tmp_path):
    """The other half of the same rule: a line whose words are a space
    apart is one piece, and the block is left exactly as it was.

    Catches: a threshold low enough to deal ordinary prose at every
    space. The line is placed (every line is), and stays one piece."""
    block = _block("b1", "body", "one two three", (10, 20, 160, 30))
    lines = [_line("b1", [10, 20, 60, 30], [("one", 10.0, 24.0),
                                            ("two", 26.0, 40.0),
                                            ("three", 42.0, 60.0)])]

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=lines),
        tmp_path / "out.html").read_text()

    assert ('<p><span class="at" style="left:0pt;top:0pt">one two three'
            '</span></p>') in markup


def test_lines_that_share_no_edge_are_placed_one_by_one(tmp_path):
    """tes6 page 2 stacks a document number flush with the right margin
    on top of nine value lines flush at one x, all in one block. One box
    around all ten can only draw them at ITS left edge, which is why the
    number reached the reader in the middle of the page.

    Catches: a block-level alignment verdict, which has no third outcome
    for a block whose lines were each placed on their own."""
    block = _block("b1", "body", "617/2021\nvalue", (60, 20, 190, 40))
    lines = [
        _line("b1", [150, 20, 190, 30], [("617/2021", 150.0, 190.0)]),
        _line("b1", [60, 30, 100, 40], [("value", 60.0, 100.0)]),
    ]

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=lines),
        tmp_path / "out.html").read_text()

    assert ('<span class="at" style="left:90pt;top:0pt">617/2021</span>'
            in markup)
    assert '<span class="at" style="left:0pt;top:10pt">value</span>' in markup


def test_lines_that_share_a_centre_keep_the_centred_block(tmp_path):
    """A centred masthead's two lines start and end at different x and
    share only their centre. Placed line by line, each at the x the
    source measured, the short line stands centred under the long one
    whatever axis the block is centred on -- `tes11`'s NIP blocks and
    `tes8`'s address centre on a column, not the page, and the
    block-level `align-center` (kept, for the flowed fallback) never
    fired for them.

    Catches: drawing the short line flush left inside the block's box."""
    block = _block("b1", "heading", "A LONG TITLE\nSHORT", (40, 20, 160, 40))
    lines = [
        _line("b1", [40, 20, 160, 30], [("A", 40.0, 50.0),
                                        ("LONG", 52.0, 100.0),
                                        ("TITLE", 102.0, 160.0)]),
        _line("b1", [80, 30, 120, 40], [("SHORT", 80.0, 120.0)]),
    ]

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=lines),
        tmp_path / "out.html").read_text()

    assert '<div class="block placed"' in markup
    assert ('<span class="at" style="left:0pt;top:0pt">A LONG TITLE</span>'
            '<br><span class="at" style="left:40pt;top:10pt">SHORT</span>'
            in markup)


def test_line_records_that_lose_a_word_change_nothing(tmp_path):
    """Line records and a block's own text are two readings of one page
    and can disagree. Where they do, this must change nothing rather than
    drop a word -- `docx_layout.cell_pieces_from_lines`' guard, and its
    reasoning. Whitespace is ignored on both sides, because rebuilding a
    line's spacing is half of what the placed path does.

    Catches: rendering a block from records that do not spell it."""
    block = _block("b1", "body", "Nama : Ani Lestari\nNIM : 7",
                   (10, 20, 160, 40))
    lines = [
        _kv_line("b1", 20.0, "Nama", 30.0, 60.0, "Ani", 70.0),
        _kv_line("b1", 30.0, "NIM", 28.0, 60.0, "7", 70.0),
    ]

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=lines),
        tmp_path / "out.html").read_text()

    assert 'class="block placed"' not in markup
    assert "<p>Nama : Ani Lestari<br>NIM : 7</p>" in markup


def test_a_page_without_line_records_renders_as_it_always_did(tmp_path):
    """A scanned page gets no line records (OCR recovers text, not
    positions) and a v1 docpack has none at all.

    Catches: requiring the sidecar, which would empty every such page."""
    block = _block("b1", "body", "Nama : Ani", (10, 20, 160, 30))

    markup = convert.to_html(
        _html_pack(tmp_path, [block]), tmp_path / "out.html").read_text()

    assert 'class="block placed"' not in markup
    assert "<p>Nama : Ani</p>" in markup


_ALIGNED_CELLS = [
    [  # header: both centred in their column
        {"bbox": [10, 40, 60, 55], "lines": [[25, 42, 45, 52]]},
        {"bbox": [60, 40, 190, 55], "lines": [[110, 42, 140, 52]]},
    ],
    [
        {"bbox": [10, 55, 60, 70], "lines": [[33, 57, 37, 67]]},
        {"bbox": [60, 55, 190, 70], "lines": [[62, 57, 120, 67]]},
    ],
    [
        {"bbox": [10, 70, 60, 85], "lines": [[32, 72, 38, 82]]},
        {"bbox": [60, 70, 190, 85], "lines": [[62, 72, 150, 82]]},
    ],
]

_ALIGNED_TABLE = {
    "id": "t1",
    "page": 1,
    "bbox": [10, 40, 190, 85],
    "header": ["Code", "Description"],
    "rows": [["Code", "Description"], ["A", "Short"], ["B", "Much longer"]],
    "cells": _ALIGNED_CELLS,
}


def test_each_cell_is_aligned_the_way_the_source_set_it(tmp_path):
    """Every source in the corpus centres its column headings and its
    short values and ranges only the prose column left, but `th, td` was
    hardcoded `text-align: left`.

    Catches: hardcoding the other way ("the widest column stays left" is
    a guess that misfires the first time a document puts a long column
    somewhere else) -- the alignment is measured per cell from the text
    lines the ingest recorded inside the cell's own box."""
    pack = _html_pack(tmp_path, [_block("b1", "table", "[table t1]",
                                        (10, 40, 190, 85), table_id="t1")],
                      tables=[dict(_ALIGNED_TABLE)])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert '<th class="center">Code</th>' in markup
    assert '<th class="center">Description</th>' in markup
    assert '<td class="center">A</td><td>Short</td>' in markup
    assert '<td class="center">B</td><td>Much longer</td>' in markup


def test_a_ragged_tables_text_extents_do_not_re_align_it(tmp_path):
    """A stream table's cell bbox is a text extent, not the box the cell
    is drawn in, so a margin measured against it says nothing about where
    the text will sit in the rendered column.

    Catches: measuring a cell that shares no edges with its neighbours,
    which moves text the source never moved."""
    ragged = [
        [{"bbox": [10, 40, 58, 55], "lines": [[24, 42, 44, 52]]},
         {"bbox": [63, 40, 190, 55], "lines": [[110, 42, 140, 52]]}],
        [{"bbox": [12, 55, 60, 70], "lines": [[33, 57, 37, 67]]},
         {"bbox": [66, 55, 188, 70], "lines": [[66, 57, 120, 67]]}],
    ]
    pack = _html_pack(
        tmp_path,
        [_block("b1", "table", "[table t1]", (10, 40, 190, 70),
                table_id="t1")],
        tables=[{**_ALIGNED_TABLE, "cells": ragged,
                 "rows": [["Code", "Description"], ["A", "Short"]]}])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "<th>Code</th><th>Description</th>" in markup
    assert "<td>A</td><td>Short</td>" in markup


def test_a_column_of_cells_agrees_where_one_cell_is_ambiguous(tmp_path):
    """tes6's biodata grid puts "Nomor Pokok Mahasiswa" 12.73pt from its
    cell's left edge and 2.94pt from its right, which reads right-aligned
    on its own margins -- while all four labels stacked with it start at
    exactly one x. Cells of different widths in one column can share only
    one edge, and that is the alignment.

    Catches: asking each cell alone, which renders the widest label 10pt
    right of the ones above it."""
    cells = [
        [{"bbox": [10, 40, 190, 55], "lines": [[12, 42, 60, 52]]}],
        [{"bbox": [10, 55, 190, 70], "lines": [[12, 57, 180, 67]]}],
    ]
    pack = _html_pack(
        tmp_path,
        [_block("b1", "table", "[table t1]", (10, 40, 190, 70),
                table_id="t1")],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 70],
                 "header": ["Label"], "cells": cells,
                 "rows": [["Label"], ["Nomor Pokok Mahasiswa"]]}])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "<th>Label</th>" in markup
    assert "<td>Nomor Pokok Mahasiswa</td>" in markup


def test_a_continuation_header_is_aligned_from_the_table_it_continues(
        tmp_path):
    """A continuation table's CSV is entirely data rows: ingest copies
    the column names onto the manifest entry instead, so the header has
    no cell row of its own to be measured from. It was printed on the
    page its parent starts on, and that is where its alignment is.

    Catches: falling back to "left" and printing tes2 page 2's two header
    rows, one from the entry and one repeated in the CSV, in two
    different alignments."""
    continued = [row[:] for row in _ALIGNED_CELLS[1:]]
    pack = _html_pack(
        tmp_path,
        [_block("b1", "table", "[table t1]", (10, 40, 190, 85),
                table_id="t1"),
         _block("b2", "table", "[table t2]", (10, 100, 190, 130),
                table_id="t2")],
        tables=[dict(_ALIGNED_TABLE),
                {"id": "t2", "page": 1, "bbox": [10, 100, 190, 130],
                 "header": ["Code", "Description"], "continues": "t1",
                 "cells": continued,
                 "rows": [["A", "Short"], ["B", "Much longer"]]}])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert markup.count('<th class="center">Code</th>') == 2
    assert markup.count('<th class="center">Description</th>') == 2


# --- Table geometry: the Word path's reading of the cell records, imported.


def _lattice_cell(x0, top, x1, bottom, text_h=7.0, font=None, inset=2.0):
    """A cell record with one line of `text_h` centred in its box."""
    mid = (top + bottom) / 2.0
    return {"bbox": [x0, top, x1, bottom],
            "lines": [[x0 + inset, mid - text_h / 2, x1 - inset,
                       mid + text_h / 2]],
            "font": font or {"name": "Garamond", "family": "Garamond",
                             "size": 7.0, "bold": False, "italic": False,
                             "color": "#000000"}}


def _cell_texts(tag, markup):
    """Each `tag` cell's text, inner markup stripped."""
    return [re.sub(r"<[^>]+>", "", inner)
            for inner in re.findall(rf"<{tag}[^>]*>(.*?)</{tag}>", markup)]


def test_a_spanning_header_is_emitted_with_rowspan_and_colspan(
        spanned_table_pdf, tmp_path):
    """`tes`'s header: 'No', 'Mata Kuliah', 'SKS' and 'Nilai x SKS' stand
    two rows tall beside 'Nilai' over 'Huruf' and 'Angka'. Flattened,
    'Nilai' sat left in one narrow column and 'Huruf'/'Angka' became a
    BODY row of empty cells under the wrong names.

    The spans are `docx_layout.cell_spans`' -- the same ones the Word
    output merges -- and the header is as many rows deep as a span from
    its first row reaches. Every position a span covers is emitted as
    nothing, or the row's real cells would shift one column right."""
    from dockit.ingest import ingest

    ingest(spanned_table_pdf, tmp_path / "dp")
    markup = convert.to_html(DocPack.open(tmp_path / "dp"),
                             tmp_path / "o.html").read_text()

    head = markup.split("<thead")[1].split("</thead>")[0]
    assert head.count("<tr") == 2
    assert re.search(r'<th[^>]*rowspan="2"[^>]*>(<[^>]+>)*Item<', head)
    assert re.search(r'<th[^>]*colspan="2"[^>]*>(<[^>]+>)*Score<', head)
    assert _cell_texts("th", head) == ["Item", "Score", "A", "B"]
    body = markup.split("<tbody>")[1].split("</tbody>")[0]
    assert _cell_texts("td", body) == [
        "First", "1", "2", "Second", "3", "4"]
    assert "rowspan" not in body and "colspan" not in body


def test_rows_are_asked_for_their_measured_height_and_centred(tmp_path):
    """`tes2` pitches every body row at 22.68pt and centres one-line and
    two-line cells alike; left to its content a one-line row came out
    half the height of its neighbour and the table a third shorter than
    the source, with the footer standing where its last rows are.

    Each `<tr>` carries `row_heights`' pitch and each cell
    `cell_vertical`'s verdict, both `docx_layout`'s."""
    cells = [
        [_lattice_cell(10, 40, 60, 55), _lattice_cell(60, 40, 190, 55)],
        [_lattice_cell(10, 55, 60, 77.68),
         _lattice_cell(60, 55, 190, 77.68)],
        # A cell whose line hugs its top edge is not centred.
        [{**_lattice_cell(10, 77.68, 60, 100),
          "lines": [[12, 78, 20, 85]]},
         _lattice_cell(60, 77.68, 190, 100)],
    ]
    font = cells[0][0]["font"]
    pack = _html_pack(
        tmp_path, [_table_stub(bbox=(10, 40, 190, 100))],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 100],
                 "header": ["No", "Mata Kuliah"], "cells": cells,
                 "font": font, "header_font": font,
                 "rows": [["No", "Mata Kuliah"], ["1", "BIOLOGI"],
                          ["2", "KIMIA"]]}])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert re.findall(r'<tr style="height:([0-9.]+)pt">', markup) == [
        "15", "22.68", "22.32"]
    assert re.search(r'<td[^>]*style="vertical-align:middle">1</td>',
                     markup)
    assert re.search(r'<td[^>]*style="vertical-align:middle">BIOLOGI</td>',
                     markup)
    # Top-hugging: `cell_vertical` says "top", the stylesheet default.
    assert re.search(r'<td( class="[a-z]+")?>2</td>', markup)


def test_a_cell_in_its_own_face_carries_it(tmp_path):
    """`tes6` page 2's IPK legend sets its ranges bold and its predicates
    regular in one table; the table's one font made every cell bold. A
    cell whose record measured a different face from its row's writes
    it -- explicitly, weight and slant both, so a regular cell under a
    bold header font does not inherit the bold."""
    bold = {"name": "Times-Bold", "family": "Times New Roman", "size": 9.0,
            "bold": True, "italic": False, "color": "#000000"}
    regular = {**bold, "name": "Times", "bold": False}
    cells = [[_lattice_cell(10, 40, 60, 55, font=bold),
              _lattice_cell(60, 40, 190, 55, font=bold)],
             [_lattice_cell(10, 55, 60, 70, font=bold),
              _lattice_cell(60, 55, 190, 70, font=regular)]]
    pack = _html_pack(
        tmp_path, [_table_stub(bbox=(10, 40, 190, 70))],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 70],
                 "header": ["IPK", "Predikat"], "cells": cells,
                 "font": bold, "header_font": bold,
                 "rows": [["IPK", "Predikat"],
                          ["3.51 - 4.00", "Dengan Pujian"]]}])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    # The bold cell is in its row's face and carries no font of its own.
    assert re.search(r'<td( class="[a-z]+")?( style="vertical-align:middle")?>'
                     r'3\.51 - 4\.00</td>', markup)
    assert re.search(r'<td[^>]*style="[^"]*font-weight:400;font-style:normal'
                     r'[^"]*">Dengan Pujian</td>', markup)


def test_two_spans_claiming_one_position_merge_nothing(tmp_path):
    """`docx_layout.merge_regions`' all-or-nothing rule, here: a grid
    where a two-row span and a two-column span both claim (1, 3) is
    emitted with no span at all and a warning, never a grid with one
    cell swallowed."""
    def cell(x0, top, x1, bottom):
        return {"bbox": [x0, top, x1, bottom]}

    cells = [
        [cell(0, 0, 10, 5), cell(10, 0, 20, 5), cell(20, 0, 30, 5),
         cell(30, 0, 40, 10)],
        [cell(0, 5, 10, 10), cell(10, 5, 20, 10), cell(20, 5, 40, 10),
         None],
    ]
    pack = _html_pack(
        tmp_path, [_table_stub(bbox=(0, 0, 40, 10))],
        tables=[{"id": "t1", "page": 1, "bbox": [0, 0, 40, 10],
                 "header": ["a0", "a1", "a2", "TALL"], "cells": cells,
                 "rows": [["a0", "a1", "a2", "TALL"],
                          ["b0", "b1", "WIDE", ""]]}])

    with pytest.warns(UserWarning, match="two derived spans"):
        markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "rowspan" not in markup and "colspan" not in markup
    assert re.findall(r"<td[^>]*>([^<]*)</td>", markup) == [
        "b0", "b1", "WIDE", ""]


def test_a_continuation_header_the_page_did_not_print_is_not_drawn(
        tmp_path):
    """`tes5` page 2 continues its transcript with no column names on
    the page; the names on the entry are the parent's. Drawn, that row
    took the first data row's place and pushed every row one down. It
    is kept for a reader of the markup and hidden from the page."""
    cells = [[_lattice_cell(10, 40, 60, 55), _lattice_cell(60, 40, 190, 55)]]
    pack = _html_pack(
        tmp_path, [_table_stub(bbox=(10, 40, 190, 55))],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 55],
                 "header": ["No", "Nama"], "continues": "t0",
                 "cells": cells, "rows": [["45", "PERDAGANGAN"]]}])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "thead.continued { display: none; }" in markup
    assert re.search(r'<thead class="continued"[^>]*><tr><th[^>]*>No</th>'
                     r'<th[^>]*>Nama</th></tr></thead>', markup)
    assert markup.count("<tr") == 2


def test_a_continuation_that_reprints_its_header_draws_it_once(tmp_path):
    """`tes2` page 2: the CSV's first row is the reprinted header and the
    entry carries the parent's copy. One `<thead>`, from the CSV row --
    the one with cell geometry -- and no second one from the entry."""
    cells = [[_lattice_cell(10, 40, 60, 55), _lattice_cell(60, 40, 190, 55)],
             [_lattice_cell(10, 55, 60, 70), _lattice_cell(60, 55, 190, 70)]]
    pack = _html_pack(
        tmp_path, [_table_stub(bbox=(10, 40, 190, 70))],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 70],
                 "header": ["NO", "KODE"], "continues": "t0",
                 "cells": cells,
                 "rows": [["NO", "KODE"], ["22", "AGR2303"]]}])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert 'class="continued"' not in markup
    assert re.findall(r"<th[^>]*>([^<]*)</th>", markup) == ["NO", "KODE"]
    assert re.findall(r"<td[^>]*>([^<]*)</td>", markup) == ["22", "AGR2303"]
    assert re.findall(r'<tr style="height:([0-9.]+)pt">', markup) == [
        "15", "15"]


def test_unevenly_pitched_lines_each_stand_at_their_own_y(tmp_path):
    """`tes10`'s signature column is one block of five lines at gaps of
    13.8, 21.0, 48.4 and 13.8pt: a name and NIM, then a label 21pt down,
    then 48pt of space for a signature. Flowed at one line-height, all
    five packed at 13.8 and the label sat on the name it was meant to be
    48pt above. Each line is placed at the y the source measured."""
    block = _block("b1", "body", "Markus\nNIM. 2\nAnggota,\nDr. X",
                   (10, 20, 100, 110))
    lines = [
        _line("b1", [10, 20, 40, 30], [("Markus", 10.0, 40.0)]),
        _line("b1", [10, 33.8, 40, 43.8], [("NIM.", 10.0, 30.0),
                                           ("2", 32.0, 40.0)]),
        _line("b1", [10, 54.8, 50, 64.8], [("Anggota,", 10.0, 50.0)]),
        _line("b1", [10, 100, 40, 110], [("Dr.", 10.0, 24.0),
                                         ("X", 26.0, 40.0)]),
    ]

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=lines),
        tmp_path / "out.html").read_text()

    assert re.findall(r'<span class="at" style="left:0pt;top:([0-9.]+)pt">',
                      markup) == ["0", "13.8", "34.8", "80"]


def test_a_regular_line_under_a_bold_block_name_is_regular(tmp_path):
    """`tes`'s signature: 'Ir. SAHRUL ...' bold over 'NIP 1986...'
    regular, one block whose font is the bold. A regular piece that only
    said what it IS (nothing) inherited the block's bold; it now writes
    `font-weight:400` and `font-style:normal` explicitly."""
    bold = {**_FONT, "name": "Garamond-Bold", "bold": True}
    block = _block("b1", "body", "Ir. SAHRUL\nNIP 1986", (10, 20, 100, 40),
                   font=bold)
    lines = [
        _line("b1", [10, 20, 60, 30], [("Ir.", 10.0, 20.0),
                                       ("SAHRUL", 22.0, 60.0)], font=bold),
        _line("b1", [10, 30, 50, 40], [("NIP", 10.0, 24.0),
                                       ("1986", 26.0, 50.0)]),
    ]

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=lines),
        tmp_path / "out.html").read_text()

    assert '<span class="at" style="left:0pt;top:0pt">Ir. SAHRUL</span>' \
        in markup
    assert re.search(r'<span class="at" style="left:0pt;top:10pt">'
                     r'<span style="[^"]*font-weight:400;font-style:normal'
                     r'[^"]*">NIP 1986</span></span>', markup)


def test_a_cell_is_drawn_from_its_own_line_records(tmp_path):
    """`tes3` page 2's panel row 'Jumlah (Kredit x Angka) : 525.3
    Yudisium :' is one cell whose CSV text is one space per gap; the
    source puts the colon at x=201.26 (a column it shares with the rows
    above and below) and 'Yudisium' 158pt after '525.3'. The cell is
    placed from its `line_records` exactly as a page block is from its
    lines -- same `_placed_lines`, same guard -- inside a `placed` cell
    whose own box is the containing block, and every piece stands at
    the source's x. A cell whose records do not spell its text keeps
    the flowed text."""
    def record(bbox, text, words, font=None):
        return {"bbox": bbox, "font": font or _FONT,
                "lines": [[words[0][1], bbox[1] + 2, words[-1][2],
                           bbox[3] - 2]],
                "line_records": [_line("", [words[0][1], bbox[1] + 2,
                                            words[-1][2], bbox[3] - 2],
                                       words, font=font)]}

    cells = [
        [record([10, 40, 190, 55], "Label",
                [("Label", 12.0, 40.0)])],
        [record([10, 55, 190, 70], "Jumlah : 525 Yudisium :",
                [("Jumlah", 12.0, 40.0), (":", 80.0, 82.0),
                 ("525", 84.0, 100.0), ("Yudisium", 150.0, 180.0),
                 (":", 186.0, 188.0)])],
        [record([10, 70, 190, 85], "IPK : 3,65",
                [("IPK", 12.0, 30.0), (":", 80.0, 82.0),
                 ("3,65", 84.0, 100.0)])],
        [{**record([10, 85, 190, 100], "Judul :", [("Judul", 12.0, 30.0)]),
          "bbox": [10, 85, 190, 100]}],
    ]
    pack = _html_pack(
        tmp_path, [_table_stub(bbox=(10, 40, 190, 100))],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 100],
                 "header": ["Label"], "cells": cells, "font": _FONT,
                 "header_font": _FONT,
                 "rows": [["Label"], ["Jumlah : 525 Yudisium :"],
                          ["IPK : 3,65"], ["Judul :"]]}])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert "th.placed, td.placed { position: relative; padding: 0;" in markup
    # The colon on its column and the value at its own x, as
    # `_colon_cut` deals a page line; `<br>` between pieces keeps a
    # text-only reading in order and, at the cell's zero line-height,
    # adds nothing to the row.
    assert ('<td class="placed" style="vertical-align:middle">'
            '<span class="at" style="left:2pt;top:2pt">Jumlah</span><br>'
            '<span class="at" style="left:70pt;top:2pt">:</span><br>'
            '<span class="at" style="left:74pt;top:2pt">525</span><br>'
            '<span class="at" style="left:140pt;top:2pt">Yudisium :</span>'
            '</td>') in markup
    assert ('<td class="placed" style="vertical-align:middle">'
            '<span class="at" style="left:2pt;top:2pt">IPK</span><br>'
            '<span class="at" style="left:70pt;top:2pt">:</span><br>'
            '<span class="at" style="left:74pt;top:2pt">3,65</span>'
            '</td>') in markup
    # 'Judul :' has a record for 'Judul' alone: not its text, so flowed.
    assert re.search(r'<td[^>]*style="vertical-align:middle">Judul :</td>',
                     markup)


def test_a_line_with_a_recorded_baseline_is_anchored_by_it(tmp_path):
    """The source baseline is `bbox_bottom - Descent`, and Descent is the
    PDF font's: 0.44em on `tes11`'s Liberation Serif, 0.26 on `tes`'s
    Garamond. Hung from the bbox top by the substitute's ascent, every
    line stood 2-5pt low and `tes10`'s underlines struck through their
    words. A line whose record carries `baseline` (ingest records it
    from the text matrix) is a baseline-aligned flex row whose bottom
    edge is that baseline; the browser puts the text's baseline there in
    whatever face it has. A line without one keeps the bbox-top form."""
    block = _block("b1", "body", "Nomor: 1\nFakultas", (10, 20, 100, 44))
    with_baseline = _line("b1", [10, 20, 60, 31], [("Nomor:", 10.0, 40.0),
                                                   ("1", 42.0, 60.0)])
    with_baseline["baseline"] = 27.42
    without = _line("b1", [10, 32, 60, 43], [("Fakultas", 10.0, 60.0)])

    markup = convert.to_html(
        _html_pack(tmp_path, [block], lines=[with_baseline, without]),
        tmp_path / "out.html").read_text()

    assert ".at.bl { display: flex; align-items: baseline;" in markup
    # top = baseline - height, height = two ems of the 11pt face.
    assert ('<span class="at bl" style="left:0pt;top:-14.58pt;height:22pt">'
            '<i></i><span>Nomor: 1</span></span>') in markup
    assert '<span class="at" style="left:0pt;top:12pt">Fakultas</span>' \
        in markup


def test_an_inferred_bodys_rows_keep_their_measured_bands(tmp_path):
    """`holdout30`: 62 classification bands that sum to the table's
    532.38pt exactly, where `table_row_heights`' re-pitched rows (the
    Word choice, for text that flows) sum to 536.64 and drift every
    semester's last course onto the rule below it. A cell here is placed
    at its source y, so the row stack has to tile the source: the
    measured bands, uniform pitch or not."""
    def band(top, bottom, text=None):
        record = _lattice_cell(10, top, 190, bottom)
        record["lines"] = [[12, top + 1, 60, top + 8]] if text else []
        if not text:
            record["font"] = None
        return record

    # Bands of 5, 8 and 11pt around a steady 8pt baseline pitch.
    cells = [[band(40, 55, "h")], [band(55, 60, "a")], [band(60, 68, "b")],
             [band(68, 79, "c")]]
    pack = _html_pack(
        tmp_path, [_table_stub(bbox=(10, 40, 190, 79))],
        tables=[{"id": "t1", "page": 1, "bbox": [10, 40, 190, 79],
                 "header": ["Mata Kuliah"], "cells": cells,
                 "unruled_rows": True, "font": _FONT, "header_font": _FONT,
                 "rows": [["Mata Kuliah"], ["A"], ["B"], ["C"]]}])

    markup = convert.to_html(pack, tmp_path / "out.html").read_text()

    assert re.findall(r'<tr style="height:([0-9.]+)pt">', markup) == [
        "15", "5", "8", "11"]
