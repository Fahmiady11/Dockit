"""Synthetic PDFs for F5h (spec 2026-10-02): a KHS shaped like SIAKAD's own
KHS page (`siakad/pages/tenant/default/rep_khsmahasiswa.php`: No | Kode |
Nama Mata Kuliah | SKS | HM | NM | KN | Ket, a Jumlah row, IPS / IPK /
beban SKS lines, a grade-scale legend and an academic advisor's signature)
and a KRS shaped like SIAKAD's KRS page (No | Kode MK | Mata Kuliah | SKS |
Kelas | Dosen Pembina, the student's and the advisor's signatures).

Kept apart from `spec_fixtures` (the byte-for-byte locks digest every
`spec_fixtures.make_*`). Every name and value is invented.
"""

import io
from pathlib import Path

from tests.f5g_fixtures import _png
from tests.fixtures import _finish
from tests.spec_fixtures import _grid, _pdf, _text

KHS_COURSES = [
    ("1", "IF201", "Struktur Data", "3", "A", "4.00", "12.00", "Lulus"),
    ("2", "IF202", "Basis Data", "3", "B+", "3.50", "10.50", "Lulus"),
    ("3", "IF203", "Sistem Operasi", "2", "B", "3.00", "6.00", "Lulus"),
    ("4", "IF204", "Jaringan Komputer", "3", "A-", "3.75", "11.25", "Lulus"),
    ("5", "IF205", "Statistika", "2", "C+", "2.50", "5.00", "Lulus"),
]
KRS_COURSES = [
    ("1", "IF301", "Rekayasa Perangkat Lunak", "3", "A", "Contoh Dosen Satu, M.Kom."),
    ("2", "IF302", "Kecerdasan Buatan", "3", "B", "Contoh Dosen Dua, M.T."),
    ("3", "IF303", "Interaksi Manusia Komputer", "2", "A", "Contoh Dosen Tiga, M.Cs."),
    ("4", "IF304", "Keamanan Informasi", "3", "C", "Contoh Dosen Empat, M.Kom."),
]


def _identity(pdf, rows, top: float) -> float:
    y = top
    for left, right in rows:
        for x, (label, value) in ((12, left), (110, right)):
            if label:
                _text(pdf, x, y, 4, label, "B", 9)
                _text(pdf, x + 38, y, 4, ": " + value, "", 9)
        y += 5
    return y


def make_khs_pdf(path, *, advisor_signature: bool = False) -> Path:
    """SIAKAD's KHS: title + period, identity, the ruled course table with a
    Jumlah row, IPS/IPK/beban lines, a grade-scale legend and two signatures
    (Ketua Program Studi, Pembimbing Akademik)."""
    pdf = _pdf("P")
    pdf.add_page()
    _text(pdf, 0, 12, 6, "KARTU HASIL STUDI (KHS)", "B", 12, w=210, align="C")
    _text(pdf, 0, 18, 5, "2024/2025 Ganjil", "", 10, w=210, align="C")
    y = _identity(pdf, [(("Semester", "3"), ("Program Studi", "Teknik Contoh")),
                        (("NIM", "0000000001"), ("Nama", "Contoh Mahasiswa")),
                        (("Pembimbing Akademik", "Contoh Dosen Wali, M.T."), ("", ""))], 28)
    widths = [10, 20, 68, 12, 14, 14, 16, 22]
    rows = [["No.", "Kode", "Nama Mata Kuliah", "SKS", "HM", "NM", "KN", "Ket"]]
    rows += [[no, kode, nama, sks, hm, nm, kn, ket] for no, kode, nama, sks, hm, nm, kn, ket in KHS_COURSES]
    rows.append(["", "", "Jumlah", "13", "", "", "44.75", ""])
    bottom = _grid(pdf, 12, y + 4, widths, rows, row_h=5.2)
    y = bottom + 5
    for label, value in (("Indeks Prestasi Semester (IPS)", "3.44"), ("Indeks Prestasi Kumulatif (IPK)", "3.30"),
                         ("Beban SKS Maks Sem. yang akan Datang", "24")):
        _text(pdf, 12, y, 4, label, "B", 9)
        _text(pdf, 80, y, 4, ": " + value, "B", 9)
        y += 5
    _grid(pdf, 12, y + 4, [14, 14, 22], [["Huruf", "Angka", "Rentang"], ["A", "4.00", "85 - 100"],
                                         ["B", "3.00", "70 - 84"], ["C", "2.00", "55 - 69"]])
    for x, jabatan, nama in ((105, "Ketua Program Studi", "Contoh Kaprodi, M.Kom."),
                             (155, "Pembimbing Akademik", "Contoh Dosen Wali, M.T.")):
        _text(pdf, x, y + 4, 4, "Kota Contoh, 20 Januari 2025" if x == 155 else "Mengetahui,", size=9)
        _text(pdf, x, y + 9, 4, jabatan, size=9)
        gap = 3.9 if advisor_signature else 0.0   # ttd@1's jabatan -> nama distance (29.9)
        _text(pdf, x, y + 30 + gap, 4, nama, "B", 9)
        _text(pdf, x, y + 35 + gap, 4, "NIP. 000000000000000010", size=9)
    if advisor_signature:   # a scanned signature over the Pembimbing Akademik block
        pdf.image(io.BytesIO(_png((300, 150), (30, 30, 30))), x=170, y=y + 14, w=30, h=15)
    return _finish(pdf, path)


def make_krs_pdf(path) -> Path:
    """SIAKAD's KRS: identity, the ruled course table (Kelas, Dosen Pembina),
    the student's and the academic advisor's signatures."""
    pdf = _pdf("P")
    pdf.add_page()
    _text(pdf, 0, 12, 6, "KARTU RENCANA STUDI (KRS)", "B", 12, w=210, align="C")
    _text(pdf, 0, 18, 5, "2024/2025 Genap", "", 10, w=210, align="C")
    y = _identity(pdf, [(("Nama Mahasiswa", "Contoh Mahasiswa"), ("Jurusan", "Teknik Contoh")),
                        (("NIM", "0000000001"), ("Semester", "4")),
                        (("Jumlah SKS", "11"), ("IPK", "3.30"))], 28)
    widths = [10, 20, 62, 12, 14, 62]
    rows = [["No.", "Kode MK", "Mata Kuliah", "SKS", "Kelas", "Dosen Pembina"]]
    rows += [list(course) for course in KRS_COURSES]
    bottom = _grid(pdf, 12, y + 4, widths, rows, row_h=5.2)
    for x, jabatan, nama in ((20, "Mahasiswa", "Contoh Mahasiswa"), (140, "Dosen Wali", "Contoh Dosen Wali, M.T.")):
        _text(pdf, x, bottom + 8, 4, "Kota Contoh, 1 Februari 2025" if x == 140 else "", size=9)
        _text(pdf, x, bottom + 13, 4, jabatan, size=9)
        _text(pdf, x, bottom + 34, 4, nama, "B", 9)
    return _finish(pdf, path)
