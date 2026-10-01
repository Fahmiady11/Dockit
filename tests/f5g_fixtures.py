"""Synthetic PDFs for F5g (spec 2026-10-02): graphics, images and text
layout the recipe could not hold before -- a photo frame drawn as a closed
path pdfminer calls a curve (TP-10), a page background and a coloured band
(holdout10), heavy masthead rules and a letter-spaced title (example6),
images in a logo / photo / signature role, a numbered legend set justified
with a hanging indent (H14).

Kept apart from `spec_fixtures`: every `spec_fixtures.make_*` is digested by
the byte-for-byte locks (`test_codegen_targets_unchanged`,
`test_codegen_spec_f4c_unchanged`), and these exist to change what codegen
writes. Every name and value is invented; images are drawn here with Pillow.
"""

import io
from pathlib import Path

from PIL import Image

from tests.fixtures import _finish
from tests.spec_fixtures import _body, _pdf, _text, _ttd

PEACH = (251, 228, 213)
PURPLE = (128, 0, 128)


def _closed_frame(pdf, x0, y0, x1, y1, *, repeat_last: bool = True) -> None:
    """A stroked frame as ONE path of straight segments: `m l l l l [l] h`, grey
    0.25pt stroke over a white fill -- with `repeat_last` the closing corner is
    drawn twice, the shape pdfminer reports as a curve (holdout05)."""
    k, h = pdf.k, pdf.h

    def pt(x, y):
        return f"{x * k:.2f} {(h - y) * k:.2f}"

    extra = f" {pt(x0, y0)} l" if repeat_last else ""
    pdf._out(f"q 0.25 w 0.5 G 1 g {pt(x0, y0)} m {pt(x1, y0)} l {pt(x1, y1)} l {pt(x0, y1)} l "
             f"{pt(x0, y0)} l{extra} h B Q")


def make_photo_frame_curve_pdf(path, *, repeat_last: bool = True) -> Path:
    """TP-10: the mini transcript with an empty 3:4 photo frame right of its
    biodata, drawn as a closed path that repeats its last corner."""
    pdf = _pdf("P")
    pdf.add_page()
    bottom = _body(pdf, 12, 15)
    _closed_frame(pdf, 160, 22, 190, 62, repeat_last=repeat_last)
    _ttd(pdf, 120, bottom + 8)
    return _finish(pdf, path)


def make_background_band_pdf(path) -> Path:
    """holdout10: a page-size peach fill and a purple band, both fill-only,
    painted before the content of the page."""
    pdf = _pdf("P")
    pdf.add_page()
    pdf.set_fill_color(*PEACH)
    pdf.rect(0, 0, pdf.w, pdf.h, style="F")
    pdf.set_fill_color(*PURPLE)
    pdf.rect(12, 8, 186, 4, style="F")
    bottom = _body(pdf, 12, 15)
    _ttd(pdf, 120, bottom + 8)
    return _finish(pdf, path)


def make_heavy_rules_pdf(path) -> Path:
    """example6: a 3pt and a 1.5pt masthead rule over the transcript, and a
    title set with 1.5pt letter spacing."""
    pdf = _pdf("P")
    pdf.add_page()
    pdf.set_draw_color(0, 0, 0)
    pdf.set_line_width(3 / pdf.k)
    pdf.line(12, 9, 198, 9)
    pdf.set_line_width(1.5 / pdf.k)
    pdf.line(12, 10.5, 198, 10.5)
    pdf.set_line_width(0.2)
    pdf.set_char_spacing(1.5)
    _text(pdf, 60, 2, 5, "UNIVERSITAS CONTOH", "B", 12)
    pdf.set_char_spacing(0)
    bottom = _body(pdf, 12, 15)
    _ttd(pdf, 120, bottom + 8)
    return _finish(pdf, path)


def _png(size: tuple[int, int], colour, *, alpha: bool = False) -> bytes:
    image = Image.new("RGBA" if alpha else "RGB", size, colour + ((128,) if alpha else ()))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def make_image_roles_pdf(path, *, signature: bool = True) -> Path:
    """W2: a crest in the letterhead band (20 x 20mm), a 3:4 photo beside the
    biodata (30 x 40mm), and a wide signature scan (40 x 15mm) between the
    signature block's jabatan and nama lines -- plus a small square image
    in the middle of the page that is none of these."""
    pdf = _pdf("P")
    pdf.add_page()
    pdf.image(io.BytesIO(_png((200, 200), (20, 60, 160))), x=95, y=2, w=20, h=20)
    bottom = _body(pdf, 12, 25)
    pdf.image(io.BytesIO(_png((300, 400), (200, 200, 200))), x=160, y=30, w=30, h=40)
    pdf.image(io.BytesIO(_png((50, 50), (0, 160, 0))), x=150, y=bottom - 20, w=8, h=8)
    _ttd(pdf, 120, bottom + 8)
    if signature:
        pdf.image(io.BytesIO(_png((800, 300), (10, 10, 10), alpha=True)), x=120, y=bottom + 8 + 21, w=40, h=15)
    return _finish(pdf, path)


LEGEND = [
    "1. Mahasiswa wajib membawa kartu ujian dan kartu tanda mahasiswa ke ruang ujian serta datang "
    "lima belas menit sebelum ujian dimulai.",
    "2. Mahasiswa yang terlambat lebih dari tiga puluh menit tidak diperkenankan mengikuti ujian "
    "dan dianggap tidak hadir.",
    "3. Dilarang membawa catatan.",
]


def _justified(pdf, x, y, w, pitch, text, *, indent: float, size: float = 7) -> float:
    """`text` set like a word processor's numbered paragraph: the first line at
    `x`, the rest at `x + indent`, every line but the last justified to the
    right edge `x + w`. Returns the y under the last line."""
    pdf.set_font("helvetica", "", size)
    words = text.split(" ")
    lines, current, room = [], [], w
    for word in words:
        trial = " ".join(current + [word])
        if current and pdf.get_string_width(trial) > room:
            lines.append(current)
            current, room = [word], w - indent
        else:
            current.append(word)
    lines.append(current)
    for i, line in enumerate(lines):
        left = x if i == 0 else x + indent
        width = w if i == 0 else w - indent
        if i + 1 < len(lines) and len(line) > 1:
            gap = (width - sum(pdf.get_string_width(word) for word in line)) / (len(line) - 1)
            cursor = left
            for word in line:
                pdf.text(cursor, y + 0.75 * size / pdf.k, word)
                cursor += pdf.get_string_width(word) + gap
        else:
            pdf.text(left, y + 0.75 * size / pdf.k, " ".join(line))
        y += pitch
    return y


def make_hanging_legend_pdf(path, *, indent: float = 4.0) -> Path:
    """H14 (a kartu ujian has no course table): a title, then a numbered
    legend whose items are justified to one right edge, continuation lines
    indented `indent` mm (a hanging indent), line pitch 3mm."""
    pdf = _pdf("P")
    pdf.add_page()
    _text(pdf, 12, 15, 6, "KARTU UJIAN AKHIR SEMESTER", "B", 12)
    _text(pdf, 12, 25, 4, "Ketentuan Ujian:", "B", 9)
    y = 31.0
    for item in LEGEND:
        y = _justified(pdf, 12, y, 120, 3.0, item, indent=indent)
    return _finish(pdf, path)
